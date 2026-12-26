"""基线覆写的事务快照（``docs/INTERFACES.md`` §2.5 + §5.4 落点子集）。

``pincontract init`` 只可能覆写 ``pin_contract.yaml`` 这一个受保护制品，因此本模块的
快照范围就锁定为该文件：写前拷贝到 ``<SNAPSHOT_ROOT>/<ts>_init_<8hex>/contract_backup/``，
写失败时按原始字节 SHA-256 验签恢复。完整的 ``.eprj3``/固件多目标快照由 T2.2 的
``src/tools/tx/`` 负责，与本模块共用同一套落点解析规则。
"""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .errors import ProtectedCachePathError, SnapshotError
from .hashing import HASH_MODE_RAW_BYTES
from .paths import ProtectedPathSet, to_posix

SNAPSHOT_DIR_NAME = ".pincontract_snapshots"
SNAPSHOT_ENV_VAR = "PINCONTRACT_SNAPSHOT_DIR"
STATE_COMMITTED = "COMMITTED"
STATE_ROLLED_BACK = "ROLLED_BACK"
STATE_ROLLBACK_FAILED = "ROLLBACK_FAILED"


@dataclass
class SnapshotRecord:
    """``SnapshotStatus``（§2.5）的软件表示。"""

    snapshot_id: str
    snapshot_dir: str
    created_at: str
    status: str
    session_destroyed_verified: bool | None = None
    rolled_back: bool = False
    rollback_verified: bool | None = None
    mismatch_files: list[str] = field(default_factory=list)
    extra_residual_files: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "snapshot_dir": self.snapshot_dir,
            "created_at": self.created_at,
            "status": self.status,
            "session_destroyed_verified": self.session_destroyed_verified,
            "rolled_back": self.rolled_back,
            "rollback_verified": self.rollback_verified,
            "mismatch_files": list(self.mismatch_files),
            "extra_residual_files": list(self.extra_residual_files),
        }


class ContractSnapshot:
    """单文件（``pin_contract.yaml``）事务快照。"""

    def __init__(
        self,
        *,
        snapshot_dir: Path,
        record: SnapshotRecord,
        target_path: Path,
        backup_path: Path,
        original_sha256: str,
    ) -> None:
        self.snapshot_dir = snapshot_dir
        self.record = record
        self.target_path = target_path
        self.backup_path = backup_path
        self.original_sha256 = original_sha256

    @property
    def manifest_path(self) -> Path:
        return self.snapshot_dir / "manifest.json"

    def to_status(self) -> dict[str, Any]:
        """返回快照状态对象（``data.snapshot``）。"""
        return self.record.to_dict()

    def commit(self) -> None:
        """标记事务已提交并落盘 manifest。"""
        self.record.status = STATE_COMMITTED
        self.record.rolled_back = False
        self.record.rollback_verified = None
        self._write_manifest()

    def restore(self) -> bool:
        """用备份覆盖目标并逐字节验签；返回是否 100% 还原。"""
        self.record.rolled_back = True
        try:
            data = self.backup_path.read_bytes()
            self.target_path.write_bytes(data)
        except OSError as exc:
            self.record.status = STATE_ROLLBACK_FAILED
            self.record.rollback_verified = False
            self.record.mismatch_files = [to_posix(self.target_path)]
            self.record.extra_residual_files = []
            self._write_manifest(extra={"restore_error": str(exc)})
            return False

        from .hashing import sha256_hex

        restored_sha = sha256_hex(self.target_path.read_bytes())
        verified = restored_sha == self.original_sha256
        self.record.rollback_verified = verified
        self.record.status = STATE_ROLLED_BACK if verified else STATE_ROLLBACK_FAILED
        self.record.mismatch_files = [] if verified else [to_posix(self.target_path)]
        self._write_manifest()
        return verified

    def write_manifest(self) -> None:
        """公开的 manifest 落盘入口（供创建阶段与测试使用）。"""
        self._write_manifest()

    def _write_manifest(self, extra: dict[str, Any] | None = None) -> None:
        manifest: dict[str, Any] = {
            "snapshot_id": self.record.snapshot_id,
            "command": "init",
            "created_at": self.record.created_at,
            "status": self.record.status,
            "hash_mode": HASH_MODE_RAW_BYTES,
            "targets": [
                {
                    "path": to_posix(self.target_path),
                    "sha256": self.original_sha256,
                }
            ],
            "backed_up": [to_posix(self.backup_path)],
            "rollback": {
                "rolled_back": self.record.rolled_back,
                "rollback_verified": self.record.rollback_verified,
                "mismatch_files": list(self.record.mismatch_files),
                "extra_residual_files": list(self.record.extra_residual_files),
            },
        }
        if extra:
            manifest.update(extra)
        try:
            self.manifest_path.write_bytes(
                json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
            )
        except OSError:
            # manifest 落盘失败不应掩盖主流程结果：状态在进程内仍然有效
            pass


def resolve_snapshot_root(
    *,
    protected: ProtectedPathSet,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> Path:
    """按 §5.4 顺序解析事务快照根目录，并对受保护路径做硬拦截。"""
    environment = os.environ if env is None else env
    workspace_root = Path(cwd).resolve() / SNAPSHOT_DIR_NAME

    if protected.find_overlap(workspace_root) is None:
        return workspace_root

    configured = environment.get(SNAPSHOT_ENV_VAR)
    if configured:
        configured_root = Path(configured)
        if not configured_root.is_absolute():
            raise ProtectedCachePathError(
                f"{SNAPSHOT_ENV_VAR} 仅接受绝对路径。",
                value=configured,
            )
        if protected.find_overlap(configured_root) is None:
            return configured_root
        raise ProtectedCachePathError(
            "配置的快照目录与受保护制品路径重叠，拒绝执行且零写入。",
            value=configured,
        )

    cache_root = _system_cache_root(environment) / "PinContract" / "snapshots"
    if protected.find_overlap(cache_root) is None:
        return cache_root
    raise ProtectedCachePathError(
        "系统缓存快照目录与受保护制品路径重叠，拒绝执行且零写入。",
        value=to_posix(cache_root),
    )


def create_contract_snapshot(
    *,
    contract_path: Path,
    protected: ProtectedPathSet,
    cwd: Path,
    env: dict[str, str] | None = None,
    now: datetime | None = None,
) -> ContractSnapshot:
    """为已存在的 ``pin_contract.yaml`` 建立写前快照。"""
    from .hashing import raw_file_sha256

    target = Path(contract_path)
    root = resolve_snapshot_root(protected=protected, cwd=cwd, env=env)
    timestamp = (now or datetime.now().astimezone()).astimezone().strftime("%Y%m%dT%H%M%SZ")
    snapshot_id = f"{timestamp}_init_{secrets.token_hex(4)}"
    snapshot_dir = root / snapshot_id
    backup_dir = snapshot_dir / "contract_backup"
    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup_path = backup_dir / target.name
        original_sha = raw_file_sha256(target)
        backup_path.write_bytes(target.read_bytes())
    except OSError as exc:
        raise SnapshotError(
            "建立 pin_contract.yaml 写前快照失败。",
            snapshot_dir=to_posix(snapshot_dir),
            os_error=str(exc),
        ) from exc

    record = SnapshotRecord(
        snapshot_id=snapshot_id,
        snapshot_dir=to_posix(snapshot_dir),
        created_at=(now or datetime.now().astimezone()).isoformat(timespec="seconds"),
        status=STATE_COMMITTED,
        session_destroyed_verified=None,
        rolled_back=False,
        rollback_verified=None,
    )
    snapshot = ContractSnapshot(
        snapshot_dir=snapshot_dir,
        record=record,
        target_path=target,
        backup_path=backup_path,
        original_sha256=original_sha,
    )
    snapshot._write_manifest()
    return snapshot


def _system_cache_root(env: dict[str, str]) -> Path:
    local_app_data = env.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data)
    xdg_cache = env.get("XDG_CACHE_HOME")
    if xdg_cache:
        return Path(xdg_cache)
    home = env.get("HOME") or env.get("USERPROFILE")
    if home:
        return Path(home) / ".cache"
    return Path.home() / ".cache"
