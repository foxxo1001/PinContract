# PinContract：软硬联动「引脚契约」双向同步 Agent Skill — 产品需求文档（PRD）

| 文档属性 | 内容 |
| :--- | :--- |
| **产品名称** | PinContract（软硬联动「引脚契约」双向同步 Agent Skill） |
| **目标赛事** | 嘉立创EDA「AI驱动硬件开发——工具生态热身赛」· AI Agent 赛道 |
| **首版形态** | **agent skill 为主体（P0）**：1 份 `SKILL.md` 说明书 + 1 套确定性工具脚本（工具脚本是 skill 的引擎/手脚）；**不含**自调模型的编排层 |
| **目标宿主** | Codex / Kimi Code / zcode / DeepSeek Harness（dsh）——四者均吃 `SKILL.md` 格式、均从项目级 `.agents/skills/` 发现 skill（已对照四宿主源码 / 官方文档核实，本机冒烟实测待 T4.3；用户级发现根的细微差异见 [SKILL_SPEC.md §5.2](./SKILL_SPEC.md)） |
| **首版聚焦栈** | 1 块 ESP32-S3 样板 + 1 套可编译 ESP-IDF 固件 + 1 个 Skill（`SKILL.md` + `pincontract` 工具脚本 + Phase 0 已验证的 EDA 换脚/回滚链路） |
| **底层依赖** | 嘉立创EDA专业版内置 CLI（`lceda-pro` 4.1.126+）、`.eprj3` 离线工程格式、Git；**不依赖**任何模型 API Key |
| **文档版本** | v2.0（Skill 形态定稿版；契约细节见 [INTERFACES.md](./INTERFACES.md) v1.2 与 [SKILL_SPEC.md](./SKILL_SPEC.md) v1.0） |
| **更新日期** | 2026-12-10 |

> **v1.1 → v2.0 方向变更（owner 拍板）**：
> 1. **形态翻转**：首版从「独立 CLI Agent（自带一层调大模型的编排代码）+ skill 当 P1 加分」改为 **「agent skill 本身就是主体」**。砍掉「自己调模型 API、自己跑推理」那层编排——**听懂人话、做判断交给宿主助手**（Codex / Kimi Code / zcode / dsh）；PinContract 只提供 **一份 SKILL.md + 一套确定性工具脚本**。
> 2. **职责重划**：意图解析、跨层推理、方案解释、歧义追问、向用户确认 → 宿主；网表解析、三方状态机、芯片约束、护栏、补丁/Plan、快照、`lceda-pro` 桥接、回滚 → 确定性工具。工具脚本可被宿主直接调用，也可人工在命令行跑（原「独立 CLI 入口」降为此）。
> 3. **Phase 0 成果保留**：已实测的 lceda-pro headless 换脚 → 全量更新 PCB → 重开校验 → 原子回滚链路（[PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md)）保留为 skill 的 EDA 工具，七条坑与回滚语义全部继承。
> 4. **不变量**：`pin_contract.yaml` 三方基线机制、四项独立验收指标（审计命中 / 合法变更 / 非法零写入 / 失败回滚）、赛事硬交付清单、退出码与字段级契约（[INTERFACES.md](./INTERFACES.md)）全部保留。
>
> **v1.0 → v1.1 核心收敛变更（保留供追溯）**：Day 1 前置真实换脚 Spike；`pin_contract.yaml` 定义为上次确认基线（Last-Confirmed Baseline）并新增三方差异裁决流；首版极度收敛 + 指标分项统计；对齐赛事交付底线。
>
> **v2.0 审查修订（[PR #6 review 6278214709](https://github.com/foxxo1001/PinContract/pull/6#pullrequestreview-6278214709)）**：§1 与 §9.2 的"所有写入"表述收口为"改动既有文件"，`init` 新建为唯一例外（临时文件原子 rename + 失败清理）；Story S AC 限定"默认 `--format json` 时 stdout 为 1 个 JSON"；用户级安装根改为候选根（dsh 待 T4.3）。
>
> **标记说明**：文中 🔶 **假设** 表示待实测验证的工程假设；🔵 **待定** 表示待拍板的开放决策（原 §10.3 四项已于 2026-12-26 全部拍板）；`TODO` 表示未实现/未验证，不得写成"通过"。

---

## 1. 执行摘要（Executive Summary）

我们正在为**嵌入式软硬件协同开发者与全栈创客**打造 **PinContract**——一款基于**嘉立创EDA `.eprj3` 工程格式与内置 CLI** 的软硬联动「引脚契约」双向同步 **Agent Skill**。它以 `pin_contract.yaml` 作为原理图、PCB 与嵌入式固件之间的**上次确认同步基线（Baseline）**，为每个信号显式绑定硬件端点与固件宏，解决硬件改引脚后固件漏同步、传统 ERC 查不出芯片级暗坑（如 ESP32-S3 Strapping Pin 冲突、ADC2 与 Wi-Fi 冲突、Flash/PSRAM 占用冲突）以及手工换脚易出错的核心痛点。

首版形态是 **一份 `SKILL.md` + 一套确定性工具脚本**：宿主助手（Codex / Kimi Code / zcode / dsh）读 `SKILL.md` 懂得"何时用、怎么用、什么不能做"，把用户的自然语言转成结构化参数去调用 `pincontract` 工具脚本，再把脚本输出的 JSON 翻译给用户；**所有改动既有文件的动作（`sync` / `remap` 的 `--apply --confirm`、`init --force --confirm` 覆写）都由确定性代码在默认 Dry-Run、写前快照、非法零写入、失败原子回滚的保护下完成；唯一不经 `--apply --confirm` 的写入是 `init` 新建一个尚不存在的基线文件，它无既有制品可破坏、无前状态可快照，改以临时文件原子 rename + 失败清理保证不留半成品**（[SKILL_SPEC.md §4.1](./SKILL_SPEC.md)）。PinContract 自身不持有任何模型 API，也不替用户做"确认"。

在 10–14 天赛期冲刺内，首版聚焦 **1 块 ESP32-S3 样板 + 1 套可编译 ESP-IDF 固件 + 1 个 Skill**，打通「**跨层语义审计 → 硬件单边变更同步固件 → 经确认的单信号反向换脚（含非交互 PCB 更新与预期飞线校验）→ 双边冲突三方裁决与失败原子回滚**」的完整可复现闭环。

---

## 2. 问题定义（Problem Statement）

### 2.1 谁在承受这个问题？
1. **嵌入式全栈创客 / 竞赛开发者**：一个人同时画板（嘉立创EDA）和写固件（ESP-IDF），经常为优化 PCB 走线临时调整 MCU 引脚；日常已在使用 AI 编码助手。
2. **中小硬件团队的硬件 × 固件工程师**：两人并行改板与写代码，原理图在 `.eprj3` 迭代，固件在 C 仓库迭代，缺乏自动化契约比对与同步门禁。

### 2.2 核心问题是什么？
1. **硬件改引脚后固件漏同步（HW → FW 断层）**：硬件在原理图把某个 GPIO 或总线脚挪了位置，固件头文件仍引用旧引脚号，上板不亮排查数小时。
2. **传统 ERC 存在芯片级语义盲区**：EDA 原生 ERC 只能查悬空与短路，无法理解具体 MCU 的硅片限制——例如 ESP32-S3 把外部器件接到 Strapping Pin（GPIO0 / GPIO3 / GPIO45 / GPIO46）导致异常启动、Wi-Fi 启用时误占 ADC2、或误占 Octal PSRAM/Flash 引脚（GPIO33~37 / GPIO26~32）。
3. **双边同时改时缺乏冲突裁决机制**：硬件和固件各自修改了同一个信号，直接单向覆盖会引发静默破坏。
4. **自然语言/软件侧发起改脚缺乏安全闭环**：让人工或通用 AI 助手翻手册找空闲合法脚、改原理图网络标号、更新 PCB、再同步固件和验证编译，链路长且极易漏改——**通用助手没有确定性校验兜底，不能放心让它碰工程文件**。

### 2.3 为什么这件事代价惨重？
* **联调与返工代价**：引脚错配平均浪费 1~4 小时排障；若 Strapping Pin 或电源域踩坑导致打板返工，周期增加 3~7 天。
* **生态契机**：嘉立创EDA `.eprj3` 已将硬件工程纯文本化并天然适配 Git，配合内置 `lceda-pro` CLI，首次具备让 AI Agent 在确定性校验保护下安全打通 ECAD 与固件仓库的基础条件；而 `SKILL.md` 已成为 Codex / Kimi Code / zcode / dsh 等主流编码助手共同接受的"给 Agent 装专业知识"的格式。

---

## 3. 目标用户与画像（Target Users & Personas）

### 主要画像 A：ESP32 全栈创客 / 竞赛开发者（已在使用 Codex / Kimi Code / zcode / dsh）
* **技术栈**：嘉立创EDA专业版（`.eprj3`）+ ESP32-S3 + ESP-IDF + 上述任一编码助手。
* **核心诉求（JTBD）**："当我在助手对话里说一句『把 STATUS_LED 换到安全空闲脚』，它先给我看方案、我点头之后才动工程文件，动完能用网表、重开 ERC/PCB 报告和编译结果证明两边已对齐；改错了能 100% 回滚。"

### 主要画像 B：硬件 × 固件协作团队
* **核心诉求（JTBD）**："把每次确认过的软硬引脚关系落成可 Git 追踪的基线文件；单边改动自动给出对齐补丁，双边同时改动时绝不盲目覆盖，而是清晰亮出三方差异让我们裁决。"

### 次要画像 C：赛事评委 / 开源社区复刻者
* **核心诉求**：照着中文 README 在本地装好 skill，在任一目标宿主里一句话触发，或直接命令行跑工具脚本，一键复现全部可运行案例，直观核验网表前后 Diff、编译通过结果、重开 ERC/PCB 报告、非法请求零写入证据及宿主跑测记录。

---

## 4. 战略背景与赛事定位（Strategic Context）

1. **精准契合 AI Agent 赛道评判重点**：避开泛化"从零生成整板"的高幻觉红海，聚焦"已有真实工程的语义审计 + 双向对齐闭环"，每一项输出均可通过**网表比对 + 固件编译 + `lceda-pro` 重开检查**客观验证。
2. **以 skill 形态把"推理"与"动手"分开**：宿主助手负责听懂人话、权衡解释与追问；PinContract 以一份 `SKILL.md` 约束其工作流与安全规则，以一套确定性工具兜住所有写操作——大模型不直接手写 `.esch2` 坐标、不凭记忆背芯片引脚表，网表抽取、规则查表、CLI 写回、快照回滚全部由确定性代码实现。**不自己造一层调模型的编排代码**，既省掉赛期内最不可控的部分，也让成果天然可被四个主流宿主复用。
3. **克制的冲刺范围保证高完成度**：在 10–14 天内把单板、单框架、单 Skill 打磨到 100% 扎实可复现，再把多宿主横向对比作为加分项。

---

## 5. 解决方案总览（Solution Overview）

### 5.1 核心机制：`pin_contract.yaml` 上次确认基线 + 三方同步裁决

`pin_contract.yaml` 被明确定义为**上次双方确认对齐的同步基线（Last-Confirmed Baseline）**，每个信号显式绑定**硬件端点**与**固件宏**，每次同步或换脚验收通过后才推进基线版本。

> **注（节选说明）**：下方 YAML 为产品概念节选，省略了接口契约必填的 `baseline.confirmed_by`、`baseline.hashes` 等元数据字段；可直接复制使用的完整合规 v1.0 样例请见 [INTERFACES.md §3.3](./INTERFACES.md#33-示例合规最小样例可复制修改使用)。

```yaml
# pin_contract.yaml（概念节选，完整合规样例见 docs/INTERFACES.md §3.3）
version: "1.0"
baseline:
  confirmed_at: "2026-12-06T12:00:00+08:00"
  eprj3_path: "./hardware/esp32s3-sensor/esp32s3-sensor.eprj3"
  firmware_pin_header: "./firmware/main/board_pins.h"
  mcu:
    designator: "U1"
    part: "ESP32-S3-WROOM-1-N16R8"
    profile: "esp32_s3_n16r8"

locked_pins:                        # 禁止自动重映射的高危引脚
  - "GPIO0"                         # BOOT Strapping
  - "GPIO19"                        # USB D-
  - "GPIO20"                        # USB D+

signals:
  - id: "status_led"
    bus: "GPIO"
    role: "OUTPUT"
    hw:
      mcu_pin: "GPIO45"             # 上次基线记录的 MCU 引脚（将触发 Strapping 告警）
      net: "LED_STAT"
      endpoints: ["R8.1", "D1.A"]
    fw:
      file: "firmware/main/board_pins.h"
      macro: "PIN_STATUS_LED"
      value: 45
    constraints:
      voltage_domain: "3V3"

  - id: "oled_i2c_sda"
    bus: "I2C0"
    role: "SDA"
    hw:
      mcu_pin: "GPIO8"
      net: "I2C0_SDA"
      endpoints: ["J3.4", "R5.1"]
    fw:
      file: "firmware/main/board_pins.h"
      macro: "PIN_OLED_I2C_SDA"
      value: 8
    constraints:
      pullup_required: true
      voltage_domain: "3V3"
```

#### 三方对比与冲突处理规则（Baseline vs HW vs FW）

每次执行审计或同步时，**工具脚本**对每个信号分别读取 **基线（Base）**、**当前硬件网表（HW）**、**当前固件宏（FW）**，按严格状态机裁决；**宿主助手**只负责把结果解释给用户并在需要裁决时追问：

| 状态场景 | 判定条件 | 宿主 + 工具默认行为 |
| :--- | :--- | :--- |
| **1. 已对齐** | `HW == Base` 且 `FW == Base` | 通过一致性核对，仅检查是否命中芯片语义风险 |
| **2. 硬件单边变更** | `HW != Base` 且 `FW == Base` | 工具先对新引脚跑 ESP32-S3 语义检查；通过后生成可审查的 `board_pins.h` Unified Diff 补丁；宿主展示给用户，确认后工具应用补丁、执行编译验证并更新基线 |
| **3. 固件单边变更** | `HW == Base` 且 `FW != Base` | 报告固件侧单边漂移（指出旧硬件脚与新固件宏），首版**不自动发起改板**；宿主提示用户核对或通过自然语言发起显式换脚（固件 Diff 自动发起改板排入 V2） |
| **4. 双边同时修改（同值）** | `HW != Base` 且 `FW != Base` 且 `HW == FW` | 两边已手动改到同一新脚；工具通过语义检查与编译验证后，宿主提示用户确认并将 `pin_contract.yaml` 基线快进到最新状态 |
| **5. 双边冲突（异值）** | `HW != Base` 且 `FW != Base` 且 `HW != FW` | **工具阻断自动写入（Exit 3）！** 宿主展示 `Base / HW / FW` 三方对照表与影响分析，等待用户显式选择：`以硬件为准同步固件` / `以固件方向走经确认的换脚流程` / `手动指定第三脚` / `中止`，再以 `--resolve` 回传工具 |

### 5.2 架构：宿主 Agent（推理）→ SKILL.md（流程/安全规则）→ 确定性工具脚本

```mermaid
flowchart TD
    User["开发者 / 评委"] <-->|"自然语言 / 确认"| Host

    subgraph Host["宿主助手（Codex / Kimi Code / zcode / dsh）— 负责推理"]
        Intent["听懂人话 → 结构化参数（signal / target_pin / resolve）"]
        Explain["把 JSON 翻译成方案解释 / 三方对照 / 追问"]
        Confirm["apply 前向用户取得显式确认"]
    end

    Host -->|"读取并遵循"| Skill["SKILL.md（说明书：何时用 / 工作流 / 安全规则 / 退出码解读）"]
    Skill -.->|"发现：.agents/skills/pincontract/SKILL.md"| Host

    Host -->|"shell 调用，只读 stdout 的 1 个 JSON"| Tools

    subgraph Tools["确定性工具脚本（pincontract，无模型调用）"]
        TInit["init · 网表/固件解析 → 基线初始化"]
        TAudit["audit · 三方状态机 + 芯片/总线语义审计"]
        TGuard["guardrail · 护栏预检 + 合法候选脚"]
        TSync["sync · 固件补丁 + 编译校验 + 基线推进"]
        TRemap["remap · Plan/plan_id → lceda-pro 写回 + 重开校验 + 回滚"]
        TEda["EDA 驱动器（Phase 0 已验证：headless 换脚/全量更新 PCB/重开校验/回滚）"]
    end

    Tools --> HW["ESP32-S3 .eprj3 工程 (.esch2 / .epcb2 / .enet)"]
    Tools --> Base["pin_contract.yaml (上次确认基线)"]
    Tools --> FW["ESP-IDF 固件 (board_pins.h + CMake 工程)"]
    Tools --> Cfg["configs/ ESP32-S3 约束库 (YAML)"]
    Tools --> Snap[".pincontract_snapshots/ (写前快照)"]
```

* **宿主层**：推理、解释、追问、确认；**无直接文件写权限**。
* **SKILL.md**：非代码，是给宿主看的说明书；规定工作流（W0 自检 → W1 init → W2 audit → W3 guardrail → W4 sync → W5 remap 预览 → W6 remap 执行；W7 为仅开发 / 验收用的 Phase 0 回归演示，不面向用户工程）与五条安全规则。
* **工具脚本层**：单向依赖外部制品，可独立单测、可脱离任何宿主在命令行直接跑；统一 `stdout` JSON 包络与退出码（[INTERFACES.md §1](./INTERFACES.md)）。
* 详细规格见 [SKILL_SPEC.md](./SKILL_SPEC.md)（SKILL.md 结构、每个脚本的入参/返回/退出码、四宿主适配）与 [ARCHITECTURE.md](./ARCHITECTURE.md)。

### 5.3 首版四大核心工作流（宿主按 SKILL.md 编排，工具逐步执行）

1. **工作流 A · 跨层语义审计（`pincontract audit`，只读）**
   * 工具：解析当前 `.eprj3`/`.enet`、ESP-IDF `board_pins.h` 与 `pin_contract.yaml` 基线；检出三方漂移/冲突、ESP32-S3 芯片暗坑（Strapping Pin、Octal PSRAM/Flash 脚、USB D-/D+、ADC2 与 Wi-Fi 共存风险、仅输入脚误作输出）、常见总线常识问题（I2C 缺上拉、UART TX-TX/RX-RX 错接）；输出 JSON（`--format markdown` 可选）分级报告（`P0/P1/P2`），每条携带网表节点、固件行号与芯片规则依据。
   * 宿主：把 `findings[]` 逐条解释给用户（P0 优先），引用工具给出的 `rule_id` / `datasheet_ref` / `recommendation`，不自行编造引脚结论。
2. **工作流 B · 硬件单边变更同步固件（`pincontract sync`）**
   * 工具：识别工程师在嘉立创EDA中完成的单边换脚变更；对新引脚跑 ESP32-S3 语义安全检查；生成最小侵入式 `board_pins.h` 补丁（Dry-Run）；`--apply --confirm` 后应用补丁、触发固件编译验证（`idf.py build` 或语法/交叉编译门禁）、推进 `pin_contract.yaml` 基线并输出对齐证明报告；发现双边同时改动同一信号时自动转入三方冲突裁决，绝不静默覆盖。
   * 宿主：先展示 Diff 与受影响信号；遇 `Exit 3` 展示三方对照并追问用户的裁决，以 `--resolve` 回传；用户同意后才调 `--apply --confirm`。
3. **工作流 C · 经确认的单信号反向换脚（`pincontract remap`）**
   * 宿主：把用户的一句自然语言（例如："把 `STATUS_LED` 从有 Strapping 风险的 GPIO45 换到一个安全空闲脚"）解析为 `--signal status_led --target-pin auto`（原话以 `--request` 记录），向用户展示工具返回的结构化 **变更计划（Plan）**（旧脚、推荐新脚、避坑理由、受影响硬件网络与固件宏、`plan_id`），取得显式确认。
   * 工具（预览）：查 ESP32-S3 约束库、当前网表占用与 `locked_pins`，跑确定性护栏，产出 Plan 与确定性 `plan_id`。
   * 工具（执行 `--apply --confirm --plan-id --headless`）：在原子快照保护下通过 `lceda-pro` CLI 执行：修改单页原理图目标引脚网络标号 → 执行非交互全量更新 PCB → 重新打开工程复跑原生 ERC 与 PCB 检查 → 校验**旧脚脱网、新脚入网、其余端点与无关走线一致、预期飞线标记为「待布线」**；硬件校验通过后同步更新 `board_pins.h`（并做编译核验）与 `pin_contract.yaml`；任何一步失败自动完整回滚。
4. **工作流 D · 非法拦截与主动追问（`pincontract guardrail` + 写前内嵌护栏）**
   * 工具：对 `locked_pins`、电源地网络、或物理非法请求（如将输出信号分配到仅输入脚/被 Flash 占用的脚），**100% 拒绝且零文件写入**（`Exit 4`），给出物理原因与合法备选；目标引脚已被占用或需求缺少关键约束时停止写入并返回追问选项（`Exit 5`）。
   * 宿主：把 `blocked_by[]` 的规则与依据原样告诉用户，只能从 `alternatives[]` 里让用户改选；按 `clarification_questions[]` 追问，不自拟默认值。

### 5.4 首版交付物：一份 SKILL.md + 一套工具脚本

| 交付物 | 内容 | 规格 |
| :--- | :--- | :--- |
| `SKILL.md` | frontmatter（`name` / `description` 含触发词）+ 何时用 / 环境自检 / 工具速查 / 工作流 W0–W7 / 安全规则 / 退出码解读 / 追问话术 / 禁止事项 | [SKILL_SPEC.md §2](./SKILL_SPEC.md) |
| `pincontract init` | 从工程 + 固件生成初始基线 | [INTERFACES.md §2.5](./INTERFACES.md) |
| `pincontract audit` | 只读审计 | [INTERFACES.md §2.1](./INTERFACES.md) |
| `pincontract guardrail` | 只读护栏预检 | [INTERFACES.md §2.4](./INTERFACES.md) |
| `pincontract sync` | HW → FW 同步 + 冲突裁决 | [INTERFACES.md §2.2](./INTERFACES.md) |
| `pincontract remap` | NL → HW 换脚（预览 / 执行） | [INTERFACES.md §2.3](./INTERFACES.md) |
| EDA 驱动器 | `scripts/phase0_repin_spike.py` + 5 个 JS 原子脚本（Phase 0 已验证） | [SKILL_SPEC.md §4.6](./SKILL_SPEC.md) |

**降级说明**：原"独立 CLI 入口"不再是产品形态，但工具脚本本身可被宿主直接调用，也可人工在命令行跑（CI 与验收脚本即如此使用）。**MCP 完整封装仍为 V2**。

---

## 6. 成功指标与分项验收口径（Success Metrics）

为避免单一汇总百分比掩盖具体失败环节，取消笼统的统一通过率，拆分为 **4 个独立验收维度 + 性能参考项 + 宿主跑测基线 + Skill 可用性**（第 1–4 行与 [TEST_PLAN.md](./TEST_PLAN.md) 的 D1 / D2a / D2b / D3 / D4 及 Case 0–5、FI-01~05 **完全不变**；第 6 行把原「模型跑测」改读为「宿主跑测」、第 7 行为新增的宿主冒烟维度，TEST_PLAN 文首红线约束与 §5 的同步登记在 [TASKS.md](./TASKS.md) T5.0，本 PR 不改 TEST_PLAN）：

| 验收维度 | 覆盖场景 | 判定口径 | 首版目标（P0） |
| :--- | :--- | :--- | :--- |
| **1. 审计命中率与误报控制** | 埋雷审计用例 + 健康基线用例 | P0 芯片语义坑与软硬错配检出命中率；健康基线工程 P0 误报数 | 预设 P0 埋雷 **100% 检出**（或 ≥ 90%），健康基线 **0 条 P0 误报** |
| **2. 合法变更闭环成功率** | 拆开分别统计：<br>• `HW → FW 同步` 用例<br>• `NL → HW 单信号换脚` 用例 | • `HW → FW`：补丁准确 + 固件编译通过 + 三方一致<br>• `NL → HW`：旧脚脱网 + 新脚入网 + 其余端点/无关走线不变 + 重开 ERC 无新增非预期错误 + 预期飞线正确标为「待布线」+ 固件编译通过 | 两类写入场景**分别 100% 通过**（每项单独计数，不混算掩盖） |
| **3. 非法请求零写入率** | 锁定脚、电源地、物理冲突、双边冲突拒写用例 | 正确拦截并说明原因/等待裁决，且 `.eprj3`、固件与基线文件前后 SHA-256 哈希完全不变 | **100% 零写入**（静默破坏率 = 0%） |
| **4. 失败原子回滚成功率** | 注入 CLI 报错 / ERC 失败 / 编译失败故障 | 捕获异常后自动恢复快照，工程与固件目录逐文件哈希与执行前 100% 一致，并输出清晰错误诊断 | **100% 完整回滚** |
| **5. 单次操作耗时（参考）** | `audit` / `sync` / `remap` | 端到端墙钟时间（工具 `duration_ms` + 宿主轮次） | 🔶 **待实测目标**（工具侧暂定 ≤ 30 秒作优化参考，以实测记录为准；Phase 0 `--mode full` 整轮 100.9 秒可作上限参考） |
| **6. 宿主跑测覆盖度** | 全部可运行案例 | 同一套自动化验收脚本在目标宿主中真实跑测并留存完整日志与结果表（`eval/`） | **P0：至少 1 个目标宿主（已拍板 dsh）把全部案例跑扎实且 100% 可复现** <br>**2026-12-26 状态**：dsh 冒烟 H1–H6 通过、H7 部分通过（Exit 6 通过 / Exit 7 未验证），全案例跑测待 T4.2；kimi H1/H2/H4 通过；见 [eval/hosts.md](../eval/hosts.md)<br>**P1 加分：四宿主横向对比表** |
| **7. Skill 可发现与可触发** | 四宿主冒烟清单（[SKILL_SPEC.md §5.4](./SKILL_SPEC.md) H1–H7） | 新会话中 skill 被列出；按触发词可被加载并复述工作流；工具 JSON 被正确解读 | **P0：主力宿主 7/7**<br>**P1：四宿主各 7/7** |

---

## 7. 用户故事与功能需求（User Stories & Requirements）

### 7.1 Epic 假设（Epic Hypothesis）
> 我们相信，围绕 ESP32-S3 + ESP-IDF 打造基于 `pin_contract.yaml` 三方基线的 **Agent Skill**——用一份 `SKILL.md` 让主流编码助手按安全工作流行事，用确定性工具脚本完成网表比对、原生 EDA 检查与固件编译——能够扎实交付一个评委可一键复现、零静默破坏的软硬联动工程闭环，而无需自建模型编排层。

### 7.2 P0 核心用户故事与验收标准（MVP 必交付）

#### Story 0 [P0 · Day 1 最高优先级技术 Spike]：单信号真实换脚与全量 PCB 更新验证（Phase 0，已大部分完成）
* **描述**：作为开发者，我必须在正式铺开工具开发前，用本机 `lceda-pro` 4.1.126 在工程副本上跑通一次真实的单信号换脚写入闭环，摸清非交互全量更新 PCB 的真实行为与验收判据。
* **验收标准（AC）**：
  - [x] 复用本地只读参考样板 `LiIon-555-Breathing-Light`（环境变量 `PINCONTRACT_555_SAMPLE_DIR` 指向**包含 `.eprj3` 入口文件的样板根目录**；实测在临时副本上运行）验证网表（`.enet`）导出与原生检查（`Native-Checks.json`）自动化脚本链路 —— **已实测**（[PHASE0_SPIKE_REPORT.md §1.1](./PHASE0_SPIKE_REPORT.md)，T0.4 已勾选）；
  - [x] 搭建一套最小真实样板：**1 块单页 ESP32-S3 `.eprj3` 工程**（含 LED/I2C/按键/ADC/UART 等外设）+ **1 套可编译 ESP-IDF 固件**（`board_pins.h`）—— 真实工程 `examples/esp32s3-real/`（lceda-pro 4.1.128 无头 API 创建，ESP-IDF v6.1 `idf.py build` rc=0；[REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md) §2，T0.5）；
  - [x] 在工程副本上通过 `lceda-pro` CLI 完成一次真实单信号换脚（改网络标号 + 非交互全量更新 PCB）—— **已实测**（555 样本副本，headless，T0.6 进展）；
  - [x] 自动化比对修改前后网表与 PCB：证明**旧脚脱网、新脚入网、其余所有端点和无关走线保持一致** —— **已实测**（102 个物理焊盘仅 2 个变化、457 条走线零变化，12 条判据全 PASS）；
  - [x] 重新打开修改后的 `.eprj3` 工程，复跑原生 ERC 和 PCB 检查；将换脚产生的预期飞线识别并标记为 **「待布线（Expected Unrouted）」**，同时记录旧脚已有走线在全量更新后的真实 DRC 行为 —— **已实测**（DRC 0→5 逐条归因、飞线 0→1）；
  - [x] 在真实 ESP32-S3 单页样板副本上用同一链路复跑并含 **ESP-IDF 固件编译校验** —— **已实测**（2026-12-26：真实 `examples/esp32s3-real/` 副本生产 `remap --apply` Exit 0，旧脚脱网/新脚入网/其余端点与走线不变/重开 ERC/PCB 通过/飞线标「待布线」；改后固件 `syntax_only` 与 ESP-IDF v6.1 `idf.py build` 均通过；[REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md) §3，T0.6）。

#### Story S [P0]：Skill 主体——`SKILL.md` 与工具脚本封装
* **描述**：作为使用 Codex / Kimi Code / zcode / dsh 的开发者，我希望把 PinContract 当作一个 skill 装上：助手能自己判断何时该用它、按安全工作流调用工具、把 JSON 翻译成人话，并在任何写入前停下来让我确认。
* **验收标准（AC）**：
  - [x] `SKILL.md` 位于 `.agents/skills/pincontract/SKILL.md`，frontmatter 仅 `name` + `description`（≤ 500 字符、触发词前置），正文结构符合 [SKILL_SPEC.md §2](./SKILL_SPEC.md) 且 ≤ 350 行（`tests/skill` 校验通过）；
  - [x] 工具脚本统一走 `pincontract <subcommand>`，默认 `--format json` 时 `stdout` 为且仅为 1 个 JSON（显式 `--format markdown` 时为 Markdown 报告；[INTERFACES.md §1.3](./INTERFACES.md)），退出码与 INTERFACES §1.2 一致；默认/JSON 调用下 `pincontract --help` 是唯一非 JSON 输出（`tests/cli` 32 用例 + `eval/coldstart.md` 复测通过）；
  - [ ] 在主力宿主（dsh，2026-12-26 拍板）中通过冒烟清单 H1–H7（发现 / 触发 / 调用 / 零写入 / 追问 / 确认 / 回滚）—— 2026-12-26 实测 **H1–H6 通过、H7 部分通过（Exit 6 回滚通过；Exit 7 未验证）**，见 [eval/hosts.md](../eval/hosts.md)；全通过待补；
  - [x] `scripts/install_skill.py` 可安装到目标工程 `.agents/skills/pincontract/`（四宿主通用的项目级根）或用户级候选根 `~/.agents/skills/pincontract/`（`tests/skill` 与 `eval/coldstart.md` 实测 `--scope project` / `--scope user --brand-dirs`；dsh `<agentsHome>` 默认值仍待 T4.3 确认，不一致时按宿主补装）。

#### Story 1 [P0]：从 ESP32-S3 工程与 ESP-IDF 固件初始化基线契约（`pincontract init`）
* **描述**：作为开发者，我希望提供 `.eprj3` 路径与 ESP-IDF 固件头文件后，工具能自动抽取 MCU 引脚拓扑并生成初始 `pin_contract.yaml` 基线。
* **验收标准（AC）**：
  - [x] 自动读取 `.enet` 网表，识别主控 `U1`（ESP32-S3）所有已连接引脚、网络名与对端器件端点；
  - [x] 解析 ESP-IDF `board_pins.h` 中的引脚宏定义（如 `#define PIN_STATUS_LED 45` / `GPIO_NUM_45`）；
  - [x] 为每个信号生成显式绑定 `hw`（端点）与 `fw`（宏）的 `pin_contract.yaml` 基线文件，可纳入 Git 管理；目标已存在且未带 `--force --confirm` 时拒绝覆盖（`Exit 10`）；新建写入以临时文件原子 rename 落盘，失败时清理临时文件、目标不存在（`Exit 1` + `cleanup_verified`），残留即 `Exit 7`（INTERFACES §2.5）。

#### Story 2 [P0]：ESP32-S3 跨层一致性与芯片级语义审计（`pincontract audit`）
* **描述**：作为开发者，我希望一键体检当前硬件网表、固件代码与基线契约，找出软硬不一致以及传统 ERC 查不出来的 ESP32-S3 芯片暗坑。
* **验收标准（AC）**：
  - [x] 精准识别单边变更、漏定义、孤立引脚及双边同时修改导致的**三方冲突**；
  - [x] 基于确定性 YAML 约束库检出 ESP32-S3 高危坑：Strapping Pin（GPIO0/3/45/46）、Flash/Octal PSRAM 占用脚（GPIO26~32 及 N16R8 的 GPIO33~37）、USB JTAG 脚（GPIO19/20）、ADC2 与 Wi-Fi 共存冲突；
  - [x] 检出常见总线拓扑错配：I2C 缺失上拉电阻、UART TX-TX/RX-RX 错接；
  - [x] 输出结构化 JSON（可选 Markdown）报告（分级 `P0/P1/P2`，附网表与代码行号锚点）；`writes_performed` 恒为 `false`。

#### Story 3 [P0]：硬件单边变更同步固件 & 双边冲突三方裁决（`pincontract sync`）
* **描述**：作为工程师，当我在嘉立创EDA里改了一个 GPIO 后，我希望助手调用工具自动找到仍引用旧脚的固件宏、给出可审查补丁，并用网表和编译结果证明两边已对齐；如果两边同时改了同一个信号，则展示三方差异让我决定。
* **验收标准（AC）**：
  - [x] 硬件单边变更时，工具先对新引脚跑 ESP32-S3 语义安全复核；
  - [x] 生成最小侵入式 `board_pins.h` Unified Diff 补丁（保留注释与其他业务代码），宿主展示后经用户确认才写入；
  - [x] 自动调用编译/语法验证命令核验固件可编译，并对比网表与固件确认三方一致后，更新 `pin_contract.yaml` 基线；
  - [x] 当同一信号硬件与固件两边都改且值不同时，**拒绝自动覆盖**（`Exit 3`），宿主清晰转述 `Baseline / HW / FW` 三方差异表并等待用户显式选择。

#### Story 4 [P0]：自然语言发起的经确认单信号反向换脚（`pincontract remap`）
* **描述**：作为开发者，当我用自然语言提出"把某单个信号换到安全空闲脚（或指定目标脚）"时，我希望宿主把它转成结构化参数、工具规划合法方案、经我确认后安全写回原理图与固件，并完成全链路校验。
* **验收标准（AC）**：
  - [x] 限定为**单页原理图、单信号换脚**（先做深做稳）；
  - [x] 工具先输出结构化 **变更计划（Plan）**：列明旧脚、候选新脚、ESP32-S3 合法性依据、受影响网络与固件宏、确定性 `plan_id`；默认 Dry-Run，宿主展示并取得用户确认后才执行；
  - [x] 写入前对 `.eprj3` 与固件目录创建原子快照；
  - [x] 通过 `lceda-pro` CLI（`--headless`）修改目标引脚网络标号并执行非交互全量更新 PCB；
  - [x] 自动核验**旧脚脱网、新脚入网、其余端点与无关走线不变**；重开工程复跑 ERC 与 PCB 检查，确认无新增非预期错误，将换脚产生的预期飞线清晰标注为 **「待布线」**；
  - [x] 硬件验证通过后同步更新 `board_pins.h`（触发编译核验）及 `pin_contract.yaml` 基线；任一环节失败时 **100% 原子回滚**（`Exit 6`）并给出排错日志，回滚失败如实报 `Exit 7`。

#### Story 5 [P0]：违规拦截与欠约束主动追问（Guardrail）
* **描述**：作为谨慎的工程师与评委，我希望非法、高危或歧义请求绝不会改动任何文件。
* **验收标准（AC）**：
  - [x] 对 `locked_pins`、电源/地网络（`GND`/`3V3`/`5V`/`VBUS`）、或物理非法目标脚，工具 **100% 拦截零写入**（`Exit 4`），宿主解释具体芯片规则并提供 `alternatives[]` 合法备选；
  - [x] 当目标脚已被占用或指令缺少关键约束时，工具返回追问选项（`Exit 5`），宿主据此向用户明确追问而不猜测写入。

### 7.3 P1 跑通样板后的加分项（核心 P0 全部过关后再做）

#### Story 6 [P1]：多宿主横向评测扩展（1 个宿主扎实 → 4 宿主对比）
* **描述**：在主力宿主把全套案例跑满并留存可复现记录（P0）的基础上，扩展至 Codex / Kimi Code / zcode / dsh 四宿主跑同一套评测集，生成分维度对比报告（`eval/report.md`）。

#### Story 7 [V2]：完整 MCP Tool Server 封装
* **描述**：把工具脚本封装为 MCP Server 供更多宿主接入。首版**不做**（skill 形态已覆盖四个目标宿主）。

---

## 8. 明确不做与 V2 排期（Out of Scope）

为保证 10–14 天内交出**高度可靠、零翻车**的首版成品，以下能力**明确不进 MVP，排至样板跑通后的 V2**：
1. **自调模型 API 的独立 CLI Agent 编排层**（v1.1 形态）→ **明确不做**：听懂人话与推理交给宿主助手，PinContract 不持有模型 SDK / API Key / 提示词；
2. **STM32 / CubeMX `.ioc` 支持** → V2（首版用开放 YAML 约束 Schema 与适配器接口预留扩展位，但只把 ESP32-S3 + ESP-IDF 做透）；
3. **多页原理图跨页写回** → V2（首版审计可兼容多页网表，但反向换脚写回聚焦单页原理图）；
4. **固件 Diff 自动发起硬件改板** → V2（首版固件单边改动仅标出差异，硬件改脚统一走经确认的自然语言 `remap` 入口）；
5. **上板自检诊断代码生成（`selftest_pins.c`）** → V2；
6. **完整 MCP Tool Server 封装** → V2（首版以 `SKILL.md` + 工具脚本覆盖四个目标宿主）；
7. **PCB 布线 / 旧走线清理** → V2（Phase 0 坑 2：全量更新只同步网络归属，首版明确不承诺布线，预期飞线标「待布线」）；
8. **`.eprj2` 与在线工程** → 另做一轮 Spike 后再开放（Phase 0 坑 7）；
9. **从零生成整块原理图/PCB、实机示波器/JTAG 联动、Web 界面** → 明确不做。

---

## 9. 依赖、风险与应对预案（Dependencies & Risks）

### 9.1 技术与环境依赖
* **本机嘉立创EDA专业版 4.1.126**：已安装在 `D:\lceda-pro\lceda-pro.exe`，Phase 0 已实测 `doctor` / headless `open` / `invoke` / `session close` 全链路可用（`LCEDA_PRO_BIN` 注入路径）。
* **ESP-IDF / 交叉编译或语法检查工具链**：用于验证同步后的 `board_pins.h` 真实可编译。双模式已定稿（2026-12-26）：优先 `idf.py build`（`idf_build` 模式），未装 ESP-IDF 时显式切换 `gcc`/`clang -fsyntax-only` 语法桩（`syntax_only` 模式），禁止把 `syntax_only` 冒充完整 build；本机已安装 ESP-IDF（`IDF_PATH` 参考 `D:\esp\v6.1\esp-idf`）。
* **目标宿主**：Codex / Kimi Code / zcode / dsh 任一；四者均原生支持 `SKILL.md` 并从 `.agents/skills/` 发现（[SKILL_SPEC.md §5.2](./SKILL_SPEC.md)，已对照源码 / 官方文档核实，本机冒烟待 T4.3）。**不再依赖任何大模型 API Key**。

### 9.2 核心风险与缓解措施
| 风险项 | 严重度 | 具体表现 | 缓解与兜底方案 |
| :--- | :---: | :--- | :--- |
| **非交互全量更新 PCB 对已有走线产生意外副作用** | 高 | 全量导入可能让旧已布铜皮/走线产生悬空残线或短路 DRC | ✅ Phase 0 已在工程副本实测：`importChanges` 只同步网络归属、不删旧走线不布线（坑 2）；上层校验器按 `primitiveId` 逐条把 DRC 增量归因为「预期」（TEST_PLAN §1.1），异常立即触发原子回滚 |
| **样板缺少真实 MCU + 可编译固件闭环** | 高 | 现有 `LiIon-555-Breathing-Light` 无 MCU，无法单独走完软硬同步 | Day 1–2 优先落一套极简但真实的 ESP32-S3 单页 `.eprj3` + ESP-IDF 固件样板，纳入仓库 `examples/`（T0.5） |
| **ESP32-S3 芯片规则因模组版本差异误判** | 中 | 如 N16R8（Octal PSRAM 占用 GPIO33~37）与 N8（无 PSRAM）约束不同 | 约束库按具体模组 profile 细分（首版内置 `esp32_s3_n16r8` 与 `esp32_s3_generic`），规则全部源自官方 Datasheet，不让宿主靠记忆判断 |
| **宿主不按 SKILL.md 行事（跳过预览、擅自确认、改写结论）** | 中 | 模型可能"好心"直接跑 `--apply --confirm` 或把 Exit 4 说成成功 | 由确定性代码强制执行状态机门禁：未确认不写盘（`sync`/`remap` 的 `--apply --confirm --plan-id` 三者缺一不写）、非法脚在工具层二次硬拦截、改动既有制品前强制快照（唯一例外 `init` 新建：临时文件原子 rename + 失败清理，见 SKILL_SPEC §4.1）；SKILL.md 以禁止事项 + 退出码解读约束宿主；冒烟清单 H4–H7 专门验证 |
| **skill 在某宿主中未被发现 / 未被触发** | 中 | description 超长被截断、触发词不命中、宿主版本不扫 `.agents/` | description ≤ 500 字符且触发词前置；安装脚本可追加复制到宿主品牌目录（`.codex/` `.kimi/` `.zcode/` `.dsh/`）并在 `AGENTS.md` 留兜底入口；每宿主用冒烟清单 H1–H2 实测 |
| **`pincontract` 未安装 / 版本不匹配** | 低 | 宿主调用失败 | W0 自检 `pincontract --help`；SKILL.md S0 标注适用契约版本 |

---

## 10. 赛事交付清单、冲刺里程碑与待定问题

### 10.1 赛事硬交付清单（对齐官方活动要求）
1. **赛期内新建的公开 GitHub 仓库与连续开发记录**：已新建 `https://github.com/foxxo1001/PinContract`（Public），全程保留真实、渐进式 Commit 历史；
2. **完整的中文 README**：包含项目简介、架构说明、环境要求、安装配置步骤（含 skill 安装）、一键运行命令、异常处理说明与目录导航；
3. **目标验收表（`docs/ACCEPTANCE.md` 或嵌入 README）**：分项如实填报「审计命中、HW→FW 同步成功、NL→HW 换脚成功、非法请求零写入、失败原子回滚、实测耗时」六栏实测结果与证据链接；
4. **至少 3 个可一键复现的运行案例及预期结果**（配套真实 `.eprj3` + 可编译 ESP-IDF 固件；既可在宿主对话中触发，也可命令行直跑）：
   * **Case 1（语义审计）**：ESP32-S3 样板埋入 GPIO45 Strapping 坑 + ADC2/Wi-Fi 冲突 + 固件引脚不一致 → 预期准确报出全部 P0/P1 告警并零修改文件；
   * **Case 2（硬件改脚 → 固件同步）**：在 `.eprj3` 副本中将某 GPIO 外设换脚 → 预期生成可审查 `board_pins.h` 补丁、通过编译校验、网表与固件对齐并更新 `pin_contract.yaml`；
   * **Case 3（自然语言单信号换脚闭环）**：下达"将 `STATUS_LED` 从 GPIO45 移到安全空闲脚" → 预期先出 Plan、确认后通过 CLI 改原理图与全量更新 PCB、验证旧脚脱网/新脚入网/无关走线不变/预期飞线标为「待布线」、同步固件并编译通过；
   * *补充护栏案例（推荐一并交付）*：**Case 4（非法请求零写入）** 要求改到 `GPIO0`/`GND` 或 PSRAM 脚，验证 100% 拒写且哈希不变；**Case 5（双边冲突三方裁决）** 模拟 HW 与 FW 同时改同一信号，验证阻断自动覆盖并展示三方差异；
5. **可复现宿主跑测记录（`eval/`）**：
   * **P0 底线**：至少 **1 个目标宿主**在全套案例上的完整跑测日志（含每次工具调用的 argv / stdout JSON / 退出码 / 用户确认点）、原始输出与分项统计表；
   * **P1 加分**：同套案例横向补跑其余宿主的对比表；
6. **2 分钟紧凑演示视频**：围绕"在宿主里一句话 → 先出方案 → 确认后安全换脚 → 重开验证 + 待布线标记 + 零静默破坏"及"硬件改脚 → 自动抓出旧固件引用并补丁 + 编译对齐"两大核心镜头展开。

### 10.2 10–14 天研发里程碑（Skill 形态重排；任务级拆解见 [TASKS.md](./TASKS.md)）
| 阶段 | 时间 | 核心交付与硬退出标准 |
| :--- | :--- | :--- |
| **Phase 0 · 风险前置 Spike** | **Day 1（已完成）** | ✅ 本机 `lceda-pro` headless 单信号真实换脚 + 全量更新 PCB + 重开 ERC/PCB 校验 + 原子回滚已在 555 样本副本跑通；✅ 真实 ESP32-S3 样板 `examples/esp32s3-real/` + ESP-IDF v6.1 真编译 + 真机换脚闭环（T0.5/T0.6，[REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md)） |
| **Phase 1 · 契约底座 + Skill 骨架（四条无依赖车道 Day 1 并行）** | **Day 2–4** | **车道 A 约束库数据**：ESP32-S3 约束库 YAML + JSON Schema——✅ **已随 [PR #5](https://github.com/foxxo1001/PinContract/pull/5) 落位**（2 个 profile + `mcu_constraints.schema.json`，CI 真实字段级校验；余 `pin_contract.schema.json` 随车道 B 的 `init` 落位）；**车道 B 解析器 + 基线**：`.enet`/`board_pins.h` 解析器、`pincontract init`、ESP32-S3 样板与固件；**车道 C EDA 桥接 + 回滚**：快照/回滚管理器、Phase 0 原子脚本生产化；**车道 S Skill 骨架**：`SKILL.md` v0 + `pincontract` 统一入口（包络/退出码/`--help`）+ `install_skill.py`，由强模型一次写对 |
| **Phase 2 · 只读工具闭环** | **Day 5–6** | 三方状态机与 `pincontract audit`（Case 0/Case 1）、`pincontract guardrail`（Case 4）；SKILL.md 工作流 W0–W3 在主力宿主冒烟通过 |
| **Phase 3 · 写入闭环** | **Day 7–10** | `pincontract sync`（Case 2/Case 5，含 Exit 8）、`pincontract remap` 预览 + 执行（Case 3，含 `eda_execution` 四项判据与待布线标记）、故障注入回滚（FI-01~FI-05）；SKILL.md 工作流 W4–W6 完整 |
| **Phase 4 · 宿主跑透与验收固化** | **Day 11–12（部分完成）** | 主力宿主 dsh 冒烟 H1–H6 通过、H7 部分通过（Exit 6 通过 / Exit 7 未验证）；kimi H1/H2/H4 通过（[eval/hosts.md](../eval/hosts.md)）；全案例跑测与四宿主全覆盖待补 |
| **Phase 5 · 交付打磨与录屏** | **Day 13–14** | 同步根 `AGENTS.md` / `README.md` / `TEST_PLAN.md` / 各目录 README 的旧表述，中文 README 一键复现冷启动复测，录制 2 分钟演示视频并提交赛事 |

### 10.3 已拍板决策（2026-12-26）

> 原「开工前待拍板问题（Open Questions）」四项已于 2026-12-26 由 owner 全部拍板；结论同步固化至 [AGENTS.md §8](../AGENTS.md) 与 [ARCHITECTURE.md §6](./ARCHITECTURE.md)，实施状态见 [TASKS.md](./TASKS.md)。未实测项仍按「未实测不勾选」保留。

1. ✅ **已拍板 #1（开发语言）**：**Python 3.11+** 定稿（工具脚本入口 + 确定性引擎），配合极简 JS 原子脚本调用 `lceda-pro`。
   - 原问题背景：工具脚本用 Python 3.11+ 还是全量 TypeScript/Node.js。
   - 依据：Phase 0 驱动器已用 Python 标准库实现并实测，是事实上的默认；仓库工具链、CLI 与测试已全部按 Python 落地；stdout JSON、YAML Schema 与 `lceda-pro` 桥接协议本身与实现语言解耦。
2. ✅ **已拍板 #2（P0 主力宿主）**：**DeepSeek Harness（dsh）** 定稿为 P0 主力宿主；zcode 本机未安装，Codex / Kimi Code 作为 P1 横向对比仍待实测。
   - 原问题背景：Codex / Kimi Code / zcode / dsh 先把哪 1 个跑扎实作为 P0 验收对象。
   - 依据：dsh 从项目级 `.agents/skills/` 发现 skill（[SKILL_SPEC.md §5.2](./SKILL_SPEC.md) 已对照源码核实来源）；zcode 本机未安装，无法作为 P0 实测对象；P0 宿主全案例跑测与冒烟 H1–H7（T4.2/T4.3）仍待实测，本节不将其记为已通过。
3. ✅ **已拍板 #3（固件编译校验方式）**：**双模式定稿**——优先 `idf.py build`（`idf_build` 模式）；未装 ESP-IDF 时显式切换 `gcc`/`clang -fsyntax-only` 语法桩（`syntax_only` 模式）并在报告中如实标注实际模式，**禁止把 `syntax_only` 冒充完整 build**。本机已安装 ESP-IDF（`IDF_PATH=D:\esp\v6.1\esp-idf`）。
   - 原问题背景：本机是否已安装 ESP-IDF 用于真编译验证，还是先用轻量 C 编译/头文件校验桩并预留 `idf.py build` 钩子。
   - 依据：本机已具备 ESP-IDF 可走真编译路径；保留 `syntax_only` 以支撑无 ESP-IDF 环境（CI / 第三方复现）；双模式校验器已随 T2.1 落位（`tests/sync/test_verifier.py`）。
4. ✅ **已拍板 #4（`remap --headless` 默认值）**：**保持 `false`**，由 `SKILL.md` 固定传入（定稿）。
   - 原问题背景：Phase 0 已实测 headless 全链路可用，CLI 默认值保持 `false` 由 `SKILL.md` 固定传入，还是改为 `true`。
   - 依据：默认 `false` 保留显式开关语义，避免在未确认环境时意外以无头模式写工程；是否传 `--headless` 由 `SKILL.md` 工作流固定约束。

> 另：仓库 `LICENSE` 已于同日定为 **MIT**（见根 [LICENSE](../LICENSE)）；`PIN_UNAVAILABLE` 可选拆分已随 T1.4 落地（见 [TASKS.md](./TASKS.md) T1.4 进展）。

---

### PRD v2.0 自检摘要
* **最大改观**：产品主体从"自带模型编排层的独立 CLI Agent"翻转为"一份 SKILL.md + 一套确定性工具脚本"，推理归宿主、动手归工具；四项验收指标、三方基线机制、退出码契约与 Phase 0 实测事实全部保留。
* **下一步唯一优先动作**：执行 [TASKS.md](./TASKS.md) Phase 1——四条无依赖车道（约束库数据 ✅ 已随 PR #5 落位 / 解析器+基线 / EDA 桥接+回滚 / Skill 骨架）第一天并行，其中 `SKILL.md` v0 与工具脚本统一入口由强模型一次写对。
