"""``lceda-pro`` 4.1.126+ 无头 EDA 桥接层（``docs/INTERFACES.md`` §5 / §8）。

生产化自 Phase 0 已验证的原子脚本：``discover.js`` / ``read_state.js`` /
``pcb_sync.js`` / ``export_netlist.js``，并新增通用空闲目标脚换脚脚本 ``repin_simple.js``。
所有会话必须在结束/异常时销毁并经 ``session list`` 复核；绝不硬编码本机绝对路径。
"""

from .bridge import (
    EdaExecutionError,
    EdaExecutor,
    LcedaProExecutor,
    default_executor,
)

__all__ = [
    "EdaExecutionError",
    "EdaExecutor",
    "LcedaProExecutor",
    "default_executor",
]
