"""``pincontract init`` 子命令：argparse 规格与结果适配（契约见 INTERFACES §2.5）。"""

from __future__ import annotations

import argparse

from ..tools.contract.init import InitRequest, run_init
from ..tools.contract.paths import resolve_cwd
from .main import Outcome

DESCRIPTION = (
    "初始化 pin_contract.yaml 基线：解析 .enet 网表与 board_pins.h，按引脚编号绑定信号，"
    "写出含规范化 SHA-256 的初始基线（新建是唯一不经 --apply --confirm 的写入）。"
)


def register(
    subparsers: argparse._SubParsersAction, global_parent: argparse.ArgumentParser
) -> argparse.ArgumentParser:
    """把 ``init`` 子命令注册进主解析器。"""
    parser = subparsers.add_parser("init", parents=[global_parent], help=DESCRIPTION, description=DESCRIPTION)
    parser.add_argument("--eprj3", default=None, help="必填：.eprj3 入口文件路径（相对 CWD，拒收目录）。")
    parser.add_argument("--netlist", default=None, help="可选：显式指定 .enet 网表路径。")
    parser.add_argument("--firmware-header", default=None, help="必填：ESP-IDF board_pins.h 路径（相对 CWD）。")
    parser.add_argument("--mcu-designator", default="U1", help="主控位号，默认 U1。")
    parser.add_argument("--profile", default=None, help="必填：芯片约束 profile，如 esp32_s3_n16r8。")
    parser.add_argument("--constraints-dir", default=None, help="芯片约束库 YAML 目录（默认 ./configs/mcu）。")
    parser.add_argument(
        "--output",
        default=None,
        help="初始基线落盘路径，默认 ./pin_contract.yaml（不是报告导出路径）。",
    )
    parser.add_argument("--force", action="store_true", help="允许覆盖已存在的基线。")
    parser.add_argument("--confirm", action="store_true", help="显式确认标记；覆写必须与 --force 同时传入。")
    return parser


def handle(args: argparse.Namespace) -> Outcome:
    """把 argparse 命名空间转换为 ``InitRequest`` 并执行。"""
    request = InitRequest(
        cwd=resolve_cwd(),
        eprj3=args.eprj3,
        netlist=args.netlist,
        firmware_header=args.firmware_header,
        constraints_dir=args.constraints_dir,
        mcu_designator=args.mcu_designator or "U1",
        profile=args.profile,
        output=args.output,
        force=bool(args.force),
        confirm=bool(args.confirm),
    )
    outcome = run_init(request)
    return Outcome(
        exit_code=outcome.exit_code,
        status=outcome.status,
        writes_performed=outcome.writes_performed,
        data=outcome.data,
        error=outcome.error,
        protected=outcome.protected,
    )
