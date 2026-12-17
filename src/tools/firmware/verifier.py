"""固件编译/语法校验器（``docs/INTERFACES.md`` §2.2 / §5.4 双模式）。

- ``idf_build``：``idf.py -C <firmware_project_dir> -B <build_tmp> build``（构建输出隔离在事务目录）；
- ``syntax_only``：``gcc/clang -fsyntax-only`` 头文件语法校验（不产出目标文件）；
- ``auto``：优先 ``idf_build``，无 ``idf.py`` 时返回 ``Exit 12``（除非显式传 ``syntax_only``）。
- ``verify_cmd``：自定义命令覆盖默认命令。
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..contract.errors import InvalidArgumentError
from ..errors import ToolError
from ..exit_codes import TOOLCHAIN_UNAVAILABLE

VERIFY_MODES = ("auto", "idf_build", "syntax_only")
LOG_EXCERPT_LIMIT = 4000
DEFAULT_TIMEOUT_SECONDS = 600


class ToolchainUnavailableError(ToolError):
    """固件编译/语法验证工具链不可用（``Exit 12``）。"""

    exit_code = TOOLCHAIN_UNAVAILABLE
    code = "TOOLCHAIN_UNAVAILABLE"


@dataclass(frozen=True)
class VerificationResult:
    """一次编译/语法校验的结果（写入 ``compile_verification`` / ``fw_verification``）。"""

    executed: bool
    mode: str
    command: str
    exit_code: int
    passed: bool
    log_excerpt: str

    def to_data_dict(self) -> dict[str, Any]:
        return {
            "executed": self.executed,
            "mode": self.mode,
            "command": self.command,
            "exit_code": self.exit_code,
            "passed": self.passed,
            "log_excerpt": self.log_excerpt,
        }


@dataclass(frozen=True)
class ResolvedVerifier:
    """预检后确定的校验方式（在写入任何文件前调用 :func:`resolve_verifier`）。"""

    mode: str
    command: Sequence[str] | None = None
    shell_command: str | None = None
    argv_display: str = ""


def resolve_verifier(
    *,
    verify_mode: str,
    verify_cmd: str | None,
    firmware_project_dir: Path | None,
    header_path: Path,
    build_tmp: Path | None = None,
    stub_include_dir: Path | None = None,
    env: dict[str, str] | None = None,
) -> ResolvedVerifier:
    """解析并预检工具链可用性；不可用即抛 ``Exit 12``（此时尚未写盘）。"""
    if verify_mode not in VERIFY_MODES:
        raise InvalidArgumentError(
            f"--verify-mode 必须属于 {list(VERIFY_MODES)}，实际为 {verify_mode!r}。",
            verify_mode=verify_mode,
        )
    environment = os.environ if env is None else env

    if verify_cmd is not None and verify_cmd.strip():
        command = verify_cmd.strip()
        mode = verify_mode if verify_mode in ("idf_build", "syntax_only") else (
            "idf_build" if "idf.py" in command else "syntax_only"
        )
        return ResolvedVerifier(mode=mode, shell_command=command, argv_display=command)

    mode = verify_mode
    if mode == "auto":
        idf = shutil.which("idf.py", path=environment.get("PATH"))
        if idf is None:
            raise ToolchainUnavailableError(
                "未找到 idf.py；请安装 ESP-IDF 或显式传 --verify-mode syntax_only / --verify-cmd。"
            )
        mode = "idf_build"

    if mode == "idf_build":
        if firmware_project_dir is None:
            raise ToolchainUnavailableError(
                "baseline.firmware_project_dir 缺失，无法执行 idf.py build。"
            )
        idf = shutil.which("idf.py", path=environment.get("PATH"))
        if idf is None:
            raise ToolchainUnavailableError(
                "未找到 idf.py；请安装 ESP-IDF 或显式传 --verify-mode syntax_only。"
            )
        argv = [
            idf,
            "-C",
            str(Path(firmware_project_dir)),
            "-B",
            str(Path(build_tmp) if build_tmp is not None else Path(firmware_project_dir) / "build_tmp"),
            "build",
        ]
        return ResolvedVerifier(mode="idf_build", command=argv, argv_display=" ".join(argv))

    compiler = _find_c_compiler(environment)
    if compiler is None:
        raise ToolchainUnavailableError(
            "未找到 gcc/clang，无法执行 syntax_only 头文件语法校验。"
        )
    argv = [compiler, "-x", "c", "-std=c11", "-fsyntax-only"]
    if stub_include_dir is not None and Path(stub_include_dir).is_dir():
        argv.extend(["-I", str(Path(stub_include_dir))])
    argv.append(str(Path(header_path)))
    return ResolvedVerifier(mode="syntax_only", command=argv, argv_display=" ".join(argv))


def run_verification(
    verifier: ResolvedVerifier,
    *,
    cwd: Path | None,
    env: dict[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> VerificationResult:
    """执行已解析的校验命令，返回结构化结果（调用方据 ``passed`` 决定回滚）。"""
    if verifier.shell_command is not None:
        completed = _run(
            verifier.shell_command,
            shell=True,
            cwd=cwd,
            env=env,
            timeout=timeout,
        )
    elif verifier.command is not None:
        completed = _run(list(verifier.command), shell=False, cwd=cwd, env=env, timeout=timeout)
    else:  # pragma: no cover - resolve_verifier 必填其一
        raise ToolchainUnavailableError("校验器未解析出可执行命令。")
    passed = completed["returncode"] == 0
    return VerificationResult(
        executed=True,
        mode=verifier.mode,
        command=verifier.argv_display,
        exit_code=int(completed["returncode"]),
        passed=passed,
        log_excerpt=_excerpt(completed["stdout"], completed["stderr"]),
    )


def _find_c_compiler(env: dict[str, str]) -> str | None:
    for name in ("gcc", "clang", "cc"):
        found = shutil.which(name, path=env.get("PATH"))
        if found:
            return found
    return None


def _run(
    command: str | list[str],
    *,
    shell: bool,
    cwd: Path | None,
    env: dict[str, str] | None,
    timeout: float,
) -> dict[str, Any]:
    run_env = dict(os.environ if env is None else env)
    try:
        completed = subprocess.run(
            command,
            shell=shell,
            cwd=str(cwd) if cwd is not None else None,
            env=run_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ToolchainUnavailableError(
            "校验命令可执行文件不存在。", command=str(command), os_error=str(exc)
        ) from exc
    except subprocess.TimeoutExpired as exc:
        return {
            "returncode": 124,
            "stdout": exc.stdout or "",
            "stderr": (exc.stderr or "") + f"\n校验命令超时（>{timeout}s）。",
        }
    return {
        "returncode": completed.returncode,
        "stdout": completed.stdout or "",
        "stderr": completed.stderr or "",
    }


def _excerpt(stdout: str, stderr: str) -> str:
    combined = "\n".join(part for part in (stdout.strip(), stderr.strip()) if part)
    if len(combined) <= LOG_EXCERPT_LIMIT:
        return combined
    return combined[-LOG_EXCERPT_LIMIT:]
