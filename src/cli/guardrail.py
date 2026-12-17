"""``pincontract guardrail`` 子命令：argparse 规格与结果适配（契约见 INTERFACES §2.4）。

纯只读：暴露与 ``sync`` / ``remap`` 写前一致的确定性护栏内核。
"""

from __future__ import annotations

import argparse

from ..tools.constraints.loader import load_profile
from ..tools.contract.loader import load_workspace
from ..tools.contract.paths import resolve_cwd
from ..tools.contract.schema import BUSES, ROLES
from ..tools.guardrail.core import ACTION_REMAP, ACTIONS, GuardrailRequest, run_guardrail
from ..tools.netlist.parser import parse_netlist
from .main import Outcome, workspace_option_parent

DESCRIPTION = (
    "确定性非法拦截与追问校验器（纯只读）：对锁定脚、电源/地网络、芯片物理约束给出 "
    "ALLOW / BLOCK / CLARIFY、合法备选脚与追问选项。"
)


def register(
    subparsers: argparse._SubParsersAction, global_parent: argparse.ArgumentParser
) -> argparse.ArgumentParser:
    """把 ``guardrail`` 子命令注册进主解析器。"""
    parser = subparsers.add_parser(
        "guardrail",
        parents=[global_parent, workspace_option_parent()],
        help=DESCRIPTION,
        description=DESCRIPTION,
    )
    parser.add_argument("--action", choices=ACTIONS, default=ACTION_REMAP, help="护栏检查动作（默认 remap）。")
    parser.add_argument("--signal", default=None, help="信号 ID（remap/sync 条件必填，check_pin 可选）。")
    parser.add_argument("--from-pin", default=None, help="源引脚（remap 未传 --signal 时需与 --net 同传）。")
    parser.add_argument("--net", default=None, help="网络名（remap 未传 --signal 时必填；check_pin 可作为探测网络）。")
    parser.add_argument("--bus", choices=sorted(BUSES), default=None, help="信号总线类型（显式值必须与派生一致）。")
    parser.add_argument("--role", choices=sorted(ROLES), default=None, help="信号角色（显式值必须与派生一致）。")
    parser.add_argument("--to-pin", default=None, help="目标引脚（GPIOx 或 auto；缺省/auto 进入候选评估）。")
    return parser


def handle(args: argparse.Namespace) -> Outcome:
    """执行护栏判定并返回 CLI 统一结果。"""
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
    request = GuardrailRequest(
        action=args.action,
        signal_id=args.signal,
        from_pin=args.from_pin,
        net=args.net,
        bus=args.bus,
        role=args.role,
        to_pin=args.to_pin,
    )
    outcome = run_guardrail(workspace, profile, netlist, request)
    return Outcome(
        exit_code=outcome.exit_code,
        status=outcome.status,
        writes_performed=False,
        data=outcome.data,
        error=outcome.error,
        protected=workspace.protected,
    )
