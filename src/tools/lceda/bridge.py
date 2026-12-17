"""``lceda-pro`` 无头桥接器实现（``docs/INTERFACES.md`` §5.2 / §5.4 / §8）。

命令序列（全部经环境变量 ``LCEDA_PRO_BIN`` 或 ``--lceda-bin`` 注入，不硬编码本机路径）：
``doctor`` → ``open --headless true`` → ``invoke --code-file ...`` → ``session close --destroy true``
→ ``session list`` 复核。会话销毁失败时回退 ``session abort`` 再复核。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ..contract.loader import Workspace
from ..errors import EdaBridgeUnavailableError
from ..netlist.model import NetlistFormat
from ..netlist.parser import detect_format, read_text

JS_DIR = Path(__file__).resolve().parent / "js"
MIN_BRIDGE_VERSION = (4, 1, 126)
DEFAULT_TIMEOUT_SECONDS = 900


class EdaExecutionError(RuntimeError):
    """EDA 执行/校验阶段失败（由上层回滚并如实上报 Exit 6/7）。"""

    def __init__(self, message: str, *, code: str = "EDA_EXECUTION_FAILED", details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = dict(details or {})


class EdaExecutor(Protocol):
    """换脚执行器协议（生产实现为 :class:`LcedaProExecutor`，测试可注入 Fake）。"""

    def preflight(self) -> dict[str, Any]: ...

    def execute(
        self,
        workspace: Workspace,
        plan: Mapping[str, Any],
        *,
        headless: bool,
        report_dir: Path | None = None,
    ) -> dict[str, Any]: ...

    def ensure_sessions_destroyed(self) -> bool: ...


@dataclass
class LcedaProExecutor:
    """基于 ``lceda-pro`` CLI 与无头会话的生产执行器。"""

    lceda_bin: str | None = None
    env: Mapping[str, str] | None = None
    timeout: float = DEFAULT_TIMEOUT_SECONDS
    sessions: list[str] = field(default_factory=list)
    _bin: str | None = None
    _version: str | None = None
    _preflight: dict[str, Any] | None = None

    # ------------------------------------------------------------------ preflight
    def resolve_binary(self) -> str:
        if self._bin:
            return self._bin
        environment = os.environ if self.env is None else self.env
        candidate = self.lceda_bin or environment.get("LCEDA_PRO_BIN") or shutil.which("lceda-pro")
        if not candidate or not Path(candidate).exists():
            raise EdaBridgeUnavailableError(
                "未找到 lceda-pro 可执行文件：请通过 --lceda-bin 或环境变量 LCEDA_PRO_BIN 指定。"
            )
        self._bin = str(candidate)
        return self._bin

    def preflight(self) -> dict[str, Any]:
        if self._preflight is not None:
            return self._preflight
        binary = self.resolve_binary()
        payload = self._cli(["doctor"], expect_ok=False, timeout=120)
        value = payload.get("value") if isinstance(payload.get("value"), dict) else {}
        if payload.get("ok") is not True or not value.get("connected"):
            raise EdaBridgeUnavailableError(
                "lceda-pro 桥接服务不可达（doctor connected=false）。", doctor=value
            )
        version = str(value.get("bridgeVersion") or value.get("version") or "")
        self._version = version or None
        parsed = _version_tuple(version)
        if parsed is not None and parsed < MIN_BRIDGE_VERSION:
            raise EdaBridgeUnavailableError(
                f"lceda-pro 版本过低：{version}（要求 >= 4.1.126）。", version=version
            )
        result = {"executable": binary, "version": version, "doctor": value}
        self._preflight = result
        return result

    # ------------------------------------------------------------------ execute
    def execute(
        self,
        workspace: Workspace,
        plan: Mapping[str, Any],
        *,
        headless: bool,
        report_dir: Path | None = None,
    ) -> dict[str, Any]:
        self.sessions = []
        preflight = self.preflight()
        report_dir = Path(report_dir) if report_dir is not None else None
        if report_dir is not None:
            report_dir.mkdir(parents=True, exist_ok=True)
        session_ids: list[str] = []
        steps: list[dict[str, Any]] = []
        export_dir: Path | None = None

        # 1) baseline session: discover geometry + read native checks
        baseline_sid = self._open(workspace, headless)
        session_ids.append(baseline_sid)
        try:
            disc = self._invoke(baseline_sid, "discover.js", None)
            state_before = self._invoke(baseline_sid, "read_state.js", None)
            steps.append({"step": "baseline_read", "session": baseline_sid, "ok": True})
        finally:
            self._close(baseline_sid, "baseline")

        # 2) compute re-pin geometry (idle target pin only)
        repin_args = self._build_repin_args(workspace, plan, disc)

        # 3) write session: re-pin -> PCB sync -> export updated netlist
        write_sid = self._open(workspace, headless)
        session_ids.append(write_sid)
        try:
            repin_result = self._invoke(write_sid, "repin_simple.js", repin_args)
            steps.append({"step": "repin_schematic", "session": write_sid, "ok": True})
            pcb_result = self._invoke(write_sid, "pcb_sync.js", None)
            steps.append({"step": "pcb_import_changes_and_save", "session": write_sid, "ok": True})
            export_dir = Path(tempfile.mkdtemp(prefix="pincontract-enet-"))
            export_result = self._invoke(
                write_sid,
                "export_netlist.js",
                {
                    "uri": export_dir.as_posix().rstrip("/") + "/",
                    "badDir": (export_dir.parent / (export_dir.name + "-missing")).as_posix() + "/",
                },
            )
            self._update_netlist_file(workspace, export_dir, export_result)
            steps.append({"step": "export_updated_netlist", "session": write_sid, "ok": True})
        finally:
            self._close(write_sid, "write")

        # 4) reopen from disk and verify
        verify_sid = self._open(workspace, headless)
        session_ids.append(verify_sid)
        try:
            state_after = self._invoke(verify_sid, "read_state.js", None)
            steps.append({"step": "reopen_and_read", "session": verify_sid, "ok": True})
        finally:
            self._close(verify_sid, "verify")

        if export_dir is not None:
            shutil.rmtree(export_dir, ignore_errors=True)

        return self._build_execution_data(
            workspace=workspace,
            plan=plan,
            preflight=preflight,
            session_ids=session_ids,
            steps=steps,
            disc=disc,
            repin_result=repin_result,
            pcb_result=pcb_result,
            state_before=state_before,
            state_after=state_after,
            report_dir=report_dir,
        )

    # ------------------------------------------------------------------ verification data
    def _build_execution_data(
        self,
        *,
        workspace: Workspace,
        plan: Mapping[str, Any],
        preflight: Mapping[str, Any],
        session_ids: list[str],
        steps: list[dict[str, Any]],
        disc: Mapping[str, Any],
        repin_result: Mapping[str, Any],
        pcb_result: Mapping[str, Any],
        state_before: Mapping[str, Any],
        state_after: Mapping[str, Any],
        report_dir: Path | None,
    ) -> dict[str, Any]:
        signal_net = str(plan["net"])
        mcu = workspace.mcu_designator
        old_pin_num = str(_find_pin_number(disc, workspace, str(plan["from_pin"])))
        new_pin_num = str(_find_pin_number(disc, workspace, str(plan["to_pin"])))
        old_endpoint = f"{mcu}-{old_pin_num}"
        new_endpoint = f"{mcu}-{new_pin_num}"

        nets_before = _nets_from_protel2(str(state_before["sch"]["netlist"]))
        nets_after = _nets_from_protel2(str(state_after["sch"]["netlist"]))
        endpoints_before = _endpoints_for(nets_before, signal_net)
        endpoints_after = _endpoints_for(nets_after, signal_net)

        old_detached = old_endpoint in endpoints_before and old_endpoint not in endpoints_after
        new_joined = new_endpoint in endpoints_after and new_endpoint not in endpoints_before
        others_before = endpoints_before - {old_endpoint}
        others_after = endpoints_after - {new_endpoint}
        other_endpoints_unchanged = others_before == others_after
        lines_before = _lines_signature(state_before["pcbState"].get("lines"))
        lines_after = _lines_signature(state_after["pcbState"].get("lines"))
        unrelated_tracks_unchanged = lines_before == lines_after
        diff_summary = (
            f"{signal_net}: {mcu} pin {old_pin_num}({plan['from_pin']}) -> "
            f"{new_pin_num}({plan['to_pin']}); endpoints {sorted(others_before)} unchanged="
            f"{other_endpoints_unchanged}"
        )
        netlist_verification = {
            "old_pin_disconnected": bool(old_detached),
            "new_pin_connected": bool(new_joined),
            "other_endpoints_unchanged": bool(other_endpoints_unchanged),
            "unrelated_tracks_unchanged": bool(unrelated_tracks_unchanged),
            "diff_summary": diff_summary,
        }

        erc_before = _erc_items(state_before)
        erc_after = _erc_items(state_after)
        new_erc = _list_diff(erc_after, erc_before)
        erc_passed = not new_erc

        drc_before = _drc_items(state_before)
        drc_after = _drc_items(state_after)
        new_drc = _list_diff(drc_after, drc_before)
        ratlines = state_after.get("pcbState", {}).get("ratlines") or []
        expected_ratlines = []
        for item in ratlines:
            if item.get("net") != signal_net:
                continue
            expected_ratlines.append({
                "net": signal_net,
                "from": item.get("start"),
                "to": item.get("end"),
                "label": "待布线（Expected Unrouted）",
            })
        pcb_passed = not new_drc

        raw_report_path: str | None = None
        if report_dir is not None:
            report = {
                "netlist_verification": netlist_verification,
                "erc": {"before": erc_before, "after": erc_after, "new_unexpected_errors": new_erc},
                "drc": {"before": drc_before, "after": drc_after, "new_unexpected_drc": new_drc},
                "expected_unrouted_ratsnest": expected_ratlines,
            }
            target = report_dir / "eda-reopen-checks.json"
            target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            raw_report_path = target.as_posix()

        return {
            "lceda_version": str(preflight.get("version") or ""),
            "session_ids": list(session_ids),
            "steps": list(steps),
            "netlist_verification": netlist_verification,
            "erc_check": {
                "reopened": True,
                "passed": bool(erc_passed),
                "new_unexpected_errors": new_erc,
                "raw_report_path": raw_report_path,
            },
            "pcb_check": {
                "reopened": True,
                "passed": bool(pcb_passed),
                "new_unexpected_drc": new_drc,
                "expected_unrouted_ratsnest": expected_ratlines,
                "raw_report_path": raw_report_path,
            },
        }

    # ------------------------------------------------------------------ geometry
    def _build_repin_args(
        self, workspace: Workspace, plan: Mapping[str, Any], disc: Mapping[str, Any]
    ) -> dict[str, Any]:
        mcu = workspace.mcu_designator
        parts = disc.get("parts") or {}
        mcu_part = parts.get(mcu)
        if not mcu_part:
            raise EdaExecutionError(f"原理图中找不到主控元件 {mcu}。", code="EDA_MCU_NOT_FOUND")
        from_pin = str(plan["from_pin"])
        to_pin = str(plan["to_pin"])
        old_pin = _resolve_pin(mcu_part, from_pin)
        new_pin = _resolve_pin(mcu_part, to_pin)
        if old_pin is None or new_pin is None:
            raise EdaExecutionError(
                f"原理图中找不到目标引脚：from={from_pin}, to={to_pin}。", code="EDA_PIN_NOT_FOUND"
            )
        signal_net = str(plan["net"])
        wires = [w for w in disc.get("wireInfo", []) if w.get("net") == signal_net]
        if not wires:
            raise EdaExecutionError(
                f"原理图中找不到承载网络标号 {signal_net} 的导线。", code="EDA_SIGNAL_WIRE_NOT_FOUND"
            )
        old_xy = (float(old_pin["x"]), float(old_pin["y"]))
        target_xy = (float(new_pin["x"]), float(new_pin["y"]))
        wire, endpoint_index = _pick_wire_for_pin(wires, old_xy)
        line = [[float(point[0]), float(point[1])] for point in wire.get("line") or []]
        if len(line) < 2:
            raise EdaExecutionError("信号导线几何无效（少于 2 个端点）。", code="EDA_WIRE_GEOMETRY_INVALID")
        line[endpoint_index] = [target_xy[0], target_xy[1]]
        # sanity: line must not collapse
        if len({tuple(point) for point in line}) < 2:
            raise EdaExecutionError("换脚后的导线几何退化。", code="EDA_WIRE_GEOMETRY_INVALID")

        # label anchor near the target-end segment midpoint
        other_index = 1 - endpoint_index if len(line) == 2 else max(
            (i for i in range(len(line)) if i != endpoint_index),
            key=lambda i: -abs(i - endpoint_index),
        )
        ax = round((line[other_index][0] + target_xy[0]) / 2.0, 3)
        ay = round((line[other_index][1] + target_xy[1]) / 2.0, 3)
        label = next((item for item in disc.get("netLabels", []) if item.get("net") == signal_net), None)
        if label is None:
            raise EdaExecutionError(
                f"原理图中找不到网络标号 {signal_net}。", code="EDA_NET_LABEL_NOT_FOUND"
            )
        # target pin must not currently be touched by any wire
        for other in disc.get("wireInfo", []):
            if other.get("id") == wire.get("id"):
                continue
            if _line_touches(other.get("line") or [], target_xy, tolerance=1.5):
                raise EdaExecutionError(
                    f"目标引脚 {to_pin} 当前已被导线占用，通用桥接器只支持空闲目标脚。",
                    code="TARGET_PIN_OCCUPIED",
                )
        return {
            "projectId": disc["projectId"],
            "schematicName": disc["schematicName"],
            "pageName": disc["pageName"],
            "signalNet": signal_net,
            "targetComponentId": mcu_part["componentId"],
            "targetPinId": new_pin["pinId"],
            "targetPinNumber": new_pin["pinNumber"],
            "targetPinX": target_xy[0],
            "targetPinY": target_xy[1],
            "wireId": wire["id"],
            "newLine": line,
            "labelId": label["attrId"],
            "labelAnchor": {"x": ax, "y": ay, "rotation": label.get("rotation") or 0},
        }

    # ------------------------------------------------------------------ netlist update
    def _update_netlist_file(
        self, workspace: Workspace, export_dir: Path, export_result: Mapping[str, Any]
    ) -> None:
        if export_result.get("ok") is not True:
            raise EdaExecutionError("导出更新后的网表失败。", code="EDA_NETLIST_EXPORT_FAILED")
        original_format = detect_format(read_text(workspace.netlist_path))
        if original_format is NetlistFormat.JLC_EDA:
            source = export_dir / "sch-JLCEDA.enet"
        else:
            source = export_dir / "sch-PROTEL2.enet"
        if not source.is_file():
            raise EdaExecutionError(
                f"导出目录缺少 {source.name}。", code="EDA_NETLIST_EXPORT_FAILED"
            )
        workspace.netlist_path.write_bytes(source.read_bytes())

    # ------------------------------------------------------------------ CLI plumbing
    def _cli(self, args: list[str], *, expect_ok: bool = True, timeout: float | None = None) -> dict[str, Any]:
        binary = self.resolve_binary()
        environment = dict(os.environ if self.env is None else self.env)
        try:
            completed = subprocess.run(
                [binary, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout or self.timeout,
                env=environment,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise EdaBridgeUnavailableError(f"调用 lceda-pro 失败：{exc}") from exc
        payload = _parse_envelope(completed.stdout or "")
        if payload is None:
            output = (completed.stdout or "")[:800]
            raise EdaBridgeUnavailableError(
                "lceda-pro 未返回 JSON 包络。", returncode=completed.returncode, stdout=output
            )
        if expect_ok and payload.get("ok") is not True:
            raise EdaExecutionError(
                f"lceda-pro 命令失败：{json.dumps(payload.get('error'), ensure_ascii=False)}",
                code="EDA_CLI_ERROR",
                details={"args": args[:2], "error": payload.get("error")},
            )
        return payload

    def _open(self, workspace: Workspace, headless: bool) -> str:
        payload = self._cli([
            "open",
            "--path", str(workspace.eprj3_path),
            "--headless", "true" if headless else "false",
        ])
        value = payload.get("value") or {}
        sid = value.get("sessionId")
        if not sid:
            raise EdaExecutionError("lceda-pro open 未返回 sessionId。", code="EDA_SESSION_OPEN_FAILED")
        session_id = str(sid)
        self.sessions.append(session_id)
        return session_id

    def _invoke(self, session: str, js_name: str, args: Mapping[str, Any] | None) -> Any:
        js_path = JS_DIR / js_name
        if not js_path.is_file():
            raise EdaExecutionError(f"缺少桥接脚本 {js_name}。", code="EDA_SCRIPT_MISSING")
        argv = [
            "invoke",
            "--session", session,
            "--code-file", str(js_path),
            "--timeout", str(int(self.timeout * 1000)),
        ]
        if args is not None:
            argv.extend(["--args", json.dumps(args, ensure_ascii=False)])
        payload = self._cli(argv)
        return payload.get("value")

    def _session_alive(self, session_id: str) -> bool | None:
        try:
            payload = self._cli(["session", "list"], expect_ok=False, timeout=120)
        except Exception:  # noqa: BLE001
            return None
        items = payload.get("value")
        if not isinstance(items, list):
            return None
        return any(
            item.get("sessionId") == session_id and item.get("status") != "closed"
            for item in items
        )

    def _close(self, session_id: str, tag: str) -> None:
        self._cli(
            ["session", "close", "--session", session_id, "--destroy", "true"],
            expect_ok=False,
            timeout=180,
        )
        alive = self._session_alive(session_id)
        if alive is True:
            self._cli(["session", "abort", "--session", session_id], expect_ok=False, timeout=180)
            alive = self._session_alive(session_id)
        if alive is not False:
            raise EdaExecutionError(
                f"无法确认会话 {session_id} 已销毁（{tag}）。",
                code="SESSION_STILL_ACTIVE",
                details={"session_id": session_id},
            )

    # ------------------------------------------------------------------ rollback hook
    def ensure_sessions_destroyed(self) -> bool:
        """回滚前销毁并复核全部打开过的会话（``session list`` 复核）。"""
        if not self.sessions:
            return True
        for sid in list(self.sessions):
            try:
                self._cli(
                    ["session", "close", "--session", sid, "--destroy", "true"],
                    expect_ok=False,
                    timeout=180,
                )
                alive = self._session_alive(sid)
                if alive is True:
                    self._cli(["session", "abort", "--session", sid], expect_ok=False, timeout=180)
                    alive = self._session_alive(sid)
            except Exception:  # noqa: BLE001
                alive = None
            if alive is not False:
                return False
        return True


def default_executor(lceda_bin: str | None = None) -> LcedaProExecutor:
    return LcedaProExecutor(lceda_bin=lceda_bin)


# ---------------------------------------------------------------------- helpers
def _parse_envelope(stdout: str) -> dict[str, Any] | None:
    payload: dict[str, Any] | None = None
    for line in stdout.splitlines():
        text = line.strip()
        if text.startswith("{"):
            try:
                candidate = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(candidate, dict):
                payload = candidate
                break
    return payload


def _version_tuple(version: str) -> tuple[int, ...] | None:
    parts: list[int] = []
    for chunk in version.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) if parts else None


def _resolve_pin(part: Mapping[str, Any], gpio: str) -> dict[str, Any] | None:
    number = gpio.upper().replace("GPIO", "").strip()
    for pin in part.get("pins") or []:
        name = str(pin.get("pinName") or "").strip().upper()
        if name in (f"IO{number}", f"GPIO{number}", f"IO_{number}"):
            return dict(pin)
    return None


def _find_pin_number(disc: Mapping[str, Any], workspace: Workspace, gpio: str) -> str:
    part = (disc.get("parts") or {}).get(workspace.mcu_designator)
    pin = _resolve_pin(part or {}, gpio)
    if pin is None:
        raise EdaExecutionError(f"原理图中找不到 {gpio} 对应的引脚。", code="EDA_PIN_NOT_FOUND")
    return str(pin["pinNumber"])


def _pick_wire_for_pin(wires: list[Mapping[str, Any]], xy: tuple[float, float]) -> tuple[Mapping[str, Any], int]:
    best: tuple[float, Mapping[str, Any], int] | None = None
    for wire in wires:
        line = wire.get("line") or []
        for index, point in enumerate(line):
            distance = abs(float(point[0]) - xy[0]) + abs(float(point[1]) - xy[1])
            if best is None or distance < best[0]:
                best = (distance, wire, index)
    if best is None:
        raise EdaExecutionError("信号导线没有可用的端点。", code="EDA_WIRE_GEOMETRY_INVALID")
    return best[1], best[2]


def _line_touches(line: list[Any], xy: tuple[float, float], *, tolerance: float) -> bool:
    return any(
        abs(float(point[0]) - xy[0]) <= tolerance and abs(float(point[1]) - xy[1]) <= tolerance
        for point in line
        if len(point) >= 2
    )


def _nets_from_protel2(text: str) -> dict[str, set[str]]:
    nets: dict[str, set[str]] = {}
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line in ("(", ")"):
            if line == ")":
                current = None
            continue
        if current is None and " " not in line and not line.startswith("*"):
            current = line
            nets.setdefault(current, set())
            continue
        if current and " " in line:
            first = line.split()[0]
            if "-" in first:
                nets[current].add(first)
    nets.pop("DESIGNATOR", None)
    return nets


def _endpoints_for(nets: Mapping[str, set[str]], name: str) -> set[str]:
    return set(nets.get(name) or ())


def _lines_signature(lines: Any) -> list[tuple[Any, ...]]:
    return sorted(
        (
            ln.get("net", ""),
            ln.get("layer"),
            ln.get("x1"), ln.get("y1"), ln.get("x2"), ln.get("y2"),
        )
        for ln in (lines or [])
    )


def _erc_items(state: Mapping[str, Any]) -> list[Any]:
    erc = ((state.get("sch") or {}).get("erc")) or []
    if isinstance(erc, Mapping):
        erc = erc.get("items") or erc.get("violations") or []
    return list(erc) if isinstance(erc, list) else []


def _drc_items(state: Mapping[str, Any]) -> list[Any]:
    drc = ((state.get("pcbState") or {}).get("drc")) or {}
    if isinstance(drc, Mapping):
        drc = drc.get("violations") or []
    return list(drc) if isinstance(drc, list) else []


def _list_diff(after: list[Any], before: list[Any]) -> list[Any]:
    def key(item: Any) -> str:
        return json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)

    before_keys = {key(item) for item in before}
    return [item for item in after if key(item) not in before_keys]
