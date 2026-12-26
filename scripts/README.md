# scripts/ — 自动化、EDA 桥接与验收脚本

> **当前状态**：Phase 0 EDA 驱动器与 JS 原子脚本、真实 ESP32-S3 样板生成脚本、skill 安装、文档链接检查与一键离线验收脚本均已落位；真机验证结果见 [docs/REAL_EDA_REPORT.md](../docs/REAL_EDA_REPORT.md)，宿主冒烟见 [eval/hosts.md](../eval/hosts.md)。

## 脚本清单

| 脚本 | 用途 | 状态 |
| :--- | :--- | :--- |
| `phase0_repin_spike.py` | Phase 0 已验证的 EDA 驱动器（`--mode full` / `rollback-only` / `export-netlist`），只在只读样本 `LiIon-555-Breathing-Light` 的**副本**上写入 | ✅ 555 样本实测（[PHASE0_SPIKE_REPORT.md](../docs/PHASE0_SPIKE_REPORT.md)） |
| `phase0_spikes/*.js` | 经 `lceda-pro invoke --code-file` 注入的 5 个原子脚本（`discover.js` / `read_state.js` / `export_netlist.js` / `repin.js` / `pcb_sync.js`） | ✅ 实测，保持为回归证据；生产桥接副本在 `src/tools/lceda/js/` |
| `build_real_esp32s3_sample.py` + `real_eda_js/` | T0.5：用 lceda-pro 无头 API 程序化创建真实 ESP32-S3 单页 `.eprj3` 样板（器件/导线/网络标签/PCB 同步/重开导出 `.enet`），并清理会话 | ✅ 已在 `lceda-pro 4.1.128` 实测，产物落位 `examples/esp32s3-real/hardware/` |
| `install_skill.py` | 把 `.agents/skills/pincontract/`（仅 `SKILL.md` 与 `references/`）安装到项目级或用户级候选根；支持 `--scope project|user`、`--link`、`--brand-dirs` | ✅（`tests/skill`） |
| `check_doc_links.py` | 全仓库 Markdown 相对链接与标题锚点零断链检查（忽略代码块；GitHub slug 规则） | ✅ 已接入 CI `repo-guardrails` |
| `run_eval.py` | 一键离线验收：在 `examples/esp32s3-demo/` 副本上跑 Case 0–5 + D4，按 D1/D2a/D2b/D3/D4 分项统计，产物落 `eval/runs/local/<ts>/`，汇总写 `eval/report.md` | ✅ 已落位（T4.1）；remap apply 用 `offline-simulated` EDA（真机证据另存 `tests/fixtures/real_eda/`） |

## 常用命令

```bash
python scripts/run_eval.py                     # 一键离线验收（退出码 0 = 全部已执行检查通过）
python scripts/run_eval.py --no-report         # 只落盘 eval/runs/，不改 eval/report.md
python scripts/check_doc_links.py              # 文档链接与锚点检查
python scripts/install_skill.py --scope project --cwd <你的工程>
python scripts/build_real_esp32s3_sample.py --help  # T0.5 真实样板重建（需 lceda-pro）
python scripts/phase0_repin_spike.py --help    # 真实 EDA Spike（需 lceda-pro 与只读 555 副本）
```

## 规范

- 兼容 Windows PowerShell 与 bash；支持工程副本目录；禁止硬编码本机路径（通过 `LCEDA_PRO_BIN` 或 `--lceda-bin` 注入）。
- 所有脚本以非零退出码明确表达失败，并输出机器可解析的结果摘要。
- 调用 `lceda-pro` 的脚本必须在结束前销毁自己打开的会话并用 `session list` 复核（异常路径同样清理）。
