"""网表解析层（Layer 3）：``.enet`` 网表的确定性解析。

对应 ``docs/ARCHITECTURE.md`` 的「Layer 3 · 网表与基线引擎」与
``docs/INTERFACES.md`` §3.1.1「路径解析基准与 ``.enet`` 发现规则」。

本包只解析文件内容，绝不修改 ``.esch2`` / ``.epcb2`` 图形文件。
"""

from __future__ import annotations

from .errors import (
    AmbiguousNetlistCandidatesError,
    McuLookupError,
    NetlistDiscoveryError,
    NetlistError,
    NetlistNotFoundError,
    NetlistParseError,
    UnsupportedNetlistFormatError,
)
from .mcu import McuPin, extract_mcu_pins, normalize_gpio_pin
from .model import Component, Net, Netlist, NetlistFormat, PinRef
from .parser import detect_format, discover_netlist, parse_netlist, parse_netlist_text

__all__ = [
    "AmbiguousNetlistCandidatesError",
    "Component",
    "McuLookupError",
    "McuPin",
    "Net",
    "Netlist",
    "NetlistDiscoveryError",
    "NetlistError",
    "NetlistFormat",
    "NetlistNotFoundError",
    "NetlistParseError",
    "PinRef",
    "UnsupportedNetlistFormatError",
    "detect_format",
    "discover_netlist",
    "extract_mcu_pins",
    "normalize_gpio_pin",
    "parse_netlist",
    "parse_netlist_text",
]
