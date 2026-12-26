"""T1.6 · ``pincontract`` 统一入口骨架：包络字段、退出码表、``--help`` 例外、``unknown``、Markdown、报告导出。"""

from __future__ import annotations

import json

import pytest

from src.cli import main as cli
from src.cli.main import Outcome, main
from src.tools.contract.paths import ProtectedPathSet
from src.tools.errors import ToolError
from src.tools.exit_codes import EXIT_CODE_NAMES, VALID_EXIT_CODES
from tests.support import repo_path

ENVELOPE_KEYS = [
    "schema_version",
    "command",
    "status",
    "exit_code",
    "timestamp",
    "duration_ms",
    "writes_performed",
    "report_exported_to",
    "data",
    "error",
]


def run(capsys, *argv: str) -> tuple[int, dict, str]:
    code = main(list(argv))
    captured = capsys.readouterr()
    return code, json.loads(captured.out), captured.err


# ---------------------------------------------------------------- 包络与退出码
def test_exit_code_table_matches_interfaces_section_1_2():
    assert set(EXIT_CODE_NAMES) == set(range(9)) | {10, 11, 12, 13}
    assert VALID_EXIT_CODES == frozenset(EXIT_CODE_NAMES)
    assert EXIT_CODE_NAMES[0] == "OK" and EXIT_CODE_NAMES[1] == "INTERNAL_ERROR"
    assert EXIT_CODE_NAMES[13] == "LLM_PROVIDER_ERROR"  # 保留未用码位仍在表中（兼容旧测试）
    assert 9 not in VALID_EXIT_CODES


def test_unknown_subcommand_matches_interfaces_example_b(capsys):
    code, envelope, _ = run(capsys, "foo")
    assert code == envelope["exit_code"] == 10
    assert list(envelope) == ENVELOPE_KEYS
    assert envelope["schema_version"] == "1.0"
    assert envelope["command"] == "unknown" and envelope["status"] == "error"
    assert envelope["writes_performed"] is False
    assert envelope["data"] == {
        "raw_subcommand": "foo",
        "valid_subcommands": ["audit", "sync", "remap", "guardrail", "init"],
    }
    assert envelope["error"]["code"] == "UNKNOWN_SUBCOMMAND"
    assert envelope["error"]["message"] == "未知子命令 'foo'，支持: audit, sync, remap, guardrail, init。"
    assert envelope["error"]["details"] == {}


def test_stdout_is_exactly_one_json_object(capsys):
    main(["foo"])
    out = capsys.readouterr().out
    assert out.count("{") >= 1 and out.strip().endswith("}")
    json.loads(out)  # 整个 stdout 只是一个合法 JSON，无任何前缀/后缀噪声


def test_unknown_subcommand_after_global_options(capsys):
    code, envelope, _ = run(capsys, "--format", "json", "foo")
    assert code == 10 and envelope["data"]["raw_subcommand"] == "foo"


def test_missing_subcommand_is_exit10(capsys):
    code, envelope, _ = run(capsys)
    assert code == 10 and envelope["command"] == "unknown"
    assert envelope["error"]["code"] == "MISSING_SUBCOMMAND"


def test_top_level_option_error_reports_command_unknown(capsys):
    code, envelope, _ = run(capsys, "--bogus")
    assert code == 10 and envelope["command"] == "unknown"
    assert envelope["error"]["code"] == "INVALID_INPUT_OR_SCHEMA"


def test_subcommand_option_error_keeps_command_name(capsys):
    code, envelope, _ = run(capsys, "init", "--nope")
    assert code == 10 and envelope["command"] == "init"
    assert envelope["error"]["code"] == "INVALID_INPUT_OR_SCHEMA"
    assert envelope["writes_performed"] is False


# ---------------------------------------------------------------- --help 唯一非 JSON 例外
@pytest.mark.parametrize("argv", [["--help"], ["-h"], ["init", "--help"], ["audit", "-h"]])
def test_help_is_the_only_non_json_output_and_exits_zero(capsys, argv):
    code = main(argv)
    captured = capsys.readouterr()
    assert code == 0
    assert captured.out.startswith("usage: pincontract")
    with pytest.raises(json.JSONDecodeError):
        json.loads(captured.out)


def test_markdown_format_renders_report(capsys):
    code = main(["--format", "markdown", "foo"])
    out = capsys.readouterr().out
    assert code == 10
    assert out.startswith("# pincontract unknown")
    assert "| exit_code | `10` |" in out
    assert "UNKNOWN_SUBCOMMAND" in out


def test_global_flags_work_before_or_after_subcommand(capsys):
    assert main(["--format", "markdown", "foo"]) == 10
    assert capsys.readouterr().out.startswith("# pincontract")
    assert main(["foo", "--format", "markdown"]) == 10
    assert capsys.readouterr().out.startswith("# pincontract")


def test_error_logs_are_always_visible_even_when_quiet(capsys):
    main(["--quiet", "foo"])
    assert "UNKNOWN_SUBCOMMAND" in capsys.readouterr().err
    main(["foo"])
    assert "UNKNOWN_SUBCOMMAND" in capsys.readouterr().err


def test_verbose_debug_logs_are_hidden_unless_verbose(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "load_command_specs", lambda: [_exportable_spec(ProtectedPathSet())])
    monkeypatch.setattr(cli, "resolve_cwd", lambda *a, **k: tmp_path)
    main(["audit"])
    assert "exit_code=0" not in capsys.readouterr().err
    main(["audit", "--verbose"])
    assert "exit_code=0" in capsys.readouterr().err
    main(["audit", "--verbose", "--quiet"])
    assert capsys.readouterr().err == ""


def test_chinese_messages_reach_stdout_as_utf8(capsys):
    main(["foo"])
    out = capsys.readouterr().out
    assert "未知子命令" in out  # 不得因 Windows 控制台代码页变成转义乱码
    assert "\\u" not in out  # ensure_ascii=False


def test_timestamp_is_iso8601_with_timezone(capsys):
    _, envelope, _ = run(capsys, "foo")
    assert envelope["timestamp"][10] == "T" and envelope["timestamp"][-6] in "+-"
    assert isinstance(envelope["duration_ms"], int) and envelope["duration_ms"] >= 0


# ---------------------------------------------------------------- 未实现子命令与内部异常
def test_pending_subcommand_returns_exit1_envelope_instead_of_crash(capsys, monkeypatch):
    monkeypatch.setattr(cli, "load_command_specs", list)
    for name in ("audit", "sync", "remap", "guardrail", "init"):
        code, envelope, _ = run(capsys, name)
        assert code == envelope["exit_code"] == 1, name
        assert envelope["command"] == name and envelope["status"] == "error"
        assert envelope["writes_performed"] is False
        assert envelope["error"]["code"] == "SUBCOMMAND_NOT_IMPLEMENTED"


def test_unhandled_exception_becomes_internal_error_envelope(capsys, monkeypatch):
    def boom(_args):
        raise RuntimeError("unexpected")

    spec = cli.CommandSpec("audit", lambda sp, gp: sp.add_parser("audit", parents=[gp]), boom)
    monkeypatch.setattr(cli, "load_command_specs", lambda: [spec])
    code, envelope, err = run(capsys, "audit")
    assert code == 1 and envelope["status"] == "error"
    assert envelope["error"]["code"] == "INTERNAL_ERROR"
    assert envelope["data"] == {"exception_type": "RuntimeError"}
    assert "Traceback" in err  # 异常细节只走 stderr，stdout 仍是单个 JSON


def test_tool_error_is_mapped_to_its_exit_code(capsys, monkeypatch):
    class Blocked(ToolError):
        exit_code = 4
        code = "GUARDRAIL_BLOCKED"

    def handle(_args):
        raise Blocked("命中锁定脚")

    spec = cli.CommandSpec("guardrail", lambda sp, gp: sp.add_parser("guardrail", parents=[gp]), handle)
    monkeypatch.setattr(cli, "load_command_specs", lambda: [spec])
    code, envelope, _ = run(capsys, "guardrail")
    assert code == 4 and envelope["status"] == "error"
    assert envelope["error"] == {"code": "GUARDRAIL_BLOCKED", "message": "命中锁定脚", "details": {}}


# ---------------------------------------------------------------- --output 报告导出
def _exportable_spec(protected: ProtectedPathSet | None, exit_code: int = 0):
    def register(subparsers, global_parent):
        parser = subparsers.add_parser("audit", parents=[global_parent, cli.workspace_option_parent()])
        return parser

    def handle(_args):
        return Outcome(exit_code, "ok" if exit_code == 0 else "error", False, {"k": "v"}, None, protected)

    return cli.CommandSpec("audit", register, handle)


def test_output_exports_report_when_protected_check_passed(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "load_command_specs", lambda: [_exportable_spec(ProtectedPathSet())])
    monkeypatch.setattr(cli, "resolve_cwd", lambda *a, **k: tmp_path)
    code, envelope, _ = run(capsys, "audit", "--output", "reports/audit.json")
    assert code == 0
    exported = tmp_path / "reports" / "audit.json"
    assert exported.is_file()
    assert json.loads(exported.read_text(encoding="utf-8"))["command"] == "audit"
    assert envelope["report_exported_to"] == exported.as_posix()


def test_output_is_skipped_without_protected_check_or_on_error(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "load_command_specs", lambda: [_exportable_spec(None)])
    monkeypatch.setattr(cli, "resolve_cwd", lambda *a, **k: tmp_path)
    code, envelope, _ = run(capsys, "audit", "--output", "reports/audit.json")
    assert code == 0 and envelope["report_exported_to"] is None
    assert not (tmp_path / "reports").exists()


def test_output_export_failure_does_not_mask_command_result(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "load_command_specs", lambda: [_exportable_spec(ProtectedPathSet())])
    monkeypatch.setattr(cli, "resolve_cwd", lambda *a, **k: tmp_path)
    (tmp_path / "blocker").write_text("not a dir", encoding="utf-8")
    code, envelope, err = run(capsys, "audit", "--output", "blocker/audit.json")
    assert code == 0 and envelope["report_exported_to"] is None
    assert "报告导出失败" in err


def test_output_option_is_not_valid_for_init(capsys):
    code, envelope, _ = run(capsys, "init", "--output", "x.yaml", "--eprj3", "nope.eprj3")
    assert code == 10
    # init 的 --output 是基线落盘路径（不是报告导出），因此不产生 report_exported_to
    assert envelope["report_exported_to"] is None


def test_console_help_lists_all_five_subcommands(capsys):
    main(["--help"])
    out = capsys.readouterr().out
    for name in ("audit", "sync", "remap", "guardrail", "init"):
        assert name in out


def test_packaging_declares_entry_point_and_python_version():
    pyproject = repo_path("pyproject.toml").read_text(encoding="utf-8")
    assert 'pincontract = "pincontract.cli.main:entry"' in pyproject
    assert 'requires-python = ">=3.11"' in pyproject
    assert (repo_path("src") / "__main__.py").is_file()  # python -m pincontract


def test_subcommand_parser_is_isolated_from_main_defaults():
    parser = cli.build_parser()
    args = parser.parse_args(["audit", "--format", "markdown"])
    assert args.format == "markdown"
    args = parser.parse_args(["--format", "markdown", "audit"])
    assert args.format == "markdown"
    args = parser.parse_args(["audit"])
    assert args.format is None and args.verbose is False and args.quiet is False
