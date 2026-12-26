"""T1.4 · 跨层语义审计（D1）：Case 0 健康基线零误报 + Case 1 埋雷检出 + 零写入。"""

from __future__ import annotations

import json

import pytest
import yaml

from tests.support import copy_fixture, repo_path, tree_snapshot

CONSTRAINTS = str(repo_path("configs", "mcu"))
EPRJ3 = "hardware/esp32s3-demo/esp32s3-demo.eprj3"
HEADER = "firmware/main/board_pins.h"
ENET_REL = "hardware/esp32s3-demo/exports/esp32s3-demo-Schematic.enet"

CASE1_MACROS = {
    "PIN_PSRAM_CS": 35,
    "PIN_FLASH_CS": 26,
    "PIN_USB_FN": 19,
    "PIN_ADC2_SENSE": 11,
    "PIN_OUT_ONLY": 46,
}


def init_argv() -> list[str]:
    return [
        "init",
        "--eprj3", EPRJ3,
        "--firmware-header", HEADER,
        "--profile", "esp32_s3_n16r8",
        "--constraints-dir", CONSTRAINTS,
    ]


def prepare_demo(run_cli, tmp_path, *, case1: bool = False):
    """复制逻辑夹具；Case 1 在 init 前注入网表/固件埋雷，在 init 后注入契约与软硬漂移。"""
    demo = copy_fixture(dest=tmp_path / "demo")
    netlist_path = demo / ENET_REL
    header_path = demo / HEADER

    if case1:
        payload = json.loads(netlist_path.read_text(encoding="utf-8"))
        components = payload["components"]
        u1 = components["gge1"]["pinInfoMap"]
        # BUG-01: status_led 接到 GPIO45（Strapping）
        u1["4"]["name"] = "IO45"
        # BUG-02/03/04/05/06: 新增外设信号到风险脚
        extra_pins = [
            ("100", "IO35", "PSRAM_CS"),
            ("101", "IO26", "FLASH_CS"),
            ("102", "IO19", "USB_FN"),
            ("103", "IO11", "ADC2_SENSE"),
            ("104", "IO46", "OUT_ONLY"),
        ]
        for key, name, net in extra_pins:
            u1[key] = {
                "name": name,
                "number": key,
                "net": net,
                "pinClass": "",
                "pinDifferentialPairClass": "",
                "props": {"Pin Number": key},
            }
        # BUG-09: UART1 TX 对端引脚名改成 TXD（TX-TX 同名对接）
        for pin in components["gge7"]["pinInfoMap"].values():
            if pin.get("net") == "UART1_TXD":
                pin["name"] = "TXD"
        # BUG-08: I2C 上拉电阻另一端改接地（不再构成上拉）
        for uid in ("gge5", "gge6"):
            for pin in components[uid]["pinInfoMap"].values():
                if pin.get("net") == "3V3":
                    pin["net"] = "GND"
        netlist_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        text = header_path.read_text(encoding="utf-8")
        text = text.replace("#define PIN_STATUS_LED      4", "#define PIN_STATUS_LED      45")
        extra_lines = "\n".join(f"#define {name:<19}{value}" for name, value in CASE1_MACROS.items())
        text = text.replace("\n#endif // __BOARD_PINS_H__", f"\n{extra_lines}\n\n#endif // __BOARD_PINS_H__")
        header_path.write_text(text, encoding="utf-8")

    init = run_cli(*init_argv(), cwd=demo)
    assert init.returncode == 0, init.stdout + init.stderr

    if case1:
        contract_path = demo / "pin_contract.yaml"
        document = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
        document["baseline"]["mcu"]["wifi_enabled"] = True
        document["locked_pins"] = ["GPIO19", "GPIO20"]
        by_id = {signal["id"]: signal for signal in document["signals"]}
        by_id["status_led"].update({"bus": "GPIO", "role": "OUTPUT"})
        by_id["oled_i2c_sda"].update({"bus": "I2C0", "role": "SDA"})
        by_id["oled_i2c_scl"].update({"bus": "I2C0", "role": "SCL"})
        by_id["uart_tx"].update({"bus": "UART1", "role": "TX"})
        by_id["uart_rx"].update({"bus": "UART1", "role": "RX"})
        by_id["psram_cs"].update({"bus": "GPIO", "role": "OUTPUT"})
        by_id["flash_cs"].update({"bus": "GPIO", "role": "OUTPUT"})
        by_id["usb_fn"].update({"bus": "GPIO", "role": "OUTPUT"})
        by_id["out_only"].update({"bus": "GPIO", "role": "OUTPUT"})
        by_id["adc2_sense"].update({"bus": "ADC", "role": "ADC_IN", "constraints": {"adc_required": True}})
        by_id["user_button"].update({"bus": "GPIO", "role": "INPUT"})
        contract_path.write_text(
            yaml.safe_dump(document, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
        # BUG-10: 硬件把 user_button 从 GPIO14 改到 GPIO10，固件宏仍为 14 -> HW_ONLY_CHANGED
        payload = json.loads(netlist_path.read_text(encoding="utf-8"))
        for pin in payload["components"]["gge1"]["pinInfoMap"].values():
            if pin.get("name") == "IO14":
                pin["name"] = "IO10"
        netlist_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    return demo


def audit_args() -> list[str]:
    return ["audit", "--constraints-dir", CONSTRAINTS]


# ---------------------------------------------------------------- Case 0
def test_case0_healthy_baseline_zero_p0_and_zero_writes(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml")

    result = run_cli(*audit_args(), cwd=demo)

    assert result.returncode == 0, result.stdout + result.stderr
    envelope = json.loads(result.stdout)
    assert envelope["command"] == "audit"
    assert envelope["status"] == "ok" and envelope["exit_code"] == 0
    assert envelope["writes_performed"] is False and envelope["error"] is None
    data = envelope["data"]
    assert data["summary"] == {
        "total_signals": 7,
        "aligned": 7,
        "hw_only_changed": 0,
        "fw_only_changed": 0,
        "both_converged": 0,
        "conflict_diverged": 0,
        "orphan_hw": 0,
        "orphan_fw": 0,
        "p0_count": 0,
        "p1_count": 0,
        "p2_count": 0,
    }
    assert data["findings"] == []
    assert {item["state"] for item in data["signal_states"]} == {"ALIGNED"}
    assert data["file_hashes_before"] == data["file_hashes_after"]
    assert tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml") == before


# ---------------------------------------------------------------- Case 1
def test_case1_nine_landmines_all_detected_with_anchors_and_zero_writes(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path, case1=True)
    before = tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml")

    result = run_cli(*audit_args(), cwd=demo)

    assert result.returncode == 2, result.stdout + result.stderr
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "findings" and envelope["exit_code"] == 2
    assert envelope["writes_performed"] is False and envelope["error"] is None
    data = envelope["data"]
    findings = data["findings"]
    rule_ids = {item["rule_id"] for item in findings}

    expected = {
        "ESP32S3_STRAPPING_PIN",      # BUG-01
        "ESP32S3_OCTAL_PSRAM_RESERVED",  # BUG-02
        "ESP32S3_SPI_FLASH_RESERVED",    # BUG-03
        "ESP32S3_LOCKED_PIN",            # BUG-04
        "ESP32S3_USB_JTAG_CONFLICT",     # BUG-04
        "ESP32S3_ADC2_WIFI_CONFLICT",    # BUG-05
        "ESP32S3_INPUT_ONLY_AS_OUTPUT",  # BUG-06
        "BUS_I2C_MISSING_PULLUP",        # BUG-08
        "BUS_UART_TX_TX_SWAP",           # BUG-09
        "SYNC_DRIFT",                    # BUG-10
    }
    assert expected <= rule_ids, f"missing rule_ids: {sorted(expected - rule_ids)}"
    assert data["summary"]["p0_count"] >= 8
    assert data["summary"]["p1_count"] >= 2

    # BUG-10：三方状态机识别 HW_ONLY_CHANGED，并带网表/固件双锚点
    states = {item["signal_id"]: item for item in data["signal_states"]}
    assert states["user_button"]["state"] == "HW_ONLY_CHANGED"
    drift = next(item for item in findings if item["rule_id"] == "SYNC_DRIFT")
    assert drift["category"] == "SYNC_DRIFT" and drift["severity"] == "P0"
    assert drift["signal_id"] == "user_button"
    assert drift["hw_anchor"]["mcu_pin"] == "GPIO10"
    assert drift["fw_anchor"]["macro"] == "PIN_USER_BUTTON"

    # 每条 finding 字段契约 + 锚点
    for item in findings:
        assert item["finding_id"].startswith("FND-")
        assert item["severity"] in ("P0", "P1", "P2")
        assert item["category"] in (
            "SYNC_DRIFT", "THREE_WAY_CONFLICT", "STRAPPING_PIN", "FLASH_PSRAM_RESERVED",
            "USB_JTAG_CONFLICT", "ADC2_WIFI_CONFLICT", "INPUT_ONLY_OUTPUT", "BUS_TOPOLOGY",
            "LOCKED_PIN_VIOLATION", "PIN_UNAVAILABLE", "POWER_NET_VIOLATION", "ORPHAN_SIGNAL",
        )
        assert item["recommendation"]
        if item["category"] == "BUS_TOPOLOGY":
            assert item["datasheet_ref"]
            assert item["hw_anchor"]["file"] == ENET_REL
        if item["rule_id"].startswith("ESP32S3_"):
            assert item["datasheet_ref"]
            assert item["hw_anchor"]["mcu_pin"] is not None
            assert item["hw_anchor"]["net"] is not None

    # 精准命中：I2C 两条、UART 一条、Strapping 至少 status_led 一条
    assert {item["signal_id"] for item in findings if item["rule_id"] == "BUS_I2C_MISSING_PULLUP"} == {
        "oled_i2c_scl", "oled_i2c_sda",
    }
    assert [item["signal_id"] for item in findings if item["rule_id"] == "BUS_UART_TX_TX_SWAP"] == ["uart_tx"]
    assert "status_led" in {
        item["signal_id"] for item in findings if item["rule_id"] == "ESP32S3_STRAPPING_PIN"
    }
    assert {
        item["signal_id"] for item in findings if item["rule_id"] == "ESP32S3_ADC2_WIFI_CONFLICT"
    } == {"adc2_sense"}
    locked = next(item for item in findings if item["rule_id"] == "ESP32S3_LOCKED_PIN")
    assert locked["category"] == "LOCKED_PIN_VIOLATION"

    assert data["file_hashes_before"] == data["file_hashes_after"]
    assert tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml") == before


def test_unavailable_pin_finding_uses_pin_unavailable_category(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    netlist_path = demo / ENET_REL
    payload = json.loads(netlist_path.read_text(encoding="utf-8"))
    for pin in payload["components"]["gge1"]["pinInfoMap"].values():
        if pin.get("name") == "IO14":
            pin["name"] = "IO22"
    netlist_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    result = run_cli(*audit_args(), cwd=demo)

    assert result.returncode == 2, result.stdout + result.stderr
    findings = json.loads(result.stdout)["data"]["findings"]
    unavailable = [item for item in findings if item["rule_id"] == "ESP32S3_PIN_UNAVAILABLE"]
    assert unavailable, findings
    assert {item["category"] for item in unavailable} == {"PIN_UNAVAILABLE"}
    assert unavailable[0]["signal_id"] == "user_button"
    assert unavailable[0]["hw_anchor"]["mcu_pin"] == "GPIO22"


# ---------------------------------------------------------------- 阈值、导出与错误路径
def test_fail_on_threshold_changes_exit_code_but_not_findings(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path, case1=True)

    none_result = run_cli(*audit_args(), "--fail-on", "none", cwd=demo)
    assert none_result.returncode == 0
    none_env = json.loads(none_result.stdout)
    assert none_env["status"] == "ok" and none_env["data"]["findings"]

    p1_result = run_cli(*audit_args(), "--fail-on", "P1", cwd=demo)
    assert p1_result.returncode == 2


def test_audit_report_export_is_outside_writes_performed(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    result = run_cli(*audit_args(), "--output", "audit-report.json", cwd=demo)

    assert result.returncode == 0
    envelope = json.loads(result.stdout)
    assert envelope["writes_performed"] is False
    assert envelope["report_exported_to"].endswith("/audit-report.json")
    exported = json.loads((demo / "audit-report.json").read_text(encoding="utf-8"))
    assert exported["command"] == "audit" and exported["exit_code"] == 0


def test_protected_output_path_is_exit10_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml")

    result = run_cli(*audit_args(), "--output", "pin_contract.yaml", cwd=demo)

    assert result.returncode == 10
    envelope = json.loads(result.stdout)
    assert envelope["error"]["code"] == "PROTECTED_OUTPUT_PATH"
    assert envelope["writes_performed"] is False
    assert tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml") == before


def test_missing_contract_is_exit10_with_example_a_code(run_cli, tmp_path):
    result = run_cli("audit", "--constraints-dir", CONSTRAINTS, cwd=tmp_path)
    assert result.returncode == 10
    envelope = json.loads(result.stdout)
    assert envelope["error"]["code"] == "CONTRACT_NOT_FOUND"
    assert envelope["writes_performed"] is False


@pytest.mark.parametrize("level", ["P0", "P1", "P2", "none"])
def test_fail_on_accepts_all_contract_levels(run_cli, tmp_path, level):
    demo = prepare_demo(run_cli, tmp_path)
    result = run_cli(*audit_args(), "--fail-on", level, cwd=demo)
    assert result.returncode == 0
