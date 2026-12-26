#!/usr/bin/env python3
"""检查仓库内全部 Markdown 的相对链接与锚点（T5.0）。

- 只检查本地相对链接：外链（http/https/mailto/ftp）跳过；
- 忽略围栏代码块与行内代码中的伪链接；
- ``file.md#anchor`` 会按 GitHub 标题 slug 规则核对目标标题是否存在；
- 支持 ``git ls-files``（含未跟踪但未忽略文件）与目录遍历两种发现方式。

退出码：0 = 零断链；1 = 存在断链。
"""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".ruff_cache", ".loop-workflow", "tmp", "LiIon-555-Breathing-Light",
}
FENCE_RE = re.compile(r"^(```|~~~)")
INLINE_CODE_RE = re.compile(r"`+[^`]*`+")
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def _strip_code(text: str) -> tuple[str, list[tuple[int, str]]]:
    """去掉围栏代码块与行内代码；同时返回用于锚点提取的标题列表（来自原文）。"""
    lines = text.splitlines()
    headings: list[tuple[int, str]] = []
    kept: list[str] = []
    in_fence = False
    for lineno, line in enumerate(lines, start=1):
        if FENCE_RE.match(line.strip()):
            in_fence = not in_fence
            kept.append("")
            continue
        if in_fence:
            kept.append("")
            continue
        heading_match = HEADING_RE.match(line)
        if heading_match:
            headings.append((lineno, heading_match.group(2)))
        kept.append(INLINE_CODE_RE.sub("", line))
    return "\n".join(kept), headings


def slugify_heading(heading: str) -> str:
    """GitHub 风格标题 slug：小写、去标点（保留字母数字/空格/连字符/下划线）、空格转连字符。"""
    text = INLINE_CODE_RE.sub(lambda m: m.group(0).strip("`"), heading)
    text = text.strip().lower()
    chars: list[str] = []
    for ch in text:
        if ch.isalnum() or ch in (" ", "-", "_"):
            chars.append(ch)
    return "".join(chars).replace(" ", "-")


def anchors_for(path: Path) -> set[str]:
    _text, headings = _strip_code(path.read_text(encoding="utf-8"))
    anchors: set[str] = set()
    counts: dict[str, int] = {}
    for _lineno, heading in headings:
        base = slugify_heading(heading)
        count = counts.get(base, 0)
        counts[base] = count + 1
        anchors.add(base if count == 0 else f"{base}-{count}")
    return anchors


def discover_markdown(root: Path) -> list[Path]:
    try:
        completed = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.md"],
            cwd=str(root),
            capture_output=True,
            timeout=30,
            check=False,
        )
        if completed.returncode == 0 and completed.stdout:
            names = [item for item in completed.stdout.decode("utf-8").split("\0") if item]
            return sorted((root / name).resolve() for name in names if (root / name).is_file())
    except (OSError, subprocess.SubprocessError):
        pass

    found: list[Path] = []
    for path in root.rglob("*.md"):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        found.append(path.resolve())
    return sorted(found)


def check(root: Path) -> list[str]:
    errors: list[str] = []
    anchor_cache: dict[Path, set[str]] = {}
    for md_path in discover_markdown(root):
        rel_md = md_path.relative_to(root).as_posix()
        text = md_path.read_text(encoding="utf-8")
        stripped, _headings = _strip_code(text)
        for match in LINK_RE.finditer(stripped):
            target = match.group(1).strip()
            if not target or SCHEME_RE.match(target):
                continue
            file_part, _, anchor = target.partition("#")
            file_part = unquote(file_part)
            anchor = unquote(anchor)
            if not file_part:
                target_path = md_path
            else:
                target_path = (md_path.parent / file_part).resolve()
                if not target_path.exists():
                    errors.append(f"{rel_md}: broken link target '{target}'")
                    continue
            if anchor:
                if target_path.suffix.lower() != ".md":
                    continue
                if target_path not in anchor_cache:
                    anchor_cache[target_path] = anchors_for(target_path)
                if anchor not in anchor_cache[target_path]:
                    errors.append(f"{rel_md}: broken anchor '{target}' (missing #{anchor})")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查 Markdown 相对链接与锚点。")
    parser.add_argument("--root", default=str(REPO_ROOT), help="仓库根目录（默认脚本上一级）。")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    markdown = discover_markdown(root)
    errors = check(root)
    for error in errors:
        print(f"[BROKEN] {error}")
    print(f"checked {len(markdown)} markdown files; broken links/anchors: {len(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
