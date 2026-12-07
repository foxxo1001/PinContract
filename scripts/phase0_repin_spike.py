#!/usr/bin/env python3
"""Phase 0 spike: single-signal re-pin (换脚) + non-interactive full PCB update.

WHAT THIS PROVES (or disproves, with evidence)
---------------------------------------------
End-to-end, window-less, on a *copy* of a real JLCEDA Pro project:

  1. change one net label so a signal lands on a different physical pin
  2. update the whole PCB from the schematic without a dialog (headless)
  3. close and reopen the project, then read back ERC / DRC / PCB pad nets and
     ratlines to judge: old pin detached? new pin attached? unrelated endpoints
     untouched? expected ratline marked as unrouted?
  4. before / after / after-rollback file hashes
  5. an atomic rollback that is *demonstrated* (--inject-failure)
  6. never opens a visible editor window, never touches the original project

HOW TO RUN
----------
    cd <repo root>

    # full run (re-pin -> PCB update -> reopen verify -> rollback -> verify)
    python scripts/phase0_repin_spike.py --mode full \
        --sample-dir <path/to>/LiIon-555-Breathing-Light

    # same, but fail right after the schematic write to prove the rollback
    python scripts/phase0_repin_spike.py --mode full --inject-failure \
        --sample-dir <path/to>/LiIon-555-Breathing-Light

    # only put the working copy back to the pristine baseline and verify it
    python scripts/phase0_repin_spike.py --mode rollback-only

    # T0.4: file-level .enet export + native check JSON (add --fixture-out to
    # also publish the artefacts into tests/fixtures/; nothing outside tmp/ is
    # written without that flag)
    python scripts/phase0_repin_spike.py --mode export-netlist \
        --sample-dir <path/to>/LiIon-555-Breathing-Light \
        --fixture-out tests/fixtures/phase0/repin-full/netlist-export

`--sample-dir` defaults to $PINCONTRACT_555_SAMPLE_DIR, then <repo>/LiIon-555-Breathing-Light.
`--lceda-bin` defaults to $LCEDA_PRO_BIN, then `lceda-pro` on PATH. No path is
hardcoded (AGENTS.md §4.3.3 / docs/INTERFACES.md §5.1.1).

Requirements: python 3.11+ (stdlib only), and the running JLCEDA Pro bridge that
the `lceda-pro` CLI talks to (checked with `lceda-pro doctor`).
Nothing is installed, nothing is downloaded.

WRITE SCOPE
-----------
Only `scripts/` (this file + scripts/phase0_spikes/*.js) and `tmp/` are written;
the single exception is `--mode export-netlist --fixture-out <dir>`, which copies
the exported artefacts into that directory on request (default: off).
The working copy lives in `tmp/555-spike/LiIon-555-Breathing-Light/`; the
reference sample (default `<repo>/LiIon-555-Breathing-Light`, override with
`--sample-dir` / `$PINCONTRACT_555_SAMPLE_DIR`) is hash-verified at the start and at the
end and is never written to.

OUTPUT
------
`tmp/runs/<utc-timestamp>/` holds every raw CLI call (calls.jsonl), every probe
payload, the file-hash manifest and SUMMARY.md / SUMMARY.json.

THE RE-PIN PLAN (this design)
-----------------------------
signal   CHG_LED_A   wire spans D2-1 (695,960) and R4-2 (635,960)
old pin  R4-2  -> leaves CHG_LED_A
new pin  U1-5  (495,875) -> joins CHG_LED_A; it currently carries net PROG
donor    PROG   {R3-1 (440,895), U1-5} -> keeps R3-1 only (stub + re-made label)

new CHG_LED_A geometry: (695,960) -> (695,910) -> (495,910) -> (495,875)
  chosen because it collides with no pin and no existing wire (segment-level
  check against the baseline geometry, see tmp/probes/cross.py in the run log).
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

# --------------------------------------------------------------------------- #
# paths & constants
# --------------------------------------------------------------------------- #
ROOT = Path(__file__).resolve().parent.parent
SPIKES = ROOT / "scripts" / "phase0_spikes"
# The read-only reference sample the working copy is made from. Injected via
# --sample-dir / $PINCONTRACT_555_SAMPLE_DIR; defaults to the in-repo reference sample
# location that AGENTS.md §2 expects. Resolved in main().
ORIGINAL = ROOT / "LiIon-555-Breathing-Light"
COPY = ROOT / "tmp" / "555-spike" / "LiIon-555-Breathing-Light"
_BASELINE_CANDIDATES = [
    ROOT / "tests" / "fixtures" / "phase0" / "555-baseline.sha256",  # committed fixture
    ROOT / "tmp" / "original-before-normalized.sha256",              # scratch fallback
]
BASELINE_MANIFEST = next((p for p in _BASELINE_CANDIDATES if p.exists()),
                         _BASELINE_CANDIDATES[0])
REPO_FILES = ["LiIon-555-Breathing-Light.eprj3", "pcb/PCB2.epcb2",
              "sch/Schematic1/P1.esch2", "sch/Schematic1/Schematic1.ecfg"]

# lceda-pro binary: --lceda-bin, then $LCEDA_PRO_BIN, then PATH. Resolved in main().
# Never hardcoded (AGENTS.md §4.3.3 / docs/INTERFACES.md §5.1.1).
LEDA = "lceda-pro"


# Machine-specific prefixes redacted from everything this driver writes, so that
# committed evidence carries no absolute local paths (AGENTS.md §4.3.3).
HOME_RE = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\"]+")


def redact(text):
    """Replace this machine's absolute prefixes, in raw and JSON-escaped forms."""
    pairs = [(str(COPY), "<repo>/tmp/555-spike/LiIon-555-Breathing-Light"),
             (str(ROOT), "<repo>"),
             (str(ORIGINAL), "<sample>"),
             (LEDA, "<lceda-pro>")]
    out = text
    # Both separator styles: the EDA file API is handed forward-slash paths, so a
    # Windows path can appear either way in the evidence.
    values = []
    for value, placeholder in pairs:
        if not value or len(value) < 3:
            continue
        values.append((value, placeholder))
        forward = value.replace("\\", "/")
        if forward != value:
            values.append((forward, placeholder))
    for value, placeholder in values:
        for depth in (3, 2, 1):          # nested JSON escaping levels
            lit = value.replace("\\", "\\" * (2 ** (depth - 1)))
            out = out.replace(lit, placeholder)
    return HOME_RE.sub("<home>", out)

# The re-pin plan. Coordinates are schematic canvas units (10 mil).
PLAN = {
    "signal": "CHG_LED_A",
    "donor": "PROG",
    "oldPin": "R4-2",
    "otherPin": "D2-1",
    "newPin": "U1-5",
    "newPinDes": "U1",
    "newPinNum": "5",
    "donorSurvivor": "R3-1",
    "expect": {
        "oldPin": (635, 960),
        "otherPin": (695, 960),
        "newPin": (495, 875),
        "donorSurvivor": (440, 895),
    },
    "newLine": [[695, 960, 695, 910, 495, 910, 495, 875]],
    "labelAnchor": {"x": 600, "y": 910, "rotation": 0},
    "repairStub": {"line": [[440, 895, 440, 875]], "anchor": {"x": 440, "y": 885},
                   "net": "PROG"},
}


# --------------------------------------------------------------------------- #
# logging / process helpers
# --------------------------------------------------------------------------- #
class Run:
    def __init__(self, tag):
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        self.dir = ROOT / "tmp" / "runs" / f"{ts}-{tag}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.calls = (self.dir / "calls.jsonl").open("a", encoding="utf-8")
        self.n = 0

    def log(self, msg):
        print(msg, flush=True)

    def record(self, name, argv, proc, payload):
        self.n += 1
        self.calls.write(redact(json.dumps({
            "n": self.n, "name": name, "argv": argv,
            "returncode": proc.returncode,
            "stdout": proc.stdout, "stderr": proc.stderr,
            "wallSeconds": round(proc.elapsed, 3),
        }, ensure_ascii=False)) + "\n")
        self.calls.flush()
        (self.dir / f"call{self.n:02d}-{name}.json").write_text(
            redact(json.dumps(payload, ensure_ascii=False, indent=1)), encoding="utf-8")
        return payload

    def close(self):
        self.calls.close()


def sh(argv, timeout=900):
    t0 = time.time()
    p = subprocess.run(argv, check=False, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    p.elapsed = time.time() - t0
    return p


def cli(run, name, args, timeout=900, expect_ok=True):
    argv = [LEDA] + args
    p = sh(argv, timeout=timeout)
    out = (p.stdout or "").strip()
    payload = None
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                payload = json.loads(line)
                break
            except json.JSONDecodeError:
                continue
    run.record(name, argv, p, payload if payload is not None else {"raw": out})
    if payload is None:
        raise RuntimeError(f"{name}: CLI returned no JSON envelope (rc={p.returncode})\nstdout={out[:800]}\nstderr={p.stderr[:800]}")
    if expect_ok and payload.get("ok") is not True:
        raise RuntimeError(f"{name}: CLI reported failure: {json.dumps(payload.get('error'), ensure_ascii=False)}")
    return payload


def invoke(run, session, name, js_name, extra_args=None, timeout=900):
    """Run a probe JS file inside the editor command space."""
    args = ["invoke", "--session", session,
            "--code-file", str(SPIKES / js_name),
            "--timeout", str(int(timeout * 1000))]
    if extra_args is not None:
        args += ["--args", json.dumps(extra_args, ensure_ascii=False)]
    p = sh([LEDA] + args, timeout=timeout + 60)
    out = (p.stdout or "").strip()
    payload = None
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                payload = json.loads(line)
                break
            except json.JSONDecodeError:
                continue
    run.record(name, [LEDA] + args, p, payload if payload is not None else {"raw": out})
    if payload is None:
        raise RuntimeError(f"{name}: no JSON envelope (rc={p.returncode})\nstdout={out[:800]}\nstderr={p.stderr[:800]}")
    if payload.get("ok") is not True:
        raise RuntimeError(f"{name}: invocation failed: {json.dumps(payload.get('error'), ensure_ascii=False)}\n"
                           f"cause={json.dumps((payload.get('error') or {}).get('cause'), ensure_ascii=False)}")
    return payload["value"]


# --------------------------------------------------------------------------- #
# hashing
# --------------------------------------------------------------------------- #
def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_hashes(base):
    base = Path(base)
    out = {}
    for dirpath, _dirnames, filenames in os.walk(base):
        for fn in filenames:
            full = Path(dirpath) / fn
            out[str(full.relative_to(base)).replace("\\", "/")] = sha256_file(full)
    return out


def load_baseline():
    want = {}
    for line in BASELINE_MANIFEST.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        digest, rel = line.split(" *", 1)
        want[rel] = digest
    return want


def diff_hashes(got, want):
    changed = sorted(k for k in want if got.get(k) != want[k])
    missing = sorted(k for k in want if k not in got)
    added = sorted(k for k in got if k not in want)
    return {"changed": changed, "missing": missing, "added": added}


def stash_from_original(run):
    """Stash from the hash-verified original project (used when the working copy
    is already dirty and therefore cannot be its own baseline)."""
    dst = run.dir / "stash"
    for rel in REPO_FILES:
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ORIGINAL / rel, target)
    return {rel: sha256_file(dst / rel) for rel in REPO_FILES}


def restore_files(run, src=None):
    src = src or (run.dir / "stash")
    for rel in REPO_FILES:
        shutil.copy2(src / rel, COPY / rel)
    return {rel: sha256_file(COPY / rel) for rel in REPO_FILES}


def restore_files_from(run, source):
    return restore_files(run, source)


# --------------------------------------------------------------------------- #
# session helpers
# --------------------------------------------------------------------------- #
def open_headless(run, tag):
    p = cli(run, f"open-headless-{tag}",
            ["open", "--path", str(COPY / "LiIon-555-Breathing-Light.eprj3"),
             "--headless", "true"])
    sid = p["value"]["sessionId"]
    assert p["value"].get("headless") is True, "refusing to continue: session is not headless"
    run.log(f"  [session] {sid} (headless={p['value']['headless']})")
    return sid


def close_session(run, sid, tag):
    cli(run, f"session-close-{tag}",
        ["session", "close", "--session", sid, "--destroy", "true"], expect_ok=False)


def reopen_and_read(run, tag):
    sid = open_headless(run, tag)
    state = invoke(run, sid, f"read-state-{tag}", "read_state.js")
    close_session(run, sid, tag)
    return state


# --------------------------------------------------------------------------- #
# netlist parsing (Protel2 text)
# --------------------------------------------------------------------------- #
def nets_from_protel2(text):
    """{net: [(DESIGNATOR-pad, symbolPinName, type), ...]}"""
    nets, cur = {}, None
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        if s in ("(", ")"):
            if s == ")":
                cur = None
            continue
        if cur is None and " " not in s and not s.startswith("*"):
            cur = s
            nets.setdefault(cur, [])
            continue
        if cur and " " in s:
            parts = s.split()
            if "-" in parts[0]:
                nets[cur].append((parts[0], parts[1] if len(parts) > 1 else "",
                                  parts[2] if len(parts) > 2 else ""))
    nets.pop("DESIGNATOR", None)
    return nets


def pad_net_map(pads):
    return {p["key"]: p["net"] for p in pads}


# --------------------------------------------------------------------------- #
# the four judgments
# --------------------------------------------------------------------------- #
def judge(before, after):
    sig, donor = PLAN["signal"], PLAN["donor"]
    old, new, other, surv = PLAN["oldPin"], PLAN["newPin"], PLAN["otherPin"], PLAN["donorSurvivor"]

    pb, pa = pad_net_map(before["pcbState"]["pads"]), pad_net_map(after["pcbState"]["pads"])
    nb0, nb1 = nets_from_protel2(before["sch"]["netlist"]), nets_from_protel2(after["sch"]["netlist"])

    def pins(nets, net):
        return sorted(p[0] for p in nets.get(net, []))

    unrelated_b = {k: v for k, v in pb.items() if k not in (old, new)}
    unrelated_a = {k: v for k, v in pa.items() if k not in (old, new)}
    unrelated_diff = sorted(k for k in set(unrelated_b) | set(unrelated_a)
                            if unrelated_b.get(k) != unrelated_a.get(k))

    ratlines = after["pcbState"]["ratlines"]
    sig_ratlines = [r for r in ratlines if r.get("net") == sig]

    return {
        "oldPin": {
            "key": old,
            "netBefore": pb.get(old), "netAfter": pa.get(old),
            "detached": pb.get(old) == sig and pa.get(old) != sig,
            "schematicNetBefore": pins(nb0, sig), "schematicNetAfter": pins(nb1, sig),
        },
        "newPin": {
            "key": new,
            "netBefore": pb.get(new), "netAfter": pa.get(new),
            "joined": pa.get(new) == sig,
            "donorNetBefore": pb.get(new),
        },
        "donorSurvivor": {
            "key": surv, "netBefore": pb.get(surv), "netAfter": pa.get(surv),
            "unchanged": pb.get(surv) == pa.get(surv) == donor,
            "schematicPinsAfter": pins(nb1, donor),
        },
        "otherEndOfSignal": {
            "key": other, "netBefore": pb.get(other), "netAfter": pa.get(other),
            "unchanged": pb.get(other) == pa.get(other) == sig,
        },
        "unrelatedPadsChanged": unrelated_diff,
        "unrelatedPadsUnchanged": not unrelated_diff,
        "padCount": {"before": len(pb), "after": len(pa)},
        "signalRatlinesAfter": sig_ratlines,
        "ratlineAsExpected": bool(sig_ratlines),
        "ratlineTotalBefore": before["pcbState"].get("ratlineTotal"),
        "ratlineTotalAfter": after["pcbState"].get("ratlineTotal"),
        "drcBefore": before["pcbState"]["drc"]["totalCount"],
        "drcAfter": after["pcbState"]["drc"]["totalCount"],
        "ercBefore": before["sch"]["erc"],
        "ercAfter": after["sch"]["erc"],
        "netsBefore": before["pcbState"]["nets"],
        "netsAfter": after["pcbState"]["nets"],
    }


# --------------------------------------------------------------------------- #
# file-level export (T0.4) · .enet files + native check JSON
# --------------------------------------------------------------------------- #
# The `.enet` files this probe produces. Names are stable so the fixture is
# byte-comparable between runs of the same design.
ENET_FILES = ("sch-JLCEDA.enet", "sch-PROTEL2.enet", "pcb-JLCEDA.enet")
# The reference sample ships its own delivered exports; a correct file-level
# export must reproduce them line for line, apart from the path-derived
# projectId. Being able to say that is what turns "a file appeared" into
# "the right file appeared".
ENET_REFERENCE = {
    "sch-JLCEDA.enet": "exports/555-Schematic.enet",
    "pcb-JLCEDA.enet": "exports/555-PCB.enet",
}
NETLIST_EXPORT_DIRNAME = "exports"
# Artefacts a T0.4 run publishes into the evidence fixture directory.
FIXTURE_ARTEFACTS = ("SUMMARY.md", "SUMMARY.json", "calls.jsonl", "native-checks.json") \
    + ENET_FILES
# The committed 换脚 fixture records the baseline netlist hash; the export must
# reproduce that same netlist, so its hash is read back from there.
REPIN_FIXTURE_SUMMARY = ROOT / "tests" / "fixtures" / "phase0" / "repin-full" / "SUMMARY.json"


def uri_dir(path):
    """Absolute directory in the form the EDA file API expects (forward slashes,
    trailing separator) — the trailing separator makes it a folder, so `fileName`
    decides the final name."""
    return str(Path(path).resolve()).replace("\\", "/").rstrip("/") + "/"


def baseline_netlist_from_repin_fixture():
    """The netlist SHA-256 the committed 换脚 fixture judged against, if present.

    Cross-artefact check: the file-level export has to reproduce exactly the
    netlist the verdict was based on, of which only its hash is committed.
    """
    p = REPIN_FIXTURE_SUMMARY
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return ((data.get("stages") or {}).get("rollbackVerify") or {}).get("baselineNetlistSha256")


def compare_enet(exported, reference):
    """Line-compare an exported .enet with a reference export of the same design."""
    a = exported.read_text(encoding="utf-8").splitlines()
    b = reference.read_text(encoding="utf-8").splitlines()
    diff = [(i, x, y) for i, (x, y) in enumerate(zip(a, b)) if x != y]
    only_project_id = all('"projectId"' in x and '"projectId"' in y for _i, x, y in diff)
    return {
        "reference": redact(str(reference)),
        "exportedLines": len(a), "referenceLines": len(b),
        "identicalLines": len(a) - len(diff),
        "differingLines": [{"line": i + 1, "exported": x.strip(), "reference": y.strip()}
                           for i, x, y in diff],
        "onlyProjectIdDiffers": only_project_id,
        "ok": len(a) == len(b) and only_project_id,
    }


def export_netlist(run, result, baseline, args):
    """T0.4 evidence chain: file-level `.enet` export + native check JSON, headless,
    on a temporary copy of the read-only reference sample.

    The API's `true` is not proof the bytes landed (same rule as
    `pcb_Document.save()`, pitfall 1), so every artefact is hashed on disk, its
    byte size is compared with the API's `File.size`, and a negative control
    proves the write API really reports failure instead of silently no-oping.
    """
    run.log("\n[1] file-level export: .enet + native check JSON (headless)")
    out_dir = run.dir / NETLIST_EXPORT_DIRNAME
    out_dir.mkdir(parents=True, exist_ok=True)
    bad_dir = out_dir / "does-not-exist"          # never created: negative control
    stage = {"dir": redact(str(out_dir)), "exports": {}}
    result["stages"]["netlistExport"] = stage

    before = tree_hashes(COPY)
    bd = diff_hashes(before, baseline)
    stage["copyPristineBefore"] = {"diff": bd, "ok": not any(bd.values())}
    if any(bd.values()):
        raise RuntimeError("working copy is not the pristine baseline before the export: "
                           + json.dumps(bd))

    session = open_headless(run, "export")
    try:
        exp = invoke(run, session, "export-netlist", "export_netlist.js",
                     {"uri": uri_dir(out_dir), "badDir": uri_dir(bad_dir)}, timeout=1200)
    finally:
        close_session(run, session, "export")
    stage["probe"] = exp
    ok = True

    # ---- on-disk proof ---------------------------------------------------- #
    run.log("  artefacts on disk:")
    for rec in (exp.get("files") or {}).values():
        name = rec.get("fileName")
        api = rec.get("api") or {}
        path = out_dir / name
        exists = path.exists()
        size = path.stat().st_size if exists else None
        entry = {
            "apiName": api.get("name"), "apiSize": api.get("size"),
            "textLength": api.get("textLength"),
            "wrote": rec.get("wrote"), "existsViaApi": rec.get("existsViaApi"),
            "onDisk": exists, "bytes": size,
            "sha256": sha256_file(path) if exists else None,
            "head": api.get("head"), "tail": api.get("tail"),
        }
        entry["ok"] = bool(exists and rec.get("wrote") is True
                           and rec.get("existsViaApi") is True
                           and size == api.get("size"))
        stage["exports"][name] = entry
        ok = ok and entry["ok"]
        run.log(f"    {name}: {size} B  sha256={(entry['sha256'] or '')[:16]}  "
                f"wrote={rec.get('wrote')} exists={rec.get('existsViaApi')} ok={entry['ok']}")
    missing = [n for n in ENET_FILES if n not in stage["exports"]]
    if missing:
        run.log(f"    MISSING artefacts: {missing}")
        ok = False

    # ---- the exported text must equal what the read API hands back --------- #
    protel = exp.get("protel2") or {}
    stage["protel2MatchesInMemory"] = {
        **protel, "ok": protel.get("fileMatchesInMemory") is True}
    ok = ok and stage["protel2MatchesInMemory"]["ok"]

    # ---- negative control: the writer must not silently no-op -------------- #
    nc = exp.get("negativeControl") or {}
    nc_ok = nc.get("wrote") is not True and nc.get("existsViaApi") is not True
    stage["negativeControl"] = {**nc, "ok": nc_ok}
    ok = ok and nc_ok
    run.log(f"  negative control (write into a missing directory): "
            f"wrote={nc.get('wrote')} threw={nc.get('threw')!r} "
            f"exists={nc.get('existsViaApi')} ok={nc_ok}")

    # informational: where the netlist export has to be requested -----------------
    xdoc = exp.get("crossDocumentProbe") or {}
    if xdoc:
        xdoc["fileOnDisk"] = (out_dir / "cross-document-probe.txt").exists()
        xdoc["fileBytes"] = ((out_dir / "cross-document-probe.txt").stat().st_size
                             if xdoc["fileOnDisk"] else None)
        stage["crossDocumentProbe"] = xdoc
        run.log(f"  cross-document probe (sch netlist requested while PCB active): "
                f"threw={xdoc.get('threw')!r} saved={xdoc.get('saved')} "
                f"fileOnDisk={xdoc['fileOnDisk']}")

    # ---- the export must reproduce the sample's own delivered exports ------ #
    for name, rel in ENET_REFERENCE.items():
        entry = stage["exports"].get(name)
        if entry is None:                      # the artefact itself is missing; already failed above
            continue
        ref = ORIGINAL / rel
        if not ref.exists() or not (out_dir / name).exists():
            entry["reference"] = {"skipped": redact(str(ref)) + " not available"}
            continue
        cmp = compare_enet(out_dir / name, ref)
        entry["reference"] = cmp
        ok = ok and cmp["ok"]
        run.log(f"    {name} vs {rel}: {cmp['identicalLines']} identical lines, "
                f"onlyProjectIdDiffers={cmp['onlyProjectIdDiffers']}")

    # ---- native check JSON ------------------------------------------------ #
    native = {
        "edaVersion": (result["stages"].get("doctor") or {}).get("bridgeVersion"),
        "projectId": exp.get("projectId"),
        "sources": ["sch_Drc.check(true, false, true)",
                    "pcb_Drc.getDrcResult()",
                    "pcb_Drc.checkDetailed({includeGroups: true})"],
        "schematicERC": exp.get("erc"),
        "pcbDrcResult": exp.get("drcResult"),
        "pcbDrcDetailed": exp.get("drcDetailed"),
        "netlistFiles": {n: {"sha256": v.get("sha256"), "bytes": v.get("bytes")}
                         for n, v in stage["exports"].items()},
    }
    (out_dir / "native-checks.json").write_text(
        redact(json.dumps(native, ensure_ascii=False, indent=1)), encoding="utf-8")
    stage["nativeChecks"] = {
        "file": "native-checks.json",
        "sha256": sha256_file(out_dir / "native-checks.json"),
        "ercCount": len(exp.get("erc") or []),
        "drcState": (exp.get("drcResult") or {}).get("state"),
        "drcTotalCount": (exp.get("drcResult") or {}).get("totalCount"),
    }

    # ---- the exported netlist must be the one the re-pin fixture judged ----- #
    ref = baseline_netlist_from_repin_fixture()
    exported = (stage["exports"].get("sch-PROTEL2.enet") or {}).get("sha256")
    if ref and exported:
        same = ref == exported
        stage["repinBaselineNetlist"] = {
            "source": redact(str(REPIN_FIXTURE_SUMMARY)),
            "baselineNetlistSha256": ref,
            "exportedNetlistSha256": exported,
            "identical": same,
        }
        ok = ok and same
        run.log(f"  exported PROTEL2 netlist sha256 == the re-pin fixture's baseline netlist: {same}")

    # ---- nothing may have moved ------------------------------------------- #
    after = tree_hashes(COPY)
    ad = diff_hashes(after, baseline)
    stage["copyPristineAfter"] = {"diff": ad, "ok": not any(ad.values())}
    run.log(f"  working copy after the export: "
            f"{'PRISTINE' if not any(ad.values()) else json.dumps(ad)}")
    ok = ok and not any(ad.values())

    orig2 = tree_hashes(ORIGINAL)
    od2 = diff_hashes(orig2, baseline)
    result["stages"]["originalUntouchedFinal"] = {**od2, "ok": not any(od2.values())}
    run.log(f"  reference sample after the export: "
            f"{'PRISTINE' if not any(od2.values()) else json.dumps(od2)}")
    ok = ok and not any(od2.values())

    if args.fixture_out:
        result["stages"]["fixtureOut"] = {"dir": redact(str(Path(args.fixture_out).resolve())),
                                          "artefacts": list(FIXTURE_ARTEFACTS)}
    code = finish(run, result, ok)
    if args.fixture_out:
        pub = publish_fixture(run, out_dir, Path(args.fixture_out))
        run.log(f"fixture published to {pub['dir']}: {len(pub['files'])} files")
    return code


def publish_fixture(run, out_dir, dest):
    """Copy this run's artefacts into the evidence fixture directory."""
    dest.mkdir(parents=True, exist_ok=True)
    copied = {}
    for name in FIXTURE_ARTEFACTS:
        src = (out_dir / name) if ((out_dir / name).exists()) else (run.dir / name)
        if not src.exists():
            raise RuntimeError(f"fixture artefact missing from the run: {name}")
        shutil.copy2(src, dest / name)
        copied[name] = sha256_file(dest / name)
    return {"dir": redact(str(dest)), "files": copied}


# --------------------------------------------------------------------------- #
# main flow
# --------------------------------------------------------------------------- #
def resolve_lceda(explicit=None):
    """--lceda-bin > $LCEDA_PRO_BIN > PATH, with an actionable error."""
    if explicit:
        if not Path(explicit).exists():
            raise SystemExit(f"--lceda-bin does not exist: {explicit}")
        return str(Path(explicit))
    env = os.environ.get("LCEDA_PRO_BIN")
    if env:
        if not Path(env).exists():
            raise SystemExit(f"$LCEDA_PRO_BIN does not exist: {env}")
        return env
    found = shutil.which("lceda-pro")
    if found:
        return found
    raise SystemExit(
        "lceda-pro not found: pass --lceda-bin <path>, set $LCEDA_PRO_BIN, "
        "or put the JLCEDA Pro CLI directory on PATH.")


def resolve_sample(explicit=None):
    """--sample-dir / $PINCONTRACT_555_SAMPLE_DIR, else <repo>/LiIon-555-Breathing-Light."""
    cand = explicit or os.environ.get("PINCONTRACT_555_SAMPLE_DIR")
    path = Path(cand) if cand else ORIGINAL
    if not path.is_dir():
        raise SystemExit(
            f"reference sample not found: {path}\n"
            "Pass --sample-dir <path to LiIon-555-Breathing-Light>, "
            "or set $PINCONTRACT_555_SAMPLE_DIR.")
    return path.resolve()


def render_export_md(result, ok):
    """Human-readable SUMMARY for --mode export-netlist (T0.4 evidence)."""
    st = result.get("stages") or {}
    stage = st.get("netlistExport") or {}
    exports = stage.get("exports") or {}
    title = "PASS" if ok else "FAIL"
    L = [f"# Phase 0 T0.4 file-level export — {title}", ""]
    if result.get("error"):
        L += [f"**Aborted:** `{result['error']}`", ""]
    L += [
        "- what: 在只读参考样本的临时副本上，headless 导出 `.enet` 网表文件与原生检查 JSON",
        f"- run dir: `{result.get('runDir')}`",
        f"- export dir: `{stage.get('dir')}`",
        f"- fixture out: `{(st.get('fixtureOut') or {}).get('dir') or '(none)'}`",
        (f"- lceda-pro: `{(st.get('doctor') or {}).get('bridgeVersion')}` "
         f"(connected={(st.get('doctor') or {}).get('connected')}, "
         f"versionMatch={(st.get('doctor') or {}).get('versionMatch')})"),
        "",
        "## 导出的文件", "",
        "| 文件 | API 名称 | API size | 磁盘字节 | sha256 | wrote | exists | ok |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, e in exports.items():
        L.append(f"| `{name}` | `{e.get('apiName')}` | {e.get('apiSize')} | {e.get('bytes')} | "
                 f"`{(e.get('sha256') or '')[:16]}` | `{e.get('wrote')}` | "
                 f"`{e.get('existsViaApi')}` | **{e.get('ok')}** |")
    L.append("")

    pm = stage.get("protel2MatchesInMemory") or {}
    if pm:
        L += ["## 文件级导出的内容校验", "",
              (f"- `sch-PROTEL2.enet` 与内存 `sch_Netlist.getNetlist(PROTEL2)` "
               f"**逐字符相等 = {pm.get('fileMatchesInMemory')}** "
               f"({pm.get('exportedLength')} chars / in-memory {pm.get('inMemoryLength')})"),
              ""]
    for name, e in exports.items():
        ref = e.get("reference")
        if not ref or "skipped" in ref:
            continue
        L += [(f"- `{name}` vs 样本自带交付物 `{ref.get('reference')}`: "
               f"{ref.get('identicalLines')}/{ref.get('exportedLines')} 行逐字符相同、"
               f"{len(ref.get('differingLines') or [])} 行不同，"
               f"**仅 projectId 不同 = {ref.get('onlyProjectIdDiffers')}**")]
    rb = stage.get("repinBaselineNetlist") or {}
    if rb:
        L += [(f"- `sch-PROTEL2.enet` 的文件 SHA-256 与换脚夹具记录的基线网表 "
               f"`{(rb.get('baselineNetlistSha256') or '')[:16]}` "
               f"**完全相同 = {rb.get('identical')}** "
               f"→ 文件级导出的就是同一个基线设计")]
    if any(e.get("reference") for e in exports.values()) or rb:
        L.append("")

    nc = stage.get("negativeControl") or {}
    if nc:
        L += ["## Negative control（证明写入 API 不是静默 no-op）", "",
              (f"- 写入不存在的目录 `{nc.get('target')}` → `saveFileToFileSystem` 返回 "
               f"`{nc.get('wrote')}` / 抛错 `{nc.get('threw')}`，`existsPathInFileSystem` 返回 "
               f"`{nc.get('existsViaApi')}` → **{nc.get('ok')}**"), ""]

    nch = stage.get("nativeChecks") or {}
    if nch:
        L += ["## 原生检查 JSON", "",
              (f"- `native-checks.json` sha256 `{(nch.get('sha256') or '')[:16]}`；"
               f"ERC 条数 {nch.get('ercCount')}，DRC `{nch.get('drcState')}` "
               f"（{nch.get('drcTotalCount')} 条）"), ""]
    for e in (stage.get("probe") or {}).get("erc") or []:
        names = ", ".join("`%s`" % (pr.get("name") or pr.get("primitiveId"))
                          for pr in (e.get("primitives") or []))
        L.append(f"- `{e.get('type')}` / `{e.get('rule')}`: {names}")
    L.append("")

    cb = stage.get("copyPristineBefore") or {}
    ca = stage.get("copyPristineAfter") or {}
    ot = st.get("originalUntouched") or {}
    otf = st.get("originalUntouchedFinal") or {}
    L += ["## 零写入与零改动", "",
          f"- 临时副本导出前即基线：**{cb.get('ok')}**",
          f"- 临时副本导出后仍为基线：**{ca.get('ok')}** `{json.dumps(ca.get('diff'))}`",
          f"- 参考样本开工前 PRISTINE：**{ot.get('ok')}**",
          f"- 参考样本收工后 PRISTINE：**{otf.get('ok')}** `{json.dumps(otf.get('changed'))}`",
          ""]
    return "\n".join(L)


def main():
    global LEDA, ORIGINAL
    ap = argparse.ArgumentParser(description="Phase 0 single-signal re-pin spike")
    ap.add_argument("--mode", choices=["full", "rollback-only", "export-netlist"], default="full",
                    help="full | rollback-only | export-netlist (T0.4 file-level .enet export)")
    ap.add_argument("--lceda-bin", default=None,
                    help="lceda-pro executable (default: $LCEDA_PRO_BIN, then PATH)")
    ap.add_argument("--sample-dir", default=None,
                    help="read-only reference sample dir "
                         "(default: $PINCONTRACT_555_SAMPLE_DIR, then <repo>/LiIon-555-Breathing-Light)")
    ap.add_argument("--inject-failure", action="store_true",
                    help="fail right after the schematic write, to demonstrate the atomic rollback")
    ap.add_argument("--fixture-out", default=None,
                    help="with --mode export-netlist: copy the run artefacts into this "
                         "evidence fixture directory (default: write only under tmp/)")
    ap.add_argument("--keep-session", action="store_true",
                    help="leave the final headless session open (default: close it)")
    args = ap.parse_args()
    if args.fixture_out and args.mode != "export-netlist":
        raise SystemExit("--fixture-out only applies to --mode export-netlist")
    LEDA = resolve_lceda(args.lceda_bin)
    ORIGINAL = resolve_sample(args.sample_dir)

    run = Run(f"repin-{args.mode}" + ("-inject" if args.inject_failure else ""))
    run.log(f"run dir: {run.dir}")
    run.log(f"lceda-pro: {LEDA}")
    run.log(f"sample   : {ORIGINAL}")
    baseline = load_baseline()
    result = {"plan": PLAN, "runDir": redact(str(run.dir)), "mode": args.mode,
              "injectFailure": args.inject_failure, "stages": {}}
    session = None
    ok = False
    # keeps the baseline read for the recovery path (atomic-rollback proof)
    holder = {}
    try:
        # ---------------- stage 0: preflight ------------------------------ #
        run.log("\n[0] preflight")
        doc = cli(run, "doctor", ["doctor"])
        result["stages"]["doctor"] = doc["value"]
        run.log(f"  doctor: connected={doc['value']['connected']} bridge={doc['value']['bridgeVersion']}")
        if not doc["value"]["connected"]:
            raise RuntimeError("lceda-pro bridge not connected")

        orig = tree_hashes(ORIGINAL)
        orig_diff = diff_hashes(orig, baseline)
        result["stages"]["originalUntouched"] = {**orig_diff, "ok": not any(orig_diff.values())}
        run.log(f"  original project: {len(orig)} files, changed={len(orig_diff['changed'])} "
                f"missing={len(orig_diff['missing'])} -> "
                f"{'PRISTINE' if not any(orig_diff.values()) else 'DIRTY (refusing to continue)'}")
        if any(orig_diff.values()):
            raise RuntimeError("original project is not pristine; aborting before any write")

        copy = tree_hashes(COPY)
        copy_diff = diff_hashes(copy, baseline)
        run.log(f"  working copy: changed={copy_diff['changed']} -> "
                f"{'PRISTINE' if not any(copy_diff.values()) else 'dirty'}")
        if args.mode == "rollback-only":
            if not any(copy_diff.values()):
                run.log("  mode=rollback-only: the working copy already IS the baseline, nothing to restore")
            else:
                run.log("  mode=rollback-only: restoring the working copy from the pristine original project")
                result["stages"]["stash"] = stash_from_original(run)
                restore_files(run)
            final = tree_hashes(COPY)
            fd = diff_hashes(final, baseline)
            result["stages"]["rollback"] = {"hashes": final, "diff": fd, "ok": not any(fd.values())}
            run.log(f"  rollback-only result: {'BASELINE RESTORED' if not any(fd.values()) else 'MISMATCH'}")
            return finish(run, result, not any(fd.values()))
        if any(copy_diff.values()):
            run.log("  restoring the working copy from the hash-verified original project first")
            restore_files_from(run, ORIGINAL)
        # One stash source: the original project, hash-verified pristine above.
        result["stages"]["stash"] = stash_from_original(run)
        if args.mode == "export-netlist":
            return export_netlist(run, result, baseline, args)

        # ---------------- stage 1: baseline read -------------------------- #
        run.log("\n[1] open headless + read baseline")
        session = open_headless(run, "baseline")
        s0 = invoke(run, session, "read-state-baseline", "read_state.js")
        result["stages"]["baseline"] = {
            "pads": len(s0["pcbState"]["pads"]),
            "ratlines": s0["pcbState"].get("ratlineTotal"),
            "drc": s0["pcbState"]["drc"]["totalCount"],
            "erc": s0["sch"]["erc"],
            "nets": s0["pcbState"]["nets"],
        }
        holder["s0"] = s0
        run.log(f"  pads={len(s0['pcbState']['pads'])} ratlines={s0['pcbState'].get('ratlineTotal')} "
                f"drc={s0['pcbState']['drc']['totalCount']}")
        disc = invoke(run, session, "discover", "discover.js")
        result["stages"]["discover"] = {
            "projectId": disc["projectId"], "schematicName": disc["schematicName"],
            "pageName": disc["pageName"],
        }

        # assertions on the plan vs the design actually on disk
        sig_wire = next((w for w in disc["wireInfo"] if w["net"] == PLAN["signal"]), None)
        if not sig_wire:
            raise RuntimeError(f"no wire carries net {PLAN['signal']}")
        label = next((l for l in disc["netLabels"] if l["net"] == PLAN["signal"]), None)
        if not label:
            raise RuntimeError(f"no net label names {PLAN['signal']}")
        tgt = disc["parts"].get(PLAN["newPinDes"])
        if not tgt:
            raise RuntimeError(f"component {PLAN['newPinDes']} not found")
        tgt_pin = next((p for p in tgt["pins"] if p["pinNumber"] == PLAN["newPinNum"]), None)
        if not tgt_pin:
            raise RuntimeError(f"pin {PLAN['newPin']} not found")

        def pin_xy(ref):
            des, num = ref.split("-")
            part = disc["parts"].get(des) or {}
            p = next((q for q in part.get("pins", []) if q["pinNumber"] == num), None)
            return None if p is None else (p["x"], p["y"])

        plan_check = {}
        for key, ref in (("oldPin", PLAN["oldPin"]), ("otherPin", PLAN["otherPin"]),
                         ("newPin", PLAN["newPin"]), ("donorSurvivor", PLAN["donorSurvivor"])):
            got, want = pin_xy(ref), PLAN["expect"][key]
            plan_check[key] = {"ref": ref, "got": got, "want": list(want), "ok": got == want}
        plan_check["signalWire"] = {"id": sig_wire["id"], "line": sig_wire["line"],
                                    "net": sig_wire["net"]}
        plan_check["label"] = {"attrId": label["attrId"], "x": label["x"], "y": label["y"],
                               "parent": label["parentId"]}
        result["stages"]["planCheck"] = plan_check
        if not all(plan_check[k]["ok"] for k in ("oldPin", "otherPin", "newPin", "donorSurvivor")):
            raise RuntimeError("design does not match the planned coordinates: "
                               + json.dumps(plan_check, ensure_ascii=False))
        run.log(f"  plan verified: {PLAN['signal']} {PLAN['oldPin']}->{PLAN['newPin']}, "
                f"wire={sig_wire['id']}, label={label['attrId']}")
        close_session(run, session, "baseline")
        session = None

        # ---------------- stage 2: hashes before --------------------------- #
        run.log("\n[2] hashes before")
        h_before = {rel: sha256_file(COPY / rel) for rel in REPO_FILES}
        result["stages"]["hashesBefore"] = h_before
        for rel in REPO_FILES:
            run.log(f"  {h_before[rel][:16]}  {rel}")

        # ---------------- stage 3: the re-pin ------------------------------ #
        run.log("\n[3] re-pin the net label (schematic write)")
        session = open_headless(run, "repin")
        repin = invoke(run, session, "repin", "repin.js", {
            "projectId": disc["projectId"],
            "schematicName": disc["schematicName"],
            "pageName": disc["pageName"],
            "signalNet": PLAN["signal"],
            "targetComponentId": tgt["componentId"],
            "targetPinId": tgt_pin["pinId"],
            "wireId": sig_wire["id"],
            "newLine": PLAN["newLine"],
            "labelId": label["attrId"],
            "labelAnchor": PLAN["labelAnchor"],
            "repairStub": PLAN["repairStub"],
        }, timeout=1200)
        result["stages"]["repin"] = repin
        run.log(f"  wire now: net={repin['after']['wire']['net']} line={repin['after']['wire']['line']}")
        run.log(f"  label now: {repin['after']['label']}")
        nets_after_repin = nets_from_protel2(repin["netlist"])
        run.log(f"  schematic {PLAN['signal']} pins: "
                f"{sorted(p[0] for p in nets_after_repin.get(PLAN['signal'], []))}")
        run.log(f"  schematic {PLAN['donor']} pins: "
                f"{sorted(p[0] for p in nets_after_repin.get(PLAN['donor'], []))}")

        if args.inject_failure:
            raise RuntimeError("INJECTED FAILURE: aborting after the schematic write, "
                               "before the PCB update (rollback must restore the baseline)")

        # ---------------- stage 4: PCB full update ------------------------- #
        run.log("\n[4] non-interactive full PCB update")
        sync = invoke(run, session, "pcb-sync", "pcb_sync.js", timeout=1200)
        result["stages"]["pcbSync"] = sync
        run.log(f"  importChanges -> {sync['importChanges']}   save -> {sync['save']}")
        pa = dict(sync["padsAfterSave"])
        changed = {k: (sync["padsBefore"].get(k), pa.get(k))
                   for k in sorted(set(sync["padsBefore"]) | set(pa))
                   if sync["padsBefore"].get(k) != pa.get(k)}
        result["stages"]["pcbPadDiff"] = changed
        run.log(f"  pad net changes: {json.dumps(changed, ensure_ascii=False)}")
        run.log(f"  ratlines after import: {sync.get('ratlineTotal')} "
                f"{[(r.get('net'), r.get('start'), r.get('end')) for r in (sync.get('ratlines') or [])][:5]}")
        close_session(run, session, "repin")
        session = None

        # ---------------- stage 5: hashes after ---------------------------- #
        run.log("\n[5] hashes after")
        h_after = {rel: sha256_file(COPY / rel) for rel in REPO_FILES}
        result["stages"]["hashesAfter"] = h_after
        for rel in REPO_FILES:
            flag = "CHANGED" if h_after[rel] != h_before[rel] else "same   "
            run.log(f"  {flag} {h_after[rel][:16]}  {rel}")
        result["stages"]["fileChanges"] = sorted(rel for rel in REPO_FILES
                                                 if h_after[rel] != h_before[rel])

        # ---------------- stage 6: reopen + verify ------------------------- #
        run.log("\n[6] reopen from disk and verify")
        s2 = reopen_and_read(run, "reopened")
        result["stages"]["reopened"] = {
            "pads": len(s2["pcbState"]["pads"]),
            "ratlines": s2["pcbState"].get("ratlineTotal"),
            "drc": s2["pcbState"]["drc"]["totalCount"],
            "erc": s2["sch"]["erc"],
        }
        j = judge(s0, s2)
        result["stages"]["judgment"] = j
        run.log(f"  old pin {j['oldPin']['key']}: {j['oldPin']['netBefore']} -> {j['oldPin']['netAfter']} "
                f"(detached={j['oldPin']['detached']})")
        run.log(f"  new pin {j['newPin']['key']}: {j['newPin']['netBefore']} -> {j['newPin']['netAfter']} "
                f"(joined={j['newPin']['joined']})")
        run.log(f"  donor survivor {j['donorSurvivor']['key']}: "
                f"{j['donorSurvivor']['netBefore']} -> {j['donorSurvivor']['netAfter']}")
        run.log(f"  signal other end {j['otherEndOfSignal']['key']}: "
                f"{j['otherEndOfSignal']['netBefore']} -> {j['otherEndOfSignal']['netAfter']}")
        run.log(f"  unrelated pads changed: {j['unrelatedPadsChanged']}")
        run.log(f"  ratlines for {PLAN['signal']}: {json.dumps(j['signalRatlinesAfter'], ensure_ascii=False)}")
        run.log(f"  DRC {j['drcBefore']} -> {j['drcAfter']}; "
                f"nets {len(j['netsBefore'])} -> {len(j['netsAfter'])}")

        # ---------------- stage 7: rollback + prove ------------------------ #
        run.log("\n[7] atomic rollback to the baseline")
        restore = restore_files(run)
        rb = tree_hashes(COPY)
        rbd = diff_hashes(rb, baseline)
        result["stages"]["rollback"] = {"restored": restore, "diff": rbd,
                                        "ok": not any(rbd.values())}
        run.log(f"  restored {len(restore)} files; hash diff vs baseline: "
                f"changed={rbd['changed']} missing={rbd['missing']} added={rbd['added']}")
        if any(rbd.values()):
            raise RuntimeError("rollback did not reproduce the baseline hashes")

        run.log("  reopening the restored project to prove it reads back as the baseline")
        s3 = reopen_and_read(run, "after-rollback")
        same_netlist = s3["sch"]["netlist"] == s0["sch"]["netlist"]
        same_pads = pad_net_map(s3["pcbState"]["pads"]) == pad_net_map(s0["pcbState"]["pads"])
        result["stages"]["rollbackVerify"] = {
            "netlistIdentical": same_netlist, "padsIdentical": same_pads,
            "netlistSha256": hashlib.sha256(s3["sch"]["netlist"].encode()).hexdigest(),
            "baselineNetlistSha256": hashlib.sha256(s0["sch"]["netlist"].encode()).hexdigest(),
            "erc": s3["sch"]["erc"], "drc": s3["pcbState"]["drc"]["totalCount"],
            "ratlines": s3["pcbState"].get("ratlineTotal"),
        }
        run.log(f"  netlist identical to baseline: {same_netlist}; pads identical: {same_pads}")
        if not (same_netlist and same_pads):
            raise RuntimeError("restored project does not read back as the baseline")

        # reopening may have rewritten files: restore once more, then verify
        restore_files(run)
        final = tree_hashes(COPY)
        fd = diff_hashes(final, baseline)
        result["stages"]["finalCopyHashes"] = final
        result["stages"]["finalCopyDiff"] = fd
        run.log(f"  final working-copy hash diff vs baseline: "
                f"{'CLEAN' if not any(fd.values()) else json.dumps(fd)}")

        # ---------------- stage 8: original still pristine ----------------- #
        orig2 = tree_hashes(ORIGINAL)
        od2 = diff_hashes(orig2, baseline)
        result["stages"]["originalUntouchedFinal"] = {**od2, "ok": not any(od2.values())}
        run.log(f"\n[8] original project untouched: {'YES' if not any(od2.values()) else 'NO ' + json.dumps(od2)}")

        ok = (not any(fd.values())) and (not any(od2.values()))
        return finish(run, result, ok)

    except Exception as exc:  # noqa: BLE001 - the spike must survive anything
        run.log(f"\n!! aborted: {exc}")
        result["error"] = f"{type(exc).__name__}: {exc}"
        # best-effort atomic recovery: close, restore, verify
        try:
            if session:
                close_session(run, session, "abort")
            if (run.dir / "stash").exists():
                run.log("[recovery] restoring the working copy from the stash")
                restore_files(run)
                rb = tree_hashes(COPY)
                rbd = diff_hashes(rb, baseline)
                result["stages"]["recoveryRollback"] = {"diff": rbd, "ok": not any(rbd.values())}
                run.log(f"[recovery] hash diff vs baseline: "
                        f"{'CLEAN' if not any(rbd.values()) else json.dumps(rbd)}")
                # prove the restored project really reads back as the baseline
                s0 = holder.get("s0")
                if s0 is not None:
                    run.log("[recovery] reopening the restored project to compare against the baseline")
                    s3 = reopen_and_read(run, "after-injected-rollback")
                    same_netlist = s3["sch"]["netlist"] == s0["sch"]["netlist"]
                    same_pads = pad_net_map(s3["pcbState"]["pads"]) == pad_net_map(s0["pcbState"]["pads"])
                    result["stages"]["recoveryRollback"].update({
                        "netlistIdentical": same_netlist, "padsIdentical": same_pads,
                        "erc": s3["sch"]["erc"],
                        "drc": s3["pcbState"]["drc"]["totalCount"],
                        "ratlines": s3["pcbState"].get("ratlineTotal"),
                    })
                    run.log(f"[recovery] netlist identical to baseline: {same_netlist}; "
                            f"pads identical: {same_pads}")
                    restore_files(run)
            ol = tree_hashes(ORIGINAL)
            odl = diff_hashes(ol, baseline)
            result["stages"]["originalUntouchedFinal"] = {**odl, "ok": not any(odl.values())}
            rbr = result["stages"].get("recoveryRollback") or {}
            if args.inject_failure and rbr.get("ok") and rbr.get("netlistIdentical") \
                    and rbr.get("padsIdentical") and not any(odl.values()):
                # the failure was requested: the delivered fact is that the rollback held
                ok = True
                run.log("[recovery] injected failure rolled back cleanly -> treating this run as PASS")
                return finish(run, result, True)
        except Exception as exc2:  # noqa: BLE001
            run.log(f"[recovery] recovery itself failed: {exc2}")
            result["recoveryError"] = str(exc2)
        return finish(run, result, False)

    finally:
        if session and not args.keep_session:
            try:
                close_session(run, session, "finally")
            except Exception as exc:  # noqa: BLE001 - never mask the real failure
                run.log(f"[finally] session close failed (ignored): {exc}")
        run.close()


def finish(run, result, ok):
    (run.dir / "SUMMARY.json").write_text(
        redact(json.dumps(result, ensure_ascii=False, indent=1)), encoding="utf-8")
    (run.dir / "SUMMARY.md").write_text(redact(render_md(result, ok)), encoding="utf-8")
    run.log(f"\n{'=' * 70}\n{'PASS' if ok else 'FAIL'} - summary: {run.dir / 'SUMMARY.md'}")
    return 0 if ok else 1


def render_md(result, ok):
    if result.get("mode") == "export-netlist":
        return render_export_md(result, ok)
    j = (result.get("stages") or {}).get("judgment") or {}
    st = result.get("stages") or {}
    p = result["plan"]
    title = "PASS" if ok else "FAIL"
    if ok and result.get("injectFailure"):
        title = "PASS (injected failure rolled back to the pristine baseline)"
    L = [f"# Phase 0 re-pin spike — {title}", ""]
    if result.get("error"):
        L += [f"**Aborted:** `{result['error']}`", ""]
    L += [
        (f"- signal **{p['signal']}**: pin `{p['oldPin']}` -> pin `{p['newPin']}` "
        f"(donor net `{p['donor']}`, survivor `{p['donorSurvivor']}`)"),
        f"- run dir: `{result['runDir']}`",
        f"- inject-failure: `{result['injectFailure']}`",
        "",
    ]
    if j:
        L += ["## The four PCB judgments", "",
              "| question | result | evidence |", "|---|---|---|",
              (f"| old pin `{j['oldPin']['key']}` left {p['signal']}? | "
              f"{'YES' if j['oldPin']['detached'] else 'NO'} | "
              f"pad net `{j['oldPin']['netBefore']}` -> `{j['oldPin']['netAfter']}` |"),
              (f"| new pin `{j['newPin']['key']}` joined {p['signal']}? | "
              f"{'YES' if j['newPin']['joined'] else 'NO'} | "
              f"pad net `{j['newPin']['netBefore']}` -> `{j['newPin']['netAfter']}` |"),
              (f"| unrelated pads untouched? | "
              f"{'YES' if j['unrelatedPadsUnchanged'] else 'NO'} | "
              f"changed pads (excluding the two re-pinned ones): "
              f"{j['unrelatedPadsChanged'] or 'none'} |"),
              (f"| expected ratline marked unrouted? | "
              f"{'YES' if j['ratlineAsExpected'] else 'NO'} | "
              f"{len(j['signalRatlinesAfter'])} ratline(s) on net {p['signal']}: "
              f"{json.dumps(j['signalRatlinesAfter'], ensure_ascii=False)} |"),
              "",
              (f"- DRC violations {j['drcBefore']} -> {j['drcAfter']}; "
              f"PCB nets {len(j['netsBefore'])} -> {len(j['netsAfter'])}"),
              (f"- donor survivor `{j['donorSurvivor']['key']}`: "
              f"{j['donorSurvivor']['netBefore']} -> {j['donorSurvivor']['netAfter']}"),
              (f"- signal other end `{j['otherEndOfSignal']['key']}`: "
              f"{j['otherEndOfSignal']['netBefore']} -> {j['otherEndOfSignal']['netAfter']}"),
              ""]
    hb, ha = st.get("hashesBefore") or {}, st.get("hashesAfter") or {}
    if hb and ha:
        L += ["## File hashes (before / after / rollback)", "",
              "| file | before | after | changed |", "|---|---|---|---|"]
        for rel in hb:
            L.append(f"| `{rel}` | `{hb[rel][:16]}` | `{ha.get(rel, '-')[:16]}` | "
                     f"{'yes' if ha.get(rel) != hb[rel] else 'no'} |")
        L.append("")
    elif hb:
        L += ["## File hashes (before only — the run aborted before the after-hash stage)", "",
              "| file | before |", "|---|---|"]
        for rel in hb:
            L.append(f"| `{rel}` | `{hb[rel][:16]}` |")
        L.append("")
        rr_hashes = (st.get("recoveryRollback") or {}).get("diff") or {}
        L += [(f"Restored state vs pristine baseline: `{json.dumps(rr_hashes)}` — "
               "the working copy is byte-identical to the baseline again."), ""]
    rb = st.get("rollback") or {}
    if rb:
        L += ["## Rollback", "",
              (f"- files restored, hash diff vs pristine baseline: "
              f"`{json.dumps(rb.get('diff'))}`"),
              f"- rollback ok: **{rb.get('ok')}**", ""]
    rv = st.get("rollbackVerify") or {}
    if rv:
        L += [(f"- reopen after rollback: schematic netlist identical = "
              f"**{rv.get('netlistIdentical')}**, PCB pad nets identical = "
              f"**{rv.get('padsIdentical')}** "
              f"(netlist sha256 `{(rv.get('netlistSha256') or '')[:16]}`)"), ""]
    rr = st.get("recoveryRollback") or {}
    if rr:
        L += ["## Atomic rollback after the injected failure", "",
              f"- files restored from stash; hash diff vs pristine baseline: `{json.dumps(rr.get('diff'))}`",
              f"- rollback clean: **{rr.get('ok')}**",
              (f"- reopen after rollback: netlist identical = **{rr.get('netlistIdentical')}**, "
              f"pads identical = **{rr.get('padsIdentical')}**"),
              (f"- after rollback: ERC warnings = {len(rr.get('erc') or [])}, "
              f"DRC violations = {rr.get('drc')}, ratlines = {rr.get('ratlines')}"), ""]
    ot = st.get("originalUntouched") or {}
    otf = st.get("originalUntouchedFinal") or {}
    L += [f"## Reference sample `{redact(str(ORIGINAL))}`", "",
          f"- pristine at start: **{ot.get('ok')}**",
          f"- pristine at end: **{otf.get('ok')}**",
          f"- changed files: `{otf.get('changed') or 'none'}`", ""]
    ps = st.get("pcbSync") or {}
    if ps:
        L += ["## Non-interactive PCB update calls", "",
              f"- `pcb_Document.importChanges(undefined, true)` -> `{ps.get('importChanges')}`",
              f"- `pcb_Document.save()` -> `{ps.get('save')}`",
              f"- pad net diff: `{json.dumps(st.get('pcbPadDiff'), ensure_ascii=False)}`", ""]
        drc = ps.get("drc") or {}
        vis = drc.get("violations") or []
        if vis:
            L += ["### DRC right after the PCB update", "",
                  f"{drc.get('totalCount')} violation(s), state `{drc.get('state')}`:", "",
                  "| rule | type | obj1 | obj2 | position |", "|---|---|---|---|---|"]
            for v in vis[:15]:
                L.append(f"| `{v.get('ruleName')}` | `{v.get('errorType')}` | "
                         f"`{v.get('obj1')}` ({v.get('obj1Type')}) | "
                         f"`{v.get('obj2')}` ({v.get('obj2Type')}) | "
                         f"{json.dumps(v.get('position'))} |")
            L.append("")
    erca = j.get("ercAfter") if j else None
    if erca:
        L += ["### ERC after the re-pin (schematic warnings)", ""]
        for e in erca:
            names = ", ".join("`%s`" % (pr.get("name") or pr.get("primitiveId")) for pr in (e.get("primitives") or []))
            L.append(f"- `{e.get('type')}` / `{e.get('rule')}`: {names}")
        L.append("")
    return "\n".join(L)


if __name__ == "__main__":
    sys.exit(main())
