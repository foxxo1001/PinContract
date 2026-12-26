"""ESP32-S3 确定性芯片约束引擎（``docs/INTERFACES.md`` §4）。

加载 ``configs/mcu/*.yaml``（字段级 Schema 校验 + ``extends`` 合并）并提供数据驱动的规则匹配、
方向/路由判定与合法候选脚筛选。规则一律来自 YAML 数据，引擎内不硬编码任何引脚事实。
"""

from .loader import (
    Profile,
    canonical_profile_sha256,
    find_schema,
    load_profile,
    load_schema,
    merge_profiles,
    validate_profile_document,
)
from .rules import (
    DECISION_ALLOW,
    DECISION_BLOCK,
    DECISION_CLARIFY,
    SCOPE_FROM_AND_NET,
    SCOPE_TARGET_ONLY,
    SCOPE_TOPOLOGY,
    PinContext,
    RuleHit,
    bus_family,
    candidate_pins,
    condition_matches,
    decision_for,
    direction_satisfied,
    evaluate_from_pin,
    evaluate_pin_rules,
    evaluate_target_pin,
    gpio_number,
    is_power_net,
    is_routable,
    render_message,
    required_directions,
)

__all__ = [
    "DECISION_ALLOW",
    "DECISION_BLOCK",
    "DECISION_CLARIFY",
    "SCOPE_FROM_AND_NET",
    "SCOPE_TARGET_ONLY",
    "SCOPE_TOPOLOGY",
    "PinContext",
    "Profile",
    "RuleHit",
    "bus_family",
    "candidate_pins",
    "canonical_profile_sha256",
    "condition_matches",
    "decision_for",
    "direction_satisfied",
    "evaluate_from_pin",
    "evaluate_pin_rules",
    "evaluate_target_pin",
    "find_schema",
    "gpio_number",
    "is_power_net",
    "is_routable",
    "load_profile",
    "load_schema",
    "merge_profiles",
    "render_message",
    "required_directions",
    "validate_profile_document",
]
