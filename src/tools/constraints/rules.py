"""规则匹配引擎（``docs/INTERFACES.md`` §4.3）。

- ``condition`` 内所有提供的非空键按**逻辑 AND** 匹配，数组值按成员包含（IN）匹配；
- ``scope_target`` 决定规则作用端：``from_pin_and_net``（迁出端与迁入端都拦）、``target_pin_only``
  （只拦迁入目标脚，从而允许从有风险的脚安全迁出）、``audit_topology``（只在 ``audit`` 检查拓扑）；
- 本模块不含任何引脚事实：全部判定来自 profile YAML 数据，缺省一律「不可路由 / 不满足」。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .loader import Profile

SCOPE_FROM_AND_NET = "from_pin_and_net"
SCOPE_TARGET_ONLY = "target_pin_only"
SCOPE_TOPOLOGY = "audit_topology"

SOURCE_CONTRACT_LOCKED = "pin_contract.locked_pins"
SOURCE_POWER_NET = "power_ground_net"
SOURCE_MCU_CONSTRAINTS = "mcu_constraints"

SEVERITY_RANK = {"P0": 0, "P1": 1, "P2": 2}
DECISION_ALLOW = "ALLOW"
DECISION_BLOCK = "BLOCK"
DECISION_CLARIFY = "CLARIFY"

#: 角色所需方向（§4.2 ``gpio_matrix_routable`` 口径）
_OUTPUT_ROLES = frozenset({"OUTPUT", "MOSI", "SCLK", "CS", "TX", "SCL", "PWM_OUT"})
_INPUT_ROLES = frozenset({"INPUT", "MISO", "RX", "ADC_IN"})
_BIDIR_ROLES = frozenset({"BIDIR", "SDA"})
#: 总线 → GPIO 交换矩阵外设族（``GPIO`` / ``ADC`` 无路由要求）
_BUS_FAMILY = {
    "I2C0": "i2c",
    "I2C1": "i2c",
    "SPI2": "spi",
    "SPI3": "spi",
    "UART0": "uart",
    "UART1": "uart",
    "UART2": "uart",
    "PWM": "pwm",
}
_GPIO_NUM_RE = re.compile(r"(\d+)$")


@dataclass(frozen=True)
class RuleHit:
    """一次规则命中（与 ``findings[]`` / ``blocked_by[]`` 字段同源）。"""

    rule_id: str
    category: str
    severity: str
    scope_target: str
    source: str
    message: str
    guardrail_action: str
    datasheet_section: str | None = None

    def blocked_by_dict(self) -> dict[str, Any]:
        """``GuardrailData.blocked_by[]`` 元素（INTERFACES §2.4）。"""
        return {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "category": self.category,
            "scope_target": self.scope_target,
            "source": self.source,
            "message": self.message,
            "datasheet_ref": self.datasheet_section,
        }


@dataclass(frozen=True)
class PinContext:
    """一次引脚判定的全部上下文（信号、约束豁免、契约锁定与电源网）。"""

    mcu_pin: str | None
    net: str | None = None
    bus: str = "GPIO"
    role: str = "BIDIR"
    signal_id: str | None = None
    locked_pins: frozenset[str] = frozenset()
    signal_locked: bool = False
    allow_strapping: bool = False
    adc_required: bool = False
    wifi_enabled: bool = False
    power_nets: frozenset[str] = frozenset()

    def with_pin(self, mcu_pin: str | None, **changes: Any) -> PinContext:
        data = {
            "mcu_pin": mcu_pin,
            "net": self.net,
            "bus": self.bus,
            "role": self.role,
            "signal_id": self.signal_id,
            "locked_pins": self.locked_pins,
            "signal_locked": self.signal_locked,
            "allow_strapping": self.allow_strapping,
            "adc_required": self.adc_required,
            "wifi_enabled": self.wifi_enabled,
            "power_nets": self.power_nets,
        }
        data.update(changes)
        return PinContext(**data)


# ---------------------------------------------------------------- 方向与路由
def gpio_number(mcu_pin: str | None) -> int | None:
    if not mcu_pin:
        return None
    match = _GPIO_NUM_RE.search(mcu_pin)
    return int(match.group(1)) if match else None


def required_directions(role: str) -> tuple[str, ...]:
    """角色所需方向集合；满足任一即通过（``BIDIR`` 可由同时具备 INPUT+OUTPUT 替代）。"""
    if role in _OUTPUT_ROLES:
        return ("OUTPUT",)
    if role in _INPUT_ROLES:
        return ("INPUT",)
    return ("BIDIR",)


def direction_satisfied(spec: Mapping[str, Any], role: str) -> bool:
    directions = set(spec.get("directions") or [])
    if role in _BIDIR_ROLES and {"INPUT", "OUTPUT"} <= directions:
        return True
    return any(required in directions for required in required_directions(role))


def bus_family(bus: str) -> str | None:
    return _BUS_FAMILY.get(bus)


def is_routable(profile: Profile, spec: Mapping[str, Any] | None, bus: str, role: str) -> bool:
    """§4.2 判定：可用、未被占用、方向满足，且（直连命中 或 矩阵可路由）。"""
    if spec is None or not spec.get("available") or spec.get("reserved_for"):
        return False
    if not direction_satisfied(spec, role):
        return False
    family = bus_family(bus)
    if family is None:
        return True
    matrix = spec.get("peripheral_matrix") or {}
    dedicated = matrix.get("dedicated_functions") or []
    if any(item.get("peripheral") == bus and item.get("role") == role for item in dedicated):
        return True
    return bool((matrix.get("gpio_matrix_routable") or {}).get(family))


def is_power_net(profile: Profile, net: str | None, extra_nets: Iterable[str] = ()) -> bool:
    """网络名命中约束库保护模式（不区分大小写）或契约追加的电源/地网络名。"""
    if not net:
        return False
    for pattern in profile.protected_patterns:
        if re.fullmatch(pattern, net, re.IGNORECASE):
            return True
    lowered = {item.strip().casefold() for item in extra_nets if item and item.strip()}
    return net.strip().casefold() in lowered


# ---------------------------------------------------------------- condition 匹配
def condition_matches(rule: Mapping[str, Any], profile: Profile, ctx: PinContext) -> bool:
    """按 §4.3「允许的 condition 规范键」做 AND 匹配；未知键一律按不满足处理（保守）。"""
    spec = profile.pin(ctx.mcu_pin) if ctx.mcu_pin else None
    condition: Mapping[str, Any] = rule.get("condition") or {}
    for key, expected in condition.items():
        if expected is None or expected == "" or expected == []:
            continue
        if key == "not_exempt_by":
            if expected == "allow_strapping" and ctx.allow_strapping:
                return False
            continue
        if key == "pins":
            if ctx.mcu_pin not in tuple(expected):
                return False
        elif key == "bus_in":
            if ctx.bus not in tuple(expected):
                return False
        elif key == "role_in":
            if ctx.role not in tuple(expected):
                return False
        elif key == "net_regex":
            if not (ctx.net and re.search(str(expected), ctx.net, re.IGNORECASE)):
                return False
        elif key == "requires_wifi":
            if ctx.wifi_enabled != bool(expected):
                return False
        elif key == "adc_required":
            if (ctx.adc_required or ctx.bus == "ADC") != bool(expected):
                return False
        elif key == "require_direction_missing":
            if spec is not None and direction_satisfied(spec, ctx.role):
                return False
        elif key == "pin_available":
            if (spec is not None and bool(spec.get("available"))) != bool(expected):
                return False
        elif spec is None:
            # 未知/不存在的引脚没有任何 PinSpec 数据：只有显式判定「不可用」的条件才成立
            return False
        elif key == "reserved_for":
            if spec.get("reserved_for") not in tuple(expected):
                return False
        elif key == "is_strapping":
            if bool((spec.get("strapping") or {}).get("is_strapping")) != bool(expected):
                return False
        elif key == "adc_unit":
            if (spec.get("adc") or {}).get("unit") != expected:
                return False
        else:
            return False
    return True


# ---------------------------------------------------------------- 规则评估
def evaluate_pin_rules(profile: Profile, ctx: PinContext, *, scopes: Iterable[str]) -> list[RuleHit]:
    """按 ``priority`` 升序评估指定作用端的规则，返回全部命中（去重，按优先级排序）。"""
    wanted = set(scopes)
    hits: list[RuleHit] = []
    seen: set[str] = set()

    def add(rule: Mapping[str, Any], source: str, message: str | None = None) -> None:
        rule_id = str(rule["rule_id"])
        if rule_id in seen:
            return
        seen.add(rule_id)
        hits.append(
            RuleHit(
                rule_id=rule_id,
                category=str(rule.get("category") or ""),
                severity=str(rule.get("severity") or "P0"),
                scope_target=str(rule.get("scope_target") or SCOPE_TARGET_ONLY),
                source=source,
                message=message or render_message(str(rule.get("message_template") or ""), profile, ctx),
                guardrail_action=str(rule.get("guardrail_action") or "BLOCK"),
                datasheet_section=rule.get("datasheet_section"),
            )
        )

    for rule in profile.rules:
        scope = str(rule.get("scope_target") or "")
        if scope == SCOPE_TOPOLOGY or scope not in wanted:
            continue
        rule_id = str(rule["rule_id"])
        if rule_id == "ESP32S3_LOCKED_PIN":
            if ctx.mcu_pin and (ctx.mcu_pin in ctx.locked_pins or ctx.signal_locked):
                add(rule, SOURCE_CONTRACT_LOCKED)
            continue
        if rule_id == "ESP32S3_POWER_GROUND_LOCKED":
            if ctx.mcu_pin and is_power_net(profile, ctx.net, ctx.power_nets):
                add(rule, SOURCE_POWER_NET)
            continue
        if ctx.mcu_pin and condition_matches(rule, profile, ctx):
            add(rule, SOURCE_MCU_CONSTRAINTS)

    # 约束库自带的默认锁定脚：确保其 rule_id 必有命中（防止数据不一致造成漏拦）
    for entry in profile.default_locked_pins:
        if not ctx.mcu_pin or entry.get("mcu_pin") != ctx.mcu_pin:
            continue
        if entry.get("scope_target") not in wanted:
            continue
        rule_id = str(entry.get("rule_id") or "ESP32S3_LOCKED_PIN")
        if rule_id in seen:
            continue
        rule = next((item for item in profile.rules if item["rule_id"] == rule_id), None)
        if rule is None:
            continue
        add(rule, SOURCE_MCU_CONSTRAINTS)

    hits.sort(key=lambda hit: _rule_priority(profile, hit.rule_id))
    return hits


def evaluate_target_pin(profile: Profile, ctx: PinContext) -> list[RuleHit]:
    """迁入端：目标脚能力规则 + 保护规则（锁定脚/电源地同样禁止迁入）。"""
    return evaluate_pin_rules(profile, ctx, scopes=(SCOPE_TARGET_ONLY, SCOPE_FROM_AND_NET))


def evaluate_from_pin(profile: Profile, ctx: PinContext) -> list[RuleHit]:
    """迁出端：只施加 ``from_pin_and_net`` 类保护规则（锁定脚 / 电源地），不误拦合法迁出。"""
    return evaluate_pin_rules(profile, ctx, scopes=(SCOPE_FROM_AND_NET,))


def decision_for(hits: Iterable[RuleHit]) -> str:
    """``BLOCK`` 优先于 ``CLARIFY``；无命中即 ``ALLOW``。"""
    actions = {hit.guardrail_action for hit in hits}
    if "BLOCK" in actions:
        return DECISION_BLOCK
    if "CLARIFY" in actions:
        return DECISION_CLARIFY
    return DECISION_ALLOW


def _rule_priority(profile: Profile, rule_id: str) -> int:
    for rule in profile.rules:
        if rule["rule_id"] == rule_id:
            return int(rule["priority"])
    return 10**6


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:  # type: ignore[override]
        return "{" + key + "}"


def render_message(template: str, profile: Profile, ctx: PinContext) -> str:
    """按 ``message_template`` 占位符约定注入上下文：``{mcu_pin} {role} {bus} {net} {signal_id} {boot_function} {profile}``。"""
    spec = profile.pin(ctx.mcu_pin) if ctx.mcu_pin else None
    values = _SafeDict(
        mcu_pin=ctx.mcu_pin or "未知引脚",
        role=ctx.role,
        bus=ctx.bus,
        net=ctx.net or "未命名网络",
        signal_id=ctx.signal_id or "(未绑定信号)",
        boot_function=str((spec or {}).get("strapping", {}).get("boot_function") or "未注明"),
        profile=profile.name,
    )
    try:
        return template.format_map(values)
    except (IndexError, KeyError, ValueError):  # pragma: no cover - 模板占位符不规范时原样返回
        return template


# ---------------------------------------------------------------- 合法备选脚
def candidate_pins(
    profile: Profile,
    *,
    bus: str,
    role: str,
    occupied: Mapping[str, str] | Iterable[str] = (),
    exclude: Iterable[str] = (),
    wifi_enabled: bool = False,
) -> list[dict[str, Any]]:
    """按 ``gpio_num`` 升序返回合法且空闲的安全候选脚（``alternatives[]`` / ``candidate_pins[]`` 元素结构）。"""
    occupied_set = set(occupied)
    excluded = set(exclude)
    results: list[dict[str, Any]] = []
    family = bus_family(bus)
    for name in sorted(profile.pins, key=lambda item: gpio_number(item) or 10**6):
        spec = profile.pins[name]
        if not spec.get("safe_candidate") or name in excluded or name in occupied_set:
            continue
        if not is_routable(profile, spec, bus, role):
            continue
        caveats: list[str] = []
        if bus == "ADC":
            unit = (spec.get("adc") or {}).get("unit")
            if unit is None:
                continue
            if wifi_enabled and unit == "ADC2":
                continue  # 规则 8：Wi-Fi 开启时 ADC2 不可采样
            caveats.append(
                f"{unit}_CH{(spec.get('adc') or {}).get('channel')}"
                + ("，Wi-Fi 开启时仍可采样" if unit == "ADC1" else "")
            )
        for dedicated in (spec.get("peripheral_matrix") or {}).get("dedicated_functions") or []:
            caveats.append(
                f"{dedicated.get('peripheral')}.{dedicated.get('role')} 的 IO_MUX 直连脚"
                + ("，改作他用会失去对应调试/下载通道" if dedicated.get("peripheral") in ("JTAG", "UART0", "USB_JTAG") else "")
            )
        if spec.get("rtc_gpio"):
            caveats.append("RTC/LP GPIO，浅睡眠下可保持")
        domain = spec.get("voltage_domain") or "未知电源域"
        reason = (
            f"空闲通用 GPIO（{domain}），可经 GPIO 交换矩阵路由 {family}"
            if family
            else f"空闲通用 GPIO（{domain}）"
        )
        results.append({"mcu_pin": name, "gpio_num": int(spec["gpio_num"]), "reason": reason, "caveats": caveats})
    return results
