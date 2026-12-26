"""T2.2 · 事务快照与 SHA-256 逐文件回滚管理器的故障注入单测（Dimension D4 工具层）。

所有用例都在 ``tmp_path`` 的独立副本上执行，并由测试代码**在 CLI/事务进程之外独立采集**
原始字节 SHA-256 与完整路径集合做全等断言（TEST_PLAN §1 D4 / INTERFACES §3.2 双层采集责任）。
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from src.tools.contract.digest import IntegrityTargets, digests_equivalent, raw_digests_equal
from src.tools.contract.paths import ProtectedPathSet
from src.tools.tx import snapshot as txmod
from src.tools.tx.snapshot import (
    STATE_COMMITTED,
    STATE_ROLLBACK_FAILED,
    STATE_ROLLED_BACK,
    SnapshotTx,
    contract_file_target,
    eprj3_tree_target,
    firmware_file_target,
    firmware_guard_target,
)
from tests.support import sha256_file, tree_snapshot

EPRJ3_FILES = {
    "demo.eprj3": b'{"head":{"docType":"1","editorVersion":"4.1.126"}}\r\n',
    "sch/Sheet1.esch2": b"[[\r\n{\"c\":\"a\",\"x\":10}\r\n]]\r\n",
    "pcb/demo.epcb2": b'[[\n{"c":"track","x":1.5}\n{"c":"pad","net":"LED_STAT"}\n]]\n',
}
HEADER = b"#ifndef __BOARD_PINS_H__\r\n#define PIN_STATUS_LED 45 // status\r\n#endif\r\n"
CONTRACT = b'version: "1.0"\r\nbaseline:\r\n  confirmed_by: "init"\r\n'


def build_workspace(tmp_path: Path) -> tuple[Path, Path, Path]:
    project = tmp_path / "hw" / "demo"
    for rel, data in EPRJ3_FILES.items():
        target = project / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    firmware = tmp_path / "fw"
    (firmware / "main").mkdir(parents=True)
    (firmware / "CMakeLists.txt").write_bytes(b'idf_component_register()\r\n')
    (firmware / "main" / "board_pins.h").write_bytes(HEADER)
    contract = tmp_path / "pin_contract.yaml"
    contract.write_bytes(CONTRACT)
    return project, firmware, contract


def make_targets(project: Path, firmware: Path, contract: Path):
    header = firmware / "main" / "board_pins.h"
    return [
        eprj3_tree_target(project),
        firmware_file_target(header, firmware),
        firmware_guard_target(firmware),
        contract_file_target(contract),
    ], header


def create_tx(tmp_path: Path, project: Path, firmware: Path, contract: Path, **kwargs) -> SnapshotTx:
    protected = ProtectedPathSet.build(
        eprj3_path=project / "demo.eprj3",
        firmware_header=firmware / "main" / "board_pins.h",
        firmware_project_dir=firmware,
        contract_path=contract,
    )
    targets, _ = make_targets(project, firmware, contract)
    return SnapshotTx.create(
        command="remap",
        targets=targets,
        protected=protected,
        cwd=tmp_path,
        contract_path=contract,
        env={},
        git_toplevel=lambda _cwd: None,
        **kwargs,
    )


def dirty_workspace(project: Path, header: Path, contract: Path) -> None:
    """模拟一次失败事务在三个目标上留下的全部脏状态：改、删、增、增目录。"""
    (project / "sch" / "Sheet1.esch2").write_bytes(b"[[(changed)]]\r\n")
    (project / "pcb" / "demo.epcb2").unlink()
    (project / "sch" / "New.esch2").write_bytes(b"new\r\n")
    (project / "extra" / "deep").mkdir(parents=True)
    (project / "extra" / "deep" / "junk.tmp").write_bytes(b"junk")
    header.write_bytes(HEADER.replace(b"45", b"12"))
    contract.write_bytes(CONTRACT + b"signals: []\r\n")


def read_manifest(tx: SnapshotTx) -> dict:
    return json.loads((tx.snapshot_dir / "manifest.json").read_bytes().decode("utf-8"))


# ---------------------------------------------------------------- 状态机与提交
def test_create_backs_up_every_target_and_writes_active_manifest(tmp_path):
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)

    manifest = read_manifest(tx)
    assert manifest["status"] == "ACTIVE"
    assert manifest["hash_mode"] == "raw_bytes"
    by_key = {(r["label"], r["kind"]): r for r in manifest["targets"]}
    eprj3 = by_key[("eprj3", "tree")]
    assert eprj3["files"] == {rel: sha256_file(project / rel) for rel in EPRJ3_FILES}
    assert eprj3["backup_dir"] == "eprj3_backup"
    assert eprj3["dirs"] == ["pcb", "sch"]
    assert by_key[("firmware", "file")]["backup"] == "firmware_backup/main/board_pins.h"
    assert by_key[("firmware", "guard")]["backup"] is None
    assert by_key[("firmware", "guard")]["file_count"] == 2
    assert by_key[("contract", "file")]["backup"] == "contract_backup/pin_contract.yaml"
    assert manifest["targets"][0]["path"] == project.as_posix()

    snapshot_dir = tx.snapshot_dir
    for rel, data in EPRJ3_FILES.items():
        assert (snapshot_dir / "eprj3_backup" / rel).read_bytes() == data
    assert (snapshot_dir / "firmware_backup" / "main" / "board_pins.h").read_bytes() == HEADER
    assert (snapshot_dir / "contract_backup" / "pin_contract.yaml").read_bytes() == CONTRACT
    assert (snapshot_dir / "build_tmp").is_dir()
    assert snapshot_dir.name.startswith(f"{snapshot_dir.name[:16]}_remap_")
    assert snapshot_dir.parent == tmp_path / ".pincontract_snapshots"


def test_commit_transitions_manifest_to_committed(tmp_path):
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)
    status = tx.commit()

    assert status["status"] == STATE_COMMITTED
    assert status["rolled_back"] is False
    assert status["rollback_verified"] is None
    assert status["session_destroyed_verified"] is True
    assert status["snapshot_dir"] == f".pincontract_snapshots/{tx.snapshot_id}"
    assert read_manifest(tx)["status"] == STATE_COMMITTED


# ---------------------------------------------------------------- D4 · 100% 逐文件还原
def test_rollback_restores_every_file_byte_exact(tmp_path):
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)
    header = firmware / "main" / "board_pins.h"
    before = tree_snapshot(project, firmware, contract)

    dirty_workspace(project, header, contract)
    assert tree_snapshot(project, firmware, contract) != before  # 确认确实弄脏了

    assert tx.rollback() is True

    after = tree_snapshot(project, firmware, contract)
    assert after == before  # 进程外独立复核：完整路径集合 + 逐文件原始字节 SHA-256 全等
    assert not (project / "extra").exists()
    assert (project / "sch" / "Sheet1.esch2").read_bytes() == EPRJ3_FILES["sch/Sheet1.esch2"]

    status = tx.status_dict()
    assert status["status"] == STATE_ROLLED_BACK
    assert status["rollback_verified"] is True
    assert status["rolled_back"] is True
    assert status["mismatch_files"] == [] and status["extra_residual_files"] == []
    assert tx.integrity_anomalies() == []
    assert read_manifest(tx)["status"] == STATE_ROLLED_BACK


def test_rollback_preserves_crlf_bytes_and_untouched_files(tmp_path):
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)
    untouched = project / "demo.eprj3"
    (project / "pcb" / "demo.epcb2").write_bytes(b"x")
    tx.rollback()
    assert untouched.read_bytes() == EPRJ3_FILES["demo.eprj3"]
    assert b"\r\n" in (project / "sch" / "Sheet1.esch2").read_bytes()


# ---------------------------------------------------------------- 故障注入 · Exit 7 解剖
def test_restore_blocked_reports_hash_mismatch_and_rollback_failed(tmp_path, monkeypatch):
    """FI-05 第 2 类：恢复后某目标文件内容不一致 → 必须 Exit 7 并如实报告 expected/actual。"""
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)
    header = firmware / "main" / "board_pins.h"
    header.write_bytes(HEADER.replace(b"45", b"12"))
    real_copyfile = shutil.copyfile

    def blocked_copy(src, dst, *args, **kwargs):
        if Path(dst).name == "board_pins.h":
            raise PermissionError("[WinError 32] 另一个程序正在使用此文件")
        return real_copyfile(src, dst, *args, **kwargs)

    monkeypatch.setattr(txmod.shutil, "copyfile", blocked_copy)

    assert tx.rollback() is False

    status = tx.status_dict()
    assert status["status"] == STATE_ROLLBACK_FAILED
    assert status["rollback_verified"] is False
    anomalies = tx.integrity_anomalies()
    assert len(anomalies) == 1
    anomaly = anomalies[0]
    assert anomaly["target"] == "firmware_header"
    assert anomaly["path"] == "fw/main/board_pins.h"
    assert anomaly["state"] == "HASH_MISMATCH"
    assert anomaly["expected_sha256"] == sha256_file(tx.snapshot_dir / "firmware_backup" / "main" / "board_pins.h")
    assert anomaly["actual_sha256"] == sha256_file(header)
    assert status["mismatch_files"] == ["fw/main/board_pins.h"]
    assert read_manifest(tx)["status"] == STATE_ROLLBACK_FAILED


def test_extra_file_undeletable_reports_extra_residual_file(tmp_path, monkeypatch):
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)
    stray = project / "sch" / "Stray.esch2"
    stray.write_bytes(b"locked by editor")
    real_unlink = Path.unlink

    def stubborn_unlink(self, *args, **kwargs):
        if self == stray:
            raise PermissionError("[WinError 32] 文件被编辑器占用")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", stubborn_unlink)

    assert tx.rollback() is False

    status = tx.status_dict()
    assert status["status"] == STATE_ROLLBACK_FAILED
    assert status["extra_residual_files"] == ["hw/demo/sch/Stray.esch2"]
    anomaly = next(a for a in tx.integrity_anomalies() if a["state"] == "EXTRA_RESIDUAL_FILE")
    assert anomaly["target"] == "eprj3"
    assert anomaly["path"] == "hw/demo/sch/Stray.esch2"


def test_session_still_active_forces_rollback_failed(tmp_path):
    """FI-02：``session list`` 仍有残留会话 → 无法确认销毁 → 必须 Exit 7 + SESSION_STILL_ACTIVE。"""
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)
    header = firmware / "main" / "board_pins.h"
    dirty_workspace(project, header, contract)
    tx.mark_session_opened()

    assert tx.rollback(ensure_session_destroyed=lambda: False) is False

    status = tx.status_dict()
    assert status["status"] == STATE_ROLLBACK_FAILED
    assert status["session_destroyed_verified"] is False
    anomalies = tx.integrity_anomalies()
    assert [a["state"] for a in anomalies] == ["SESSION_STILL_ACTIVE"]
    assert anomalies[0]["target"] == "eprj3"
    # 文件仍尽力恢复，但不得宣称回滚成功
    assert tree_snapshot(project, firmware, contract)


def test_session_hook_crash_is_treated_as_unverifiable(tmp_path):
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)
    tx.mark_session_opened()

    def broken_hook():
        raise RuntimeError("session list 桥接无响应")

    assert tx.rollback(ensure_session_destroyed=broken_hook) is False
    assert tx.status_dict()["session_destroyed_verified"] is False
    assert tx.integrity_anomalies()[0]["state"] == "SESSION_STILL_ACTIVE"


def test_session_destroy_runs_before_any_file_restore(tmp_path, monkeypatch):
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)
    header = firmware / "main" / "board_pins.h"
    header.write_bytes(HEADER.replace(b"45", b"12"))
    order: list[str] = []
    real_copyfile = shutil.copyfile

    def recording_copy(src, dst, *args, **kwargs):
        order.append("restore")
        return real_copyfile(src, dst, *args, **kwargs)

    monkeypatch.setattr(txmod.shutil, "copyfile", recording_copy)

    assert tx.rollback(ensure_session_destroyed=lambda: order.append("session") or True) is True
    assert order[0] == "session" and "restore" in order


def test_opened_session_without_hook_cannot_claim_success(tmp_path):
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)
    tx.mark_session_opened()
    assert tx.rollback() is False
    assert tx.status_dict()["session_destroyed_verified"] is False


# ---------------------------------------------------------------- 守护目标 · 编译输出隔离
def test_guard_target_cleans_build_pollution_from_firmware_tree(tmp_path):
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)
    (firmware / "build").mkdir()
    (firmware / "build" / ".ninja_log").write_bytes(b"pollution")
    (firmware / "build" / "esp-idf").mkdir()
    (firmware / "build" / "esp-idf" / "x.o").write_bytes(b"obj")
    before = set(tree_snapshot(firmware))

    removed = tx.cleanup_guards()

    # 返回值按 contract_dir 相对路径展示，便于写进报告（与 integrity_anomalies[].path 同口径）
    assert sorted(removed) == ["fw/build/.ninja_log", "fw/build/esp-idf/x.o"]
    assert not (firmware / "build").exists()
    assert set(tree_snapshot(firmware)) == before - {
        (firmware / "build" / ".ninja_log").as_posix(),
        (firmware / "build" / "esp-idf" / "x.o").as_posix(),
    }


def test_rollback_removes_firmware_pollution_without_touching_sources(tmp_path):
    project, firmware, contract = build_workspace(tmp_path)
    tx = create_tx(tmp_path, project, firmware, contract)
    sources = tree_snapshot(firmware)
    (firmware / "build").mkdir()
    (firmware / "build" / "app.elf").write_bytes(b"\x00\x01elf")
    tx.rollback()
    assert tree_snapshot(firmware) == sources


# ---------------------------------------------------------------- 摘要相等断言口径（§2.5 C2）
def test_raw_and_post_digest_equality_rules(tmp_path):
    project, firmware, contract = build_workspace(tmp_path)
    integrity = IntegrityTargets(
        eprj3_project_dir=project,
        netlist_path=None,
        firmware_header=firmware / "main" / "board_pins.h",
        contract_path=contract,
    )
    raw = integrity.digest()
    post = integrity.post([])
    assert raw_digests_equal(raw, integrity.digest()) is True
    assert digests_equivalent(raw, post) is True  # Post 型多一个字段，不得要求整体相等
    assert raw != post
    assert digests_equivalent(raw, integrity.post([{"state": "MISSING"}])) is False
    assert raw_digests_equal(raw, {**post, "eprj3_file_count": 99}) is False
