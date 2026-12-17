"""网表解析异常类型。

每个异常带确定性的 ``code``（均为 ``Exit 10`` / ``INVALID_INPUT_OR_SCHEMA``），
由 CLI 入口经 :class:`src.tools.errors.ToolError` 统一映射进包络的 ``error`` 对象。
"""

from __future__ import annotations

from ..errors import ToolError


class NetlistError(ToolError):
    """网表解析层基础异常。"""

    code = "NETLIST_ERROR"


class NetlistParseError(NetlistError):
    """文件存在但内容无法按声明格式解析。"""

    code = "NETLIST_PARSE_ERROR"


class UnsupportedNetlistFormatError(NetlistParseError):
    """无法识别网表格式（既不是 Protel2 文本，也不是 JLCEDA JSON）。"""

    code = "UNSUPPORTED_NETLIST_FORMAT"


class NetlistDiscoveryError(NetlistError):
    """按 §3.1.1 自动发现 ``.enet`` 失败（未找到或候选歧义）。"""

    code = "NETLIST_DISCOVERY_ERROR"


class NetlistNotFoundError(NetlistDiscoveryError):
    """工程目录下没有任何 ``.enet`` 网表。"""

    code = "NETLIST_NOT_FOUND"


class AmbiguousNetlistCandidatesError(NetlistDiscoveryError):
    """存在多个 ``.enet`` 候选，拒绝猜测。"""

    code = "AMBIGUOUS_NETLIST_CANDIDATES"


class McuLookupError(NetlistError):
    """在网表中找不到指定主控位号。"""

    code = "MCU_NOT_FOUND"
