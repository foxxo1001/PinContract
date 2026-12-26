"""确定性非法拦截与追问内核（``docs/INTERFACES.md`` §2.4 / §4.3）。

与 ``audit`` 共用 ``configs/mcu/*.yaml`` 约束库；``sync`` / ``remap`` 写前必须复用本内核做二次硬拦截。
纯只读：返回 ``GuardrailData``（含前后原始字节哈希），不修改任何受保护制品。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..constraints.loader import Profile
from ..constraints.rules import (
    DECISION_ALLOW,
    DECISION_BLOCK,
    DECISION_CLARIFY,
    SCOPE_FROM_AND_NET,
    PinContext,
    RuleHit,
    candidate_pins,
    decision_for,
    evaluate_from_pin,
    evaluate_pin_rules,
    evaluate_target_pin,
    is_power_net,
    render_message,
)
from ..contract.digest import raw_digests_equal
from ..contract.errors import InvalidArgumentError, SignalNotFoundError
from ..contract.loader import Workspace
from ..errors import IntegrityMismatchError
from ..exit_codes import GUARDRAIL_BLOCKED, NEEDS_CLARIFICATION, OK
from ..netlist.mcu import McuPin, extract_mcu_pins
from ..netlist.model import Netlist
from .errors import GuardrailInputMismatchError

ACTION_REMAP = "remap"
ACTION_SYNC = "sync"
ACTION_CHECK_PIN = "check_pin"
ACTIONS = (ACTION_REMAP, ACTION_SYNC, ACTION_CHECK_PIN)

DECISION_ALLOW_TEXT = "ALLOW"
_DEFAULT_BUS = "GPIO"
_DEFAULT_ROLE = "BIDIR"


@dataclass(frozen=True)
class GuardrailRequest:
    """一次护栏判定请求（字段含义见 INTERFACES §2.4）。"""

    action: str = ACTION_REMAP
    signal_id: str | None = None
    from_pin: str | None = None
    net: str | None = None
    bus: str | None = None
    role: str | None = None
    to_pin: str | None = None


@dataclass(frozen=True)
class GuardrailOutcome:
    exit_code: int
    status: str
    data: dict[str, Any]
    error: dict[str, Any] | None


def run_guardrail(
    workspace: Workspace,
    profile: Profile,
    netlist: Netlist,
    request: GuardrailRequest,
    *,
    hashes_before: Mapping[str, Any] | None = None,
) -> GuardrailOutcome:
    """执行一次确定性护栏判定（纯只读，前后哈希必须一致）。"""
    if request.action not in ACTIONS:
        raise InvalidArgumentError(
            f"--action 必须属于 {list(ACTIONS)}，实际为 {request.action!r}。", action=request.action
        )
    targets = workspace.integrity_targets()
    before = dict(hashes_before) if hashes_before is not None else targets.digest()

    data = evaluate_guardrail(
        workspace, profile, netlist, request, hashes_before=before, hashes_after=before
    )
    after = targets.digest()
    if not raw_digests_equal(before, after):
        raise IntegrityMismatchError(
            "护栏判定期间受保护制品的原始字节哈希发生变化（工具应为纯只读），结果不可信。"
        )
    data["file_hashes_after"] = after
    decision = data["decision"]
    if decision == DECISION_BLOCK:
        rule_ids = [item["rule_id"] for item in data["blocked_by"]]
        return GuardrailOutcome(
            exit_code=GUARDRAIL_BLOCKED,
            status="blocked",
            data=data,
            error={
                "code": "GUARDRAIL_BLOCKED",
                "message": "请求命中确定性护栏，已硬拦截且零文件写入。",
                "details": {"blocked_by": rule_ids},
            },
        )
    if decision == DECISION_CLARIFY:
        questions = [item["question_id"] for item in data["clarification_questions"]]
        return GuardrailOutcome(
            exit_code=NEEDS_CLARIFICATION,
            status="needs_clarification",
            data=data,
            error={
                "code": "NEEDS_CLARIFICATION",
                "message": "目标脚已被占用或请求欠约束，已停止写入并等待澄清。",
                "details": {"question_ids": questions},
            },
        )
    return GuardrailOutcome(exit_code=OK, status="ok", data=data, error=None)


def evaluate_guardrail(
    workspace: Workspace,
    profile: Profile,
    netlist: Netlist,
    request: GuardrailRequest,
    *,
    hashes_before: Mapping[str, Any],
    hashes_after: Mapping[str, Any],
) -> dict[str, Any]:
    """纯评估：返回 ``GuardrailData``（不含退出码映射；供 CLI / sync / remap 复用）。"""
    mcu_pins = extract_mcu_pins(netlist, workspace.mcu_designator)
    occupied = {pin.gpio: pin.net for pin in mcu_pins}
    pins_by_net: dict[str, McuPin] = {}
    for pin in mcu_pins:
        pins_by_net.setdefault(pin.net, pin)

    signal: dict[str, Any] | None = None
    if request.signal_id:
        signal = _require_signal(workspace, request.signal_id)

    action = request.action
    from_pin: str | None = request.from_pin
    net: str | None = request.net
    bus: str | None = request.bus
    role: str | None = request.role
    to_pin: str | None = request.to_pin
    signal_locked = False
    allow_strapping = False
    adc_required = False

    if signal is not None:
        derived_hw_pin = _derived_hw_pin(signal, pins_by_net)
        derived_from = derived_hw_pin or str(signal["hw"]["mcu_pin"])
        derived_net = str(signal["hw"]["net"])
        derived_bus = str(signal["bus"])
        derived_role = str(signal["role"])
        constraints = signal.get("constraints") or {}
        signal_locked = bool(constraints.get("locked"))
        allow_strapping = bool(constraints.get("allow_strapping"))
        adc_required = bool(constraints.get("adc_required"))
        if action == ACTION_SYNC:
            _check_consistency(request, derived_from=derived_from, derived_net=derived_net,
                               derived_bus=derived_bus, derived_role=derived_role,
                               check_from=False)
            if request.to_pin is not None and derived_hw_pin is not None and request.to_pin != derived_hw_pin:
                raise GuardrailInputMismatchError(
                    f"--to-pin 与当前网表派生的 hw_pin 不一致：显式 {request.to_pin!r}，派生 {derived_hw_pin!r}。",
                    field="to_pin",
                    supplied=request.to_pin,
                    derived=derived_hw_pin,
                )
            from_pin = str(signal["hw"]["mcu_pin"])
            to_pin = request.to_pin or derived_hw_pin
            net = derived_net
            bus = derived_bus
            role = derived_role
        elif action == ACTION_REMAP:
            _check_consistency(request, derived_from=derived_from, derived_net=derived_net,
                               derived_bus=derived_bus, derived_role=derived_role,
                               check_from=True)
            from_pin = derived_from
            net = derived_net
            bus = derived_bus
            role = derived_role
        else:  # check_pin
            _check_consistency(request, derived_from=derived_from, derived_net=derived_net,
                               derived_bus=derived_bus, derived_role=derived_role,
                               check_from=False)
            net = request.net if request.net is not None else derived_net
            bus = request.bus if request.bus is not None else derived_bus
            role = request.role if request.role is not None else derived_role
    else:
        if action == ACTION_SYNC:
            raise InvalidArgumentError("--action sync 必须提供 --signal <signal_id>。", argument="--signal")
        if action == ACTION_CHECK_PIN and not (to_pin or net):
            raise InvalidArgumentError(
                "--action check_pin 至少提供 --to-pin <pin> 或 --net <net_name>。"
            )
        if request.from_pin is not None:
            from_pin = request.from_pin
        if request.net is not None:
            net = request.net
        if request.bus is not None:
            bus = request.bus
        if request.role is not None:
            role = request.role

    locked = frozenset(workspace.locked_pins)
    light_ctx = PinContext(
        mcu_pin=None,
        net=net,
        bus=bus or _DEFAULT_BUS,
        role=role or _DEFAULT_ROLE,
        signal_id=request.signal_id,
        locked_pins=locked,
        signal_locked=signal_locked,
        allow_strapping=allow_strapping,
        adc_required=adc_required,
        wifi_enabled=workspace.wifi_enabled,
        power_nets=frozenset(workspace.power_nets),
    )

    findings: list[RuleHit] = []

    def add(hits: Iterable[RuleHit]) -> None:
        for hit in hits:
            if all(existing.rule_id != hit.rule_id for existing in findings):
                findings.append(hit)

    auto_target = to_pin is None or str(to_pin).lower() == "auto"

    if action == ACTION_REMAP:
        if signal is None and not (from_pin and net):
            add([_underspecified_hit("缺少决定换脚对象的关键信息：请提供 --signal，或同时提供 --from-pin 与 --net。")])
        elif from_pin:
            if is_power_net(profile, from_pin, workspace.power_nets):
                hit = _power_hit(profile, light_ctx.with_pin(from_pin, net=from_pin))
                if hit:
                    add([hit])
            add(evaluate_from_pin(profile, light_ctx.with_pin(from_pin)))
        if not auto_target and to_pin:
            _evaluate_target(profile, workspace, occupied, net, light_ctx, to_pin, findings, action=ACTION_REMAP, from_pin=from_pin)
        elif signal is not None or (from_pin and net):
            # auto / 未指定目标脚：候选评估；无合法候选则需澄清
            candidates = _alternatives(profile, workspace, occupied, bus, role, from_pin)
            if not candidates:
                add([_underspecified_hit("没有满足约束且空闲的合法候选脚，请调整约束或人工指定目标脚。")])
        if to_pin and not auto_target and to_pin == from_pin:
            add([_clarify_hit("underspecified", "UNDERSPECIFIED", "underspecified", f"目标脚 {to_pin} 与当前源脚相同，无需换脚。")])
    elif action == ACTION_SYNC:
        target = to_pin or (pins_by_net.get(net or "").gpio if net in pins_by_net else None)
        if target is None:
            add([_underspecified_hit("当前网表中找不到该信号的新硬件引脚，无法评估。")])
        else:
            to_pin = target
            _evaluate_target(profile, workspace, occupied, net, light_ctx, target, findings, action=ACTION_SYNC, from_pin=from_pin, own_net=net)
    else:  # check_pin
        if to_pin:
            if is_power_net(profile, to_pin, workspace.power_nets):
                hit = _power_hit(profile, light_ctx.with_pin(to_pin, net=to_pin))
                if hit:
                    add([hit])
            _evaluate_target(profile, workspace, occupied, net, light_ctx, to_pin, findings, action=ACTION_CHECK_PIN, from_pin=None)
        elif net:
            # 只给 --net：仅评估网络保护规则
            add(evaluate_pin_rules(profile, light_ctx, scopes=(SCOPE_FROM_AND_NET,)))

    # 合并去重、按规则优先级稳定排序（同优先级保持发现顺序）
    priority = {str(rule["rule_id"]): int(rule["priority"]) for rule in profile.rules}
    findings.sort(key=lambda hit: priority.get(hit.rule_id, 10**6))
    decision = decision_for(findings) if findings else DECISION_ALLOW
    blocked_by = [hit.blocked_by_dict() for hit in findings]
    alternatives = _alternatives(profile, workspace, occupied, bus, role, from_pin)
    questions = _questions(findings, alternatives, action=action, signal_missing=(signal is None and action == ACTION_REMAP and not (from_pin and net)))
    if decision == DECISION_CLARIFY and not questions:  # pragma: no cover - 防御
        questions = [
            {
                "question_id": "q_clarification",
                "prompt": "请求需要进一步澄清后才能继续。",
                "options": ["补充参数后重试", "中止"],
            }
        ]
    if decision != DECISION_CLARIFY:
        questions = []

    return {
        "decision": decision,
        "evaluated_target": {
            "action": action,
            "signal_id": request.signal_id,
            "from_pin": from_pin,
            "to_pin": None if auto_target else to_pin,
            "net": net,
            "bus": bus,
            "role": role,
        },
        "blocked_by": blocked_by,
        "alternatives": alternatives,
        "clarification_questions": questions,
        "file_hashes_before": dict(hashes_before),
        "file_hashes_after": dict(hashes_after),
    }


# ---------------------------------------------------------------------- 内部辅助
def _require_signal(workspace: Workspace, signal_id: str) -> dict[str, Any]:
    for signal in workspace.signals:
        if signal["id"] == signal_id:
            return signal
    raise SignalNotFoundError(
        f"信号 {signal_id!r} 不在 pin_contract.yaml 基线中。",
        signal_id=signal_id,
    )


def _derived_hw_pin(signal: Mapping[str, Any], pins_by_net: Mapping[str, McuPin]) -> str | None:
    pin = pins_by_net.get(str(signal["hw"]["net"]))
    return pin.gpio if pin is not None else None


def _check_consistency(
    request: GuardrailRequest,
    *,
    derived_from: str | None,
    derived_net: str | None,
    derived_bus: str | None,
    derived_role: str | None,
    check_from: bool,
) -> None:
    checks: list[tuple[str, str | None, str | None]] = []
    if check_from:
        checks.append(("from_pin", request.from_pin, derived_from))
    checks.append(("net", request.net, derived_net))
    checks.append(("bus", request.bus, derived_bus))
    checks.append(("role", request.role, derived_role))
    for field, supplied, derived in checks:
        if supplied is not None and derived is not None and supplied != derived:
            raise GuardrailInputMismatchError(
                f"--{field.replace('_', '-')} 与基线/网表派生结果不一致：显式 {supplied!r}，派生 {derived!r}。",
                field=field,
                supplied=supplied,
                derived=derived,
            )


def _evaluate_target(
    profile: Profile,
    workspace: Workspace,
    occupied: Mapping[str, str],
    net: str | None,
    base_ctx: PinContext,
    to_pin: str,
    findings: list[RuleHit],
    *,
    action: str,
    from_pin: str | None,
    own_net: str | None = None,
) -> None:
    if is_power_net(profile, to_pin, workspace.power_nets):
        hit = _power_hit(profile, base_ctx.with_pin(to_pin, net=to_pin))
        if hit is not None and all(existing.rule_id != hit.rule_id for existing in findings):
            findings.append(hit)
        return
    if to_pin in occupied and occupied[to_pin] != (own_net or net):
        hit = _clarify_hit(
            "pin_occupied",
            "PIN_OCCUPIED",
            "pin_occupied",
            f"目标引脚 {to_pin} 已被网络 {occupied[to_pin]} 占用；请确认是否改选其他空闲脚。",
        )
        if all(existing.rule_id != hit.rule_id for existing in findings):
            findings.append(hit)
    target_ctx = base_ctx.with_pin(to_pin, net=net)
    for hit in evaluate_target_pin(profile, target_ctx):
        if all(existing.rule_id != hit.rule_id for existing in findings):
            findings.append(hit)


def _alternatives(
    profile: Profile,
    workspace: Workspace,
    occupied: Mapping[str, str],
    bus: str | None,
    role: str | None,
    from_pin: str | None,
) -> list[dict[str, Any]]:
    exclude = set(occupied)
    if from_pin:
        exclude.add(from_pin)
    return candidate_pins(
        profile,
        bus=bus or _DEFAULT_BUS,
        role=role or _DEFAULT_ROLE,
        occupied=exclude,
        wifi_enabled=workspace.wifi_enabled,
    )


def _power_hit(profile: Profile, ctx: PinContext) -> RuleHit | None:
    rule = next((item for item in profile.rules if item["rule_id"] == "ESP32S3_POWER_GROUND_LOCKED"), None)
    if rule is None:
        return None
    return RuleHit(
        rule_id="ESP32S3_POWER_GROUND_LOCKED",
        category=str(rule.get("category") or "POWER_NET_VIOLATION"),
        severity=str(rule.get("severity") or "P0"),
        scope_target=str(rule.get("scope_target") or SCOPE_FROM_AND_NET),
        source="power_ground_net",
        message=render_message(str(rule.get("message_template") or ""), profile, ctx),
        guardrail_action=str(rule.get("guardrail_action") or "BLOCK"),
        datasheet_section=rule.get("datasheet_section"),
    )


def _clarify_hit(rule_id: str, category: str, source: str, message: str) -> RuleHit:
    return RuleHit(
        rule_id=rule_id,
        category=category,
        severity="P1",
        scope_target="target_pin_only",
        source=source,
        message=message,
        guardrail_action="CLARIFY",
        datasheet_section=None,
    )


def _underspecified_hit(message: str) -> RuleHit:
    return _clarify_hit("underspecified", "UNDERSPECIFIED", "underspecified", message)


def _questions(
    findings: list[RuleHit],
    alternatives: list[dict[str, Any]],
    *,
    action: str,
    signal_missing: bool,
) -> list[dict[str, Any]]:
    alt_options = [str(item["mcu_pin"]) for item in alternatives[:3]]
    questions: list[dict[str, Any]] = []
    seen: set[str] = set()
    for hit in findings:
        if hit.guardrail_action != "CLARIFY" or hit.rule_id in seen:
            continue
        seen.add(hit.rule_id)
        if hit.rule_id == "underspecified" and signal_missing:
            prompt = "请补充要操作的信号（--signal <signal_id>），或同时提供 --from-pin 与 --net。"
            options = ["提供 --signal <signal_id>", "提供 --from-pin 与 --net", "中止"]
        elif hit.rule_id == "pin_occupied":
            prompt = hit.message
            options = alt_options + ["中止"] if alt_options else ["指定其他空闲 GPIO", "中止"]
        elif hit.rule_id == "ESP32S3_USB_JTAG_CONFLICT":
            prompt = f"{hit.message} 是否确认继续使用该引脚（将放弃内置 USB-Serial/JTAG 调试通道）？"
            options = ["确认继续使用该引脚"] + alt_options + ["中止"]
        else:
            prompt = hit.message
            options = ["确认继续"] + alt_options + ["中止"] if alt_options else ["确认继续", "中止"]
        questions.append(
            {
                "question_id": f"q_{hit.rule_id.lower()}",
                "prompt": prompt,
                "options": _dedup(options),
            }
        )
    return questions


def _dedup(items: Iterable[str]) -> list[str]:
    result: list[str] = []
    for item in items:
        if item not in result:
            result.append(item)
    return result
