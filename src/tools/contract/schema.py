"""``pin_contract.yaml`` 字段级 Schema 校验（``docs/INTERFACES.md`` §3.1）。

本模块是确定性代码侧的 Schema 断言：``pincontract init`` 在落盘前必须通过它，
保证生成物与文档契约一致；后续 ``audit`` / ``sync`` 加载基线时复用同一套校验。
字段定义与 ``configs/schemas/pin_contract.schema.json``（T1.2 车道产出）保持同源口径。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .errors import ContractValidationError
from .paths import is_absolute_path

SCHEMA_VERSION = "1.0"
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
GPIO_RE = re.compile(r"^GPIO[0-9]+$")
SIGNAL_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
MACRO_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
ISO_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)

BUSES = frozenset(
    {
        "GPIO",
        "I2C0",
        "I2C1",
        "SPI2",
        "SPI3",
        "UART0",
        "UART1",
        "UART2",
        "PWM",
        "ADC",
    }
)
ROLES = frozenset(
    {
        "INPUT",
        "OUTPUT",
        "BIDIR",
        "SDA",
        "SCL",
        "TX",
        "RX",
        "MOSI",
        "MISO",
        "SCLK",
        "CS",
        "ADC_IN",
        "PWM_OUT",
    }
)
FW_STYLES = frozenset({"integer", "gpio_num_enum"})
#: 封闭键集合（与 configs/schemas/pin_contract.schema.json 的 additionalProperties: false 一致）
ROOT_KEYS = frozenset({"version", "baseline", "locked_pins", "locked_pin_reasons", "power_nets", "signals"})
BASELINE_KEYS = frozenset(
    {
        "confirmed_at", "confirmed_by", "eprj3_path", "netlist_path",
        "firmware_pin_header", "firmware_project_dir", "hashes", "mcu",
    }
)
SIGNAL_KEYS = frozenset({"id", "bus", "role", "hw", "fw", "constraints"})
CONSTRAINT_TYPES = {
    "voltage_domain": str,
    "pullup_required": bool,
    "adc_required": bool,
    "allow_strapping": bool,
    "locked": bool,
}
REQUIRED_HASH_KEYS = ("eprj3_tree_sha256", "netlist_sha256", "firmware_header_sha256")
OPTIONAL_HASH_KEYS = ("contract_content_sha256",)


def validate_contract(document: Any) -> list[str]:
    """返回全部 Schema 错误；空列表表示通过。"""
    errors: list[str] = []
    if not isinstance(document, Mapping):
        return ["<root>: 顶层必须是映射对象。"]

    _check_version(document, errors)
    _reject_unknown_keys(document, ROOT_KEYS, "<root>", errors)
    _check_baseline(document.get("baseline"), errors)
    _check_locked_pins(document, errors)
    _check_signals(document.get("signals"), errors)
    return errors


def ensure_valid_contract(document: Any) -> None:
    """校验失败即抛 :class:`ContractValidationError`。"""
    errors = validate_contract(document)
    if errors:
        raise ContractValidationError(errors)


def _check_version(document: Mapping[str, Any], errors: list[str]) -> None:
    version = document.get("version")
    if not isinstance(version, str) or version != SCHEMA_VERSION:
        errors.append(
            f"version: 必须为字符串 '{SCHEMA_VERSION}'，实际为 {version!r}。"
        )


def _check_baseline(baseline: Any, errors: list[str]) -> None:
    if not isinstance(baseline, Mapping):
        errors.append("baseline: 必填且必须为映射对象。")
        return

    _reject_unknown_keys(baseline, BASELINE_KEYS, "baseline", errors)

    confirmed_at = baseline.get("confirmed_at")
    if not isinstance(confirmed_at, str) or not ISO_TIMESTAMP_RE.match(confirmed_at):
        errors.append(
            "baseline.confirmed_at: 必须为 ISO-8601 带时区时间戳，"
            f"实际为 {confirmed_at!r}。"
        )
    if not _non_empty_str(baseline.get("confirmed_by")):
        errors.append("baseline.confirmed_by: 必填非空字符串。")

    eprj3_path = baseline.get("eprj3_path")
    if not _is_relative_str(eprj3_path):
        errors.append("baseline.eprj3_path: 必填且必须为相对 POSIX 路径。")
    elif not str(eprj3_path).endswith(".eprj3"):
        errors.append("baseline.eprj3_path: 必须指向 .eprj3 入口文件。")

    netlist_path = baseline.get("netlist_path")
    if netlist_path is not None:
        if not _is_relative_str(netlist_path):
            errors.append("baseline.netlist_path: 必须为相对 POSIX 路径或 null。")
        elif not str(netlist_path).endswith(".enet"):
            errors.append("baseline.netlist_path: 必须指向 .enet 网表文件。")

    if not _is_relative_str(baseline.get("firmware_pin_header")):
        errors.append("baseline.firmware_pin_header: 必填且必须为相对 POSIX 路径。")

    firmware_project_dir = baseline.get("firmware_project_dir")
    if firmware_project_dir is not None and not _is_relative_str(firmware_project_dir):
        errors.append("baseline.firmware_project_dir: 必须为相对 POSIX 路径或 null。")

    _check_hashes(baseline.get("hashes"), errors)
    _check_mcu(baseline.get("mcu"), errors)


def _check_hashes(hashes: Any, errors: list[str]) -> None:
    if not isinstance(hashes, Mapping):
        errors.append("baseline.hashes: 必填且必须为映射对象。")
        return
    for key in REQUIRED_HASH_KEYS:
        value = hashes.get(key)
        if not isinstance(value, str) or not HEX64_RE.match(value):
            errors.append(
                f"baseline.hashes.{key}: 必须为小写 64 位 SHA-256，实际为 {value!r}。"
            )
    for key in OPTIONAL_HASH_KEYS:
        if key not in hashes:
            continue
        value = hashes.get(key)
        if not isinstance(value, str) or not HEX64_RE.match(value):
            errors.append(
                f"baseline.hashes.{key}: 若提供必须为小写 64 位 SHA-256，实际为 {value!r}。"
            )


def _check_mcu(mcu: Any, errors: list[str]) -> None:
    if not isinstance(mcu, Mapping):
        errors.append("baseline.mcu: 必填且必须为映射对象。")
        return
    for key in ("designator", "part", "profile"):
        if not _non_empty_str(mcu.get(key)):
            errors.append(f"baseline.mcu.{key}: 必填非空字符串。")
    if "wifi_enabled" in mcu and not isinstance(mcu.get("wifi_enabled"), bool):
        errors.append("baseline.mcu.wifi_enabled: 若提供必须为布尔值。")


def _check_locked_pins(document: Mapping[str, Any], errors: list[str]) -> None:
    locked_pins = document.get("locked_pins")
    if not isinstance(locked_pins, list):
        errors.append("locked_pins: 必填且必须为数组（可为空数组）。")
        return
    for index, pin in enumerate(locked_pins):
        if not isinstance(pin, str) or not GPIO_RE.match(pin):
            errors.append(f"locked_pins[{index}]: 必须匹配 ^GPIO[0-9]+$，实际为 {pin!r}。")

    reasons = document.get("locked_pin_reasons")
    if reasons is not None:
        if not isinstance(reasons, Mapping):
            errors.append("locked_pin_reasons: 若提供必须为映射对象。")
        else:
            for key, value in reasons.items():
                if not isinstance(key, str) or not isinstance(value, str):
                    errors.append(
                        f"locked_pin_reasons[{key!r}]: 键与值都必须是字符串。"
                    )

    power_nets = document.get("power_nets")
    if power_nets is not None and (
        not isinstance(power_nets, list) or not all(isinstance(item, str) and item for item in power_nets)
    ):
        errors.append("power_nets: 若提供必须为非空字符串数组。")


def _check_signals(signals: Any, errors: list[str]) -> None:
    if not isinstance(signals, list) or not signals:
        errors.append("signals: 必填数组且至少包含 1 项。")
        return

    seen_ids: set[str] = set()
    for index, signal in enumerate(signals):
        prefix = f"signals[{index}]"
        if not isinstance(signal, Mapping):
            errors.append(f"{prefix}: 必须为映射对象。")
            continue

        signal_id = signal.get("id")
        if not isinstance(signal_id, str) or not SIGNAL_ID_RE.match(signal_id):
            errors.append(
                f"{prefix}.id: 必须匹配 ^[a-z][a-z0-9_]{{1,63}}$，实际为 {signal_id!r}。"
            )
        elif signal_id in seen_ids:
            errors.append(f"{prefix}.id: 信号 ID 重复：{signal_id!r}。")
        else:
            seen_ids.add(signal_id)

        bus = signal.get("bus")
        if bus not in BUSES:
            errors.append(f"{prefix}.bus: 必须属于 {sorted(BUSES)}，实际为 {bus!r}。")
        role = signal.get("role")
        if role not in ROLES:
            errors.append(f"{prefix}.role: 必须属于 {sorted(ROLES)}，实际为 {role!r}。")

        _check_signal_hw(signal.get("hw"), prefix, errors)
        _check_signal_fw(signal.get("fw"), prefix, errors)

        if isinstance(signal, Mapping):
            _reject_unknown_keys(signal, SIGNAL_KEYS, prefix, errors)
        _check_signal_constraints(signal.get("constraints") if isinstance(signal, Mapping) else None, prefix, errors)


def _check_signal_constraints(constraints: Any, prefix: str, errors: list[str]) -> None:
    """与 ``pin_contract.schema.json`` 的 ``signal.constraints`` 保持同一口径（封闭 5 键）。"""
    if constraints is None:
        return
    if not isinstance(constraints, Mapping):
        errors.append(f"{prefix}.constraints: 若提供必须为映射对象。")
        return
    _reject_unknown_keys(constraints, CONSTRAINT_TYPES, f"{prefix}.constraints", errors)
    for key, expected in CONSTRAINT_TYPES.items():
        if key in constraints and not isinstance(constraints[key], expected):
            kind = "布尔值" if expected is bool else "字符串"
            errors.append(f"{prefix}.constraints.{key}: 若提供必须为{kind}，实际为 {constraints[key]!r}。")


def _reject_unknown_keys(mapping: Mapping[str, Any], allowed: Mapping[str, Any] | frozenset[str], prefix: str, errors: list[str]) -> None:
    allowed_keys = set(allowed.keys() if isinstance(allowed, Mapping) else allowed)
    for key in sorted(set(mapping) - allowed_keys, key=str):
        errors.append(f"{prefix}: 不允许的未知键 {key!r}（可用键：{sorted(allowed_keys)}）。")


def _check_signal_hw(hw: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(hw, Mapping):
        errors.append(f"{prefix}.hw: 必填且必须为映射对象。")
        return
    mcu_pin = hw.get("mcu_pin")
    if not isinstance(mcu_pin, str) or not GPIO_RE.match(mcu_pin):
        errors.append(f"{prefix}.hw.mcu_pin: 必须匹配 ^GPIO[0-9]+$，实际为 {mcu_pin!r}。")
    if not _non_empty_str(hw.get("net")):
        errors.append(f"{prefix}.hw.net: 必填非空字符串。")
    endpoints = hw.get("endpoints")
    if not isinstance(endpoints, list) or not all(
        isinstance(item, str) and item for item in endpoints
    ):
        errors.append(f"{prefix}.hw.endpoints: 必填且必须为非空字符串数组。")

    pad_number = hw.get("pad_number")
    if pad_number is not None and not isinstance(pad_number, str):
        errors.append(f"{prefix}.hw.pad_number: 若提供必须为字符串或 null。")
    sheet = hw.get("sheet")
    if sheet is not None and not isinstance(sheet, str):
        errors.append(f"{prefix}.hw.sheet: 若提供必须为字符串。")


def _check_signal_fw(fw: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(fw, Mapping):
        errors.append(f"{prefix}.fw: 必填且必须为映射对象。")
        return
    if not _is_relative_str(fw.get("file")):
        errors.append(f"{prefix}.fw.file: 必填且必须为相对 POSIX 路径。")
    macro = fw.get("macro")
    if not isinstance(macro, str) or not MACRO_RE.match(macro):
        errors.append(
            f"{prefix}.fw.macro: 必须匹配 ^[A-Z][A-Z0-9_]*$，实际为 {macro!r}。"
        )
    value = fw.get("value")
    if not isinstance(value, int) or isinstance(value, bool):
        errors.append(f"{prefix}.fw.value: 必填整数，实际为 {value!r}。")
    style = fw.get("style")
    if style is not None and style not in FW_STYLES:
        errors.append(f"{prefix}.fw.style: 若提供必须属于 {sorted(FW_STYLES)}。")


def _is_relative_str(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    if is_absolute_path(value):
        return False
    return not Path(value).is_absolute()


def _non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())
