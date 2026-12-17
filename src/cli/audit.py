"""``pincontract audit`` 子命令：argparse 规格与结果适配（契约见 INTERFACES §2.1）。

纯只读：加载基线 → 解析网表与固件头文件 → 加载芯片约束库 → 运行确定性审计引擎。
不调用任何模型，也不修改任何受保护制品。
"""

from __future__ import annotations

import argparse

from ..tools.audit.engine import FAIL_ON_LEVELS, run_audit
from ..tools.constraints.loader import load_profile
from ..tools.contract.loader import WorkspaceOverrides, load_workspace
from ..tools.contract.paths import resolve_cwd
from ..tools.errors import EdaBridgeUnavailableError
from ..tools.firmware.parser import parse_header
from ..tools.netlist.parser import parse_netlist
from .main import Outcome, workspace_option_parent

DESCRIPTION = (
    "跨层语义审计（纯只读）：联合解析 .eprj3/.enet 网表、board_pins.h、pin_contract.yaml 与芯片约束库，"
    "输出三方状态与分级告警。"
)


def register(
    subparsers: argparse._SubParsersAction, global_parent: argparse.ArgumentParser
) -> argparse.ArgumentParser:
    """把 ``audit`` 子命令注册进主解析器。"""
    parser = subparsers.add_parser(
        "audit",
        parents=[global_parent, workspace_option_parent()],
        help=DESCRIPTION,
        description=DESCRIPTION,
    )
    parser.add_argument("--eprj3", default=None, help="覆盖 baseline.eprj3_path（相对 CWD，拒收目录）。")
    parser.add_argument("--netlist", default=None, help="覆盖 baseline.netlist_path 或自动发现的 .enet 网表路径。")
    parser.add_argument("--firmware-header", default=None, help="覆盖 baseline.firmware_pin_header 的头文件路径。")
    parser.add_argument("--profile", default=None, help="覆盖 baseline.mcu.profile 的芯片约束 profile。")
    parser.add_argument(
        "--export-netlist",
        action="store_true",
        default=False,
        help="是否先通过 lceda-pro 在工程临时副本中导出最新 .enet（严禁写回原工程目录）。",
    )
    parser.add_argument(
        "--fail-on",
        choices=FAIL_ON_LEVELS,
        default="P0",
        help="触发退出码 2 的最低告警等级（默认 P0）。",
    )
    return parser


def handle(args: argparse.Namespace) -> Outcome:
    """执行审计并返回 CLI 统一结果。"""
    cwd = resolve_cwd()
    workspace = load_workspace(
        contract=args.contract,
        constraints_dir=args.constraints_dir,
        cwd=cwd,
        overrides=WorkspaceOverrides(
            eprj3=args.eprj3,
            netlist=args.netlist,
            firmware_header=args.firmware_header,
            profile=args.profile,
        ),
    )
    if args.output:
        workspace.protected.check((cwd / args.output).resolve())

    if args.export_netlist:
        # 生产化 lceda-pro 桥接器归 T3.2；在只读审计中绝不猜测文件或修改原工程目录。
        raise EdaBridgeUnavailableError(
            "--export-netlist 需要 lceda-pro 桥接器（T3.2 生产化尚未落位）；请先手动导出最新 .enet 或移除该参数。"
        )

    profile = load_profile(workspace.constraints_dir, workspace.profile)
    netlist = parse_netlist(workspace.netlist_path)
    header = parse_header(workspace.firmware_header)
    hashes_before = workspace.integrity_targets().digest()

    result = run_audit(
        workspace,
        profile,
        netlist,
        header,
        fail_on=args.fail_on,
        hashes_before=hashes_before,
    )
    return Outcome(
        exit_code=result.exit_code,
        status=result.status,
        writes_performed=False,
        data=result.data,
        error=None,
        protected=workspace.protected,
    )
