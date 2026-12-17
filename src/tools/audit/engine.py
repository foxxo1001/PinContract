"""跨层语义审计引擎（``docs/INTERFACES.md`` §2.1；``docs/ARCHITECTURE.md`` §5.1）。

联合解析 ``.enet``、``board_pins.h``、``pin_contract.yaml`` 与约束库，输出三方状态与分级告警。
**纯只读、恒为确定性**：不含任何模型调用，自然语言解释由宿主助手基于 ``stdout`` JSON 生成。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..constraints.loader import Profile
from ..constraints.rules import (
    SEVERITY_RANK,
    PinContext,
    RuleHit,
    evaluate_target_pin,
    is_power_net,
)
from ..contract.digest import raw_digests_equal
from ..contract.errors import InvalidArgumentError
from ..contract.loader import Workspace
from ..contract.state_machine import (
    STATE_ALIGNED,
    STATE_BOTH_CONVERGED,
    STATE_CONFLICT_DIVERGED,
    STATE_FW_ONLY_CHANGED,
    STATE_HW_ONLY_CHANGED,
    STATE_ORPHAN_FW,
    STATE_ORPHAN_HW,
    SignalSnapshot,
    StateReport,
    compute_states,
)
from ..errors import IntegrityMismatchError
from ..exit_codes import AUDIT_FINDINGS_P0, OK
from ..firmware.parser import HeaderDocument
from ..netlist.model import Netlist, PinRef

FAIL_ON_LEVELS = ("P0", "P1", "P2", "none")
_FAIL_ON_RANK = {"P0": 0, "P1": 1, "P2": 2, "none": 99}

_TX_NAME_RE = re.compile(r"^(U\d+)?TX", re.IGNORECASE)
_RX_NAME_RE = re.compile(r"^(U\d+)?RX", re.IGNORECASE)
_RESISTOR_DESIGNATOR_RE = re.compile(r"^R[A-Z]?\d+$")

CATEGORY_SYNC_DRIFT = "SYNC_DRIFT"
CATEGORY_CONFLICT = "THREE_WAY_CONFLICT"
CATEGORY_ORPHAN = "ORPHAN_SIGNAL"

RECOMMENDATIONS = {
    "ESP32S3_STRAPPING_PIN": "把该信号迁出到非 Strapping 的安全空闲脚；确需使用时由人工在契约 signal.constraints 显式声明 allow_strapping: true。",
    "ESP32S3_SPI_FLASH_RESERVED": "把该信号迁出到未被 Flash 总线占用的空闲 GPIO（用 pincontract guardrail --action check_pin 查询合法备选）。",
    "ESP32S3_OCTAL_PSRAM_RESERVED": "把该信号迁出到未被 Octal PSRAM 占用的空闲 GPIO（N16R8 模组 GPIO33~37 不可用）。",
    "ESP32S3_PIN_UNAVAILABLE": "改用模组实际引出的 GPIO（ESP32-S3 不存在 GPIO22~GPIO25）。",
    "ESP32S3_INPUT_ONLY_AS_OUTPUT": "输出/双向信号改用支持 OUTPUT 的 GPIO，或由人工确认该信号应为纯输入角色。",
    "ESP32S3_ADC2_WIFI_CONFLICT": "模拟采样改接 ADC1 通道（GPIO1~GPIO10），或关闭 Wi-Fi 后再使用 ADC2。",
    "ESP32S3_USB_JTAG_CONFLICT": "确认是否需要内置 USB-Serial/JTAG 下载与调试通道；需要则迁出 GPIO19/20。",
    "ESP32S3_LOCKED_PIN": "该脚已被 locked_pins 锁定，禁止自动重映射；确需变更时由人工更新 pin_contract.yaml 并写明理由。",
    "ESP32S3_POWER_GROUND_LOCKED": "电源/地网络受保护，不能作为信号迁入或迁出。",
    "BUS_UART_TX_TX_SWAP": "按 TX→RX 交叉连接：MCU 的 TX 应接对端 RX/RXD，RX 接对端 TX/TXD。",
    "BUS_I2C_MISSING_PULLUP": "为 SDA/SCL 各补 4.7k~10k 上拉到 3V3（或在固件启用内部上拉并评估总线电容）。",
    "SYNC_DRIFT": "硬件单边变更：运行 pincontract sync 生成 board_pins.h 最小补丁，确认后 --apply --confirm；固件单边漂移：首版不自动改板，请人工核对或用 pincontract remap 把硬件迁到固件所用引脚。",
    "HW_ONLY_CHANGED": "运行 pincontract sync 生成 board_pins.h 最小补丁，确认后 --apply --confirm。",
    "FW_ONLY_CHANGED": "首版不自动改板：请人工核对固件改动，或用 pincontract remap 把硬件迁到固件所用引脚。",
    "BASELINE_STALE": "硬件与固件已一致但基线落后：运行 pincontract sync 快进 pin_contract.yaml。",
    "CONFLICT_DIVERGED": "硬件与固件对同一信号改成了不同引脚：用 pincontract sync --resolve <id>=use_hw|use_fw_remap|set_pin:GPIOx|abort 人工裁决。",
    "THREE_WAY_CONFLICT": "硬件与固件对同一信号改成了不同引脚：用 pincontract sync --resolve <id>=use_hw|use_fw_remap|set_pin:GPIOx|abort 人工裁决。",
    "ORPHAN_HW": "在 pin_contract.yaml 补登记该硬件信号（总线/角色/约束），或清理无用网络。",
    "ORPHAN_FW": "在 pin_contract.yaml 补登记该固件宏对应的信号，或清理无用宏/恢复硬件连接。",
    "ORPHAN_SIGNAL": "在 pin_contract.yaml 补登记该信号（总线/角色/约束），或清理对应的孤立网络/宏。",
}


@dataclass(frozen=True)
class AuditOutcome:
    exit_code: int
    status: str
    data: dict[str, Any]


def run_audit(
    workspace: Workspace,
    profile: Profile,
    netlist: Netlist,
    header: HeaderDocument,
    *,
    fail_on: str = "P0",
    hashes_before: Mapping[str, Any] | None = None,
    report: StateReport | None = None,
) -> AuditOutcome:
    """执行只读审计；``fail_on`` 为触发 ``Exit 2`` 的最低告警等级。"""
    if fail_on not in FAIL_ON_LEVELS:
        raise InvalidArgumentError(f"--fail-on 必须属于 {list(FAIL_ON_LEVELS)}，实际为 {fail_on!r}。", fail_on=fail_on)
    targets = workspace.integrity_targets()
    before = dict(hashes_before) if hashes_before is not None else targets.digest()
    report = report or compute_states(workspace, netlist, header, profile)

    findings = collect_findings(workspace, profile, report)
    summary = _summary(report, findings)
    exit_code = AUDIT_FINDINGS_P0 if _reaches(findings, fail_on) else OK

    after = targets.digest()
    if not raw_digests_equal(before, after):
        raise IntegrityMismatchError(
            "审计期间受保护制品的原始字节哈希发生变化（工具应为纯只读），结果不可信。"
        )
    return AuditOutcome(
        exit_code=exit_code,
        status="findings" if exit_code == AUDIT_FINDINGS_P0 else "ok",
        data={
            "baseline_ref": {
                "version": str(workspace.document["version"]),
                "confirmed_at": str(workspace.baseline["confirmed_at"]),
                "mcu_designator": workspace.mcu_designator,
                "mcu_profile": workspace.profile,
            },
            "summary": summary,
            "signal_states": report.to_signal_states(),
            "findings": findings,
            "file_hashes_before": before,
            "file_hashes_after": after,
        },
    )


def collect_findings(workspace: Workspace, profile: Profile, report: StateReport) -> list[dict[str, Any]]:
    """产出全部确定性告警：状态机漂移 + 芯片规则 + 总线拓扑（按严重度与规则优先级排序并编号）。"""
    netlist_file = workspace.relative_to_contract(workspace.netlist_path)
    header_file = workspace.relative_to_contract(workspace.firmware_header)
    locked = frozenset(workspace.locked_pins)
    order = {snapshot.signal_id: index for index, snapshot in enumerate(report.signals)}
    pending: list[tuple[tuple[int, int, int], dict[str, Any]]] = []

    def emit(severity: str, rule_id: str, priority: int, signal_id: str, body: dict[str, Any]) -> None:
        pending.append(((SEVERITY_RANK[severity], priority, order.get(signal_id, 10**6)), body))

    for snapshot in report.signals:
        signal = snapshot.signal or {}
        constraints = signal.get("constraints") or {}
        ctx = PinContext(
            mcu_pin=snapshot.hw_pin,
            net=snapshot.hw_net,
            bus=str(signal.get("bus", "GPIO")),
            role=str(signal.get("role", "BIDIR")),
            signal_id=snapshot.signal_id,
            locked_pins=locked,
            signal_locked=bool(constraints.get("locked")),
            allow_strapping=bool(constraints.get("allow_strapping")),
            adc_required=bool(constraints.get("adc_required")),
            wifi_enabled=workspace.wifi_enabled,
            power_nets=frozenset(workspace.power_nets),
        )
        hw_anchor = _hw_anchor(netlist_file, snapshot)
        fw_anchor = _fw_anchor(header_file, snapshot)

        # 1) 三方状态机告警
        for severity, rule_id, category, message in _state_findings(snapshot):
            emit(severity, rule_id, 1000, snapshot.signal_id, {
                "severity": severity,
                "category": category,
                "signal_id": snapshot.signal_id,
                "rule_id": rule_id,
                "message": message,
                "hw_anchor": hw_anchor,
                "fw_anchor": fw_anchor,
                "datasheet_ref": None,
                "recommendation": RECOMMENDATIONS.get(rule_id, ""),
            })

        # 2) 芯片规则：检查信号当前绑定的 MCU 引脚（孤立硬件引脚按通用 GPIO 保守评估）
        if snapshot.hw_pin:
            for hit in evaluate_target_pin(profile, ctx):
                emit(hit.severity, hit.rule_id, _priority(profile, hit.rule_id), snapshot.signal_id, {
                    "severity": hit.severity,
                    "category": hit.category,
                    "signal_id": snapshot.signal_id,
                    "rule_id": hit.rule_id,
                    "message": hit.message,
                    "hw_anchor": hw_anchor,
                    "fw_anchor": fw_anchor,
                    "datasheet_ref": hit.datasheet_section,
                    "recommendation": RECOMMENDATIONS.get(hit.rule_id, "按约束库规则调整引脚分配。"),
                })

        # 3) 总线拓扑（仅 audit_topology 规则；guardrail 不按该类规则拦截）
        for hit in _topology_hits(workspace, profile, report, snapshot, signal):
            emit(hit.severity, hit.rule_id, _priority(profile, hit.rule_id), snapshot.signal_id, {
                "severity": hit.severity,
                "category": hit.category,
                "signal_id": snapshot.signal_id,
                "rule_id": hit.rule_id,
                "message": hit.message,
                "hw_anchor": hw_anchor,
                "fw_anchor": fw_anchor,
                "datasheet_ref": hit.datasheet_section,
                "recommendation": RECOMMENDATIONS.get(hit.rule_id, "检查总线连接拓扑。"),
            })

    pending.sort(key=lambda item: item[0])
    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for _key, body in pending:
        dedup = (body["rule_id"], body["signal_id"])
        if dedup in seen:
            continue
        seen.add(dedup)
        findings.append({"finding_id": f"FND-{len(findings) + 1:03d}", **body})
    return findings


# ---------------------------------------------------------------------- 状态机告警
def _state_findings(snapshot: SignalSnapshot) -> list[tuple[str, str, str, str]]:
    """返回 ``(severity, rule_id, category, message)`` 列表（与 INTERFACES §2.1 枚举对齐）。"""
    state = snapshot.state
    sid = snapshot.signal_id
    if state == STATE_HW_ONLY_CHANGED:
        return [("P0", "SYNC_DRIFT", CATEGORY_SYNC_DRIFT, f"信号 {sid} 的硬件网表已从 {snapshot.base_pin} 改到 {snapshot.hw_pin}，固件仍为 {snapshot.fw_pin}（软硬错配）。")]
    if state == STATE_FW_ONLY_CHANGED:
        return [("P1", "SYNC_DRIFT", CATEGORY_SYNC_DRIFT, f"信号 {sid} 的固件宏已从 {snapshot.base_pin} 改到 {snapshot.fw_pin}，硬件网表仍为 {snapshot.hw_pin}（固件单边漂移）。")]
    if state == STATE_BOTH_CONVERGED:
        return [("P2", "BASELINE_STALE", CATEGORY_SYNC_DRIFT, f"信号 {sid} 的硬件与固件已一致为 {snapshot.hw_pin}，但基线仍记录 {snapshot.base_pin}。")]
    if state == STATE_CONFLICT_DIVERGED:
        return [("P0", "THREE_WAY_CONFLICT", CATEGORY_CONFLICT, f"信号 {sid} 存在双边异值冲突（Base={snapshot.base_pin}, HW={snapshot.hw_pin}, FW={snapshot.fw_pin}）。")]
    if state == STATE_ORPHAN_HW:
        if snapshot.from_contract:
            return [("P1", "ORPHAN_SIGNAL", CATEGORY_ORPHAN, f"信号 {sid} 在硬件上仍为 {snapshot.hw_pin}，但固件头文件中找不到宏 {snapshot.fw_macro}。")]
        return [("P1", "ORPHAN_SIGNAL", CATEGORY_ORPHAN, f"MCU 引脚 {snapshot.hw_pin} 上的网络 {snapshot.hw_net} 未登记进基线（漏定义）。")]
    if state == STATE_ORPHAN_FW:
        if snapshot.from_contract:
            return [("P1", "ORPHAN_SIGNAL", CATEGORY_ORPHAN, f"信号 {sid} 的网络已不在 MCU 任何引脚上，固件宏 {snapshot.fw_macro} 仍指向 {snapshot.fw_pin}。")]
        return [("P1", "ORPHAN_SIGNAL", CATEGORY_ORPHAN, f"固件宏 {snapshot.fw_macro}（{snapshot.fw_pin}）未登记进基线，硬件上无对应绑定。")]
    return []


# ---------------------------------------------------------------------- 总线拓扑
def _topology_hits(
    workspace: Workspace,
    profile: Profile,
    report: StateReport,
    snapshot: SignalSnapshot,
    signal: Mapping[str, Any],
) -> list[RuleHit]:
    if not snapshot.from_contract or snapshot.hw_mcu_pin is None:
        return []
    bus = str(signal.get("bus"))
    role = str(signal.get("role"))
    net = report.netlist.net_named(snapshot.hw_mcu_pin.net)
    if net is None:
        return []
    hits: list[RuleHit] = []
    for rule in profile.rules:
        if rule.get("scope_target") != "audit_topology":
            continue
        condition = rule.get("condition") or {}
        if bus not in tuple(condition.get("bus_in") or ()) or role not in tuple(condition.get("role_in") or ()):
            continue
        if rule["rule_id"] == "BUS_UART_TX_TX_SWAP" and _uart_same_name_connected(net, workspace.mcu_designator, role):
            hits.append(_hit(rule, profile, snapshot, bus))
        if rule["rule_id"] == "BUS_I2C_MISSING_PULLUP" and not _has_pullup(workspace, profile, report.netlist, net):
            hits.append(_hit(rule, profile, snapshot, bus))
    return hits


def _hit(rule: Mapping[str, Any], profile: Profile, snapshot: SignalSnapshot, bus: str) -> RuleHit:
    from ..constraints.rules import render_message

    ctx = PinContext(mcu_pin=snapshot.hw_pin, net=snapshot.hw_net, bus=bus, role="", signal_id=snapshot.signal_id)
    return RuleHit(
        rule_id=str(rule["rule_id"]),
        category=str(rule.get("category") or "BUS_TOPOLOGY"),
        severity=str(rule.get("severity") or "P1"),
        scope_target="audit_topology",
        source="mcu_constraints",
        message=render_message(str(rule.get("message_template") or ""), profile, ctx),
        guardrail_action=str(rule.get("guardrail_action") or "WARN"),
        datasheet_section=rule.get("datasheet_section"),
    )


def _uart_same_name_connected(net: Any, mcu_designator: str, role: str) -> bool:
    """MCU 的 TX 对到对端 TX/TXD（或 RX 对 RX/RXD）即错接。"""
    pattern = _TX_NAME_RE if role == "TX" else _RX_NAME_RE if role == "RX" else None
    if pattern is None:
        return False
    peers: list[PinRef] = [pin for pin in net.pins if pin.designator != mcu_designator]
    return any(pin.pin_name and pattern.match(pin.pin_name.strip()) for pin in peers)


def _has_pullup(workspace: Workspace, profile: Profile, netlist: Netlist, net: Any) -> bool:
    """I2C 网络上存在「另一端接电源/地保护网络」的两脚电阻（或排阻）即视为有上拉。"""
    for pin in net.pins:
        if pin.designator == workspace.mcu_designator or not _RESISTOR_DESIGNATOR_RE.match(pin.designator):
            continue
        others = [item for item in netlist.pins_by_designator.get(pin.designator, ()) if item.endpoint != pin.endpoint]
        if len(others) != 1:
            continue
        other_net = netlist.pin_to_net.get(others[0].endpoint)
        if other_net and is_power_net(profile, other_net, workspace.power_nets) and not re.match(r"^(A?GND|DGND|PGND|VSS)$", other_net, re.IGNORECASE):
            return True
    return False


# ---------------------------------------------------------------------- 锚点与汇总
def _hw_anchor(netlist_file: str, snapshot: SignalSnapshot) -> dict[str, Any] | None:
    if snapshot.hw_mcu_pin is None:
        return {"file": netlist_file, "mcu_pin": snapshot.hw_pin, "net": snapshot.hw_net, "endpoints": []} if snapshot.hw_pin else None
    return {
        "file": netlist_file,
        "mcu_pin": snapshot.hw_pin,
        "net": snapshot.hw_net,
        "endpoints": sorted(snapshot.hw_mcu_pin.endpoints, key=lambda item: item.encode("utf-8")),
    }


def _fw_anchor(header_file: str, snapshot: SignalSnapshot) -> dict[str, Any] | None:
    if snapshot.fw_macro is None:
        return None
    definition = snapshot.fw_macro_def
    return {
        "file": header_file,
        "macro": snapshot.fw_macro,
        "line": definition.line if definition is not None else None,
        "value": definition.value if definition is not None else None,
    }


def _summary(report: StateReport, findings: list[dict[str, Any]]) -> dict[str, int]:
    counts = report.counts()
    return {
        "total_signals": len(report.signals),
        "aligned": counts[STATE_ALIGNED.lower()],
        "hw_only_changed": counts[STATE_HW_ONLY_CHANGED.lower()],
        "fw_only_changed": counts[STATE_FW_ONLY_CHANGED.lower()],
        "both_converged": counts[STATE_BOTH_CONVERGED.lower()],
        "conflict_diverged": counts[STATE_CONFLICT_DIVERGED.lower()],
        "orphan_hw": counts[STATE_ORPHAN_HW.lower()],
        "orphan_fw": counts[STATE_ORPHAN_FW.lower()],
        "p0_count": sum(1 for item in findings if item["severity"] == "P0"),
        "p1_count": sum(1 for item in findings if item["severity"] == "P1"),
        "p2_count": sum(1 for item in findings if item["severity"] == "P2"),
    }


def _reaches(findings: list[dict[str, Any]], fail_on: str) -> bool:
    if fail_on == "none":
        return False
    threshold = _FAIL_ON_RANK[fail_on]
    return any(SEVERITY_RANK.get(item["severity"], 99) <= threshold for item in findings)


def _priority(profile: Profile, rule_id: str) -> int:
    for rule in profile.rules:
        if rule["rule_id"] == rule_id:
            return int(rule["priority"])
    return 10**6
