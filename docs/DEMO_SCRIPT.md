# DEMO_SCRIPT.md — 2 分钟演示视频分镜脚本（T5.2 录制用）

> 状态：**脚本已备，视频尚未录制**（屏幕录像需人工执行；`docs/TASKS.md` T5.2 保持未勾选）。  
> 目标：在 120 秒内展示 PinContract 的两条核心链路，全部结果可在仓库内复现（真机证据见 [REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md)、[eval/hosts.md](../eval/hosts.md)、[eval/report.md](../eval/report.md)）。

## 镜头 1（0:00–0:55）· 宿主里一句话 → 先出方案 → 确认后安全换脚

| 时间 | 画面 / 操作 | 字幕 / 解说 |
| :--- | :--- | :--- |
| 0:00–0:08 | 打开装有 `.agents/skills/pincontract/` 的宿主工程（P0 宿主 dsh，或 Codex / Kimi Code） | **PinContract：把 AI 的推理关进确定性护栏里** |
| 0:08–0:18 | 一句话：`把 STATUS_LED 从 GPIO4 换到安全空闲脚`（宿主先做 W0 自检：`lceda-pro doctor`、`pincontract --help`） | 推理交给宿主；动手只走 `pincontract` |
| 0:18–0:30 | 宿主收窄为结构化参数并调用预览：`pincontract remap --contract ... --signal status_led --target-pin auto --request "..."`，展示 Plan（`from_pin=GPIO4`, `to_pin=GPIO2`, 合法依据, `plan_id`） | **R1 默认 Dry-Run**：未确认零写盘 |
| 0:30–0:38 | 宿主向用户请求显式确认（y/N）；用户确认后才执行 `--apply --confirm --plan-id <id> --headless` | **R2 写前快照**；缺 `--confirm`/`--plan-id` 绝不写 |
| 0:38–0:55 | 终端输出 `Exit 0 / applied`：`netlist_verification` 四项全 `true`、重开 ERC/PCB `passed=true`、飞线标记 `待布线（Expected Unrouted）`、`board_pins.h` 只改一行、基线哈希推进、复跑 `audit` 7/7 aligned；最后切到 `examples/esp32s3-real/` 原件未被触碰 | **改完可证明**：旧脚脱网、新脚入网、其余不变、失败 100% 原子回滚 |

## 镜头 2（0:55–1:40）· 硬件改脚 → 自动同步固件 + 编译对齐

| 时间 | 画面 / 操作 | 字幕 / 解说 |
| :--- | :--- | :--- |
| 0:55–1:08 | 展示审计：`pincontract audit --contract examples/esp32s3-demo/pin_contract.yaml ...`；Case 1 埋雷现场（GPIO45 Strapping、Octal PSRAM、USB JTAG、ADC2+WiFi、I2C 缺上拉、UART 错接、软硬漂移） | 传统 ERC 查不出的 **ESP32-S3 芯片级暗坑** |
| 1:08–1:22 | 硬件侧改脚后执行 `pincontract sync`（Dry-Run）：展示最小 Unified Diff 与三方状态机（`HW_ONLY_CHANGED → PATCH_FW`） | 先看补丁，**默认不写** |
| 1:22–1:35 | 用户确认后 `sync --apply --confirm --verify-mode syntax_only`：应用补丁、编译校验通过、推进 `pin_contract.yaml`，复跑 `audit` 全对齐；切到 `eval/report.md` 分维度结果（D1/D2a/D2b/D3/D4 不混算） | **双边同时改 → Exit 3 阻断并三方裁决**，绝不静默覆盖 |
| 1:35–1:40 | 展示非法请求零写入（`guardrail` Exit 4）与宿主 H4 冒烟片段：`writes_performed=false` | **R3 非法零写入** |

## 镜头 3（1:40–2:00）· 证据与边界

| 时间 | 画面 / 操作 | 字幕 / 解说 |
| :--- | :--- | :--- |
| 1:40–1:50 | 快速切 `eval/report.md`、`eval/hosts.md`、`docs/REAL_EDA_REPORT.md`、`tests/fixtures/real_eda/` | 全部结果有可复现命令、哈希、日志与原件校验 |
| 1:50–2:00 | 展示 `SKILL.md` 的 R1–R5 与禁止事项、真实 ESP32-S3 样板 `examples/esp32s3-real/` | 宿主负责推理，工具负责动手；只在副本上跑、不手写 EDA 坐标 |

## 录制前命令核对（仓库根）

```bash
python -m pytest -q && python -m ruff check . && python scripts/check_doc_links.py
python scripts/run_eval.py
# 真机换脚（需 lceda-pro；副本上执行，逐字见 tests/fixtures/real_eda/README.md）
# 宿主冒烟记录见 eval/hosts.md（dsh H1–H6 通过 / H7 部分通过；kimi H1/H2/H4 通过）
```

> 禁止在视频中宣称未验证项已通过：真实 `.eprj3` 换脚已实测；四宿主仅 dsh（H1–H6/H7 部分）与 kimi（H1/H2/H4）有实测；Codex/zcode 未验证；`remap --apply` 的 `eda_execution` 在离线 `run_eval` 中仍标 `offline-simulated`，真机证据单独在 `tests/fixtures/real_eda/`。
