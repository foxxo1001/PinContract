"""T1.4 · 约束库加载器：Schema 校验、``extends`` 合并（49 脚 / 11 规则 / 14 锁定脚）与固定评估优先级。"""

from __future__ import annotations

import copy

import pytest

from src.tools.constraints.loader import (
    canonical_profile_sha256,
    find_schema,
    load_profile,
    load_schema,
    merge_profiles,
    validate_profile_document,
)
from src.tools.contract.errors import ConstraintsNotFoundError
from tests.support import repo_path

CONSTRAINTS = repo_path("configs", "mcu")
EXPECTED_ORDER = [
    "ESP32S3_LOCKED_PIN",
    "ESP32S3_POWER_GROUND_LOCKED",
    "ESP32S3_PIN_UNAVAILABLE",
    "ESP32S3_SPI_FLASH_RESERVED",
    "ESP32S3_OCTAL_PSRAM_RESERVED",
    "ESP32S3_INPUT_ONLY_AS_OUTPUT",
    "ESP32S3_STRAPPING_PIN",
    "ESP32S3_ADC2_WIFI_CONFLICT",
    "ESP32S3_USB_JTAG_CONFLICT",
    "BUS_UART_TX_TX_SWAP",
    "BUS_I2C_MISSING_PULLUP",
]


@pytest.fixture(scope="module")
def validator():
    _schema, instance = load_schema(CONSTRAINTS)
    return instance


def test_generic_profile_loads_with_expected_shape(validator):
    profile = load_profile(CONSTRAINTS, "esp32_s3_generic", validator=validator)
    assert len(profile.pins) == 49 and len(profile.rules) == 10 and len(profile.default_locked_pins) == 9
    assert set(profile.pins) == {f"GPIO{n}" for n in range(49)}
    assert profile.sources == ("esp32_s3_generic",)
    assert profile.version == "1.0" and profile.family == "ESP32-S3"


def test_n16r8_extends_merge_gives_49_pins_11_rules_14_locked(validator):
    profile = load_profile(CONSTRAINTS, "esp32_s3_n16r8", validator=validator)
    assert len(profile.pins) == 49
    assert len(profile.rules) == 11
    assert len(profile.default_locked_pins) == 14
    assert profile.sources == ("esp32_s3_n16r8", "esp32_s3_generic")
    assert [rule["rule_id"] for rule in profile.rules] == EXPECTED_ORDER
    assert [rule["priority"] for rule in profile.rules] == [10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110]
    # 子 profile 覆盖的 GPIO33~37 与继承的其余 44 脚
    for n in range(33, 38):
        assert profile.pins[f"GPIO{n}"]["reserved_for"] == "OCTAL_PSRAM"
        assert profile.pins[f"GPIO{n}"]["safe_candidate"] is False
    assert profile.pins["GPIO32"]["reserved_for"] == "SPI_FLASH"
    assert profile.pins["GPIO1"]["safe_candidate"] is True
    assert {entry["mcu_pin"] for entry in profile.default_locked_pins} == {
        *(f"GPIO{n}" for n in range(26, 33)),
        *(f"GPIO{n}" for n in range(33, 38)),
        "GPIO19",
        "GPIO20",
    }
    # protected_patterns 取并集后与父 profile 一致（幂等重述）
    generic = load_profile(CONSTRAINTS, "esp32_s3_generic", validator=validator)
    # 并集与父 profile 相同（幂等重述），但按 §4.2 要求去重后以 UTF-8 字典序输出
    assert set(profile.protected_patterns) == set(generic.protected_patterns)
    assert list(profile.protected_patterns) == sorted(set(profile.protected_patterns))


def test_effective_profile_hash_is_deterministic_and_profile_specific(validator):
    a = load_profile(CONSTRAINTS, "esp32_s3_n16r8", validator=validator)
    b = load_profile(CONSTRAINTS, "esp32_s3_n16r8", validator=validator)
    generic = load_profile(CONSTRAINTS, "esp32_s3_generic", validator=validator)
    assert a.sha256 == b.sha256
    assert a.sha256 != generic.sha256
    assert len(a.sha256) == 64
    # 哈希对象是「合并后的有效 profile」而非某个磁盘文件：同一有效内容在任何键序/CRLF 下取值一致
    assert a.sha256 == canonical_profile_sha256(dict(reversed(list(a.document.items()))))


def test_profile_without_extends_key_treated_as_root(validator):
    profile = load_profile(CONSTRAINTS, "esp32_s3_generic", validator=validator)
    assert profile.pin("GPIO22")["available"] is False


def test_version_nine_is_rejected_by_field_level_schema(validator):
    _schema, instance = load_schema(CONSTRAINTS)
    import yaml

    document = yaml.safe_load((CONSTRAINTS / "esp32_s3_generic.yaml").read_text(encoding="utf-8"))
    assert validate_profile_document(document, instance) == []
    broken = copy.deepcopy(document)
    broken["version"] = 9
    errors = validate_profile_document(broken, instance)
    assert errors and any("version" in error for error in errors)
    with pytest.raises(ConstraintsNotFoundError) as excinfo:
        load_profile(CONSTRAINTS, "esp32_s3_generic", validator=instance, documents={"esp32_s3_generic": broken})
    assert excinfo.value.code == "CONSTRAINTS_NOT_FOUND"


def test_missing_profile_and_missing_parent_are_reported(validator):
    with pytest.raises(ConstraintsNotFoundError) as excinfo:
        load_profile(CONSTRAINTS, "esp32_s3_does_not_exist", validator=validator)
    assert excinfo.value.details["profile"] == "esp32_s3_does_not_exist"
    orphan = {"version": "1.0", "profile": "orphan", "family": "ESP32-S3", "extends": "nope"}
    with pytest.raises(ConstraintsNotFoundError) as excinfo:
        load_profile(CONSTRAINTS, "orphan", validator=_AnythingValidator(), documents={"orphan": orphan})
    assert excinfo.value.details["profile"] == "nope"


def test_extends_cycle_is_detected():
    a = {"version": "1.0", "profile": "a", "family": "ESP32-S3", "extends": "b"}
    b = {"version": "1.0", "profile": "b", "family": "ESP32-S3", "extends": "a"}
    with pytest.raises(ConstraintsNotFoundError) as excinfo:
        load_profile(CONSTRAINTS, "a", validator=_AnythingValidator(), documents={"a": a, "b": b})
    assert "cycle" in excinfo.value.details


class _AnythingValidator:
    def iter_errors(self, _document):
        return iter(())


def test_merge_profiles_semantics(validator):
    parent = {
        "version": "1.0",
        "profile": "parent",
        "family": "ESP32-S3",
        "extends": None,
        "power_ground_nets": {"rule_id": "ESP32S3_POWER_GROUND_LOCKED", "severity": "P0", "protected_patterns": ["^GND$", "^3V3$"]},
        "default_locked_pins": [{"mcu_pin": "GPIO20", "rule_id": "R_LOCK", "category": "C", "severity": "P0", "guardrail_action": "BLOCK", "scope_target": "target_pin_only", "overridable": True, "reason": "r", "datasheet_section": "s"}],
        "pins": {
            "GPIO1": {"gpio_num": 1, "peripheral_matrix": {"gpio_matrix_routable": {"i2c": True, "spi": False}, "dedicated_functions": [{"peripheral": "UART0", "role": "TX", "routing": "IO_MUX_DIRECT"}]}},
        },
        "rules": [
            {"rule_id": "R_A", "category": "C", "severity": "P0", "guardrail_action": "BLOCK", "scope_target": "target_pin_only", "priority": 90, "condition": {}, "message_template": "a", "datasheet_section": "s"},
        ],
    }
    child = {
        "version": "1.0",
        "profile": "child",
        "family": "ESP32-S3",
        "extends": "parent",
        "power_ground_nets": {"rule_id": "ESP32S3_POWER_GROUND_LOCKED", "severity": "P0", "protected_patterns": ["^VBUS$"]},
        "default_locked_pins": [
            {"mcu_pin": "GPIO20", "rule_id": "R_LOCK", "category": "C", "severity": "P1", "guardrail_action": "CLARIFY", "scope_target": "target_pin_only", "overridable": True, "reason": "child override", "datasheet_section": "s"},
            {"mcu_pin": "GPIO2", "rule_id": "R_NEW", "category": "C", "severity": "P0", "guardrail_action": "BLOCK", "scope_target": "target_pin_only", "overridable": False, "reason": "n", "datasheet_section": "s"},
        ],
        "pins": {
            "GPIO1": {"peripheral_matrix": {"gpio_matrix_routable": {"spi": True}, "dedicated_functions": [{"peripheral": "SPI2", "role": "MISO", "routing": "IO_MUX_DIRECT"}]}},
        },
        "rules": [
            {"rule_id": "R_A", "category": "C", "severity": "P0", "guardrail_action": "BLOCK", "scope_target": "target_pin_only", "priority": 10, "condition": {}, "message_template": "child a", "datasheet_section": "s"},
            {"rule_id": "R_B", "category": "C", "severity": "P0", "guardrail_action": "BLOCK", "scope_target": "target_pin_only", "priority": 5, "condition": {}, "message_template": "b", "datasheet_section": "s"},
        ],
    }
    merged = merge_profiles(child, parent)
    assert merged["profile"] == "child"
    assert merged["power_ground_nets"]["protected_patterns"] == ["^3V3$", "^GND$", "^VBUS$"]
    locked = {entry["mcu_pin"]: entry for entry in merged["default_locked_pins"]}
    assert set(locked) == {"GPIO2", "GPIO20"} and locked["GPIO20"]["reason"] == "child override"
    matrix = merged["pins"]["GPIO1"]["peripheral_matrix"]
    assert matrix["gpio_matrix_routable"] == {"i2c": True, "spi": True}
    assert [(d["peripheral"], d["role"]) for d in matrix["dedicated_functions"]] == [("SPI2", "MISO"), ("UART0", "TX")]
    assert [rule["rule_id"] for rule in merged["rules"]] == ["R_B", "R_A"]
    assert merged["rules"][1]["message_template"] == "child a"
    assert [entry["mcu_pin"] for entry in merged["default_locked_pins"]] == ["GPIO2", "GPIO20"]


def test_rule_three_category_is_pin_unavailable_and_schema_pins_it(validator):
    profile = load_profile(CONSTRAINTS, "esp32_s3_generic", validator=validator)
    categories = {rule["rule_id"]: rule["category"] for rule in profile.rules}
    assert categories["ESP32S3_PIN_UNAVAILABLE"] == "PIN_UNAVAILABLE"
    assert categories["ESP32S3_LOCKED_PIN"] == "LOCKED_PIN_VIOLATION"

    _schema, instance = load_schema(CONSTRAINTS)
    import yaml

    document = yaml.safe_load((CONSTRAINTS / "esp32_s3_generic.yaml").read_text(encoding="utf-8"))
    assert validate_profile_document(document, instance) == []
    broken = copy.deepcopy(document)
    rule = next(item for item in broken["rules"] if item["rule_id"] == "ESP32S3_PIN_UNAVAILABLE")
    rule["category"] = "LOCKED_PIN_VIOLATION"
    errors = validate_profile_document(broken, instance)
    assert errors and any("category" in error for error in errors)


def test_schema_is_found_next_to_profiles():
    assert find_schema(CONSTRAINTS).name == "mcu_constraints.schema.json"
