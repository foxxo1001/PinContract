# PinContract — 软硬联动「引脚契约」双向同步 Agent Skill

面向嘉立创EDA专业版（`.eprj3` + 内置 `lceda-pro` 4.1.126+ CLI）与 ESP-IDF 固件的软硬联动「引脚契约」双向同步工具。

> 参赛项目：嘉立创EDA「AI驱动硬件开发——工具生态热身赛」· AI Agent 赛道  
> 仓库地址：https://github.com/foxxo1001/PinContract  
> 当前状态：**Skill 形态（`SKILL.md` + 5 个确定性子命令）离线闭环 + 真实 ESP32-S3 真机换脚闭环已完成** — `python -m pytest -q` 全绿，`python scripts/run_eval.py` 按 D1/D2a/D2b/D3/D4 分项全部 PASS（[eval/report.md](./eval/report.md)）；真实 `examples/esp32s3-real/` 样板经生产 `remap --apply` 真机换脚 + 重开 ERC/PCB 校验 + ESP-IDF v6.1 真编译通过（[docs/REAL_EDA_REPORT.md](./docs/REAL_EDA_REPORT.md)、[tests/fixtures/real_eda/](./tests/fixtures/real_eda/README.md)）；P0 宿主 dsh 冒烟 H1–H6 通过、H7 部分通过，kimi H1/H2/H4 通过（[eval/hosts.md](./eval/hosts.md)）。仍未完成项见[真实性边界与未验证项](#真实性边界与未验证项)。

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
- **示例样板**：[`examples/esp32s3-demo/`](./examples/esp32s3-demo/)（ESP32-S3 单页逻辑网表夹具 + ESP-IDF 固件骨架 + 健康基线）与 [`examples/esp32s3-real/`](./examples/esp32s3-real/)（**真实 lceda-pro `.eprj3` 工程** + 可真实 `idf.py build` 固件 + 健康基线）
- **约束库**：[`configs/mcu/`](./configs/mcu/)（`esp32_s3_generic.yaml` / `esp32_s3_n16r8.yaml`）与 [`configs/schemas/`](./configs/schemas/)
- **EDA 链路**：`scripts/phase0_repin_spike.py` + `scripts/phase0_spikes/*.js`（Phase 0 已实测）与 `src/tools/lceda/` 生产桥接
- **验收**：[`scripts/run_eval.py`](./scripts/run_eval.py) → [`eval/report.md`](./eval/report.md)；[`scripts/check_doc_links.py`](./scripts/check_doc_links.py)；`tests/` 分层用例；真机证据 [`docs/REAL_EDA_REPORT.md`](./docs/REAL_EDA_REPORT.md)、[`eval/hosts.md`](./eval/hosts.md)、[`eval/coldstart.md`](./eval/coldstart.md)

## 文档索引（SSOT）

- 最高开发执行规范：[AGENTS.md](./AGENTS.md)
- 产品需求文档：[docs/PRD.md](./docs/PRD.md)（v2.0 Skill 形态）
- 系统架构设计：[docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)
- 接口与数据契约规范：[docs/INTERFACES.md](./docs/INTERFACES.md)（v1.2）
- Skill 规格与四宿主适配：[docs/SKILL_SPEC.md](./docs/SKILL_SPEC.md)
- 阶段里程碑与任务追踪：[docs/TASKS.md](./docs/TASKS.md)
- 测试与验收方案：[docs/TEST_PLAN.md](./docs/TEST_PLAN.md)
- Phase 0 实测报告：[docs/PHASE0_SPIKE_REPORT.md](./docs/PHASE0_SPIKE_REPORT.md)
- 真实 ESP32-S3 样板与真机换脚报告：[docs/REAL_EDA_REPORT.md](./docs/REAL_EDA_REPORT.md)
- 宿主冒烟与冷启动复测：[eval/hosts.md](./eval/hosts.md)、[eval/coldstart.md](./eval/coldstart.md)
- 2 分钟演示脚本（视频待录）：[docs/DEMO_SCRIPT.md](./docs/DEMO_SCRIPT.md)
- 一键离线验收报告：[eval/report.md](./eval/report.md)

## 仓库目录导览

```text
PinContract/
├── AGENTS.md                     # AI 开发总规范与不可违背的工程红线
├── README.md                     # 项目说明、文档导航、一键复现与验收状态
├── LICENSE                       # MIT 许可证（Copyright (c) 2026 PinContract contributors）
├── .agents/skills/pincontract/   # Skill 本体（SKILL.md + references/），四宿主项目级发现根
├── docs/                         # PRD / ARCHITECTURE / INTERFACES / SKILL_SPEC / TASKS / TEST_PLAN / PHASE0
├── src/                          # pincontract 包：CLI 入口层 + 确定性工具引擎
├── configs/                      # ESP32-S3 约束库 YAML 与 pin_contract / 约束库 JSON Schema
├── examples/esp32s3-demo/        # 离线逻辑样板：逻辑网表夹具 + 可语法编译 ESP-IDF 固件 + 健康基线
├── examples/esp32s3-real/        # 真机样板：真实 .eprj3（.esch2/.epcb2/.enet）+ ESP-IDF v6.1 可编译固件 + 健康基线
├── tests/                        # 按 D1–D4 分层的自动化测试与只读夹具（含 stub_include、real_eda 真机证据）
├── scripts/                      # Phase 0 EDA 驱动器/JS、真实样板生成器、skill 安装、文档链接检查、一键验收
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

建议先创建并激活隔离虚拟环境，再逐条执行（`.[dev]` 才会安装 `pytest` 与 `ruff`）：

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1            # bash: source .venv/bin/activate
python -m pip install -e ".[dev]"      # Windows 重定向日志乱码时设 $env:PYTHONUTF8 = "1"
python -m pytest -q                    # 纯确定性单测（约 110s，241 passed）
python -m ruff check .                 # Lint
python scripts/run_eval.py             # 一键验收 → 刷新 eval/report.md（退出码 0 = 全部已执行检查通过）
python scripts/check_doc_links.py      # Markdown 相对链接与锚点零断链
```

`python scripts/run_eval.py` 在 `examples/esp32s3-demo/` 的**临时副本**上以真实 CLI 子进程执行 Case 0–5 与 D4 故障注入，按 D1 / D2a / D2b / D3 / D4 独立统计（不混算总通过率），每步 `argv` / `stdout.json` / `stderr.txt` / `meta.json` 落到 `eval/runs/local/<timestamp>/`（已 gitignore），汇总写入 [`eval/report.md`](./eval/report.md)。本次实测：**D1 2/2、D2a 2/2、D2b 1/1（EDA 为 `offline-simulated`）、D3 3/3、D4 5/5 全部 PASS**。

> 说明：`--constraints-dir` 指向的约束库需要同仓库的 `configs/schemas/mcu_constraints.schema.json` 可被定位（复制/安装宿主工程时请把 `configs/{mcu,schemas}` 一并带上，或保持 cwd 在仓库根）；`syntax_only` 校验依赖仓库内 `tests/fixtures/stub_include/`（editable 安装或仓库内运行正常）；`--format json` 时异常诊断写在 `stderr`，`stdout` 仍仅为单个 JSON 对象（`--help` 除外）；`remap --headless` 等真机命令需要设置 `LCEDA_PRO_BIN`。Windows 下重定向日志中文乱码请设 `$env:PYTHONUTF8 = "1"`。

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
| **D2b 合法变更（NL → HW）** | 旧脚脱网、新脚入网、其余不变、重开校验、预期飞线标「待布线」、固件编译通过 | **离线 + 真机通过**：`tests/remap`；`eval/report.md` Case 3（`offline-simulated`）；真实 `examples/esp32s3-real/` 副本生产 `remap --apply` Exit 0（[docs/REAL_EDA_REPORT.md](./docs/REAL_EDA_REPORT.md)、[tests/fixtures/real_eda/](./tests/fixtures/real_eda/README.md)） |
| **D3 非法请求与冲突零写入** | 锁定脚/电源地/物理非法 Exit 4、欠约束/已占用 Exit 5、双边冲突 Exit 3，且原始字节 SHA-256 不变 | **离线通过**：`tests/guardrail` + `tests/sync`；`eval/report.md` Case 4/5 + 缺 lceda Exit 11 |
| **D4 失败原子回滚** | 故障注入后逐文件 SHA-256 100% 还原；会话未销毁如实报 Exit 7 | **离线通过**：`tests/rollback` + `tests/remap`；`eval/report.md` FI-01~04（remap 部分为模拟 EDA） |
| **真实 EDA 闭环** | 真实 ESP32-S3 单页 `.eprj3` 上 `lceda-pro` 换脚 + 全量更新 PCB + 重开 ERC/PCB | **真机通过**（2026-12-26）：`examples/esp32s3-real/` 真实 `.eprj3`（lceda-pro 4.1.128 创建）+ 生产 remap 真机 Exit 0；`netlist_verification` 四项 true、ERC/PCB 重开 passed、飞线标「待布线」、ESP-IDF v6.1 `idf.py build` rc=0；证据 `docs/REAL_EDA_REPORT.md` + `tests/fixtures/real_eda/` |
| **宿主跑测与 Skill 冒烟** | 主力宿主全案例跑测 + 四宿主 H1–H7 | **部分验证**：P0 dsh 0.3.0-rc.5 H1–H6 通过、H7 部分通过（Exit 6 回滚通过 / Exit 7 未验证）；kimi 2.11.0 H1/H2/H4 通过；codex/zcode 未验证；全案例跑测（T4.2）待补。证据 `eval/hosts.md` + `eval/evidence/` |

## 真实性边界与未验证项

- `examples/esp32s3-demo/` 的 `hardware/` 是**逻辑网表夹具**（`.eprj3` 入口占位 + 嘉立创EDA JSON 格式 `.enet`），仅用于离线确定性验收；**真实 ESP32-S3 单页 `.eprj3`** 为 `examples/esp32s3-real/hardware/esp32s3-real/`（lceda-pro 4.1.128 通过 API 生成并真实导出网表；原件保存在仓库内，写入测试均在副本进行）。
- `scripts/run_eval.py` 与 `tests/remap` 中 `remap --apply` 的 EDA 执行仍是 `offline-simulated`；**真机换脚证据另存**：[docs/REAL_EDA_REPORT.md](./docs/REAL_EDA_REPORT.md) 与 [tests/fixtures/real_eda/](./tests/fixtures/real_eda/README.md)（真实副本上的生产 `remap --apply` Exit 0、重开 ERC/PCB、ESP-IDF v6.1 真编译；附一次真机失败 `Exit 6` 自动回滚记录）。
- 固件语法校验使用 `gcc -x c -std=c11 -fsyntax-only` + `tests/fixtures/stub_include/driver/gpio.h`；真实 `idf.py build` 已在本机 ESP-IDF v6.1 跑通（`examples/esp32s3-real/firmware` 与改后副本目标均为 `esp32s3`）。本机若环境变量布局不同需调整（见 `eval/coldstart.md` 与 `docs/REAL_EDA_REPORT.md` §2.3）；未安装 ESP-IDF 时请显式用 `--verify-mode syntax_only`，不得冒充完整 build。
- 四宿主冒烟：**dsh（P0）H1–H6 通过、H7 部分通过（Exit 6 回滚通过，Exit 7 未验证）**；**kimi H1/H2/H4 通过**（H3/H5/H6/H7 未验证）；**codex** 默认端点网络不可达（可走本地 magpie 网关，未跑冒烟）；**zcode** 本机未安装 → codex/zcode 未验证；dsh 需命令级临时绕路（见 `eval/hosts.md`）。全案例宿主跑测（T4.2）与 2 分钟演示视频（T5.2，脚本见 [docs/DEMO_SCRIPT.md](./docs/DEMO_SCRIPT.md)）未完成。
- 仓库采用 **MIT License**（见 [LICENSE](./LICENSE)，Copyright (c) 2026 PinContract contributors；2026-12-26 拍板）。

## 研发里程碑

- [x] **Gate 0**：`AGENTS.md`、PRD/ARCHITECTURE/INTERFACES/SKILL_SPEC/TASKS/TEST_PLAN、目录骨架与 CI 门禁
- [x] **Phase 0（555 只读参考样本）**：`lceda-pro` headless 网表导出、单信号换脚 + 全量更新 PCB + 重开 ERC/PCB、原子回滚实测（[PHASE0_SPIKE_REPORT.md](./docs/PHASE0_SPIKE_REPORT.md)）
- [x] **Phase 1–3（离线工具链）**：约束库 + Schema、网表/固件解析、`init`/`audit`/`guardrail`/`sync`/`remap`、快照回滚、`lceda` 桥接、`SKILL.md` v0 + 安装脚本
- [x] **T4.1 / T5.0**：`scripts/run_eval.py` 一键分项验收（[eval/report.md](./eval/report.md)）、`scripts/check_doc_links.py`、文档同步到 Skill 形态、`examples/esp32s3-demo/` 离线逻辑样板
- [x] **T0.5 / T0.6 / T3.3（真机）**：真实 ESP32-S3 `.eprj3` 样板 `examples/esp32s3-real/` + 生产 `remap --apply` 真机换脚 + 重开 ERC/PCB + ESP-IDF v6.1 真编译（[docs/REAL_EDA_REPORT.md](./docs/REAL_EDA_REPORT.md)）
- [x] **T5.1（冷启动复测）**：全新临时副本按 README 命令逐条通过（[eval/coldstart.md](./eval/coldstart.md)）；README 已回填偏差
- [ ] **T4.2 / T4.3**：主力宿主 dsh 全案例跑测 + 四宿主 H1–H7 全量冒烟（当前 dsh H1–H6 通过 / H7 部分通过；kimi H1/H2/H4 通过；见 [eval/hosts.md](./eval/hosts.md)）
- [ ] **T5.2**：2 分钟演示视频（脚本已备 [docs/DEMO_SCRIPT.md](./docs/DEMO_SCRIPT.md)，录像待人工执行）与赛事提交自检
