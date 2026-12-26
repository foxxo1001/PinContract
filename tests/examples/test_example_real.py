"""真实 ESP32-S3 样板守卫：``examples/esp32s3-real`` 的健康基线、契约自洽与固件语法门禁。"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess

import pytest
import yaml

from src.tools.contract.hashing import contract_content_sha256
from src.tools.contract.schema import validate_contract
from tests.support import REPO_ROOT, tree_snapshot

EXAMPLE = REPO_ROOT / "examples" / "esp32s3-real"
CONSTRAINTS = str(REPO_ROOT / "configs" / "mcu")


def test_real_example_baseline_healthy_audit_exit0_zero_writes(run_cli, tmp_path):
    demo = tmp_path / "real-demo"
    shutil.copytree(EXAMPLE, demo)
    before = tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml")

    result = run_cli("audit", "--constraints-dir", CONSTRAINTS, cwd=demo)

    assert result.returncode == 0, result.stdout + result.stderr
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "ok" and envelope["writes_performed"] is False
    summary = envelope["data"]["summary"]
    assert summary["aligned"] == 7 and summary["p0_count"] == 0 and summary["p1_count"] == 0
    assert envelope["data"]["findings"] == []
    assert tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml") == before


def test_real_example_contract_schema_and_content_hash_consistent():
    document = yaml.safe_load((EXAMPLE / "pin_contract.yaml").read_text(encoding="utf-8"))
    assert validate_contract(document) == []
    recorded = document["baseline"]["hashes"]["contract_content_sha256"]
    assert recorded == contract_content_sha256(document)
    # 真实工程文件存在且为文件夹化 .eprj3（不是逻辑占位）
    hw = EXAMPLE / "hardware" / "esp32s3-real"
    assert (hw / "esp32s3-real.eprj3").is_file()
    assert (hw / "sch" / "Schematic1" / "P1.esch2").is_file()
    assert (hw / "pcb" / "PCB1.epcb2").is_file()
    assert (hw / "exports" / "esp32s3-real-Schematic.enet").is_file()


def test_real_example_firmware_syntax_only_with_stub_gpio():
    compiler = shutil.which("gcc") or shutil.which("clang") or shutil.which("cc")
    if compiler is None:
        pytest.skip("未找到 C 编译器")
    completed = subprocess.run(
        [
            compiler, "-x", "c", "-std=c11", "-fsyntax-only", "-Wall", "-Wextra",
            "-I", str(REPO_ROOT / "tests" / "fixtures" / "stub_include"),
            "-I", str(EXAMPLE / "firmware" / "main"),
            str(EXAMPLE / "firmware" / "main" / "main.c"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert completed.returncode == 0, completed.stderr


def test_real_eda_fixture_matches_current_example_and_baseline():
    fixtures = REPO_ROOT / "tests" / "fixtures" / "real_eda"
    summary = json.loads((fixtures / "remap-real-run.json").read_text(encoding="utf-8"))
    verification = summary["netlist_verification"]
    for key in (
        "old_pin_disconnected",
        "new_pin_connected",
        "other_endpoints_unchanged",
        "unrelated_tracks_unchanged",
    ):
        assert verification[key] is True
    assert summary["apply"]["status"] == "applied" and summary["apply"]["exit_code"] == 0
    assert summary["erc_check"]["passed"] is True and summary["pcb_check"]["passed"] is True
    ratsnest = summary["pcb_check"]["expected_unrouted_ratsnest"]
    assert ratsnest and all(item["label"] == "待布线（Expected Unrouted）" for item in ratsnest)
    assert summary["fw_verification"]["patched"] is True and summary["fw_verification"]["passed"] is True

    hw = EXAMPLE / "hardware" / "esp32s3-real"
    actual = {
        "sch_esch2": hashlib.sha256((hw / "sch" / "Schematic1" / "P1.esch2").read_bytes()).hexdigest(),
        "pcb_epcb2": hashlib.sha256((hw / "pcb" / "PCB1.epcb2").read_bytes()).hexdigest(),
        "board_pins_h": hashlib.sha256((EXAMPLE / "firmware" / "main" / "board_pins.h").read_bytes()).hexdigest(),
        "pin_contract_yaml": hashlib.sha256((EXAMPLE / "pin_contract.yaml").read_bytes()).hexdigest(),
    }
    assert summary["hashes_raw_bytes"]["baseline"] == actual
    # 真实 EDA 报告/夹具摘录不得退化为空证据
    build_text = (fixtures / "firmware_idf_build.txt").read_text(encoding="utf-8")
    assert "[1079/1079]" in build_text and "esp32s3_real.bin" in build_text and "exit_code: 0" in build_text
