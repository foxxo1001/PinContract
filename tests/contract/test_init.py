"""T1.3 · ``pincontract init`` 引擎：新建 / 覆盖 / 零写入与故障注入（INTERFACES §2.5 v1.2 写入契约）。"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from src.tools.contract import init as init_mod
from src.tools.contract.digest import digests_equivalent
from src.tools.contract.init import InitRequest, run_init
from src.tools.exit_codes import (
    APPLY_FAILED_ROLLED_BACK,
    INTERNAL_ERROR,
    INVALID_INPUT_OR_SCHEMA,
    OK,
    ROLLBACK_FAILED_CRITICAL,
)
from src.tools.tx import snapshot as tx_mod
from tests.support import copy_fixture, repo_path, sha256_file, tree_snapshot

CONSTRAINTS = str(repo_path("configs", "mcu"))
SCHEMA = json.loads(repo_path("configs", "schemas", "pin_contract.schema.json").read_text(encoding="utf-8"))


@pytest.fixture
def demo(tmp_path) -> Path:
    return copy_fixture(dest=tmp_path / "demo")


def request_for(demo: Path, **overrides) -> InitRequest:
    base = {
        "cwd": demo,
        "eprj3": "hardware/esp32s3-demo/esp32s3-demo.eprj3",
        "firmware_header": "firmware/main/board_pins.h",
        "profile": "esp32_s3_n16r8",
        "constraints_dir": CONSTRAINTS,
        "env": {},
        "git_toplevel": lambda _cwd: None,
    }
    base.update(overrides)
    return InitRequest(**base)


def guard(demo: Path) -> dict[str, str]:
    """受保护制品的进程外独立快照（不含待写的基线文件）。"""
    return tree_snapshot(demo / "hardware", demo / "firmware")


# ---------------------------------------------------------------- 新建模式
def test_new_mode_writes_valid_baseline_and_leaves_artifacts_untouched(demo):
    before = guard(demo)

    outcome = run_init(request_for(demo))

    assert (outcome.exit_code, outcome.status, outcome.writes_performed) == (OK, "applied", True)
    data = outcome.data
    assert data["snapshot"] is None  # 新建模式无前状态可快照
    assert data["overwritten"] is False
    assert data["signals_bound"] == 7
    assert data["unmatched_hw_pins"] == []  # 未入网的 IO5 不参与绑定，也不算「未匹配」
    assert data["unmatched_fw_macros"] == []
    assert data["file_hashes_before"]["contract_sha256"] is None
    assert data["file_hashes_after"]["contract_sha256"] == sha256_file(demo / "pin_contract.yaml")
    assert data["file_hashes_after"]["integrity_anomalies"] == []

    assert guard(demo) == before  # .eprj3 工程树与固件：完整路径集合 + 逐文件原始字节零变化
    assert sorted(p.name for p in demo.iterdir()) == ["firmware", "hardware", "pin_contract.yaml"]  # 无临时文件残留

    contract = demo / "pin_contract.yaml"
    assert b"\r\n" not in contract.read_bytes()
    document = yaml.safe_load(contract.read_text(encoding="utf-8"))
    assert jsonschema.Draft7Validator(SCHEMA).is_valid(document)
    assert document["baseline"]["confirmed_by"] == "init"
    assert document["baseline"]["netlist_path"] == "hardware/esp32s3-demo/exports/esp32s3-demo-Schematic.enet"
    assert document["baseline"]["firmware_project_dir"] == "firmware"  # 工程根而非组件目录 main/
    assert document["baseline"]["mcu"] == {
        "designator": "U1", "part": "ESP32-S3-WROOM-1-N16R8",
        "profile": "esp32_s3_n16r8", "wifi_enabled": False,
    }
    by_id = {signal["id"]: signal for signal in document["signals"]}
    assert by_id["status_led"] == {
        "id": "status_led", "bus": "GPIO", "role": "BIDIR",
        "hw": {"mcu_pin": "GPIO4", "pad_number": "4", "net": "LED_STAT", "endpoints": ["R8.1"]},
        "fw": {"file": "firmware/main/board_pins.h", "macro": "PIN_STATUS_LED", "value": 4, "style": "integer"},
    }
    assert by_id["uart_tx"]["fw"]["style"] == "gpio_num_enum"
    assert by_id["user_button"]["fw"]["value"] == 14


def test_existing_baseline_without_force_confirm_is_exit10_zero_write(demo):
    assert run_init(request_for(demo)).exit_code == OK
    contract = demo / "pin_contract.yaml"
    before = sha256_file(contract)

    outcome = run_init(request_for(demo))

    assert outcome.exit_code == INVALID_INPUT_OR_SCHEMA and outcome.writes_performed is False
    assert outcome.error["code"] == "CONTRACT_ALREADY_EXISTS"
    assert sha256_file(contract) == before


def test_eprj3_directory_or_missing_entry_is_rejected_without_writing(demo):
    before = guard(demo)
    for bad in ("hardware/esp32s3-demo", "hardware/esp32s3-demo/missing.eprj3", "firmware/CMakeLists.txt"):
        outcome = run_init(request_for(demo, eprj3=bad))
        assert outcome.exit_code == INVALID_INPUT_OR_SCHEMA, bad
        assert outcome.error["code"] == "INVALID_EPRJ3_ENTRY_PATH", bad
    assert not (demo / "pin_contract.yaml").exists()
    assert guard(demo) == before


def test_missing_required_arguments_are_exit10(demo):
    cases = [
        ({"eprj3": None}, "INVALID_EPRJ3_ENTRY_PATH"),
        ({"firmware_header": None}, "FIRMWARE_HEADER_NOT_FOUND"),
        ({"profile": None}, "INVALID_INPUT_OR_SCHEMA"),
        ({"profile": "esp32_s3_does_not_exist"}, "CONSTRAINTS_NOT_FOUND"),
    ]
    for overrides, code in cases:
        outcome = run_init(request_for(demo, **overrides))
        assert outcome.exit_code == INVALID_INPUT_OR_SCHEMA, overrides
        assert outcome.error["code"] == code, overrides
    assert not (demo / "pin_contract.yaml").exists()


def test_output_inside_protected_tree_is_rejected(demo):
    before = guard(demo)
    outcome = run_init(request_for(demo, output="hardware/esp32s3-demo/pin_contract.yaml"))
    assert outcome.exit_code == INVALID_INPUT_OR_SCHEMA and outcome.writes_performed is False
    assert outcome.error["code"] == "PROTECTED_OUTPUT_PATH"
    assert not (demo / "hardware" / "esp32s3-demo" / "pin_contract.yaml").exists()
    assert guard(demo) == before


def test_output_that_cannot_address_firmware_relatively_is_exit10(demo):
    """基线必须放在能同时相对表达 .eprj3 与固件头的目录：放不下的位置直接拒绝，不写任何文件。"""
    outcome = run_init(request_for(demo, output="hardware/pin_contract.yaml"))
    assert outcome.exit_code == INVALID_INPUT_OR_SCHEMA
    assert outcome.error["code"] == "INVALID_CONTRACT_PATH"
    assert not (demo / "hardware" / "pin_contract.yaml").exists()


def test_ambiguous_netlist_candidates_refuse_to_guess(demo):
    exports = demo / "hardware" / "esp32s3-demo" / "exports"
    (exports / "esp32s3-demo-Schematic.enet").rename(exports / "demo-a.enet")
    (exports / "demo-b.enet").write_bytes(b"{}")
    outcome = run_init(request_for(demo))
    assert outcome.exit_code == INVALID_INPUT_OR_SCHEMA
    assert outcome.error["code"] == "AMBIGUOUS_NETLIST_CANDIDATES"


def test_schematic_netlist_wins_over_pcb_netlist(demo):
    exports = demo / "hardware" / "esp32s3-demo" / "exports"
    (exports / "esp32s3-demo-PCB.enet").write_bytes(b"{}")
    outcome = run_init(request_for(demo))
    assert outcome.exit_code == OK


def test_missing_netlist_is_exit10(demo):
    (demo / "hardware" / "esp32s3-demo" / "exports" / "esp32s3-demo-Schematic.enet").unlink()
    outcome = run_init(request_for(demo))
    assert outcome.error["code"] == "NETLIST_NOT_FOUND"


# ---------------------------------------------------------------- 故障注入 · 新建模式
def test_new_write_failure_cleans_temp_and_returns_exit1(demo, monkeypatch):
    before = guard(demo)

    def failing_replace(source, target):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(init_mod, "_replace", failing_replace)
    outcome = run_init(request_for(demo))

    assert outcome.exit_code == INTERNAL_ERROR and outcome.status == "error"
    assert outcome.writes_performed is False
    assert outcome.error["code"] == "INIT_WRITE_FAILED"
    assert outcome.error["details"]["cleanup_verified"] is True
    assert outcome.error["details"]["target_path"].endswith("/demo/pin_contract.yaml")
    assert outcome.data["snapshot"] is None
    assert outcome.data["file_hashes_after"]["contract_sha256"] is None
    assert outcome.data["file_hashes_after"]["integrity_anomalies"] == []
    assert digests_equivalent(outcome.data["file_hashes_before"], outcome.data["file_hashes_after"])
    assert not (demo / "pin_contract.yaml").exists()
    assert sorted(p.name for p in demo.iterdir()) == ["firmware", "hardware"]
    assert guard(demo) == before


def test_new_write_cleanup_failure_returns_exit7_with_residual(demo, monkeypatch):
    def failing_replace(source, target):
        raise OSError(28, "No space left on device")

    def stubborn_remove(path):
        raise PermissionError(32, "临时文件被占用")

    monkeypatch.setattr(init_mod, "_replace", failing_replace)
    monkeypatch.setattr(init_mod, "_remove", stubborn_remove)
    outcome = run_init(request_for(demo))

    assert outcome.exit_code == ROLLBACK_FAILED_CRITICAL
    assert outcome.writes_performed is True  # 磁盘可能已脏
    assert outcome.error["code"] == "ROLLBACK_FAILED_CRITICAL"
    assert outcome.error["details"]["cleanup_verified"] is False
    assert outcome.data["snapshot"] is None
    anomalies = outcome.data["file_hashes_after"]["integrity_anomalies"]
    assert [a["state"] for a in anomalies] == ["EXTRA_RESIDUAL_FILE"]
    assert anomalies[0]["target"] == "contract"
    assert anomalies[0]["path"].endswith(".tmp") and "pin_contract.yaml" in anomalies[0]["path"]
    assert list(demo.glob(".pin_contract.yaml.*.tmp"))  # 残留确实存在，且已被如实上报


# ---------------------------------------------------------------- 覆盖模式
def test_overwrite_with_force_confirm_snapshots_then_commits(demo):
    assert run_init(request_for(demo)).exit_code == OK
    contract = demo / "pin_contract.yaml"
    contract.write_bytes(b"version: '1.0'\r\n# stale\r\n")

    outcome = run_init(request_for(demo, force=True, confirm=True))

    assert outcome.exit_code == OK and outcome.data["overwritten"] is True
    snapshot = outcome.data["snapshot"]
    assert snapshot["status"] == "COMMITTED"
    assert snapshot["rolled_back"] is False and snapshot["rollback_verified"] is None
    assert snapshot["snapshot_dir"].startswith(".pincontract_snapshots/")
    manifest = json.loads((demo / snapshot["snapshot_dir"] / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "COMMITTED" and manifest["command"] == "init"
    assert b"stale" not in contract.read_bytes()
    assert contract.read_bytes() != b"version: '1.0'\r\n# stale\r\n"


def test_overwrite_failure_rolls_back_byte_exact_exit6(demo, monkeypatch):
    assert run_init(request_for(demo)).exit_code == OK
    contract = demo / "pin_contract.yaml"
    before = contract.read_bytes()

    def failing_replace(source, target):
        raise OSError(5, "Access is denied")

    monkeypatch.setattr(init_mod, "_replace", failing_replace)
    outcome = run_init(request_for(demo, force=True, confirm=True))

    assert outcome.exit_code == APPLY_FAILED_ROLLED_BACK and outcome.status == "rolled_back"
    assert outcome.writes_performed is False
    assert outcome.data["snapshot"]["status"] == "ROLLED_BACK"
    assert outcome.data["snapshot"]["rollback_verified"] is True
    assert outcome.data["file_hashes_after"]["integrity_anomalies"] == []
    assert contract.read_bytes() == before


def test_overwrite_rollback_failure_reports_exit7(demo, monkeypatch):
    assert run_init(request_for(demo)).exit_code == OK
    contract = demo / "pin_contract.yaml"
    before = sha256_file(contract)

    def half_applied_replace(source, target):
        target.write_bytes(b"half-written")  # 模拟目标已被改写后 rename 才报错
        raise OSError(5, "Access is denied")

    def blocked_restore(source, destination):
        raise PermissionError(32, "目标被编辑器占用")

    monkeypatch.setattr(init_mod, "_replace", half_applied_replace)
    monkeypatch.setattr(tx_mod, "_restore_file", blocked_restore)
    outcome = run_init(request_for(demo, force=True, confirm=True))

    assert outcome.exit_code == ROLLBACK_FAILED_CRITICAL and outcome.writes_performed is True
    assert outcome.error["code"] == "ROLLBACK_FAILED_CRITICAL"
    assert outcome.data["snapshot"]["status"] == "ROLLBACK_FAILED"
    anomalies = outcome.data["file_hashes_after"]["integrity_anomalies"]
    assert [a["state"] for a in anomalies] == ["HASH_MISMATCH"]
    assert anomalies[0]["expected_sha256"] == before


def test_force_without_confirm_does_not_overwrite(demo):
    assert run_init(request_for(demo)).exit_code == OK
    outcome = run_init(request_for(demo, force=True))
    assert outcome.error["code"] == "CONTRACT_ALREADY_EXISTS"

