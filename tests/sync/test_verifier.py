"""T2.1 · 双模式固件编译/语法校验器。"""

from __future__ import annotations

import shutil
import sys

import pytest

from src.tools.firmware.verifier import (
    ToolchainUnavailableError,
    resolve_verifier,
    run_verification,
)


def test_syntax_only_passes_on_valid_header(tmp_path):
    header = tmp_path / "board_pins.h"
    header.write_text("#define PIN_STATUS_LED 4\n", encoding="utf-8")
    verifier = resolve_verifier(
        verify_mode="syntax_only",
        verify_cmd=None,
        firmware_project_dir=None,
        header_path=header,
    )
    result = run_verification(verifier, cwd=tmp_path)
    assert verifier.mode == "syntax_only"
    assert result.executed is True and result.passed is True and result.exit_code == 0


def test_syntax_only_fails_on_syntax_error(tmp_path):
    header = tmp_path / "board_pins.h"
    header.write_text("#define PIN_STATUS_LED 4\nthis is not valid C;\n", encoding="utf-8")
    verifier = resolve_verifier(
        verify_mode="syntax_only",
        verify_cmd=None,
        firmware_project_dir=None,
        header_path=header,
    )
    result = run_verification(verifier, cwd=tmp_path)
    assert result.executed is True and result.passed is False and result.exit_code != 0
    assert result.log_excerpt


def test_custom_verify_cmd_overrides_default(tmp_path):
    header = tmp_path / "board_pins.h"
    header.write_text("#define PIN_STATUS_LED 4\n", encoding="utf-8")
    verifier = resolve_verifier(
        verify_mode="auto",
        verify_cmd=f'"{sys.executable}" -c "import sys; sys.exit(0)"',
        firmware_project_dir=None,
        header_path=header,
    )
    result = run_verification(verifier, cwd=tmp_path)
    assert result.passed is True and sys.executable in result.command


def test_auto_without_idf_py_is_exit12(tmp_path):
    header = tmp_path / "board_pins.h"
    header.write_text("#define PIN_STATUS_LED 4\n", encoding="utf-8")
    with pytest.raises(ToolchainUnavailableError) as excinfo:
        resolve_verifier(
            verify_mode="auto",
            verify_cmd=None,
            firmware_project_dir=tmp_path,
            header_path=header,
            env={"PATH": str(tmp_path / "empty")},
        )
    assert excinfo.value.exit_code == 12


def test_idf_build_command_targets_isolated_build_tmp(tmp_path, monkeypatch):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_idf = fake_bin / ("idf.py.cmd" if sys.platform == "win32" else "idf.py")
    fake_idf.write_text("@echo off\n" if sys.platform == "win32" else "#!/bin/sh\nexit 0\n", encoding="utf-8")
    monkeypatch.setattr(
        "src.tools.firmware.verifier.shutil.which",
        lambda name, path=None: str(fake_idf) if name == "idf.py" else shutil.which(name, path=path),
    )
    verifier = resolve_verifier(
        verify_mode="auto",
        verify_cmd=None,
        firmware_project_dir=tmp_path / "fw",
        header_path=tmp_path / "fw" / "board_pins.h",
        build_tmp=tmp_path / "snap" / "build_tmp",
    )
    assert verifier.mode == "idf_build"
    assert "-B" in verifier.command
    assert str(tmp_path / "snap" / "build_tmp") in verifier.command
    assert verifier.command[-1] == "build"
