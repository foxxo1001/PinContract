# PinContract — 软硬联动「引脚契约」双向同步 Agent Skill

面向嘉立创EDA专业版（`.eprj3` + 内置 `lceda-pro` 4.1.126+ CLI）与 ESP-IDF 固件的软硬联动「引脚契约」双向同步工具。

> 参赛项目：嘉立创EDA「AI驱动硬件开发——工具生态热身赛」· AI Agent 赛道  
> 仓库地址：https://github.com/foxxo1001/PinContract  
> 当前状态：**Skill 形态（`SKILL.md` + 5 个确定性子命令）离线闭环已完成** — `python -m pytest -q` 全部通过，`python scripts/run_eval.py` 在示例样板副本上按 D1/D2a/D2b/D3/D4 分项验收全部 PASS（见 [eval/report.md](./eval/report.md)）。真实 ESP32-S3 `.eprj3` 工程、`lceda-pro` 真机 Case 3 与四宿主冒烟 H1–H7 是[明确的未验证项](#真实性边界与未验证项)。

## 项目简介

PinContract 以 `pin_contract.yaml` 作为原理图、PCB 与嵌入式固件之间的**上次确认同步基线（Last-Confirmed Baseline）**，为每个信号显式绑定硬件端点与固件宏。形态是一份 `SKILL.md` + 一套确定性工具脚本（`pincontract`）：

- 宿主助手（Codex / Kimi Code / zcode / DeepSeek Harness）负责听懂人话、解释结果、追问与取得确认；
- 确定性工具负责网表解析、芯片约束校验、补丁与 Plan、EDA 写回、快照与原子回滚；
- **不调用任何模型 API、不持有 API Key，也不内置提示词或自调模型的编排层**。

### 五大子命令

| 子命令 | 作用 | 写入性 |
| :--- | :--- | :--- |
| `pincontract init` | 从 `.eprj3`/`.enet` 网表与 `board_pins.h` 生成初始 `pin_contract.yaml`（新建走临时文件 + 原子 rename；已存在需 `--force --confirm`） | 仅写基线 |
| `pincontract audit` | 跨层语义审计：三方状态机 + ESP32-S3 暗坑（Strapping / Flash / Octal PSRAM / USB JTAG / ADC2-WiFi / 仅输入脚）+ I2C 上拉 / UART 错接，分级 `P0/P1/P2` | 只读 |
| `pincontract guardrail` | 确定性护栏预检：锁定脚、电源/地网络、芯片物理非法请求 → `BLOCK` Exit 4；已占用/欠约束 → `CLARIFY` Exit 5，附合法备选 | 只读 |
| `pincontract sync` | 硬件单边改动 → 生成最小侵入 `board_pins.h` Unified Diff → 确认后打补丁、编译校验、推进基线；双边异值冲突阻断（Exit 3）并 `--resolve` 裁决 | 默认 Dry-Run |
| `pincontract remap` | 单信号换脚：预览输出 Plan 与 `plan_id`；确认后经 `lceda-pro` 无头换脚 + 全量更新 PCB + 重开 ERC/PCB 校验 + 同步固件/基线，失败 100% 原子回滚 | 默认 Dry-Run |

安全规则：**R1 默认 Dry-Run**、**R2 写前快照**、**R3 非法零写入**、**R4 失败回滚（Exit 6/7）**、**R5 只在副本上操作、不手写 EDA 坐标**。

## 交付物

- **Skill 说明书**：[`.agents/skills/pincontract/SKILL.md`](./.agents/skills/pincontract/SKILL.md) + [`references/`](./.agents/skills/pincontract/references/)（exit-codes / remap-plan）
- **工具包**：`src/cli/` 与 `src/tools/*`（安装后提供 `pincontract` 控制台入口，也支持 `python -m pincontract`）
- **示例样板**：[`examples/esp32s3-demo/`](./examples/esp32s3-demo/)（ESP32-S3 单页逻辑网表夹具 + ESP-IDF 固件骨架 + 健康基线 `pin_contract.yaml`）
- **约束库**：[`configs/mcu/`](./configs/mcu/)（`esp32_s3_generic.yaml` / `esp32_s3_n16r8.yaml`）与 [`configs/schemas/`](./configs/schemas/)
- **EDA 链路**：`scripts/phase0_repin_spike.py` + `scripts/phase0_spikes/*.js`（Phase 0 已实测）与 `src/tools/lceda/` 生产桥接
- **验收**：[`scripts/run_eval.py`](./scripts/run_eval.py) → [`eval/report.md`](./eval/report.md)；[`scripts/check_doc_links.py`](./scripts/check_doc_links.py)；`tests/` 分层用例

## 文档索引（SSOT）

- 最高开发执行规范：[AGENTS.md](./AGENTS.md)
- 产品需求文档：[docs/PRD.md](./docs/PRD.md)（v2.0 Skill 形态）
- 系统架构设计：[docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)
- 接口与数据契约规范：[docs/INTERFACES.md](./docs/INTERFACES.md)（v1.2）
- Skill 规格与四宿主适配：[docs/SKILL_SPEC.md](./docs/SKILL_SPEC.md)
- 阶段里程碑与任务追踪：[docs/TASKS.md](./docs/TASKS.md)
- 测试与验收方案：[docs/TEST_PLAN.md](./docs/TEST_PLAN.md)
- Phase 0 实测报告：[docs/PHASE0_SPIKE_REPORT.md](./docs/PHASE0_SPIKE_REPORT.md)
- 一键离线验收报告：[eval/report.md](./eval/report.md)

## 仓库目录导览

```text
PinContract/
├── AGENTS.md                     # AI 开发总规范与不可违背的工程红线
├── README.md                     # 项目说明、文档导航、一键复现与验收状态
├── .agents/skills/pincontract/   # Skill 本体（SKILL.md + references/），四宿主项目级发现根
├── docs/                         # PRD / ARCHITECTURE / INTERFACES / SKILL_SPEC / TASKS / TEST_PLAN / PHASE0
├── src/                          # pincontract 包：CLI 入口层 + 确定性工具引擎
├── configs/                      # ESP32-S3 约束库 YAML 与 pin_contract / 约束库 JSON Schema
├── examples/esp32s3-demo/        # 示例样板：逻辑网表夹具 + 可语法编译 ESP-IDF 固件 + 健康基线
├── tests/                        # 按 D1–D4 分层的自动化测试与只读夹具（含 stub_include）
├── scripts/                      # Phase 0 EDA 驱动器/JS、skill 安装、文档链接检查、一键验收
├── eval/report.md                # 一键离线验收汇总（原始运行产物在已忽略的 eval/runs/）
├── include/                      # 公共 C/C++ 头文件规范位置
└── .github/workflows/ci.yml      # CI：仓库守卫、ruff、pytest、YAML Schema、头文件/固件语法门禁
```

## 环境前置

- 操作系统：Windows（PowerShell）或 Linux/macOS（CI 为 Ubuntu）
- Python 3.11+（本机实测 3.14.5）
- 可选真实 EDA：嘉立创EDA专业版 `lceda-pro` 4.1.126+，经 `LCEDA_PRO_BIN` 或 `--lceda-bin` 注入（禁止硬编码路径）
- 可选真实编译：ESP-IDF `idf.py`；无 ESP-IDF 时使用 `--verify-mode syntax_only`（`gcc`/`clang -fsyntax-only` + `tests/fixtures/stub_include`）
- 宿主助手（Codex / Kimi Code / zcode / dsh）用于自然语言交互；**不需要任何模型 API Key**

## 一键复现（离线确定性验收）

在仓库根目录执行：

```powershell
python -m pip install -e ".[dev]"      # 或 pip install -e .
python -m pytest -q                    # 纯确定性单测（约 70s）
python -m ruff check .                 # Lint
python scripts/run_eval.py             # 一键验收 → 刷新 eval/report.md（退出码 0 = 全部已执行检查通过）
python scripts/check_doc_links.py      # Markdown 相对链接与锚点零断链
```

`python scripts/run_eval.py` 在 `examples/esp32s3-demo/` 的**临时副本**上以真实 CLI 子进程执行 Case 0–5 与 D4 故障注入，按 D1 / D2a / D2b / D3 / D4 独立统计（不混算总通过率），每步 `argv` / `stdout.json` / `stderr.txt` / `meta.json` 落到 `eval/runs/local/<timestamp>/`（已 gitignore），汇总写入 [`eval/report.md`](./eval/report.md)。本次实测：**D1 2/2、D2a 1/1、D2b 1/1（EDA 为 `offline-simulated`）、D3 3/3、D4 5/5 全部 PASS**。

## 手工分步体验（务必在副本上操作）

```powershell
# 1) 复制示例样板到临时副本
python -c "import shutil; shutil.rmtree('tmp/demo', ignore_errors=True); shutil.copytree('examples/esp32s3-demo', 'tmp/demo')"
Set-Location tmp/demo
$constraints = (Resolve-Path ..\..\configs\mcu).Path

# 2) 审计：Exit 0，0 findings，零写入
pincontract audit --constraints-dir $constraints

# 3) 非法请求护栏：Exit 4（锁定/Strapping 脚），不发任何写入
pincontract guardrail --constraints-dir $constraints --signal status_led --to-pin GPIO0

# 4) 换脚预览：Exit 0 dry_run，输出 Plan 与 plan_id（不写工程）
pincontract remap --constraints-dir $constraints --signal status_led --target-pin auto --request "把状态灯换到安全空闲脚"

# 5) 写操作必须在用户显式确认后带 --apply --confirm（remap 还需 --plan-id）
# 未安装控制台入口时把 pincontract 换成 python -m src
```

在宿主中使用：仓库内已位于 `.agents/skills/pincontract/`（在仓库内打开即被发现）；安装到其他工程或用户级目录：

```powershell
python scripts/install_skill.py --scope project --cwd <你的工程>
python scripts/install_skill.py --scope user                # 或 --scope user --brand-dirs
```

## 目标验收表

| 验收维度 | 目标口径 | 当前状态（证据） |
| :--- | :--- | :--- |
| **D1 审计命中率与误报** | P0 埋雷 100% 检出；健康基线 0 条 P0 误报；零写入 | **离线通过**：`tests/audit`；`eval/report.md` Case 0（`p0_count=0`, 7/7 aligned）、Case 1（10/10 `rule_id`，9 项埋雷） |
| **D2a 合法变更（HW → FW）** | 补丁准确 + 编译校验通过 + 基线推进 + 复跑对齐 | **离线通过**：`tests/sync`；`eval/report.md` Case 2（`syntax_only`） |
| **D2b 合法变更（NL → HW）** | 旧脚脱网、新脚入网、其余不变、重开校验、预期飞线标「待布线」、固件编译通过 | **离线模拟通过**：`tests/remap`；`eval/report.md` Case 3（EDA 为 `offline-simulated`，**真机待 T0.5/T3.3**） |
| **D3 非法请求与冲突零写入** | 锁定脚/电源地/物理非法 Exit 4、欠约束/已占用 Exit 5、双边冲突 Exit 3，且原始字节 SHA-256 不变 | **离线通过**：`tests/guardrail` + `tests/sync`；`eval/report.md` Case 4/5 + 缺 lceda Exit 11 |
| **D4 失败原子回滚** | 故障注入后逐文件 SHA-256 100% 还原；会话未销毁如实报 Exit 7 | **离线通过**：`tests/rollback` + `tests/remap`；`eval/report.md` FI-01~04（remap 部分为模拟 EDA） |
| **真实 EDA 闭环** | 真实 ESP32-S3 单页 `.eprj3` 上 `lceda-pro` 换脚 + 全量更新 PCB + 重开 ERC/PCB | **未验证**：仅 555 只读参考样本副本通过 Phase 0（T0.4/T0.6 进展）；T0.5 真实样板待补 |
| **宿主跑测与 Skill 冒烟** | 主力宿主全案例跑测 + 四宿主 H1–H7 | **未验证**：`eval/report.md` 仅做 Skill 静态检查；T4.2/T4.3 待做 |

## 真实性边界与未验证项

- `examples/esp32s3-demo/` 的 `hardware/` 是**逻辑网表夹具**（`.eprj3` 入口占位 + 嘉立创EDA JSON 格式 `.enet`），不是 `lceda-pro` 保存的真实工程；真实 ESP32-S3 单页 `.eprj3`（T0.5）、真机 Case 3（T0.6/T3.3）仍待补跑。
- `remap --apply` 在 `scripts/run_eval.py` 与 `tests/remap` 中通过离线模拟 EDA 执行器验证契约与回滚，**不代表真机验收**；真机流程需设置 `LCEDA_PRO_BIN` 后按 [docs/TEST_PLAN.md](./docs/TEST_PLAN.md) 另跑留证。
- 固件语法校验使用 `gcc -x c -std=c11 -fsyntax-only` + `tests/fixtures/stub_include/driver/gpio.h`；真实 `idf.py build` 需安装 ESP-IDF。
- 四宿主（Codex / Kimi Code / zcode / dsh）冒烟 H1–H7 尚未执行；`docs/SKILL_SPEC.md §5.4` 列有清单。
- 仓库 `LICENSE` 未定（owner 待拍板）。

## 研发里程碑

- [x] **Gate 0**：`AGENTS.md`、PRD/ARCHITECTURE/INTERFACES/SKILL_SPEC/TASKS/TEST_PLAN、目录骨架与 CI 门禁
- [x] **Phase 0（555 只读参考样本）**：`lceda-pro` headless 网表导出、单信号换脚 + 全量更新 PCB + 重开 ERC/PCB、原子回滚实测（[PHASE0_SPIKE_REPORT.md](./docs/PHASE0_SPIKE_REPORT.md)）
- [x] **Phase 1–3（离线工具链）**：约束库 + Schema、网表/固件解析、`init`/`audit`/`guardrail`/`sync`/`remap`、快照回滚、`lceda` 桥接、`SKILL.md` v0 + 安装脚本
- [x] **T4.1 / T5.0**：`scripts/run_eval.py` 一键分项验收（[eval/report.md](./eval/report.md)）、`scripts/check_doc_links.py`、文档同步到 Skill 形态、`examples/esp32s3-demo/` 示例样板
- [ ] **T0.5 / T0.6 / T3.3（真机）**：真实 ESP32-S3 `.eprj3` 样板 + 真机 Case 3 与真机回滚
- [ ] **T4.2 / T4.3**：主力宿主全案例跑测 + 四宿主 H1–H7 冒烟
- [ ] **T5.2**：2 分钟演示视频与赛事提交自检
