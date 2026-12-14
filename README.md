# PinContract

**软硬联动「引脚契约」双向同步 Agent Skill** — 面向嘉立创EDA（`.eprj3` + 内置 CLI）与嵌入式固件协同开发。

> 参赛项目：嘉立创EDA「AI驱动硬件开发——工具生态热身赛」· AI Agent 赛道  
> 仓库地址：https://github.com/foxxo1001/PinContract  
> 当前工程阶段：**Phase 1 进行中**（Phase 0 大部分完成：555 样板副本上的 headless 换脚闭环已实测入库，待真实 ESP32-S3 样板复跑；约束库数据已随 PR #5 落位）。产品形态为 **agent skill**（PRD v2.0）；除 Phase 0 实测项外，功能验收项均标记为「未验证 / TODO」。

## 项目简介

PinContract 以 `pin_contract.yaml` 作为原理图、PCB 与嵌入式固件之间的**上次确认同步基线（Last-Confirmed Baseline）**，为每个信号显式绑定硬件端点与固件宏，采用「**宿主助手推理 + `SKILL.md` 约束 + 确定性工具脚本 + 嘉立创EDA CLI 实测验收**」架构。

最终产出是一个 **agent skill**，而不是自带模型编排层的独立程序：交付 **1 份 `SKILL.md` 说明书 + 1 套确定性工具脚本**。听懂人话、决定调用顺序、解释结果、向用户确认，这些交给宿主助手（Codex / Kimi Code / zcode / DeepSeek Harness）；PinContract 只做确定性的部分，自身不调模型 API、不持有模型 API Key、不内置提示词。工具脚本也可以直接在命令行运行。

首版（v2.0 MVP）聚焦 **1 块 ESP32-S3 单页样板 + 1 套可编译 ESP-IDF 固件 + 1 个 Skill（`SKILL.md` + `pincontract` 工具脚本 + Phase 0 已验证的 EDA 换脚/回滚链路）**，提供以下四项能力：

- **跨层语义审计（`audit`）**：联合解析 `.eprj3`/`.enet` 网表、ESP-IDF `board_pins.h` 与确定性 ESP32-S3 约束库，精准捕获传统 ERC 查不出来的 Strapping Pin、Flash/PSRAM 占用、USB JTAG、ADC2-WiFi 及软硬错配问题。
- **硬件单边变更同步固件（`sync`）**：当硬件改了一个 GPIO 时，自动定位仍引用旧脚的固件定义、生成可审查补丁，并用网表比对与编译结果证明两边已对齐；当同一信号双边同时修改时，阻断自动覆盖并展示三方差异等待用户裁决。
- **经确认的单信号反向换脚（`remap`）**：自然语言由宿主解析为结构化参数（`--signal` / `--target-pin`），工具先输出合法方案（Plan），经用户确认后在快照保护下通过 `lceda-pro` CLI 修改原理图网络标号并执行非交互全量更新 PCB，验证旧脚脱网、新脚入网、无关端点与走线一致、预期飞线标为「待布线」，同步更新固件并支持失败原子回滚。
- **非法拦截护栏（`guardrail`）**：对锁定脚、电源地网络及物理非法请求 100% 拒绝且零文件写入。

## 文档索引（SSOT）

开发与评审请按如下顺序阅读文档：

- 最高开发执行规范：[AGENTS.md](./AGENTS.md)
- 产品需求文档（v2.0，agent skill 为主体）：[docs/PRD.md](./docs/PRD.md)
- 系统架构设计（宿主 → SKILL.md → 工具脚本的分层、模块边界、三方同步状态机）：[docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)
- 接口与数据契约规范（`pincontract` 子命令 / YAML Schema / `lceda-pro` 桥接协议 / 宿主调用边界）：[docs/INTERFACES.md](./docs/INTERFACES.md)
- Skill 形态规格（`SKILL.md` 结构与安全规则、工具脚本接口提炼、四宿主适配）：[docs/SKILL_SPEC.md](./docs/SKILL_SPEC.md)
- 阶段里程碑与任务拆解追踪（Phase 0–5）：[docs/TASKS.md](./docs/TASKS.md)
- 测试与验收方案（四项独立维度、埋雷案例、故障注入与宿主跑测矩阵）：[docs/TEST_PLAN.md](./docs/TEST_PLAN.md)
- Phase 0 实测报告（七条坑、判据与回滚语义）：[docs/PHASE0_SPIKE_REPORT.md](./docs/PHASE0_SPIKE_REPORT.md)

## 仓库目录导览

```text
PinContract/
├── AGENTS.md                 # AI 开发总规范与不可违背的工程红线
├── README.md                 # 项目说明、文档导航、目标验收表与一键复现指南
├── .agents/skills/pincontract/ # Skill 本体：SKILL.md + references/（规范位置，待 T1.5 落地）
├── docs/                     # 工程真相源文档（PRD / ARCHITECTURE / INTERFACES / SKILL_SPEC / TASKS / TEST_PLAN / PHASE0_SPIKE_REPORT）
├── src/                      # pincontract 统一入口与确定性工具引擎占位（cli / tools；不含模型调用）
├── include/                  # C/C++ 头文件与引脚契约头占位（如 board_pins.h）
├── tests/                    # 按四大独立验收维度分层的自动化测试占位；fixtures/phase0/ 为实测证据
├── scripts/                  # Phase 0 EDA 驱动器与实测 JS 原子脚本（已实测）；skill 安装与跑测脚本待落地
├── configs/                  # ESP32-S3 芯片约束库 YAML 与字段级 Schema（PR #5 已落位）
├── examples/                 # ESP32-S3 单页 .eprj3 + ESP-IDF 样板占位
└── .github/workflows/ci.yml  # 代码侧最小 CI 门禁配置
```

## 一键复现（TODO · 待业务实现与 Phase 2–4 实测后补齐）

> [!NOTE]
> **`pincontract` 业务逻辑尚未实现：下列第 2–6 条命令仅作为契约占位，禁止据此宣称已跑通验收。第 1 条是已实测的 Phase 0 驱动器，但它只验证 EDA 链路，不代表业务验收。**  
> 待 Phase 2–4 合并后，将在此替换为经第三方冷启动实测验证的真实一键复现命令与预期输出摘要。

### 环境前置（规划）
- 操作系统：Windows（PowerShell）
- 嘉立创EDA专业版客户端：`lceda-pro` 4.1.126+，通过环境变量 `LCEDA_PRO_BIN` 指定可执行文件路径（不要硬编码本机绝对路径）
- Python 3.11+（推荐实现基线，详见 [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)）
- ESP-IDF 工具链（`idf.py`）或轻量 C 头文件语法校验工具（`gcc`/`clang`）
- 宿主助手：Codex / Kimi Code / zcode / DeepSeek Harness（dsh）任一，四者都支持 `SKILL.md` 并从项目级 `.agents/skills/` 发现 skill。PinContract 自身不需要任何模型 API Key；也可以不经宿主，直接在命令行跑工具脚本。

### 预期复现步骤（TODO）
```powershell
# 0) 安装 skill（TODO T1.5）。在本仓库内开发自测无需安装：规范位置就是 .agents/skills/pincontract/
# python scripts/install_skill.py --scope project --cwd <project>

# 1) 已实测（Phase 0）：555 只读样本「副本」上的 headless 换脚 → 全量更新 PCB → 重开校验 → 回滚
# python scripts/phase0_repin_spike.py --mode full

# 2) TODO (Phase 2): Case 1 跨层语义审计（零写入）
# pincontract audit --contract examples/esp32s3-demo/pin_contract.yaml --format json

# 3) TODO (Phase 3): Case 2 硬件单边变更同步固件（先 Dry-Run 再确认写入）
# pincontract sync --contract <copy>/pin_contract.yaml
# pincontract sync --contract <copy>/pin_contract.yaml --apply --confirm

# 4) TODO (Phase 3): Case 3 单信号反向换脚。自然语言由宿主解析；--request 只记录原话，不参与 plan_id
# pincontract remap --contract <copy>/pin_contract.yaml --signal status_led --target-pin auto --request "将 STATUS_LED 从 GPIO45 移到安全空闲脚"
# pincontract remap --contract <copy>/pin_contract.yaml --apply --confirm --plan-id <PLAN_ID> --headless

# 5) TODO (Phase 2): Case 4 非法请求零写入护栏
# pincontract guardrail --contract <copy>/pin_contract.yaml --action remap --signal status_led --to-pin GPIO0

# 6) TODO (Phase 4): 一键全案例验收与宿主跑测记录
# python scripts/run_eval.py
```

## 首版目标验收表（除 Phase 0 实测项外均未验证，待实测填入）

| 验收维度 | 目标口径 | 当前状态 |
| :--- | :--- | :--- |
| **Day 1 真实换脚 Spike** | 本机 `lceda-pro` 4.1.126 副本改标号 + 全量更新 PCB + 重开 ERC/PCB 检查通过，预期飞线标为「待布线」 | 部分完成：555 样板副本 headless 闭环已实测通过（12/12 判据，[实测报告](./docs/PHASE0_SPIKE_REPORT.md)）；真实 ESP32-S3 样板复跑未做 |
| **D1 · 审计命中率与误报** | 预设 ESP32-S3 P0 埋雷全检出，健康基线 0 条 P0 误报，零文件写入 | 未验证（TODO） |
| **D2a · 合法变更（HW → FW）** | 硬件改脚后补丁准确、固件编译通过、网表与基线对齐 | 未验证（TODO） |
| **D2b · 合法变更（NL → HW）** | 单信号换脚旧脚脱网、新脚入网、无关端点走线不变、重开校验通过、预期飞线标为「待布线」 | 未验证（TODO） |
| **D3 · 非法请求与冲突零写入** | 锁定脚 / 电源地 / 非法约束 / 双边冲突均零写入（前后 SHA-256 不变） | 未验证（TODO） |
| **D4 · 失败原子回滚** | 注入失败后 `.eprj3`、固件与基线 100% 恢复快照（逐文件 SHA-256 验签） | 未验证（TODO） |
| **宿主跑测记录** | P0：至少 1 个目标宿主全案例可复现跑测；P1：四宿主横向对比表 | 未验证（TODO） |
| **Skill 可发现与可触发** | 四宿主冒烟清单 H1–H7（[SKILL_SPEC §5.4](./docs/SKILL_SPEC.md)）：P0 主力宿主 7/7；P1 四宿主各 7/7 | 未验证（TODO） |

## 研发里程碑

- [x] 公开仓库初始化与 PRD 定稿（v1.1 → v2.0「agent skill 为主体」）
- [x] **Gate 0**：入库 `AGENTS.md`、迁入 `docs/PRD.md`、定稿架构/接口/任务/测试文档、初始化目录骨架与 CI 最小门禁
- [ ] **Phase 0（Day 1）**：本机 `lceda-pro` 4.1.126 headless 单信号真实换脚 + 全量更新 PCB + 重开 ERC/PCB 检查 + 原子回滚 —— 大部分完成：T0.4 与 555 样板副本闭环已实测；待真实 ESP32-S3 样板（T0.5）与复跑（T0.6）
- [ ] **Phase 1（Day 2–4）**：契约底座 + Skill 骨架，四条无依赖车道并行：约束库数据 / 解析器+基线 / EDA 桥接+回滚 / `SKILL.md` v0 + `pincontract` 统一入口 —— 进行中：约束库数据已随 PR #5 落位，其余车道未开始
- [ ] **Phase 2（Day 5–6）**：只读工具闭环：三方状态机 + `pincontract audit`、`pincontract guardrail`；`SKILL.md` W0–W3 冒烟
- [ ] **Phase 3（Day 7–10）**：写入闭环：`pincontract sync`、`pincontract remap`（预览 + 执行）、故障注入回滚；`SKILL.md` W4–W6
- [ ] **Phase 4（Day 11–12）**：宿主跑透与验收固化：主力宿主跑满全部案例、固化目标验收表、四宿主冒烟 H1–H7
- [ ] **Phase 5（Day 13–14）**：文档同步、中文 README 一键复现冷启动复测、2 分钟演示视频、提交赛事
