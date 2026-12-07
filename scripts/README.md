# scripts/ — 自动化与桥接脚本目录（占位骨架）

> **当前状态**：TODO（骨架占位，待 Phase 0 Day 1 Spike 与 Phase 4 评测脚本落位）。

## 规划内容与规范

- `scripts/lceda_js/`：注入 `lceda-pro invoke --code-file` 的轻量 JS API 片段（`export_netlist.js` / `remap_netlabel.js` / `update_pcb_and_save.js` / `run_native_checks.js`，具体签名待 Phase 0 Spike 实测回填）。
- `scripts/spike_*.py` / `*.ps1`：Phase 0 Day 1 `lceda-pro 4.1.126` 副本验证脚本。
- `scripts/run_eval.py`：Phase 4 一键验收与模型跑测脚本。
- **硬要求**：兼容 Windows PowerShell，支持工程副本目录，禁止硬编码本机路径（通过 `LCEDA_PRO_BIN` 注入），并以非零退出码明确表达失败。
