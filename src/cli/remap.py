"""``pincontract remap`` 子命令：argparse 规格与结果适配（契约见 INTERFACES §2.3）。"""

from __future__ import annotations

import argparse

from ..tools.constraints.loader import load_profile
from ..tools.contract.loader import load_workspace
from ..tools.contract.paths import resolve_cwd
from ..tools.firmware.parser import parse_header
from ..tools.netlist.parser import parse_netlist
from ..tools.remap.engine import VERIFY_MODES, RemapRequest, run_remap
from .main import Outcome, workspace_option_parent

DESCRIPTION = (
    "经确认的单信号反向换脚：预览模式输出结构化 Plan 与 plan_id（受保护制品零写入）；"
    "执行模式 --apply --confirm --plan-id 在快照保护下调用 lceda-pro 无头换脚并校验回滚。"
)


def register(
    subparsers: argparse._SubParsersAction, global_parent: argparse.ArgumentParser
) -> argparse.ArgumentParser:
    """把 ``remap`` 子命令注册进主解析器。"""
    parser = subparsers.add_parser(
        "remap",
        parents=[global_parent, workspace_option_parent()],
        help=DESCRIPTION,
        description=DESCRIPTION,
    )
    parser.add_argument("--signal", default=None, help="预览模式必填：单个待换脚信号 ID。")
    parser.add_argument("--request", default=None, help="可选：用户原话记录，不参与 plan_id。")
    parser.add_argument("--target-pin", default=None, help="目标引脚（GPIOx 或 auto，默认 auto）。")
    parser.add_argument("--apply", action="store_true", default=False, help="切换到执行写回模式。")
    parser.add_argument("--confirm", action="store_true", default=False, help="执行模式显式确认标记。")
    parser.add_argument("--plan-id", default=None, help="执行模式必填：预览产出的 16 位十六进制计划 ID。")
    parser.add_argument("--plan-file", default=None, help="执行模式可选：显式指定计划 JSON 路径。")
    parser.add_argument(
        "--headless",
        action="store_true",
        default=False,
        help="透传给 lceda-pro open --headless（执行模式）。",
    )
    parser.add_argument(
        "--verify-mode",
        choices=VERIFY_MODES,
        default="auto",
        help="固件编译校验模式：auto / idf_build / syntax_only（仅执行模式）。",
    )
    return parser


def handle(args: argparse.Namespace) -> Outcome:
    """执行 remap 预览或写回并返回 CLI 统一结果。"""
    cwd = resolve_cwd()
    workspace = load_workspace(
        contract=args.contract,
        constraints_dir=args.constraints_dir,
        cwd=cwd,
    )
    if getattr(args, "output", None):
        workspace.protected.check((cwd / args.output).resolve())

    profile = load_profile(workspace.constraints_dir, workspace.profile)
    netlist = parse_netlist(workspace.netlist_path)
    header = parse_header(workspace.firmware_header)
    request = RemapRequest(
        signal=args.signal,
        request=args.request,
        target_pin=args.target_pin,
        apply=bool(args.apply),
        confirm=bool(args.confirm),
        plan_id=args.plan_id,
        plan_file=args.plan_file,
        headless=bool(args.headless),
        verify_mode=args.verify_mode,
        lceda_bin=args.lceda_bin,
        cwd=cwd,
    )
    outcome = run_remap(workspace, profile, netlist, header, request)
    return Outcome(
        exit_code=outcome.exit_code,
        status=outcome.status,
        writes_performed=outcome.writes_performed,
        data=outcome.data,
        error=outcome.error,
        protected=workspace.protected,
    )
