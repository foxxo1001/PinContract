"""T1.5 · ``SKILL.md`` v0 结构与 ``scripts/install_skill.py`` 安装行为。"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from tests.support import repo_path

SKILL_MD = repo_path(".agents", "skills", "pincontract", "SKILL.md")
INSTALL_SCRIPT = repo_path("scripts", "install_skill.py")
REQUIRED_SECTIONS = [
    "## 这是什么",
    "## 何时用 / 何时不用",
    "## 前置环境自检",
    "## 工具脚本速查表",
    "## 标准工作流",
    "## 安全规则（硬性）",
    "## 退出码与状态解读",
    "## 追问与确认话术",
    "## 禁止事项",
    "## 字段细节",
]


def test_skill_frontmatter_and_body_contract():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "\r\n" not in text
    assert len(text.splitlines()) <= 350
    assert text.startswith("---\n")
    frontmatter, body = text[4:].split("\n---\n", 1)
    lines = [line for line in frontmatter.splitlines() if line.strip()]
    assert len(lines) == 2
    assert lines[0] == "name: pincontract"
    assert lines[1].startswith("description: ")
    description = lines[1][len("description: "):]
    assert len(description) <= 500
    assert re.search(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", "pincontract")
    headers = re.findall(r"^## .+$", body, re.MULTILINE)
    assert headers == REQUIRED_SECTIONS

    # S5 R1–R5 与 SKILL_SPEC §2.8 逐字一致（规则 + 为什么两列）
    spec = repo_path("docs", "SKILL_SPEC.md").read_text(encoding="utf-8")
    for marker in ("**R1 默认 Dry-Run**", "**R2 写前快照**", "**R3 非法零写入**", "**R4 失败回滚**", "**R5 只在副本上跑、不手写坐标、只经工具写 EDA**"):
        assert marker in body and marker in spec
    # 七条禁止事项原文
    for marker in (
        "不得直接编辑受保护制品",
        "不得手写/拼接 EDA 坐标",
        "不得跳过预览直接执行",
        "不得凭记忆给引脚号或引脚约束",
        "不得在原件样本上跑写入类脚本",
        "不得把 Exit 3/4/5/6/7 说成\"成功\"",
        "Exit 7 不得自动重试",
    ):
        assert marker in body


def test_references_exist_and_install_script_copies_only_managed_entries(tmp_path):
    assert (SKILL_MD.parent / "references" / "exit-codes.md").is_file()
    assert (SKILL_MD.parent / "references" / "remap-plan.md").is_file()

    project = tmp_path / "project"
    project.mkdir()
    # 预置一个不应残留的旧文件
    stale = project / ".agents" / "skills" / "pincontract" / "STALE.txt"
    stale.parent.mkdir(parents=True)
    stale.write_text("old", encoding="utf-8")

    completed = subprocess.run(
        [sys.executable, str(INSTALL_SCRIPT), "--scope", "project", "--cwd", str(project)],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["ok"] is True and payload["mode"] == "copy"
    target = project / ".agents" / "skills" / "pincontract"
    assert payload["targets"] == [target.as_posix()]
    assert not (target / "STALE.txt").exists()
    files = sorted(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file())
    assert files == ["SKILL.md", "references/exit-codes.md", "references/remap-plan.md"]


def test_install_script_user_scope_kimi_root_and_brand_dirs(tmp_path):
    home = tmp_path / "home"
    # Kimi 规则：~/.config/agents/skills 已存在时优先装到那里
    (home / ".config" / "agents" / "skills").mkdir(parents=True)
    completed = subprocess.run(
        [
            sys.executable, str(INSTALL_SCRIPT), "--scope", "user",
            "--home", str(home), "--brand-dirs", "codex,dsh",
        ],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    payload = json.loads(completed.stdout)
    targets = [Path(item) for item in payload["targets"]]
    assert targets[0] == home / ".config" / "agents" / "skills" / "pincontract"
    assert home / ".codex" / "skills" / "pincontract" / "SKILL.md" in [
        p for p in (home / ".codex" / "skills" / "pincontract").rglob("SKILL.md")
    ]
    assert (home / ".dsh" / "skills" / "pincontract" / "SKILL.md").is_file()
    assert not (home / ".kimi" / "skills" / "pincontract").exists()


def test_install_script_link_mode(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    completed = subprocess.run(
        [sys.executable, str(INSTALL_SCRIPT), "--scope", "project", "--cwd", str(project), "--link"],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    if completed.returncode != 0 and "符号链接" in completed.stdout:
        # Windows 无符号链接权限时允许跳过 link 实测
        return
    assert completed.returncode == 0, completed.stdout + completed.stderr
    target = project / ".agents" / "skills" / "pincontract"
    assert target.is_symlink()
    assert (target / "SKILL.md").is_file()
