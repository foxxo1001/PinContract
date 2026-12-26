"""测试公共辅助：进程外独立的原始字节 SHA-256 采集与夹具落盘。

D3 / D4 要求由**外部验收脚本在 CLI 进程之外**独立复核（INTERFACES §3.2 双层零写入采集责任），
不得只信 CLI 自报的 ``file_hashes_*``——这里的函数就是那把「第二把尺子」。
"""

from __future__ import annotations

import hashlib
import os
import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LOGIC_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "esp32s3_logic"


def sha256_file(path: Path | str) -> str:
    """文件的原始字节 SHA-256（轨道 B，不做任何换行归一化）。"""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree_snapshot(*roots: Path) -> dict[str, str]:
    """采集若干文件/目录树的「绝对 POSIX 路径 -> 原始字节 SHA-256」完整集合（含隐藏项）。

    两个快照字典相等 ⟺ 完整路径集合一致 **且** 每个文件逐字节一致。
    """
    result: dict[str, str] = {}
    for base in roots:
        base_path = Path(base)
        if base_path.is_file():
            result[base_path.as_posix()] = sha256_file(base_path)
            continue
        for dirpath, _dirnames, filenames in os.walk(base_path):
            for name in filenames:
                full = Path(dirpath) / name
                result[full.as_posix()] = sha256_file(full)
    return result


def write_tree(root: Path | str, files: Mapping[str, bytes]) -> Path:
    """按「相对路径 -> 字节」精确落盘一棵目录树（不做换行转换），返回根目录。"""
    for rel, data in files.items():
        target = Path(root) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return Path(root)


def all_files(*roots: Iterable[Path]) -> list[Path]:
    """递归列出全部常规文件（确定性排序）。"""
    found: list[Path] = []
    for base in roots:
        base_path = Path(base)
        if base_path.is_file():
            found.append(base_path)
            continue
        for dirpath, _dirnames, filenames in os.walk(base_path):
            found.extend(Path(dirpath) / name for name in filenames)
    return sorted(found, key=lambda item: item.as_posix())


def repo_path(*parts: str) -> Path:
    """仓库内路径（测试只读访问 ``configs/``、``docs/`` 等真相源）。"""
    return REPO_ROOT.joinpath(*parts)


def copy_fixture(name: str | None = None, dest: Path | str | None = None) -> Path:
    """把仓库内夹具目录按字节复制到临时目录（所有写入只在副本上发生，AGENTS.md §4.1.2）。"""
    source = REPO_ROOT / "tests" / "fixtures" / name if name else LOGIC_FIXTURE
    target = Path(dest) if dest is not None else Path(os.mkdtemp(prefix="pincontract-"))
    shutil.copytree(source, target, dirs_exist_ok=True)
    return target
