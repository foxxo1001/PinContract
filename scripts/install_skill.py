#!/usr/bin/env python3
"""安装 PinContract skill（``.agents/skills/pincontract/``）到目标工程或用户目录。

只分发 ``SKILL.md`` 与 ``references/``；工具脚本不随 skill 目录分发（经 pip 安装 ``pincontract`` 包）。
用法：
    python scripts/install_skill.py --scope project --cwd <project>
    python scripts/install_skill.py --scope user
    python scripts/install_skill.py --scope user --link
    python scripts/install_skill.py --scope user --brand-dirs            # 追加复制到四个宿主品牌目录
    python scripts/install_skill.py --scope user --brand-dirs codex,kimi
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = REPO_ROOT / ".agents" / "skills" / "pincontract"
MANAGED_ENTRIES = ("SKILL.md", "references")
BRAND_DIRS = {
    "codex": ".codex",
    "kimi": ".kimi",
    "zcode": ".zcode",
    "dsh": ".dsh",
}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="安装 PinContract SKILL.md 与 references/（不复制工具脚本）。")
    parser.add_argument("--scope", choices=("user", "project"), default="user", help="安装范围（默认 user）。")
    parser.add_argument("--cwd", default=None, help="--scope project 时的目标工程根目录（默认当前 CWD）。")
    parser.add_argument("--link", action="store_true", default=False, help="创建符号链接而不是复制。")
    parser.add_argument(
        "--brand-dirs",
        nargs="?",
        const="codex,kimi,zcode,dsh",
        default=None,
        metavar="LIST",
        help="追加安装到宿主品牌目录；不带值表示全部四个（codex,kimi,zcode,dsh）。",
    )
    parser.add_argument("--home", default=None, help="覆盖用户主目录（测试用；默认 Path.home()）。")
    return parser.parse_args(argv)


def user_skills_root(home: Path) -> Path:
    """按 Kimi 通用组规则选用户级根：~/.config/agents/skills → ~/.agents/skills（第一个已存在的）。"""
    candidates = [home / ".config" / "agents" / "skills", home / ".agents" / "skills"]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return home / ".agents" / "skills"


def parse_brand_names(value: str | None) -> list[str]:
    if value is None:
        return []
    items: list[str] = []
    for raw in value.split(","):
        name = raw.strip().lower()
        if not name:
            continue
        if name not in BRAND_DIRS:
            raise SystemExit(f"未知宿主品牌目录 {name!r}；可选：{', '.join(BRAND_DIRS)}。")
        if name not in items:
            items.append(name)
    return items


def install_target(target: Path, *, link: bool) -> None:
    """覆盖安装目标目录（安装后只含 SKILL.md 与 references/）。"""
    if target.is_symlink() or target.is_file():
        target.unlink()
    elif target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if link:
        try:
            os.symlink(SOURCE_DIR, target, target_is_directory=True)
        except OSError as exc:
            raise SystemExit(f"创建符号链接失败（{target}）：{exc}") from exc
        return
    target.mkdir(parents=True)
    for entry in MANAGED_ENTRIES:
        source = SOURCE_DIR / entry
        destination = target / entry
        if source.is_dir():
            shutil.copytree(source, destination)
        else:
            shutil.copy2(source, destination)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not (SOURCE_DIR / "SKILL.md").is_file():
        print(json.dumps({"ok": False, "error": f"缺少 skill 源文件：{SOURCE_DIR / 'SKILL.md'}"}, ensure_ascii=False))
        return 1
    home = Path(args.home).resolve() if args.home else Path.home()
    brand_names = parse_brand_names(args.brand_dirs)

    targets: list[Path] = []
    if args.scope == "user":
        targets.append(user_skills_root(home) / "pincontract")
        for name in brand_names:
            targets.append(home / BRAND_DIRS[name] / "skills" / "pincontract")
    else:
        project = Path(args.cwd).resolve() if args.cwd else Path.cwd().resolve()
        targets.append(project / ".agents" / "skills" / "pincontract")
        for name in brand_names:
            targets.append(project / BRAND_DIRS[name] / "skills" / "pincontract")

    installed: list[str] = []
    for target in targets:
        try:
            install_target(target, link=bool(args.link))
        except SystemExit as exc:
            print(json.dumps({"ok": False, "error": str(exc), "installed": installed}, ensure_ascii=False))
            return 1
        installed.append(target.as_posix())
    print(json.dumps({
        "ok": True,
        "scope": args.scope,
        "mode": "link" if args.link else "copy",
        "source": SOURCE_DIR.as_posix(),
        "targets": installed,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
