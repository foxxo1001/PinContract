"""pytest 公共夹具。

仓库根由 ``pyproject.toml`` 的 ``pythonpath`` 加入 ``sys.path``，因此用例以 ``src.*`` 导入被测包、
以 ``tests.support`` 导入进程外复核工具。
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


class CliResult:
    """一次 ``pincontract`` 子进程调用的完整结果。"""

    def __init__(self, argv: list[str], returncode: int, stdout: str, stderr: str) -> None:
        self.argv = argv
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr

    def json(self) -> dict:
        import json

        return json.loads(self.stdout)


@pytest.fixture
def run_cli(tmp_path: Path):
    """在 ``tmp_path`` 下以子进程方式运行 ``pincontract``（走 ``python -m src`` 同一入口）。"""

    def _run(*args: str, env: dict[str, str] | None = None, cwd: Path | None = None) -> CliResult:
        merged_env = dict(os.environ)
        merged_env["PYTHONIOENCODING"] = "utf-8"
        merged_env["PYTHONUTF8"] = "1"
        # 仓库根是 src 包根：子进程从任意 cwd 都能以 `python -m src` 进入同一 CLI 入口。
        merged_env["PYTHONPATH"] = str(REPO_ROOT) + (
            os.pathsep + merged_env["PYTHONPATH"] if merged_env.get("PYTHONPATH") else ""
        )
        merged_env.pop("PINCONTRACT_PLAN_CACHE_DIR", None)
        merged_env.pop("PINCONTRACT_SNAPSHOT_DIR", None)
        if env:
            merged_env.update(env)
        completed = subprocess.run(
            [sys.executable, "-m", "src", *args],
            cwd=str(cwd or tmp_path),
            env=merged_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
            check=False,
        )
        return CliResult(list(args), completed.returncode, completed.stdout, completed.stderr)

    return _run


@pytest.fixture
def no_git(monkeypatch):
    """测试机若处于 Git 工作树内也不影响：所有落点解析都显式注入「不在工作树内」。"""
    monkeypatch.setenv("PINCONTRACT_TEST_NO_GIT", "1")


def repo_path(*parts: str) -> Path:
    return REPO_ROOT.joinpath(*parts)


def skip_unless_eda() -> None:
    """真实 EDA 用例的统一开关：未显式开启则跳过。"""
    import shutil

    if os.environ.get("PINCONTRACT_RUN_EDA") != "1":
        pytest.skip("需要真实 lceda-pro：设置 PINCONTRACT_RUN_EDA=1 后运行")
    binary = os.environ.get("LCEDA_PRO_BIN") or shutil.which("lceda-pro")
    if not binary or not Path(binary).is_file():
        pytest.skip("未找到 lceda-pro：请设置 LCEDA_PRO_BIN")


def argv_of(items: Sequence[str]) -> str:
    return " ".join(items)
