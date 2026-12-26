"""``pincontract remap`` 引擎（``docs/INTERFACES.md`` §2.3）。

- 预览模式：产出确定性 Plan 与 ``plan_id``（委托 :mod:`src.tools.remap.plan`）；
- 执行模式：加载计划 → 校验 ``plan_id`` / ``input_hashes`` → 写前 Guardrail 二次硬拦截 →
  原子快照 → ``lceda-pro`` 无头换脚与重开校验 → 固件补丁与编译校验 → 基线推进；
  任一步失败按快照 100% 原子回滚（Exit 6/7）。
"""

from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from ..constraints.loader import Profile
from ..contract.digest import raw_digests_equal
from ..contract.errors import InvalidArgumentError, SignalNotFoundError
from ..contract.hashing import (
    contract_content_sha256,
    semantic_file_sha256,
    tree_sha256,
)
from ..contract.init import dump_contract_yaml
from ..contract.loader import Workspace
from ..contract.schema import ensure_valid_contract
from ..contract.state_machine import compute_states
from ..errors import IntegrityMismatchError, ToolError
from ..exit_codes import (
    APPLY_FAILED_ROLLED_BACK,
    OK,
    ROLLBACK_FAILED_CRITICAL,
)
from ..firmware.parser import HeaderDocument, parse_header
from ..firmware.patcher import build_header_patch
from ..firmware.verifier import (
    VerificationResult,
    resolve_verifier,
    run_verification,
)
from ..guardrail.core import ACTION_REMAP, GuardrailRequest, run_guardrail
from ..lceda import EdaExecutor, default_executor
from ..netlist.model import Netlist
from ..tx.snapshot import (
    KIND_FILE,
    SnapshotTx,
    TxTarget,
    contract_file_target,
    eprj3_tree_target,
    firmware_file_target,
    firmware_guard_target,
)
from .plan import (
    LoadedPlan,
    RemapPreviewOutcome,
    load_plan_for_apply,
    preview_remap,
)

VERIFY_MODES = ("auto", "idf_build", "syntax_only")
EXPECTED_UNROUTED_LABEL = "待布线（Expected Unrouted）"
_GPIO_RE = re.compile(r"^GPIO\d+$")


@dataclass(frozen=True)
class RemapRequest:
    """``pincontract remap`` 的已解析请求（预览与执行参数必须互斥）。"""

    signal: str | None = None
    request: str | None = None
    target_pin: str | None = None
    apply: bool = False
    confirm: bool = False
    plan_id: str | None = None
    plan_file: str | None = None
    headless: bool = False
    verify_mode: str = "auto"
    verify_cmd: str | None = None
    lceda_bin: str | None = None
    env: dict[str, str] | None = None
    now: datetime | None = None
    cwd: Path | None = None
    executor: EdaExecutor | None = None


@dataclass(frozen=True)
class RemapOutcome:
    exit_code: int
    status: str
    writes_performed: bool
    data: dict[str, Any]
    error: dict[str, Any] | None


# 故障注入点（测试 monkeypatch 替换）
def _write_bytes(path: Path, data: bytes) -> None:
    path.write_bytes(data)


def validate_remap_args(request: RemapRequest) -> None:
    """预览与执行两组互斥参数的 CLI 契约校验（非法即 Exit 10）。"""
    if request.apply:
        if not request.confirm:
            raise InvalidArgumentError("执行模式必须同时传 --apply --confirm --plan-id。")
        if not request.plan_id:
            raise InvalidArgumentError("执行模式必须同时传 --apply --confirm --plan-id。")
        if request.signal is not None or request.request is not None or request.target_pin is not None:
            raise InvalidArgumentError(
                "执行模式禁止同时传入 --signal / --request / --target-pin（防止确认执行时篡改预览意图）。"
            )
        if request.verify_mode not in VERIFY_MODES:
            raise InvalidArgumentError(
                f"--verify-mode 必须属于 {list(VERIFY_MODES)}，实际为 {request.verify_mode!r}。"
            )
        return
    if request.plan_id is not None or request.plan_file is not None or request.confirm:
        raise InvalidArgumentError("预览模式禁止传入 --plan-id / --plan-file / --confirm。")
    if not request.signal:
        raise InvalidArgumentError("预览模式必填 --signal <signal_id>。")
    if request.verify_mode != "auto" or request.headless:
        raise InvalidArgumentError("--verify-mode / --headless 仅适用于 --apply 执行模式。")


def run_remap(
    workspace: Workspace,
    profile: Profile,
    netlist: Netlist,
    header: HeaderDocument,
    request: RemapRequest,
) -> RemapOutcome:
    """执行 ``remap`` 预览或确认写回。"""
    validate_remap_args(request)
    if not request.apply:
        return _run_preview(workspace, profile, netlist, header, request)
    return _run_apply(workspace, profile, netlist, header, request)


# ====================================================================== 预览
def _run_preview(
    workspace: Workspace,
    profile: Profile,
    netlist: Netlist,
    header: HeaderDocument,
    request: RemapRequest,
) -> RemapOutcome:
    targets = workspace.integrity_targets()
    hashes_before = targets.digest()
    assert request.signal is not None
    target_pin = request.target_pin or "auto"
    outcome: RemapPreviewOutcome = preview_remap(
        workspace,
        profile,
        netlist,
        header,
        signal_id=request.signal,
        target_pin=target_pin,
        request_text=request.request,
        hashes_before=hashes_before,
        hashes_after=hashes_before,
        env=request.env,
        now=request.now,
    )
    after = targets.digest()
    if not raw_digests_equal(hashes_before, after):
        raise IntegrityMismatchError(
            "remap 预览期间受保护制品的原始字节哈希发生变化（工具应只读），结果不可信。"
        )
    return RemapOutcome(
        exit_code=outcome.exit_code,
        status=outcome.status,
        writes_performed=False,
        data=outcome.data,
        error=outcome.error,
    )


# ====================================================================== 执行
def _run_apply(
    workspace: Workspace,
    profile: Profile,
    netlist: Netlist,
    header: HeaderDocument,
    request: RemapRequest,
) -> RemapOutcome:
    assert request.plan_id is not None
    env = request.env
    now = request.now or datetime.now().astimezone()
    header_path = workspace.firmware_header
    contract_path = workspace.contract_path
    targets = workspace.integrity_targets()
    hashes_before = targets.digest()

    loaded: LoadedPlan = load_plan_for_apply(
        workspace,
        profile,
        plan_id=request.plan_id,
        plan_file=request.plan_file,
        current_hashes=hashes_before,
        env=env,
    )
    plan = loaded.plan
    signal_id = str(plan["signal_id"])
    snapshot_state = compute_states(workspace, netlist, header, profile).by_id(signal_id)
    if snapshot_state is None:
        raise SignalNotFoundError(
            f"计划中的信号 {signal_id!r} 不在当前基线中。", signal_id=signal_id
        )

    # 写前 Guardrail 二次硬拦截
    guardrail_outcome = run_guardrail(
        workspace,
        profile,
        netlist,
        GuardrailRequest(action=ACTION_REMAP, signal_id=signal_id, to_pin=str(plan["to_pin"])),
        hashes_before=hashes_before,
    )
    guardrail_data = dict(guardrail_outcome.data)
    if guardrail_outcome.exit_code != 0:
        shell = _remap_apply_shell(
            mode="apply",
            hashes_before=hashes_before,
            hashes_after=targets.post([]),
        )
        shell["guardrail_result"] = guardrail_data
        return RemapOutcome(
            exit_code=guardrail_outcome.exit_code,
            status=guardrail_outcome.status,
            writes_performed=False,
            data=shell,
            error=guardrail_outcome.error,
        )

    # 写前预检：EDA 桥接可用性 + 固件校验工具链（失败均零写入）
    executor: EdaExecutor = request.executor or default_executor(request.lceda_bin)
    executor.preflight()
    resolve_verifier(
        verify_mode=request.verify_mode,
        verify_cmd=request.verify_cmd,
        firmware_project_dir=workspace.firmware_project_dir,
        header_path=header_path,
        build_tmp=None,
        stub_include_dir=_stub_include_dir(),
        env=env,
    )

    # 建立原子快照（含 .eprj3 树、固件、基线以及位于工程树外的网表文件）
    tx_targets = [
        eprj3_tree_target(workspace.eprj3_project_dir),
        firmware_file_target(header_path, workspace.firmware_project_dir),
        contract_file_target(contract_path),
    ]
    if workspace.firmware_project_dir is not None and workspace.firmware_project_dir.is_dir():
        tx_targets.append(firmware_guard_target(workspace.firmware_project_dir))
    try:
        workspace.netlist_path.relative_to(workspace.eprj3_project_dir)
    except ValueError:
        tx_targets.append(
            TxTarget(
                label="eprj3",
                path=workspace.netlist_path,
                kind=KIND_FILE,
                backup_rel=f"netlist/{workspace.netlist_path.name}",
            )
        )
    tx = SnapshotTx.create(
        command="remap",
        targets=tx_targets,
        protected=workspace.protected,
        cwd=request.cwd or workspace.contract_dir,
        contract_path=contract_path,
        env=env,
        now=now,
        display_base=workspace.contract_dir,
    )

    eda_data: dict[str, Any] | None = None
    fw_result: VerificationResult | None = None
    patch_applied = False

    def fail_rollback(
        code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> RemapOutcome:
        verified = tx.rollback(ensure_session_destroyed=executor.ensure_sessions_destroyed)
        after = targets.post([] if verified else tx.integrity_anomalies())
        data = _remap_apply_shell(mode="apply", hashes_before=hashes_before, hashes_after=after)
        data.update({
            "plan_id": loaded.plan_id,
            "plan_file": loaded.plan_file.as_posix(),
            "plan": plan,
            "guardrail_result": guardrail_data,
            "eda_execution": eda_data,
            "fw_verification": _fw_verification_dict(fw_result, patched=False),
            "snapshot": tx.status_dict(),
            "baseline_updated": False,
        })
        if verified:
            return RemapOutcome(
                exit_code=APPLY_FAILED_ROLLED_BACK,
                status="rolled_back",
                writes_performed=False,
                data=data,
                error={
                    "code": code,
                    "message": message + " 已按原始字节 SHA-256 完整回滚。",
                    "details": dict(details or {}),
                },
            )
        return RemapOutcome(
            exit_code=ROLLBACK_FAILED_CRITICAL,
            status="error",
            writes_performed=True,
            data=data,
            error={
                "code": "ROLLBACK_FAILED_CRITICAL",
                "message": "换脚失败且回滚验签未通过，需人工按快照恢复。",
                "details": {
                    **dict(details or {}),
                    "snapshot_dir": tx.status_dict()["snapshot_dir"],
                },
            },
        )

    try:
        # 1) EDA 无头换脚 + 重开校验
        try:
            eda_data = executor.execute(
                workspace,
                plan,
                headless=bool(request.headless),
                report_dir=tx.snapshot_dir,
            )
        except ToolError:
            raise
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "code", None) or "EDA_EXECUTION_FAILED"
            return fail_rollback(
                str(code),
                f"EDA 换脚执行失败：{exc}",
                details={"exception_type": type(exc).__name__, "message": str(exc)},
            )
        validation_error = _validate_eda_execution(eda_data)
        if validation_error is not None:
            return fail_rollback(
                "EDA_VERIFICATION_FAILED",
                f"EDA 重开校验未通过：{validation_error}",
                details={"reason": validation_error},
            )

        # 2) 固件补丁 + 编译校验
        fresh_header = parse_header(header_path)
        affected_fw = plan.get("affected_fw") or {}
        macro = str(affected_fw["macro"])
        new_value = int(affected_fw["new_value"])
        fw_rel = workspace.relative_to_contract(header_path)
        raw_head = header_path.read_bytes()
        patch = build_header_patch(
            fresh_header,
            {macro: new_value},
            display_file=fw_rel,
            path=header_path,
            has_bom=raw_head.startswith(b"\xef\xbb\xbf"),
        )
        if patch.changes and patch.unified_diff:
            payload = patch.patched_text
            data_bytes = (
                b"\xef\xbb\xbf" + payload.encode("utf-8")
                if patch.has_bom
                else payload.encode("utf-8")
            )
            _write_bytes(header_path, data_bytes)
            patch_applied = True

        verifier = resolve_verifier(
            verify_mode=request.verify_mode,
            verify_cmd=request.verify_cmd,
            firmware_project_dir=workspace.firmware_project_dir,
            header_path=header_path,
            build_tmp=tx.build_tmp,
            stub_include_dir=_stub_include_dir(),
            env=env,
        )
        fw_result = run_verification(
            verifier,
            cwd=workspace.firmware_project_dir or header_path.parent,
            env=env,
        )
        if not fw_result.passed:
            return fail_rollback(
                "COMPILE_VERIFICATION_FAILED",
                f"固件编译/语法校验失败（exit_code={fw_result.exit_code}）。",
                details={"verify_mode": fw_result.mode},
            )

        # 3) 推进基线
        updated_text = _build_updated_contract(
            workspace=workspace,
            plan=plan,
            header_path=header_path,
            now=now,
        )
        try:
            _write_bytes(contract_path, updated_text.encode("utf-8"))
        except OSError as exc:
            return fail_rollback(
                "BASELINE_WRITE_FAILED",
                f"写入 pin_contract.yaml 失败：{exc}",
                details={"os_error": str(exc)},
            )

        # 4) 提交事务
        snapshot = tx.commit()
        post = targets.post([])
        data = _remap_apply_shell(mode="apply", hashes_before=hashes_before, hashes_after=post)
        data.update({
            "plan_id": loaded.plan_id,
            "plan_file": loaded.plan_file.as_posix(),
            "plan": plan,
            "guardrail_result": guardrail_data,
            "eda_execution": eda_data,
            "fw_verification": _fw_verification_dict(fw_result, patched=patch_applied),
            "snapshot": snapshot,
            "baseline_updated": True,
        })
        return RemapOutcome(
            exit_code=OK,
            status="applied",
            writes_performed=True,
            data=data,
            error=None,
        )
    except Exception as exc:  # noqa: BLE001 - 任意异常一律触发原子回滚
        code = getattr(exc, "code", None) if isinstance(exc, ToolError) else None
        message = getattr(exc, "message", None) if isinstance(exc, ToolError) else str(exc)
        return fail_rollback(
            str(code or "APPLY_FAILED"),
            f"换脚写入事务失败：{message or exc}",
            details={"exception_type": type(exc).__name__, "message": str(exc)},
        )


# ====================================================================== 校验与数据
def _validate_eda_execution(data: Any) -> str | None:
    if not isinstance(data, Mapping):
        return "eda_execution 不是对象"
    verification = data.get("netlist_verification")
    if not isinstance(verification, Mapping):
        return "缺少 netlist_verification"
    for key in (
        "old_pin_disconnected",
        "new_pin_connected",
        "other_endpoints_unchanged",
        "unrelated_tracks_unchanged",
    ):
        if verification.get(key) is not True:
            return f"netlist_verification.{key} 不为 true"
    erc = data.get("erc_check")
    if not isinstance(erc, Mapping) or erc.get("passed") is not True:
        return "erc_check.passed 不为 true"
    pcb = data.get("pcb_check")
    if not isinstance(pcb, Mapping) or pcb.get("passed") is not True:
        return "pcb_check.passed 不为 true"
    ratsnest = pcb.get("expected_unrouted_ratsnest")
    if not isinstance(ratsnest, list) or not ratsnest:
        return "缺少 expected_unrouted_ratsnest 标记"
    for item in ratsnest:
        if not isinstance(item, Mapping) or item.get("label") != EXPECTED_UNROUTED_LABEL:
            return "expected_unrouted_ratsnest[].label 不是「待布线（Expected Unrouted）」"
    return None


def _fw_verification_dict(
    result: VerificationResult | None, *, patched: bool
) -> dict[str, Any] | None:
    if result is None:
        return None
    payload = result.to_data_dict()
    return {
        "patched": bool(patched),
        "mode": payload["mode"],
        "command": payload["command"],
        "exit_code": payload["exit_code"],
        "passed": payload["passed"],
        "log_excerpt": payload["log_excerpt"],
    }


def _remap_apply_shell(
    *, mode: str, hashes_before: Mapping[str, Any], hashes_after: Mapping[str, Any]
) -> dict[str, Any]:
    return {
        "mode": mode,
        "plan_id": None,
        "plan_file": None,
        "conflicts": [],
        "guardrail_result": {},
        "plan": None,
        "eda_execution": None,
        "fw_verification": None,
        "snapshot": None,
        "baseline_updated": False,
        "file_hashes_before": dict(hashes_before),
        "file_hashes_after": dict(hashes_after),
    }


def _build_updated_contract(
    *,
    workspace: Workspace,
    plan: Mapping[str, Any],
    header_path: Path,
    now: datetime,
) -> str:
    document = copy.deepcopy(workspace.document)
    signal_id = str(plan["signal_id"])
    by_id = {str(signal["id"]): signal for signal in document["signals"]}
    if signal_id not in by_id:
        raise InvalidArgumentError(f"基线中不存在信号 {signal_id!r}。", signal_id=signal_id)
    signal = by_id[signal_id]
    to_pin = str(plan["to_pin"])
    new_value = int((plan.get("affected_fw") or {})["new_value"])
    signal["hw"]["mcu_pin"] = to_pin
    if "pad_number" in signal["hw"]:
        signal["hw"]["pad_number"] = None
    signal["fw"]["value"] = new_value
    style = (plan.get("affected_fw") or {}).get("style")
    if style:
        signal["fw"]["style"] = style

    document["baseline"]["confirmed_at"] = now.isoformat(timespec="seconds")
    document["baseline"]["confirmed_by"] = "cli:remap"
    hashes = document["baseline"]["hashes"]
    hashes["eprj3_tree_sha256"] = tree_sha256(workspace.eprj3_project_dir, semantic=True)
    hashes["netlist_sha256"] = semantic_file_sha256(workspace.netlist_path)
    hashes["firmware_header_sha256"] = semantic_file_sha256(header_path)
    content_hash = contract_content_sha256(document)
    hashes["contract_content_sha256"] = content_hash
    ensure_valid_contract(document)
    text = dump_contract_yaml(document)
    reloaded = yaml.safe_load(text)
    if not isinstance(reloaded, dict):
        raise InvalidArgumentError("基线序列化回读结果不是映射对象。")
    ensure_valid_contract(reloaded)
    if contract_content_sha256(reloaded) != content_hash:
        raise InvalidArgumentError("基线序列化后 contract_content_sha256 不自洽。")
    return text


def _stub_include_dir() -> Path | None:
    candidate = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "stub_include"
    return candidate if candidate.is_dir() else None


__all__ = [
    "RemapOutcome",
    "RemapRequest",
    "run_remap",
    "validate_remap_args",
]
