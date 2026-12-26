#!/usr/bin/env python3
"""T0.5 · 用 lceda-pro API 程序化生成真实 ESP32-S3 单页样板（T0.5 真实样板复现脚本）。

流程（全部写入经 lceda-pro 编辑器 API / CLI，绝不手写 EDA 底层坐标文件）：

1. `lceda-pro doctor` 环境预检；`lceda-pro open --headless true` 打开 bare 会话；
2. `invoke --code-file scripts/real_eda_js/build_sample.js --args ...`：
   - `dmt_Project.createProject(..., EPRJ3)` 新建 folder 工程 + `openProject` 等待默认
     Board1/Schematic1/P1/PCB1 自动生成；
   - 逐个 `sch_SourcePrimitiveComponent.add` 放置 ESP32-S3-WROOM-1-N16R8 与外设；
   - 依据 `sch_SourcePin.getGeometry` 的**实时**引脚坐标生成导线（`sch_SourcePrimitiveWire.add`）
     与网络标签（`sch_SourcePrimitiveAttribute.addNetLabel`），不硬编码任何 primitive id；
   - `sch_Document.save()` + `pcb_Document.importChanges(undefined, true)` + `pcb_Document.save()`；
3. 关闭会话并用 `session list` 复核会话已销毁；
4. 把工程目录按字节复制到仓库指定输出目录；
5. 对复制后的 `.esch2` / `.epcb2` 跑 `lceda-pro format validate --file`（如实记录 strict + lenient）；
6. `lceda-pro open --path <输出目录>/<friendly>.eprj3 --headless true` 重开验证，
   用 `scripts/real_eda_js/verify_export.js` 导出真实 JLCEDA 网表（`.enet`）并收集原生 ERC/DRC；
7. 关闭会话并复核无残留会话。

退出码：0 = 成功；非 0 = 失败（错误输出到 stderr）。输出一行 JSON 摘要到 stdout，
可用 `--report-json` 另存为小型证据文件。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
JS_DIR = Path(__file__).resolve().parent / "real_eda_js"
DEFAULT_OUTPUT = REPO_ROOT / "examples" / "esp32s3-real" / "hardware" / "esp32s3-real"
DEFAULT_NETLIST_NAME = "esp32s3-real-Schematic.enet"
LIB_UUID = "0819f05c4eef4c71ace90d822a990e87"  # JLCEDA 综合库（器件搜索返回的 libraryUuid）

# 样板电路规格：器件搜索词 + 落位坐标（仅布局栅格，非引脚坐标；引脚坐标全部由 API 实时读取）。
COMPONENTS: list[dict[str, Any]] = [
    {"designator": "U1", "name": "ESP32-S3-WROOM-1-N16R8", "x": 500, "y": 400, "rotation": 0},
    {"designator": "R8", "name": "RT0603CRD071KL", "x": 195, "y": 415, "rotation": 180},  # 1k LED 限流
    {"designator": "D1", "name": "XD-CA0603CBG0101", "x": 95, "y": 425, "rotation": 0},     # LED
    {"designator": "R5", "name": "RT0603WRA0710KL", "x": 200, "y": 335, "rotation": 0},    # I2C SDA 上拉
    {"designator": "R6", "name": "RT0603WRA0710KL", "x": 200, "y": 275, "rotation": 0},    # I2C SCL 上拉
    {"designator": "R3", "name": "RT0603WRA0710KL", "x": 200, "y": 455, "rotation": 0},    # EN 上拉
    {"designator": "R1", "name": "RT0603WRA0710KL", "x": 800, "y": 435, "rotation": 0},    # VBAT 上分压
    {"designator": "R2", "name": "RT0603WRA0710KL", "x": 800, "y": 375, "rotation": 0},    # VBAT 下分压
    {"designator": "SW1", "name": "TSS-031526-160", "x": 420, "y": 120, "rotation": 0},    # 用户按键
    {"designator": "J2", "name": "PZ254V-11-03P", "x": 700, "y": 200, "rotation": 0},      # UART 排针
    {"designator": "J3", "name": "PZ254V-11-04P", "x": 700, "y": 320, "rotation": 0},      # I2C 排针
]

# 网表拓扑（7 个健康信号 + 供电/去耦外设网络）。引脚用 (designator, pinNumber) 引用。
CONNECTIONS: list[dict[str, Any]] = [
    # status_led: GPIO4 (U1-4) -> R8 -> D1 -> GND（LED_STAT 单导线直连 U1-4 与 R8-1，便于真机换脚）
    {"type": "wire", "net": "LED_STAT", "a": ["U1", "4"], "b": ["R8", "1"]},
    {"type": "wire", "net": "LED_A", "a": ["R8", "2"], "b": ["D1", "1"]},
    {"type": "stub", "net": "GND", "pins": [["D1", "2"], ["SW1", "2"], ["J2", "1"], ["J3", "1"], ["U1", "1"], ["U1", "40"], ["U1", "41"], ["R2", "2"]]},
    {"type": "stub", "net": "3V3", "pins": [["R5", "2"], ["R6", "2"], ["U1", "2"], ["J3", "2"], ["R3", "1"]]},
    # I2C0（SDA=GPIO8 / SCL=GPIO9，R5/R6 上拉到 3V3，J3 对外）
    {"type": "stub", "net": "I2C0_SDA", "pins": [["R5", "1"], ["J3", "4"], ["U1", "12"]]},
    {"type": "stub", "net": "I2C0_SCL", "pins": [["R6", "1"], ["J3", "3"], ["U1", "17"]]},
    # UART1（TX=GPIO17 / RX=GPIO18，J2 对外排针）
    {"type": "stub", "net": "UART1_TXD", "pins": [["U1", "10"], ["J2", "2"]]},
    {"type": "stub", "net": "UART1_RXD", "pins": [["U1", "11"], ["J2", "3"]]},
    # user_button（GPIO14 -> SW1 -> GND）
    {"type": "stub", "net": "BTN_USER", "pins": [["U1", "22"], ["SW1", "1"]]},
    # adc_vbat（VBAT -> R1 -> GPIO1 -> R2 -> GND）
    {"type": "stub", "net": "VBAT", "pins": [["R1", "1"]]},
    {"type": "stub", "net": "VBAT_SENSE", "pins": [["R1", "2"], ["R2", "1"], ["U1", "39"]]},
    # EN 上拉
    {"type": "stub", "net": "EN", "pins": [["U1", "3"], ["R3", "2"]]},
]


class FlowError(RuntimeError):
    """生成流程失败。"""


# ---------------------------------------------------------------------- lceda-pro CLI
def run_cli(binary: str, args: list[str], *, timeout: float = 120.0) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FlowError(f"调用 lceda-pro 失败：{exc}") from exc
    payload: dict[str, Any] | None = None
    for line in (proc.stdout or "").splitlines():
        text = line.strip()
        if not text.startswith("{"):
            continue
        try:
            candidate = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(candidate, dict):
            payload = candidate
            break
    if payload is None:
        raise FlowError(
            "lceda-pro 未返回 JSON 包络："
            f"rc={proc.returncode} stdout={(proc.stdout or '')[:400]!r} stderr={(proc.stderr or '')[:400]!r}"
        )
    return payload


def invoke_js(
    binary: str, session: str, js_name: str, args: dict[str, Any] | None, *, timeout: float = 420.0
) -> Any:
    js_path = JS_DIR / js_name
    if not js_path.is_file():
        raise FlowError(f"缺少 JS 资产：{js_path}")
    argv = [
        "invoke",
        "--session", session,
        "--code-file", str(js_path),
        "--timeout", str(int(timeout * 1000)),
    ]
    if args is not None:
        argv += ["--args", json.dumps(args, ensure_ascii=False)]
    payload = run_cli(binary, argv, timeout=timeout + 30)
    if payload.get("ok") is not True:
        raise FlowError(f"JS {js_name} 执行失败：{json.dumps(payload.get('error'), ensure_ascii=False)}")
    return payload.get("value")


def open_bare(binary: str) -> str:
    payload = run_cli(binary, ["open", "--headless", "true"], timeout=120)
    if payload.get("ok") is not True:
        raise FlowError(f"lceda-pro open 失败：{payload}")
    value = payload.get("value") or {}
    sid = value.get("sessionId")
    if not sid:
        raise FlowError("lceda-pro open 未返回 sessionId")
    return str(sid)


def open_path(binary: str, path: Path) -> str:
    payload = run_cli(binary, ["open", "--path", str(path), "--headless", "true"], timeout=180)
    if payload.get("ok") is not True:
        raise FlowError(f"lceda-pro open --path 失败：{payload}")
    value = payload.get("value") or {}
    sid = value.get("sessionId")
    if not sid:
        raise FlowError("lceda-pro open --path 未返回 sessionId")
    return str(sid)


def session_alive(binary: str, session_id: str) -> bool | None:
    try:
        payload = run_cli(binary, ["session", "list"], timeout=60)
    except FlowError:
        return None
    items = payload.get("value")
    if not isinstance(items, list):
        return None
    return any(
        item.get("sessionId") == session_id and item.get("status") != "closed" for item in items
    )


def close_session(binary: str, session_id: str) -> None:
    """销毁会话并用 `session list` 复核；复核失败回退 `session abort`。"""
    run_cli(binary, ["session", "close", "--session", session_id, "--destroy", "true"], timeout=180)
    alive = session_alive(binary, session_id)
    if alive is True:
        run_cli(binary, ["session", "abort", "--session", session_id], timeout=180)
        alive = session_alive(binary, session_id)
    if alive is not False:
        raise FlowError(f"无法确认会话 {session_id} 已销毁（session list 复核失败）")


def validate_format(binary: str, path: Path, *, lenient: bool = False) -> dict[str, Any]:
    argv = ["format", "validate", "--file", str(path)]
    if lenient:
        argv.append("--lenient")
    payload = run_cli(binary, argv, timeout=120)
    value = payload.get("value") or {}
    summary = value.get("summary") or {}
    return {
        "ok": value.get("ok"),
        "bytes": ((value.get("input") or {}).get("bytes")),
        "records": ((value.get("input") or {}).get("records")),
        "summary": summary,
        "problems": [
            {k: p.get(k) for k in ("severity", "code", "message", "field", "fileLine")}
            for p in (value.get("problems") or [])[:10]
        ],
    }


# ---------------------------------------------------------------------- netlist helpers
def nets_from_protel2(text: str) -> dict[str, list[str]]:
    nets: dict[str, list[str]] = {}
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
            nets.setdefault(current, [])
            continue
        if current and " " in line:
            first = line.split()[0]
            if "-" in first:
                nets[current].append(first)
    nets.pop("DESIGNATOR", None)
    return {name: sorted(pins) for name, pins in nets.items()}


def wait_for_files(paths: list[Path], *, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while True:
        missing = [p for p in paths if not p.is_file()]
        if not missing:
            return
        if time.time() > deadline:
            raise FlowError(f"等待工程文件落盘超时：{[str(p) for p in missing]}")
        time.sleep(0.3)


# ---------------------------------------------------------------------- main flow
def build(args: argparse.Namespace) -> dict[str, Any]:
    binary = resolve_binary(args.lceda_bin)
    output_dir = Path(args.output_dir).resolve()
    friendly = args.friendly_name
    netlist_name = args.netlist_name
    report: dict[str, Any] = {
        "lceda_bin": binary,
        "output_dir": output_dir.as_posix(),
        "friendly_name": friendly,
        "strict_validate": {},
        "netlist": {},
        "sessions": [],
    }

    doctor = run_cli(binary, ["doctor"], timeout=60)
    value = doctor.get("value") or {}
    if doctor.get("ok") is not True or not value.get("connected"):
        raise FlowError(f"lceda-pro bridge 不可达：{doctor}")
    report["doctor"] = {
        "connected": value.get("connected"),
        "bridgeVersion": value.get("bridgeVersion"),
        "versionMatch": value.get("versionMatch"),
    }

    if output_dir.exists() and any(output_dir.iterdir()):
        if not args.force:
            raise FlowError(f"输出目录已存在且非空：{output_dir}（如需覆盖请显式传 --force）")
        shutil.rmtree(output_dir)

    components = [
        {**spec, "libraryUuid": LIB_UUID} for spec in COMPONENTS
    ]
    build_args = {
        "friendly": friendly,
        "name": args.project_name,
        "description": "PinContract real ESP32-S3 single-page sample (T0.5)",
        "components": components,
        "connections": CONNECTIONS,
    }

    # ---- phase 1: build in a fresh bare session ----------------------------
    session = open_bare(binary)
    report["sessions"].append({"phase": "build", "sessionId": session})
    try:
        result = invoke_js(binary, session, "build_sample.js", build_args, timeout=420)
    finally:
        close_session(binary, session)
    report["sessions"].append({"phase": "build_closed", "sessionId": session, "verifiedClosed": True})

    steps = {item["k"]: item["v"] for item in (result.get("log") or {}).get("steps") or []}
    projects_paths = result.get("projectsPaths") or []
    if not projects_paths:
        raise FlowError("lceda-pro 未返回 projectsPaths")
    source_dir = Path(projects_paths[0]) / result["friendly"]
    eprj3_name = f"{result['friendly']}.eprj3"
    wait_for_files([
        source_dir / eprj3_name,
        source_dir / "sch" / result["schematicName"] / f"{result['pageName']}.esch2",
    ])
    report["projectId"] = result.get("projectId")
    report["source_project"] = {
        "dir": source_dir.as_posix(),
        "eprj3": eprj3_name,
        "schematicName": result.get("schematicName"),
        "pageName": result.get("pageName"),
        "pageUuid": result.get("pageUuid"),
        "pcbUuid": result.get("pcbUuid"),
    }
    report["build"] = {
        "placed": steps.get("placed"),
        "wires": len(steps.get("wires") or []),
        "labels": len(steps.get("labels") or []),
        "schSave": steps.get("schSave"),
        "importChanges": steps.get("importChanges"),
        "pcbSave": steps.get("pcbSave"),
        "pcbComponents": steps.get("pcbComps"),
        "erc_count": len(steps.get("erc") or []) if isinstance(steps.get("erc"), list) else None,
        "drc": steps.get("drc"),
        "protel2_nets": nets_from_protel2(steps.get("netlist") or ""),
    }

    # ---- phase 2: copy to repo output -------------------------------------
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source_dir, output_dir)
    (output_dir / "exports").mkdir(exist_ok=True)
    # 生成器自动附带的库说明文档（含相对锚点，非本仓库文档）不入库样板。
    (output_dir / "eprj3-intro.md").unlink(missing_ok=True)
    # lceda-pro 新建工程落在客户端工程目录；复制完成后清理自己创建的源工程，避免留下孤儿工程。
    cleaned_up = False
    if not args.keep_source:
        shutil.rmtree(source_dir, ignore_errors=False)
        cleaned_up = True
    report["source_project"]["cleaned_up"] = cleaned_up
    report["copied_files"] = sorted(
        p.relative_to(output_dir).as_posix() for p in output_dir.rglob("*") if p.is_file()
    )

    # ---- phase 3: format validate (strict + lenient) ----------------------
    sch_file = output_dir / "sch" / result["schematicName"] / f"{result['pageName']}.esch2"
    pcb_file = output_dir / "pcb" / "PCB1.epcb2"
    eprj3_file = output_dir / eprj3_name
    report["validate_files"] = {
        "sch": sch_file.relative_to(output_dir).as_posix(),
        "pcb": pcb_file.relative_to(output_dir).as_posix(),
        "eprj3": eprj3_file.relative_to(output_dir).as_posix(),
    }
    report["strict_validate"] = {
        "sch": validate_format(binary, sch_file),
        "pcb": validate_format(binary, pcb_file),
        "pcb_lenient": validate_format(binary, pcb_file, lenient=True),
        "eprj3": validate_format(binary, eprj3_file),
    }

    # ---- phase 4: reopen from repo path, export real netlist, collect checks
    reopen = open_path(binary, eprj3_file)
    report["sessions"].append({"phase": "reopen", "sessionId": reopen})
    try:
        export_uri = (output_dir / "exports").as_posix().rstrip("/") + "/"
        verified = invoke_js(
            binary,
            reopen,
            "verify_export.js",
            {"uri": export_uri, "fileName": netlist_name},
            timeout=300,
        )
    finally:
        close_session(binary, reopen)
    report["sessions"].append({"phase": "reopen_closed", "sessionId": reopen, "verifiedClosed": True})

    netlist_file = output_dir / "exports" / netlist_name
    if not netlist_file.is_file():
        raise FlowError(f"重开后导出的网表文件不存在：{netlist_file}")
    report["reopen"] = {
        "projectId": verified.get("projectId"),
        "friendlyName": verified.get("friendlyName"),
        "edaVersion": verified.get("edaVersion"),
        "exportFile": (verified.get("schematic") or {}).get("exportFile"),
        "exportBytesOnDisk": netlist_file.stat().st_size,
        "ercCount": len((verified.get("schematic") or {}).get("erc") or []),
        "ercRules": sorted({
            str(item.get("rule")) for item in ((verified.get("schematic") or {}).get("erc") or [])
            if isinstance(item, dict)
        }),
        "pcbComponents": (verified.get("pcb") or {}).get("components"),
        "pcbDrc": (verified.get("pcb") or {}).get("drc"),
        "protel2_nets": nets_from_protel2((verified.get("schematic") or {}).get("protel2") or ""),
    }
    report["netlist"] = {
        "file": netlist_file.relative_to(output_dir).as_posix(),
        "bytes": netlist_file.stat().st_size,
    }
    return report


def resolve_binary(explicit: str | None) -> str:
    candidate = explicit or os.environ.get("LCEDA_PRO_BIN") or shutil.which("lceda-pro")
    if not candidate:
        raise FlowError(
            "未找到 lceda-pro：请通过 --lceda-bin 或环境变量 LCEDA_PRO_BIN 指定可执行文件。"
        )
    if not Path(candidate).exists() and shutil.which(candidate) is None:
        raise FlowError(f"lceda-pro 可执行文件不存在：{candidate}")
    return candidate


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lceda-bin", default=None, help="lceda-pro 可执行文件路径（默认 $LCEDA_PRO_BIN 或 PATH）")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT), help="仓库内输出工程目录")
    parser.add_argument("--friendly-name", default="esp32s3-real", help="新建工程 friendly name（= 文件夹与 .eprj3 文件名）")
    parser.add_argument("--project-name", default="esp32s3_real", help="新建工程内部 name")
    parser.add_argument("--netlist-name", default=DEFAULT_NETLIST_NAME, help="导出到 exports/ 的网表文件名")
    parser.add_argument("--report-json", default=None, help="把小型 JSON 摘要另存到指定路径")
    parser.add_argument("--force", action="store_true", help="输出目录已存在时允许覆盖（仅建议用于仓库内样板重建）")
    parser.add_argument("--keep-source", action="store_true", help="保留 lceda-pro 客户端工程目录中的刚创建的源工程（默认复制后清理）")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    try:
        report = build(args)
    except FlowError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report_json:
        target = Path(args.report_json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
