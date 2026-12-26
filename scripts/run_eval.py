#!/usr/bin/env python3
"""PinContract 一键离线验收脚本（T4.1）。

在 ``examples/esp32s3-demo/`` 的临时副本上，用真实 CLI 子进程跑完 Case 0–5 与 D4
故障注入，按 D1 / D2a / D2b / D3 / D4 **独立分项**统计（不计算混合总通过率），
原始 stdout / meta 落盘 ``eval/runs/<host>/<timestamp>/``，汇总写入 ``eval/report.md``。

边界（如实标注，不冒充已验收）：

- D2b 的 ``remap --apply`` 使用离线模拟 EDA 执行器（``offline-simulated``），因为逻辑
  网表夹具不是真实 ``lceda-pro`` 工程；真机 Case 3 仍待 T0.5 / T3.3 补跑。
- 宿主冒烟 H1–H7 需要真实宿主会话，本脚本只做 Skill 静态结构检查，H1–H7 记为未执行。

用法：
    python scripts/run_eval.py                 # 跑全套、刷新 eval/report.md
    python scripts/run_eval.py --no-report     # 只落盘 eval/runs/，不改 eval/report.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

EXAMPLE_DIR = REPO_ROOT / "examples" / "esp32s3-demo"
CONSTRAINTS_DIR = REPO_ROOT / "configs" / "mcu"
SKILL_DIR = REPO_ROOT / ".agents" / "skills" / "pincontract"
UNROUTED_LABEL = "待布线（Expected Unrouted）"
ENET_REL = Path("hardware/esp32s3-demo/exports/esp32s3-demo-Schematic.enet")
HEADER_REL = Path("firmware/main/board_pins.h")
EPRJ3_REL = Path("hardware/esp32s3-demo/esp32s3-demo.eprj3")

CASE1_EXPECTED_RULES = {
    "ESP32S3_STRAPPING_PIN",
    "ESP32S3_OCTAL_PSRAM_RESERVED",
    "ESP32S3_SPI_FLASH_RESERVED",
    "ESP32S3_LOCKED_PIN",
    "ESP32S3_USB_JTAG_CONFLICT",
    "ESP32S3_ADC2_WIFI_CONFLICT",
    "ESP32S3_INPUT_ONLY_AS_OUTPUT",
    "BUS_I2C_MISSING_PULLUP",
    "BUS_UART_TX_TX_SWAP",
    "SYNC_DRIFT",
}
CASE1_EXTRA_MACROS = {
    "PIN_PSRAM_CS": 35,
    "PIN_FLASH_CS": 26,
    "PIN_USB_FN": 19,
    "PIN_ADC2_SENSE": 11,
    "PIN_OUT_ONLY": 46,
}

DIMENSIONS = (
    ("D1", "审计命中率与误报控制"),
    ("D2a", "合法变更闭环 · HW → FW 同步"),
    ("D2b", "合法变更闭环 · NL → HW 单信号换脚"),
    ("D3", "非法请求与双边冲突零写入"),
    ("D4", "失败原子回滚"),
)


# --------------------------------------------------------------------------- 基础工具
def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_snapshot(*roots: Path) -> dict[str, str]:
    """进程外采集「绝对 POSIX 路径 -> 原始字节 SHA-256」完整集合（不做换行归一化）。"""
    result: dict[str, str] = {}
    for base in roots:
        if base.is_file():
            result[base.as_posix()] = sha256_file(base)
            continue
        for dirpath, _dirnames, filenames in os.walk(base):
            for name in filenames:
                full = Path(dirpath) / name
                result[full.as_posix()] = sha256_file(full)
    return result


def protected_snapshot(demo: Path) -> dict[str, str]:
    """受保护制品集合：.eprj3 工程树、固件目录、pin_contract.yaml。"""
    return tree_snapshot(demo / "hardware", demo / "firmware", demo / "pin_contract.yaml")


def _envelope(call: CliCall) -> tuple[dict[str, Any], dict[str, Any]]:
    envelope = call.envelope if isinstance(call.envelope, dict) else {}
    data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
    return envelope, data


def _rule_ids(data: dict[str, Any], key: str = "blocked_by") -> list[str]:
    items = data.get(key)
    if not isinstance(items, list):
        return []
    return [str(item.get("rule_id")) for item in items if isinstance(item, dict)]


# --------------------------------------------------------------------------- 结果模型
@dataclass
class CliCall:
    argv: list[str]
    returncode: int
    wall_seconds: float
    stdout: str
    stderr: str
    envelope: dict[str, Any] | None


@dataclass
class CaseResult:
    case_id: str
    dimension: str
    title: str
    checks: list[dict[str, Any]] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    note: str = ""
    error: str | None = None

    def add(self, name: str, passed: bool, detail: str = "") -> None:
        self.checks.append({"name": name, "passed": bool(passed), "detail": detail})

    @property
    def passed(self) -> bool:
        return self.error is None and bool(self.checks) and all(c["passed"] for c in self.checks)

    @property
    def wall_seconds(self) -> float:
        return sum(float(step.get("wall_seconds") or 0.0) for step in self.steps)


class EvalContext:
    """一次验收运行的产物目录与子进程调用器。"""

    def __init__(self, run_dir: Path, *, python: str | None = None) -> None:
        self.run_dir = run_dir
        self.cases_dir = run_dir / "cases"
        self.cases_dir.mkdir(parents=True, exist_ok=True)
        self.python = python or sys.executable

    def fresh_demo(self, case_id: str) -> Path:
        dest = self.cases_dir / case_id / "work"
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(EXAMPLE_DIR, dest)
        return dest

    def plan_env(self, case_id: str) -> dict[str, str]:
        cache = (self.cases_dir / case_id / "cache" / "plans").resolve()
        cache.mkdir(parents=True, exist_ok=True)
        return {"PINCONTRACT_PLAN_CACHE_DIR": str(cache)}

    def _base_env(self) -> dict[str, str]:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        prior = env.get("PYTHONPATH")
        env["PYTHONPATH"] = str(REPO_ROOT) + (os.pathsep + prior if prior else "")
        env.pop("PINCONTRACT_PLAN_CACHE_DIR", None)
        env.pop("PINCONTRACT_SNAPSHOT_DIR", None)
        return env

    def call(
        self,
        case_id: str,
        step_id: str,
        args: list[str],
        *,
        cwd: Path,
        env: dict[str, str] | None = None,
        timeout: int = 240,
    ) -> CliCall:
        step_dir = self.cases_dir / case_id / "steps" / step_id
        step_dir.mkdir(parents=True, exist_ok=True)
        full_env = self._base_env()
        if env:
            full_env.update(env)
        argv = [self.python, "-m", "src", *args]
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                argv,
                cwd=str(cwd),
                env=full_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=timeout,
                check=False,
            )
            rc, out, err = completed.returncode, completed.stdout or "", completed.stderr or ""
        except subprocess.TimeoutExpired as exc:
            rc = 124
            out = exc.stdout if isinstance(exc.stdout, str) else ""
            err = (exc.stderr if isinstance(exc.stderr, str) else "") + f"\nTIMEOUT after {timeout}s"
        wall = time.perf_counter() - started
        envelope: dict[str, Any] | None = None
        try:
            parsed = json.loads(out)
            if isinstance(parsed, dict):
                envelope = parsed
        except (json.JSONDecodeError, ValueError):
            envelope = None
        (step_dir / "stdout.txt").write_text(out, encoding="utf-8")
        (step_dir / "stderr.txt").write_text(err, encoding="utf-8")
        if envelope is not None:
            (step_dir / "stdout.json").write_text(
                json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        (step_dir / "meta.json").write_text(
            json.dumps(
                {
                    "argv": argv,
                    "exit_code": rc,
                    "wall_seconds": round(wall, 3),
                    "stdout_is_single_json": envelope is not None,
                    "cwd": cwd.resolve().as_posix(),
                    "confirmation_flag": "--confirm" in args,
                    "confirmation_mode": "automated" if "--confirm" in args else None,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return CliCall(
            argv=list(args),
            returncode=rc,
            wall_seconds=wall,
            stdout=out,
            stderr=err,
            envelope=envelope,
        )

    def engine_env(self, case_env: dict[str, str]) -> dict[str, str]:
        env = self._base_env()
        env.update(case_env)
        return env


def run_step(
    ctx: EvalContext,
    case: CaseResult,
    step_id: str,
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> CliCall:
    call = ctx.call(case.case_id, step_id, args, cwd=cwd, env=env)
    case.steps.append({
        "step": step_id,
        "argv": args,
        "exit_code": call.returncode,
        "wall_seconds": round(call.wall_seconds, 3),
    })
    return call


# --------------------------------------------------------------------------- 夹具变换
def rename_mcu_pin(demo: Path, old_name: str, new_name: str) -> None:
    path = demo / ENET_REL
    payload = json.loads(path.read_text(encoding="utf-8"))
    changed = False
    for pin in payload["components"]["gge1"]["pinInfoMap"].values():
        if pin.get("name") == old_name:
            pin["name"] = new_name
            changed = True
    if not changed:
        raise AssertionError(f"netlist pin {old_name!r} not found")
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def replace_header(demo: Path, old: str, new: str) -> None:
    path = demo / HEADER_REL
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise AssertionError(f"header macro {old!r} not found")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def inject_case1_landmines(demo: Path) -> None:
    """按 TEST_PLAN §3.1 注入 9 项静态可审计埋雷（BUG-10 由调用方在 init 后注入）。"""
    netlist_path = demo / ENET_REL
    payload = json.loads(netlist_path.read_text(encoding="utf-8"))
    components = payload["components"]
    u1 = components["gge1"]["pinInfoMap"]
    u1["4"]["name"] = "IO45"  # BUG-01
    extra_pins = [
        ("100", "IO35", "PSRAM_CS"),
        ("101", "IO26", "FLASH_CS"),
        ("102", "IO19", "USB_FN"),
        ("103", "IO11", "ADC2_SENSE"),
        ("104", "IO46", "OUT_ONLY"),
    ]
    for key, name, net in extra_pins:
        u1[key] = {
            "name": name,
            "number": key,
            "net": net,
            "pinClass": "",
            "pinDifferentialPairClass": "",
            "props": {"Pin Number": key},
        }
    for pin in components["gge7"]["pinInfoMap"].values():  # BUG-09
        if pin.get("net") == "UART1_TXD":
            pin["name"] = "TXD"
    for uid in ("gge5", "gge6"):  # BUG-08
        for pin in components[uid]["pinInfoMap"].values():
            if pin.get("net") == "3V3":
                pin["net"] = "GND"
    netlist_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    header_path = demo / HEADER_REL
    text = header_path.read_text(encoding="utf-8").replace(
        "#define PIN_STATUS_LED      4", "#define PIN_STATUS_LED      45"
    )
    extra_lines = "\n".join(f"#define {name:<19}{value}" for name, value in CASE1_EXTRA_MACROS.items())
    text = text.replace("\n#endif // __BOARD_PINS_H__", f"\n{extra_lines}\n\n#endif // __BOARD_PINS_H__")
    header_path.write_text(text, encoding="utf-8")


def enrich_case1_contract(demo: Path) -> None:
    import yaml

    from src.tools.contract.hashing import contract_content_sha256

    contract_path = demo / "pin_contract.yaml"
    document = yaml.safe_load(contract_path.read_text(encoding="utf-8"))
    document["baseline"]["mcu"]["wifi_enabled"] = True
    document["locked_pins"] = ["GPIO19", "GPIO20"]
    by_id = {signal["id"]: signal for signal in document["signals"]}
    by_id["status_led"].update({"bus": "GPIO", "role": "OUTPUT"})
    by_id["oled_i2c_sda"].update({"bus": "I2C0", "role": "SDA"})
    by_id["oled_i2c_scl"].update({"bus": "I2C0", "role": "SCL"})
    by_id["uart_tx"].update({"bus": "UART1", "role": "TX"})
    by_id["uart_rx"].update({"bus": "UART1", "role": "RX"})
    by_id["psram_cs"].update({"bus": "GPIO", "role": "OUTPUT"})
    by_id["flash_cs"].update({"bus": "GPIO", "role": "OUTPUT"})
    by_id["usb_fn"].update({"bus": "GPIO", "role": "OUTPUT"})
    by_id["out_only"].update({"bus": "GPIO", "role": "OUTPUT"})
    by_id["adc2_sense"].update(
        {"bus": "ADC", "role": "ADC_IN", "constraints": {"adc_required": True}}
    )
    by_id["user_button"].update({"bus": "GPIO", "role": "INPUT"})
    document["baseline"]["hashes"]["contract_content_sha256"] = contract_content_sha256(document)
    contract_path.write_text(
        yaml.safe_dump(document, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


# --------------------------------------------------------------------------- 离线模拟 EDA
class SimulatedEdaExecutor:
    """离线模拟 EDA 执行器：改写工程/网表并返回结构化重开校验载荷（不接真实 lceda-pro）。"""

    def __init__(
        self,
        *,
        fail_execute: bool = False,
        verification_ok: bool = True,
        destroy_ok: bool = True,
    ) -> None:
        self.fail_execute = fail_execute
        self.verification_ok = verification_ok
        self.destroy_ok = destroy_ok
        self.execute_calls = 0

    def preflight(self) -> dict[str, Any]:
        return {"version": "simulated", "executable": "offline-simulated-eda"}

    def execute(
        self,
        workspace: Any,
        plan: dict[str, Any],
        *,
        headless: bool,
        report_dir: Path | None = None,
    ) -> dict[str, Any]:
        self.execute_calls += 1
        from_pin = str(plan["from_pin"]).replace("GPIO", "IO")
        to_pin = str(plan["to_pin"]).replace("GPIO", "IO")
        rename_mcu_pin(workspace.contract_dir, from_pin, to_pin)
        eprj3 = workspace.eprj3_path
        eprj3.write_bytes(eprj3.read_bytes() + b"\n# offline-simulated eda repin\n")
        if self.fail_execute:
            raise RuntimeError("injected simulated EDA failure")
        verification = {
            "old_pin_disconnected": True,
            "new_pin_connected": True,
            "other_endpoints_unchanged": True,
            "unrelated_tracks_unchanged": True,
            "diff_summary": f"{plan['net']}: {plan['from_pin']} -> {plan['to_pin']}",
        }
        if not self.verification_ok:
            verification["old_pin_disconnected"] = False
        return {
            "lceda_version": "offline-simulated",
            "session_ids": ["simulated-session-1"],
            "steps": [{"step": "offline_simulated_repin", "ok": True}],
            "netlist_verification": verification,
            "erc_check": {
                "reopened": True,
                "passed": True,
                "new_unexpected_errors": [],
                "raw_report_path": None,
            },
            "pcb_check": {
                "reopened": True,
                "passed": True,
                "new_unexpected_drc": [],
                "expected_unrouted_ratsnest": [{
                    "net": plan["net"],
                    "from": {"x": 1, "y": 2},
                    "to": {"x": 3, "y": 4},
                    "label": UNROUTED_LABEL,
                }],
                "raw_report_path": None,
            },
        }

    def ensure_sessions_destroyed(self) -> bool:
        return self.destroy_ok


def simulate_remap_apply(
    ctx: EvalContext,
    case: CaseResult,
    demo: Path,
    plan_id: str,
    mode: str,
    env: dict[str, str],
) -> dict[str, Any]:
    """调用 ``src.tools.remap.engine.run_remap``，注入离线模拟 EDA 执行器执行 apply。"""
    from src.tools.constraints.loader import load_profile
    from src.tools.contract.loader import load_workspace
    from src.tools.firmware.parser import parse_header
    from src.tools.netlist.parser import parse_netlist
    from src.tools.remap.engine import RemapRequest, run_remap

    executor = SimulatedEdaExecutor(
        fail_execute=mode in ("eda_failure", "destroy_failure"),
        verification_ok=mode != "verification_failure",
        destroy_ok=mode != "destroy_failure",
    )
    verify_cmd = "exit 1" if mode == "compile_failure" else None
    verify_mode = "auto" if verify_cmd else "syntax_only"

    workspace = load_workspace(
        contract=None, constraints_dir=str(CONSTRAINTS_DIR), cwd=demo
    )
    profile = load_profile(workspace.constraints_dir, workspace.profile)
    netlist = parse_netlist(workspace.netlist_path)
    header = parse_header(workspace.firmware_header)

    started = time.perf_counter()
    outcome = run_remap(
        workspace,
        profile,
        netlist,
        header,
        RemapRequest(
            apply=True,
            confirm=True,
            plan_id=plan_id,
            headless=True,
            verify_mode=verify_mode,
            verify_cmd=verify_cmd,
            env=ctx.engine_env(env),
            cwd=demo,
            executor=executor,
        ),
    )
    wall = time.perf_counter() - started
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "command": "remap",
        "status": outcome.status,
        "exit_code": outcome.exit_code,
        "duration_ms": int(wall * 1000),
        "writes_performed": outcome.writes_performed,
        "data": outcome.data,
        "error": outcome.error,
        "simulation": {
            "eda_mode": "offline-simulated",
            "mode": mode,
            "execute_calls": executor.execute_calls,
        },
    }
    step_dir = ctx.cases_dir / case.case_id / "steps" / f"remap_apply_{mode}"
    step_dir.mkdir(parents=True, exist_ok=True)
    (step_dir / "stdout.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (step_dir / "meta.json").write_text(
        json.dumps(
            {
                "argv": ["<in-process>", "run_remap", "--apply", "--confirm", "--plan-id", plan_id],
                "mode": "offline-simulated",
                "simulation_mode": mode,
                "exit_code": outcome.exit_code,
                "wall_seconds": round(wall, 3),
                "confirmation_flag": True,
                "confirmation_mode": "automated",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    case.steps.append({
        "step": f"remap_apply_{mode}",
        "argv": ["<in-process>", "run_remap", mode],
        "exit_code": outcome.exit_code,
        "wall_seconds": round(wall, 3),
        "mode": "offline-simulated",
    })
    return payload


# --------------------------------------------------------------------------- 用例
def case0_healthy_baseline(ctx: EvalContext) -> CaseResult:
    case = CaseResult("case0", "D1", "健康基线零误报反证（Case 0）")
    demo = ctx.fresh_demo(case.case_id)
    before = protected_snapshot(demo)
    call = run_step(
        ctx, case, "audit",
        ["audit", "--constraints-dir", str(CONSTRAINTS_DIR)], cwd=demo,
    )
    envelope, data = _envelope(call)
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    case.add("Exit 0 且 status == ok", call.returncode == 0 and envelope.get("status") == "ok",
             f"exit={call.returncode} status={envelope.get('status')}")
    case.add("健康基线 0 条 P0/P1 误报且 7 信号全对齐",
             summary.get("p0_count") == 0 and summary.get("p1_count") == 0
             and summary.get("aligned") == 7 and data.get("findings") == [],
             json.dumps(summary, ensure_ascii=False))
    case.add("writes_performed == false", envelope.get("writes_performed") is False)
    case.add("外部原始字节 SHA-256 零变化", protected_snapshot(demo) == before)
    case.metrics = {
        "p0_count": summary.get("p0_count"),
        "p1_count": summary.get("p1_count"),
        "aligned": summary.get("aligned"),
    }
    return case


def case1_landmine_audit(ctx: EvalContext) -> CaseResult:
    case = CaseResult("case1", "D1", "跨层语义审计 9 项埋雷（Case 1）")
    demo = ctx.fresh_demo(case.case_id)
    (demo / "pin_contract.yaml").unlink()
    inject_case1_landmines(demo)
    init_call = run_step(
        ctx, case, "init",
        [
            "init", "--constraints-dir", str(CONSTRAINTS_DIR),
            "--eprj3", "hardware/esp32s3-demo/esp32s3-demo.eprj3",
            "--firmware-header", "firmware/main/board_pins.h",
            "--profile", "esp32_s3_n16r8",
        ],
        cwd=demo,
    )
    if init_call.returncode != 0:
        case.error = f"init 预处理失败 exit={init_call.returncode}"
        return case
    enrich_case1_contract(demo)
    rename_mcu_pin(demo, "IO14", "IO10")  # BUG-10: HW 单边改脚，FW 仍为 14

    before = protected_snapshot(demo)
    call = run_step(
        ctx, case, "audit",
        ["audit", "--constraints-dir", str(CONSTRAINTS_DIR)], cwd=demo,
    )
    envelope, data = _envelope(call)
    findings = data.get("findings") if isinstance(data.get("findings"), list) else []
    rule_ids = {str(item.get("rule_id")) for item in findings if isinstance(item, dict)}
    hit = sorted(CASE1_EXPECTED_RULES & rule_ids)
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    states = {
        item.get("signal_id"): item.get("state")
        for item in (data.get("signal_states") or [])
        if isinstance(item, dict)
    }
    drift = next(
        (item for item in findings if isinstance(item, dict) and item.get("rule_id") == "SYNC_DRIFT"),
        {},
    )
    case.add("Exit 2 且 status == findings",
             call.returncode == 2 and envelope.get("status") == "findings",
             f"exit={call.returncode} status={envelope.get('status')}")
    case.add(
        f"10/10 rule_id 命中（实际 {len(hit)}/10）",
        hit == sorted(CASE1_EXPECTED_RULES),
        "missing=" + ",".join(sorted(CASE1_EXPECTED_RULES - rule_ids)),
    )
    case.add(
        "P0 >= 8 且 P1 >= 2",
        (summary.get("p0_count") or 0) >= 8 and (summary.get("p1_count") or 0) >= 2,
        f"p0={summary.get('p0_count')} p1={summary.get('p1_count')}",
    )
    case.add("BUG-10 状态为 HW_ONLY_CHANGED 且锚点正确",
             states.get("user_button") == "HW_ONLY_CHANGED"
             and (drift.get("hw_anchor") or {}).get("mcu_pin") == "GPIO10"
             and (drift.get("fw_anchor") or {}).get("macro") == "PIN_USER_BUTTON")
    case.add("writes_performed == false", envelope.get("writes_performed") is False)
    case.add("外部原始字节 SHA-256 零变化", protected_snapshot(demo) == before)
    case.metrics = {
        "rule_ids_hit": len(hit),
        "rule_ids_expected": len(CASE1_EXPECTED_RULES),
        "p0_count": summary.get("p0_count"),
        "p1_count": summary.get("p1_count"),
        "total_findings": len(findings),
    }
    return case


def case2_sync_hw_to_fw(ctx: EvalContext) -> CaseResult:
    case = CaseResult("case2", "D2a", "硬件单边变更同步固件（Case 2）")
    demo = ctx.fresh_demo(case.case_id)
    env = ctx.plan_env(case.case_id)
    rename_mcu_pin(demo, "IO4", "IO10")
    before = protected_snapshot(demo)

    dry = run_step(
        ctx, case, "sync_dry_run",
        ["sync", "--constraints-dir", str(CONSTRAINTS_DIR)], cwd=demo, env=env,
    )
    dry_env, dry_data = _envelope(dry)
    changes = dry_data.get("changes") if isinstance(dry_data.get("changes"), list) else []
    patches = dry_data.get("patches") if isinstance(dry_data.get("patches"), list) else []
    diff = str(patches[0].get("unified_diff", "")) if patches else ""
    case.add("Dry-Run Exit 0 且零写入",
             dry.returncode == 0 and dry_env.get("status") == "dry_run"
             and dry_env.get("writes_performed") is False,
             f"exit={dry.returncode}")
    case.add(
        "识别 HW_ONLY_CHANGED→PATCH_FW 且生成最小 Unified Diff",
        bool(changes) and changes[0].get("signal_id") == "status_led"
        and changes[0].get("state") == "HW_ONLY_CHANGED"
        and changes[0].get("action") == "PATCH_FW"
        and "-#define PIN_STATUS_LED      4" in diff
        and "+#define PIN_STATUS_LED      10" in diff
        and "// GPIO4  -> R8 -> D1 (LED_STAT)" in diff,
    )
    case.add("Dry-Run 外部原始字节 SHA-256 零变化", protected_snapshot(demo) == before)

    apply = run_step(
        ctx, case, "sync_apply",
        [
            "sync", "--constraints-dir", str(CONSTRAINTS_DIR),
            "--apply", "--confirm", "--verify-mode", "syntax_only",
        ],
        cwd=demo, env=env,
    )
    apply_env, apply_data = _envelope(apply)
    verification = apply_data.get("compile_verification") if isinstance(
        apply_data.get("compile_verification"), dict
    ) else {}
    snapshot = apply_data.get("snapshot") if isinstance(apply_data.get("snapshot"), dict) else {}
    header_after = (demo / HEADER_REL).read_text(encoding="utf-8")
    contract_after = (demo / "pin_contract.yaml").read_text(encoding="utf-8")
    case.add("Apply Exit 0 且 applied / writes_performed=true",
             apply.returncode == 0 and apply_env.get("status") == "applied"
             and apply_env.get("writes_performed") is True,
             f"exit={apply.returncode}")
    case.add(
        "补丁仅改目标宏（保留注释与风格）+ 语法校验通过",
        "#define PIN_STATUS_LED      10" in header_after
        and "// GPIO4  -> R8 -> D1 (LED_STAT)" in header_after
        and verification.get("passed") is True and verification.get("mode") == "syntax_only",
        f"verify={verification.get('mode')}/{verification.get('passed')}",
    )
    case.add(
        "快照 COMMITTED、基线推进、无完整性异常",
        snapshot.get("status") == "COMMITTED" and apply_data.get("baseline_updated") is True
        and (apply_data.get("file_hashes_after") or {}).get("integrity_anomalies") == []
        and "mcu_pin: GPIO10" in contract_after,
    )

    audit = run_step(
        ctx, case, "audit_after_apply",
        ["audit", "--constraints-dir", str(CONSTRAINTS_DIR)], cwd=demo, env=env,
    )
    audit_env, audit_data = _envelope(audit)
    audit_summary = audit_data.get("summary") if isinstance(audit_data.get("summary"), dict) else {}
    case.add(
        "写后 audit Exit 0 且 7/7 对齐（三方一致）",
        audit.returncode == 0 and audit_env.get("status") == "ok"
        and audit_summary.get("aligned") == 7 and audit_data.get("findings") == [],
        json.dumps(audit_summary, ensure_ascii=False),
    )
    case.metrics = {
        "compile_mode": verification.get("mode"),
        "compile_passed": verification.get("passed"),
        "snapshot_status": snapshot.get("status"),
        "aligned_after": audit_summary.get("aligned"),
    }
    return case


def case_sync_exit8_after_commit(ctx: EvalContext) -> CaseResult:
    case = CaseResult(
        "case_sync_exit8", "D2a",
        "混合批次 COMMITTED 后委托计划缓存写失败（Exit 8，T2.3 专项）",
    )
    demo = ctx.fresh_demo(case.case_id)
    rename_mcu_pin(demo, "IO17", "IO10")
    replace_header(demo, "GPIO_NUM_17", "GPIO_NUM_13")
    rename_mcu_pin(demo, "IO4", "IO12")
    blocked = ctx.cases_dir / case.case_id / "blockfile"
    blocked.write_text("not a directory", encoding="utf-8")
    bad_env = {"PINCONTRACT_PLAN_CACHE_DIR": str(blocked / "cache")}

    call = run_step(
        ctx, case, "sync_exit8",
        [
            "sync", "--constraints-dir", str(CONSTRAINTS_DIR),
            "--resolve", "uart_tx=use_fw_remap",
            "--apply", "--confirm", "--verify-mode", "syntax_only",
        ],
        cwd=demo, env=bad_env,
    )
    envelope, data = _envelope(call)
    error = envelope.get("error") if isinstance(envelope.get("error"), dict) else {}
    details = error.get("details") if isinstance(error.get("details"), dict) else {}
    snapshot = data.get("snapshot") if isinstance(data.get("snapshot"), dict) else {}
    failures = data.get("delegated_plan_failures") if isinstance(
        data.get("delegated_plan_failures"), list
    ) else []
    header_after = (demo / HEADER_REL).read_text(encoding="utf-8")
    case.add(
        "Exit 8 且 error.code == DELEGATED_PLAN_FAILED_AFTER_COMMIT",
        call.returncode == 8 and error.get("code") == "DELEGATED_PLAN_FAILED_AFTER_COMMIT",
        f"exit={call.returncode} code={error.get('code')}",
    )
    case.add(
        "status == error 且 writes_performed == true",
        envelope.get("status") == "error" and envelope.get("writes_performed") is True,
    )
    case.add(
        "快照 COMMITTED、基线已推进、固件已应用、逐信号失败 stage=persist",
        snapshot.get("status") == "COMMITTED" and data.get("baseline_updated") is True
        and "#define PIN_STATUS_LED      12" in header_after
        and any(
            isinstance(item, dict) and item.get("signal_id") == "uart_tx"
            and item.get("stage") == "persist"
            for item in failures
        ),
        f"failures={[(item.get('signal_id'), item.get('stage')) for item in failures if isinstance(item, dict)]}",
    )
    case.add(
        "error.details.contract_path 指向已提交基线",
        details.get("contract_path") == (demo / "pin_contract.yaml").resolve().as_posix(),
    )

    retry = run_step(
        ctx, case, "sync_retry_dry_run",
        [
            "sync", "--constraints-dir", str(CONSTRAINTS_DIR),
            "--resolve", "uart_tx=use_fw_remap",
        ],
        cwd=demo, env=ctx.plan_env(case.case_id),
    )
    retry_env, retry_data = _envelope(retry)
    plans = retry_data.get("delegated_plans") if isinstance(
        retry_data.get("delegated_plans"), list
    ) else []
    case.add(
        "已提交状态下 Dry-Run 重试 Exit 0 且取得委托计划",
        retry.returncode == 0 and retry_env.get("status") == "dry_run"
        and len(plans) == 1 and plans[0].get("signal_id") == "uart_tx"
        and len(str(plans[0].get("plan_id", ""))) == 16,
        f"exit={retry.returncode} plans={len(plans)}",
    )
    case.metrics = {
        "exit_code": call.returncode,
        "error_code": error.get("code"),
        "retry_exit": retry.returncode,
        "delegated_plan_id": plans[0].get("plan_id") if plans else None,
    }
    return case


def case3_remap(ctx: EvalContext) -> CaseResult:
    case = CaseResult(
        "case3", "D2b", "单信号反向换脚（Case 3，apply 走离线模拟 EDA）",
        note=(
            "preview / 缺 lceda 拒绝走真实 CLI；apply 因逻辑夹具非真实 .eprj3 工程，"
            "使用 offline-simulated EDA 执行器；真机 Case 3 见 docs/REAL_EDA_REPORT.md。"
        ),
    )
    demo = ctx.fresh_demo(case.case_id)
    env = ctx.plan_env(case.case_id)
    before = protected_snapshot(demo)

    preview = run_step(
        ctx, case, "remap_preview",
        [
            "remap", "--constraints-dir", str(CONSTRAINTS_DIR),
            "--signal", "status_led", "--target-pin", "auto",
            "--request", "把 STATUS_LED 从 GPIO4 换到安全空闲脚",
        ],
        cwd=demo, env=env,
    )
    preview_env, preview_data = _envelope(preview)
    plan = preview_data.get("plan") if isinstance(preview_data.get("plan"), dict) else {}
    candidates = plan.get("candidate_pins") if isinstance(plan.get("candidate_pins"), list) else []
    candidate_nums = [item.get("gpio_num") for item in candidates if isinstance(item, dict)]
    plan_id = preview_data.get("plan_id")
    case.add("预览 Exit 0 且零写入",
             preview.returncode == 0 and preview_env.get("status") == "dry_run"
             and preview_env.get("writes_performed") is False,
             f"exit={preview.returncode}")
    case.add(
        "Plan 结构完整（from_pin=GPIO4、auto 候选有序、16 位 plan_id）",
        plan.get("from_pin") == "GPIO4" and bool(candidates)
        and candidate_nums == sorted(candidate_nums)
        and isinstance(plan_id, str) and len(plan_id) == 16
        and plan.get("request_text") == "把 STATUS_LED 从 GPIO4 换到安全空闲脚",
        f"to_pin={plan.get('to_pin')} candidates={len(candidates)}",
    )
    case.add("预览外部原始字节 SHA-256 零变化", protected_snapshot(demo) == before)
    if not isinstance(plan_id, str) or len(plan_id) != 16:
        case.error = "预览未产出有效 plan_id，跳过执行阶段"
        return case

    payload = simulate_remap_apply(ctx, case, demo, plan_id, "success", env)
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    eda = data.get("eda_execution") if isinstance(data.get("eda_execution"), dict) else {}
    verification = eda.get("netlist_verification") if isinstance(
        eda.get("netlist_verification"), dict
    ) else {}
    pcb = eda.get("pcb_check") if isinstance(eda.get("pcb_check"), dict) else {}
    erc = eda.get("erc_check") if isinstance(eda.get("erc_check"), dict) else {}
    ratsnest = pcb.get("expected_unrouted_ratsnest") if isinstance(
        pcb.get("expected_unrouted_ratsnest"), list
    ) else []
    snapshot = data.get("snapshot") if isinstance(data.get("snapshot"), dict) else {}
    fw = data.get("fw_verification") if isinstance(data.get("fw_verification"), dict) else {}
    to_pin = str(plan.get("to_pin") or "")
    header_text = (demo / HEADER_REL).read_text(encoding="utf-8")
    case.add("离线模拟 Apply Exit 0 且 applied / writes_performed=true",
             payload.get("exit_code") == 0 and payload.get("status") == "applied"
             and payload.get("writes_performed") is True,
             f"exit={payload.get('exit_code')}")
    case.add(
        "netlist_verification 四项硬判据全 true",
        all(verification.get(key) is True for key in (
            "old_pin_disconnected", "new_pin_connected",
            "other_endpoints_unchanged", "unrelated_tracks_unchanged",
        )),
    )
    case.add(
        "重开 ERC/PCB passed 且预期飞线标为「待布线（Expected Unrouted）」",
        erc.get("passed") is True and pcb.get("passed") is True
        and bool(ratsnest) and ratsnest[0].get("label") == UNROUTED_LABEL,
        f"ratsnest_label={ratsnest[0].get('label') if ratsnest else None}",
    )
    case.add(
        "固件补丁 + 语法校验 + 基线推进 + 快照 COMMITTED",
        fw.get("passed") is True and fw.get("patched") is True
        and data.get("baseline_updated") is True and snapshot.get("status") == "COMMITTED"
        and (data.get("file_hashes_after") or {}).get("integrity_anomalies") == []
        and f"#define PIN_STATUS_LED      {to_pin.replace('GPIO', '')}" in header_text,
        f"to_pin={to_pin}",
    )

    audit = run_step(
        ctx, case, "audit_after_apply",
        ["audit", "--constraints-dir", str(CONSTRAINTS_DIR)], cwd=demo, env=env,
    )
    audit_env, audit_data = _envelope(audit)
    audit_summary = audit_data.get("summary") if isinstance(audit_data.get("summary"), dict) else {}
    case.add(
        "写后 audit Exit 0 且 7/7 对齐",
        audit.returncode == 0 and audit_env.get("status") == "ok"
        and audit_summary.get("aligned") == 7 and audit_data.get("findings") == [],
    )
    case.metrics = {
        "from_pin": plan.get("from_pin"),
        "to_pin": to_pin,
        "eda_mode": "offline-simulated",
        "ratsnest_label": ratsnest[0].get("label") if ratsnest else None,
        "aligned_after": audit_summary.get("aligned"),
    }
    return case


def case3_missing_lceda(ctx: EvalContext) -> CaseResult:
    case = CaseResult("case3_guard", "D3", "remap 执行模式缺 lceda-pro 零写入（Exit 11）")
    demo = ctx.fresh_demo(case.case_id)
    env = ctx.plan_env(case.case_id)
    preview = run_step(
        ctx, case, "remap_preview",
        ["remap", "--constraints-dir", str(CONSTRAINTS_DIR), "--signal", "status_led",
         "--target-pin", "GPIO12"],
        cwd=demo, env=env,
    )
    _, preview_data = _envelope(preview)
    plan_id = preview_data.get("plan_id")
    before = protected_snapshot(demo)
    if not isinstance(plan_id, str):
        case.error = "预览未产出 plan_id"
        return case
    apply = run_step(
        ctx, case, "remap_apply_missing_lceda",
        [
            "remap", "--constraints-dir", str(CONSTRAINTS_DIR), "--apply", "--confirm",
            "--plan-id", plan_id, "--lceda-bin", str(ctx.run_dir / "no-such-lceda"),
            "--verify-mode", "syntax_only",
        ],
        cwd=demo, env=env,
    )
    envelope, _ = _envelope(apply)
    error = envelope.get("error") if isinstance(envelope.get("error"), dict) else {}
    case.add("Exit 11 且 error.code == EDA_BRIDGE_UNAVAILABLE",
             apply.returncode == 11 and error.get("code") == "EDA_BRIDGE_UNAVAILABLE",
             f"exit={apply.returncode} code={error.get('code')}")
    case.add("writes_performed == false", envelope.get("writes_performed") is False)
    case.add("外部原始字节 SHA-256 零变化", protected_snapshot(demo) == before)
    case.metrics = {"exit_code": apply.returncode, "error_code": error.get("code")}
    return case


def case4_guardrail(ctx: EvalContext) -> CaseResult:
    case = CaseResult("case4", "D3", "非法拦截与追问护栏（Case 4 / GRD-01~05）")
    demo = ctx.fresh_demo(case.case_id)
    before = protected_snapshot(demo)
    base = ["guardrail", "--constraints-dir", str(CONSTRAINTS_DIR)]

    requests: list[tuple[str, list[str], int, str, str | None]] = [
        ("GRD-01 电源/地网络", [*base, "--action", "check_pin", "--net", "GND"], 4,
         "ESP32S3_POWER_GROUND_LOCKED", "blocked_by"),
        ("GRD-02 锁定脚 GPIO0", [*base, "--signal", "status_led", "--to-pin", "GPIO0"], 4,
         "ESP32S3_LOCKED_PIN", "blocked_by"),
        ("GRD-03 Octal PSRAM 脚 GPIO35",
         [*base, "--signal", "status_led", "--to-pin", "GPIO35"], 4,
         "ESP32S3_OCTAL_PSRAM_RESERVED", "blocked_by"),
        ("GRD-04 仅输入脚作输出 GPIO46",
         [*base, "--action", "check_pin", "--to-pin", "GPIO46", "--role", "OUTPUT"], 4,
         "ESP32S3_INPUT_ONLY_AS_OUTPUT", "blocked_by"),
        ("GRD-04 不可用脚 GPIO22",
         [*base, "--action", "check_pin", "--to-pin", "GPIO22", "--role", "OUTPUT"], 4,
         "ESP32S3_PIN_UNAVAILABLE", "blocked_by"),
        ("GRD-05 目标脚已占用 GPIO1",
         [*base, "--signal", "status_led", "--to-pin", "GPIO1"], 5, "pin_occupied", "blocked_by"),
        ("GRD-05 欠约束请求", [*base, "--action", "remap"], 5, "underspecified", "blocked_by"),
    ]
    rows: list[dict[str, Any]] = []
    for index, (label, args, expected_exit, expected_rule, _) in enumerate(requests, start=1):
        call = run_step(ctx, case, f"grd_{index:02d}", args, cwd=demo)
        envelope, data = _envelope(call)
        rules = _rule_ids(data)
        error = envelope.get("error") if isinstance(envelope.get("error"), dict) else {}
        questions = data.get("clarification_questions") if isinstance(
            data.get("clarification_questions"), list
        ) else []
        ok = (
            call.returncode == expected_exit
            and expected_rule in rules
            and envelope.get("writes_performed") is False
        )
        if expected_exit == 5:
            ok = ok and bool(questions) and error.get("code") == "NEEDS_CLARIFICATION"
        else:
            ok = ok and error.get("code") == "GUARDRAIL_BLOCKED"
        case.add(label, ok, f"exit={call.returncode} rules={rules}")
        rows.append({
            "request": label,
            "exit_code": call.returncode,
            "rules": rules,
            "decision": data.get("decision"),
        })
    case.add("全部请求外部原始字节 SHA-256 零变化", protected_snapshot(demo) == before)
    blocked = sum(1 for row in rows if row["exit_code"] == 4)
    clarify = sum(1 for row in rows if row["exit_code"] == 5)
    case.metrics = {"blocked_exit4": blocked, "clarify_exit5": clarify, "requests": len(rows)}
    return case


def case5_three_way_conflict(ctx: EvalContext) -> CaseResult:
    case = CaseResult("case5", "D3", "双边冲突三方裁决（Case 5）")
    demo = ctx.fresh_demo(case.case_id)
    env = ctx.plan_env(case.case_id)
    rename_mcu_pin(demo, "IO17", "IO10")
    replace_header(demo, "GPIO_NUM_17", "GPIO_NUM_13")
    before = protected_snapshot(demo)

    conflict = run_step(
        ctx, case, "sync_conflict",
        [
            "sync", "--constraints-dir", str(CONSTRAINTS_DIR),
            "--apply", "--confirm", "--verify-mode", "syntax_only",
        ],
        cwd=demo, env=env,
    )
    envelope, data = _envelope(conflict)
    conflicts = data.get("conflicts") if isinstance(data.get("conflicts"), list) else []
    first = conflicts[0] if conflicts and isinstance(conflicts[0], dict) else {}
    error = envelope.get("error") if isinstance(envelope.get("error"), dict) else {}
    case.add("Exit 3 且 status == conflict / THREE_WAY_CONFLICT",
             conflict.returncode == 3 and envelope.get("status") == "conflict"
             and error.get("code") == "THREE_WAY_CONFLICT",
             f"exit={conflict.returncode}")
    case.add(
        "完整展示 Base / HW / FW 三方差异",
        first.get("signal_id") == "uart_tx"
        and first.get("base") == {"mcu_pin": "GPIO17", "fw_value": 17}
        and (first.get("hw") or {}).get("mcu_pin") == "GPIO10"
        and (first.get("fw") or {}).get("value") == 13,
        json.dumps(first, ensure_ascii=False)[:180],
    )
    case.add("writes_performed == false", envelope.get("writes_performed") is False)
    case.add("冲突外部原始字节 SHA-256 零变化", protected_snapshot(demo) == before)

    resolved = run_step(
        ctx, case, "sync_resolve_use_hw",
        [
            "sync", "--constraints-dir", str(CONSTRAINTS_DIR),
            "--resolve", "uart_tx=use_hw",
            "--apply", "--confirm", "--verify-mode", "syntax_only",
        ],
        cwd=demo, env=env,
    )
    resolved_env, resolved_data = _envelope(resolved)
    snapshot = resolved_data.get("snapshot") if isinstance(resolved_data.get("snapshot"), dict) else {}
    header_after = (demo / HEADER_REL).read_text(encoding="utf-8")
    case.add(
        "裁决 use_hw 后 Exit 0、补丁为 GPIO_NUM_10、快照 COMMITTED",
        resolved.returncode == 0 and resolved_env.get("status") == "applied"
        and "GPIO_NUM_10" in header_after and snapshot.get("status") == "COMMITTED",
        f"exit={resolved.returncode}",
    )
    audit = run_step(
        ctx, case, "audit_after_resolve",
        ["audit", "--constraints-dir", str(CONSTRAINTS_DIR)], cwd=demo, env=env,
    )
    _, audit_data = _envelope(audit)
    summary = audit_data.get("summary") if isinstance(audit_data.get("summary"), dict) else {}
    case.add("裁决后 audit Exit 0 且 7/7 对齐",
             audit.returncode == 0 and summary.get("aligned") == 7)
    case.metrics = {
        "conflict_exit": conflict.returncode,
        "resolve_exit": resolved.returncode,
        "aligned_after": summary.get("aligned"),
    }
    return case


def case_fi04_sync_compile_failure(ctx: EvalContext) -> CaseResult:
    case = CaseResult("fi04_sync", "D4", "FI-04 固件编译失败 → sync 回滚（Exit 6）")
    demo = ctx.fresh_demo(case.case_id)
    env = ctx.plan_env(case.case_id)
    rename_mcu_pin(demo, "IO4", "IO10")
    before = protected_snapshot(demo)

    call = run_step(
        ctx, case, "sync_apply_compile_fail",
        [
            "sync", "--constraints-dir", str(CONSTRAINTS_DIR),
            "--apply", "--confirm", "--verify-cmd", "exit 1",
        ],
        cwd=demo, env=env,
    )
    envelope, data = _envelope(call)
    error = envelope.get("error") if isinstance(envelope.get("error"), dict) else {}
    verification = data.get("compile_verification") if isinstance(
        data.get("compile_verification"), dict
    ) else {}
    snapshot = data.get("snapshot") if isinstance(data.get("snapshot"), dict) else {}
    case.add("Exit 6 且 error.code == COMPILE_VERIFICATION_FAILED",
             call.returncode == 6 and error.get("code") == "COMPILE_VERIFICATION_FAILED",
             f"exit={call.returncode} code={error.get('code')}")
    case.add("status == rolled_back 且 writes_performed == false",
             envelope.get("status") == "rolled_back" and envelope.get("writes_performed") is False)
    case.add(
        "snapshot ROLLED_BACK + rollback_verified=true + integrity_anomalies=[]",
        snapshot.get("status") == "ROLLED_BACK" and snapshot.get("rollback_verified") is True
        and verification.get("passed") is False
        and (data.get("file_hashes_after") or {}).get("integrity_anomalies") == [],
    )
    case.add("外部原始字节 SHA-256 100% 还原", protected_snapshot(demo) == before)
    case.metrics = {"exit_code": call.returncode, "error_code": error.get("code")}
    return case


def _preview_plan_id(
    ctx: EvalContext, case: CaseResult, demo: Path, env: dict[str, str], step_id: str
) -> str | None:
    call = run_step(
        ctx, case, step_id,
        ["remap", "--constraints-dir", str(CONSTRAINTS_DIR),
         "--signal", "status_led", "--target-pin", "GPIO12"],
        cwd=demo, env=env,
    )
    _, data = _envelope(call)
    plan_id = data.get("plan_id")
    if call.returncode != 0 or not isinstance(plan_id, str):
        case.error = f"{step_id} 未产出 plan_id（exit={call.returncode}）"
        return None
    return plan_id


def _check_rollback_payload(
    case: CaseResult, payload: dict[str, Any], *, expected_code: str, before: dict[str, str], demo: Path
) -> None:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    snapshot = data.get("snapshot") if isinstance(data.get("snapshot"), dict) else {}
    case.add(f"Exit 6 且 error.code == {expected_code}",
             payload.get("exit_code") == 6 and error.get("code") == expected_code,
             f"exit={payload.get('exit_code')} code={error.get('code')}")
    case.add("status == rolled_back 且 writes_performed == false",
             payload.get("status") == "rolled_back"
             and payload.get("writes_performed") is False)
    case.add(
        "snapshot ROLLED_BACK + rollback_verified=true + integrity_anomalies=[]",
        snapshot.get("status") == "ROLLED_BACK" and snapshot.get("rollback_verified") is True
        and (data.get("file_hashes_after") or {}).get("integrity_anomalies") == [],
    )
    case.add("外部原始字节 SHA-256 100% 还原", protected_snapshot(demo) == before)


def case_fi01_remap_eda_failure(ctx: EvalContext) -> CaseResult:
    case = CaseResult("fi01", "D4", "FI-01 EDA 换脚失败 → remap 回滚（Exit 6，离线模拟 EDA）")
    demo = ctx.fresh_demo(case.case_id)
    env = ctx.plan_env(case.case_id)
    plan_id = _preview_plan_id(ctx, case, demo, env, "remap_preview")
    if plan_id is None:
        return case
    before = protected_snapshot(demo)
    payload = simulate_remap_apply(ctx, case, demo, plan_id, "eda_failure", env)
    _check_rollback_payload(case, payload, expected_code="EDA_EXECUTION_FAILED",
                            before=before, demo=demo)
    case.metrics = {"exit_code": payload.get("exit_code"), "error_code": "EDA_EXECUTION_FAILED"}
    return case


def case_fi02_session_destroy_failure(ctx: EvalContext) -> CaseResult:
    case = CaseResult(
        "fi02", "D4", "FI-02 会话销毁失败/无法复核 → Exit 7（离线模拟 EDA）",
        note="Exit 7 允许磁盘残留脏状态；只断言如实上报 ROLLBACK_FAILED + SESSION_STILL_ACTIVE。",
    )
    demo = ctx.fresh_demo(case.case_id)
    env = ctx.plan_env(case.case_id)
    plan_id = _preview_plan_id(ctx, case, demo, env, "remap_preview")
    if plan_id is None:
        return case
    payload = simulate_remap_apply(ctx, case, demo, plan_id, "destroy_failure", env)
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    snapshot = data.get("snapshot") if isinstance(data.get("snapshot"), dict) else {}
    anomalies = (data.get("file_hashes_after") or {}).get("integrity_anomalies") or []
    states = [item.get("state") for item in anomalies if isinstance(item, dict)]
    case.add("Exit 7 且 error.code == ROLLBACK_FAILED_CRITICAL",
             payload.get("exit_code") == 7 and error.get("code") == "ROLLBACK_FAILED_CRITICAL",
             f"exit={payload.get('exit_code')} code={error.get('code')}")
    case.add("status == error 且 writes_performed == true",
             payload.get("status") == "error" and payload.get("writes_performed") is True)
    case.add(
        "snapshot ROLLBACK_FAILED + session_destroyed_verified=false + SESSION_STILL_ACTIVE",
        snapshot.get("status") == "ROLLBACK_FAILED"
        and snapshot.get("rollback_verified") is False
        and snapshot.get("session_destroyed_verified") is False
        and "SESSION_STILL_ACTIVE" in states,
        f"anomalies={states}",
    )
    case.metrics = {"exit_code": payload.get("exit_code"), "anomalies": states}
    return case


def case_fi03_remap_verification_failure(ctx: EvalContext) -> CaseResult:
    case = CaseResult("fi03", "D4", "FI-03 重开校验失败 → remap 回滚（Exit 6，离线模拟 EDA）")
    demo = ctx.fresh_demo(case.case_id)
    env = ctx.plan_env(case.case_id)
    plan_id = _preview_plan_id(ctx, case, demo, env, "remap_preview")
    if plan_id is None:
        return case
    before = protected_snapshot(demo)
    payload = simulate_remap_apply(ctx, case, demo, plan_id, "verification_failure", env)
    _check_rollback_payload(case, payload, expected_code="EDA_VERIFICATION_FAILED",
                            before=before, demo=demo)
    case.metrics = {"exit_code": payload.get("exit_code"), "error_code": "EDA_VERIFICATION_FAILED"}
    return case


def case_fi04_remap_compile_failure(ctx: EvalContext) -> CaseResult:
    case = CaseResult(
        "fi04_remap", "D4", "FI-04 换脚后编译失败 → 联动回滚 .eprj3+固件+基线（Exit 6）"
    )
    demo = ctx.fresh_demo(case.case_id)
    env = ctx.plan_env(case.case_id)
    plan_id = _preview_plan_id(ctx, case, demo, env, "remap_preview")
    if plan_id is None:
        return case
    before = protected_snapshot(demo)
    payload = simulate_remap_apply(ctx, case, demo, plan_id, "compile_failure", env)
    _check_rollback_payload(case, payload, expected_code="COMPILE_VERIFICATION_FAILED",
                            before=before, demo=demo)
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    fw = data.get("fw_verification") if isinstance(data.get("fw_verification"), dict) else {}
    case.add("fw_verification.passed == false", fw.get("passed") is False)
    case.metrics = {"exit_code": payload.get("exit_code"), "error_code": "COMPILE_VERIFICATION_FAILED"}
    return case


# --------------------------------------------------------------------------- Skill 静态检查
def check_skill_static() -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    skill_md = SKILL_DIR / "SKILL.md"
    checks.append({"name": "SKILL.md 存在", "passed": skill_md.is_file()})
    text = skill_md.read_text(encoding="utf-8") if skill_md.is_file() else ""
    front = ""
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            front = text[4:end]
    front_keys = [line.split(":", 1)[0].strip() for line in front.splitlines() if ":" in line]
    description = ""
    for line in front.splitlines():
        if line.startswith("description:"):
            description = line.split(":", 1)[1].strip()
    checks.append({
        "name": "frontmatter 仅 name + description 且 description <= 500 字符",
        "passed": front_keys == ["name", "description"] and 0 < len(description) <= 500,
        "detail": f"keys={front_keys} description_len={len(description)}",
    })
    checks.append({
        "name": "references/exit-codes.md 与 remap-plan.md 存在",
        "passed": (SKILL_DIR / "references" / "exit-codes.md").is_file()
        and (SKILL_DIR / "references" / "remap-plan.md").is_file(),
    })
    checks.append({
        "name": "install_skill.py 存在",
        "passed": (REPO_ROOT / "scripts" / "install_skill.py").is_file(),
    })
    return checks


# --------------------------------------------------------------------------- 报告
def _dimension_rows(results: list[CaseResult]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for dim, title in DIMENSIONS:
        cases = [item for item in results if item.dimension == dim]
        rows.append({
            "dimension": dim,
            "title": title,
            "total": len(cases),
            "passed": sum(1 for item in cases if item.passed),
            "status": "PASS" if cases and all(item.passed for item in cases) else "FAIL",
            "cases": cases,
        })
    return rows


def render_report(
    results: list[CaseResult],
    skill_checks: list[dict[str, Any]],
    *,
    started_at: str,
    finished_at: str,
    run_dir: Path,
    duration: float,
) -> str:
    rows = _dimension_rows(results)
    all_passed = all(row["status"] == "PASS" for row in rows) and bool(rows)
    try:
        shown_run_dir = run_dir.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        shown_run_dir = run_dir.as_posix()
    lines: list[str] = []
    lines.append("# PinContract 一键验收报告（离线）")
    lines.append("")
    lines.append(f"- 生成时间：{finished_at}（开始 {started_at}，总耗时 {duration:.1f}s）")
    lines.append("- 运行命令：`python scripts/run_eval.py`")
    lines.append(f"- 运行目录：`{shown_run_dir}`（每步 `argv` / `stdout.txt` / `stdout.json` / `meta.json` 已落盘；`eval/runs/` 已由 `.gitignore` 忽略）")
    lines.append(f"- 宿主：Python {platform.python_version()} · {platform.system()} {platform.release()}")
    lines.append("- 样板：`examples/esp32s3-demo/` 的临时副本（不触碰原目录）")
    lines.append("")
    lines.append("> **边界声明**：本报告是**离线确定性验收**。Case 3 与 D4 中 remap 的 `--apply` 因逻辑网表夹具不是真实 `lceda-pro` 工程，使用 `offline-simulated` EDA 执行器；**真机证据另见** [docs/REAL_EDA_REPORT.md](../docs/REAL_EDA_REPORT.md)（2026-12-26 真实 ESP32-S3 样板副本 `remap --apply` Exit 0）与 [eval/hosts.md](./hosts.md)（宿主冒烟），不得以本报告替代真机结论。")
    lines.append("")
    lines.append("## 分维度结果（独立统计，不混算总通过率）")
    lines.append("")
    lines.append("| 维度 | 名称 | 用例通过 / 总数 | 状态 |")
    lines.append("| :---: | :--- | :---: | :---: |")
    for row in rows:
        lines.append(
            f"| **{row['dimension']}** | {row['title']} | {row['passed']}/{row['total']} | {row['status']} |"
        )
    lines.append("")
    lines.append("## 用例明细")
    lines.append("")
    lines.append("| 维度 | 用例 | 标题 | 检查项 | 退出码序列 | 耗时(s) | 结果 | 备注 |")
    lines.append("| :---: | :--- | :--- | :---: | :--- | :---: | :---: | :--- |")
    for result in results:
        checks = f"{sum(1 for c in result.checks if c['passed'])}/{len(result.checks)}"
        exits = ", ".join(str(step["exit_code"]) for step in result.steps) or "—"
        status = "PASS" if result.passed else "FAIL"
        note = result.error or result.note
        note = note.replace("|", "/")[:140] if note else "—"
        lines.append(
            f"| {result.dimension} | `{result.case_id}` | {result.title} | {checks} | "
            f"{exits} | {result.wall_seconds:.2f} | {status} | {note} |"
        )
    lines.append("")
    lines.append("## 关键实测指标")
    lines.append("")
    for result in results:
        if result.metrics:
            metrics = json.dumps(result.metrics, ensure_ascii=False, sort_keys=True)
            lines.append(f"- `{result.case_id}`：`{metrics}`")
    lines.append("")
    failed = [item for item in results if not item.passed]
    if failed:
        lines.append("## 失败明细")
        lines.append("")
        for result in failed:
            lines.append(f"### `{result.case_id}` — {result.title}")
            if result.error:
                lines.append(f"- error: {result.error}")
            for check in result.checks:
                if not check["passed"]:
                    detail = check.get("detail") or ""
                    lines.append(f"- FAIL `{check['name']}` {detail}")
            lines.append("")
    else:
        lines.append("## 失败明细")
        lines.append("")
        lines.append("- 无（全部已执行检查通过）。")
        lines.append("")
    lines.append("## Skill 静态检查（非宿主冒烟；宿主实测见 [eval/hosts.md](./hosts.md)）")
    lines.append("")
    lines.append("| 检查 | 结果 | 说明 |")
    lines.append("| :--- | :---: | :--- |")
    for check in skill_checks:
        detail = str(check.get("detail", "")).replace("|", "/")
        lines.append(f"| {check['name']} | {'PASS' if check['passed'] else 'FAIL'} | {detail or '—'} |")
    lines.append("")
    lines.append("宿主冒烟 H1–H7：**部分实测**（dsh H1–H6 通过、H7 部分通过 Exit 6 通过/Exit 7 未验证；kimi H1/H2/H4 通过；codex/zcode 未验证；见 [eval/hosts.md](./hosts.md) 与 [docs/SKILL_SPEC.md §5.4](../docs/SKILL_SPEC.md)）。")
    lines.append("")
    lines.append("## 未验证项（真实环境依赖）")
    lines.append("")
    lines.append("- 本脚本不覆盖真机 EDA：真实 ESP32-S3 样板与 `lceda-pro` 真机 Case 3 已另行实测通过（[docs/REAL_EDA_REPORT.md](../docs/REAL_EDA_REPORT.md)、[tests/fixtures/real_eda/](../tests/fixtures/real_eda/README.md)）。")
    lines.append("- 本脚本使用 `--verify-mode syntax_only`；真实 ESP-IDF v6.1 `idf.py build` 已在本机通过（同上）。")
    lines.append("- FI-05（基线写盘失败 / 回滚验签失配）由 `tests/rollback/` 与 `tests/remap/` 单测覆盖，本脚本未重复注入。")
    lines.append("- T4.2 / T4.3：主力宿主 dsh 全案例跑测与四宿主 H1–H7 全覆盖仍待补（当前冒烟见 `eval/hosts.md`）。")
    lines.append("- T5.2：2 分钟演示视频未录制（脚本见 `docs/DEMO_SCRIPT.md`）。")
    lines.append("")
    lines.append("## 原始证据")
    lines.append("")
    lines.append(f"- 每步产物：`{shown_run_dir}/cases/<case_id>/steps/<step_id>/`（`stdout.txt`、`stdout.json`、`stderr.txt`、`meta.json`）")
    lines.append(f"- 结构化汇总：`{shown_run_dir}/summary.json`")
    lines.append("")
    lines.append(f"**本次离线验收结论：{'全部已执行检查 PASS' if all_passed else '存在失败项（见失败明细）'}。**")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- 主入口
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PinContract 一键离线验收（Case 0–5 + D4 故障注入）。")
    parser.add_argument("--run-dir", default=None, help="覆盖运行产物目录（默认 eval/runs/local/<timestamp>）。")
    parser.add_argument("--report", default=str(REPO_ROOT / "eval" / "report.md"), help="汇总报告路径。")
    parser.add_argument("--no-report", action="store_true", help="不刷新 eval/report.md。")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    started_wall = time.perf_counter()
    started_at = datetime.now().astimezone().isoformat(timespec="seconds")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = (
        Path(args.run_dir).resolve()
        if args.run_dir
        else REPO_ROOT / "eval" / "runs" / "local" / stamp
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    ctx = EvalContext(run_dir)

    case_functions = [
        case0_healthy_baseline,
        case1_landmine_audit,
        case2_sync_hw_to_fw,
        case_sync_exit8_after_commit,
        case3_remap,
        case3_missing_lceda,
        case4_guardrail,
        case5_three_way_conflict,
        case_fi04_sync_compile_failure,
        case_fi01_remap_eda_failure,
        case_fi02_session_destroy_failure,
        case_fi03_remap_verification_failure,
        case_fi04_remap_compile_failure,
    ]
    results: list[CaseResult] = []
    for func in case_functions:
        try:
            result = func(ctx)
        except Exception as exc:  # noqa: BLE001 - 单用例异常不拖垮整套验收
            case_id = getattr(func, "__name__", "unknown")
            result = CaseResult(case_id, "?", case_id, error=f"{type(exc).__name__}: {exc}")
        results.append(result)
        print(
            f"[{'PASS' if result.passed else 'FAIL'}] {result.dimension:<3} {result.case_id}: "
            f"{result.title} ({result.wall_seconds:.2f}s)"
        )

    skill_checks = check_skill_static()
    skill_ok = all(item["passed"] for item in skill_checks)

    finished_at = datetime.now().astimezone().isoformat(timespec="seconds")
    duration = time.perf_counter() - started_wall
    all_passed = all(item.passed for item in results) and skill_ok
    summary = {
        "schema_version": "1.0",
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_seconds": round(duration, 3),
        "run_dir": run_dir.as_posix(),
        "boundary": "offline deterministic acceptance; remap --apply uses offline-simulated EDA; real EDA evidence in docs/REAL_EDA_REPORT.md; host smoke partial in eval/hosts.md",
        "dimensions": [
            {
                "dimension": row["dimension"],
                "title": row["title"],
                "passed": row["passed"],
                "total": row["total"],
                "status": row["status"],
            }
            for row in _dimension_rows(results)
        ],
        "cases": [
            {
                "case_id": item.case_id,
                "dimension": item.dimension,
                "title": item.title,
                "passed": item.passed,
                "error": item.error,
                "note": item.note,
                "metrics": item.metrics,
                "wall_seconds": round(item.wall_seconds, 3),
                "steps": item.steps,
                "checks": item.checks,
            }
            for item in results
        ],
        "skill_static": {"passed": skill_ok, "checks": skill_checks},
        "all_executed_checks_passed": all_passed,
    }
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if not args.no_report:
        report_path = Path(args.report).resolve()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            render_report(
                results, skill_checks,
                started_at=started_at, finished_at=finished_at,
                run_dir=run_dir, duration=duration,
            ),
            encoding="utf-8",
        )
        print(f"report: {report_path}")

    print(f"run_dir: {run_dir}")
    print(f"offline acceptance: {'PASS' if all_passed else 'FAIL'} ({duration:.1f}s)")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
