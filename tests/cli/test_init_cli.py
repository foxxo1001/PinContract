"""T1.3 / T1.6 · 真实子进程端到端：退出码、stdout 恰为 UTF-8 JSON、Markdown 与 ``--help``。"""

from __future__ import annotations

import json

from tests.support import copy_fixture, repo_path, sha256_file, tree_snapshot

EPRJ3 = "hardware/esp32s3-demo/esp32s3-demo.eprj3"
HEADER = "firmware/main/board_pins.h"
CONSTRAINTS = str(repo_path("configs", "mcu"))


def init_argv() -> list[str]:
    return [
        "init", "--eprj3", EPRJ3, "--firmware-header", HEADER,
        "--profile", "esp32_s3_n16r8", "--constraints-dir", CONSTRAINTS,
    ]


def test_init_in_real_process_emits_single_utf8_json_and_exit_zero(run_cli, tmp_path):
    demo = copy_fixture(dest=tmp_path / "demo")
    before = tree_snapshot(demo / "hardware", demo / "firmware")

    result = run_cli(*init_argv(), cwd=demo)

    assert result.returncode == 0
    envelope = json.loads(result.stdout)  # 任意非 UTF-8 字节都会在严格解码阶段直接失败
    assert envelope["exit_code"] == result.returncode == 0
    assert envelope["command"] == "init" and envelope["status"] == "applied"
    assert envelope["writes_performed"] is True and envelope["error"] is None
    assert envelope["data"]["signals_bound"] == 7
    assert envelope["data"]["file_hashes_after"]["contract_sha256"] == sha256_file(demo / "pin_contract.yaml")
    assert tree_snapshot(demo / "hardware", demo / "firmware") == before


def test_unknown_subcommand_in_real_process(run_cli):
    result = run_cli("foo")
    assert result.returncode == 10
    envelope = json.loads(result.stdout)
    assert envelope["error"]["code"] == "UNKNOWN_SUBCOMMAND"
    assert "未知子命令 'foo'" in envelope["error"]["message"]


def test_help_in_real_process_is_plain_text_exit_zero(run_cli):
    result = run_cli("--help")
    assert result.returncode == 0
    assert result.stdout.startswith("usage: pincontract")


def test_markdown_in_real_process(run_cli):
    result = run_cli("--format", "markdown", "foo")
    assert result.returncode == 10
    assert result.stdout.startswith("# pincontract unknown")


def test_existing_baseline_is_exit10_without_touching_files(run_cli, tmp_path):
    demo = copy_fixture(dest=tmp_path / "demo")
    assert run_cli(*init_argv(), cwd=demo).returncode == 0
    baseline_hash = sha256_file(demo / "pin_contract.yaml")

    result = run_cli(*init_argv(), cwd=demo)

    assert result.returncode == 10
    assert json.loads(result.stdout)["error"]["code"] == "CONTRACT_ALREADY_EXISTS"
    assert sha256_file(demo / "pin_contract.yaml") == baseline_hash
