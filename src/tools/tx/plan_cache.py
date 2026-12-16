"""计划缓存（``docs/INTERFACES.md`` §2.3 / §5.4）。

``remap`` 预览计划与 ``sync`` 委托计划持久化在**受保护制品目录树之外**的独立缓存：
``<PLAN_CACHE_DIR>/<contract_bucket>/<plan_id>.json``。预览写入与执行取回共用同一解析函数，
保证同一 ``plan_id`` 在两个阶段指向同一文件。
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..contract.errors import InvalidArgumentError, ProtectedCachePathError
from ..contract.paths import ProtectedPathSet, is_absolute_path, to_posix
from .layout import contract_bucket, plan_cache_file, resolve_plan_cache_dir

PLAN_ID_RE = re.compile(r"^[0-9a-f]{16}$")


def cache_dir_for(
    *,
    contract_path: Path,
    protected: ProtectedPathSet,
    env: Mapping[str, str] | None = None,
) -> Path:
    """解析计划缓存根并按受保护路径集合硬拦截（重叠即 ``Exit 10``，零写入）。"""
    cache_dir = resolve_plan_cache_dir(env)
    bucket_dir = Path(cache_dir) / contract_bucket(contract_path)
    for candidate in (Path(cache_dir), bucket_dir):
        if protected.find_overlap(candidate) is not None:
            raise ProtectedCachePathError(
                "计划缓存目录与受保护制品路径重叠，拒绝执行且零写入。",
                candidate=to_posix(candidate),
                protected_entry=protected.find_overlap(candidate).as_posix(),
            )
    return bucket_dir


def plan_file_for(
    *,
    contract_path: Path,
    plan_id: str,
    protected: ProtectedPathSet,
    env: Mapping[str, str] | None = None,
) -> Path:
    """返回 ``<PLAN_CACHE_DIR>/<contract_bucket>/<plan_id>.json`` 并校验不落入受保护树。"""
    if not PLAN_ID_RE.match(plan_id or ""):
        raise InvalidArgumentError(
            "--plan-id 必须是 16 位小写十六进制计划 ID。", plan_id=plan_id
        )
    bucket_dir = cache_dir_for(contract_path=contract_path, protected=protected, env=env)
    return Path(bucket_dir) / f"{plan_id}.json"


def validate_plan_file_path(
    plan_file: Path | str, protected: ProtectedPathSet
) -> Path:
    """校验显式 ``--plan-file``（相对 CWD 解析）不与受保护制品路径重叠。"""
    candidate = Path(plan_file)
    if not candidate.is_absolute():
        candidate = (Path.cwd() / candidate).resolve()
    protected.check(candidate, cache=True)
    return candidate


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """临时文件 + 同目录原子 ``replace`` 写出 JSON（UTF-8、LF、键序保持）。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(dict(payload), ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink(missing_ok=True)


def read_plan_file(path: Path | str) -> dict[str, Any]:
    """读取并解析计划 JSON（不存在或不是 JSON 对象时抛 ``PLAN_NOT_FOUND`` / ``PLAN_CORRUPT``）。"""
    plan_path = Path(path)
    if not plan_path.is_file():
        raise InvalidArgumentError(
            "找不到计划文件，请先运行预览模式生成计划。", plan_file=to_posix(plan_path)
        )
    try:
        payload = json.loads(plan_path.read_bytes().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidArgumentError(
            "计划文件不是合法的 UTF-8 JSON。", plan_file=to_posix(plan_path), parse_error=str(exc)
        ) from exc
    if not isinstance(payload, dict):
        raise InvalidArgumentError("计划文件顶层必须是 JSON 对象。", plan_file=to_posix(plan_path))
    return payload


__all__ = [
    "PLAN_ID_RE",
    "atomic_write_json",
    "cache_dir_for",
    "contract_bucket",
    "is_absolute_path",
    "plan_cache_file",
    "plan_file_for",
    "read_plan_file",
    "validate_plan_file_path",
]
