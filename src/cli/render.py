"""``--format markdown`` 报告渲染：把统一包络渲染成人类可读的 Markdown。

只做「展示」，不改变任何确定性结论：严重度、规则命中、退出码与 ``writes_performed`` 原样呈现。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

_CELL_INLINE_LIMIT = 160


def render_markdown(envelope: Mapping[str, Any]) -> str:
    """把 ``pincontract`` 统一包络渲染为 Markdown 报告。"""
    command = str(envelope.get("command"))
    lines = [
        f"# pincontract {command}",
        "",
        "| 字段 | 值 |",
        "| :--- | :--- |",
        f"| status | `{envelope.get('status')}` |",
        f"| exit_code | `{envelope.get('exit_code')}` |",
        f"| writes_performed | `{str(envelope.get('writes_performed')).lower()}` |",
        f"| timestamp | `{envelope.get('timestamp')}` |",
        f"| duration_ms | `{envelope.get('duration_ms')}` |",
    ]
    exported = envelope.get("report_exported_to")
    if exported:
        lines.append(f"| report_exported_to | `{exported}` |")

    error = envelope.get("error")
    if isinstance(error, Mapping):
        lines += ["", "## error", "", f"- code: `{error.get('code')}`", f"- message: {error.get('message')}"]
        details = error.get("details")
        if isinstance(details, Mapping) and details:
            lines += ["", _table([{"key": key, "value": _inline(value)} for key, value in details.items()])]

    data = envelope.get("data")
    if isinstance(data, Mapping) and data:
        for key in _ordered_keys(command, data):
            if key not in data:
                continue
            lines += ["", f"## {key}"]
            lines += _render_value(data[key], heading=key)

    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------- 键顺序
def _ordered_keys(command: str, data: Mapping[str, Any]) -> list[str]:
    preferred = {
        "audit": ["summary", "signal_states", "findings", "baseline_ref", "file_hashes_before", "file_hashes_after"],
        "guardrail": [
            "decision", "evaluated_target", "blocked_by", "alternatives",
            "clarification_questions", "file_hashes_before", "file_hashes_after",
        ],
        "sync": [
            "mode", "changes", "conflicts", "clarification_questions", "patches", "compile_verification",
            "delegated_plans", "delegated_plan_failures", "baseline_updated", "snapshot",
            "file_hashes_before", "file_hashes_after",
        ],
        "remap": [
            "mode", "plan_id", "plan_file", "plan", "conflicts", "guardrail_result", "eda_execution",
            "fw_verification", "baseline_updated", "snapshot", "file_hashes_before", "file_hashes_after",
        ],
        "init": [
            "contract_path", "overwritten", "signals_bound", "unmatched_hw_pins", "unmatched_fw_macros",
            "baseline_hashes", "snapshot", "file_hashes_before", "file_hashes_after",
        ],
        "unknown": ["raw_subcommand", "valid_subcommands"],
    }.get(command)
    keys = [key for key in preferred or [] if key in data]
    keys.extend(key for key in data if key not in keys)
    return keys


# ---------------------------------------------------------------------- 取值渲染
def _render_value(value: Any, *, heading: str, level: int = 2) -> list[str]:
    if value is None:
        return ["`null`"]
    if isinstance(value, Mapping):
        return _render_mapping(value, heading=heading, level=level)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return _render_sequence(list(value), heading=heading, level=level)
    return [f"`{_inline(value)}`"]


def _render_mapping(value: Mapping[str, Any], *, heading: str, level: int) -> list[str]:
    if all(not isinstance(item, (Mapping, list, tuple)) for item in value.values()):
        return [_table([{"key": key, "value": _inline(item)} for key, item in value.items()])]
    lines: list[str] = []
    for key, item in value.items():
        if isinstance(item, str) and item.lstrip().startswith(("@@", "--- ", "+++ ", "diff ")):
            lines += [f"**{key}**", "", "```diff", item.rstrip("\n"), "```", ""]
            continue
        lines += [f"{'#' * (level + 1)} {key}"]
        lines += _render_value(item, heading=f"{heading}.{key}", level=level + 1)
        lines.append("")
    return lines


def _render_sequence(items: list[Any], *, heading: str, level: int) -> list[str]:
    if not items:
        return ["（空）"]
    if all(isinstance(item, Mapping) for item in items):
        lines: list[str] = []
        diffs = [
            (item.get("file"), item.get("unified_diff"))
            for item in items
            if isinstance(item, Mapping) and isinstance(item.get("unified_diff"), str)
        ]
        rows = [{key: value for key, value in item.items() if key != "unified_diff"} for item in items]
        lines.append(_table(rows))
        for file, diff in diffs:
            lines += ["", f"**{file or 'patch'}**", "", "```diff", diff.rstrip("\n"), "```"]
        return lines
    if all(not isinstance(item, (Mapping, list, tuple)) for item in items):
        return [", ".join(f"`{_inline(item)}`" for item in items)]
    lines = []
    for index, item in enumerate(items):
        lines += [f"{'#' * (level + 1)} {heading}[{index}]"]
        lines += _render_value(item, heading=f"{heading}[{index}]", level=level + 1)
    return lines


def _table(rows: Sequence[Mapping[str, Any]]) -> str:
    rows = list(rows)
    if not rows:
        return "（空）"
    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join(":---" for _ in columns) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(row.get(column)) for column in columns) + " |")
    return "\n".join(lines)


def _cell(value: Any) -> str:
    text = _inline(value)
    if len(text) > _CELL_INLINE_LIMIT:
        text = text[:_CELL_INLINE_LIMIT] + "…"
    return text


def _inline(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value.replace("|", "\\|").replace("\r\n", "\n").replace("\n", "<br>")
    if isinstance(value, (Mapping, list, tuple)):
        return "`" + json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("|", "\\|") + "`"
    return str(value)
