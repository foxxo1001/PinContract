"""T1.3 · 两套校验器语义等价守护：``pin_contract.schema.json`` ↔ ``src/tools/contract/schema.py``。

运行时走 Python 校验器，CI/外部走 JSON Schema；两者对同一份文档的「合法/非法」判定必须一致。
用例以一份合法基线为种子，逐项注入违约变异，断言两套校验器同时拒绝（或同时放行）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from src.tools.contract.hashing import contract_content_sha256
from src.tools.contract.schema import validate_contract
from tests.support import repo_path

SCHEMA_PATH = repo_path("configs", "schemas", "pin_contract.schema.json")
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
VALIDATOR = jsonschema.Draft7Validator(SCHEMA)


def seed() -> dict[str, Any]:
    """一份最小合规基线（哈希字段随后回填为真实值）。"""
    doc: dict[str, Any] = {
        "version": "1.0",
        "baseline": {
            "confirmed_at": "2026-12-07T12:00:00+08:00",
            "confirmed_by": "init",
            "eprj3_path": "hardware/esp32s3-demo/esp32s3-demo.eprj3",
            "netlist_path": "hardware/esp32s3-demo/exports/esp32s3-demo-Schematic.enet",
            "firmware_pin_header": "firmware/main/board_pins.h",
            "firmware_project_dir": "firmware",
            "hashes": {
                "eprj3_tree_sha256": "a" * 64,
                "netlist_sha256": "b" * 64,
                "firmware_header_sha256": "c" * 64,
            },
            "mcu": {
                "designator": "U1",
                "part": "ESP32-S3-WROOM-1-N16R8",
                "profile": "esp32_s3_n16r8",
                "wifi_enabled": True,
            },
        },
        "locked_pins": ["GPIO0", "GPIO19", "GPIO20"],
        "locked_pin_reasons": {"GPIO0": "BOOT 按钮"},
        "power_nets": ["VBAT"],
        "signals": [
            {
                "id": "status_led",
                "bus": "GPIO",
                "role": "OUTPUT",
                "hw": {
                    "mcu_pin": "GPIO45",
                    "pad_number": "10",
                    "net": "LED_STAT",
                    "endpoints": ["D1.A", "R8.1"],
                    "sheet": "Sheet1",
                },
                "fw": {
                    "file": "firmware/main/board_pins.h",
                    "macro": "PIN_STATUS_LED",
                    "value": 45,
                    "style": "integer",
                },
                "constraints": {"voltage_domain": "3V3", "allow_strapping": True},
            },
            {
                "id": "oled_i2c_sda",
                "bus": "I2C0",
                "role": "SDA",
                "hw": {"mcu_pin": "GPIO8", "net": "I2C0_SDA", "endpoints": ["J3.4", "R5.1"]},
                "fw": {"file": "firmware/main/board_pins.h", "macro": "PIN_OLED_I2C_SDA", "value": 8},
            },
        ],
    }
    doc["baseline"]["hashes"]["contract_content_sha256"] = contract_content_sha256(doc)
    return doc


def mutate(**path_value: Any) -> Any:
    """返回种子深拷贝；``path__to__key=value`` 设置，``...=DELETE`` 删除。"""
    doc = seed()
    for path, value in path_value.items():
        keys = path.split("__")
        target: Any = doc
        for key in keys[:-1]:
            target = target[int(key)] if isinstance(target, list) else target[key]
        last = keys[-1]
        if value is DELETE:
            if isinstance(target, list):
                target.pop(int(last))
            else:
                target.pop(last, None)
        elif isinstance(target, list):
            target[int(last)] = value
        else:
            target[last] = value
    return doc


DELETE = object()


def both(doc: Any) -> tuple[bool, list[str]]:
    json_ok = VALIDATOR.is_valid(doc)
    errors = validate_contract(doc)
    return json_ok, errors


def assert_both_reject(doc: Any, hint: str) -> None:
    json_ok, errors = both(doc)
    assert not json_ok, f"JSON Schema 未拦截：{hint}"
    assert errors, f"Python 校验器未拦截：{hint}"


def assert_both_accept(doc: Any, hint: str) -> None:
    json_ok, errors = both(doc)
    assert json_ok, f"JSON Schema 误拒：{hint}: {[e.message for e in VALIDATOR.iter_errors(doc)][:2]}"
    assert not errors, f"Python 校验器误拒：{hint}: {errors}"


def test_seed_is_valid_for_both_validators():
    assert_both_accept(seed(), "种子基线")


def test_shipped_schema_is_valid_draft7():
    jsonschema.Draft7Validator.check_schema(SCHEMA)


@pytest.mark.parametrize(
    "hint, doc",
    [
        ("version 为整数 9", mutate(version=9)),
        ("version 为浮点 1.0", mutate(version=1.0)),
        ("version 为 2.0", mutate(version="2.0")),
        ("缺 baseline", mutate(baseline=DELETE)),
        ("confirmed_at 无时区", mutate(baseline__confirmed_at="2026-12-07T12:00:00")),
        ("confirmed_by 为空", mutate(baseline__confirmed_by="")),
        ("eprj3_path 是裸目录", mutate(baseline__eprj3_path="hardware/esp32s3-demo")),
        ("eprj3_path 绝对路径", mutate(baseline__eprj3_path="D:/work/demo.eprj3")),
        ("eprj3_path 以 / 开头", mutate(baseline__eprj3_path="/work/demo.eprj3")),
        ("netlist_path 非 .enet", mutate(baseline__netlist_path="hardware/demo.json")),
        ("firmware_pin_header 缺失", mutate(baseline__firmware_pin_header=DELETE)),
        ("firmware_project_dir 绝对路径", mutate(baseline__firmware_project_dir="C:\\fw")),
        ("hashes 缺 netlist_sha256", mutate(baseline__hashes__netlist_sha256=DELETE)),
        ("hash 值大写", mutate(baseline__hashes__netlist_sha256="B" * 64)),
        ("hash 值短位", mutate(baseline__hashes__firmware_header_sha256="abc")),
        ("contract_content_sha256 非法", mutate(baseline__hashes__contract_content_sha256="zz")),
        ("mcu 缺 profile", mutate(baseline__mcu__profile=DELETE)),
        ("wifi_enabled 为字符串", mutate(baseline__mcu__wifi_enabled="yes")),
        ("locked_pins 缺失", mutate(locked_pins=DELETE)),
        ("locked_pins 含非法脚名", mutate(locked_pins=["GPIO0", "IO1"])),
        ("signals 为空", mutate(signals=[])),
        ("signal id 大写", mutate(signals__0__id="Status_LED")),
        ("signal id 单字符", mutate(signals__0__id="a")),
        ("signal bus 非法", mutate(signals__0__bus="I2C9")),
        ("signal role 非法", mutate(signals__0__role="PULLUP")),
        ("mcu_pin 非法", mutate(signals__0__hw__mcu_pin="45")),
        ("endpoints 含空串", mutate(signals__0__hw__endpoints=["D1.A", ""])),
        ("endpoints 非数组", mutate(signals__0__hw__endpoints="D1.A")),
        ("pad_number 为整数", mutate(signals__0__hw__pad_number=10)),
        ("fw.file 绝对路径", mutate(signals__0__fw__file="/fw/board_pins.h")),
        ("fw.macro 小写", mutate(signals__0__fw__macro="pin_status_led")),
        ("fw.value 为字符串", mutate(signals__0__fw__value="45")),
        ("fw.value 为布尔", mutate(signals__0__fw__value=True)),
        ("fw.style 非法", mutate(signals__0__fw__style="hex")),
        ("constraints 未知键", mutate(signals__0__constraints__drive_strength="20mA")),
        ("constraints 类型错", mutate(signals__0__constraints__adc_required="true")),
        ("signal 未知顶层键", mutate(signals__0__nickname="LED")),
        ("baseline 未知键", mutate(baseline__note="free text")),
        ("根未知键", mutate(extra="x")),
    ],
)
def test_both_validators_reject_the_same_mutations(hint, doc):
    assert_both_reject(doc, hint)


@pytest.mark.parametrize(
    "hint, doc",
    [
        ("空 locked_pins", mutate(locked_pins=[], locked_pin_reasons=DELETE)),
        ("netlist_path 为 null", mutate(baseline__netlist_path=None)),
        ("firmware_project_dir 为 null", mutate(baseline__firmware_project_dir=None)),
        ("省略 wifi_enabled", mutate(baseline__mcu__wifi_enabled=DELETE)),
        ("省略 contract_content_sha256", mutate(baseline__hashes__contract_content_sha256=DELETE)),
        ("省略 signal.constraints", mutate(signals__0__constraints=DELETE)),
        ("pad_number / sheet 为 null", mutate(signals__0__hw__pad_number=None, signals__0__hw__sheet=None)),
        ("反斜杠-free 相对子目录路径", mutate(baseline__firmware_pin_header="fw/main/board_pins.h")),
    ],
)
def test_both_validators_accept_the_same_optional_shapes(hint, doc):
    assert_both_accept(doc, hint)


def test_version_nine_is_blocked_after_yaml_round_trip():
    """CI ``yaml-schema`` 门的同一反例：``version: 9`` 必须被拦（字符串而非数字）。"""
    text = yaml.safe_dump(seed(), allow_unicode=True, sort_keys=False).replace("version: '1.0'", "version: 9", 1)
    doc = yaml.safe_load(text)
    assert_both_reject(doc, "YAML 回读后的 version: 9")


def test_example_contract_in_examples_dir_validates(tmp_path):
    """``examples/**/pin_contract*.yaml`` 一经落位即受同一 Schema 约束（此处以种子代验证流水线）。"""
    target = tmp_path / "pin_contract.yaml"
    target.write_text(yaml.safe_dump(seed(), allow_unicode=True, sort_keys=False), encoding="utf-8")
    doc = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert_both_accept(doc, "落盘回读的基线")
    assert Path(SCHEMA_PATH).name == "pin_contract.schema.json"



def test_python_validator_adds_signal_id_uniqueness():
    """信号 id 唯一性由 Python 校验器额外保证（JSON Schema draft-07 不便表达按键唯一）。"""
    doc = mutate(signals__1__id="status_led")
    assert VALIDATOR.is_valid(doc)
    assert any("信号 ID 重复" in error for error in validate_contract(doc))
