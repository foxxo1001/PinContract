"""Protel Netlist 2.0 文本格式解析器。

真实样本：``tests/fixtures/phase0/repin-full/netlist-export/sch-PROTEL2.enet``
（嘉立创EDA 4.1.126 ``sch_ManufactureData.getNetlistFile("PROTEL2")`` 导出，CRLF）。

格式结构（实测）::

    PROTEL NETLIST 2.0
    [
    DESIGNATOR
    J1
    FOOTPRINT
    USB-C-SMD_UJC-HP-3-SMT-TR
    ...
    <空行>
    *
    ]
    (
    GND
    U1-2 MCP73831T-2ACI/OT-VSS Passive
    ...
    )

- 元件块：``[`` 开始，``*`` + ``]`` 结束，内部为「键行 / 值行」交替的属性对；
  记录尾部可能带一行空行，解析前先剔除尾部空行再配对。
- 网络块：``(`` 开始，``)`` 结束；首行为网络名（可能带行尾空格），其余每行一个
  引脚，格式为 ``<位号>-<引脚号> <封装>-<引脚名> <引脚电气类型>``，字段间以空格分隔，
  行尾常带尾随空格。
"""

from __future__ import annotations

from pathlib import Path

from .errors import NetlistParseError, UnsupportedNetlistFormatError
from .model import Component, Netlist, NetlistFormat, PinRef, build_netlist

PROTEL2_HEADER_PREFIX = "PROTEL"
_COMPONENT_START = "["
_COMPONENT_END_TOKENS = frozenset({"*", "]"})
_NET_START = "("
_NET_END = ")"


def parse_protel2(text: str, source: Path) -> Netlist:
    """解析 Protel Netlist 2.0 文本，返回归一化 ``Netlist``。"""
    lines = text.splitlines()
    start = _first_non_blank(lines)
    if start is None or not lines[start].strip().upper().startswith(PROTEL2_HEADER_PREFIX):
        raise UnsupportedNetlistFormatError(
            "文件不是 Protel Netlist 2.0 文本（缺少 'PROTEL NETLIST 2.0' 头）。",
            source=source.as_posix(),
        )

    components: dict[str, Component] = {}
    net_pins: dict[str, list[PinRef]] = {}

    index = start + 1
    while index < len(lines):
        token = lines[index].strip()
        if token == _COMPONENT_START:
            index, record = _read_component_record(lines, index + 1)
            component = _component_from_record(record)
            # 重复位号的第二份记录直接忽略（保持首次出现，确定性）
            components.setdefault(component.designator, component)
            continue
        if token == _NET_START:
            index, net_name, pins = _read_net_block(lines, index + 1)
            net_pins.setdefault(net_name, []).extend(pins)
            continue
        index += 1

    return build_netlist(
        source=source,
        netlist_format=NetlistFormat.PROTEL2,
        components=components,
        net_pins=net_pins,
    )


def _first_non_blank(lines: list[str]) -> int | None:
    for position, line in enumerate(lines):
        if line.strip():
            return position
    return None


def _read_component_record(lines: list[str], index: int) -> tuple[int, list[str]]:
    """读取一个元件块内部的行，直到 ``*`` / ``]`` 结束标记。"""
    record: list[str] = []
    while index < len(lines):
        token = lines[index].strip()
        if token in _COMPONENT_END_TOKENS:
            if token == "*":
                index += 1
                if index < len(lines) and lines[index].strip() == "]":
                    index += 1
            else:
                index += 1
            return index, _strip_trailing_blank_lines(record)
        if token in {_COMPONENT_START, _NET_START}:
            raise NetlistParseError(
                "元件块未以 '*' 或 ']' 结束，疑似网表被截断。",
                line=index + 1,
            )
        record.append(lines[index])
        index += 1
    raise NetlistParseError("元件块在文件结尾处未闭合。", line=index)


def _strip_trailing_blank_lines(record: list[str]) -> list[str]:
    end = len(record)
    while end > 0 and not record[end - 1].strip():
        end -= 1
    return record[:end]


def _component_from_record(record: list[str]) -> Component:
    properties: dict[str, str] = {}
    for offset in range(0, len(record) - 1, 2):
        key = record[offset].strip()
        value = record[offset + 1].strip()
        if not key:
            continue
        properties.setdefault(key, value)

    designator = properties.get("DESIGNATOR") or properties.get("Designator") or ""
    if not designator:
        raise NetlistParseError("元件块缺少 DESIGNATOR 字段。")
    return Component(
        designator=designator,
        uid=properties.get("Unique ID") or None,
        footprint=properties.get("FOOTPRINT") or properties.get("Supplier Footprint") or None,
        parttype=properties.get("PARTTYPE") or properties.get("Manufacturer Part") or None,
        properties=properties,
    )


def _read_net_block(lines: list[str], index: int) -> tuple[int, str, list[PinRef]]:
    """读取一个网络块，返回 (下一个起始行, 网络名, 引脚列表)。"""
    entries: list[str] = []
    closed = False
    while index < len(lines):
        token = lines[index].strip()
        if token == _NET_END:
            index += 1
            closed = True
            break
        entries.append(lines[index])
        index += 1
    if not closed:
        raise NetlistParseError("网络块在文件结尾处未闭合。", line=index)
    if not entries:
        raise NetlistParseError("网络块缺少网络名。", line=index)

    net_name = entries[0].strip()
    if not net_name:
        raise NetlistParseError("网络块的网络名为空。", line=index)
    pins = [_parse_pin_line(raw) for raw in entries[1:] if raw.strip()]
    return index, net_name, pins


def _parse_pin_line(raw: str) -> PinRef:
    tokens = raw.split()
    head = tokens[0]
    if "-" not in head:
        raise NetlistParseError(
            "引脚行缺少 '<位号>-<引脚号>' 前缀，无法解析。",
            pin_line=raw,
        )
    designator, pin_number = head.split("-", 1)
    if not designator or not pin_number:
        raise NetlistParseError("引脚行的位号或引脚号为空。", pin_line=raw)

    footprint: str | None = None
    pin_name: str | None = None
    if len(tokens) >= 2:
        footprint_and_pin = tokens[1]
        if "-" in footprint_and_pin:
            footprint, pin_name = footprint_and_pin.rsplit("-", 1)
        else:
            footprint = footprint_and_pin
    pin_function = tokens[2] if len(tokens) >= 3 else None
    return PinRef(
        designator=designator,
        pin_number=pin_number,
        pin_name=pin_name or None,
        pin_function=pin_function or None,
        footprint=footprint or None,
    )
