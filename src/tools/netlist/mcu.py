"""主控引脚拓扑抽取：网表 -> MCU 的 GPIO 引脚 / 网络 / 对端端点。

引脚名归一化只接受带字母前缀的 GPIO 命名（``GPIO45`` / ``IO45`` / ``IO_45``），
避免把 ``MCP73831`` 这类器件的 ``VSS`` / ``PROG`` 引脚误判成 GPIO；ESP32 系列
网表导出中主控引脚名即为 ``IOxx`` / ``GPIOxx``。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import McuLookupError
from .model import Netlist

GPIO_PIN_NAME_RE = re.compile(r"^(?:GPIO|IO)_?(\d{1,2})$", re.IGNORECASE)
MAX_GPIO_NUMBER = 48

# 网表引脚电气类型 -> pin_contract.yaml 的 role 取值（docs/INTERFACES.md §3.1 role 枚举）
_DIRECTION_ROLES = {
    "input": "INPUT",
    "output": "OUTPUT",
    "bidir": "BIDIR",
    "bidirectional": "BIDIR",
    "passive": "BIDIR",
    "power": "BIDIR",
    "open collector": "BIDIR",
    "open emitter": "BIDIR",
    "hiz": "BIDIR",
}


@dataclass(frozen=True)
class McuPin:
    """主控的一个 GPIO 引脚及其在网络上的拓扑。"""

    gpio: str
    pin_number: str
    pin_name: str | None
    net: str
    endpoints: tuple[str, ...]
    direction: str

    @property
    def gpio_number(self) -> int:
        """GPIO 编号（``"GPIO45"`` -> ``45``）。"""
        return int(self.gpio[len("GPIO") :])


def normalize_gpio_pin(pin_name: str | None) -> str | None:
    """把网表引脚名归一化为 ``GPIO<n>``；非 GPIO 引脚返回 ``None``。"""
    if not pin_name:
        return None
    match = GPIO_PIN_NAME_RE.match(pin_name.strip())
    if match is None:
        return None
    number = int(match.group(1))
    if number > MAX_GPIO_NUMBER:
        return None
    return f"GPIO{number}"


def extract_mcu_pins(netlist: Netlist, designator: str) -> tuple[McuPin, ...]:
    """抽取指定主控位号的全部 GPIO 引脚，按 GPIO 编号升序返回。

    未在网表中出现的主控位号抛 :class:`McuLookupError`；主控存在但没有任何
    GPIO 命名引脚时返回空元组（调用方据此判定基线无法生成）。
    """
    if designator not in netlist.components:
        raise McuLookupError(
            "网表中找不到指定主控位号。",
            designator=designator,
            available_designators=sorted(netlist.components),
        )

    pins: dict[str, McuPin] = {}
    for net in netlist.nets:
        for pin in net.pins:
            if pin.designator != designator:
                continue
            gpio = normalize_gpio_pin(pin.pin_name)
            if gpio is None or gpio in pins:
                continue
            endpoints = tuple(
                sorted(
                    (
                        other.endpoint
                        for other in net.pins
                        if other.endpoint != pin.endpoint
                    ),
                    key=lambda item: item.encode("utf-8"),
                )
            )
            pins[gpio] = McuPin(
                gpio=gpio,
                pin_number=pin.pin_number,
                pin_name=pin.pin_name,
                net=net.name,
                endpoints=endpoints,
                direction=role_for_pin_function(pin.pin_function),
            )

    return tuple(sorted(pins.values(), key=lambda item: item.gpio_number))


def role_for_pin_function(pin_function: str | None) -> str:
    """把网表引脚电气类型映射为 ``role``；未知类型保守取 ``BIDIR``。"""
    if not pin_function:
        return "BIDIR"
    return _DIRECTION_ROLES.get(pin_function.strip().lower(), "BIDIR")
