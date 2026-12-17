"""三方同步状态机（``docs/ARCHITECTURE.md`` §4）：Base（基线）vs HW（``.enet``）vs FW（``board_pins.h``）。

对基线中的每个信号读取「基线引脚 / 当前硬件网表引脚 / 当前固件宏引脚」三元组，按下表确定性判定：

===================  =========================================================
ALIGNED             HW == Base 且 FW == Base
HW_ONLY_CHANGED     HW != Base 且 FW == Base
FW_ONLY_CHANGED     HW == Base 且 FW != Base
BOTH_CONVERGED      HW != Base 且 FW != Base 且 HW == FW
CONFLICT_DIVERGED   HW != Base 且 FW != Base 且 HW != FW
ORPHAN_HW / ORPHAN_FW  仅硬件或仅固件存在该信号（漏定义 / 孤立）
===================  =========================================================

状态机只做判定，不裁决、不写入；需要人工裁决的分支由上层以退出码 + 结构化字段交给宿主。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..constraints.loader import Profile
from ..constraints.rules import is_power_net
from ..firmware.parser import HeaderDocument, MacroDefinition
from ..netlist.mcu import McuPin, extract_mcu_pins
from ..netlist.model import Netlist
from .loader import Workspace

STATE_ALIGNED = "ALIGNED"
STATE_HW_ONLY_CHANGED = "HW_ONLY_CHANGED"
STATE_FW_ONLY_CHANGED = "FW_ONLY_CHANGED"
STATE_BOTH_CONVERGED = "BOTH_CONVERGED"
STATE_CONFLICT_DIVERGED = "CONFLICT_DIVERGED"
STATE_ORPHAN_HW = "ORPHAN_HW"
STATE_ORPHAN_FW = "ORPHAN_FW"
STATES = (
    STATE_ALIGNED,
    STATE_HW_ONLY_CHANGED,
    STATE_FW_ONLY_CHANGED,
    STATE_BOTH_CONVERGED,
    STATE_CONFLICT_DIVERGED,
    STATE_ORPHAN_HW,
    STATE_ORPHAN_FW,
)


@dataclass(frozen=True)
class SignalSnapshot:
    """一个信号的三方读数。"""

    signal_id: str
    state: str
    base_pin: str | None
    hw_pin: str | None
    fw_pin: str | None
    hw_net: str | None
    fw_macro: str | None
    #: 契约中的信号条目（孤立信号为 ``None``）
    signal: dict[str, Any] | None = None
    hw_mcu_pin: McuPin | None = None
    fw_macro_def: MacroDefinition | None = None

    @property
    def from_contract(self) -> bool:
        return self.signal is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal_id": self.signal_id,
            "state": self.state,
            "base_pin": self.base_pin,
            "hw_pin": self.hw_pin,
            "fw_pin": self.fw_pin,
            "hw_net": self.hw_net,
            "fw_macro": self.fw_macro,
        }


@dataclass(frozen=True)
class StateReport:
    """全部信号的三方比对结果。"""

    signals: tuple[SignalSnapshot, ...]
    mcu_pins: tuple[McuPin, ...]
    header: HeaderDocument
    netlist: Netlist

    def by_id(self, signal_id: str) -> SignalSnapshot | None:
        for snapshot in self.signals:
            if snapshot.signal_id == signal_id:
                return snapshot
        return None

    def counts(self) -> dict[str, int]:
        counts = {state.lower(): 0 for state in STATES}
        for snapshot in self.signals:
            counts[snapshot.state.lower()] += 1
        return counts

    def to_signal_states(self) -> list[dict[str, Any]]:
        return [snapshot.to_dict() for snapshot in self.signals]

    def occupied_pins(self) -> dict[str, str]:
        """当前网表占用表：``GPIOx -> 网络名``（护栏用于判定目标脚是否已被占用）。"""
        return {pin.gpio: pin.net for pin in self.mcu_pins}


def classify(base: str | None, hw: str | None, fw: str | None) -> str:
    """纯函数形式的状态判定（供单测直接覆盖真值表）。"""
    if hw is None:
        return STATE_ORPHAN_FW
    if fw is None:
        return STATE_ORPHAN_HW
    base_eq = hw == base
    fw_eq = fw == base
    if base_eq and fw_eq:
        return STATE_ALIGNED
    if not base_eq and fw_eq:
        return STATE_HW_ONLY_CHANGED
    if base_eq and not fw_eq:
        return STATE_FW_ONLY_CHANGED
    if hw == fw:
        return STATE_BOTH_CONVERGED
    return STATE_CONFLICT_DIVERGED


def compute_states(workspace: Workspace, netlist: Netlist, header: HeaderDocument, profile: Profile) -> StateReport:
    """读取 Base / HW / FW 三元组并逐一判定状态；同时收集孤立引脚与孤立宏。"""
    mcu_pins = extract_mcu_pins(netlist, workspace.mcu_designator)
    by_net: dict[str, McuPin] = {}
    for pin in mcu_pins:  # 同一网络若误接多个 MCU 脚，取 GPIO 编号最小者（确定性）
        by_net.setdefault(pin.net, pin)
    macros = header.by_name()

    used_nets: set[str] = set()
    used_macros: set[str] = set()
    snapshots: list[SignalSnapshot] = []

    for signal in workspace.signals:
        hw_entry: Mapping[str, Any] = signal["hw"]
        fw_entry: Mapping[str, Any] = signal["fw"]
        net = str(hw_entry["net"])
        macro = str(fw_entry["macro"])
        used_nets.add(net)
        used_macros.add(macro)
        mcu = by_net.get(net)
        macro_def = macros.get(macro)
        fw_pin = f"GPIO{macro_def.value}" if macro_def is not None and macro_def.is_pin_macro else None
        snapshots.append(
            SignalSnapshot(
                signal_id=str(signal["id"]),
                state=classify(str(hw_entry["mcu_pin"]), mcu.gpio if mcu else None, fw_pin),
                base_pin=str(hw_entry["mcu_pin"]),
                hw_pin=mcu.gpio if mcu else None,
                fw_pin=fw_pin,
                hw_net=net if mcu else None,
                fw_macro=macro,
                signal=signal,
                hw_mcu_pin=mcu,
                fw_macro_def=macro_def,
            )
        )

    # 仅硬件存在：MCU 上未登记进基线的信号网络（电源/地不属于信号）
    for pin in mcu_pins:
        if pin.net in used_nets or is_power_net(profile, pin.net, workspace.power_nets):
            continue
        snapshots.append(
            SignalSnapshot(
                signal_id=f"orphan:hw:{pin.net}",
                state=STATE_ORPHAN_HW,
                base_pin=None,
                hw_pin=pin.gpio,
                fw_pin=None,
                hw_net=pin.net,
                fw_macro=None,
                signal=None,
                hw_mcu_pin=pin,
            )
        )

    # 仅固件存在：头文件里未登记进基线的 PIN_* 引脚宏
    for macro in header.pin_macros():
        if macro.name in used_macros or not macro.name.startswith("PIN_"):
            continue
        snapshots.append(
            SignalSnapshot(
                signal_id=f"orphan:fw:{macro.name}",
                state=STATE_ORPHAN_FW,
                base_pin=None,
                hw_pin=None,
                fw_pin=f"GPIO{macro.value}",
                hw_net=None,
                fw_macro=macro.name,
                signal=None,
                fw_macro_def=macro,
            )
        )

    order = {state: index for index, state in enumerate(STATES)}
    snapshots.sort(key=lambda item: (order[item.state], item.signal_id))
    return StateReport(signals=tuple(snapshots), mcu_pins=mcu_pins, header=header, netlist=netlist)
