"""T3.1 · 确定性非法拦截与追问护栏（D3）：Case 4 / GRD-01~GRD-05 + 零写入。"""

from __future__ import annotations

import json

import pytest
import yaml

from tests.audit.test_audit import prepare_demo
from tests.support import repo_path, tree_snapshot

CONSTRAINTS = str(repo_path("configs", "mcu"))


def guard(*extra: str) -> list[str]:
    return ["guardrail", "--constraints-dir", CONSTRAINTS, *extra]


def snapshot(demo):
    return tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml")


def add_locked(demo, pins: list[str]) -> None:
    path = demo / "pin_contract.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["locked_pins"] = pins
    path.write_text(yaml.safe_dump(document, allow_unicode=True, sort_keys=False), encoding="utf-8")


def assert_raw_zero_write(envelope, before, demo):
    assert envelope["writes_performed"] is False
    assert snapshot(demo) == before
    assert envelope["data"]["file_hashes_before"] == envelope["data"]["file_hashes_after"]


# ---------------------------------------------------------------- GRD-01 电源/地
@pytest.mark.parametrize("net", ["GND", "3V3", "5V", "VBUS"])
def test_grd01_power_ground_net_blocked(run_cli, tmp_path, net):
    demo = prepare_demo(run_cli, tmp_path)
    before = snapshot(demo)

    result = run_cli(*guard("--action", "check_pin", "--net", net), cwd=demo)

    assert result.returncode == 4
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "blocked"
    assert envelope["error"]["code"] == "GUARDRAIL_BLOCKED"
    assert [item["rule_id"] for item in envelope["data"]["blocked_by"]] == ["ESP32S3_POWER_GROUND_LOCKED"]
    assert envelope["data"]["decision"] == "BLOCK"
    assert_raw_zero_write(envelope, before, demo)


def test_grd01_target_pin_named_as_power_net_blocked(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = snapshot(demo)

    result = run_cli(*guard("--signal", "status_led", "--to-pin", "GND"), cwd=demo)

    assert result.returncode == 4
    envelope = json.loads(result.stdout)
    assert envelope["data"]["blocked_by"][0]["rule_id"] == "ESP32S3_POWER_GROUND_LOCKED"
    assert_raw_zero_write(envelope, before, demo)


# ---------------------------------------------------------------- GRD-02 锁定脚
def test_grd02_locked_pin_target_and_source_blocked(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    add_locked(demo, ["GPIO0", "GPIO19", "GPIO20"])
    before = snapshot(demo)

    into_locked = run_cli(*guard("--signal", "status_led", "--to-pin", "GPIO0"), cwd=demo)
    assert into_locked.returncode == 4
    envelope = json.loads(into_locked.stdout)
    rules = [item["rule_id"] for item in envelope["data"]["blocked_by"]]
    assert "ESP32S3_LOCKED_PIN" in rules
    locked_hit = next(
        item for item in envelope["data"]["blocked_by"] if item["rule_id"] == "ESP32S3_LOCKED_PIN"
    )
    assert locked_hit["category"] == "LOCKED_PIN_VIOLATION"
    assert_raw_zero_write(envelope, before, demo)

    # 源脚同样被锁定脚规则拦截（迁出端）
    lock_led = demo / "pin_contract.yaml"
    document = yaml.safe_load(lock_led.read_text(encoding="utf-8"))
    for signal in document["signals"]:
        if signal["id"] == "status_led":
            signal["constraints"] = {"locked": True}
    lock_led.write_text(yaml.safe_dump(document, allow_unicode=True, sort_keys=False), encoding="utf-8")
    before2 = snapshot(demo)
    from_locked = run_cli(*guard("--signal", "status_led", "--to-pin", "GPIO12"), cwd=demo)
    assert from_locked.returncode == 4
    envelope2 = json.loads(from_locked.stdout)
    assert envelope2["data"]["blocked_by"][0]["rule_id"] == "ESP32S3_LOCKED_PIN"
    assert_raw_zero_write(envelope2, before2, demo)


# ---------------------------------------------------------------- GRD-03 Flash/PSRAM
@pytest.mark.parametrize(
    ("pin", "rule_id"),
    [
        ("GPIO35", "ESP32S3_OCTAL_PSRAM_RESERVED"),
        ("GPIO26", "ESP32S3_SPI_FLASH_RESERVED"),
    ],
)
def test_grd03_reserved_flash_psram_pins_blocked(run_cli, tmp_path, pin, rule_id):
    demo = prepare_demo(run_cli, tmp_path)
    before = snapshot(demo)

    result = run_cli(*guard("--signal", "status_led", "--to-pin", pin), cwd=demo)

    assert result.returncode == 4
    envelope = json.loads(result.stdout)
    assert envelope["data"]["blocked_by"][0]["rule_id"] == rule_id
    assert envelope["data"]["blocked_by"][0]["datasheet_ref"]
    assert_raw_zero_write(envelope, before, demo)


# ---------------------------------------------------------------- GRD-04 仅输入 / 不可用
@pytest.mark.parametrize(
    ("pin", "role", "rule_id", "category"),
    [
        ("GPIO46", "OUTPUT", "ESP32S3_INPUT_ONLY_AS_OUTPUT", "INPUT_ONLY_OUTPUT"),
        ("GPIO22", "OUTPUT", "ESP32S3_PIN_UNAVAILABLE", "PIN_UNAVAILABLE"),
    ],
)
def test_grd04_input_only_or_unavailable_pin_blocked(run_cli, tmp_path, pin, role, rule_id, category):
    demo = prepare_demo(run_cli, tmp_path)
    before = snapshot(demo)

    result = run_cli(*guard("--action", "check_pin", "--to-pin", pin, "--role", role), cwd=demo)

    assert result.returncode == 4
    envelope = json.loads(result.stdout)
    hits = {item["rule_id"]: item for item in envelope["data"]["blocked_by"]}
    assert rule_id in hits
    assert hits[rule_id]["category"] == category
    assert_raw_zero_write(envelope, before, demo)


# ---------------------------------------------------------------- GRD-05 已占用 / 欠约束 / USB JTAG
def test_grd05_occupied_pin_returns_clarification_with_options(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = snapshot(demo)

    result = run_cli(*guard("--signal", "status_led", "--to-pin", "GPIO1"), cwd=demo)

    assert result.returncode == 5
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "needs_clarification"
    assert envelope["error"]["code"] == "NEEDS_CLARIFICATION"
    assert envelope["data"]["decision"] == "CLARIFY"
    assert [item["rule_id"] for item in envelope["data"]["blocked_by"]] == ["pin_occupied"]
    questions = envelope["data"]["clarification_questions"]
    assert len(questions) == 1
    assert questions[0]["question_id"] == "q_pin_occupied"
    assert "GPIO1" in questions[0]["prompt"]
    assert questions[0]["options"]
    assert_raw_zero_write(envelope, before, demo)


def test_grd05_underspecified_remap_returns_clarification(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = snapshot(demo)

    result = run_cli(*guard("--action", "remap"), cwd=demo)

    assert result.returncode == 5
    envelope = json.loads(result.stdout)
    assert envelope["data"]["decision"] == "CLARIFY"
    assert envelope["data"]["blocked_by"][0]["rule_id"] == "underspecified"
    assert envelope["data"]["clarification_questions"][0]["question_id"] == "q_underspecified"
    assert_raw_zero_write(envelope, before, demo)


def test_usb_jtag_pin_requires_clarification(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = snapshot(demo)

    result = run_cli(*guard("--signal", "status_led", "--to-pin", "GPIO19"), cwd=demo)

    assert result.returncode == 5
    envelope = json.loads(result.stdout)
    assert [item["rule_id"] for item in envelope["data"]["blocked_by"]] == ["ESP32S3_USB_JTAG_CONFLICT"]
    assert envelope["data"]["clarification_questions"]
    assert_raw_zero_write(envelope, before, demo)


# ---------------------------------------------------------------- ALLOW 与候选脚
def test_allow_returns_legal_alternatives_sorted_and_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = snapshot(demo)

    result = run_cli(*guard("--signal", "status_led", "--to-pin", "GPIO12"), cwd=demo)

    assert result.returncode == 0
    envelope = json.loads(result.stdout)
    data = envelope["data"]
    assert envelope["status"] == "ok" and envelope["error"] is None
    assert data["decision"] == "ALLOW" and data["blocked_by"] == []
    assert data["clarification_questions"] == []
    alternatives = data["alternatives"]
    assert alternatives and [item["gpio_num"] for item in alternatives] == sorted(
        item["gpio_num"] for item in alternatives
    )
    assert all(set(item) == {"mcu_pin", "gpio_num", "reason", "caveats"} for item in alternatives)
    assert_raw_zero_write(envelope, before, demo)


def test_remap_auto_allows_with_candidates_without_writing(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = snapshot(demo)

    result = run_cli(*guard("--signal", "status_led", "--to-pin", "auto"), cwd=demo)

    assert result.returncode == 0
    envelope = json.loads(result.stdout)
    assert envelope["data"]["decision"] == "ALLOW"
    assert envelope["data"]["evaluated_target"]["to_pin"] is None
    assert envelope["data"]["alternatives"]
    assert_raw_zero_write(envelope, before, demo)


# ---------------------------------------------------------------- 参数一致性 / 错误路径
def test_explicit_mismatch_with_derived_topology_is_exit10(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = snapshot(demo)

    for argv in (
        guard("--signal", "status_led", "--bus", "ADC"),
        guard("--signal", "status_led", "--role", "INPUT"),
        guard("--signal", "status_led", "--from-pin", "GPIO9"),
        guard("--signal", "status_led", "--net", "GND"),
    ):
        result = run_cli(*argv, cwd=demo)
        assert result.returncode == 10, argv
        envelope = json.loads(result.stdout)
        assert envelope["error"]["code"] == "GUARDRAIL_INPUT_MISMATCH"
        assert envelope["writes_performed"] is False
    assert snapshot(demo) == before


def test_sync_action_blocks_risky_current_hw_pin(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path, case1=True)
    before = snapshot(demo)

    result = run_cli(*guard("--action", "sync", "--signal", "status_led"), cwd=demo)

    assert result.returncode == 4
    envelope = json.loads(result.stdout)
    assert "ESP32S3_STRAPPING_PIN" in {
        item["rule_id"] for item in envelope["data"]["blocked_by"]
    }
    assert_raw_zero_write(envelope, before, demo)


def test_check_pin_requires_pin_or_net(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    result = run_cli(*guard("--action", "check_pin"), cwd=demo)
    assert result.returncode == 10
    assert json.loads(result.stdout)["error"]["code"] == "INVALID_INPUT_OR_SCHEMA"


def test_protected_output_path_is_exit10_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = snapshot(demo)

    result = run_cli(*guard("--action", "check_pin", "--to-pin", "GPIO12", "--output", "pin_contract.yaml"), cwd=demo)
    assert result.returncode == 10
    assert json.loads(result.stdout)["error"]["code"] == "PROTECTED_OUTPUT_PATH"
    assert snapshot(demo) == before
