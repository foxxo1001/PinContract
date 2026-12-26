"""``pincontract`` CLI 主入口：统一包络输出与退出码（``docs/INTERFACES.md`` §1）。

- ``stdout``：``--format json``（默认）下有且仅输出 1 个合法 UTF-8 JSON 对象，禁止混入调试日志；
  默认/JSON 调用下 ``pincontract --help``（及各子命令 ``--help``）是**唯一非 JSON 输出例外**
  （用法走 stdout、退出码 0、不触碰任何制品）；显式 ``--format markdown`` 输出 Markdown 报告。
- ``stderr``：人类可读进度/警告/错误，受 ``--verbose`` / ``--quiet`` 控制。
- 退出码严格取自 ``src/tools/exit_codes.py``（INTERFACES §1.2），且恒等于包络的 ``exit_code``。
- 本层只做参数解析、调用确定性工具层与包装输出：不内嵌芯片规则、不直接解析 ``.enet``、
  不直接操作 ``.eprj3``、不调用任何模型。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..tools.contract.paths import ProtectedPathSet, resolve_cwd, to_posix
from ..tools.errors import ToolError
from ..tools.exit_codes import (
    AUDIT_FINDINGS_P0,
    CONFLICT_REQUIRES_RESOLUTION,
    GUARDRAIL_BLOCKED,
    INTERNAL_ERROR,
    INVALID_INPUT_OR_SCHEMA,
    NEEDS_CLARIFICATION,
    OK,
)
from . import render

SCHEMA_VERSION = "1.0"
PROG = "pincontract"
DESCRIPTION = "PinContract：软硬联动「引脚契约」双向同步的确定性工具（audit / sync / remap / guardrail / init）。"
VALID_SUBCOMMANDS = ("audit", "sync", "remap", "guardrail", "init")
#: 允许 ``--output`` 导出独立报告的子命令（``init`` 的 ``--output`` 特指基线落盘路径）。
REPORT_EXPORT_COMMANDS = frozenset({"audit", "sync", "remap", "guardrail"})
#: 只有业务正常/业务阻断态才落盘报告；前置/环境/内部错误态不写任何文件。
EXPORTABLE_EXIT_CODES = frozenset(
    {OK, AUDIT_FINDINGS_P0, CONFLICT_REQUIRES_RESOLUTION, GUARDRAIL_BLOCKED, NEEDS_CLARIFICATION}
)

#: 可写在子命令前后的全局开关。
GLOBAL_FLAG_OPTIONS = ("--format", "--verbose", "--quiet")
#: 四个读取基线的子命令共享的工作区选项（``init`` 仅接受其中的 ``--constraints-dir``）。
WORKSPACE_VALUE_OPTIONS = ("--contract", "--constraints-dir", "--lceda-bin", "--output")
#: 解析子命令 token 时需要「跳过一个值」的选项。
VALUE_TAKING_OPTIONS = frozenset(GLOBAL_FLAG_OPTIONS[:1] + WORKSPACE_VALUE_OPTIONS)


class CliUsageError(Exception):
    """CLI 参数解析错误（映射为 ``Exit 10``）。"""


class _ArgumentParser(argparse.ArgumentParser):
    """把 argparse 的「打印 + 退出」改为抛异常，保证 stdout 只输出 JSON 包络（``--help`` 除外）。"""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise CliUsageError(message)

    def exit(self, status: int = 0, message: str | None = None) -> None:  # type: ignore[override]
        if message:
            raise CliUsageError(message)
        raise SystemExit(status)


@dataclass(frozen=True)
class Outcome:
    """子命令处理结果（由主入口包装为统一包络）。"""

    exit_code: int
    status: str
    writes_performed: bool
    data: dict[str, Any]
    error: dict[str, Any] | None
    #: 子命令完成受保护路径解析后填入；主入口据此判断 ``--output`` 是否已通过落盘前校验。
    protected: ProtectedPathSet | None = None

    @classmethod
    def from_error(cls, exc: ToolError, data: dict[str, Any] | None = None) -> Outcome:
        return cls(
            exit_code=exc.exit_code,
            status="error",
            writes_performed=False,
            data=dict(data or {}),
            error=exc.to_error(),
        )


def global_option_parent(*, suppress: bool = False) -> argparse.ArgumentParser:
    """``--format`` / ``--verbose`` / ``--quiet``：子命令层用 ``suppress=True``，未显式传参时不覆盖主解析器的值。"""
    parent = _ArgumentParser(add_help=False)
    flag_default = argparse.SUPPRESS if suppress else False
    value_default = argparse.SUPPRESS if suppress else None
    parent.add_argument("--format", choices=("json", "markdown"), default=value_default, help="输出格式（默认 json）。")
    parent.add_argument("--verbose", action="store_true", default=flag_default, help="输出详细诊断日志到 stderr。")
    parent.add_argument("--quiet", action="store_true", default=flag_default, help="抑制非错误 stderr 日志。")
    return parent


def workspace_option_parent() -> argparse.ArgumentParser:
    """``audit`` / ``sync`` / ``remap`` / ``guardrail`` 共享的工作区选项（INTERFACES §1.1 全局参数）。"""
    parent = _ArgumentParser(add_help=False)
    parent.add_argument("--contract", default=None, help="上次确认同步基线文件路径（默认 ./pin_contract.yaml）。")
    parent.add_argument("--constraints-dir", default=None, help="芯片约束库 YAML 目录（默认 ./configs/mcu）。")
    parent.add_argument("--lceda-bin", default=None, help="覆盖 lceda-pro 可执行文件路径（默认 $LCEDA_PRO_BIN 或 PATH）。")
    parent.add_argument("--output", default=None, help="把渲染报告导出到该路径（落盘前校验受保护制品路径集合）。")
    return parent


@dataclass(frozen=True)
class CommandSpec:
    """一个子命令：``register`` 创建并配置其子解析器，``handle`` 执行并返回 :class:`Outcome`。"""

    name: str
    register: Callable[[argparse._SubParsersAction, argparse.ArgumentParser], argparse.ArgumentParser]
    handle: Callable[[argparse.Namespace], Outcome]


def build_parser(specs: Sequence[CommandSpec] | None = None) -> argparse.ArgumentParser:
    """构造主解析器并注册全部子命令（尚未实现的子命令只注册空壳，统一返回 ``Exit 1`` 包络）。"""
    parser = _ArgumentParser(prog=PROG, description=DESCRIPTION)
    parser.add_argument("--format", choices=("json", "markdown"), default=None, help="输出格式（默认 json）。")
    parser.add_argument("--verbose", action="store_true", default=False, help="输出详细诊断日志到 stderr。")
    parser.add_argument("--quiet", action="store_true", default=False, help="抑制非错误 stderr 日志。")
    subparsers = parser.add_subparsers(dest="command", metavar="<subcommand>")
    global_parent = global_option_parent(suppress=True)
    implemented = {spec.name for spec in load_command_specs()} if specs is None else {spec.name for spec in specs}
    for spec in load_command_specs() if specs is None else specs:
        subparser = spec.register(subparsers, global_parent)
        subparser.set_defaults(handler=spec.handle, command=spec.name)
    for name in VALID_SUBCOMMANDS:
        if name not in implemented:
            subparser = subparsers.add_parser(name, parents=[global_parent], help=f"（尚未实现）运行 pincontract {name}。")
            subparser.set_defaults(handler=_pending_handler(name), command=name)
    return parser


def load_command_specs() -> list[CommandSpec]:
    """导入各子命令模块；模块可单独缺失（对应子命令按「尚未实现」处理，返回 Exit 1 而非崩溃）。"""
    from importlib import import_module

    specs: list[CommandSpec] = []
    for name in VALID_SUBCOMMANDS:
        try:
            module = import_module(f".{name}", __package__)
        except ModuleNotFoundError as exc:  # pragma: no cover - 子命令模块缺失
            if exc.name and exc.name.endswith(f".{name}"):
                continue
            raise
        specs.append(CommandSpec(name, module.register, module.handle))
    return specs


def _pending_handler(name: str) -> Callable[[argparse.Namespace], Outcome]:
    def handle(_args: argparse.Namespace) -> Outcome:
        return Outcome(
            exit_code=INTERNAL_ERROR,
            status="error",
            writes_performed=False,
            data={"subcommand": name, "valid_subcommands": list(VALID_SUBCOMMANDS)},
            error={
                "code": "SUBCOMMAND_NOT_IMPLEMENTED",
                "message": f"{name} 子命令尚未在当前构建中实现。",
                "details": {},
            },
        )

    return handle


def main(argv: Sequence[str] | None = None) -> int:
    """CLI 主函数，返回进程退出码（恒等于包络的 ``exit_code``）。"""
    started = time.perf_counter()
    timestamp = _iso_now()
    arguments = list(sys.argv[1:] if argv is None else argv)
    _force_utf8_streams()

    parser = build_parser()
    token = _peek_subcommand(arguments)
    output_format = _peek_format(arguments)
    try:
        if token is not None and token not in VALID_SUBCOMMANDS:
            return _emit_early(_unknown_subcommand_envelope(token, timestamp, started), output_format)
        args = parser.parse_args(arguments)
    except CliUsageError as exc:
        return _emit_early(_usage_error_envelope(token, exc, timestamp, started), output_format)
    except SystemExit as exc:  # --help / 子命令 --help：用法已由 argparse 写到 stdout
        return int(exc.code or 0)

    command = str(args.command)
    handler = getattr(args, "handler", None)
    if handler is None:  # pragma: no cover - 未带子命令
        return _emit_early(_missing_subcommand_envelope(timestamp, started), output_format)

    try:
        outcome = handler(args)
        if not isinstance(outcome, Outcome):  # pragma: no cover - 防御
            raise TypeError(f"{command} 处理器返回了非 Outcome 结果：{type(outcome).__name__}")
    except ToolError as exc:
        outcome = Outcome.from_error(exc)
    except Exception as exc:  # noqa: BLE001 - 未捕获异常统一落 INTERNAL_ERROR 包络，绝不静默崩溃
        traceback.print_exc()
        outcome = Outcome(
            exit_code=INTERNAL_ERROR,
            status="error",
            writes_performed=False,
            data={"exception_type": type(exc).__name__},
            error={"code": "INTERNAL_ERROR", "message": f"未捕获内部异常：{exc}", "details": {}},
        )

    envelope = _envelope(command, outcome, timestamp, started)
    report = _maybe_export_report(envelope, outcome, args, output_format)
    envelope["report_exported_to"] = report
    _log_outcome(args, command, outcome)
    return _emit(envelope, output_format)


# ---------------------------------------------------------------------- 包络构造
def _envelope(command: str, outcome: Outcome, timestamp: str, started: float) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "command": command,
        "status": outcome.status,
        "exit_code": outcome.exit_code,
        "timestamp": timestamp,
        "duration_ms": max(0, round((time.perf_counter() - started) * 1000)),
        "writes_performed": outcome.writes_performed,
        "report_exported_to": None,
        "data": outcome.data,
        "error": outcome.error,
    }


def _unknown_subcommand_envelope(token: str, timestamp: str, started: float) -> dict[str, Any]:
    """INTERFACES §1.3 示例 B：未知子命令。"""
    return {
        "schema_version": SCHEMA_VERSION,
        "command": "unknown",
        "status": "error",
        "exit_code": INVALID_INPUT_OR_SCHEMA,
        "timestamp": timestamp,
        "duration_ms": _elapsed_ms(started),
        "writes_performed": False,
        "report_exported_to": None,
        "data": {"raw_subcommand": token, "valid_subcommands": list(VALID_SUBCOMMANDS)},
        "error": {
            "code": "UNKNOWN_SUBCOMMAND",
            "message": f"未知子命令 '{token}'，支持: {', '.join(VALID_SUBCOMMANDS)}。",
            "details": {},
        },
    }


def _usage_error_envelope(token: str | None, exc: CliUsageError, timestamp: str, started: float) -> dict[str, Any]:
    command = token if token in VALID_SUBCOMMANDS else "unknown"
    data: dict[str, Any] = {"usage_error": str(exc)}
    if token is not None and token not in VALID_SUBCOMMANDS:
        data = {"raw_subcommand": token, "valid_subcommands": list(VALID_SUBCOMMANDS)}
    return {
        "schema_version": SCHEMA_VERSION,
        "command": command,
        "status": "error",
        "exit_code": INVALID_INPUT_OR_SCHEMA,
        "timestamp": timestamp,
        "duration_ms": _elapsed_ms(started),
        "writes_performed": False,
        "report_exported_to": None,
        "data": data,
        "error": {
            "code": "INVALID_INPUT_OR_SCHEMA",
            "message": f"CLI 参数解析失败：{exc}",
            "details": {},
        },
    }


def _missing_subcommand_envelope(timestamp: str, started: float) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "command": "unknown",
        "status": "error",
        "exit_code": INVALID_INPUT_OR_SCHEMA,
        "timestamp": timestamp,
        "duration_ms": _elapsed_ms(started),
        "writes_performed": False,
        "report_exported_to": None,
        "data": {"raw_subcommand": None, "valid_subcommands": list(VALID_SUBCOMMANDS)},
        "error": {
            "code": "MISSING_SUBCOMMAND",
            "message": f"缺少子命令，支持: {', '.join(VALID_SUBCOMMANDS)}。",
            "details": {},
        },
    }


def _maybe_export_report(
    envelope: dict[str, Any], outcome: Outcome, args: argparse.Namespace, output_format: str
) -> str | None:
    """按 ``--output`` 落盘独立报告；受保护路径校验已由子命令在执行前完成（重叠即 Exit 10，不会走到这里）。"""
    output = getattr(args, "output", None)
    if not output or envelope["command"] not in REPORT_EXPORT_COMMANDS:
        return None
    if outcome.exit_code not in EXPORTABLE_EXIT_CODES or outcome.protected is None:
        log(args, f"命令未成功产出业务结果，跳过报告导出：{output}", level="warning")
        return None
    target = (resolve_cwd() / output).resolve()
    content = render.render_markdown(envelope) if output_format == "markdown" else _json_text(envelope)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
    except OSError as exc:
        log(args, f"报告导出失败（不影响命令结果）：{target.as_posix()}：{exc}", level="warning")
        return None
    return to_posix(target)


def _log_outcome(args: argparse.Namespace, command: str, outcome: Outcome) -> None:
    if outcome.error is not None:
        log(args, f"{command}: {outcome.error.get('code')}: {outcome.error.get('message')}", level="error")
    log(
        args,
        f"{command} exit_code={outcome.exit_code} status={outcome.status} writes_performed={outcome.writes_performed}",
        level="debug",
    )


def log(args: argparse.Namespace, message: str, *, level: str = "info") -> None:
    """写一条人类可读日志到 stderr（``--quiet`` 抑制非错误；``debug`` 仅 ``--verbose``）。"""
    quiet = bool(getattr(args, "quiet", False))
    verbose = bool(getattr(args, "verbose", False))
    if quiet and level != "error":
        return
    if level == "debug" and not verbose:
        return
    sys.stderr.write(f"[{PROG}] {level}: {message}\n")


# ---------------------------------------------------------------------- 输出
def _emit_early(envelope: dict[str, Any], output_format: str) -> int:
    """参数解析阶段的错误包络：错误摘要同样写一行到 stderr（error 级不受 ``--quiet`` 影响）。"""
    error = envelope.get("error") or {}
    sys.stderr.write(f"[{PROG}] error: {error.get('code')}: {error.get('message')}\n")
    return _emit(envelope, output_format)


def _emit(envelope: dict[str, Any], output_format: str) -> int:
    if output_format == "markdown":
        sys.stdout.write(render.render_markdown(envelope))
    else:
        sys.stdout.write(_json_text(envelope))
    sys.stdout.flush()
    return int(envelope["exit_code"])


def _json_text(envelope: Mapping[str, Any]) -> str:
    return json.dumps(envelope, ensure_ascii=False, indent=2) + "\n"


def _force_utf8_streams() -> None:
    """stdout 恒为 UTF-8 + LF：Windows 控制台默认 GBK 会让中文/非 ASCII 字符破坏「合法 UTF-8 JSON」。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", newline="\n")
        except (ValueError, OSError, AttributeError):  # pragma: no cover - 被替换的流不支持重配置
            pass


def _peek_subcommand(argv: Sequence[str]) -> str | None:
    """找出首个位置参数（即子命令 token），跳过需要取值的选项及其值。"""
    index = 0
    while index < len(argv):
        token = argv[index]
        if token == "--":
            return argv[index + 1] if index + 1 < len(argv) else None
        if token.startswith("-") and token != "-":
            name = token.split("=", 1)[0]
            index += 2 if name in VALUE_TAKING_OPTIONS and "=" not in token else 1
            continue
        return token
    return None


def _peek_format(argv: Sequence[str]) -> str:
    """在解析失败前尽力识别 ``--format``，保证错误包络也按用户要求的形式输出。"""
    for index, token in enumerate(argv):
        if token == "--format" and index + 1 < len(argv):
            return argv[index + 1] if argv[index + 1] in ("json", "markdown") else "json"
        if token.startswith("--format="):
            value = token.split("=", 1)[1]
            return value if value in ("json", "markdown") else "json"
    return "json"


def _elapsed_ms(started: float) -> int:
    return max(0, round((time.perf_counter() - started) * 1000))


def _iso_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def entry() -> None:
    """console_scripts / ``python -m pincontract`` 入口。"""
    raise SystemExit(main())


if __name__ == "__main__":  # pragma: no cover
    entry()
