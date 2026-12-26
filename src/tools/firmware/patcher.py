"""``board_pins.h`` 最小侵入式 Unified Diff 补丁生成器（``docs/INTERFACES.md`` §6）。

只替换目标宏行内的引脚编号数字 token（保持括号、``GPIO_NUM_`` 前缀、对齐空白与行尾注释），
其他宏、条件编译块与注释一律不动。
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..contract.errors import InvalidArgumentError
from .parser import HeaderDocument, MacroDefinition, parse_header_text

MAX_GPIO = 48
_HUNK_RE = re.compile(r"^@@ ")


@dataclass(frozen=True)
class MacroChange:
    """一条宏值替换记录。"""

    macro: str
    old_value: int
    new_value: int
    style: str | None
    line: int
    old_line: str
    new_line: str


@dataclass(frozen=True)
class HeaderPatch:
    """一个头文件的最小侵入补丁结果。"""

    file: str
    path: Path | None
    original_text: str
    patched_text: str
    unified_diff: str
    hunks_count: int
    changes: tuple[MacroChange, ...]
    has_bom: bool = False

    def to_data_dict(self) -> dict[str, Any]:
        """``FilePatch`` 输出（``sync.data.patches[]``）。"""
        return {
            "file": self.file,
            "unified_diff": self.unified_diff,
            "hunks_count": self.hunks_count,
        }


def build_header_patch(
    header: HeaderDocument,
    updates: Mapping[str, int],
    *,
    display_file: str,
    path: Path | None = None,
    has_bom: bool | None = None,
) -> HeaderPatch:
    """按 ``macro -> new_value`` 生成头文件补丁（纯计算，不写盘）。"""
    if not updates:
        return HeaderPatch(
            file=display_file,
            path=path if path is not None else header.path,
            original_text=header.text,
            patched_text=header.text,
            unified_diff="",
            hunks_count=0,
            changes=(),
            has_bom=bool(has_bom) if has_bom is not None else False,
        )

    by_name = header.by_name()
    lines = header.text.splitlines()
    changes: list[MacroChange] = []
    seen_macros: set[str] = set()
    for macro_name, raw_value in updates.items():
        if macro_name in seen_macros:
            raise InvalidArgumentError(f"重复的宏补丁请求：{macro_name!r}。", macro=macro_name)
        seen_macros.add(macro_name)
        if isinstance(raw_value, bool) or not isinstance(raw_value, int):
            raise InvalidArgumentError(
                f"宏 {macro_name} 的新引脚值必须是整数，实际为 {raw_value!r}。", macro=macro_name
            )
        if raw_value < 0 or raw_value > MAX_GPIO:
            raise InvalidArgumentError(
                f"宏 {macro_name} 的新引脚值超出 ESP32-S3 范围 0~{MAX_GPIO}：{raw_value}。",
                macro=macro_name,
                value=raw_value,
            )
        definition = by_name.get(macro_name)
        if (
            definition is None
            or not definition.is_pin_macro
            or definition.value is None
            or definition.value < 0
            or definition.value > MAX_GPIO
        ):
            raise InvalidArgumentError(
                f"头文件中找不到可解析的引脚宏 {macro_name!r}。", macro=macro_name
            )
        if definition.value == raw_value:
            continue
        changes.append(_replace_macro(definition, raw_value, lines))

    if not changes:
        return HeaderPatch(
            file=display_file,
            path=path if path is not None else header.path,
            original_text=header.text,
            patched_text=header.text,
            unified_diff="",
            hunks_count=0,
            changes=(),
            has_bom=bool(has_bom) if has_bom is not None else False,
        )

    changes.sort(key=lambda item: item.line)
    patched_text = header.newline.join(lines)
    if header.text.endswith(("\n", "\r")):
        patched_text += header.newline
    old_lines = header.text.splitlines()
    diff_lines = list(
        difflib.unified_diff(
            old_lines,
            lines,
            fromfile=f"a/{display_file}",
            tofile=f"b/{display_file}",
            lineterm="",
        )
    )
    unified_diff = "\n".join(diff_lines) + ("\n" if diff_lines else "")
    hunks_count = sum(1 for line in diff_lines if _HUNK_RE.match(line))
    return HeaderPatch(
        file=display_file,
        path=path if path is not None else header.path,
        original_text=header.text,
        patched_text=patched_text,
        unified_diff=unified_diff,
        hunks_count=hunks_count,
        changes=tuple(changes),
        has_bom=bool(has_bom) if has_bom is not None else False,
    )


def _replace_macro(
    definition: MacroDefinition, new_value: int, lines: list[str]
) -> MacroChange:
    assert definition.value_start is not None and definition.value_end is not None
    index = definition.line - 1
    if index < 0 or index >= len(lines):  # pragma: no cover - 解析器行号一致，防御
        raise InvalidArgumentError(
            f"宏 {definition.name} 的行号 {definition.line} 超出头文件范围。",
            macro=definition.name,
        )
    old_line = lines[index]
    new_line = (
        old_line[: definition.value_start]
        + str(new_value)
        + old_line[definition.value_end :]
    )
    lines[index] = new_line
    return MacroChange(
        macro=definition.name,
        old_value=int(definition.value),
        new_value=new_value,
        style=definition.style,
        line=definition.line,
        old_line=old_line,
        new_line=new_line,
    )


def apply_text_patch(header: HeaderDocument, patch: HeaderPatch) -> HeaderDocument:
    """按已知补丁文本重新解析为新的 ``HeaderDocument``（用于写后复核）。"""
    return parse_header_text(patch.patched_text, source=patch.path)
