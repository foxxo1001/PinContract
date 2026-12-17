"""基线文档构建：``.enet`` 网表 + ``board_pins.h`` -> ``pin_contract.yaml`` 文档对象。

绑定规则（确定性，不含任何猜测）：

1. 只把**主控 GPIO 引脚名**（``IOxx`` / ``GPIOxx``）视为可绑定引脚，其余引脚（``GND`` /
   ``VSS`` / ``PROG`` 等）不参与绑定；
2. 只把 ``PIN_`` 前缀、带整数或 ``GPIO_NUM_xx`` 值的宏视为固件侧引脚宏，宏名去掉 ``PIN_``
   前缀并小写后作为信号 ID（须匹配 ``^[a-z][a-z0-9_]{1,63}$``）；
3. 硬件引脚与固件宏按**引脚编号相等**绑定；一个 GPIO 命中多个宏时按 ``(宏名, 行号)``
   取第一个，其余计入 ``unmatched_fw_macros``；
4. 未绑定的两侧分别计入 ``unmatched_hw_pins`` / ``unmatched_fw_macros``，绝不臆造信号。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..firmware.parser import HeaderDocument, MacroDefinition, parse_header
from ..netlist.mcu import MAX_GPIO_NUMBER, McuPin, extract_mcu_pins
from ..netlist.model import Netlist
from ..netlist.parser import parse_netlist
from .errors import BaselineHasNoSignalsError
from .hashing import contract_content_sha256, semantic_file_sha256, tree_sha256
from .paths import relative_to_contract
from .schema import MACRO_RE, SIGNAL_ID_RE

PIN_MACRO_PREFIX = "PIN_"
CONFIRMED_BY_INIT = "init"
BUS_GPIO = "GPIO"


@dataclass(frozen=True)
class BaselineBuildRequest:
    """构建基线所需的最小上下文（全部为已解析的绝对路径）。"""

    eprj3_path: Path
    netlist_path: Path
    firmware_header_path: Path
    contract_dir: Path
    mcu_designator: str
    profile: str
    confirmed_at: str


@dataclass(frozen=True)
class BaselineBuild:
    """构建结果。"""

    document: dict[str, Any]
    signals_bound: int
    unmatched_hw_pins: tuple[str, ...]
    unmatched_fw_macros: tuple[str, ...]
    baseline_hashes: dict[str, str]


def build_baseline_document(request: BaselineBuildRequest) -> BaselineBuild:
    """构建符合 ``docs/INTERFACES.md`` §3 的基线文档。"""
    netlist = parse_netlist(request.netlist_path)
    header = parse_header(request.firmware_header_path)
    return build_from_parsed(
        request=request,
        netlist=netlist,
        header=header,
    )


def build_from_parsed(
    *,
    request: BaselineBuildRequest,
    netlist: Netlist,
    header: HeaderDocument,
) -> BaselineBuild:
    """由已解析的网表与头文件构建基线（便于单测注入）。"""
    mcu_pins = extract_mcu_pins(netlist, request.mcu_designator)
    pins_by_gpio: dict[str, McuPin] = {pin.gpio: pin for pin in mcu_pins}

    candidates: dict[str, list[MacroDefinition]] = {}
    unmatched_fw_macros: list[str] = []
    for macro in header.pin_macros():
        gpio = gpio_for_macro(macro)
        if gpio is None or gpio not in pins_by_gpio:
            unmatched_fw_macros.append(macro.name)
            continue
        if signal_id_from_macro(macro.name) is None:
            unmatched_fw_macros.append(macro.name)
            continue
        candidates.setdefault(gpio, []).append(macro)

    signals: list[dict[str, Any]] = []
    firmware_file = relative_to_contract(request.firmware_header_path, request.contract_dir)
    for gpio, macros in candidates.items():
        ordered = sorted(macros, key=lambda item: (item.name, item.line))
        chosen = ordered[0]
        unmatched_fw_macros.extend(macro.name for macro in ordered[1:])
        pin = pins_by_gpio[gpio]
        signal_id = signal_id_from_macro(chosen.name)
        assert signal_id is not None  # 已在上方过滤
        signals.append(
            {
                "id": signal_id,
                "bus": BUS_GPIO,
                "role": pin.direction,
                "hw": {
                    "mcu_pin": pin.gpio,
                    "pad_number": pin.pin_number,
                    "net": pin.net,
                    "endpoints": list(pin.endpoints),
                },
                "fw": {
                    "file": firmware_file,
                    "macro": chosen.name,
                    "value": int(chosen.value),
                    "style": chosen.style,
                },
            }
        )
    signals.sort(key=lambda item: str(item["id"]).encode("utf-8"))
    unmatched_hw_pins = sorted(
        (gpio for gpio in pins_by_gpio if gpio not in candidates),
        key=lambda item: int(item[len("GPIO") :]),
    )

    if not signals:
        raise BaselineHasNoSignalsError(
            "网表与固件头未能绑定出任何信号，拒绝生成不含信号的基线。",
            mcu_designator=request.mcu_designator,
            mcu_gpio_pins=[pin.gpio for pin in mcu_pins],
            unmatched_fw_macros=sorted(unmatched_fw_macros),
            netlist=request.netlist_path.as_posix(),
            firmware_header=request.firmware_header_path.as_posix(),
        )

    component = netlist.components.get(request.mcu_designator)
    part = (component.parttype if component is not None else None) or request.profile
    firmware_project_dir = detect_firmware_project_dir(
        request.firmware_header_path, request.contract_dir
    )

    hashes = {
        "eprj3_tree_sha256": tree_sha256(request.eprj3_path.parent, semantic=True),
        "netlist_sha256": semantic_file_sha256(request.netlist_path),
        "firmware_header_sha256": semantic_file_sha256(request.firmware_header_path),
    }

    document: dict[str, Any] = {
        "version": "1.0",
        "baseline": {
            "confirmed_at": request.confirmed_at,
            "confirmed_by": CONFIRMED_BY_INIT,
            "eprj3_path": relative_to_contract(request.eprj3_path, request.contract_dir),
            "netlist_path": relative_to_contract(request.netlist_path, request.contract_dir),
            "firmware_pin_header": firmware_file,
            "firmware_project_dir": (
                relative_to_contract(firmware_project_dir, request.contract_dir)
                if firmware_project_dir is not None
                else None
            ),
            "hashes": dict(hashes),
            "mcu": {
                "designator": request.mcu_designator,
                "part": part,
                "profile": request.profile,
                "wifi_enabled": False,
            },
        },
        "locked_pins": [],
        "signals": signals,
    }
    document["baseline"]["hashes"]["contract_content_sha256"] = contract_content_sha256(
        document
    )

    return BaselineBuild(
        document=document,
        signals_bound=len(signals),
        unmatched_hw_pins=tuple(unmatched_hw_pins),
        unmatched_fw_macros=tuple(sorted(unmatched_fw_macros)),
        baseline_hashes=dict(document["baseline"]["hashes"]),
    )


def gpio_for_macro(macro: MacroDefinition) -> str | None:
    """把固件宏的整数值映射为 ``GPIO<n>``；超出芯片范围返回 ``None``。"""
    if macro.value is None:
        return None
    if macro.value < 0 or macro.value > MAX_GPIO_NUMBER:
        return None
    return f"GPIO{macro.value}"


def signal_id_from_macro(macro_name: str) -> str | None:
    """``PIN_STATUS_LED`` -> ``status_led``；不符合契约命名时返回 ``None``。"""
    if not MACRO_RE.match(macro_name):
        return None
    upper = macro_name.upper()
    if not upper.startswith(PIN_MACRO_PREFIX):
        return None
    signal_id = upper[len(PIN_MACRO_PREFIX) :].lower()
    if not SIGNAL_ID_RE.match(signal_id):
        return None
    return signal_id


def detect_firmware_project_dir(
    firmware_header_path: Path, contract_dir: Path
) -> Path | None:
    """从引脚头目录向上查找 ESP-IDF 工程根（含 ``CMakeLists.txt``），找不到返回 ``None``。

    组件目录（如 ``main/``）自身也带 ``CMakeLists.txt``，因此优先取 ``contract_dir`` 以内**最上层**
    的候选；若其中有 ``CMakeLists.txt`` 引用了 ``project.cmake`` / 声明了 ``project(...)``，则取其最高者。
    """
    stop = Path(contract_dir).resolve()
    current = Path(firmware_header_path).resolve().parent
    candidates: list[Path] = []
    while True:
        cmake = current / "CMakeLists.txt"
        if cmake.is_file():
            candidates.append(current)
        if current == stop or current.parent == current:
            break
        current = current.parent
    if not candidates:
        return None

    def is_project_root(path: Path) -> bool:
        try:
            text = (path / "CMakeLists.txt").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        return "project.cmake" in text or "project(" in text

    roots = [path for path in candidates if is_project_root(path)]
    return (roots or candidates)[-1]
