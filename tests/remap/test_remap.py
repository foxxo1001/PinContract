"""T3.3 · ``pincontract remap``（D2b / D3 / D4）：Plan 预览、plan_id 校验、EDA 闭环与回滚。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from src.tools.constraints.loader import load_profile
from src.tools.contract.loader import load_workspace
from src.tools.firmware.parser import parse_header
from src.tools.netlist.parser import parse_netlist
from src.tools.remap.engine import RemapRequest, run_remap
from tests.audit.test_audit import ENET_REL, HEADER, prepare_demo
from tests.support import repo_path, tree_snapshot

CONSTRAINTS = str(repo_path("configs", "mcu"))
UNROUTED_LABEL = "待布线（Expected Unrouted）"


def plan_env(tmp_path: Path) -> dict[str, str]:
    return {"PINCONTRACT_PLAN_CACHE_DIR": str(tmp_path / "cache" / "plans")}


def protected_snapshot(demo: Path):
    return tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml")


def preview_cli(run_cli, demo: Path, tmp_path: Path, *extra: str):
    argv = [
        "remap", "--constraints-dir", CONSTRAINTS,
        "--signal", "status_led", "--target-pin", "GPIO12", *extra,
    ]
    return run_cli(*argv, cwd=demo, env=plan_env(tmp_path))


def apply_cli(run_cli, demo: Path, tmp_path: Path, plan_id: str, *extra: str):
    argv = [
        "remap", "--constraints-dir", CONSTRAINTS,
        "--apply", "--confirm", "--plan-id", plan_id, "--verify-mode", "syntax_only", *extra,
    ]
    return run_cli(*argv, cwd=demo, env=plan_env(tmp_path))


def load_ctx(demo: Path):
    workspace = load_workspace(contract=None, constraints_dir=CONSTRAINTS, cwd=demo)
    profile = load_profile(workspace.constraints_dir, workspace.profile)
    netlist = parse_netlist(workspace.netlist_path)
    header = parse_header(workspace.firmware_header)
    return workspace, profile, netlist, header


def move_netlist_pin(demo: Path, old_gpio: str, new_gpio: str) -> None:
    path = demo / ENET_REL
    payload = json.loads(path.read_text(encoding="utf-8"))
    old_name = "IO" + old_gpio.replace("GPIO", "")
    new_name = "IO" + new_gpio.replace("GPIO", "")
    changed = False
    for pin in payload["components"]["gge1"]["pinInfoMap"].values():
        if pin.get("name") == old_name:
            pin["name"] = new_name
            changed = True
    assert changed, old_name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def eda_success_data(plan: dict) -> dict:
    return {
        "lceda_version": "4.1.126",
        "session_ids": ["fake-session-1"],
        "steps": [{"step": "fake_repin", "ok": True}],
        "netlist_verification": {
            "old_pin_disconnected": True,
            "new_pin_connected": True,
            "other_endpoints_unchanged": True,
            "unrelated_tracks_unchanged": True,
            "diff_summary": f"{plan['net']}: {plan['from_pin']} -> {plan['to_pin']}",
        },
        "erc_check": {
            "reopened": True, "passed": True, "new_unexpected_errors": [], "raw_report_path": None,
        },
        "pcb_check": {
            "reopened": True,
            "passed": True,
            "new_unexpected_drc": [],
            "expected_unrouted_ratsnest": [
                {
                    "net": plan["net"],
                    "from": {"x": 1, "y": 2},
                    "to": {"x": 3, "y": 4},
                    "label": UNROUTED_LABEL,
                }
            ],
            "raw_report_path": None,
        },
    }


class FakeExecutor:
    """离线模拟 EDA 执行器：修改工程树/网表并返回结构化重开校验数据。"""

    def __init__(self, *, fail_execute: bool = False, verification_ok: bool = True, destroy_ok: bool = True):
        self.fail_execute = fail_execute
        self.verification_ok = verification_ok
        self.destroy_ok = destroy_ok
        self.preflight_called = 0
        self.execute_calls = 0
        self.destroy_calls = 0

    def preflight(self):
        self.preflight_called += 1
        return {"version": "4.1.126", "executable": "fake-lceda-pro"}

    def execute(self, workspace, plan, *, headless, report_dir=None):
        self.execute_calls += 1
        old_pin = plan["from_pin"]
        new_pin = plan["to_pin"]
        move_netlist_pin(workspace.contract_dir, old_pin, new_pin)
        workspace.eprj3_path.write_bytes(workspace.eprj3_path.read_bytes() + b"\n# fake repin\n")
        if self.fail_execute:
            raise RuntimeError("injected EDA failure")
        data = eda_success_data(plan)
        if not self.verification_ok:
            data["netlist_verification"]["old_pin_disconnected"] = False
        return data

    def ensure_sessions_destroyed(self):
        self.destroy_calls += 1
        return self.destroy_ok


# ---------------------------------------------------------------- 预览 / plan_id
def test_preview_writes_plan_outside_protected_and_excludes_request_text(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = protected_snapshot(demo)

    first = preview_cli(run_cli, demo, tmp_path, "--request", "把状态灯换到 GPIO12")
    assert first.returncode == 0, first.stdout + first.stderr
    envelope = json.loads(first.stdout)
    assert envelope["status"] == "dry_run" and envelope["writes_performed"] is False
    data = envelope["data"]
    assert data["mode"] == "dry_run"
    assert data["plan"]["from_pin"] == "GPIO4" and data["plan"]["to_pin"] == "GPIO12"
    assert data["plan"]["request_text"] == "把状态灯换到 GPIO12"
    assert data["plan"]["affected_fw"]["macro"] == "PIN_STATUS_LED"
    assert data["plan"]["affected_fw"]["new_value"] == 12
    assert "+#define PIN_STATUS_LED      12" in data["plan"]["affected_fw"]["unified_diff"]
    assert data["guardrail_result"]["decision"] == "ALLOW"
    assert len(data["plan_id"]) == 16
    plan_file = Path(data["plan_file"])
    assert plan_file.is_file()
    assert data["file_hashes_after"]["integrity_anomalies"] == []
    for key in ("contract_sha256", "eprj3_tree_sha256", "eprj3_file_count", "netlist_sha256", "firmware_header_sha256"):
        assert data["file_hashes_after"][key] == data["file_hashes_before"][key]
    assert protected_snapshot(demo) == before

    # request_text 不参与 plan_id：换个原话重跑，plan_id 不变
    second = preview_cli(run_cli, demo, tmp_path, "--request", "换一句完全不同的原话")
    assert second.returncode == 0
    second_env = json.loads(second.stdout)
    assert second_env["data"]["plan_id"] == data["plan_id"]
    assert second_env["data"]["plan"]["request_text"] == "换一句完全不同的原话"


def test_preview_auto_picks_first_sorted_safe_candidate(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = protected_snapshot(demo)
    result = run_cli(
        "remap", "--constraints-dir", CONSTRAINTS, "--signal", "status_led", "--target-pin", "auto",
        cwd=demo, env=plan_env(tmp_path),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    data = json.loads(result.stdout)["data"]
    candidates = data["plan"]["candidate_pins"]
    assert candidates and [c["gpio_num"] for c in candidates] == sorted(c["gpio_num"] for c in candidates)
    assert data["plan"]["to_pin"] == candidates[0]["mcu_pin"]
    assert protected_snapshot(demo) == before


def test_preview_allows_moving_out_of_strapping_pin(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path, case1=True)
    result = preview_cli(run_cli, demo, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    data = json.loads(result.stdout)["data"]
    assert data["guardrail_result"]["decision"] == "ALLOW"
    assert data["plan"]["from_pin"] == "GPIO45" and data["plan"]["to_pin"] == "GPIO12"


# ---------------------------------------------------------------- 预览拦截
def test_preview_blocked_target_is_exit4_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = protected_snapshot(demo)
    result = run_cli(
        "remap", "--constraints-dir", CONSTRAINTS, "--signal", "status_led", "--target-pin", "GPIO0",
        cwd=demo, env=plan_env(tmp_path),
    )
    assert result.returncode == 4
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "blocked"
    assert envelope["data"]["plan"] is None and envelope["data"]["plan_id"] is None
    assert envelope["data"]["guardrail_result"]["blocked_by"][0]["rule_id"] == "ESP32S3_STRAPPING_PIN"
    assert protected_snapshot(demo) == before


def test_preview_occupied_target_is_exit5_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = protected_snapshot(demo)
    result = run_cli(
        "remap", "--constraints-dir", CONSTRAINTS, "--signal", "status_led", "--target-pin", "GPIO1",
        cwd=demo, env=plan_env(tmp_path),
    )
    assert result.returncode == 5
    envelope = json.loads(result.stdout)
    assert envelope["data"]["plan_id"] is None
    assert envelope["data"]["guardrail_result"]["blocked_by"][0]["rule_id"] == "pin_occupied"
    assert protected_snapshot(demo) == before


def test_preview_conflict_is_exit3_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    # 构造 oled_i2c_sda 三方冲突：Base=GPIO8, HW=GPIO10, FW=GPIO13
    move_netlist_pin(demo, "GPIO8", "GPIO10")
    header = demo / HEADER
    header.write_text(
        header.read_text(encoding="utf-8").replace("#define PIN_OLED_I2C_SDA    8", "#define PIN_OLED_I2C_SDA    13"),
        encoding="utf-8",
    )
    before = protected_snapshot(demo)
    result = run_cli(
        "remap", "--constraints-dir", CONSTRAINTS, "--signal", "oled_i2c_sda", "--target-pin", "GPIO12",
        cwd=demo, env=plan_env(tmp_path),
    )
    assert result.returncode == 3
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "conflict"
    assert envelope["data"]["conflicts"][0]["signal_id"] == "oled_i2c_sda"
    assert envelope["data"]["plan"] is None and envelope["data"]["plan_id"] is None
    assert envelope["data"]["guardrail_result"]["blocked_by"][0]["rule_id"] == "THREE_WAY_CONFLICT"
    assert protected_snapshot(demo) == before


@pytest.mark.parametrize(
    "argv",
    [
        ["remap", "--constraints-dir", CONSTRAINTS],  # 缺 --signal
        ["remap", "--constraints-dir", CONSTRAINTS, "--signal", "status_led", "--confirm"],
        ["remap", "--constraints-dir", CONSTRAINTS, "--signal", "status_led", "--plan-id", "0" * 16],
        ["remap", "--constraints-dir", CONSTRAINTS, "--apply", "--plan-id", "0" * 16],
        ["remap", "--constraints-dir", CONSTRAINTS, "--apply", "--confirm"],
        ["remap", "--constraints-dir", CONSTRAINTS, "--apply", "--confirm", "--plan-id", "0" * 16, "--signal", "status_led"],
    ],
)
def test_mutually_exclusive_or_missing_args_are_exit10_zero_write(run_cli, tmp_path, argv):
    demo = prepare_demo(run_cli, tmp_path)
    before = protected_snapshot(demo)
    result = run_cli(*argv, cwd=demo, env=plan_env(tmp_path))
    assert result.returncode == 10, argv
    envelope = json.loads(result.stdout)
    assert envelope["error"]["code"] == "INVALID_INPUT_OR_SCHEMA"
    assert envelope["writes_performed"] is False
    assert protected_snapshot(demo) == before


# ---------------------------------------------------------------- 执行前计划校验
def test_apply_rejects_tampered_plan_without_touching_files(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    preview = preview_cli(run_cli, demo, tmp_path)
    data = json.loads(preview.stdout)["data"]
    plan_file = Path(data["plan_file"])
    payload = json.loads(plan_file.read_text(encoding="utf-8"))
    payload["plan"]["to_pin"] = "GPIO13"
    payload["plan"]["affected_fw"]["new_value"] = 13
    plan_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    before = protected_snapshot(demo)

    result = apply_cli(run_cli, demo, tmp_path, data["plan_id"])

    assert result.returncode == 10, result.stdout + result.stderr
    envelope = json.loads(result.stdout)
    assert envelope["error"]["code"] == "PLAN_TAMPERED"
    assert envelope["writes_performed"] is False
    assert protected_snapshot(demo) == before


def test_apply_rejects_stale_plan_after_input_change(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    preview = preview_cli(run_cli, demo, tmp_path)
    plan_id = json.loads(preview.stdout)["data"]["plan_id"]
    header = demo / HEADER
    header.write_bytes(header.read_bytes() + b"\n// changed after preview\n")
    before = protected_snapshot(demo)

    result = apply_cli(run_cli, demo, tmp_path, plan_id)

    assert result.returncode == 10, result.stdout + result.stderr
    envelope = json.loads(result.stdout)
    assert envelope["error"]["code"] == "STALE_PLAN_INPUT_CHANGED"
    assert envelope["writes_performed"] is False
    assert protected_snapshot(demo) == before


def test_apply_missing_plan_is_exit10_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = protected_snapshot(demo)
    result = apply_cli(run_cli, demo, tmp_path, "0" * 16)
    assert result.returncode == 10
    envelope = json.loads(result.stdout)
    assert envelope["error"]["code"] == "PLAN_NOT_FOUND"
    assert protected_snapshot(demo) == before


def test_apply_with_missing_lceda_binary_is_exit11_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    preview = preview_cli(run_cli, demo, tmp_path)
    plan_id = json.loads(preview.stdout)["data"]["plan_id"]
    before = protected_snapshot(demo)

    result = apply_cli(run_cli, demo, tmp_path, plan_id, "--lceda-bin", str(tmp_path / "no-such-lceda"))

    assert result.returncode == 11, result.stdout + result.stderr
    envelope = json.loads(result.stdout)
    assert envelope["error"]["code"] == "EDA_BRIDGE_UNAVAILABLE"
    assert envelope["writes_performed"] is False
    assert protected_snapshot(demo) == before


# ---------------------------------------------------------------- 离线 EDA 闭环（Fake Executor）
def _preview_engine(demo: Path, env: dict[str, str]):
    workspace, profile, netlist, header = load_ctx(demo)
    outcome = run_remap(
        workspace,
        profile,
        netlist,
        header,
        RemapRequest(signal="status_led", target_pin="GPIO12", request="test", env=env),
    )
    assert outcome.exit_code == 0
    return outcome.data


def test_apply_success_patches_fw_baseline_and_audit_aligned(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    env = plan_env(tmp_path)
    planned = _preview_engine(demo, env)
    executor = FakeExecutor()

    workspace, profile, netlist, header = load_ctx(demo)
    outcome = run_remap(
        workspace,
        profile,
        netlist,
        header,
        RemapRequest(
            apply=True,
            confirm=True,
            plan_id=planned["plan_id"],
            headless=True,
            verify_mode="syntax_only",
            env=env,
            cwd=demo,
            executor=executor,
        ),
    )

    assert outcome.exit_code == 0, outcome.error
    assert outcome.status == "applied" and outcome.writes_performed is True
    assert executor.preflight_called == 1 and executor.execute_calls == 1
    data = outcome.data
    assert data["plan_id"] == planned["plan_id"]
    assert data["baseline_updated"] is True
    assert data["snapshot"]["status"] == "COMMITTED"
    assert data["fw_verification"]["passed"] is True and data["fw_verification"]["patched"] is True
    assert data["eda_execution"]["netlist_verification"]["old_pin_disconnected"] is True
    assert data["eda_execution"]["pcb_check"]["expected_unrouted_ratsnest"][0]["label"] == UNROUTED_LABEL
    assert data["file_hashes_after"]["integrity_anomalies"] == []

    header_text = (demo / HEADER).read_text(encoding="utf-8")
    assert "#define PIN_STATUS_LED      12" in header_text
    contract = yaml.safe_load((demo / "pin_contract.yaml").read_text(encoding="utf-8"))
    signal = next(item for item in contract["signals"] if item["id"] == "status_led")
    assert signal["hw"]["mcu_pin"] == "GPIO12" and signal["fw"]["value"] == 12
    assert contract["baseline"]["confirmed_by"] == "cli:remap"

    audit = run_cli("audit", "--constraints-dir", CONSTRAINTS, cwd=demo)
    assert audit.returncode == 0, audit.stdout
    assert json.loads(audit.stdout)["data"]["summary"]["aligned"] == 7


def test_eda_failure_rolls_back_everything_exit6(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    env = plan_env(tmp_path)
    planned = _preview_engine(demo, env)
    before = protected_snapshot(demo)
    executor = FakeExecutor(fail_execute=True)

    workspace, profile, netlist, header = load_ctx(demo)
    outcome = run_remap(
        workspace, profile, netlist, header,
        RemapRequest(
            apply=True, confirm=True, plan_id=planned["plan_id"], verify_mode="syntax_only",
            env=env, cwd=demo, executor=executor,
        ),
    )

    assert outcome.exit_code == 6
    assert outcome.status == "rolled_back" and outcome.writes_performed is False
    assert outcome.error["code"] == "EDA_EXECUTION_FAILED"
    assert outcome.data["snapshot"]["status"] == "ROLLED_BACK"
    assert outcome.data["snapshot"]["rollback_verified"] is True
    assert outcome.data["file_hashes_after"]["integrity_anomalies"] == []
    assert outcome.data["baseline_updated"] is False
    for key in ("contract_sha256", "eprj3_tree_sha256", "eprj3_file_count", "netlist_sha256", "firmware_header_sha256"):
        assert outcome.data["file_hashes_after"][key] == outcome.data["file_hashes_before"][key]
    assert protected_snapshot(demo) == before


def test_eda_verification_failure_rolls_back_exit6(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    env = plan_env(tmp_path)
    planned = _preview_engine(demo, env)
    before = protected_snapshot(demo)
    executor = FakeExecutor(verification_ok=False)

    workspace, profile, netlist, header = load_ctx(demo)
    outcome = run_remap(
        workspace, profile, netlist, header,
        RemapRequest(
            apply=True, confirm=True, plan_id=planned["plan_id"], verify_mode="syntax_only",
            env=env, cwd=demo, executor=executor,
        ),
    )

    assert outcome.exit_code == 6
    assert outcome.error["code"] == "EDA_VERIFICATION_FAILED"
    assert outcome.data["snapshot"]["rollback_verified"] is True
    assert protected_snapshot(demo) == before


def test_compile_failure_rolls_back_eda_and_firmware_exit6(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    env = plan_env(tmp_path)
    planned = _preview_engine(demo, env)
    before = protected_snapshot(demo)
    executor = FakeExecutor()

    workspace, profile, netlist, header = load_ctx(demo)
    outcome = run_remap(
        workspace, profile, netlist, header,
        RemapRequest(
            apply=True, confirm=True, plan_id=planned["plan_id"],
            verify_cmd="exit 1", env=env, cwd=demo, executor=executor,
        ),
    )

    assert outcome.exit_code == 6
    assert outcome.error["code"] == "COMPILE_VERIFICATION_FAILED"
    assert outcome.data["fw_verification"]["passed"] is False
    assert outcome.data["snapshot"]["rollback_verified"] is True
    assert protected_snapshot(demo) == before


def test_session_destroy_failure_is_exit7_with_anomaly(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    env = plan_env(tmp_path)
    planned = _preview_engine(demo, env)
    executor = FakeExecutor(fail_execute=True, destroy_ok=False)

    workspace, profile, netlist, header = load_ctx(demo)
    outcome = run_remap(
        workspace, profile, netlist, header,
        RemapRequest(
            apply=True, confirm=True, plan_id=planned["plan_id"], verify_mode="syntax_only",
            env=env, cwd=demo, executor=executor,
        ),
    )

    assert outcome.exit_code == 7
    assert outcome.status == "error" and outcome.writes_performed is True
    assert outcome.error["code"] == "ROLLBACK_FAILED_CRITICAL"
    assert outcome.data["snapshot"]["status"] == "ROLLBACK_FAILED"
    assert outcome.data["snapshot"]["rollback_verified"] is False
    assert outcome.data["snapshot"]["session_destroyed_verified"] is False
    anomalies = outcome.data["file_hashes_after"]["integrity_anomalies"]
    assert any(item["state"] == "SESSION_STILL_ACTIVE" for item in anomalies)
