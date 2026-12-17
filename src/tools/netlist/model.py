"""与格式无关的网表数据模型。

三种受支持来源（Protel2 文本、JLCEDA 原理图 JSON、JLCEDA PCB JSON）统一归一化
为同一套 ``Component`` / ``Net`` / ``PinRef``，供上层 ``pincontract init`` 与
``audit`` 复用，避免每个上层模块各自解析文本。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from functools import cached_property
from pathlib import Path


class NetlistFormat(str, Enum):
    """受支持的网表格式。

    ``JLC_EDA`` 同时覆盖嘉立创 EDA 导出的原理图网表与 PCB 网表：两者共用
    ``components[*].pinInfoMap[*]`` 结构（原理图多带引脚名与 ``pinClass``）。
    """

    PROTEL2 = "protel2"
    JLC_EDA = "jlc_eda"


@dataclass(frozen=True)
class PinRef:
    """网表中的一个物理引脚引用。"""

    designator: str
    pin_number: str
    pin_name: str | None = None
    pin_function: str | None = None
    footprint: str | None = None

    @property
    def endpoint(self) -> str:
        """端点标识，格式 ``<位号>.<引脚号>``，如 ``D1.A`` / ``R8.1``。"""
        return f"{self.designator}.{self.pin_number}"


@dataclass(frozen=True)
class Net:
    """一个网络（网络名 + 其上的全部引脚）。"""

    name: str
    pins: tuple[PinRef, ...]

    def endpoints(self) -> tuple[str, ...]:
        """网络上全部端点标识（保持网表原始顺序）。"""
        return tuple(pin.endpoint for pin in self.pins)


@dataclass(frozen=True)
class Component:
    """一个元件（位号 + 封装 + 型号 + 原始属性表）。"""

    designator: str
    uid: str | None = None
    footprint: str | None = None
    parttype: str | None = None
    properties: Mapping[str, str] = field(default_factory=dict, compare=False, hash=False)


@dataclass(frozen=True)
class Netlist:
    """归一化后的网表。"""

    source: Path
    format: NetlistFormat
    components: Mapping[str, Component]
    nets: tuple[Net, ...]

    @cached_property
    def pin_to_net(self) -> Mapping[str, str]:
        """端点标识（``<位号>.<引脚号>``）到网络名的映射。"""
        mapping: dict[str, str] = {}
        for net in self.nets:
            for pin in net.pins:
                mapping.setdefault(pin.endpoint, net.name)
        return mapping

    @cached_property
    def nets_by_name(self) -> Mapping[str, Net]:
        """网络名到 ``Net`` 的映射（同名网络已由解析器合并）。"""
        return {net.name: net for net in self.nets}

    @cached_property
    def pins_by_designator(self) -> Mapping[str, tuple[PinRef, ...]]:
        """位号到该元件全部已入网引脚的映射（保持网表原始顺序）。"""
        buckets: dict[str, list[PinRef]] = {}
        for net in self.nets:
            for pin in net.pins:
                buckets.setdefault(pin.designator, []).append(pin)
        return {designator: tuple(pins) for designator, pins in buckets.items()}

    def net_of(self, designator: str, pin_number: str) -> str | None:
        """查询某个端点的网络名（未入网返回 ``None``）。"""
        return self.pin_to_net.get(f"{designator}.{pin_number}")

    def net_named(self, name: str) -> Net | None:
        """按网络名取 ``Net``。"""
        return self.nets_by_name.get(name)


def build_netlist(
    *,
    source: Path,
    netlist_format: NetlistFormat,
    components: Mapping[str, Component],
    net_pins: Mapping[str, list[PinRef]],
) -> Netlist:
    """由「网络名 -> 引脚列表」构造 ``Netlist``（各格式解析器的公共出口）。"""
    nets = tuple(Net(name=name, pins=tuple(pins)) for name, pins in net_pins.items())
    return Netlist(
        source=source,
        format=netlist_format,
        components=dict(components),
        nets=nets,
    )
