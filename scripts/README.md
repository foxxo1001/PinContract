# scripts/ — 自动化与桥接脚本目录

> **当前状态**：Phase 0 EDA 驱动器与 5 个 JS 原子脚本已落位并实测（见 [docs/PHASE0_SPIKE_REPORT.md](../docs/PHASE0_SPIKE_REPORT.md)）；skill 安装、文档链接检查与宿主跑测脚本待落地。

## 内容与规范

- `scripts/phase0_repin_spike.py`：Phase 0 已验证的 EDA 驱动器（`--mode full` / `rollback-only` / `export-netlist`），只在只读样本的**副本**上写入。
- `scripts/phase0_spikes/`：经 `lceda-pro invoke --code-file` 注入的 5 个 JS 原子脚本（`discover.js` / `read_state.js` / `export_netlist.js` / `repin.js` / `pcb_sync.js`）；API 签名见 `docs/INTERFACES.md` §8。它们保持为回归证据，生产化归位随 T3.2 定稿。
- `scripts/install_skill.py`（TODO T1.5）：把 `.agents/skills/pincontract/`（仅 `SKILL.md` 与 `references/`）安装到目标工程或用户级候选根。
- `scripts/check_doc_links.py`（TODO T5.0）：全仓库 Markdown 相对链接（含锚点）零断链检查。
- `scripts/run_eval.py`（TODO T4.1）：Phase 4 一键验收与宿主跑测记录脚本，输出落盘 `eval/runs/<host>/<case>-<ts>/`。
- **硬要求**：兼容 Windows PowerShell，支持工程副本目录，禁止硬编码本机路径（通过 `LCEDA_PRO_BIN` 注入），并以非零退出码明确表达失败。
