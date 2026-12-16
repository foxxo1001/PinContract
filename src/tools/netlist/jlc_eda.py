"""嘉立创EDA（JLCEDA）JSON 网表解析器。

真实样本（同一块 555 样板，与 Protel2 文本导出等价）：

- ``tests/fixtures/phase0/repin-full/netlist-export/sch-JLCEDA.enet``（原理图网表）
- ``tests/fixtures/phase0/repin-full/netlist-export/pcb-JLCEDA.enet``（PCB 网表）

两者的公共结构（实测）为::

    {
      "version": "2.0.0",
      "projectId": "...",
      "components": {
        "<uid>": {
          "props": {"Designator": "U1", ...},
          "pinInfoMap": {
            "1": {"name": "STAT", "number": "1", "net": "CHG_STAT", "pinClass": ""},
            ...
          }
        }
      },
      ...
    }

网络信息不单独成表，而是挂在每个引脚的 ``net`` 字段上，因此解析时按网络名归组。
原理图网表带引脚名与 ``pinClass``，PCB 网表的引脚名为空，二者引脚-网络拓扑一致。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .errors import NetlistParseError, UnsupportedNetlistFormatError
from .model import Component, Netlist, NetlistFormat, PinRef, build_netlist

_FOOTPRINT_KEYS = ("Supplier Footprint", "Footprint")
_PARTTYPE_KEYS = ("Manufacturer Part", "PARTTYPE", "DeviceName", "Device")
_DESIGNATOR_KEYS = ("Designator", "DESIGNATOR")


def parse_jlc_eda(text: str, source: Path) -> Netlist:
    """解析嘉立创EDA JSON 网表（原理图或 PCB），返回归一化 ``Netlist``。"""
    try:
        payload: Any = json.loads(text)
    except json.JSONDecodeError as exc:
        raise UnsupportedNetlistFormatError(
            "文件不是合法 JSON，无法按嘉立创EDA 网表解析。",
            source=source.as_posix(),
            json_error=str(exc),
        ) from exc

    if not isinstance(payload, dict):
        raise UnsupportedNetlistFormatError(
            "嘉立创EDA 网表顶层必须是 JSON 对象。",
            source=source.as_posix(),
        )
    raw_components = payload.get("components")
    if not isinstance(raw_components, dict):
        raise UnsupportedNetlistFormatError(
            "嘉立创EDA 网表缺少 'components' 对象。",
            source=source.as_posix(),
            top_level_keys=sorted(payload.keys()),
        )

    components: dict[str, Component] = {}
    net_pins: dict[str, list[PinRef]] = {}

    for uid, raw_component in raw_components.items():
        if not isinstance(raw_component, dict):
            raise NetlistParseError(
                "元件记录必须是 JSON 对象。",
                uid=str(uid),
                source=source.as_posix(),
            )
        props = raw_component.get("props")
        props = props if isinstance(props, dict) else {}
        designator = _first_string(props, _DESIGNATOR_KEYS) or str(uid)
        component = Component(
            designator=designator,
            uid=str(uid),
            footprint=_first_string(props, _FOOTPRINT_KEYS),
            parttype=_first_string(props, _PARTTYPE_KEYS),
            properties={str(key): str(value) for key, value in props.items()},
        )
        components.setdefault(designator, component)

        pin_info_map = raw_component.get("pinInfoMap")
        if not isinstance(pin_info_map, dict):
            continue
        for pin_key, raw_pin in pin_info_map.items():
            if not isinstance(raw_pin, dict):
                raise NetlistParseError(
                    "引脚记录必须是 JSON 对象。",
                    uid=str(uid),
                    pin_key=str(pin_key),
                )
            net_name = raw_pin.get("net")
            if not isinstance(net_name, str) or not net_name.strip():
                continue
            pin_number = raw_pin.get("number")
            pin = PinRef(
                designator=designator,
                pin_number=str(pin_number if pin_number not in (None, "") else pin_key),
                pin_name=_optional_string(raw_pin.get("name")),
                pin_function=_optional_string(raw_pin.get("pinClass")),
                footprint=component.footprint,
            )
            net_pins.setdefault(net_name.strip(), []).append(pin)

    return build_netlist(
        source=source,
        netlist_format=NetlistFormat.JLC_EDA,
        components=components,
        net_pins=net_pins,
    )


def _first_string(mapping: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = _optional_string(mapping.get(key))
        if value is not None:
            return value
    return None


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
