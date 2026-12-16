"""T1.3 · INTERFACES §3.2 双轨 SHA-256 与标准测试向量（下游单测必须全部命中）。"""

from __future__ import annotations

import hashlib
import json

import pytest

from src.tools.contract.hashing import (
    contract_content_sha256,
    is_binary_content,
    iter_tree_entries,
    raw_file_sha256,
    semantic_bytes_sha256,
    semantic_file_sha256,
    tree_digest,
    tree_sha256,
)

LF_INPUT = b"#define PIN_STATUS_LED 45\n#define PIN_OLED_I2C_SDA 8\n"
CRLF_INPUT = b"#define PIN_STATUS_LED 45\r\n#define PIN_OLED_I2C_SDA 8\r\n"
VECTOR_A_TRACK_A = "d4ade1e50dfcea074c8f84d751cbea29c6f984bd7ff0aab3894e55c3f18a30dc"
VECTOR_A_TRACK_B_CRLF = "1c3e06a1a85e58e7cebb1f9d5fba335d6ea1a4e82c2616683767c9b970ec6c5e"
VECTOR_B_CONTRACT = "5f3b703997cf4d9782cece23161bf963f47f024e79f583618767784a432232a5"


def test_vector_a_track_a_lf_and_crlf_are_equal():
    assert semantic_bytes_sha256(LF_INPUT, ".h") == VECTOR_A_TRACK_A
    assert semantic_bytes_sha256(CRLF_INPUT, ".h") == VECTOR_A_TRACK_A


def test_vector_a_track_b_raw_bytes_differ():
    assert hashlib.sha256(LF_INPUT).hexdigest() == VECTOR_A_TRACK_A
    assert hashlib.sha256(CRLF_INPUT).hexdigest() == VECTOR_A_TRACK_B_CRLF
    assert hashlib.sha256(LF_INPUT).hexdigest() != hashlib.sha256(CRLF_INPUT).hexdigest()


def test_vector_b_contract_content_sha256_is_key_order_independent():
    expected_json = (
        '{"baseline":{"eprj3_path":"hardware/demo.eprj3","firmware_pin_header":"firmware/main/board_pins.h",'
        '"mcu":{"designator":"U1","part":"ESP32-S3-WROOM-1-N16R8","profile":"esp32_s3_n16r8","wifi_enabled":true}},'
        '"locked_pins":["GPIO0","GPIO19","GPIO20"],"signals":[{"bus":"GPIO","fw":{"file":"firmware/main/board_pins.h",'
        '"macro":"PIN_STATUS_LED","value":45},"hw":{"endpoints":["D1.A","R8.1"],"mcu_pin":"GPIO45","net":"LED_STAT"},'
        '"id":"status_led","role":"OUTPUT"}],"version":"1.0"}'
    )
    ordered = json.loads(expected_json)
    shuffled = {
        "signals": [
            {
                "role": "OUTPUT",
                "hw": {"net": "LED_STAT", "endpoints": ["R8.1", "D1.A"], "mcu_pin": "GPIO45"},
                "fw": {"value": 45, "macro": "PIN_STATUS_LED", "file": "firmware/main/board_pins.h"},
                "bus": "GPIO",
                "id": "status_led",
            }
        ],
        "locked_pins": ["GPIO20", "GPIO0", "GPIO19"],
        "baseline": {
            "mcu": {"wifi_enabled": True, "profile": "esp32_s3_n16r8", "part": "ESP32-S3-WROOM-1-N16R8", "designator": "U1"},
            "firmware_pin_header": "firmware/main/board_pins.h",
            "eprj3_path": "hardware/demo.eprj3",
            "confirmed_at": "2026-12-07T12:00:00+08:00",
            "confirmed_by": "init",
            "hashes": {"netlist_sha256": "0" * 64},
        },
        "version": "1.0",
    }
    assert hashlib.sha256(expected_json.encode("utf-8")).hexdigest() == VECTOR_B_CONTRACT
    assert contract_content_sha256(ordered) == VECTOR_B_CONTRACT
    assert contract_content_sha256(shuffled) == VECTOR_B_CONTRACT


def test_binary_detection_follows_nul_and_whitelist():
    assert is_binary_content(b"abc\x00def", ".txt") is True
    assert is_binary_content(b"abc", ".PNG") is True
    assert is_binary_content(b"abc", ".h") is False


def test_tree_digest_uses_sorted_posix_paths_and_exclusions(tmp_path):
    write = lambda rel, data: (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True) or (tmp_path / rel).write_bytes(data)
    write("sch/Sheet1.esch2", b"a\r\n")
    write("pcb/demo.epcb2", b"b\n")
    write(".hidden/x", b"hidden")
    write("__pycache__/c.pyc", b"cache")
    write("sch/Sheet1.esch2.bak", b"backup")
    write("sch/notes.tmp", b"tmp")
    write("sch/old~", b"old")
    write("Thumbs.db", b"db")

    raw, count = tree_digest(tmp_path, semantic=False)
    entries = iter_tree_entries(tmp_path)
    assert [rel for rel, _ in entries] == ["pcb/demo.epcb2", "sch/Sheet1.esch2"]
    assert count == 2
    manifest = b"".join(
        f"{rel}\0{hashlib.sha256((tmp_path / rel).read_bytes()).hexdigest()}\n".encode() for rel, _ in entries
    )
    assert raw == hashlib.sha256(manifest).hexdigest()
    assert tree_sha256(tmp_path, semantic=True) == tree_digest(tmp_path, semantic=True)[0]


def test_semantic_file_hash_normalizes_crlf(tmp_path):
    header = tmp_path / "board_pins.h"
    header.write_bytes(CRLF_INPUT)
    assert semantic_file_sha256(header) == VECTOR_A_TRACK_A
    assert raw_file_sha256(header) == VECTOR_A_TRACK_B_CRLF


@pytest.mark.parametrize("suffix", [".png", ".jpg", ".jpeg", ".pdf", ".zip", ".bin", ".elf", ".o", ".a", ".ico"])
def test_binary_whitelist_never_normalizes_newlines(tmp_path, suffix):
    binary = tmp_path / f"x{suffix}"
    binary.write_bytes(b"\r\n")
    assert semantic_file_sha256(binary) == hashlib.sha256(b"\r\n").hexdigest()
