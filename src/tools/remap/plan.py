"""``remap`` Plan 生成、确定性 ``plan_id`` 与计划缓存校验（``docs/INTERFACES.md`` §2.3 / §5.4）。

- ``plan_id`` 仅由精确投影的 ``plan_canonical`` 计算（排除 rationale / request_text / candidate_pins /
  timestamp / duration_ms 等展示字段）；
- 计划文件落盘在受保护制品树之外的独立计划缓存目录；
- 执行前重算 ``plan_canonical`` 并校验 ``input_hashes`` 四项摘要未变，防止计划被篡改或过期。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ..constraints.loader import Profile
from ..contract.digest import raw_digests_equal
from ..contract.errors import InvalidArgumentError, SignalNotFoundError
from ..contract.hashing import canonical_json_sha256
from ..contract.loader import Workspace
from ..contract.state_machine import (
    STATE_CONFLICT_DIVERGED,
    SignalSnapshot,
    StateReport,
    compute_states,
)
from ..firmware.parser import HeaderDocument
from ..firmware.patcher import build_header_patch
from ..guardrail.core import (
    ACTION_REMAP,
    GuardrailRequest,
    evaluate_guardrail,
    run_guardrail,
)
from ..netlist.model import Netlist
from ..tx.plan_cache import atomic_write_json, plan_file_for, read_plan_file
from .errors import (
    PlanCorruptError,
    PlanNotFoundError,
    PlanTamperedError,
    StalePlanInputChangedError,
)

PLAN_SCHEMA_VERSION = "1.0"
PLAN_HASH_KEYS = (
    "contract_sha256",
    "eprj3_tree_sha256",
    "netlist_sha256",
    "firmware_header_sha256",
)
ALLOWED_RESOLUTIONS = ["use_hw", "use_fw_remap", "set_pin:GPIOx", "abort"]


@dataclass(frozen=True)
class GeneratedPlan:
    """一个已计算（并可选落盘）的换脚计划。"""

    plan: dict[str, Any]
    plan_id: str
    plan_sha256: str
    canonical: dict[str, Any]
    plan_file: Path | None
    plan_json: dict[str, Any]


# ---------------------------------------------------------------------- 冲突记录
def build_conflict_record(
    workspace: Workspace, snapshot: SignalSnapshot
) -> dict[str, Any]:
    """构造 ``ConflictRecord``（INTERFACES §2.2 / §2.3 共用）。"""
    signal = snapshot.signal or {}
    hw_entry = signal.get("hw") or {}
    fw_entry = signal.get("fw") or {}
    endpoints: list[str]
    if snapshot.hw_mcu_pin is not None:
        endpoints = sorted(snapshot.hw_mcu_pin.endpoints, key=lambda item: item.encode("utf-8"))
    else:
        endpoints = sorted(
            (str(item) for item in (hw_entry.get("endpoints") or [])),
            key=lambda item: item.encode("utf-8"),
        )
    fw_line = snapshot.fw_macro_def.line if snapshot.fw_macro_def is not None else 0
    fw_value = (
        int(snapshot.fw_macro_def.value)
        if snapshot.fw_macro_def is not None and snapshot.fw_macro_def.value is not None
        else int(fw_entry.get("value", 0))
    )
    return {
        "signal_id": snapshot.signal_id,
        "base": {
            "mcu_pin": str(hw_entry.get("mcu_pin")),
            "fw_value": int(fw_entry.get("value", 0)),
        },
        "hw": {
            "mcu_pin": snapshot.hw_pin or "",
            "net": str(hw_entry.get("net") or snapshot.hw_net or ""),
            "endpoints": endpoints,
        },
        "fw": {
            "file": str(fw_entry.get("file") or workspace.relative_to_contract(workspace.firmware_header)),
            "macro": str(fw_entry.get("macro") or snapshot.fw_macro or ""),
            "line": int(fw_line),
            "value": fw_value,
        },
        "allowed_resolutions": list(ALLOWED_RESOLUTIONS),
    }


def collect_conflict_records(workspace: Workspace, report: StateReport) -> list[dict[str, Any]]:
    return [
        build_conflict_record(workspace, snapshot)
        for snapshot in report.signals
        if snapshot.state == STATE_CONFLICT_DIVERGED and snapshot.from_contract
    ]


# ---------------------------------------------------------------------- 生成计划
def generate_plan(
    workspace: Workspace,
    profile: Profile,
    netlist: Netlist,
    header: HeaderDocument,
    *,
    signal_id: str,
    target_pin: str | None,
    request_text: str | None,
    hashes: Mapping[str, Any],
    report: StateReport | None = None,
    guardrail_result: Mapping[str, Any] | None = None,
    persist: bool = True,
    env: Mapping[str, str] | None = None,
    now: datetime | None = None,
    check_conflict: bool = True,
) -> GeneratedPlan:
    """生成确定性 Plan 并（默认）写入计划缓存；调用方须先确认护栏为 ALLOW。"""
    signal = _require_signal(workspace, signal_id)
    report = report or compute_states(workspace, netlist, header, profile)
    snapshot = report.by_id(signal_id)
    if snapshot is None:
        raise SignalNotFoundError(f"信号 {signal_id!r} 不在基线或状态报告中。", signal_id=signal_id)
    if check_conflict and snapshot.state == STATE_CONFLICT_DIVERGED:
        raise InvalidArgumentError(
            "信号处于三方双边异值冲突，请先通过 pincontract sync --resolve 裁决。",
            signal_id=signal_id,
        )
    guardrail_data = dict(guardrail_result) if guardrail_result is not None else None
    if guardrail_data is None:
        raise InvalidArgumentError("生成 Plan 前必须先通过确定性护栏评估。", signal_id=signal_id)

    from_pin = snapshot.hw_pin or str(signal["hw"]["mcu_pin"])
    to_pin = target_pin or str(guardrail_data["evaluated_target"].get("to_pin") or "")
    if not to_pin or to_pin.lower() == "auto":
        alternatives = guardrail_data.get("alternatives") or []
        if not alternatives:
            raise InvalidArgumentError("没有合法空闲候选脚，无法生成换脚计划。", signal_id=signal_id)
        to_pin = str(alternatives[0]["mcu_pin"])

    net = str(signal["hw"]["net"])
    bus = str(signal["bus"])
    role = str(signal["role"])
    endpoints = _endpoints(snapshot, signal)

    macro = str(signal["fw"]["macro"])
    macro_def = header.by_name().get(macro)
    if macro_def is None or not macro_def.is_pin_macro:
        raise InvalidArgumentError(
            f"固件头文件中找不到可解析的引脚宏 {macro!r}，无法生成换脚计划。",
            signal_id=signal_id,
            macro=macro,
        )
    old_value = int(macro_def.value)
    new_value = _gpio_number(to_pin)
    fw_file_path = workspace.fw_file(signal)
    fw_file_rel = workspace.relative_to_contract(fw_file_path)
    patch = build_header_patch(header, {macro: new_value}, display_file=fw_file_rel, path=fw_file_path)

    plan: dict[str, Any] = {
        "signal_id": signal_id,
        "from_pin": from_pin,
        "to_pin": to_pin,
        "net": net,
        "bus": bus,
        "role": role,
        "rationale": (
            f"将信号 {signal_id} 从 {from_pin} 迁到 {to_pin}（{bus}.{role}），"
            "目标脚已通过 ESP32-S3 约束库与确定性护栏评估。"
        ),
        "request_text": request_text,
        "candidate_pins": list(guardrail_data.get("alternatives") or []),
        "input_hashes": dict(hashes),
        "affected_hw": {
            "eprj3_path": workspace.relative_to_contract(workspace.eprj3_path),
            "sheet": str((signal.get("hw") or {}).get("sheet") or "Sheet1"),
            "mcu_designator": workspace.mcu_designator,
            "net": net,
            "endpoints": endpoints,
        },
        "affected_fw": {
            "file": fw_file_rel,
            "macro": macro,
            "old_value": old_value,
            "new_value": new_value,
            "style": macro_def.style or str((signal.get("fw") or {}).get("style") or "integer"),
            "unified_diff": patch.unified_diff,
        },
    }
    canonical = plan_canonical(plan, workspace, profile)
    plan_sha256 = canonical_json_sha256(canonical)
    plan_id = plan_sha256[:16]
    plan_file: Path | None = None
    if persist:
        plan_file = plan_file_for(
            contract_path=workspace.contract_path,
            plan_id=plan_id,
            protected=workspace.protected,
            env=dict(env) if env is not None else None,
        )
        if workspace.protected.find_overlap(plan_file) is not None:
            from ..contract.errors import ProtectedCachePathError

            raise ProtectedCachePathError(
                "最终计划文件路径与受保护制品路径重叠，拒绝写入计划缓存。",
                candidate=plan_file.as_posix(),
            )
        payload = plan_file_payload(plan, plan_id, plan_sha256, now=now)
        atomic_write_json(plan_file, payload)
    else:
        payload = plan_file_payload(plan, plan_id, plan_sha256, now=now)
    return GeneratedPlan(
        plan=plan,
        plan_id=plan_id,
        plan_sha256=plan_sha256,
        canonical=canonical,
        plan_file=plan_file,
        plan_json=payload,
    )


def plan_file_payload(
    plan: Mapping[str, Any],
    plan_id: str,
    plan_sha256: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    created_at = (now or datetime.now().astimezone()).isoformat(timespec="seconds")
    return {
        "schema_version": PLAN_SCHEMA_VERSION,
        "plan_id": plan_id,
        "plan_sha256": plan_sha256,
        "created_at": created_at,
        "plan": dict(plan),
    }


def plan_canonical(
    plan: Mapping[str, Any], workspace: Workspace, profile: Profile
) -> dict[str, Any]:
    """精确投影 ``plan_canonical``（INTERFACES §2.3，严禁多塞或漏键）。"""
    input_hashes = plan.get("input_hashes") or {}
    affected_hw = plan.get("affected_hw") or {}
    affected_fw = plan.get("affected_fw") or {}
    canonical = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "contract_version": str(workspace.document["version"]),
        "mcu_profile": workspace.profile,
        "constraints_version": profile.version,
        "constraints_sha256": profile.sha256,
        "input_hashes": {key: input_hashes.get(key) for key in PLAN_HASH_KEYS},
        "signal_id": str(plan.get("signal_id")),
        "from_pin": str(plan.get("from_pin")),
        "to_pin": str(plan.get("to_pin")),
        "net": str(plan.get("net")),
        "bus": str(plan.get("bus")),
        "role": str(plan.get("role")),
        "affected_hw": {
            "eprj3_path": str(affected_hw.get("eprj3_path")),
            "sheet": str(affected_hw.get("sheet")),
            "mcu_designator": str(affected_hw.get("mcu_designator")),
            "net": str(affected_hw.get("net")),
            "endpoints": sorted(
                (str(item) for item in (affected_hw.get("endpoints") or [])),
                key=lambda item: item.encode("utf-8"),
            ),
        },
        "affected_fw": {
            "file": str(affected_fw.get("file")),
            "macro": str(affected_fw.get("macro")),
            "old_value": int(affected_fw.get("old_value")),
            "new_value": int(affected_fw.get("new_value")),
            "style": str(affected_fw.get("style")),
        },
    }
    return canonical


# ---------------------------------------------------------------------- 预览入口
@dataclass(frozen=True)
class RemapPreviewOutcome:
    exit_code: int
    status: str
    data: dict[str, Any]
    error: dict[str, Any] | None


def preview_remap(
    workspace: Workspace,
    profile: Profile,
    netlist: Netlist,
    header: HeaderDocument,
    *,
    signal_id: str,
    target_pin: str | None,
    request_text: str | None,
    hashes_before: Mapping[str, Any],
    hashes_after: Mapping[str, Any],
    env: Mapping[str, str] | None = None,
    now: datetime | None = None,
) -> RemapPreviewOutcome:
    """``pincontract remap`` 预览模式（Dry-Run）：产出 Plan 与 ``plan_id`` 或阻断。"""
    signal = _require_signal(workspace, signal_id)
    report = compute_states(workspace, netlist, header, profile)
    snapshot = report.by_id(signal_id)
    assert snapshot is not None
    base_data = _remap_data_shell(hashes_before, hashes_after)

    if snapshot.state == STATE_CONFLICT_DIVERGED:
        conflict = build_conflict_record(workspace, snapshot)
        message = (
            f"信号 {signal_id} 存在双边异值冲突（Base={conflict['base']['mcu_pin']}, "
            f"HW={conflict['hw']['mcu_pin']}, FW={conflict['fw']['value']}），已阻断自动换脚规划。"
        )
        guardrail = _conflict_guardrail_data(
            workspace, profile, snapshot, signal, target_pin, message, hashes_before, hashes_after
        )
        base_data.update({
            "conflicts": [conflict],
            "guardrail_result": guardrail,
        })
        return RemapPreviewOutcome(
            exit_code=3,
            status="conflict",
            data=base_data,
            error={"code": "THREE_WAY_CONFLICT", "message": message, "details": {"signal_id": signal_id}},
        )

    request = GuardrailRequest(action=ACTION_REMAP, signal_id=signal_id, to_pin=target_pin)
    guardrail_outcome = run_guardrail(workspace, profile, netlist, request, hashes_before=hashes_before)
    guardrail_data = dict(guardrail_outcome.data)
    if guardrail_outcome.exit_code != 0:
        base_data.update({
            "guardrail_result": guardrail_data,
            "file_hashes_after": dict(hashes_after, integrity_anomalies=[]),
        })
        return RemapPreviewOutcome(
            exit_code=guardrail_outcome.exit_code,
            status=guardrail_outcome.status,
            data=base_data,
            error=guardrail_outcome.error,
        )

    chosen_target = target_pin
    if chosen_target is None or str(chosen_target).lower() == "auto":
        alternatives = guardrail_data.get("alternatives") or []
        if not alternatives:
            # 理论上 run_guardrail 会返回 CLARIFY；防御式处理
            question = [{
                "question_id": "q_no_candidate",
                "prompt": "没有满足约束的合法空闲候选脚。",
                "options": ["调整约束后重试", "中止"],
            }]
            guardrail_data.update({"decision": "CLARIFY", "clarification_questions": question})
            base_data.update({
                "guardrail_result": guardrail_data,
                "file_hashes_after": dict(hashes_after, integrity_anomalies=[]),
            })
            return RemapPreviewOutcome(
                exit_code=5,
                status="needs_clarification",
                data=base_data,
                error={
                    "code": "NEEDS_CLARIFICATION",
                    "message": "没有满足约束的合法空闲候选脚。",
                    "details": {"question_ids": ["q_no_candidate"]},
                },
            )
        chosen_target = str(alternatives[0]["mcu_pin"])
        guardrail_data = evaluate_guardrail(
            workspace,
            profile,
            netlist,
            GuardrailRequest(action=ACTION_REMAP, signal_id=signal_id, to_pin=chosen_target),
            hashes_before=hashes_before,
            hashes_after=hashes_before,
        )

    generated = generate_plan(
        workspace,
        profile,
        netlist,
        header,
        signal_id=signal_id,
        target_pin=chosen_target,
        request_text=request_text,
        hashes=hashes_before,
        report=report,
        guardrail_result=guardrail_data,
        persist=True,
        env=env,
        now=now,
    )
    base_data.update({
        "plan_id": generated.plan_id,
        "plan_file": generated.plan_file.as_posix() if generated.plan_file is not None else None,
        "plan": generated.plan,
        "guardrail_result": guardrail_data,
    })
    return RemapPreviewOutcome(exit_code=0, status="dry_run", data=base_data, error=None)


def _remap_data_shell(
    hashes_before: Mapping[str, Any], hashes_after: Mapping[str, Any]
) -> dict[str, Any]:
    return {
        "mode": "dry_run",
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
        "file_hashes_after": dict(hashes_after, integrity_anomalies=[]),
    }


def _conflict_guardrail_data(
    workspace: Workspace,
    profile: Profile,
    snapshot: SignalSnapshot,
    signal: Mapping[str, Any],
    target_pin: str | None,
    message: str,
    hashes_before: Mapping[str, Any],
    hashes_after: Mapping[str, Any],
) -> dict[str, Any]:
    rule = next((item for item in profile.rules if item["rule_id"] == "THREE_WAY_CONFLICT"), None)
    severity = str((rule or {}).get("severity") or "P0")
    category = "THREE_WAY_CONFLICT"
    blocked = {
        "rule_id": "THREE_WAY_CONFLICT",
        "severity": severity,
        "category": category,
        "scope_target": "both",
        "source": "three_way_conflict",
        "message": message,
        "datasheet_ref": None,
    }
    return {
        "decision": "BLOCK",
        "evaluated_target": {
            "action": ACTION_REMAP,
            "signal_id": snapshot.signal_id,
            "from_pin": snapshot.hw_pin or str(signal["hw"]["mcu_pin"]),
            "to_pin": None if target_pin in (None, "auto") else target_pin,
            "net": str(signal["hw"]["net"]),
            "bus": str(signal["bus"]),
            "role": str(signal["role"]),
        },
        "blocked_by": [blocked],
        "alternatives": [],
        "clarification_questions": [],
        "file_hashes_before": dict(hashes_before),
        "file_hashes_after": dict(hashes_after),
    }


# ---------------------------------------------------------------------- 计划加载与校验
@dataclass(frozen=True)
class LoadedPlan:
    plan: dict[str, Any]
    plan_id: str
    plan_sha256: str
    plan_file: Path


def load_plan_for_apply(
    workspace: Workspace,
    profile: Profile,
    *,
    plan_id: str,
    plan_file: str | None,
    current_hashes: Mapping[str, Any],
    env: Mapping[str, str] | None = None,
) -> LoadedPlan:
    """加载计划并执行 3 步强制校验中的前两步（③ 护栏由调用方执行）。"""
    if plan_file is not None:
        path = Path(plan_file)
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        workspace.protected.check(path, cache=True)
    else:
        path = plan_file_for(
            contract_path=workspace.contract_path,
            plan_id=plan_id,
            protected=workspace.protected,
            env=dict(env) if env is not None else None,
        )
    if not path.is_file():
        raise PlanNotFoundError("找不到计划文件，请先运行预览模式生成计划。", plan_file=path.as_posix())
    try:
        payload = read_plan_file(path)
    except Exception as exc:
        raise PlanCorruptError("计划文件不可读或不是合法 JSON。", plan_file=path.as_posix(), error=str(exc)) from exc
    plan = payload.get("plan")
    if not isinstance(plan, dict):
        raise PlanCorruptError("计划文件缺少 plan 对象。", plan_file=path.as_posix())
    canonical = plan_canonical(plan, workspace, profile)
    computed_sha = canonical_json_sha256(canonical)
    computed_id = computed_sha[:16]
    declared_sha = payload.get("plan_sha256")
    declared_id = payload.get("plan_id")
    if declared_sha != computed_sha or declared_id != computed_id or computed_id != plan_id:
        raise PlanTamperedError(
            "计划文件内容与声明的 plan_id / plan_sha256 不一致，拒绝执行。",
            plan_file=path.as_posix(),
            declared_plan_id=declared_id,
            computed_plan_id=computed_id,
            requested_plan_id=plan_id,
        )
    plan_hashes = plan.get("input_hashes") or {}
    if not raw_digests_equal(_project_hashes(plan_hashes), _project_hashes(current_hashes)):
        raise StalePlanInputChangedError(
            "预览后受保护制品已发生变化，计划输入哈希不再匹配，拒绝执行。",
            plan_file=path.as_posix(),
            expected={key: plan_hashes.get(key) for key in PLAN_HASH_KEYS},
            actual={key: current_hashes.get(key) for key in PLAN_HASH_KEYS},
        )
    return LoadedPlan(plan=plan, plan_id=plan_id, plan_sha256=computed_sha, plan_file=path)


def _project_hashes(hashes: Mapping[str, Any]) -> dict[str, Any]:
    return {key: hashes.get(key) for key in PLAN_HASH_KEYS}


def _endpoints(snapshot: SignalSnapshot, signal: Mapping[str, Any]) -> list[str]:
    if snapshot.hw_mcu_pin is not None:
        values = snapshot.hw_mcu_pin.endpoints
    else:
        values = tuple(str(item) for item in ((signal.get("hw") or {}).get("endpoints") or []))
    return sorted((str(item) for item in values), key=lambda item: item.encode("utf-8"))


def _gpio_number(pin: str) -> int:
    text = pin.strip()
    if not text.upper().startswith("GPIO") or not text[4:].isdigit():
        raise InvalidArgumentError(f"目标引脚必须是 GPIOx（如 GPIO12），实际为 {pin!r}。", pin=pin)
    return int(text[4:])


def _require_signal(workspace: Workspace, signal_id: str) -> dict[str, Any]:
    for signal in workspace.signals:
        if signal["id"] == signal_id:
            return signal
    raise SignalNotFoundError(
        f"信号 {signal_id!r} 不在 pin_contract.yaml 基线中。", signal_id=signal_id
    )


__all__ = [
    "ALLOWED_RESOLUTIONS",
    "PLAN_HASH_KEYS",
    "GeneratedPlan",
    "LoadedPlan",
    "RemapPreviewOutcome",
    "build_conflict_record",
    "collect_conflict_records",
    "generate_plan",
    "load_plan_for_apply",
    "plan_canonical",
    "plan_file_payload",
    "preview_remap",
]
