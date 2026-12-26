"""``pincontract sync`` 引擎（``docs/INTERFACES.md`` §2.2）。

- 复用三方状态机识别全部非对齐信号；
- 默认 Dry-Run 产出结构化 changes / conflicts / patches / delegated_plans，受保护制品零写入；
- ``--apply --confirm`` 在原子快照保护下应用 ``board_pins.h`` 最小补丁、执行隔离编译校验、
  推进 ``pin_contract.yaml`` 基线；任一步失败 100% 回滚（Exit 6/7）；
- 双边异值冲突阻断自动覆盖（Exit 3），支持 ``--resolve`` 四种裁决；反向换脚裁决经计划缓存
  委托至 ``pincontract remap --apply --confirm --plan-id``。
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
from ..constraints.rules import (
    DECISION_ALLOW,
    DECISION_BLOCK,
    DECISION_CLARIFY,
    PinContext,
    RuleHit,
    decision_for,
    evaluate_target_pin,
)
from ..contract.errors import (
    InvalidArgumentError,
    ProtectedCachePathError,
    SignalNotFoundError,
)
from ..contract.hashing import (
    contract_content_sha256,
    semantic_file_sha256,
    tree_sha256,
)
from ..contract.init import dump_contract_yaml
from ..contract.loader import Workspace
from ..contract.schema import ensure_valid_contract
from ..contract.state_machine import (
    STATE_BOTH_CONVERGED,
    STATE_CONFLICT_DIVERGED,
    STATE_FW_ONLY_CHANGED,
    STATE_HW_ONLY_CHANGED,
    STATE_ORPHAN_HW,
    SignalSnapshot,
    StateReport,
    compute_states,
)
from ..errors import EdaBridgeUnavailableError, ToolError
from ..exit_codes import (
    APPLY_FAILED_ROLLED_BACK,
    CONFLICT_REQUIRES_RESOLUTION,
    DELEGATED_PLAN_FAILED_AFTER_COMMIT,
    GUARDRAIL_BLOCKED,
    NEEDS_CLARIFICATION,
    OK,
    ROLLBACK_FAILED_CRITICAL,
)
from ..firmware.parser import HeaderDocument, parse_header
from ..firmware.patcher import HeaderPatch, build_header_patch
from ..firmware.verifier import (
    VerificationResult,
    resolve_verifier,
    run_verification,
)
from ..guardrail.core import ACTION_REMAP, GuardrailRequest, evaluate_guardrail
from ..netlist.mcu import extract_mcu_pins
from ..netlist.model import Netlist
from ..netlist.parser import parse_netlist
from ..remap.plan import (
    build_conflict_record,
    generate_plan,
)
from ..tx.plan_cache import atomic_write_json, cache_dir_for, plan_file_for
from ..tx.snapshot import (
    SnapshotTx,
    contract_file_target,
    eprj3_tree_target,
    firmware_file_target,
    firmware_guard_target,
)

SYNC_RECOMMENDATIONS = {
    "ESP32S3_STRAPPING_PIN": "把该信号迁出到非 Strapping 的安全空闲脚；确需使用时由人工在契约 signal.constraints 显式声明 allow_strapping: true。",
    "ESP32S3_SPI_FLASH_RESERVED": "改用未被 Flash 总线占用的空闲 GPIO。",
    "ESP32S3_OCTAL_PSRAM_RESERVED": "改用未被 Octal PSRAM 占用的空闲 GPIO（N16R8 模组 GPIO33~37 不可用）。",
    "ESP32S3_PIN_UNAVAILABLE": "改用模组实际引出的 GPIO。",
    "ESP32S3_INPUT_ONLY_AS_OUTPUT": "输出/双向信号改用支持 OUTPUT 的 GPIO。",
    "ESP32S3_ADC2_WIFI_CONFLICT": "模拟采样改接 ADC1 通道，或关闭 Wi-Fi。",
    "ESP32S3_USB_JTAG_CONFLICT": "确认是否需要内置 USB-Serial/JTAG 下载与调试通道。",
    "ESP32S3_LOCKED_PIN": "该脚已被 locked_pins 锁定，禁止自动重映射。",
    "ESP32S3_POWER_GROUND_LOCKED": "电源/地网络受保护，不能作为信号迁入或迁出。",
    "ORPHAN_SIGNAL": "在 pin_contract.yaml 补登记该信号，或清理对应的孤立网络/宏。",
}
_RESOLVE_SET_PIN_RE = re.compile(r"^set_pin:(GPIO\d+)$")


@dataclass(frozen=True)
class SyncRequest:
    """``pincontract sync`` 的已解析请求。"""

    apply: bool = False
    confirm: bool = False
    resolves: tuple[str, ...] = ()
    verify_mode: str = "auto"
    verify_cmd: str | None = None
    export_netlist: bool = False
    env: dict[str, str] | None = None
    now: datetime | None = None
    cwd: Path | None = None


@dataclass(frozen=True)
class SyncOutcome:
    exit_code: int
    status: str
    writes_performed: bool
    data: dict[str, Any]
    error: dict[str, Any] | None


# 故障注入点（测试 monkeypatch 替换）
def _write_bytes(path: Path, data: bytes) -> None:
    path.write_bytes(data)


def _resolve(request: SyncRequest) -> tuple[bool, bool, dict[str, str]]:
    effective_apply = bool(request.apply and request.confirm)
    parsed: dict[str, str] = {}
    for spec in request.resolves:
        if "=" not in spec:
            raise InvalidArgumentError(
                "--resolve 必须形如 <signal_id>=<use_hw|use_fw_remap|set_pin:GPIOx|abort>。",
                value=spec,
            )
        signal_id, resolution = spec.split("=", 1)
        signal_id = signal_id.strip()
        resolution = resolution.strip()
        if not signal_id or not resolution:
            raise InvalidArgumentError("--resolve 的信号 ID 与裁决选项均不能为空。", value=spec)
        if resolution not in ("use_hw", "use_fw_remap", "abort") and not _RESOLVE_SET_PIN_RE.match(resolution):
            raise InvalidArgumentError(
                "--resolve 裁决选项非法：仅支持 use_hw / use_fw_remap / set_pin:GPIOx / abort。",
                value=spec,
            )
        if signal_id in parsed:
            raise InvalidArgumentError(f"--resolve 重复指定信号 {signal_id!r}。", signal_id=signal_id)
        parsed[signal_id] = resolution
    return effective_apply, False, parsed


def run_sync(
    workspace: Workspace,
    profile: Profile,
    netlist: Netlist,
    header: HeaderDocument,
    request: SyncRequest,
) -> SyncOutcome:
    """执行 ``sync``（Dry-Run 或 Apply）。"""
    if request.export_netlist:
        raise EdaBridgeUnavailableError(
            "--export-netlist 需要 lceda-pro 桥接器（T3.2 生产化尚未落位）；请先手动导出最新 .enet 或移除该参数。"
        )
    effective_apply, _, resolutions = _resolve(request)
    if resolutions:
        known = {str(signal["id"]) for signal in workspace.signals}
        for signal_id in resolutions:
            if signal_id not in known:
                raise SignalNotFoundError(
                    f"--resolve 指向的信号 {signal_id!r} 不在 pin_contract.yaml 基线中。",
                    signal_id=signal_id,
                )
    report = compute_states(workspace, netlist, header, profile)
    hashes_before = workspace.integrity_targets().digest()
    mode = "apply" if effective_apply else "dry_run"
    now = request.now or datetime.now().astimezone()

    # ---- 1) 逐信号处置与安全校验
    changes: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    conflict_unresolved: list[str] = []
    snapshots_by_id: dict[str, SignalSnapshot] = {}
    apply_targets: dict[str, dict[str, Any]] = {}  # signal_id -> {hw_pin, fw_value}
    delegate_tasks: list[dict[str, Any]] = []
    clarify_questions: list[dict[str, Any]] = []
    fw_updates: dict[str, int] = {}

    for snapshot in report.signals:
        if snapshot.state == "ALIGNED":
            continue
        signal = snapshot.signal or {}
        signal_id = snapshot.signal_id
        snapshots_by_id[signal_id] = snapshot
        if snapshot.state == STATE_CONFLICT_DIVERGED and snapshot.from_contract:
            conflicts.append(build_conflict_record(workspace, snapshot))

    for snapshot in report.signals:
        if snapshot.state == "ALIGNED":
            continue
        signal_id = snapshot.signal_id
        signal = snapshot.signal
        state = snapshot.state
        action: str
        safety = _safety_check_for_snapshot(workspace, profile, report, snapshot, header, target_pin=None)
        write_target_pin: str | None = None
        delegate_resolution: str | None = None

        if state == STATE_HW_ONLY_CHANGED:
            action = "PATCH_FW"
            write_target_pin = snapshot.hw_pin
            safety = _safety_check_for_snapshot(workspace, profile, report, snapshot, header, target_pin=snapshot.hw_pin)
        elif state == STATE_BOTH_CONVERGED:
            action = "FAST_FORWARD_BASELINE"
            write_target_pin = snapshot.hw_pin
            safety = _safety_check_for_snapshot(workspace, profile, report, snapshot, header, target_pin=snapshot.hw_pin)
        elif state == STATE_FW_ONLY_CHANGED:
            action = "REPORT_FW_DRIFT_ONLY"
            safety = {"passed": True, "decision": DECISION_ALLOW, "findings": []}
        elif state == STATE_CONFLICT_DIVERGED:
            resolution = resolutions.get(signal_id)
            if resolution is None:
                action = "BLOCK_CONFLICT"
                conflict_unresolved.append(signal_id)
                safety = _safety_check_for_snapshot(workspace, profile, report, snapshot, header, target_pin=snapshot.hw_pin)
            elif resolution == "abort":
                action = "ABORTED"
                safety = _safety_check_for_snapshot(workspace, profile, report, snapshot, header, target_pin=snapshot.hw_pin)
            elif resolution == "use_hw":
                action = "PATCH_FW"
                write_target_pin = snapshot.hw_pin
                safety = _safety_check_for_snapshot(workspace, profile, report, snapshot, header, target_pin=snapshot.hw_pin)
            elif resolution == "use_fw_remap":
                action = "DELEGATE_REMAP"
                target = _fw_pin_number(snapshot)
                delegate_resolution = resolution
                target_pin = f"GPIO{target}" if target is not None else None
                safety = _safety_check_for_snapshot(workspace, profile, report, snapshot, header, target_pin=target_pin)
                if target_pin is not None:
                    delegate_tasks.append({
                        "signal_id": signal_id,
                        "resolution": resolution,
                        "target_pin": target_pin,
                    })
            else:  # set_pin:GPIOx
                action = "DELEGATE_REMAP"
                match = _RESOLVE_SET_PIN_RE.match(resolution)
                assert match is not None
                target_pin = match.group(1)
                delegate_resolution = resolution
                safety = _safety_check_for_snapshot(workspace, profile, report, snapshot, header, target_pin=target_pin)
                delegate_tasks.append({
                    "signal_id": signal_id,
                    "resolution": resolution,
                    "target_pin": target_pin,
                })
        elif state == STATE_ORPHAN_HW:
            action = "SKIP_ORPHAN_HW"
            safety = _safety_check_for_snapshot(
                workspace, profile, report, snapshot, header,
                target_pin=snapshot.hw_pin, include_orphan=True,
            )
        else:  # ORPHAN_FW
            action = "SKIP_ORPHAN_FW"
            safety = _safety_check_for_orphan_fw(workspace, report, snapshot, header)

        change = {
            "signal_id": signal_id,
            "state": state,
            "base_pin": snapshot.base_pin,
            "hw_pin": snapshot.hw_pin,
            "fw_pin": snapshot.fw_pin,
            "action": action,
            "safety_check": safety,
        }
        changes.append(change)

        if action == "PATCH_FW" and snapshot.from_contract:
            assert signal is not None and write_target_pin is not None
            macro = str(signal["fw"]["macro"])
            new_value = _pin_number(write_target_pin)
            if macro in fw_updates and fw_updates[macro] != new_value:
                raise InvalidArgumentError(
                    f"同一批次中多个信号指向同一宏 {macro} 但目标值冲突。", macro=macro
                )
            fw_updates[macro] = new_value
            apply_targets[signal_id] = {"hw_pin": write_target_pin, "fw_value": new_value}
        elif action == "FAST_FORWARD_BASELINE" and snapshot.from_contract:
            assert signal is not None and write_target_pin is not None
            new_value = _pin_number(write_target_pin)
            apply_targets[signal_id] = {"hw_pin": write_target_pin, "fw_value": new_value}
        elif action == "DELEGATE_REMAP" and snapshot.from_contract:
            apply_targets.setdefault(signal_id, {})
            if delegate_resolution:
                apply_targets[signal_id]["delegate_resolution"] = delegate_resolution

        if (
            action in ("PATCH_FW", "FAST_FORWARD_BASELINE", "DELEGATE_REMAP")
            and safety["decision"] == DECISION_CLARIFY
        ):
            clarify_questions.extend(_clarify_questions_for_change(signal_id, safety))

    # ---- 2) 生成固件补丁（若本批次没有 PATCH_FW 则为空）
    patches: list[HeaderPatch] = []
    if fw_updates:
        header_path = workspace.firmware_header
        fw_rel = workspace.relative_to_contract(header_path)
        raw_head = header_path.read_bytes()
        patch = build_header_patch(
            header,
            fw_updates,
            display_file=fw_rel,
            path=header_path,
            has_bom=raw_head.startswith(b"\xef\xbb\xbf"),
        )
        if patch.changes or patch.unified_diff:
            patches.append(patch)

    # ---- 3) 阻断优先级判定（BLOCK > 未裁决冲突 > CLARIFY）
    considered_actions = {"PATCH_FW", "FAST_FORWARD_BASELINE", "DELEGATE_REMAP", "BLOCK_CONFLICT"}
    blocking_changes = [c for c in changes if c["action"] in considered_actions]
    has_block = any(c["safety_check"]["decision"] == DECISION_BLOCK for c in blocking_changes)
    has_clarify = any(c["safety_check"]["decision"] == DECISION_CLARIFY for c in blocking_changes)
    has_pending_write = any(c["action"] in ("PATCH_FW", "FAST_FORWARD_BASELINE") for c in changes)

    base_data = _base_data(
        mode=mode,
        changes=changes,
        conflicts=conflicts,
        clarify_questions=clarify_questions,
        patches=patches,
        hashes_before=hashes_before,
        hashes_after=workspace.integrity_targets().post([]),
    )

    if has_block:
        blocked = [c for c in blocking_changes if c["safety_check"]["decision"] == DECISION_BLOCK]
        return SyncOutcome(
            exit_code=GUARDRAIL_BLOCKED,
            status="blocked",
            writes_performed=False,
            data=base_data,
            error={
                "code": "GUARDRAIL_BLOCKED",
                "message": "存在待同步信号的新引脚命中确定性护栏，已整批阻断且零文件写入。",
                "details": {
                    "blocked_signals": [c["signal_id"] for c in blocked],
                    "rule_ids": sorted({
                        f["rule_id"]
                        for c in blocked
                        for f in c["safety_check"]["findings"]
                        if f.get("rule_id") and f.get("rule_id") != "ORPHAN_SIGNAL"
                    }),
                },
            },
        )
    if conflict_unresolved:
        return SyncOutcome(
            exit_code=CONFLICT_REQUIRES_RESOLUTION,
            status="conflict",
            writes_performed=False,
            data=base_data,
            error={
                "code": "THREE_WAY_CONFLICT",
                "message": "存在未裁决的双边异值冲突，已阻断自动覆盖并等待 --resolve 裁决。",
                "details": {"signal_ids": conflict_unresolved},
            },
        )
    if has_clarify:
        return SyncOutcome(
            exit_code=NEEDS_CLARIFICATION,
            status="needs_clarification",
            writes_performed=False,
            data=base_data,
            error={
                "code": "NEEDS_CLARIFICATION",
                "message": "待同步信号的新引脚触发需人工确认的规则，已停止写入并等待澄清。",
                "details": {"question_ids": [q["question_id"] for q in clarify_questions]},
            },
        )

    # ---- 4) Dry-Run 成功路径
    if not effective_apply:
        delegated_plans: list[dict[str, Any]] = []
        if delegate_tasks and not has_pending_write:
            delegated_plans = _generate_delegated_plans(
                workspace, profile, netlist, header, delegate_tasks, hashes_before, request, now
            )
        data = dict(base_data)
        data["delegated_plans"] = delegated_plans
        return SyncOutcome(
            exit_code=OK,
            status="dry_run",
            writes_performed=False,
            data=data,
            error=None,
        )

    # ---- 5) Apply 路径
    return _apply_sync(
        workspace=workspace,
        profile=profile,
        netlist=netlist,
        header=header,
        report=report,
        request=request,
        mode=mode,
        now=now,
        changes=changes,
        conflicts=conflicts,
        clarify_questions=clarify_questions,
        patches=patches,
        fw_updates=dict(fw_updates),
        apply_targets=apply_targets,
        delegate_tasks=delegate_tasks,
        has_pending_write=has_pending_write,
        hashes_before=hashes_before,
        snapshots_by_id=snapshots_by_id,
    )


# ====================================================================== Apply
def _apply_sync(
    *,
    workspace: Workspace,
    profile: Profile,
    netlist: Netlist,
    header: HeaderDocument,
    report: StateReport,
    request: SyncRequest,
    mode: str,
    now: datetime,
    changes: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    clarify_questions: list[dict[str, Any]],
    patches: list[HeaderPatch],
    fw_updates: dict[str, int],
    apply_targets: dict[str, dict[str, Any]],
    delegate_tasks: list[dict[str, Any]],
    has_pending_write: bool,
    hashes_before: dict[str, Any],
    snapshots_by_id: dict[str, SignalSnapshot],
) -> SyncOutcome:
    env = request.env
    header_path = workspace.firmware_header
    contract_path = workspace.contract_path

    # 5.1 无受保护制品写入（只有委托/跳过/中止）
    if not has_pending_write:
        delegated_plans: list[dict[str, Any]] = []
        if delegate_tasks:
            precheck_plan_cache(workspace, env)
            delegated_plans = _generate_delegated_plans(
                workspace, profile, netlist, header, delegate_tasks, hashes_before, request, now
            )
        data = _base_data(
            mode=mode,
            changes=changes,
            conflicts=conflicts,
            clarify_questions=clarify_questions,
            patches=patches,
            hashes_before=hashes_before,
            hashes_after=workspace.integrity_targets().post([]),
        )
        data["delegated_plans"] = delegated_plans
        return SyncOutcome(exit_code=OK, status="applied", writes_performed=False, data=data, error=None)

    # 5.2 写前预检：工具链可用性 + 委托计划缓存配置（任何失败均零写入）
    resolve_verifier(
        verify_mode=request.verify_mode,
        verify_cmd=request.verify_cmd,
        firmware_project_dir=workspace.firmware_project_dir,
        header_path=header_path,
        build_tmp=None,
        stub_include_dir=_stub_include_dir(),
        env=env,
    )
    if delegate_tasks:
        precheck_plan_cache(workspace, env)

    # 5.3 建立原子快照
    targets = [
        eprj3_tree_target(workspace.eprj3_project_dir),
        firmware_file_target(header_path, workspace.firmware_project_dir),
        contract_file_target(contract_path),
    ]
    if workspace.firmware_project_dir is not None and workspace.firmware_project_dir.is_dir():
        targets.append(firmware_guard_target(workspace.firmware_project_dir))
    tx = SnapshotTx.create(
        command="sync",
        targets=targets,
        protected=workspace.protected,
        cwd=request.cwd or workspace.contract_dir,
        contract_path=contract_path,
        env=env,
        now=now,
        display_base=workspace.contract_dir,
    )

    def fail_rollback(
        code: str,
        message: str,
        *,
        compile_result: VerificationResult | None = None,
        applied_patches: list[HeaderPatch] | None = None,
        details: dict[str, Any] | None = None,
    ) -> SyncOutcome:
        verified = tx.rollback()
        after = workspace.integrity_targets().post([] if verified else tx.integrity_anomalies())
        data = _base_data(
            mode=mode,
            changes=changes,
            conflicts=conflicts,
            clarify_questions=clarify_questions,
            patches=applied_patches if applied_patches is not None else patches,
            hashes_before=hashes_before,
            hashes_after=after,
        )
        data["snapshot"] = tx.status_dict()
        data["compile_verification"] = compile_result.to_data_dict() if compile_result is not None else None
        data["baseline_updated"] = False
        if verified:
            return SyncOutcome(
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
        return SyncOutcome(
            exit_code=ROLLBACK_FAILED_CRITICAL,
            status="error",
            writes_performed=True,
            data=data,
            error={
                "code": "ROLLBACK_FAILED_CRITICAL",
                "message": "写入失败且回滚验签未通过，需人工按快照恢复。",
                "details": {
                    **dict(details or {}),
                    "snapshot_dir": tx.status_dict()["snapshot_dir"],
                },
            },
        )

    compile_result: VerificationResult | None = None
    try:
        # 5.4 应用头文件补丁
        if patches:
            patch = patches[0]
            payload_text = patch.patched_text
            if patch.has_bom:
                payload = b"\xef\xbb\xbf" + payload_text.encode("utf-8")
            else:
                payload = payload_text.encode("utf-8")
            _write_bytes(header_path, payload)

        # 5.5 隔离编译/语法校验
        verifier = resolve_verifier(
            verify_mode=request.verify_mode,
            verify_cmd=request.verify_cmd,
            firmware_project_dir=workspace.firmware_project_dir,
            header_path=header_path,
            build_tmp=tx.build_tmp,
            stub_include_dir=_stub_include_dir(),
            env=env,
        )
        compile_result = run_verification(
            verifier,
            cwd=workspace.firmware_project_dir or header_path.parent,
            env=env,
        )
        if not compile_result.passed:
            return fail_rollback(
                "COMPILE_VERIFICATION_FAILED",
                f"固件编译/语法校验失败（exit_code={compile_result.exit_code}）。",
                compile_result=compile_result,
                details={"verify_mode": compile_result.mode},
            )

        # 5.6 写后复核：已同步/快进信号的三方必须对齐
        patched_header = parse_header(header_path)
        mismatches: list[str] = []
        for signal_id, target in apply_targets.items():
            if "hw_pin" not in target:
                continue
            macro = str(snapshots_by_id[signal_id].signal["fw"]["macro"])  # type: ignore[index]
            definition = patched_header.by_name().get(macro)
            expected = int(target["fw_value"])
            if definition is None or definition.value != expected:
                mismatches.append(f"{signal_id}:{macro}")
        if mismatches:
            return fail_rollback(
                "SYNC_VERIFICATION_FAILED",
                f"补丁后固件宏与目标引脚不一致：{', '.join(mismatches)}。",
                compile_result=compile_result,
                details={"mismatched": mismatches},
            )

        # 5.7 推进基线
        updated_text = _build_updated_contract(
            workspace=workspace,
            header=header,
            patched_header=patched_header,
            apply_targets=apply_targets,
            persisted_signals={k: v for k, v in apply_targets.items() if "hw_pin" in v},
            netlist=netlist,
            now=now,
        )
        try:
            _write_bytes(contract_path, updated_text.encode("utf-8"))
        except OSError as exc:
            return fail_rollback(
                "BASELINE_WRITE_FAILED",
                f"写入 pin_contract.yaml 失败：{exc}",
                compile_result=compile_result,
                details={"os_error": str(exc)},
            )

        # 5.8 提交事务
        snapshot = tx.commit()
        raw_after = workspace.integrity_targets().digest()
        post_after = workspace.integrity_targets().post([])
        data = _base_data(
            mode=mode,
            changes=changes,
            conflicts=conflicts,
            clarify_questions=clarify_questions,
            patches=patches,
            hashes_before=hashes_before,
            hashes_after=post_after,
        )
        data["snapshot"] = snapshot
        data["compile_verification"] = compile_result.to_data_dict()
        data["baseline_updated"] = True
        data["delegated_plans"] = []

        if delegate_tasks:
            failures: list[dict[str, Any]] = []
            plans: list[dict[str, Any]] = []
            try:
                netlist2 = parse_netlist(workspace.netlist_path)
                header2 = parse_header(header_path)
                report2 = compute_states(workspace, netlist2, header2, profile)
            except Exception as exc:  # noqa: BLE001 - 提交后失败统一走 Exit 8
                for task in delegate_tasks:
                    failures.append({
                        "signal_id": task["signal_id"],
                        "resolution": task["resolution"],
                        "stage": "input_hashes",
                        "code": "INTERNAL_ERROR",
                        "message": f"提交后重读工程失败：{exc}",
                    })
                netlist2 = None
            if netlist2 is not None:
                for task in delegate_tasks:
                    try:
                        guardrail_data = evaluate_guardrail(
                            workspace,
                            profile,
                            netlist2,
                            GuardrailRequest(
                                action=ACTION_REMAP,
                                signal_id=task["signal_id"],
                                to_pin=task["target_pin"],
                            ),
                            hashes_before=raw_after,
                            hashes_after=raw_after,
                        )
                        generated = generate_plan(
                            workspace,
                            profile,
                            netlist2,
                            header2,
                            signal_id=task["signal_id"],
                            target_pin=task["target_pin"],
                            request_text=None,
                            hashes=raw_after,
                            report=report2,
                            guardrail_result=guardrail_data,
                            persist=False,
                            env=env,
                            now=now,
                            check_conflict=False,
                        )
                    except Exception as exc:  # noqa: BLE001
                        failures.append(_delegated_failure(task, "generate", exc))
                        continue
                    try:
                        target_file = _persist_delegated_plan(workspace, generated, env)
                    except Exception as exc:  # noqa: BLE001
                        failures.append(_delegated_failure(task, "persist", exc))
                        continue
                    plans.append({
                        "signal_id": task["signal_id"],
                        "plan_id": generated.plan_id,
                        "plan_file": target_file.as_posix(),
                        "next_command": (
                            f"pincontract remap --apply --confirm --plan-id {generated.plan_id}"
                        ),
                    })
            data["delegated_plans"] = plans
            if failures:
                data["delegated_plan_failures"] = failures
                return SyncOutcome(
                    exit_code=DELEGATED_PLAN_FAILED_AFTER_COMMIT,
                    status="error",
                    writes_performed=True,
                    data=data,
                    error={
                        "code": "DELEGATED_PLAN_FAILED_AFTER_COMMIT",
                        "message": "固件与基线已提交，但至少一项委托换脚计划生成或落盘失败。",
                        "details": {"contract_path": contract_path.as_posix()},
                    },
                )
        return SyncOutcome(exit_code=OK, status="applied", writes_performed=True, data=data, error=None)
    except Exception as exc:  # noqa: BLE001 - 任意写盘/校验异常一律触发回滚，绝不留半成品
        code = getattr(exc, "code", None) if isinstance(exc, ToolError) else None
        message = getattr(exc, "message", None) if isinstance(exc, ToolError) else str(exc)
        return fail_rollback(
            str(code or "APPLY_FAILED"),
            f"写入事务失败：{message or exc}",
            compile_result=compile_result,
            details={"exception_type": type(exc).__name__, "message": str(exc)},
        )


# ====================================================================== 安全检查
def _safety_check_for_snapshot(
    workspace: Workspace,
    profile: Profile,
    report: StateReport,
    snapshot: SignalSnapshot,
    header: HeaderDocument,
    *,
    target_pin: str | None,
    include_orphan: bool = False,
) -> dict[str, Any]:
    signal = snapshot.signal or {}
    constraints = signal.get("constraints") or {}
    netlist_file = workspace.relative_to_contract(workspace.netlist_path)
    header_file = workspace.relative_to_contract(workspace.firmware_header)
    ctx = PinContext(
        mcu_pin=target_pin,
        net=str(signal.get("hw", {}).get("net")) if signal else snapshot.hw_net,
        bus=str(signal.get("bus", "GPIO")) if signal else "GPIO",
        role=str(signal.get("role", "BIDIR")) if signal else "BIDIR",
        signal_id=snapshot.signal_id,
        locked_pins=frozenset(workspace.locked_pins),
        signal_locked=bool(constraints.get("locked")),
        allow_strapping=bool(constraints.get("allow_strapping")),
        adc_required=bool(constraints.get("adc_required")),
        wifi_enabled=workspace.wifi_enabled,
        power_nets=frozenset(workspace.power_nets),
    )
    hits: list[RuleHit] = evaluate_target_pin(profile, ctx) if target_pin else []
    findings: list[dict[str, Any]] = []
    if include_orphan:
        findings.append(_orphan_finding(workspace, report, snapshot, header))
    for index, hit in enumerate(hits, start=1 + len(findings)):
        findings.append({
            "finding_id": f"FND-{index:03d}",
            "severity": hit.severity,
            "category": hit.category,
            "signal_id": snapshot.signal_id,
            "rule_id": hit.rule_id,
            "message": hit.message,
            "hw_anchor": _hw_anchor(netlist_file, snapshot, target_pin, ctx.net),
            "fw_anchor": _fw_anchor(header_file, snapshot, header),
            "datasheet_ref": hit.datasheet_section,
            "recommendation": SYNC_RECOMMENDATIONS.get(hit.rule_id, "按约束库规则调整引脚分配。"),
        })
    if include_orphan and not hits:
        decision = DECISION_ALLOW
    else:
        decision = decision_for(hits) if hits else DECISION_ALLOW
    # ORPHAN_SIGNAL 本身不产生护栏动作；findings 中保留它供诊断。
    return {
        "passed": decision == DECISION_ALLOW,
        "decision": decision,
        "findings": findings,
    }


def _safety_check_for_orphan_fw(
    workspace: Workspace,
    report: StateReport,
    snapshot: SignalSnapshot,
    header: HeaderDocument,
) -> dict[str, Any]:
    return {
        "passed": True,
        "decision": DECISION_ALLOW,
        "findings": [_orphan_finding(workspace, report, snapshot, header)],
    }


def _orphan_finding(
    workspace: Workspace,
    report: StateReport,
    snapshot: SignalSnapshot,
    header: HeaderDocument,
) -> dict[str, Any]:
    if snapshot.state == STATE_ORPHAN_HW:
        message = (
            f"MCU 引脚 {snapshot.hw_pin} 上的网络 {snapshot.hw_net} 未登记进基线（漏定义）。"
            if snapshot.from_contract is False
            else f"信号 {snapshot.signal_id} 在硬件上存在但缺少固件宏。"
        )
    else:
        message = (
            f"固件宏 {snapshot.fw_macro}（{snapshot.fw_pin}）未登记进基线，硬件上无对应绑定。"
            if snapshot.from_contract is False
            else f"信号 {snapshot.signal_id} 固件宏存在但硬件网络缺失。"
        )
    return {
        "finding_id": "FND-001",
        "severity": "P1",
        "category": "ORPHAN_SIGNAL",
        "signal_id": snapshot.signal_id,
        "rule_id": "ORPHAN_SIGNAL",
        "message": message,
        "hw_anchor": _hw_anchor(
            workspace.relative_to_contract(workspace.netlist_path),
            snapshot,
            snapshot.hw_pin,
            snapshot.hw_net,
        ),
        "fw_anchor": _fw_anchor(
            workspace.relative_to_contract(workspace.firmware_header), snapshot, header
        ),
        "datasheet_ref": None,
        "recommendation": SYNC_RECOMMENDATIONS["ORPHAN_SIGNAL"],
    }


def _hw_anchor(
    netlist_file: str,
    snapshot: SignalSnapshot,
    mcu_pin: str | None,
    net: str | None,
) -> dict[str, Any] | None:
    if mcu_pin is None and net is None:
        return None
    endpoints = (
        sorted(snapshot.hw_mcu_pin.endpoints, key=lambda item: item.encode("utf-8"))
        if snapshot.hw_mcu_pin is not None and snapshot.hw_mcu_pin.gpio == mcu_pin
        else []
    )
    return {"file": netlist_file, "mcu_pin": mcu_pin, "net": net, "endpoints": endpoints}


def _fw_anchor(
    header_file: str, snapshot: SignalSnapshot, header: HeaderDocument
) -> dict[str, Any] | None:
    macro = snapshot.fw_macro
    if macro is None:
        return None
    definition = snapshot.fw_macro_def or header.by_name().get(macro)
    return {
        "file": header_file,
        "macro": macro,
        "line": definition.line if definition is not None else None,
        "value": definition.value if definition is not None else None,
    }


def _clarify_questions_for_change(signal_id: str, safety: Mapping[str, Any]) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    seen: set[str] = set()
    for finding in safety.get("findings") or []:
        rule_id = str(finding.get("rule_id") or "")
        if rule_id in seen:
            continue
        action = "CLARIFY" if rule_id == "ESP32S3_USB_JTAG_CONFLICT" else None
        if action is None:
            continue
        seen.add(rule_id)
        questions.append({
            "question_id": f"q_{signal_id}_{rule_id.lower()}",
            "prompt": f"{finding.get('message')} 请确认是否继续使用该引脚，或改用其他合法空闲脚。",
            "options": ["确认继续使用该引脚", "改用其他引脚（运行 remap 预览查看候选）", "中止"],
        })
    return questions


# ====================================================================== 基线推进
def _build_updated_contract(
    *,
    workspace: Workspace,
    header: HeaderDocument,
    patched_header: HeaderDocument,
    apply_targets: Mapping[str, Mapping[str, Any]],
    persisted_signals: Mapping[str, Mapping[str, Any]],
    netlist: Netlist,
    now: datetime,
) -> str:
    document = copy.deepcopy(workspace.document)
    by_id = {str(signal["id"]): signal for signal in document["signals"]}
    mcu_pins = {
        pin.net: pin for pin in extract_mcu_pins(netlist, workspace.mcu_designator)
    }
    for signal_id, target in persisted_signals.items():
        signal = by_id[signal_id]
        hw_pin = str(target["hw_pin"])
        fw_value = int(target["fw_value"])
        signal["hw"]["mcu_pin"] = hw_pin
        pin = mcu_pins.get(str(signal["hw"]["net"]))
        if pin is not None:
            if "pad_number" in signal["hw"] or pin.pin_number:
                signal["hw"]["pad_number"] = pin.pin_number
            signal["hw"]["endpoints"] = sorted(pin.endpoints, key=lambda item: item.encode("utf-8"))
        signal["fw"]["value"] = fw_value
        macro = str(signal["fw"]["macro"])
        definition = patched_header.by_name().get(macro)
        if definition is not None and definition.style:
            signal["fw"]["style"] = definition.style

    document["baseline"]["confirmed_at"] = now.isoformat(timespec="seconds")
    document["baseline"]["confirmed_by"] = "cli:sync"
    hashes = document["baseline"]["hashes"]
    hashes["eprj3_tree_sha256"] = tree_sha256(workspace.eprj3_project_dir, semantic=True)
    hashes["netlist_sha256"] = semantic_file_sha256(workspace.netlist_path)
    hashes["firmware_header_sha256"] = semantic_file_sha256(workspace.firmware_header)
    content_hash = contract_content_sha256(document)
    hashes["contract_content_sha256"] = content_hash
    ensure_valid_contract(document)
    text = dump_contract_yaml(document)
    reloaded = yaml.safe_load(text)
    if not isinstance(reloaded, dict):
        raise TypeError("基线序列化回读结果不是映射对象。")
    ensure_valid_contract(reloaded)
    if contract_content_sha256(reloaded) != content_hash:
        raise RuntimeError("基线序列化后 contract_content_sha256 不自洽。")
    return text


# ====================================================================== 委托计划
def precheck_plan_cache(workspace: Workspace, env: Mapping[str, str] | None) -> Path:
    return cache_dir_for(
        contract_path=workspace.contract_path,
        protected=workspace.protected,
        env=env,
    )


def _persist_delegated_plan(workspace: Workspace, generated, env: Mapping[str, str] | None) -> Path:
    target_file = plan_file_for(
        contract_path=workspace.contract_path,
        plan_id=generated.plan_id,
        protected=workspace.protected,
        env=env,
    )
    if workspace.protected.find_overlap(target_file) is not None:
        raise ProtectedCachePathError(
            "最终计划文件路径与受保护制品路径重叠，拒绝写入计划缓存。",
            candidate=target_file.as_posix(),
        )
    atomic_write_json(target_file, generated.plan_json)
    return target_file


def _generate_delegated_plans(
    workspace: Workspace,
    profile: Profile,
    netlist: Netlist,
    header: HeaderDocument,
    tasks: list[dict[str, Any]],
    hashes: Mapping[str, Any],
    request: SyncRequest,
    now: datetime,
) -> list[dict[str, Any]]:
    plans: list[dict[str, Any]] = []
    report = compute_states(workspace, netlist, header, profile)
    for task in tasks:
        signal_id = task["signal_id"]
        target_pin = task["target_pin"]
        guardrail_data = evaluate_guardrail(
            workspace,
            profile,
            netlist,
            GuardrailRequest(action=ACTION_REMAP, signal_id=signal_id, to_pin=target_pin),
            hashes_before=hashes,
            hashes_after=hashes,
        )
        generated = generate_plan(
            workspace,
            profile,
            netlist,
            header,
            signal_id=signal_id,
            target_pin=target_pin,
            request_text=None,
            hashes=hashes,
            report=report,
            guardrail_result=guardrail_data,
            persist=False,
            env=request.env,
            now=now,
            check_conflict=False,
        )
        target_file = _persist_delegated_plan(workspace, generated, request.env)
        plans.append({
            "signal_id": signal_id,
            "plan_id": generated.plan_id,
            "plan_file": target_file.as_posix(),
            "next_command": f"pincontract remap --apply --confirm --plan-id {generated.plan_id}",
        })
    return plans


def _delegated_failure(task: Mapping[str, Any], stage: str, exc: Exception) -> dict[str, Any]:
    code = getattr(exc, "code", None) or (
        "PLAN_CACHE_IO_ERROR" if isinstance(exc, OSError) else "PLAN_GENERATE_ERROR"
    )
    if isinstance(exc, ProtectedCachePathError):
        code = "PROTECTED_CACHE_PATH"
    return {
        "signal_id": task["signal_id"],
        "resolution": task["resolution"],
        "stage": stage,
        "code": str(code),
        "message": str(getattr(exc, "message", exc)),
    }


# ====================================================================== 辅助
def _base_data(
    *,
    mode: str,
    changes: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    clarify_questions: list[dict[str, Any]],
    patches: list[HeaderPatch],
    hashes_before: Mapping[str, Any],
    hashes_after: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "mode": mode,
        "changes": changes,
        "conflicts": conflicts,
        "clarification_questions": clarify_questions,
        "delegated_plans": [],
        "patches": [patch.to_data_dict() for patch in patches],
        "compile_verification": None,
        "snapshot": None,
        "baseline_updated": False,
        "file_hashes_before": dict(hashes_before),
        "file_hashes_after": dict(hashes_after),
    }


def _fw_pin_number(snapshot: SignalSnapshot) -> int | None:
    if snapshot.fw_macro_def is not None and snapshot.fw_macro_def.value is not None:
        return int(snapshot.fw_macro_def.value)
    if snapshot.signal is not None:
        try:
            return int(snapshot.signal["fw"]["value"])
        except (KeyError, TypeError, ValueError):
            return None
    return None


def _pin_number(pin: str) -> int:
    match = re.match(r"^GPIO(\d+)$", pin)
    if match is None:
        raise InvalidArgumentError(f"引脚名必须是 GPIOx，实际为 {pin!r}。", pin=pin)
    return int(match.group(1))


def _stub_include_dir() -> Path | None:
    candidate = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "stub_include"
    return candidate if candidate.is_dir() else None


__all__ = [
    "SyncOutcome",
    "SyncRequest",
    "precheck_plan_cache",
    "run_sync",
]
