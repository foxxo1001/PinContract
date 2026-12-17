"""``pincontract sync`` 子命令：argparse 规格与结果适配（契约见 INTERFACES §2.2）。"""

from __future__ import annotations

import argparse

from ..tools.constraints.loader import load_profile
from ..tools.contract.loader import load_workspace
from ..tools.contract.paths import resolve_cwd
from ..tools.firmware.parser import parse_header
from ..tools.firmware.verifier import VERIFY_MODES
from ..tools.netlist.parser import parse_netlist
from ..tools.sync.engine import SyncRequest, run_sync
from .main import Outcome, workspace_option_parent

DESCRIPTION = (
    "硬件单边变更同步固件（默认 Dry-Run）：生成 board_pins.h 最小补丁，确认后应用补丁、编译校验、"
    "推进 pin_contract.yaml；双边冲突时阻断并等待 --resolve 裁决。"
)


def register(
    subparsers: argparse._SubParsersAction, global_parent: argparse.ArgumentParser
) -> argparse.ArgumentParser:
    """把 ``sync`` 子命令注册进主解析器。"""
    parser = subparsers.add_parser(
        "sync",
        parents=[global_parent, workspace_option_parent()],
        help=DESCRIPTION,
        description=DESCRIPTION,
    )
    parser.add_argument("--apply", action="store_true", default=False, help="请求执行固件与基线落盘修改（不传则强制 Dry-Run）。")
    parser.add_argument("--confirm", action="store_true", default=False, help="显式确认标记；写入必须同时传 --apply --confirm。")
    parser.add_argument(
        "--resolve",
        action="append",
        default=[],
        metavar="spec",
        help="可重复传参裁决双边冲突：<signal_id>=<use_hw|use_fw_remap|set_pin:GPIOx|abort>。",
    )
    parser.add_argument(
        "--verify-mode",
        choices=VERIFY_MODES,
        default="auto",
        help="编译校验模式：auto（优先 idf_build）/ idf_build / syntax_only（默认 auto）。",
    )
    parser.add_argument("--verify-cmd", default=None, help="自定义固件编译校验命令（覆盖默认命令）。")
    parser.add_argument(
        "--export-netlist",
        action="store_true",
        default=False,
        help="同步前是否经 lceda-pro 在副本中刷新 .enet。",
    )
    return parser


def handle(args: argparse.Namespace) -> Outcome:
    """执行同步并返回 CLI 统一结果。"""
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
    request = SyncRequest(
        apply=bool(args.apply),
        confirm=bool(args.confirm),
        resolves=tuple(args.resolve or ()),
        verify_mode=args.verify_mode,
        verify_cmd=args.verify_cmd,
        export_netlist=bool(args.export_netlist),
        env=None,
        cwd=cwd,
    )
    outcome = run_sync(workspace, profile, netlist, header, request)
    return Outcome(
        exit_code=outcome.exit_code,
        status=outcome.status,
        writes_performed=outcome.writes_performed,
        data=outcome.data,
        error=outcome.error,
        protected=workspace.protected,
    )
