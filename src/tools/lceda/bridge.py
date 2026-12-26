"""``lceda-pro`` 无头桥接器实现（``docs/INTERFACES.md`` §5.2 / §5.4 / §8）。

命令序列（全部经环境变量 ``LCEDA_PRO_BIN`` 或 ``--lceda-bin`` 注入，不硬编码本机路径）：
``doctor`` → ``open --headless true`` → ``invoke --code-file ...`` → ``session close --destroy true``
→ ``session list`` 复核。会话销毁失败时回退 ``session abort`` 再复核。
"""

from __future__ import annotations

import itertools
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
        new_erc = _erc_unexpected(erc_after, erc_before, mcu, old_pin_num)
        erc_passed = not new_erc

        drc_before = _drc_items(state_before)
        drc_after = _drc_items(state_after)
        new_drc = _drc_unexpected(
            drc_after, drc_before, state_after, signal_net, mcu, old_pin_num, new_pin_num
        )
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
        wire, _endpoint_index = _pick_wire_for_pin(wires, old_xy)
        line = _wire_points(wire.get("line"))
        if len(line) < 2:
            raise EdaExecutionError("信号导线几何无效（少于 2 个端点）。", code="EDA_WIRE_GEOMETRY_INVALID")

        # target pin must not currently be touched by any wire
        for other in disc.get("wireInfo", []):
            if other.get("id") == wire.get("id"):
                continue
            if _line_touches(other.get("line"), target_xy, tolerance=1.5):
                raise EdaExecutionError(
                    f"目标引脚 {to_pin} 当前已被导线占用，通用桥接器只支持空闲目标脚。",
                    code="TARGET_PIN_OCCUPIED",
                )

        # the far endpoint is the wire endpoint that is NOT on the old pin; the new
        # orthogonal route reconnects the target pin to that endpoint.
        far_index = max(
            range(len(line)), key=lambda index: abs(line[index][0] - old_xy[0]) + abs(line[index][1] - old_xy[1])
        )
        far_xy = (float(line[far_index][0]), float(line[far_index][1]))
        if abs(far_xy[0] - target_xy[0]) < 1e-6 and abs(far_xy[1] - target_xy[1]) < 1e-6:
            raise EdaExecutionError("换脚后的导线几何退化。", code="EDA_WIRE_GEOMETRY_INVALID")

        # prefer the net label attached to the picked wire (a net may carry several labels)
        label = next(
            (
                item
                for item in disc.get("netLabels", [])
                if item.get("net") == signal_net and item.get("wireId") == wire.get("id")
            ),
            None,
        ) or next((item for item in disc.get("netLabels", []) if item.get("net") == signal_net), None)
        if label is None:
            raise EdaExecutionError(
                f"原理图中找不到网络标号 {signal_net}。", code="EDA_NET_LABEL_NOT_FOUND"
            )

        obstacles = _CollectObstacles.from_disc(
            disc,
            start=target_xy,
            end=far_xy,
            ignore_wire_id=str(wire.get("id")),
            ignore_net=signal_net,
        )
        route = _orthogonal_route(target_xy, far_xy, obstacles)
        if route is None:
            raise EdaExecutionError(
                f"无法为 {signal_net} 找到避开引脚与既有导线的正交路径（{to_pin} -> {far_xy}）。",
                code="EDA_ROUTE_NOT_FOUND",
            )
        ax, ay = _label_anchor_on_route(route)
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
            "newLine": route,
            "labelAnchor": {"x": ax, "y": ay, "rotation": label.get("rotation") or 0},
        }

    # ------------------------------------------------------------------ netlist update
    def _update_netlist_file(
        self, workspace: Workspace, export_dir: Path, export_result: Mapping[str, Any]
    ) -> None:
        files = export_result.get("files") if isinstance(export_result, Mapping) else None
        if not isinstance(files, Mapping) or not files:
            raise EdaExecutionError("导出更新后的网表失败。", code="EDA_NETLIST_EXPORT_FAILED")
        for record in files.values():
            if (
                not isinstance(record, Mapping)
                or record.get("wrote") is not True
                or record.get("existsViaApi") is not True
            ):
                raise EdaExecutionError(
                    "导出更新后的网表失败（写入或存在性校验未通过）。",
                    code="EDA_NETLIST_EXPORT_FAILED",
                )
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


def _wire_points(raw: Any) -> list[list[float]]:
    """把导线 ``line`` 规范化为 ``[[x, y], ...]``。

    ``sch_PrimitiveWire.getState_Line()`` 的类型是 ``Array<number> | Array<Array<number>>``：
    实测 4.1.128 返回扁平数组 ``[x1, y1, x2, y2, ...]``，旧版/部分路径返回嵌套点对；
    两种形态都要接受（否则扁平数组会被逐元素取 ``point[0]`` 触发 TypeError）。
    """
    if raw is None:
        return []
    items = list(raw)
    if not items:
        return []
    if isinstance(items[0], (int, float)):
        if len(items) % 2 != 0:
            raise EdaExecutionError("导线几何端点数为奇数，无法解析。", code="EDA_WIRE_GEOMETRY_INVALID")
        return [[float(items[i]), float(items[i + 1])] for i in range(0, len(items), 2)]
    points: list[list[float]] = []
    for point in items:
        if isinstance(point, Mapping):
            points.append([float(point["x"]), float(point["y"])])
        elif isinstance(point, (list, tuple)) and len(point) >= 2:
            points.append([float(point[0]), float(point[1])])
        else:
            raise EdaExecutionError("导线几何端点格式无法识别。", code="EDA_WIRE_GEOMETRY_INVALID")
    return points


def _pick_wire_for_pin(wires: list[Mapping[str, Any]], xy: tuple[float, float]) -> tuple[Mapping[str, Any], int]:
    best: tuple[float, Mapping[str, Any], int] | None = None
    for wire in wires:
        line = _wire_points(wire.get("line"))
        for index, point in enumerate(line):
            distance = abs(float(point[0]) - xy[0]) + abs(float(point[1]) - xy[1])
            if best is None or distance < best[0]:
                best = (distance, wire, index)
    if best is None:
        raise EdaExecutionError("信号导线没有可用的端点。", code="EDA_WIRE_GEOMETRY_INVALID")
    return best[1], best[2]


def _line_touches(line: Any, xy: tuple[float, float], *, tolerance: float) -> bool:
    return any(
        abs(float(point[0]) - xy[0]) <= tolerance and abs(float(point[1]) - xy[1]) <= tolerance
        for point in _wire_points(line)
    )


@dataclass
class _CollectObstacles:
    """正交布线路由的障碍集合：引脚点、其他导线段、器件外形包围盒。"""

    pins: list[tuple[float, float]]
    wire_segments: list[tuple[tuple[float, float], tuple[float, float]]]
    bboxes: list[tuple[float, float, float, float]]

    @classmethod
    def from_disc(
        cls,
        disc: Mapping[str, Any],
        *,
        start: tuple[float, float],
        end: tuple[float, float],
        ignore_wire_id: str | None = None,
        ignore_net: str | None = None,
    ) -> _CollectObstacles:
        allowed = {_round_point(start), _round_point(end)}
        pins: list[tuple[float, float]] = []
        bboxes: list[tuple[float, float, float, float]] = []
        for part in (disc.get("parts") or {}).values():
            part_pins = [
                (float(pin["x"]), float(pin["y"])) for pin in (part.get("pins") or [])
            ]
            for pin in part_pins:
                if _round_point(pin) not in allowed:
                    pins.append(pin)
            if part_pins:
                xs = [p[0] for p in part_pins]
                ys = [p[1] for p in part_pins]
                bboxes.append((min(xs), max(xs), min(ys), max(ys)))
        segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for wire in disc.get("wireInfo") or []:
            if ignore_wire_id is not None and str(wire.get("id")) == ignore_wire_id:
                continue
            if ignore_net is not None and str(wire.get("net") or "") == ignore_net:
                # 同一网络的其他导线/分段不构成电气冲突；跨接同网络不改变连通性。
                continue
            points = _wire_points(wire.get("line"))
            for a, b in itertools.pairwise(points):
                segments.append(((a[0], a[1]), (b[0], b[1])))
        return cls(pins=pins, wire_segments=segments, bboxes=bboxes)


def _round_point(point: Any) -> tuple[float, float]:
    return (round(float(point[0]), 3), round(float(point[1]), 3))


def _label_anchor_on_route(route: list[list[float]]) -> tuple[float, float]:
    """把网络标号放在新导线上：取最长线段的中点（不会落在拐角或引脚上）。"""
    best = max(
        itertools.pairwise(route),
        key=lambda pair: abs(pair[1][0] - pair[0][0]) + abs(pair[1][1] - pair[0][1]),
    )
    ax = round((best[0][0] + best[1][0]) / 2.0, 3)
    ay = round((best[0][1] + best[1][1]) / 2.0, 3)
    return ax, ay


def _orthogonal_route(
    start: tuple[float, float], end: tuple[float, float], obstacles: _CollectObstacles
) -> list[list[float]] | None:
    """求一条从 ``start`` 到 ``end``、只走水平/垂直线段且避开障碍的折线路径。

    ``sch_SourcePrimitiveWire.add``/``setState_Line`` 在 4.1.128 实测要求每一段必须水平或
    垂直（斜线返回 ``modify failed!``/``WIRE_GEOMETRY_INVALID``）。这里不做通用迷宫搜索，
    而是按「直连 → 两个 L 形拐角 → 绕过外圈走线通道」生成候选并按拐点数/长度挑选，
    逐段做引脚、既有导线与器件包围盒的碰撞检查。
    """
    start_r = [round(float(start[0]), 3), round(float(start[1]), 3)]
    end_r = [round(float(end[0]), 3), round(float(end[1]), 3)]
    xs = [p[0] for p in obstacles.pins] + [start_r[0], end_r[0]]
    ys = [p[1] for p in obstacles.pins] + [start_r[1], end_r[1]]
    for a, b in obstacles.wire_segments:
        xs.extend([a[0], b[0]])
        ys.extend([a[1], b[1]])
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    raw_candidates: list[list[list[float]]] = []
    if abs(start_r[0] - end_r[0]) < 1e-6 or abs(start_r[1] - end_r[1]) < 1e-6:
        raw_candidates.append([start_r, end_r])
    raw_candidates.append([start_r, [end_r[0], start_r[1]], end_r])
    raw_candidates.append([start_r, [start_r[0], end_r[1]], end_r])

    # 绕过外圈的「横向通道 + 两侧引出」候选：用于目标脚与被连端点分处器件两侧的情况。
    offsets = [20.0, -20.0, 45.0, -45.0, 70.0, -70.0]
    y_lanes = [min_y - 30.0, max_y + 30.0, min_y - 60.0, max_y + 60.0]
    for y_lane in y_lanes:
        for dx_start in offsets:
            x_start = start_r[0] + dx_start
            for dx_end in offsets:
                x_end = end_r[0] + dx_end
                raw_candidates.append([
                    start_r,
                    [x_start, start_r[1]],
                    [x_start, y_lane],
                    [x_end, y_lane],
                    [x_end, end_r[1]],
                    end_r,
                ])
    # 绕过外圈的「纵向通道」候选
    x_lanes = [min_x - 30.0, max_x + 30.0, min_x - 60.0, max_x + 60.0]
    for x_lane in x_lanes:
        raw_candidates.append([start_r, [x_lane, start_r[1]], [x_lane, end_r[1]], end_r])

    scored: list[tuple[int, float, list[list[float]]]] = []
    for raw in raw_candidates:
        route = _clean_route(raw)
        if route is None:
            continue
        length = sum(
            abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in itertools.pairwise(route)
        )
        scored.append((len(route), length, route))
    scored.sort(key=lambda item: (item[0], item[1]))
    for _, _, route in scored:
        if _route_is_clear(route, obstacles):
            return route
    return None


def _clean_route(raw: list[list[float]]) -> list[list[float]] | None:
    points: list[list[float]] = []
    for point in raw:
        candidate = [round(float(point[0]), 3), round(float(point[1]), 3)]
        if points and abs(points[-1][0] - candidate[0]) < 1e-6 and abs(points[-1][1] - candidate[1]) < 1e-6:
            continue
        points.append(candidate)
    if len(points) < 2:
        return None
    for a, b in itertools.pairwise(points):
        if abs(a[0] - b[0]) > 1e-6 and abs(a[1] - b[1]) > 1e-6:
            return None
    return points


def _route_is_clear(route: list[list[float]], obstacles: _CollectObstacles) -> bool:
    for a, b in itertools.pairwise(route):
        if _segment_touches_pins(a, b, obstacles.pins):
            return False
        if _segment_conflicts_wires(a, b, obstacles.wire_segments):
            return False
        if _segment_hits_bbox_interior(a, b, obstacles.bboxes):
            return False
    return True


def _segment_touches_pins(
    a: list[float], b: list[float], pins: list[tuple[float, float]], *, tolerance: float = 2.0
) -> bool:
    horizontal = abs(a[1] - b[1]) < 1e-6
    low_x, high_x = min(a[0], b[0]), max(a[0], b[0])
    low_y, high_y = min(a[1], b[1]), max(a[1], b[1])
    for px, py in pins:
        if horizontal:
            if abs(py - a[1]) <= tolerance and low_x - tolerance <= px <= high_x + tolerance:
                return True
        elif abs(px - a[0]) <= tolerance and low_y - tolerance <= py <= high_y + tolerance:
            return True
    return False


def _segment_conflicts_wires(
    a: list[float],
    b: list[float],
    segments: list[tuple[tuple[float, float], tuple[float, float]]],
    *,
    tolerance: float = 2.0,
) -> bool:
    for c, d in segments:
        if _two_segments_conflict(a, b, c, d, tolerance=tolerance):
            return True
    return False


def _two_segments_conflict(
    a: list[float] | tuple[float, float],
    b: list[float] | tuple[float, float],
    c: tuple[float, float] | list[float],
    d: tuple[float, float] | list[float],
    *,
    tolerance: float = 2.0,
) -> bool:
    a_h = abs(a[1] - b[1]) < 1e-6
    c_h = abs(c[1] - d[1]) < 1e-6
    if a_h and c_h:
        if abs(a[1] - c[1]) > tolerance:
            return False
        return min(max(a[0], b[0]), max(c[0], d[0])) + tolerance >= max(min(a[0], b[0]), min(c[0], d[0]))
    if (not a_h) and (not c_h):
        if abs(a[0] - c[0]) > tolerance:
            return False
        return min(max(a[1], b[1]), max(c[1], d[1])) + tolerance >= max(min(a[1], b[1]), min(c[1], d[1]))
    if a_h and not c_h:
        return (
            min(a[0], b[0]) - tolerance <= c[0] <= max(a[0], b[0]) + tolerance
            and min(c[1], d[1]) - tolerance <= a[1] <= max(c[1], d[1]) + tolerance
        )
    return (
        min(c[0], d[0]) - tolerance <= a[0] <= max(c[0], d[0]) + tolerance
        and min(a[1], b[1]) - tolerance <= c[1] <= max(a[1], b[1]) + tolerance
    )


def _segment_hits_bbox_interior(
    a: list[float],
    b: list[float],
    bboxes: list[tuple[float, float, float, float]],
    *,
    inset: float = 1.0,
) -> bool:
    horizontal = abs(a[1] - b[1]) < 1e-6
    low_x, high_x = min(a[0], b[0]), max(a[0], b[0])
    low_y, high_y = min(a[1], b[1]), max(a[1], b[1])
    for min_x, max_x, min_y, max_y in bboxes:
        if max_x - min_x <= 2 * inset or max_y - min_y <= 2 * inset:
            continue  # 退化包围盒（如电阻两脚共线）只按引脚点避让
        if (
            horizontal
            and min_y + inset < a[1] < max_y - inset
            and min(high_x, max_x - inset) - max(low_x, min_x + inset) > 1e-6
        ):
            return True
        if (
            not horizontal
            and min_x + inset < a[0] < max_x - inset
            and min(high_y, max_y - inset) - max(low_y, min_y + inset) > 1e-6
        ):
            return True
    return False


def _nets_from_protel2(text: str) -> dict[str, set[str]]:
    """解析 Protel2 文本网表：只采集 ``( net ... )`` 网络段的 ``designator-pin`` 端点。

    Protel2 文件先有一段 ``[ DESIGNATOR ... ]`` 元件清单，随后才是若干 ``( net ... )``
    网络段；`[` / `]` 必须作为边界忽略，否则元件清单会被误当成第一个“网络”，
    导致真正的第一个网络（如 GND）整段丢失。
    """
    nets: dict[str, set[str]] = {}
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line in ("(", ")", "[", "]"):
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


def _erc_unexpected(
    after: list[Any], before: list[Any], mcu_designator: str, old_pin_number: str
) -> list[Any]:
    """比较重开前后的 ERC，并剔除换脚必然产生的「旧脚变悬空」告警。

    ``sch_Drc.check`` 把 ``CHECKFLOATPIN`` 合并成一条含多个 ``primitives`` 的组告警：
    换脚前悬空的引脚集合包含新脚、换脚后改为包含旧脚。直接按组对象做差会把整组当成
    新增告警（误判失败），所以按原子引脚展开比较，只把「旧脚因脱网变为悬空」视为预期，
    其余任何新增（例如工具链写入造成的异常）仍计为非预期。
    """
    def flatten(items: list[Any]) -> dict[str, dict[str, Any]]:
        atoms: dict[str, dict[str, Any]] = {}
        for warning in items:
            if not isinstance(warning, Mapping):
                atoms[json.dumps(warning, sort_keys=True, ensure_ascii=False, default=str)] = {
                    "item": warning
                }
                continue
            primitives = warning.get("primitives")
            if isinstance(primitives, list) and primitives:
                for primitive in primitives:
                    if not isinstance(primitive, Mapping):
                        continue
                    atom = {
                        "rule": warning.get("rule"),
                        "type": warning.get("type"),
                        "primitiveId": primitive.get("primitiveId"),
                        "sheet": primitive.get("sheet"),
                        "designator": primitive.get("designator"),
                        "name": primitive.get("name"),
                    }
                    key = json.dumps(atom, sort_keys=True, ensure_ascii=False, default=str)
                    atoms[key] = atom
            else:
                key = json.dumps(warning, sort_keys=True, ensure_ascii=False, default=str)
                atoms[key] = dict(warning) if isinstance(warning, Mapping) else {"item": warning}
        return atoms

    before_atoms = flatten(before)
    unexpected: list[Any] = []
    for key, atom in flatten(after).items():
        if key in before_atoms:
            continue
        expected_old_pin_float = (
            atom.get("rule") == "CHECKFLOATPIN"
            and atom.get("designator") == mcu_designator
            and str(atom.get("name")) == str(old_pin_number)
        )
        if not expected_old_pin_float:
            unexpected.append(atom)
    return unexpected


def _pcb_primitive_index(state: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """把重开后的 PCB primitiveId 映射回焊盘/走线及其网络，供 DRC 增量归因。"""
    pcb = state.get("pcbState") or {}
    index: dict[str, dict[str, Any]] = {}
    for pad in pcb.get("pads") or []:
        pid = pad.get("primitiveId")
        if pid:
            index[str(pid)] = {
                "kind": "pad",
                "designator": pad.get("designator"),
                "pad": pad.get("pad"),
                "net": pad.get("net") or "",
            }
    for line in pcb.get("lines") or []:
        pid = line.get("primitiveId")
        if pid:
            index[str(pid)] = {"kind": "line", "net": line.get("net") or ""}
    return index


def _drc_unexpected(
    after: list[Any],
    before: list[Any],
    state_after: Mapping[str, Any],
    signal_net: str,
    mcu_designator: str,
    old_pin_number: str,
    new_pin_number: str,
) -> list[Any]:
    """比较重开前后的 DRC；将换脚必然产生的未布线/残线类增量归为预期。

    对应 TEST_PLAN §1.1 口径：只接受 ``No Connection`` 与 ``Safe Spacing`` 两类
    换脚未布线的预期错误类型，且其对象能经 ``primitiveId`` 解回信号网络、新脚焊盘
    或旧脚焊盘（旧脚已脱网）。``Short`` / ``Clearance`` 等真实电气冲突即使挂在同一
    网络上也不得被吞掉，一律计为非预期。
    """
    def key(item: Any) -> str:
        return json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)

    before_keys = {key(item) for item in before}
    index = _pcb_primitive_index(state_after)
    unexpected: list[Any] = []
    for item in after:
        if key(item) in before_keys:
            continue
        expected = False
        if isinstance(item, Mapping):
            error_type = str(item.get("errorType") or "")
            expected_kind = error_type in ("No Connection", "Safe Spacing")
            for name in ("obj1", "obj2"):
                if not expected_kind:
                    break
                obj = item.get(name)
                if not obj:
                    continue
                resolved = index.get(str(obj))
                if resolved is None:
                    continue
                if resolved.get("net") == signal_net:
                    expected = True
                if (
                    resolved.get("kind") == "pad"
                    and resolved.get("designator") == mcu_designator
                    and str(resolved.get("pad")) in {str(old_pin_number), str(new_pin_number)}
                ):
                    expected = True
        if not expected:
            unexpected.append(item)
    return unexpected
