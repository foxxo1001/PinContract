"""计划缓存与事务快照的落点解析（``docs/INTERFACES.md`` §5.4）。

两类目录都必须与 §1.1 的受保护制品路径集合**完全隔离**：

- **事务快照根**（写入事务用）：工作区根 ``.pincontract_snapshots/`` → ``PINCONTRACT_SNAPSHOT_DIR``
  → 系统缓存 ``<LOCALAPPDATA|XDG_CACHE_HOME>/PinContract/snapshots/<contract_bucket>/``；
  任一候选与受保护路径重叠即顺延，后两者重叠直接 ``Exit 10``（``PROTECTED_CACHE_PATH``）。
- **计划缓存根**（``remap`` 预览 / ``sync`` 委托计划用）：``PINCONTRACT_PLAN_CACHE_DIR``（仅绝对路径）
  → 系统缓存 ``%LOCALAPPDATA%/PinContract/plans/`` 或 ``${XDG_CACHE_HOME:-$HOME/.cache}/pincontract/plans/``。
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

from ..contract.paths import ProtectedPathSet, to_posix

SNAPSHOT_DIR_NAME = ".pincontract_snapshots"
SNAPSHOT_ENV_VAR = "PINCONTRACT_SNAPSHOT_DIR"
PLAN_CACHE_ENV_VAR = "PINCONTRACT_PLAN_CACHE_DIR"
SYSTEM_CACHE_DIR_NAME = "PinContract"

_GitTopLevelRunner = Callable[[Path], Path | None]


def contract_bucket(contract_path: Path | str) -> str:
    """``sha256(realpath(contract_path).as_posix())`` 的前 12 位十六进制。"""
    import hashlib

    resolved = Path(contract_path).resolve()
    return hashlib.sha256(resolved.as_posix().encode("utf-8")).hexdigest()[:12]


def is_unambiguous_absolute(value: str) -> bool:
    """判定环境变量值是否为**当前平台语义下**无歧义的绝对路径。

    Windows 上未指定驱动器的 ``\\out`` 与驱动器相对路径 ``D:out`` 均不合格；
    ``pathlib`` 在 Windows 与 POSIX 上对这两类都判定为非绝对，故直接以 ``Path.is_absolute`` 为准。
    """
    text = value.strip()
    if not text:
        return False
    return Path(text).is_absolute()


def workspace_root(cwd: Path, *, git_toplevel: _GitTopLevelRunner | None = None) -> Path:
    """工作区根目录：``cwd`` 所在 Git 工作树的顶层；不在 Git 工作树内时退回 ``cwd``。"""
    base = Path(cwd).resolve()
    runner = git_toplevel or _git_toplevel
    try:
        top = runner(base)
    except Exception:  # noqa: BLE001 - git 不可用/超时均按「不在工作树内」处理
        top = None
    if top is None:
        return base
    return Path(top).resolve()


def system_cache_base(env: Mapping[str, str] | None = None) -> Path:
    """系统级用户缓存根：Windows 取 ``%LOCALAPPDATA%``（缺省回退 ``%TEMP%``），否则 XDG。"""
    environment = os.environ if env is None else env
    if _is_windows(environment):
        local = environment.get("LOCALAPPDATA")
        if local:
            return Path(local)
        temp = environment.get("TEMP") or environment.get("TMP")
        if temp:
            return Path(temp)
        home = environment.get("USERPROFILE") or environment.get("HOME")
        return Path(home) if home else Path.home()
    xdg = environment.get("XDG_CACHE_HOME")
    if xdg:
        return Path(xdg)
    home = environment.get("HOME") or environment.get("USERPROFILE")
    return (Path(home) if home else Path.home()) / ".cache"


def system_snapshot_root(contract_path: Path, env: Mapping[str, str] | None = None) -> Path:
    return system_cache_base(env) / SYSTEM_CACHE_DIR_NAME / "snapshots" / contract_bucket(contract_path)


def system_plan_cache_root(env: Mapping[str, str] | None = None) -> Path:
    return system_cache_base(env) / SYSTEM_CACHE_DIR_NAME / "plans"


def resolve_snapshot_root(
    *,
    contract_path: Path,
    protected: ProtectedPathSet,
    cwd: Path,
    env: Mapping[str, str] | None = None,
    git_toplevel: _GitTopLevelRunner | None = None,
) -> Path:
    """按 §5.4 顺序解析事务快照根目录，并对受保护路径做硬拦截（零写入）。"""
    from ..contract.errors import ProtectedCachePathError

    environment = os.environ if env is None else env

    workspace_candidate = workspace_root(cwd, git_toplevel=git_toplevel) / SNAPSHOT_DIR_NAME
    if protected.find_overlap(workspace_candidate) is None:
        return workspace_candidate

    configured = environment.get(SNAPSHOT_ENV_VAR)
    if configured:
        if not is_unambiguous_absolute(configured):
            raise ProtectedCachePathError(
                f"{SNAPSHOT_ENV_VAR} 仅接受绝对路径。",
                value=configured,
            )
        configured_root = Path(configured)
        if protected.find_overlap(configured_root) is None:
            return configured_root
        raise ProtectedCachePathError(
            "配置的快照目录与受保护制品路径重叠，拒绝执行且零写入。",
            value=configured,
            protected_entry=protected.find_overlap(configured_root).as_posix() if protected.find_overlap(configured_root) else None,
        )

    cache_root = system_snapshot_root(contract_path, environment)
    if protected.find_overlap(cache_root) is None:
        return cache_root
    raise ProtectedCachePathError(
        "系统缓存快照目录与受保护制品路径重叠，拒绝执行且零写入。",
        value=to_posix(cache_root),
    )


def resolve_plan_cache_dir(env: Mapping[str, str] | None = None) -> Path:
    """解析计划缓存根目录（预览与执行共用）。环境变量为相对路径时抛 ``Exit 10``。"""
    from ..contract.errors import InvalidArgumentError

    environment = os.environ if env is None else env
    configured = environment.get(PLAN_CACHE_ENV_VAR)
    if configured:
        if not is_unambiguous_absolute(configured):
            raise InvalidArgumentError(
                f"{PLAN_CACHE_ENV_VAR} 仅接受绝对路径，拒绝使用相对或驱动器相对路径。",
                value=configured,
            )
        return Path(configured.strip())
    return system_plan_cache_root(environment)


def plan_cache_file(cache_dir: Path, contract_path: Path, plan_id: str) -> Path:
    """``<PLAN_CACHE_DIR>/<contract_bucket>/<plan_id>.json``。"""
    return Path(cache_dir) / contract_bucket(contract_path) / f"{plan_id}.json"


def _git_toplevel(cwd: Path) -> Path | None:
    result = subprocess.run(
        ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if result.returncode != 0:
        return None
    output = (result.stdout or "").strip()
    return Path(output) if output else None


def _is_windows(env: Mapping[str, str]) -> bool:
    return os.name == "nt" or bool(re.match(r"^[A-Za-z]:[\\/]", env.get("LOCALAPPDATA", "") or ""))
