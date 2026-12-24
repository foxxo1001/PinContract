"""样例样板守卫：``examples/esp32s3-demo`` 的健康基线审计、契约自洽与固件语法编译。"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest
import yaml

from src.tools.contract.hashing import contract_content_sha256
from src.tools.contract.schema import validate_contract
from tests.support import REPO_ROOT, tree_snapshot

EXAMPLE = REPO_ROOT / "examples" / "esp32s3-demo"
CONSTRAINTS = str(REPO_ROOT / "configs" / "mcu")


def test_example_baseline_healthy_audit_exit0_zero_writes(run_cli, tmp_path):
    demo = tmp_path / "demo"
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


def test_example_contract_schema_and_content_hash_consistent():
    document = yaml.safe_load((EXAMPLE / "pin_contract.yaml").read_text(encoding="utf-8"))
    assert validate_contract(document) == []
    recorded = document["baseline"]["hashes"]["contract_content_sha256"]
    assert recorded == contract_content_sha256(document)


def test_example_firmware_syntax_only_with_stub_gpio():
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
