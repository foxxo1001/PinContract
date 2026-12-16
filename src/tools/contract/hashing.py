"""双轨 SHA-256 实现（``docs/INTERFACES.md`` §3.2 逐字节对齐）。

- **轨道 A · 语义基线哈希**：文本文件先做换行归一化（``\\r\\n`` 与孤立 ``\\r`` → ``\\n``），
  二进制文件按原始字节；用于 ``pin_contract.yaml`` 的 ``baseline.hashes``。
- **轨道 B · 原始字节完整性哈希**：任何文件一律按磁盘原始字节，用于零写入断言、
  快照 ``manifest.json`` 与回滚验签。

本模块的测试向量来自文档 §3.2（CRLF/LF 区分、键序无关的
``contract_content_sha256``），实现必须逐字节命中。
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

#: 二进制白名单扩展名（§3.2 轨道 A 判定）
BINARY_EXTENSIONS = frozenset(
    {".png", ".jpg", ".jpeg", ".pdf", ".zip", ".bin", ".elf", ".o", ".a", ".ico"}
)

#: 递归遍历时忽略的目录名（除此之外以 ``.`` 开头的目录/文件也一律忽略）
IGNORED_DIR_NAMES = frozenset({"__pycache__", "node_modules"})

#: 递归遍历时忽略的文件名
IGNORED_FILE_NAMES = frozenset({"Thumbs.db"})

#: 递归遍历时忽略的后缀（备份/临时文件）
IGNORED_FILE_SUFFIXES = (".bak", ".tmp", "~")

#: ``contract_content_sha256`` 需要剔除的易变元数据键（§3.2 第 4 条）
VOLATILE_BASELINE_KEYS = ("confirmed_at", "confirmed_by", "hashes")


def sha256_hex(data: bytes) -> str:
    """返回原始字节的 SHA-256（小写 64 位十六进制）。"""
    return hashlib.sha256(data).hexdigest()


def is_binary_content(data: bytes, suffix: str = "") -> bool:
    """按 §3.2 判定二进制文件：含 NUL 字节或扩展名属于二进制白名单。"""
    return b"\x00" in data or suffix.lower() in BINARY_EXTENSIONS


def normalize_newlines(data: bytes) -> bytes:
    """把 ``\\r\\n`` 与孤立 ``\\r`` 统一为 ``\\n``。"""
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def semantic_bytes_sha256(data: bytes, suffix: str = "") -> str:
    """轨道 A：二进制按原始字节，文本做换行归一化后取 SHA-256。"""
    if is_binary_content(data, suffix):
        return sha256_hex(data)
    return sha256_hex(normalize_newlines(data))


def semantic_file_sha256(path: Path) -> str:
    """轨道 A 文件哈希（LF 归一化）。"""
    file_path = Path(path)
    return semantic_bytes_sha256(file_path.read_bytes(), file_path.suffix)


def raw_file_sha256(path: Path) -> str:
    """轨道 B 文件哈希（磁盘原始字节，不做任何归一化）。"""
    return sha256_hex(Path(path).read_bytes())


def utf8_sort_key(value: str) -> bytes:
    """UTF-8 字节序排序键（文档要求按 UTF-8 字节序升序）。"""
    return value.encode("utf-8")


def utf8_sorted(values: Iterable[str]) -> list[str]:
    """按 UTF-8 字节序升序排序。"""
    return sorted(values, key=utf8_sort_key)


def iter_tree_entries(root: Path) -> tuple[tuple[str, Path], ...]:
    """递归列出纳入哈希的常规文件，返回 ``(相对 POSIX 路径, 绝对路径)`` 升序序列。"""
    root_path = Path(root)
    entries: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root_path):
        dirnames[:] = sorted(name for name in dirnames if not _is_ignored_dir(name))
        for filename in sorted(filenames):
            if _is_ignored_file(filename):
                continue
            full_path = Path(dirpath) / filename
            if not full_path.is_file():
                continue
            relative = full_path.relative_to(root_path).as_posix()
            entries.append((relative, full_path))
    entries.sort(key=lambda item: utf8_sort_key(item[0]))
    return tuple(entries)


def tree_digest(root: Path, *, semantic: bool) -> tuple[str, int]:
    """按 §3.2 第 3 条聚合目录树哈希，返回 ``(sha256, 文件数)``。

    聚合格式：每行 ``<rel_posix_path>\\0<file_sha256>\\n``，对整段清单 UTF-8 字节流取 SHA-256。
    """
    digest = hashlib.sha256()
    entries = iter_tree_entries(root)
    for relative, full_path in entries:
        if semantic:
            file_hash = semantic_file_sha256(full_path)
        else:
            file_hash = raw_file_sha256(full_path)
        digest.update(f"{relative}\0{file_hash}\n".encode())
    return digest.hexdigest(), len(entries)


def tree_sha256(root: Path, *, semantic: bool = True) -> str:
    """目录树聚合哈希（``semantic=True`` 为轨道 A）。"""
    return tree_digest(root, semantic=semantic)[0]


def tree_file_count(root: Path) -> int:
    """目录树纳入哈希的文件数。"""
    return len(iter_tree_entries(root))


def canonical_json_dumps(value: Any) -> str:
    """规范 JSON：UTF-8、``sort_keys``、``separators=(",", ":")``、``ensure_ascii=False``。"""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def canonical_json_sha256(value: Any) -> str:
    """规范 JSON 的 SHA-256。"""
    return sha256_hex(canonical_json_dumps(value).encode("utf-8"))


def contract_content_projection(contract: Mapping[str, Any]) -> dict[str, Any]:
    """``contract_content_sha256`` 的规范投影（§3.2 第 4 条）。

    1. 深拷贝后删除 ``baseline.confirmed_at`` / ``baseline.confirmed_by`` /
       ``baseline.hashes``；
    2. ``locked_pins`` / ``power_nets`` / ``signals[].hw.endpoints`` 按 UTF-8 字典序升序，
       ``signals`` 按 ``id`` 升序。
    """
    document: dict[str, Any] = copy.deepcopy(dict(contract))

    baseline = document.get("baseline")
    if isinstance(baseline, dict):
        for key in VOLATILE_BASELINE_KEYS:
            baseline.pop(key, None)

    for key in ("locked_pins", "power_nets"):
        value = document.get(key)
        if isinstance(value, list):
            document[key] = utf8_sorted(str(item) for item in value)

    signals = document.get("signals")
    if isinstance(signals, list):
        normalized_signals: list[Any] = []
        for signal in signals:
            if isinstance(signal, dict):
                hw = signal.get("hw")
                if isinstance(hw, dict):
                    endpoints = hw.get("endpoints")
                    if isinstance(endpoints, list):
                        hw["endpoints"] = utf8_sorted(str(item) for item in endpoints)
            normalized_signals.append(signal)
        normalized_signals.sort(
            key=lambda item: utf8_sort_key(str(item.get("id", "")))
            if isinstance(item, dict)
            else b""
        )
        document["signals"] = normalized_signals

    return document


def contract_content_sha256(contract: Mapping[str, Any]) -> str:
    """``baseline.hashes.contract_content_sha256`` 的确定性计算。"""
    return canonical_json_sha256(contract_content_projection(contract))


def _is_ignored_dir(name: str) -> bool:
    return name.startswith(".") or name in IGNORED_DIR_NAMES


def _is_ignored_file(name: str) -> bool:
    return (
        name.startswith(".")
        or name in IGNORED_FILE_NAMES
        or name.endswith(IGNORED_FILE_SUFFIXES)
    )
