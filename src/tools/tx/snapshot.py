"""事务原子快照与 SHA-256 逐文件回滚管理器（``docs/INTERFACES.md`` §5.4）。

一次写入事务（``sync`` / ``remap`` Apply 或 ``init --force --confirm`` 覆写）在修改任何受保护制品
**之前**建立快照::

    <SNAPSHOT_ROOT>/<YYYYMMDDTHHMMSSZ>_<command>_<8hex>/
    ├── manifest.json        # 事务元数据、目标路径映射、逐文件原始字节 SHA-256、完整路径集合、状态机
    ├── eprj3_backup/        # eprj3_project_dir 完整深拷贝
    ├── firmware_backup/     # 受影响固件目标文件（保持相对 firmware_project_dir 的结构）
    ├── contract_backup/     # 写前 pin_contract.yaml
    └── build_tmp/           # 编译临时输出隔离目录

状态机：``ACTIVE → COMMITTED | ROLLED_BACK | ROLLBACK_FAILED``。

回滚铁律（顺序不可调换）：① 先销毁并经 ``session list`` 复核 EDA 会话 → ② 对全部事务目标执行
「删除新增多余文件与空目录 + 用备份完整覆盖恢复」→ ③ 完整路径集合 + 逐文件原始字节 SHA-256 复核
→ ④ 裁决。任一步未通过即 ``ROLLBACK_FAILED`` / ``rollback_verified = false``，绝不宣称回滚成功。
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import stat
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..contract.paths import ProtectedPathSet, to_posix
from ..errors import ToolError
from ..exit_codes import INTERNAL_ERROR
from .layout import resolve_snapshot_root

STATE_ACTIVE = "ACTIVE"
STATE_COMMITTED = "COMMITTED"
STATE_ROLLED_BACK = "ROLLED_BACK"
STATE_ROLLBACK_FAILED = "ROLLBACK_FAILED"

KIND_TREE = "tree"
KIND_FILE = "file"
#: 只登记路径集合、不备份的守护目标（固件工程目录）：回滚时仅清理新增文件，用于兑现编译输出隔离。
KIND_GUARD = "guard"

BACKUP_DIRS = {"eprj3": "eprj3_backup", "firmware": "firmware_backup", "contract": "contract_backup"}
#: ``integrity_anomalies[].target`` 取值（INTERFACES §2.5：contract | eprj3 | netlist | firmware_header）
ANOMALY_TARGET = {"eprj3": "eprj3", "firmware": "firmware_header", "contract": "contract"}

MANIFEST_NAME = "manifest.json"
BUILD_TMP_DIR_NAME = "build_tmp"


class SnapshotError(ToolError):
    """写前快照建立失败（尚未修改任何受保护制品）。"""

    exit_code = INTERNAL_ERROR
    code = "SNAPSHOT_FAILED"


@dataclass(frozen=True)
class TxTarget:
    """一个事务目标。"""

    label: str
    path: Path
    kind: str = KIND_FILE
    #: ``kind == "file"`` 时备份文件相对 ``<label>_backup/`` 的 POSIX 路径。
    backup_rel: str = ""

    def __post_init__(self) -> None:
        if self.label not in BACKUP_DIRS:
            raise ValueError(f"未知事务目标标签：{self.label!r}")
        if self.kind not in (KIND_TREE, KIND_FILE, KIND_GUARD):
            raise ValueError(f"未知事务目标类型：{self.kind!r}")


def eprj3_tree_target(project_dir: Path) -> TxTarget:
    return TxTarget(label="eprj3", path=Path(project_dir), kind=KIND_TREE)


def firmware_file_target(path: Path, project_dir: Path | None) -> TxTarget:
    """固件目标文件：位于 ``firmware_project_dir`` 内时保留相对结构，否则只保留文件名。"""
    file_path = Path(path).resolve()
    rel = file_path.name
    if project_dir is not None:
        try:
            rel = file_path.relative_to(Path(project_dir).resolve()).as_posix()
        except ValueError:
            rel = file_path.name
    return TxTarget(label="firmware", path=file_path, kind=KIND_FILE, backup_rel=rel)


def firmware_guard_target(project_dir: Path) -> TxTarget:
    return TxTarget(label="firmware", path=Path(project_dir), kind=KIND_GUARD)


def contract_file_target(path: Path) -> TxTarget:
    file_path = Path(path)
    return TxTarget(
        label="contract", path=file_path, kind=KIND_FILE, backup_rel=file_path.name
    )


@dataclass
class TreeState:
    """目录树现场：``rel_posix -> sha256``、子目录列表与不可读项（含隐藏项，回滚需要完整集合）。"""

    files: dict[str, str] = field(default_factory=dict)
    dirs: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)


def scan_tree(root: Path) -> TreeState:
    """递归扫描目录树并计算每个常规文件的原始字节 SHA-256（符号链接一律跳过）。"""
    state = TreeState()
    root_path = Path(root)
    if not root_path.is_dir():
        return state
    for dirpath, dirnames, filenames in os.walk(root_path):
        here = Path(dirpath)
        kept_dirs = []
        for name in sorted(dirnames):
            full = here / name
            if full.is_symlink():
                continue
            kept_dirs.append(name)
            state.dirs.append(_rel(full, root_path))
        dirnames[:] = kept_dirs
        for name in sorted(filenames):
            full = here / name
            if full.is_symlink() or not full.is_file():
                continue
            rel = _rel(full, root_path)
            try:
                state.files[rel] = _sha256_file(full)
            except OSError:
                state.unreadable.append(rel)
    return state


class SnapshotTx:
    """一次写入事务的原子快照与回滚管理器。"""

    def __init__(
        self,
        *,
        snapshot_dir: Path,
        snapshot_id: str,
        command: str,
        created_at: str,
        cwd: Path,
        display_base: Path | None,
        targets: list[dict[str, Any]],
    ) -> None:
        self.snapshot_dir = Path(snapshot_dir)
        self.snapshot_id = snapshot_id
        self.command = command
        self.created_at = created_at
        self._cwd = Path(cwd)
        self._display_base = Path(display_base) if display_base is not None else None
        self._targets = targets
        self.status = STATE_ACTIVE
        self.session_opened = False
        self.session_destroyed_verified: bool | None = None
        self.rolled_back = False
        self.rollback_verified: bool | None = None
        self.mismatch_files: list[str] = []
        self.extra_residual_files: list[str] = []
        self.anomalies: list[dict[str, Any]] = []
        self.manifest_write_error: str | None = None

    # ------------------------------------------------------------------ 创建
    @classmethod
    def create(
        cls,
        *,
        command: str,
        targets: Sequence[TxTarget],
        protected: ProtectedPathSet,
        cwd: Path,
        contract_path: Path,
        env: Mapping[str, str] | None = None,
        now: datetime | None = None,
        root: Path | None = None,
        git_toplevel: Callable[[Path], Path | None] | None = None,
        display_base: Path | None = None,
    ) -> SnapshotTx:
        """解析快照根、建立全部备份并写出 ``manifest.json``（状态 ``ACTIVE``）。

        任何一步失败都会清理本次新建的快照目录并抛出 :class:`SnapshotError`；
        此时尚未修改任何受保护制品。
        """
        moment = now or datetime.now(UTC)
        snapshot_id = f"{moment.astimezone(UTC).strftime('%Y%m%dT%H%M%SZ')}_{command}_{secrets.token_hex(4)}"
        if root is None:
            root = resolve_snapshot_root(
                contract_path=contract_path,
                protected=protected,
                cwd=cwd,
                env=env,
                git_toplevel=git_toplevel,
            )
        # 单次事务目录同样不得落入受保护树（根目录本身已在解析时校验）。
        protected.check(Path(root) / snapshot_id, cache=True)

        snapshot_dir = Path(root) / snapshot_id
        tx = cls(
            snapshot_dir=snapshot_dir,
            snapshot_id=snapshot_id,
            command=command,
            created_at=moment.astimezone().isoformat(timespec="seconds"),
            cwd=cwd,
            display_base=display_base if display_base is not None else Path(contract_path).parent,
            targets=[],
        )
        try:
            snapshot_dir.mkdir(parents=True, exist_ok=False)
            (snapshot_dir / BUILD_TMP_DIR_NAME).mkdir()
            for target in targets:
                tx._targets.append(tx._backup(target))
            tx._write_manifest()
        except OSError as exc:
            tx._discard_snapshot_dir()
            raise SnapshotError(
                "建立写入事务快照失败，未修改任何受保护制品。",
                snapshot_dir=to_posix(snapshot_dir),
                os_error=str(exc),
            ) from exc
        return tx

    def _backup(self, target: TxTarget) -> dict[str, Any]:
        path = Path(target.path)
        backup_dir = BACKUP_DIRS[target.label]
        record: dict[str, Any] = {
            "label": target.label,
            "kind": target.kind,
            "path": path.as_posix(),
            "backup_dir": None,
            "backup": None,
            "files": {},
            "dirs": [],
            "file_count": 0,
        }
        if target.kind == KIND_TREE:
            state = scan_tree(path)
            if state.unreadable:
                raise PermissionError(f"工程树存在不可读文件：{state.unreadable[:3]}")
            destination = self.snapshot_dir / backup_dir
            shutil.copytree(path, destination, symlinks=True)
            record["backup_dir"] = backup_dir
            record["files"] = dict(sorted(state.files.items()))
            record["dirs"] = sorted(state.dirs)
        elif target.kind == KIND_GUARD:
            state = scan_tree(path)
            record["files"] = dict(sorted(state.files.items()))
            record["dirs"] = sorted(state.dirs)
        else:
            data = path.read_bytes()
            backup_path = self.snapshot_dir / backup_dir / target.backup_rel
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            backup_path.write_bytes(data)
            record["backup"] = f"{backup_dir}/{target.backup_rel}"
            record["files"] = {target.backup_rel: hashlib.sha256(data).hexdigest()}
        record["file_count"] = len(record["files"])
        return record

    # ------------------------------------------------------------------ 事务生命周期
    @property
    def build_tmp(self) -> Path:
        """编译临时输出隔离目录（严禁在受保护固件目录下产出 ``build/``）。"""
        return self.snapshot_dir / BUILD_TMP_DIR_NAME

    def mark_session_opened(self) -> None:
        """登记本事务已打开过 EDA 会话（回滚时必须先销毁并复核）。"""
        self.session_opened = True

    def cleanup_guards(self) -> list[str]:
        """提交前清理守护目标（固件工程目录）内新增的文件与空目录，返回被清理的相对路径。"""
        removed: list[str] = []
        for record in self._targets:
            if record["kind"] != KIND_GUARD:
                continue
            removed.extend(self._display(Path(record["path"]) / rel) for rel in _delete_extras(Path(record["path"]), record))
        return removed

    def commit(self) -> dict[str, Any]:
        """标记事务已提交并落盘 ``manifest.json``。"""
        self.status = STATE_COMMITTED
        self.rolled_back = False
        self.rollback_verified = None
        if not self.session_opened:
            # 本事务从未打开 EDA 会话：不存在需要销毁的会话，复核结论恒为成立。
            self.session_destroyed_verified = True
        self._write_manifest()
        return self.status_dict()

    def rollback(
        self,
        *,
        ensure_session_destroyed: Callable[[], bool] | None = None,
    ) -> bool:
        """执行 §5.4 的四步回滚；返回 ``rollback_verified``。"""
        self.rolled_back = True
        self.anomalies = []

        # ① 销毁并复核 EDA 会话：无法确认即不得宣称回滚成功。
        if ensure_session_destroyed is not None:
            self.session_opened = True
            try:
                destroyed = bool(ensure_session_destroyed())
            except Exception as exc:  # noqa: BLE001 - 复核钩子自身崩溃等同「无法确认」
                destroyed = False
                self.anomalies.append(
                    self._anomaly(
                        "eprj3",
                        "",
                        "SESSION_STILL_ACTIVE",
                        None,
                        None,
                        f"会话销毁复核钩子异常：{exc}",
                    )
                )
            self.session_destroyed_verified = destroyed
            if not destroyed and not self.anomalies:
                self.anomalies.append(
                    self._anomaly(
                        "eprj3", "", "SESSION_STILL_ACTIVE", None, None,
                        "无法确认 EDA 会话已彻底销毁（session list 仍存在该会话或桥接无响应）。",
                    )
                )
        elif not self.session_opened:
            self.session_destroyed_verified = True
        else:
            # 打开过会话却没有复核手段：无法确认即按「仍可能存活」如实上报。
            self.session_destroyed_verified = False
            self.anomalies.append(
                self._anomaly(
                    "eprj3", "", "SESSION_STILL_ACTIVE", None, None,
                    "事务打开过 EDA 会话但未提供销毁复核钩子。",
                )
            )

        # ② 全目标增删恢复（恢复失败的文件只登记原因，由 ③ 按磁盘现场统一上报，避免逐文件重复）。
        restore_errors: dict[str, str] = {}
        for record in self._targets:
            self._restore_target(record, restore_errors)

        # ③ 完整路径集合 + 逐文件原始字节 SHA-256 复核。
        mismatched: list[str] = []
        residual: list[str] = []
        for record in self._targets:
            mismatched.extend(self._verify_target(record, restore_errors))

        for anomaly in self.anomalies:
            if anomaly["state"] in ("HASH_MISMATCH", "MISSING", "UNREADABLE"):
                mismatched.append(anomaly["path"])
            elif anomaly["state"] == "EXTRA_RESIDUAL_FILE":
                residual.append(anomaly["path"])

        # ④ 裁决。
        verified = not self.anomalies
        self.rollback_verified = verified
        self.status = STATE_ROLLED_BACK if verified else STATE_ROLLBACK_FAILED
        self.mismatch_files = sorted(dict.fromkeys(mismatched))
        self.extra_residual_files = sorted(dict.fromkeys(residual))
        self._write_manifest()
        return verified

    def integrity_anomalies(self) -> list[dict[str, Any]]:
        """``file_hashes_after.integrity_anomalies``（仅 ``Exit 7`` 场景非空）。"""
        return [dict(item) for item in self.anomalies]

    def status_dict(self) -> dict[str, Any]:
        """返回包络中的 ``SnapshotStatus``。"""
        return {
            "snapshot_id": self.snapshot_id,
            "snapshot_dir": self._display(self.snapshot_dir),
            "created_at": self.created_at,
            "status": self.status,
            "session_destroyed_verified": self.session_destroyed_verified,
            "rolled_back": self.rolled_back,
            "rollback_verified": self.rollback_verified,
            "mismatch_files": list(self.mismatch_files),
            "extra_residual_files": list(self.extra_residual_files),
        }

    # ------------------------------------------------------------------ 恢复与复核
    def _restore_target(self, record: dict[str, Any], restore_errors: dict[str, str]) -> None:
        path = Path(record["path"])
        kind = record["kind"]

        if kind in (KIND_TREE, KIND_GUARD):
            _delete_extras(path, record)
            if kind == KIND_GUARD:
                return
            backup_root = self.snapshot_dir / str(record["backup_dir"])
            for rel in record["files"]:
                destination = path / rel
                try:
                    _restore_file(backup_root / rel, destination)
                except OSError as exc:
                    restore_errors[self._display(destination)] = f"无法用快照覆盖恢复：{exc}"
            return

        backup_path = self.snapshot_dir / str(record["backup"])
        try:
            _restore_file(backup_path, path)
        except OSError as exc:
            restore_errors[self._display(path)] = f"无法用快照覆盖恢复：{exc}"

    def _verify_target(self, record: dict[str, Any], restore_errors: dict[str, str]) -> list[str]:
        """按磁盘现场复核一个目标，登记全部异常并返回异常相对路径。"""
        path = Path(record["path"])
        label = record["label"]
        found: list[str] = []

        if record["kind"] in (KIND_TREE, KIND_GUARD):
            current = scan_tree(path)
            for rel in current.unreadable:
                self._record(found, label, self._display(path / rel), "UNREADABLE", None, None, "恢复后文件不可读。", restore_errors)
            if record["kind"] == KIND_TREE:
                # 守护目标只核对路径集合；文件内容由对应的 file 目标负责。
                for rel, expected in record["files"].items():
                    actual = current.files.get(rel)
                    state = "MISSING" if actual is None else "HASH_MISMATCH" if actual != expected else ""
                    if state:
                        self._record(found, label, self._display(path / rel), state, expected, actual, _STATE_DETAIL[state], restore_errors)
            for rel in sorted(set(current.files) - set(record["files"])):
                self._record(found, label, self._display(path / rel), "EXTRA_RESIDUAL_FILE", None, current.files[rel], "事务期间新增的多余文件无法删除。", restore_errors)
            for rel in sorted(set(current.dirs) - set(record["dirs"])):
                self._record(found, label, self._display(path / rel), "EXTRA_RESIDUAL_FILE", None, None, "事务期间新增的多余目录无法删除（非空）。", restore_errors)
            return found

        expected = next(iter(record["files"].values()), None)
        if not path.is_file():
            state, actual = "MISSING", None
        else:
            try:
                actual = _sha256_file(path)
            except OSError:
                state, actual = "UNREADABLE", None
            else:
                state = "HASH_MISMATCH" if actual != expected else ""
        if state:
            self._record(found, label, self._display(path), state, expected, actual, _STATE_DETAIL[state], restore_errors)
        return found

    def _record(
        self,
        found: list[str],
        label: str,
        display_path: str,
        state: str,
        expected: str | None,
        actual: str | None,
        detail: str,
        restore_errors: dict[str, str],
    ) -> None:
        if display_path in restore_errors:
            detail = f"{restore_errors[display_path]} {detail}".strip()
        self.anomalies.append(self._anomaly(label, display_path, state, expected, actual, detail))
        found.append(display_path)

    # ------------------------------------------------------------------ 辅助
    def _anomaly(
        self,
        label: str,
        display_path: str,
        state: str,
        expected: str | None,
        actual: str | None,
        detail: str,
    ) -> dict[str, Any]:
        return {
            "target": ANOMALY_TARGET[label],
            "path": display_path,
            "state": state,
            "expected_sha256": expected,
            "actual_sha256": actual,
            "detail": detail,
        }

    def _display(self, path: Path) -> str:
        """相对 ``contract_dir``（可表达时）或绝对路径的 POSIX 形式。"""
        resolved = Path(path)
        if self._display_base is not None:
            try:
                return to_posix(resolved.relative_to(self._display_base))
            except ValueError:
                pass
        return resolved.as_posix()

    def manifest_dict(self) -> dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "command": self.command,
            "created_at": self.created_at,
            "status": self.status,
            "hash_mode": "raw_bytes",
            "session": {
                "opened": self.session_opened,
                "destroyed_verified": self.session_destroyed_verified,
            },
            "targets": self._targets,
            "rollback": {
                "rolled_back": self.rolled_back,
                "rollback_verified": self.rollback_verified,
                "mismatch_files": list(self.mismatch_files),
                "extra_residual_files": list(self.extra_residual_files),
                "anomalies": list(self.anomalies),
            },
        }

    def _write_manifest(self) -> None:
        payload = json.dumps(self.manifest_dict(), ensure_ascii=False, indent=2).encode("utf-8")
        target = self.snapshot_dir / MANIFEST_NAME
        temporary = self.snapshot_dir / f"{MANIFEST_NAME}.tmp"
        try:
            temporary.write_bytes(payload)
            os.replace(temporary, target)
            self.manifest_write_error = None
        except OSError as exc:
            # manifest 落盘失败不得掩盖主流程结果：状态在进程内仍然有效，并如实记录。
            self.manifest_write_error = str(exc)

    def _discard_snapshot_dir(self) -> None:
        shutil.rmtree(self.snapshot_dir, ignore_errors=True)


_STATE_DETAIL = {
    "MISSING": "恢复后目标文件缺失。",
    "HASH_MISMATCH": "恢复后文件原始字节 SHA-256 与快照清单不一致。",
    "UNREADABLE": "恢复后目标文件不可读。",
}


def _delete_extras(path: Path, record: Mapping[str, Any]) -> list[str]:
    """删除事务期间新增的多余文件与空目录，返回已删除文件的相对路径。

    删不掉的文件不在这里登记：随后的 ``_verify_target`` 会重新扫描并如实记为 ``EXTRA_RESIDUAL_FILE``。
    """
    current = scan_tree(path)
    removed: list[str] = []
    for rel in sorted(set(current.files) - set(record["files"])):
        full = path / rel
        try:
            _force_writable(full)
            full.unlink()
        except OSError:
            continue
        removed.append(rel)
    # 只清理原始集合之外、且清理后为空的目录（由深到浅）。
    for rel in sorted(set(current.dirs) - set(record["dirs"]), key=lambda item: item.count("/"), reverse=True):
        full = path / rel
        try:
            if full.is_dir() and not any(full.iterdir()):
                full.rmdir()
        except OSError:
            pass
    return removed


def _restore_file(source: Path, destination: Path) -> None:
    """用快照备份按字节覆盖恢复单个文件（先解除只读属性）。"""
    destination.parent.mkdir(parents=True, exist_ok=True)
    _force_writable(destination)
    shutil.copyfile(source, destination)


def _force_writable(path: Path) -> None:
    try:
        mode = path.stat().st_mode
        if not mode & stat.S_IWRITE:
            os.chmod(path, mode | stat.S_IWRITE)
    except OSError:
        pass


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()
