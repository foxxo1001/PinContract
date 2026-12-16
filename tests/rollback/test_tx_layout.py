"""T2.2 · 快照根 / 计划缓存落点解析与受保护路径硬拦截（INTERFACES §5.4）。"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from src.tools.contract.errors import InvalidArgumentError, ProtectedCachePathError
from src.tools.contract.paths import ProtectedPathSet
from src.tools.tx.layout import (
    contract_bucket,
    is_unambiguous_absolute,
    plan_cache_file,
    resolve_plan_cache_dir,
    resolve_snapshot_root,
    system_plan_cache_root,
    workspace_root,
)

NO_GIT = lambda _cwd: None


def _system_cache_env(local: Path) -> dict[str, str]:
    """按平台注入系统缓存环境变量（Windows: LOCALAPPDATA；POSIX: XDG_CACHE_HOME）。"""
    return {"LOCALAPPDATA": str(local)} if os.name == "nt" else {"XDG_CACHE_HOME": str(local)}


def _protected(paths: tuple[Path, ...]) -> ProtectedPathSet:
    built = ProtectedPathSet(entries=tuple(Path(p).resolve() for p in paths))
    return built


def test_contract_bucket_is_sha256_of_realpath_first_12(tmp_path):
    contract = tmp_path / "pin_contract.yaml"
    expected = hashlib.sha256(contract.resolve().as_posix().encode("utf-8")).hexdigest()[:12]
    assert contract_bucket(contract) == expected
    assert plan_cache_file(Path("C:/cache"), contract, "0123456789abcdef").as_posix().endswith(
        f"/{expected}/0123456789abcdef.json"
    )


def test_workspace_root_falls_back_to_cwd_outside_git(tmp_path):
    assert workspace_root(tmp_path, git_toplevel=NO_GIT) == tmp_path.resolve()
    assert workspace_root(tmp_path, git_toplevel=lambda _c: tmp_path.parent) == tmp_path.parent


def test_default_snapshot_root_is_workspace_dot_pincontract_snapshots(tmp_path):
    contract = tmp_path / "pin_contract.yaml"
    root = resolve_snapshot_root(
        contract_path=contract, protected=_protected(()), cwd=tmp_path, env={}, git_toplevel=NO_GIT
    )
    assert root == tmp_path.resolve() / ".pincontract_snapshots"


def test_constraints_dir_at_workspace_root_falls_back_to_env(tmp_path):
    """T2.2 验收：``--constraints-dir`` 指向工作区根时，默认候选重叠 → 顺延到环境变量目录。"""
    contract = tmp_path / "proj" / "pin_contract.yaml"
    contract.parent.mkdir()
    env_dir = tmp_path.parent / "snapshots-env"
    root = resolve_snapshot_root(
        contract_path=contract,
        protected=_protected((tmp_path,)),
        cwd=tmp_path,
        env={"PINCONTRACT_SNAPSHOT_DIR": str(env_dir)},
        git_toplevel=NO_GIT,
    )
    assert root == Path(env_dir)


def test_constraints_dir_at_workspace_root_without_env_falls_back_to_system_cache(tmp_path):
    contract = tmp_path / "proj" / "pin_contract.yaml"
    contract.parent.mkdir()
    root = resolve_snapshot_root(
        contract_path=contract,
        protected=_protected((tmp_path,)),
        cwd=tmp_path,
        env=_system_cache_env(tmp_path.parent / "AppData"),
        git_toplevel=NO_GIT,
    )
    assert root == tmp_path.parent / "AppData" / "PinContract" / "snapshots" / contract_bucket(contract)


@pytest.mark.parametrize("bad", ["out/plan-cache", "\\out", "D:out"])
def test_relative_env_values_are_rejected(bad, tmp_path):
    contract = tmp_path / "pin_contract.yaml"
    with pytest.raises(ProtectedCachePathError) as excinfo:
        resolve_snapshot_root(
            contract_path=contract,
            protected=_protected((tmp_path,)),
            cwd=tmp_path,
            env={"PINCONTRACT_SNAPSHOT_DIR": bad},
            git_toplevel=NO_GIT,
        )
    assert excinfo.value.code == "PROTECTED_CACHE_PATH"
    with pytest.raises(InvalidArgumentError) as excinfo:
        resolve_plan_cache_dir({"PINCONTRACT_PLAN_CACHE_DIR": bad})
    assert excinfo.value.code == "INVALID_INPUT_OR_SCHEMA"


def test_env_snapshot_dir_overlapping_protected_is_exit10(tmp_path):
    contract = tmp_path / "pin_contract.yaml"
    firmware = tmp_path / "fw"
    firmware.mkdir()
    with pytest.raises(ProtectedCachePathError) as excinfo:
        resolve_snapshot_root(
            contract_path=contract,
            protected=_protected((tmp_path, firmware)),
            cwd=tmp_path,
            env={"PINCONTRACT_SNAPSHOT_DIR": str(firmware / "nested" / "snapshots")},
            git_toplevel=NO_GIT,
        )
    assert excinfo.value.exit_code == 10


def test_system_cache_overlapping_protected_is_exit10(tmp_path):
    contract = tmp_path / "pin_contract.yaml"
    local = tmp_path / "AppData"
    with pytest.raises(ProtectedCachePathError) as excinfo:
        resolve_snapshot_root(
            contract_path=contract,
            protected=_protected((tmp_path,)),
            cwd=tmp_path,
            env=_system_cache_env(local),
            git_toplevel=NO_GIT,
        )
    assert excinfo.value.exit_code == 10


def test_plan_cache_defaults_to_system_dir_and_accepts_absolute(tmp_path):
    assert resolve_plan_cache_dir({}) == system_plan_cache_root({})
    absolute = tmp_path.resolve() / "plans"
    assert resolve_plan_cache_dir({"PINCONTRACT_PLAN_CACHE_DIR": str(absolute)}) == absolute


def test_blank_env_values_behave_as_unset(tmp_path):
    """空字符串环境变量按「未配置」处理（常见约定），不报错。"""
    contract = tmp_path / "pin_contract.yaml"
    assert resolve_snapshot_root(
        contract_path=contract, protected=_protected(()), cwd=tmp_path,
        env={"PINCONTRACT_SNAPSHOT_DIR": ""}, git_toplevel=NO_GIT,
    ) == tmp_path.resolve() / ".pincontract_snapshots"


def test_unambiguous_absolute_rule():
    assert is_unambiguous_absolute("C:/cache") or is_unambiguous_absolute("/cache")
    assert not is_unambiguous_absolute("\\out")
    assert not is_unambiguous_absolute("D:out")
    assert not is_unambiguous_absolute("relative/x")
