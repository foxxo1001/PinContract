"""``pincontract init`` 基线初始化引擎（``docs/INTERFACES.md`` §2.5，v1.2 写入契约）。

- 目标基线**不存在**（新建模式）：写出初始基线并返回 ``Exit 0`` / ``status: "applied"`` /
  ``writes_performed: true``，绝不修改 ``.eprj3`` 与固件。这是**唯一不经 ``--apply --confirm`` 的写入**：
  没有既有基线可破坏、没有前状态可快照（``snapshot: null``），以**临时文件 + 同目录原子 rename** 落盘。
  写盘失败 → 删除临时文件、保证目标路径不存在 → ``Exit 1``（``cleanup_verified: true``）；
  清理失败（残留临时文件或半成品目标）→ ``Exit 7``（``integrity_anomalies`` 记 ``EXTRA_RESIDUAL_FILE``）。
  新建模式不建快照、不返回 ``Exit 6``。
- 目标基线**已存在**且未同时传 ``--force --confirm``：拒绝覆盖、零写入，``Exit 10``
  （``CONTRACT_ALREADY_EXISTS``）。
- 目标基线**已存在**且同时传 ``--force --confirm``：先为旧基线建快照再覆写；写盘失败按原始字节
  SHA-256 回滚，验签通过 ``Exit 6``，验签失败 ``Exit 7``。
- ``--output`` 与受保护制品路径集合重叠时立即拒绝且零写入（``PROTECTED_OUTPUT_PATH``）。
"""

from __future__ import annotations

import copy
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from ..errors import ToolError
from ..exit_codes import (
    APPLY_FAILED_ROLLED_BACK,
    INTERNAL_ERROR,
    OK,
    ROLLBACK_FAILED_CRITICAL,
)
from ..netlist.parser import discover_netlist
from ..tx.snapshot import SnapshotTx, contract_file_target
from .builder import (
    BaselineBuild,
    BaselineBuildRequest,
    build_baseline_document,
    detect_firmware_project_dir,
)
from .digest import IntegrityTargets
from .errors import (
    ConstraintsNotFoundError,
    ContractAlreadyExistsError,
    ContractSerializationError,
    FirmwareHeaderNotFoundError,
    InvalidArgumentError,
    InvalidEprj3EntryPathError,
    InvalidNetlistPathError,
)
from .hashing import contract_content_sha256, sha256_hex
from .loader import DEFAULT_CONSTRAINTS_DIR, EPRJ3_SUFFIX, config_dir_for
from .paths import ProtectedPathSet, resolve_cwd, to_posix
from .schema import ensure_valid_contract

DEFAULT_CONTRACT_NAME = "pin_contract.yaml"
CONTRACT_SUFFIXES = (".yaml", ".yml")


@dataclass(frozen=True)
class InitRequest:
    """``pincontract init`` 的已解析请求（字符串参数按 CWD 基准解析）。"""

    cwd: Path
    eprj3: str | None = None
    firmware_header: str | None = None
    profile: str | None = None
    netlist: str | None = None
    constraints_dir: str | None = None
    mcu_designator: str = "U1"
    output: str | None = None
    force: bool = False
    confirm: bool = False
    now: datetime | None = None
    env: dict[str, str] | None = None
    git_toplevel: Callable[[Path], Path | None] | None = None


@dataclass(frozen=True)
class InitOutcome:
    """``init`` 的命令结果（由 CLI 层包装为统一 JSON 包络）。"""

    exit_code: int
    status: str
    writes_performed: bool
    data: dict[str, Any]
    error: dict[str, Any] | None
    protected: ProtectedPathSet | None = None


# ---------------------------------------------------------------------------- 注入点（故障注入测试替换）
def _write_bytes(path: Path, data: bytes) -> None:
    path.write_bytes(data)


def _replace(source: Path, target: Path) -> None:
    os.replace(source, target)


def _remove(path: Path) -> None:
    path.unlink(missing_ok=True)


def _temp_path_for(target: Path) -> Path:
    return target.with_name(f".{target.name}.{os.getpid()}.tmp")


# ---------------------------------------------------------------------------- 入口
def run_init(request: InitRequest) -> InitOutcome:
    """执行 ``init``，把确定性异常映射为文档规定的退出码。"""
    try:
        return _run_init(request)
    except ToolError as exc:
        return InitOutcome(
            exit_code=exc.exit_code,
            status="error",
            writes_performed=False,
            data=_minimal_data(exc),
            error=exc.to_error(),
        )
    except OSError as exc:
        return InitOutcome(
            exit_code=INTERNAL_ERROR,
            status="error",
            writes_performed=False,
            data={},
            error={"code": "INTERNAL_ERROR", "message": f"未捕获的文件系统异常：{exc}", "details": {}},
        )


def _run_init(request: InitRequest) -> InitOutcome:
    cwd = resolve_cwd(request.cwd)
    now = request.now or datetime.now().astimezone()

    eprj3_path = _require_eprj3(cwd, request.eprj3)
    profile = _require_profile(request.profile)
    constraints_dir = (cwd / (request.constraints_dir or DEFAULT_CONSTRAINTS_DIR)).resolve()
    _require_profile_file(constraints_dir, profile)
    header_path = _require_firmware_header(cwd, request.firmware_header)
    netlist_path = _resolve_netlist(cwd, request.netlist, eprj3_path)
    contract_path = _resolve_contract_path(cwd, request.output)
    contract_dir = contract_path.parent

    firmware_project_dir = detect_firmware_project_dir(header_path, contract_dir)
    protected = ProtectedPathSet.build(
        eprj3_path=eprj3_path,
        netlist_path=netlist_path,
        firmware_header=header_path,
        firmware_project_dir=firmware_project_dir,
        constraints_dir=constraints_dir,
        config_dir=config_dir_for(constraints_dir),
    )
    protected.check(contract_path)

    target_exists = contract_path.is_file()
    if target_exists and not (request.force and request.confirm):
        raise ContractAlreadyExistsError(
            "目标 pin_contract.yaml 已存在；覆盖需同时传 --force --confirm。",
            resolved=to_posix(contract_path),
        )

    targets = IntegrityTargets(
        eprj3_project_dir=eprj3_path.parent,
        netlist_path=netlist_path,
        firmware_header=header_path,
        contract_path=None,
    )
    digest_before = targets.digest()

    build = build_baseline_document(
        BaselineBuildRequest(
            eprj3_path=eprj3_path,
            netlist_path=netlist_path,
            firmware_header_path=header_path,
            contract_dir=contract_dir,
            mcu_designator=(request.mcu_designator or "U1").strip() or "U1",
            profile=profile,
            confirmed_at=_iso_timestamp(now),
        )
    )
    text = _finalize_document(build.document)
    written = IntegrityTargets(
        eprj3_project_dir=targets.eprj3_project_dir,
        netlist_path=targets.netlist_path,
        firmware_header=targets.firmware_header,
        contract_path=contract_path,
    )
    if target_exists:
        digest_before = written.digest()
        return _overwrite_existing(
            request=request, contract_path=contract_path, text=text, build=build,
            protected=protected, cwd=cwd, before=digest_before, after=written, now=now,
        )
    return _write_new(
        contract_path=contract_path, text=text, build=build,
        before=digest_before, after=written, untouched=targets,
    )


# ---------------------------------------------------------------------------- 新建模式
def _write_new(
    *,
    contract_path: Path,
    text: str,
    build: BaselineBuild,
    before: dict[str, Any],
    after: IntegrityTargets,
    untouched: IntegrityTargets,
) -> InitOutcome:
    """临时文件 + 同目录原子 rename；失败先清理再如实报告（不建快照、不返回 Exit 6）。"""
    temporary = _temp_path_for(contract_path)
    try:
        _write_bytes(temporary, text.encode("utf-8"))
        _replace(temporary, contract_path)
    except OSError as exc:
        return _new_write_failure(
            exc=exc, contract_path=contract_path, temporary=temporary,
            build=build, before=before, after=after, untouched=untouched,
        )
    return InitOutcome(
        exit_code=OK,
        status="applied",
        writes_performed=True,
        data=_success_data(contract_path, False, build, None, before, after.post([])),
        error=None,
    )


def _new_write_failure(
    *,
    exc: OSError,
    contract_path: Path,
    temporary: Path,
    build: BaselineBuild,
    before: dict[str, Any],
    after: IntegrityTargets,
    untouched: IntegrityTargets,
) -> InitOutcome:
    residuals: list[Path] = []
    for path in (temporary, contract_path):
        if path.exists():
            try:
                _remove(path)
            except OSError:
                pass
        if path.exists():
            residuals.append(path)

    if not residuals:
        # 清理已验证：临时文件不存在、目标路径不存在，磁盘与写前 100% 一致。
        return InitOutcome(
            exit_code=INTERNAL_ERROR,
            status="error",
            writes_performed=False,
            data=_success_data(contract_path, False, build, None, before, untouched.post([])),
            error={
                "code": "INIT_WRITE_FAILED",
                "message": "写出 pin_contract.yaml 失败；临时文件已清理，目标路径不存在。",
                "details": {
                    "cleanup_verified": True,
                    "target_path": to_posix(contract_path),
                    "os_error": str(exc),
                },
            },
        )

    anomalies = [
        {
            "target": "contract",
            "path": to_posix(path),
            "state": "EXTRA_RESIDUAL_FILE",
            "expected_sha256": None,
            "actual_sha256": _safe_sha(path),
            "detail": "init 新建写盘失败后残留的临时文件或半成品目标，需人工清理。",
        }
        for path in residuals
    ]
    return InitOutcome(
        exit_code=ROLLBACK_FAILED_CRITICAL,
        status="error",
        writes_performed=True,
        data=_success_data(contract_path, False, build, None, before, after.post(anomalies)),
        error={
            "code": "ROLLBACK_FAILED_CRITICAL",
            "message": "写出 pin_contract.yaml 失败且清理未完成，存在残留文件，需人工清理。",
            "details": {
                "cleanup_verified": False,
                "target_path": to_posix(contract_path),
                "residual_paths": [to_posix(path) for path in residuals],
                "os_error": str(exc),
            },
        },
    )


# ---------------------------------------------------------------------------- 覆盖模式
def _overwrite_existing(
    *,
    request: InitRequest,
    contract_path: Path,
    text: str,
    build: BaselineBuild,
    protected: ProtectedPathSet,
    cwd: Path,
    before: dict[str, Any],
    after: IntegrityTargets,
    now: datetime,
) -> InitOutcome:
    tx = SnapshotTx.create(
        command="init",
        targets=[contract_file_target(contract_path)],
        protected=protected,
        cwd=cwd,
        contract_path=contract_path,
        env=request.env,
        now=now,
        git_toplevel=request.git_toplevel,
    )
    temporary = _temp_path_for(contract_path)
    try:
        _write_bytes(temporary, text.encode("utf-8"))
        _replace(temporary, contract_path)
    except OSError as exc:
        if temporary.exists():
            _remove(temporary)
        verified = tx.rollback()
        anomalies = [] if verified else tx.integrity_anomalies()
        data = _success_data(contract_path, True, build, tx.status_dict(), before, after.post(anomalies))
        if verified:
            return InitOutcome(
                exit_code=APPLY_FAILED_ROLLED_BACK,
                status="rolled_back",
                writes_performed=False,
                data=data,
                error={
                    "code": "APPLY_WRITE_FAILED",
                    "message": "覆写 pin_contract.yaml 失败，已按原始字节 SHA-256 完整回滚。",
                    "details": {"os_error": str(exc)},
                },
            )
        return InitOutcome(
            exit_code=ROLLBACK_FAILED_CRITICAL,
            status="error",
            writes_performed=True,
            data=data,
            error={
                "code": "ROLLBACK_FAILED_CRITICAL",
                "message": "覆写失败且回滚验签未通过，需人工按快照恢复。",
                "details": {"snapshot_dir": to_posix(tx.snapshot_dir), "os_error": str(exc)},
            },
        )

    snapshot = tx.commit()
    return InitOutcome(
        exit_code=OK,
        status="applied",
        writes_performed=True,
        data=_success_data(contract_path, True, build, snapshot, before, after.post([])),
        error=None,
    )


# ---------------------------------------------------------------------------- 参数校验
def _require_eprj3(cwd: Path, value: str | None) -> Path:
    if not value:
        raise InvalidEprj3EntryPathError("--eprj3 必填，且必须指向 .eprj3 入口文件。", argument="--eprj3")
    entry = (cwd / value).resolve()
    if not entry.is_file() or entry.suffix.lower() != EPRJ3_SUFFIX:
        raise InvalidEprj3EntryPathError(
            "--eprj3 必须指向存在的 .eprj3 入口文件（拒收目录或其他扩展名）。",
            argument="--eprj3",
            value=value,
            resolved=to_posix(entry),
        )
    return entry


def _require_profile(value: str | None) -> str:
    if not value or not value.strip():
        raise InvalidArgumentError("--profile 必填，用于关联 configs/mcu/<profile>.yaml。", argument="--profile")
    return value.strip()


def _require_profile_file(constraints_dir: Path, profile: str) -> None:
    profile_file = constraints_dir / f"{profile}.yaml"
    if not profile_file.is_file():
        raise ConstraintsNotFoundError(
            "找不到芯片约束 profile 文件。", profile=profile, resolved=to_posix(profile_file)
        )


def _require_firmware_header(cwd: Path, value: str | None) -> Path:
    if not value:
        raise FirmwareHeaderNotFoundError(
            "--firmware-header 必填，且必须指向 ESP-IDF board_pins.h。", argument="--firmware-header"
        )
    header = (cwd / value).resolve()
    if not header.is_file():
        raise FirmwareHeaderNotFoundError(
            "--firmware-header 指向的文件不存在或不是常规文件。",
            argument="--firmware-header",
            value=value,
            resolved=to_posix(header),
        )
    return header


def _resolve_netlist(cwd: Path, value: str | None, eprj3_path: Path) -> Path:
    if value:
        candidate = (cwd / value).resolve()
        if not candidate.is_file() or candidate.suffix.lower() != ".enet":
            raise InvalidNetlistPathError(
                "--netlist 必须指向存在的 .enet 网表文件。",
                argument="--netlist",
                value=value,
                resolved=to_posix(candidate),
            )
        return candidate
    return discover_netlist(eprj3_path)


def _resolve_contract_path(cwd: Path, value: str | None) -> Path:
    output = (value or DEFAULT_CONTRACT_NAME).strip() or DEFAULT_CONTRACT_NAME
    contract_path = (cwd / output).resolve()
    if contract_path.suffix.lower() not in CONTRACT_SUFFIXES:
        raise InvalidArgumentError("--output 必须指向 .yaml/.yml 基线文件。", argument="--output", value=output)
    if not contract_path.parent.is_dir():
        raise InvalidArgumentError(
            "--output 的父目录不存在，拒绝隐式创建目录。", argument="--output", resolved=to_posix(contract_path)
        )
    return contract_path


# ---------------------------------------------------------------------------- 文档落盘
def _finalize_document(document: dict[str, Any]) -> str:
    """序列化并回读自检，确保写入磁盘的 YAML 与内存基线逐字段一致。"""
    draft = copy.deepcopy(document)
    hashes = draft["baseline"]["hashes"]
    content_hash = hashes.get("contract_content_sha256") or contract_content_sha256(draft)
    hashes["contract_content_sha256"] = content_hash
    text = dump_contract_yaml(draft)
    reloaded = yaml.safe_load(text)
    if not isinstance(reloaded, dict):
        raise ContractSerializationError("基线 YAML 回读结果不是映射对象。")
    ensure_valid_contract(reloaded)
    if contract_content_sha256(reloaded) != content_hash:
        raise ContractSerializationError(
            "基线 YAML 序列化后 contract_content_sha256 不自洽。",
            expected=content_hash,
            actual=contract_content_sha256(reloaded),
        )
    return text


def dump_contract_yaml(document: Mapping[str, Any]) -> str:
    """确定性 YAML 序列化：保留插入顺序、允许中文、块状风格、LF 换行。"""
    return yaml.safe_dump(
        dict(document), allow_unicode=True, sort_keys=False, default_flow_style=False, width=4096
    )


def _success_data(
    contract_path: Path,
    overwritten: bool,
    build: BaselineBuild,
    snapshot: dict[str, Any] | None,
    digest_before: dict[str, Any],
    digest_after: dict[str, Any],
) -> dict[str, Any]:
    return {
        "contract_path": to_posix(contract_path),
        "overwritten": overwritten,
        "signals_bound": build.signals_bound,
        "unmatched_hw_pins": list(build.unmatched_hw_pins),
        "unmatched_fw_macros": list(build.unmatched_fw_macros),
        "baseline_hashes": dict(build.baseline_hashes),
        "snapshot": snapshot,
        "file_hashes_before": digest_before,
        "file_hashes_after": digest_after,
    }


def _minimal_data(exc: ToolError) -> dict[str, Any]:
    if isinstance(exc, ContractAlreadyExistsError):
        return {"contract_path": exc.details.get("resolved")}
    return {}


def _iso_timestamp(moment: datetime) -> str:
    current = moment if moment.tzinfo is not None else moment.astimezone()
    return current.isoformat(timespec="seconds")


def _safe_sha(path: Path) -> str | None:
    try:
        return sha256_hex(path.read_bytes())
    except OSError:  # pragma: no cover - 不可读残留
        return None
