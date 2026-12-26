"""T2.3 · ``pincontract sync``（D2a / D3）：Dry-Run、Apply、冲突裁决、阻断与回滚。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from src.tools.contract.hashing import semantic_file_sha256
from tests.audit.test_audit import ENET_REL, HEADER, prepare_demo
from tests.support import repo_path, tree_snapshot

CONSTRAINTS = str(repo_path("configs", "mcu"))


def sync_args(*extra: str) -> list[str]:
    return ["sync", "--constraints-dir", CONSTRAINTS, *extra]


def protected_snapshot(demo: Path):
    return tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml")


def rename_mcu_pin(demo: Path, old_name: str, new_name: str) -> None:
    path = demo / ENET_REL
    payload = json.loads(path.read_text(encoding="utf-8"))
    changed = False
    for pin in payload["components"]["gge1"]["pinInfoMap"].values():
        if pin.get("name") == old_name:
            pin["name"] = new_name
            changed = True
    assert changed, old_name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def replace_header(demo: Path, old: str, new: str) -> None:
    path = demo / HEADER
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def make_conflict(demo: Path) -> None:
    """Base=GPIO17, HW=GPIO10, FW=GPIO13（uart_tx）。"""
    rename_mcu_pin(demo, "IO17", "IO10")
    replace_header(demo, "GPIO_NUM_17", "GPIO_NUM_13")


def plan_env(tmp_path: Path) -> dict[str, str]:
    return {"PINCONTRACT_PLAN_CACHE_DIR": str(tmp_path / "cache" / "plans")}


def assert_post_zero_write(envelope, before, demo):
    assert envelope["writes_performed"] is False
    assert protected_snapshot(demo) == before
    before_hashes = envelope["data"]["file_hashes_before"]
    after_hashes = envelope["data"]["file_hashes_after"]
    assert after_hashes["integrity_anomalies"] == []
    for key in (
        "hash_mode", "contract_sha256", "eprj3_tree_sha256",
        "eprj3_file_count", "netlist_sha256", "firmware_header_sha256",
    ):
        assert after_hashes[key] == before_hashes[key], key


# ---------------------------------------------------------------- D2a Dry-Run
def test_dry_run_plans_minimal_patch_and_writes_nothing(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    rename_mcu_pin(demo, "IO4", "IO10")
    before = protected_snapshot(demo)

    result = run_cli(*sync_args(), cwd=demo, env=plan_env(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "dry_run" and envelope["exit_code"] == 0
    assert envelope["writes_performed"] is False and envelope["error"] is None
    data = envelope["data"]
    assert data["mode"] == "dry_run"
    assert [(c["signal_id"], c["state"], c["action"]) for c in data["changes"]] == [
        ("status_led", "HW_ONLY_CHANGED", "PATCH_FW")
    ]
    assert data["changes"][0]["safety_check"] == {
        "passed": True, "decision": "ALLOW", "findings": [],
    }
    assert data["patches"][0]["file"] == HEADER
    assert data["patches"][0]["hunks_count"] == 1
    diff = data["patches"][0]["unified_diff"]
    assert "-#define PIN_STATUS_LED      4" in diff
    assert "+#define PIN_STATUS_LED      10" in diff
    assert "// GPIO4  -> R8 -> D1 (LED_STAT)" in diff
    assert data["compile_verification"] is None and data["snapshot"] is None
    assert data["baseline_updated"] is False and data["delegated_plans"] == []
    assert_post_zero_write(envelope, before, demo)


# ---------------------------------------------------------------- D2a Apply
def test_apply_patches_header_and_baseline_then_audit_is_aligned(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    rename_mcu_pin(demo, "IO4", "IO10")
    header_before = (demo / HEADER).read_text(encoding="utf-8")
    eprj_before = tree_snapshot(demo / "hardware")

    result = run_cli(*sync_args("--apply", "--confirm", "--verify-mode", "syntax_only"), cwd=demo, env=plan_env(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "applied" and envelope["writes_performed"] is True
    data = envelope["data"]
    assert data["mode"] == "apply" and data["baseline_updated"] is True
    assert data["compile_verification"]["executed"] is True
    assert data["compile_verification"]["mode"] == "syntax_only"
    assert data["compile_verification"]["passed"] is True
    assert data["snapshot"]["status"] == "COMMITTED"
    assert data["snapshot"]["rolled_back"] is False
    assert data["file_hashes_after"]["integrity_anomalies"] == []

    header_after = (demo / HEADER).read_text(encoding="utf-8")
    assert "#define PIN_STATUS_LED      10" in header_after
    assert "// GPIO4  -> R8 -> D1 (LED_STAT)" in header_after
    # 无关宏逐字保留
    for line in header_before.splitlines():
        if "PIN_STATUS_LED" not in line:
            assert line in header_after
    # .eprj3 工程树不被修改
    assert tree_snapshot(demo / "hardware") == eprj_before

    contract = yaml.safe_load((demo / "pin_contract.yaml").read_text(encoding="utf-8"))
    signal = next(item for item in contract["signals"] if item["id"] == "status_led")
    assert signal["hw"]["mcu_pin"] == "GPIO10" and signal["fw"]["value"] == 10
    assert contract["baseline"]["confirmed_by"] == "cli:sync"
    assert contract["baseline"]["hashes"]["firmware_header_sha256"] == semantic_file_sha256(
        demo / HEADER
    )

    audit = run_cli("audit", "--constraints-dir", CONSTRAINTS, cwd=demo)
    assert audit.returncode == 0
    audit_env = json.loads(audit.stdout)
    assert audit_env["data"]["summary"]["aligned"] == 7
    assert audit_env["data"]["findings"] == []


def test_apply_without_confirm_stays_dry_run_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    rename_mcu_pin(demo, "IO4", "IO10")
    before = protected_snapshot(demo)

    result = run_cli(*sync_args("--apply", "--verify-mode", "syntax_only"), cwd=demo)

    assert result.returncode == 0
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "dry_run" and envelope["data"]["mode"] == "dry_run"
    assert_post_zero_write(envelope, before, demo)


# ---------------------------------------------------------------- D3 阻断（Exit 4/5）
def test_new_pin_hitting_psram_is_exit4_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    rename_mcu_pin(demo, "IO4", "IO35")
    before = protected_snapshot(demo)

    for extra in ((), ("--apply", "--confirm", "--verify-mode", "syntax_only")):
        result = run_cli(*sync_args(*extra), cwd=demo, env=plan_env(tmp_path))
        assert result.returncode == 4, result.stdout + result.stderr
        envelope = json.loads(result.stdout)
        assert envelope["status"] == "blocked"
        assert envelope["error"]["code"] == "GUARDRAIL_BLOCKED"
        change = envelope["data"]["changes"][0]
        assert change["safety_check"]["decision"] == "BLOCK"
        assert "ESP32S3_OCTAL_PSRAM_RESERVED" in {
            item["rule_id"] for item in change["safety_check"]["findings"]
        }
        assert_post_zero_write(envelope, before, demo)


def test_new_pin_hitting_usb_jtag_is_exit5_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    rename_mcu_pin(demo, "IO4", "IO19")
    before = protected_snapshot(demo)

    result = run_cli(*sync_args(), cwd=demo)

    assert result.returncode == 5
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "needs_clarification"
    assert envelope["error"]["code"] == "NEEDS_CLARIFICATION"
    assert envelope["data"]["clarification_questions"]
    assert "ESP32S3_USB_JTAG_CONFLICT" in {
        item["rule_id"]
        for item in envelope["data"]["changes"][0]["safety_check"]["findings"]
    }
    assert_post_zero_write(envelope, before, demo)


# ---------------------------------------------------------------- D3/D2a 双边冲突
def test_conflict_unresolved_is_exit3_with_three_way_table(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    make_conflict(demo)
    before = protected_snapshot(demo)

    result = run_cli(*sync_args("--apply", "--confirm", "--verify-mode", "syntax_only"), cwd=demo, env=plan_env(tmp_path))

    assert result.returncode == 3
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "conflict"
    assert envelope["error"]["code"] == "THREE_WAY_CONFLICT"
    conflict = envelope["data"]["conflicts"][0]
    assert conflict["signal_id"] == "uart_tx"
    assert conflict["base"] == {"mcu_pin": "GPIO17", "fw_value": 17}
    assert conflict["hw"]["mcu_pin"] == "GPIO10" and conflict["hw"]["net"] == "UART1_TXD"
    assert conflict["fw"]["macro"] == "PIN_UART_TX" and conflict["fw"]["value"] == 13
    assert conflict["fw"]["line"] > 0
    assert conflict["allowed_resolutions"] == ["use_hw", "use_fw_remap", "set_pin:GPIOx", "abort"]
    assert envelope["data"]["changes"][0]["action"] == "BLOCK_CONFLICT"
    assert_post_zero_write(envelope, before, demo)


def test_conflict_resolution_abort_is_zero_write_dry_run(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    make_conflict(demo)
    before = protected_snapshot(demo)

    result = run_cli(*sync_args("--resolve", "uart_tx=abort"), cwd=demo, env=plan_env(tmp_path))

    assert result.returncode == 0
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "dry_run"
    assert envelope["data"]["changes"][0]["action"] == "ABORTED"
    assert_post_zero_write(envelope, before, demo)


def test_conflict_resolution_use_hw_patches_and_applies(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    make_conflict(demo)

    dry = run_cli(*sync_args("--resolve", "uart_tx=use_hw"), cwd=demo)
    assert dry.returncode == 0
    dry_env = json.loads(dry.stdout)
    assert dry_env["data"]["changes"][0]["action"] == "PATCH_FW"
    assert dry_env["data"]["patches"][0]["unified_diff"]

    applied = run_cli(
        *sync_args("--resolve", "uart_tx=use_hw", "--apply", "--confirm", "--verify-mode", "syntax_only"),
        cwd=demo,
    )
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert json.loads(applied.stdout)["status"] == "applied"
    assert "GPIO_NUM_10" in (demo / HEADER).read_text(encoding="utf-8")
    audit = run_cli("audit", "--constraints-dir", CONSTRAINTS, cwd=demo)
    assert audit.returncode == 0


@pytest.mark.parametrize(
    ("resolution", "expected_pin"),
    [("use_fw_remap", "GPIO13"), ("set_pin:GPIO12", "GPIO12")],
)
def test_conflict_reverse_resolution_generates_delegated_plan(run_cli, tmp_path, resolution, expected_pin):
    demo = prepare_demo(run_cli, tmp_path)
    make_conflict(demo)
    before = protected_snapshot(demo)

    result = run_cli(*sync_args("--resolve", f"uart_tx={resolution}"), cwd=demo, env=plan_env(tmp_path))

    assert result.returncode == 0, result.stdout + result.stderr
    envelope = json.loads(result.stdout)
    assert envelope["data"]["changes"][0]["action"] == "DELEGATE_REMAP"
    plans = envelope["data"]["delegated_plans"]
    assert len(plans) == 1
    entry = plans[0]
    assert entry["signal_id"] == "uart_tx"
    assert len(entry["plan_id"]) == 16 and entry["plan_id"] in entry["plan_file"]
    assert entry["next_command"] == f"pincontract remap --apply --confirm --plan-id {entry['plan_id']}"
    plan_file = Path(entry["plan_file"])
    assert plan_file.is_file()
    payload = json.loads(plan_file.read_text(encoding="utf-8"))
    assert payload["plan_id"] == entry["plan_id"]
    assert payload["plan"]["to_pin"] == expected_pin
    assert payload["plan"]["from_pin"] == "GPIO10"
    assert_post_zero_write(envelope, before, demo)


def test_invalid_resolve_spec_is_exit10_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    before = protected_snapshot(demo)
    for spec in ("bad-spec", "uart_tx=ylm", "unknown_signal=use_hw"):
        result = run_cli(*sync_args("--resolve", spec), cwd=demo)
        assert result.returncode == 10, spec
        assert json.loads(result.stdout)["writes_performed"] is False
    assert protected_snapshot(demo) == before


# ---------------------------------------------------------------- D4 Apply 回滚
def test_compile_failure_rolls_back_everything_exit6(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    rename_mcu_pin(demo, "IO4", "IO10")
    before = protected_snapshot(demo)

    result = run_cli(
        *sync_args("--apply", "--confirm", "--verify-cmd", "exit 1"),
        cwd=demo,
        env=plan_env(tmp_path),
    )

    assert result.returncode == 6, result.stdout + result.stderr
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "rolled_back"
    assert envelope["writes_performed"] is False
    assert envelope["error"]["code"] == "COMPILE_VERIFICATION_FAILED"
    data = envelope["data"]
    assert data["compile_verification"]["passed"] is False
    assert data["snapshot"]["status"] == "ROLLED_BACK"
    assert data["snapshot"]["rollback_verified"] is True
    assert data["baseline_updated"] is False
    assert data["file_hashes_after"]["integrity_anomalies"] == []
    for key in (
        "contract_sha256", "eprj3_tree_sha256", "eprj3_file_count",
        "netlist_sha256", "firmware_header_sha256",
    ):
        assert data["file_hashes_after"][key] == data["file_hashes_before"][key], key
    assert protected_snapshot(demo) == before


def test_toolchain_unavailable_is_exit12_zero_write(run_cli, tmp_path):
    demo = prepare_demo(run_cli, tmp_path)
    rename_mcu_pin(demo, "IO4", "IO10")
    before = protected_snapshot(demo)
    empty_path = tmp_path / "empty_bin"
    empty_path.mkdir()

    result = run_cli(
        *sync_args("--apply", "--confirm", "--verify-mode", "idf_build"),
        cwd=demo,
        env={"PATH": str(empty_path)},
    )

    assert result.returncode == 12, result.stdout + result.stderr
    envelope = json.loads(result.stdout)
    assert envelope["error"]["code"] == "TOOLCHAIN_UNAVAILABLE"
    assert envelope["writes_performed"] is False
    assert protected_snapshot(demo) == before


def test_exit8_after_commit_when_delegated_plan_persist_fails(run_cli, tmp_path, monkeypatch):
    """混合批次：COMMITTED 后委托计划缓存写失败 → Exit 8 如实报告已提交，并可重试 Dry-Run。"""
    from src.tools.constraints.loader import load_profile
    from src.tools.contract.loader import load_workspace
    from src.tools.firmware.parser import parse_header
    from src.tools.netlist.parser import parse_netlist
    from src.tools.sync import engine as sync_engine
    from src.tools.sync.engine import SyncRequest, run_sync

    demo = prepare_demo(run_cli, tmp_path)
    make_conflict(demo)
    rename_mcu_pin(demo, "IO4", "IO12")  # status_led HW_ONLY_CHANGED，与 uart_tx 冲突同批

    def boom(*_args, **_kwargs):
        raise OSError("injected plan cache I/O failure after COMMITTED")

    monkeypatch.setattr(sync_engine, "_persist_delegated_plan", boom)
    workspace = load_workspace(contract=None, constraints_dir=CONSTRAINTS, cwd=demo)
    profile = load_profile(workspace.constraints_dir, workspace.profile)
    netlist = parse_netlist(workspace.netlist_path)
    header = parse_header(workspace.firmware_header)

    outcome = run_sync(
        workspace,
        profile,
        netlist,
        header,
        SyncRequest(
            apply=True,
            confirm=True,
            resolves=("uart_tx=use_fw_remap",),
            verify_mode="syntax_only",
            env=plan_env(tmp_path),
            cwd=demo,
        ),
    )

    assert outcome.exit_code == 8
    assert outcome.status == "error" and outcome.writes_performed is True
    assert outcome.error["code"] == "DELEGATED_PLAN_FAILED_AFTER_COMMIT"
    assert outcome.error["details"]["contract_path"] == (
        demo / "pin_contract.yaml"
    ).resolve().as_posix()
    data = outcome.data
    assert data["mode"] == "apply" and data["baseline_updated"] is True
    assert data["snapshot"]["status"] == "COMMITTED" and data["snapshot"]["rolled_back"] is False
    assert data["delegated_plans"] == []
    failure = data["delegated_plan_failures"][0]
    assert failure["signal_id"] == "uart_tx" and failure["stage"] == "persist"
    assert "#define PIN_STATUS_LED      12" in (demo / HEADER).read_text(encoding="utf-8")

    monkeypatch.undo()
    retry = run_cli(
        *sync_args("--resolve", "uart_tx=use_fw_remap"),
        cwd=demo,
        env=plan_env(tmp_path / "retry"),
    )
    assert retry.returncode == 0, retry.stdout + retry.stderr
    retry_data = json.loads(retry.stdout)["data"]
    assert retry_data["mode"] == "dry_run"
    plans = retry_data["delegated_plans"]
    assert len(plans) == 1 and plans[0]["signal_id"] == "uart_tx"
    assert plans[0]["plan_file"].endswith(".json")
