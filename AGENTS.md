# AGENTS.md — PinContract AI 开发总规范

> 本文档是 **PinContract（软硬联动「引脚契约」双向同步 Agent Skill）** 仓库中所有 AI Agent 与协作者的最高开发执行规范。  
> 任何代码编写、文档修改、脚本执行与测试验证，均须先遵守本文件约定。

---

## 1. 项目定位与核心原则

### 1.1 项目目标
PinContract 面向嘉立创EDA专业版（`.eprj3` + 内置 `lceda-pro` 4.1.126+ CLI）与嵌入式固件协同开发，以 `pin_contract.yaml` 作为原理图、PCB 与固件之间的**上次确认同步基线（Last-Confirmed Baseline）**。

**最终产出形态（已拍板）：一个 agent skill**，而不是自带模型编排层的独立 CLI Agent。交付物是「1 份 `SKILL.md` 说明书 + 1 套确定性工具脚本」加 Phase 0 已验证的 EDA 驱动器；听懂人话与推理交给宿主助手（Codex / Kimi Code / zcode / DeepSeek Harness），PinContract 自身**不含**自调模型的编排层，不持有模型 API Key，不内置提示词（见 `docs/PRD.md` v2.0 与 `docs/SKILL_SPEC.md` §1）。

skill 以五个确定性子命令（`pincontract init / audit / guardrail / sync / remap`）提供以下四项能力：
1. **跨层语义审计（`audit`）**：联合解析 `.eprj3`/`.enet` 网表、ESP-IDF `board_pins.h` 与确定性芯片约束库，检出软硬错配及芯片级暗坑。
2. **硬件单边变更同步固件（`sync`）**：硬件改脚后自动定位旧固件引用、生成最小侵入补丁、编译校验并更新基线；双边同时改同一信号时阻断自动覆盖并触发三方裁决。
3. **经确认的单信号反向换脚（`remap`）**：自然语言由宿主解析为结构化参数（`--signal` / `--target-pin`，`--request` 仅记录原话），工具先出 Plan、经用户显式确认后在快照保护下通过 `lceda-pro` CLI 修改原理图网络标号并执行非交互全量更新 PCB，完成重开校验与固件同步，失败 100% 原子回滚。
4. **非法拦截护栏（Guardrail）**：对锁定脚、电源/地网络与物理非法请求 100% 拒绝且零文件写入。

### 1.2 核心架构信条
- **宿主负责推理，工具负责动手**：网表抽取、芯片规则校验、补丁与 Plan 生成、CLI 写回、快照与哈希比对、原子回滚必须由确定性代码实现，且不得包含任何模型调用；意图解析、流程编排、方案解释、歧义追问与向用户确认归宿主助手，并由 `SKILL.md` 约束其工作流与安全规则。任何一方都不得靠记忆背引脚表或手写 EDA 坐标，也不得替用户确认。
- **首版极度收敛（MVP 边界）**：首版聚焦 **1 块单页 ESP32-S3 样板 + 1 套可编译 ESP-IDF 固件 + 1 个 Skill（`SKILL.md` + `pincontract` 工具脚本）**。STM32 支持、多页原理图跨页写回、固件 Diff 自动改板、上板自检代码生成、MCP Server、Web 界面、自动布线，以及任何自调模型 API 的编排层，均属于 V2 或明确不做项，**禁止擅自引入造成范围蔓延**。
- **证据驱动交付**：所有进展与结论必须有可复现的命令、测试结果、前后哈希或 EDA 检查报告支撑，不得口头宣称“已通过”。

---

## 2. 标准目录结构与职责边界

本项目采用如下标准目录构成，所有新增文件必须按职责落位，不得在根目录随意堆放源码、配置或临时脚本：

```text
Project/
├── AGENTS.md                 # AI 开发总规范（本文件）
├── README.md                 # 中文项目说明、架构导览、目标验收表与一键复现指南
├── .agents/skills/pincontract/ # Skill 本体：`SKILL.md`（必需）与 `references/`（可选）；仓库内规范位置，四宿主的项目级发现根
├── docs/                     # 工程设计与过程真相源文档
│   ├── PRD.md                # 产品需求文档（需求范围、用户故事与分项验收口径）
│   ├── ARCHITECTURE.md       # 系统架构设计（宿主 → SKILL.md → 工具脚本的分层、模块边界、三方同步状态机、数据流）
│   ├── TASKS.md              # 阶段里程碑、任务拆解与实时进度追踪
│   ├── INTERFACES.md         # 接口规范与字段级契约真相源（pincontract 子命令、YAML Schema、lceda-pro 桥接协议、头文件宏约定、宿主调用边界）
│   ├── SKILL_SPEC.md         # Skill 形态规格（`SKILL.md` 结构与安全规则、工具脚本接口提炼、四宿主适配）
│   ├── TEST_PLAN.md          # 测试与验收方案（四项独立验收维度、埋雷案例、回滚与宿主跑测矩阵）
│   ├── PHASE0_SPIKE_REPORT.md # Phase 0 实测报告（七条坑、判据与回滚语义；已验证事实）
│   └── REAL_EDA_REPORT.md    # T0.5/T0.6/T3.2/T3.3 真实 ESP32-S3 样板与真机换脚/编译实测报告
├── src/                      # `pincontract` 统一入口与确定性工具引擎（`src/cli/`、`src/tools/*`，含生产 EDA 桥接 `src/tools/lceda/` 与 JS 原子脚本；不含任何模型调用）
├── include/                  # C/C++ 头文件与硬件-固件引脚契约头（如 ESP-IDF board_pins.h、公共接口头）
├── tests/                    # 自动化测试代码（单元测试、集成测试、非法零写入、回滚故障注入、端到端案例）
├── scripts/                  # 自动化脚本（Phase 0 EDA 驱动器与实测 JS 原子脚本、真实样板生成脚本 `build_real_esp32s3_sample.py`、skill 安装、文档链接检查、一键验收与宿主跑测脚本）
├── configs/                  # 项目配置与知识库（ESP32-S3 芯片约束库 YAML、pin_contract 基线模板、环境配置模板）
├── examples/                 # 示例样板：esp32s3-demo 离线逻辑夹具 + esp32s3-real 真实 ESP32-S3 .eprj3 工程（含可编译 ESP-IDF 固件与健康基线）
├── eval/report.md            # 一键离线验收报告（`scripts/run_eval.py` 生成；原始日志在已忽略的 `eval/runs/`）
├── .github/workflows/        # GitHub Actions CI 工作流（Lint、单测、Schema 校验、头文件编译门禁）
└── .gitignore                # Git 忽略规则（快照、临时运行产物、密钥与本地缓存）
```

> **目录与样本约束**：根 `PRD.md` 已迁入 `docs/PRD.md`（T0.1 完成），CI `repo-guardrails` 禁止根目录再出现 `PRD.md`；`LiIon-555-Breathing-Light/` 是只读参考样本（工程本体不入库，只提交其逐文件 SHA-256 基线 `tests/fixtures/phase0/555-baseline.sha256`），所有 Spike、测试与演示只能在它的**副本**上写入，严禁修改或覆盖原始样本；`.pi/` 为本地工具配置，不得入库。

---

## 3. 文档驱动开发（SSOT）与同步规则

### 3.1 开工前必读顺序
任何 AI Agent 接手任务前，按以下顺序读取最小必要上下文：
1. `AGENTS.md`（确认红线、目录边界与工作流）
2. `docs/TASKS.md`（确认当前所处 Phase、活跃任务及阻塞项）
3. `docs/PRD.md`（核对需求边界与 AC 验收标准）
4. `docs/ARCHITECTURE.md`、`docs/INTERFACES.md` 与 `docs/SKILL_SPEC.md`（确认模块边界、字段级契约、`SKILL.md` 结构与宿主适配）
5. `docs/TEST_PLAN.md`（确认需要补充或运行的验证用例）

### 3.2 文档与代码强同步约束
- **先契约后实现**：修改 CLI 参数、`pin_contract.yaml` 结构、芯片约束 YAML Schema、工具函数入出参或 `include/` 宏格式前，必须先更新 `docs/INTERFACES.md`。
- **架构变更必留痕**：增减核心模块、调整三方同步状态机或更改技术选型（如开发语言、主力宿主、编译校验方式）时，必须同步更新 `docs/ARCHITECTURE.md`。
- **任务状态实时维护**：开始、完成、拆分任务或发现新风险/阻塞时，必须在同一批次变更中更新 `docs/TASKS.md`。
- **验收口径一致**：变更测试案例或实测结果后，同步更新 `docs/TEST_PLAN.md` 及 `README.md` 中的目标验收表。
- **契约变更同 PR 同改**：任何修改 `docs/INTERFACES.md` 字段名、类型、默认值或退出码的变更，必须在同一 PR 内同步 `docs/SKILL_SPEC.md` §3/§4、`docs/ARCHITECTURE.md` §5 与 `docs/PRD.md` §5.3/§7 的对应描述（`docs/TASKS.md` §0.1 P5）。

---

## 4. 不可违背的工程红线（Hard Guardrails）

### 4.1 硬件与 EDA 操作红线
1. **严禁直接手写/拼接 EDA 底层图形坐标**：禁止让 LLM 直接修改 `.esch2` / `.epcb2` 内部坐标结构；硬件修改必须经由 `lceda-pro` 官方 CLI 与经过实测验证的桥接脚本执行。
2. **严禁在原始样本工程上做破坏性实验**：所有 Spike、集成测试与演示运行必须在工程副本上执行。
3. **Phase 0 先行铁律**：在 Day 1 本机 `lceda-pro` 4.1.126 单信号真实换脚 + 非交互全量更新 PCB + 重开 ERC/PCB 检查 Spike 跑通并沉淀真实行为前，不得基于臆测批量编写上层换脚业务逻辑。
4. **单信号换脚硬验收判据**：任何 `remap` 写入后，校验器必须逐项验证并记录：
   - 旧脚已脱网；
   - 新脚已入网；
   - 其余端点与无关走线保持一致；
   - 重开工程复跑原生 ERC 与 PCB 检查无新增非预期错误；
   - 换脚产生的预期飞线明确标记为 **「待布线（Expected Unrouted）」**。

### 4.2 状态机与写入安全红线
1. **默认 Dry-Run，确认后写盘**：`sync` 与 `remap` 默认只输出结构化 Plan / Unified Diff，只有同时带 `--apply --confirm`（`remap` 还需 `--plan-id`）才写盘；未经用户显式确认禁止修改任何工程、固件或基线文件，宿主不得替用户确认。唯一例外是 `pincontract init` 新建尚不存在的基线文件（目标已存在即 `Exit 10`）。
2. **三方冲突严禁静默覆盖**：当同一信号满足 `HW != Base` 且 `FW != Base` 且 `HW != FW` 时，必须阻断自动写入，展示 `Base / HW / FW` 三方对照表等待用户裁决。
3. **非法请求 100% 零写入**：涉及 `locked_pins`、电源/地网络（`GND`/`3V3`/`5V`/`VBUS` 等）或违反 `configs/` 芯片约束库（如 Strapping 禁忌、Flash/Octal PSRAM 占用脚、仅输入脚作输出等）的请求，必须在**确定性工具层二次硬拦截**，确保 `.eprj3`、固件与 `pin_contract.yaml` 前后 SHA-256 哈希完全不变。
4. **写前快照与 100% 原子回滚**：所有写入动作前必须对目标 `.eprj3` 与固件目录建立原子快照（存放在已忽略的 `.pincontract_snapshots/`）；任一环节失败时必须自动完整回滚，并用逐文件哈希校验确认 100% 还原（唯一例外：`pincontract init` 新建基线文件，走临时文件 + 同目录原子 rename + 失败清理，不建快照）。

### 4.3 芯片规则与安全红线
1. **规则源于数据手册**：ESP32-S3 引脚限制必须维护在 `configs/` 下的结构化 YAML 约束库中（按模组 profile 区分，如 `esp32_s3_n16r8`、`esp32_s3_generic`），每条规则附明确依据与严重级别（`P0/P1/P2`）。
2. **严禁泄露敏感信息**：禁止将 API Key、个人凭证或含密钥的 `.env` 提交进仓库；仅提交 `.env.example`。
3. **禁止硬编码本机绝对路径**：本机 `lceda-pro` 路径（如 `D:\lceda-pro\lceda-pro.exe`）与工具链路径必须通过环境变量（如 `LCEDA_PRO_BIN`）或 `configs/` 注入，并提供清晰缺省提示。

---

## 5. 各目录编写与代码规范

| 目录 | 编写规范与质量要求 |
| :--- | :--- |
| **`src/`** | `pincontract` 统一入口（`src/cli/`）与确定性工具引擎（`src/tools/*`）；不得包含任何模型调用、模型 SDK、API Key 或提示词，也不得反向依赖任何宿主；核心函数具备完整类型标注、清晰错误码与结构化日志；单函数职责单一，避免跨层直接耦合。 |
| **`.agents/skills/`** | Skill 本体。`SKILL.md` 的位置、体量与内容以 `docs/SKILL_SPEC.md` §2 为准（正文固定 10 节、≤ 350 行；frontmatter 仅 `name` + `description`）；S5 安全规则须与 `SKILL_SPEC.md` §2.8 逐字一致。`SKILL.md` 是说明书而非代码，只写明何时用、怎么调工具、什么不能做。 |
| **`include/`** | 存放 C/C++ 头文件与 ESP-IDF 引脚定义（如 `board_pins.h`）；保持清晰宏命名与注释；工具层生成补丁必须采用最小侵入 Unified Diff，严禁破坏无关宏与注释。 |
| **`configs/`** | 使用可校验的 YAML/JSON；芯片约束库与 `pin_contract.yaml` 必须有明确版本字段（`version`）与 Schema 校验，不把规则硬编码散落在业务代码中。 |
| **`scripts/`** | 兼容 Windows PowerShell（项目主开发环境）；支持 `--dry-run` 或副本工作目录；所有脚本以非零退出码明确表达失败，输出机器可解析的结果摘要。 |
| **`tests/`** | 必须按 PRD 四大独立维度分层组织（**审计命中与误报** / **HW→FW 与 NL→HW 合法变更分别统计** / **非法请求零写入哈希断言** / **故障注入原子回滚断言**），禁止用单一总通过率掩盖单类失败。 |
| **`.github/workflows/`** | CI 负责纯代码侧快速门禁：代码风格/Lint、类型检查、确定性解析器与状态机单测、YAML Schema 校验、`include/` 头文件语法/编译校验；依赖本机 `lceda-pro` GUI/CLI 的真实硬件验收在本地运行并留存可复现报告。 |

---

## 6. AI Agent 标准执行工作流

每次执行开发任务时，AI Agent 必须遵循以下 5 步闭环：

1. **定位任务与上下文**：阅读 `docs/TASKS.md` 与相关设计文档，确认本轮只解决 1 个清晰目标，不越界改动无关模块。
2. **先出方案再动代码**：在动手前明确：
   - 拟修改/新增的文件清单；
   - 涉及的接口或 Schema 变更（是否需先改 `docs/INTERFACES.md`）；
   - 验证方案（跑哪些测试、断言什么结果）。
   - 若遇到未拍板的架构前提（见第 8 节待定项），先与开发者确认，不擅自假设。
3. **最小化增量实现**：严格按目录规范落位代码与配置；保证修改可审查、可回滚、无多余副作用。
4. **运行验证并留证**：
   - 运行与改动相关的单元测试、Lint、头文件编译检查或 `scripts/` 实测脚本；
   - 涉及写入/护栏功能时，必须实际检查前后文件哈希与回滚恢复结果；
   - 如实汇报通过项、失败项与未运行项（例如环境未安装某工具链时明确说明，不得伪造通过）。
5. **更新文档与任务进度**：同步刷新 `docs/TASKS.md` 及关联文档，整理清晰变更摘要。

---

## 7. Git 提交与协作规范

本项目为赛期公开仓库，需保持真实、连续、可追溯的工程提交历史：

- **提交消息格式（Conventional Commits）**：
  - `feat(<scope>): ...` — 新增功能或工作流能力
  - `fix(<scope>): ...` — 修复缺陷或护栏漏洞
  - `docs(<scope>): ...` — 更新 `AGENTS.md`、`README.md`、`docs/*`
  - `test(<scope>): ...` — 新增或完善测试与验收用例
  - `refactor(<scope>): ...` — 不改变行为的结构重构
  - `chore(<scope>): ...` / `ci(<scope>): ...` — 脚本、配置、CI 流水线调整
- **提交前自检清单**：
  - [ ] 无临时文件、`.env`、`.pincontract_snapshots/`、`eval/runs/` 被误加入暂存区；
  - [ ] 对应 `tests/` 或 `scripts/` 验证已通过；
  - [ ] 若变更了接口、架构或任务状态，`docs/` 下对应文档已同步更新。
- **严禁危险操作**：未经用户明确指令，禁止执行 `git push --force`、`git reset --hard` 或重写已推送历史。

---

## 8. 当前环境基线与已拍板决策（2026-12-26）

AI Agent 开工前须知晓以下环境基线与 owner 已拍板决策（架构见 `docs/ARCHITECTURE.md` v2.0；决策与 `docs/PRD.md` §10.3 保持一致，并已同步固化至 `docs/ARCHITECTURE.md` §6）：

- **本机操作系统**：Windows（PowerShell）
- **嘉立创EDA专业版**：`lceda-pro` 4.1.126+（本机实测 4.1.128；通过环境变量 `LCEDA_PRO_BIN` 配置，本机参考路径 `D:\lceda-pro\lceda-pro.exe`）
- **ESP-IDF（可选）**：双模式固件编译校验的 `idf_build` 模式使用；本机已安装，`IDF_PATH` 参考 `D:\esp\v6.1\esp-idf`
- **仓库 LICENSE**：MIT（见根 [LICENSE](./LICENSE)）
- **已拍板决策（2026-12-26）**：
  1. **主力实现语言**：**Python 3.11+**（定稿；配合极简 JS 原子脚本调用 `lceda-pro`）；
  2. **P0 主力宿主**：**DeepSeek Harness（dsh）**（定稿；zcode 本机未安装，Codex / Kimi Code 作为 P1 横向对比仍待实测）；
  3. **固件编译校验方式**：**双模式定稿**——优先 `idf.py build`（`idf_build` 模式）；未装 ESP-IDF 时显式切换 `gcc`/`clang -fsyntax-only` 语法桩（`syntax_only` 模式），禁止把 `syntax_only` 冒充完整 build。本机已安装 ESP-IDF（`IDF_PATH=D:\esp\v6.1\esp-idf`）；
  4. **`remap --headless` 默认值**：**保持 `false`**，由 `SKILL.md` 固定传入（定稿）。

---

<!-- model-crew:begin -->
## 模型分工（model-crew）
- 主会话只写代码/应用修复/协调；仓库粗活一律委托子代理（新版 pi-subagents `subagent` 工具）：
  映射仓库→search；找调用点→grep；diff 审计→audit；测试运行→tests。
- 新版调用写法（旧参数 `confirmProjectAgents` 已移除）：
  - 单子代理：`subagent(agent="search", task="…", async=false, options={agentScope:"both"})`
  - 并行：`subagent(tasks=[{agent:"search", task:"…"}, {agent:"grep", task:"…"}], async=false, options={agentScope:"both"})`
  - 顺序链：`subagent(chain=[{agent:"search", task:"…"}, {agent:"audit", task:"…"}], async=false, options={agentScope:"both"})`
  - `agentScope` 放进 `options`（项目级代理用 `options={agentScope:"both"}`）；`tasks` 每项只接受 `{agent, task, cwd?, model?}`。
  - 新版默认异步后台执行；需要本轮同步拿结果时显式传 `async: false`，后台执行可用 `bg_wait` 等待。
  - 本机配置启用 `tasks`/`chain` 结构化写法（`disabledFeatures: ["workflow-scripts"]`），不要传 `workflow`/`args`；如需脚本 workflow 须先改该配置。
  - 需要真 worktree 隔离时传 `worktree: true`（顶层参数）。
- advisor 只在三时刻咨询：计划锁定前；同一错误第二次出现；结束前批准 diff。
- search/grep/audit 只读不得改文件；tests 只跑测试/构建命令不得改文件。
- 各环节模型见代理文件 frontmatter；改选择重跑 model-crew。
<!-- model-crew:end -->
