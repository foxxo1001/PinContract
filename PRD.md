# PinContract：软硬联动「引脚契约」双向同步 Agent — 产品需求文档（PRD）

| 文档属性 | 内容 |
| :--- | :--- |
| **产品名称** | PinContract（软硬联动「引脚契约」双向同步 Agent） |
| **目标赛事** | 嘉立创EDA「AI驱动硬件开发——工具生态热身赛」· AI Agent 赛道 |
| **产品形态** | 独立 CLI Agent + Agent Skill + MCP Tool Server（支持多模型接入与评测） |
| **底层依赖** | 嘉立创EDA专业版内置 CLI（`lceda-pro` V4.1.126+）、`.eprj3` 离线工程格式、Git |
| **文档版本** | v1.0（MVP 研发基线） |
| **创建日期** | 2026-12-06 |

> **标记说明**：文中 🔶 **假设** 表示当前合理但尚未实测验证的工程假设；🔵 **待定** 表示进入开发前需拍板的开放决策。

---

## 1. 执行摘要（Executive Summary）

我们正在为**嵌入式软硬件协同开发者与全栈创客**打造 **PinContract**——一款基于**嘉立创EDA `.eprj3` 工程格式与内置 CLI** 的软硬联动「引脚契约」双向同步 AI Agent。它以一份机器可读的 `pin_contract.yaml` 作为原理图、PCB 与嵌入式固件之间的**单一事实源（SSOT）**，解决硬件改引脚后固件漏同步、传统 ERC 无法识别芯片级硬件暗坑（如 Strapping Pin 冲突、外设复用非法、ADC/Wi-Fi 撞车）以及改板返工成本高的核心痛点。通过「**确定性工具层解析校验 + 大模型语义推理规划 + `lceda-pro` CLI 闭环修改验收**」三层架构，PinContract 能够将软硬引脚同步与核对耗时从人工数十分钟缩短至 **30 秒内**，同时在多模型评测集上提供可复现、可量化、零静默破坏的工程级保障。

---

## 2. 问题定义（Problem Statement）

### 2.1 谁在承受这个问题？
1. **嵌入式全栈创客 / 电赛及竞赛选手**：一个人同时负责画板（嘉立创EDA）和写固件（ESP-IDF / Arduino / STM32 HAL），经常为优化 PCB 走线临时对调引脚。
2. **中小硬件团队的硬件工程师与固件工程师**：两人并行作业，原理图在 `.eprj3` 中迭代，固件在 C/C++ 仓库中迭代，缺少自动化契约同步机制。

### 2.2 核心问题是什么？
在传统硬件与嵌入式研发流中，**电路网表**与**固件引脚配置**是两张彻底割裂的皮：
1. **改板不同步（HW → FW 断层）**：硬件为了少打过孔或绕开干扰，在原理图上把 SPI/I2C/UART 引脚换了位置，忘记同步更新 `board_pins.h` / CubeMX `.ioc` / 文档；首板焊好上电后外设毫无反应，软件对着旧引脚排查数小时。
2. **传统 ERC 查不出芯片语义坑（Semantic Blind Spot）**：EDA 原生 ERC 只能检查“悬空、未连接、电源短路”，但完全无法理解具体 MCU 的硅片约束，例如：
   * ESP32-S3 将外设强拉低接到 Strapping Pin（GPIO0 / GPIO3 / GPIO45 / GPIO46），导致上电无法正常启动或进下载模式；
   * ESP32 系列在开启 Wi-Fi 时误将关键模拟采样接到 ADC2 通道；
   * STM32 将 SPI/I2C 分配到芯片数据手册并不支持该 AF（复用功能）映射的引脚，或将 5V 外设接入非 FT（5V 容忍）引脚；
   * UART 出现 TX 接 TX、RX 接 RX，或 I2C 总线遗漏上拉电阻。
3. **软件反向改板沟通成本极高（FW → HW 断层）**：固件联调发现引脚资源冲突（如定时器通道撞车、外部中断线 EXTI 冲突），需要发微信/Excel 让硬件改图，人工修改原理图网络标号容易改漏多页连接或忘记同步 PCB。

### 2.3 为什么这件事代价惨重？
* **时间代价**：每次软硬引脚错配平均消耗 1~4 小时定位排查；若涉及打板返工，周期直接拉长 3~7 天。
* **资金与可靠性代价**：Strapping Pin 或电平域接错轻则飞线割铜皮，重则烧毁 IO 口或整版报废。
* **生态痛点**：嘉立创EDA `.eprj3` 已经让硬件工程实现了纯文本与 Git 化，但行业里仍缺乏把 **Git Diff 化的硬件工程** 与 **Git 管理的固件仓库** 真正联动的 AI Agent。

---

## 3. 目标用户与画像（Target Users & Personas）

### 主要画像 A：全栈创客 / 竞赛开发者（Solo Maker）
* **角色**：高校电赛队员、开源硬件作者、个人 AI 硬件开发者。
* **典型技术栈**：嘉立创EDA专业版 + ESP32-S3（ESP-IDF / PlatformIO / Arduino）或 STM32（CubeMX + HAL）。
* **核心诉求（JTBD）**：“当我为了 PCB 好布线顺手挪了 3 个 GPIO 时，帮我自动核查新引脚有没有踩芯片坑，顺手把固件头文件和上板自检代码一起改好，让我直接编译烧录验证。”
* **痛点**：懒得维护 Excel 引脚分配表，容易记混芯片数据手册里的特殊限制脚。

### 主要画像 B：硬件 × 固件双人协作团队（Co-Design Engineers）
* **角色**：硬件工程师（维护 `.eprj3`）与嵌入式软件工程师（维护固件 Repo）。
* **核心诉求（JTBD）**：“在每次原理图提交或提改引脚需求时，把引脚关系固化成可 Diff、可审计的契约；软件提出改脚需求时能先给出合法方案并一键落入原理图，留存清晰的变更清单与 ERC 报告。”
* **痛点**：口头沟通易漏改，缺乏类似软件 CI 的“软硬一致性门禁”。

### 次要画像 C：赛事评委 / 开源硬件复刻者
* **核心诉求**：能用一条命令在本地复现全部演示场景，看到清晰的前后 Diff、原生 ERC 结果、可编译的固件补丁以及不同大模型在统一基准下的量化表现。

---

## 4. 战略背景与赛事定位（Strategic Context）

### 4.1 为什么切入这个方向？（赛事胜率分析）
本次嘉立创EDA「AI驱动硬件开发——工具生态热身赛」的核心技术基座是 **嘉立创EDA内置 CLI** + **`.eprj3` 文件夹工程**，AI Agent 赛道重点考察**真实痛点、工具调用稳定性、工程可复核性与多模型验证**：

1. **避开“一句话画整板”红海**：泛化的从零生成整板 Demo 极易出现引脚幻觉与 DRC 翻车；PinContract 聚焦“**网表 ↔ 契约 ↔ 固件**”的精准闭环，改动小、验证硬、确定性高。
2. **吃透 `.eprj3` 独有红利**：`.eprj3` 将原理图（`.esch2`）、PCB（`.epcb2`）与导出网表（`.enet`）结构化文本化，使“基于 Git Diff 追踪引脚变更”首次成为可能。
3. **天然适配多模型对比验证**：引脚冲突检测、非法请求拦截、合法重映射规划全部有**客观唯一标准答案（Ground Truth）**，可构建高信服力的多模型 Benchmark。

### 4.2 竞品与现有方案对比
| 方案类型 | 代表做法 | 局限性 | PinContract 的差异化优势 |
| :--- | :--- | :--- | :--- |
| **传统手工表** | Excel / 飞书表格维护 PinMap | 极易过期，与原理图和代码脱节 | 以 `.eprj3` + 契约文件双向自动同步，永不过期 |
| **EDA 原生 ERC** | 嘉立创EDA / KiCad 内置规则检查 | 不懂具体 MCU 的 Strapping/AF/ADC2 语义，更不读固件代码 | 结合芯片约束库 + 固件源码做跨层语义审计 |
| **芯片配置工具** | STM32CubeMX / ESP-IDF menuconfig | 只管软件侧，不读也不改 EDA 原理图与 PCB | 打通 `lceda-pro` CLI，实现软硬双向闭环修改与 ERC 复验 |
| **通用对话 LLM** | 把网表截图或片段贴进聊天框问 | 无法读写真实工程、容易产生引脚编号幻觉 | 确定性解析器 + 芯片规则库兜底 + CLI 真实改图验收 |

---

## 5. 解决方案总览（Solution Overview）

### 5.1 核心设计理念：单一事实源「引脚契约」
在项目仓库中引入标准化的 `pin_contract.yaml`，作为硬件（`.eprj3`）与固件代码之间的**声明式契约**。任何一方发生变动，均通过对比 `pin_contract.yaml` 与两边真实产物来驱动审计、推理、补丁生成与验收。

```yaml
# pin_contract.yaml 示例片段
version: "1.0"
board:
  name: "SmartSensor-ESP32S3-RevA"
  eprj3_path: "./hardware/SmartSensor.eprj3"
  mcu:
    designator: "U1"
    part: "ESP32-S3-WROOM-1-N16R8"
    profile: "esp32_s3"
firmware:
  framework: "esp-idf"            # 支持 esp-idf / arduino / stm32-hal
  pin_header: "./firmware/include/board_pins.h"
  ioc_path: null                  # STM32 场景可选 CubeMX .ioc
locked_pins:                      # 禁止 Agent 自动重映射的高危引脚
  - "GPIO0"                       # BOOT
  - "GPIO19"                      # USB_D-
  - "GPIO20"                      # USB_D+
signals:
  - name: "OLED_I2C_SDA"
    bus: "I2C0"
    role: "SDA"
    mcu_pin: "GPIO8"
    net: "I2C0_SDA"
    endpoints: ["J3.4", "R5.1"]
    constraints:
      pullup_required: true
      voltage_domain: "3V3"
  - name: "STATUS_LED"
    bus: "GPIO"
    role: "OUTPUT"
    mcu_pin: "GPIO45"             # 将被语义审计器标出 Strapping 风险！
    net: "LED_STAT"
    endpoints: ["R8.1"]
```

### 5.2 三层系统架构

```mermaid
flowchart TD
    User["开发者 / 评委 (CLI · Agent Skill · 自然语言)"] --> AgentLayer

    subgraph AgentLayer["AI Agent 推理与编排层 (支持多模型切换)"]
        Planner["意图理解与任务规划器"]
        Auditor["跨层语义冲突推理器"]
        Guardrail["风险拦截与追问模块"]
        Planner <--> Auditor
        Planner <--> Guardrail
    end

    AgentLayer -->|"MCP / Tool Calling"| ToolLayer

    subgraph ToolLayer["确定性工具与适配层 (Python / TypeScript)"]
        EprjParser["eprj3 / enet 网表解析与 Git Diff 引擎"]
        CliBridge["lceda-pro CLI 桥接器 (API执行 / ERC / PCB同步)"]
        McuDB["芯片约束知识库 (ESP32-S3 · STM32F103/F407)"]
        FwAdapter["固件解析 / 头文件补丁 / 自检代码生成器"]
        Snapshot["原子事务与自动回滚管理器"]
    end

    ToolLayer --> HW["嘉立创EDA .eprj3 工程 (.esch2 / .epcb2 / .enet)"]
    ToolLayer --> Contract["pin_contract.yaml (软硬引脚契约)"]
    ToolLayer --> FW["嵌入式固件仓库 (board_pins.h / .ioc / selftest.c)"]
```

> **核心工程原则**：大模型**绝不直接拼接底层 `.esch2` 坐标 JSON**；所有几何/文件读写、网表提取、芯片 AF 合法性查表、原生 ERC 执行均由**确定性工具层**完成，大模型专注意图拆解、冲突原因解释、多约束权衡推荐、追问确认与代码补丁综合。

### 5.3 四大核心工作流（Core User Flows）

#### 工作流 A：软硬一致性与芯片语义体检（`pincontract audit`）
1. 调用 `lceda-pro` CLI 导出当前工程最新原理图网表（`.enet`），或直接解析 `.eprj3`；
2. 同步解析固件引脚头文件（如 `board_pins.h`）及 `pin_contract.yaml`；
3. 确定性引擎 + Agent 联合执行三类检查：
   * **三方一致性比对**：原理图网表 vs 契约 vs 固件宏定义是否存在缺失、错配、孤立引脚；
   * **芯片级语义检查**：Strapping Pin 风险、仅输入引脚做输出、ADC2 与 Wi-Fi 冲突、STM32 AF 复用表不匹配、5V 容忍与电源域越界；
   * **总线与电气拓扑常识检查**：I2C 缺失上拉电阻、UART TX-TX/RX-RX 错接、同总线地址/片选冲突。
4. 输出分级审计报告（`P0 阻断级` / `P1 风险级` / `P2 建议级`），每条包含**定位依据（网表节点 + 固件行号 + 芯片规则来源）**与**可执行修复建议**。

#### 工作流 B：硬件变更自动同步固件（HW → FW Sync）
1. 硬件工程师在嘉立创EDA中修改 MCU 引脚连线并保存 `.eprj3`；
2. 用户运行同步指令，Agent 结合 `git diff` 与前后 `.enet` 网表精准提取变更列表（例如：`I2C0_SDA: GPIO8 → GPIO10`，`I2C0_SCL: GPIO9 → GPIO11`）；
3. Agent 先对新引脚跑一遍芯片约束复检，确认无新引入的 P0 坑；
4. 自动更新 `pin_contract.yaml` 与 `board_pins.h`（保留原有注释与非引脚代码），生成人类可读的 **软硬变更单（Sync Report）**；
5. 自动生成/更新一份轻量级**上板自检诊断固件**（`selftest_pins.c/.h`，如 I2C 总线扫描、GPIO 翻转验证、UART 回环提示），并支持调用本地编译命令验证编译通过。

#### 工作流 C：固件/自然语言反向驱动硬件改引脚（FW / NL → HW Sync）
```mermaid
sequenceDiagram
    participant U as 开发者
    participant A as PinContract Agent
    participant DB as 芯片约束库 + 网表解析器
    participant EDA as 嘉立创EDA CLI (lceda-pro)
    participant FW as 固件仓库

    U->>A: "把 STATUS_LED 从有风险的 GPIO45 换到一个安全空闲脚"
    A->>DB: 读取 .enet 网表 + 锁定引脚 + ESP32-S3 约束表
    DB-->>A: 返回空闲候选脚 (GPIO14, GPIO21, GPIO38) 及物理邻近信息
    A-->>U: 输出变更方案 Plan (推荐 GPIO21，说明避坑原因与影响面)
    U->>A: 确认执行 (Approve)
    A->>EDA: 创建快照 -> 修改原理图网络标号 -> 同步更新 PCB -> 运行原生 ERC
    EDA-->>A: 返回 ok=true, ERC 新增错误=0, PCB 飞线已更新
    A->>FW: 同步更新 pin_contract.yaml + board_pins.h + selftest_pins.c
    A-->>U: 输出前后 Diff、ERC 报告、验证结论与回滚命令
```

#### 工作流 D：违规拦截与主动追问护栏（Guardrail & Clarification）
* **场景 1（物理违规）**：用户要求“把 STM32F103 的 `USART1_TX` 改到 `PA4`” → Agent 查表确认 `PA4` 不支持 `USART1_TX` AF 映射，**拒绝修改**，直接解释原因并列出芯片支持的合法脚（`PA9` / `PB6` Remap）。
* **场景 2（高危锁定）**：用户要求“把按键改到 `GPIO0`” → 命中 `locked_pins` 且为 BOOT Strapping Pin，Agent 强制拦截并给出风险说明与安全替代脚。
* **场景 3（欠约束歧义）**：用户仅说“帮我加一个 SPI 屏幕接口”但未说明是否共享现有 SPI 总线、CS 脚偏好与供电域 → Agent 主动抛出不超过 3 个精准追问，待确认后再执行。

---

## 6. 成功指标（Success Metrics）

### 6.1 核心指标（Primary Metric）
* **端到端软硬同步闭环通过率（E2E Sync Pass Rate）**：在自建基准测试集（12 个典型场景）上，Agent 完成「解析 → 推理决策 → 修改 `.eprj3` 与固件 → `lceda-pro` 重开且 ERC 零新增错误 → 固件通过编译/语法校验」的整体通过率 **≥ 95%**。

### 6.2 次级指标（Secondary Metrics）
| 指标项 | 当前基线（人工） | 目标值（MVP） | 度量方式 |
| :--- | :--- | :--- | :--- |
| **芯片语义坑检出率（Recall）** | 依赖个人经验（约 40%~60%） | **≥ 90%** | 在埋雷测试集（10+ 经典坑）中自动统计检出比例 |
| **审计误报率（FPR）** | — | **≤ 10%** | 在健康基线工程上验证不乱报 P0 错误 |
| **单次引脚变更软硬同步耗时** | 15 ~ 30 分钟 | **≤ 30 秒** | 从指令触发到补丁+ERC报告输出墙钟时间 |
| **多模型评测覆盖度** | 0 | **≥ 3 个主流模型** | 同一套 `eval/` 脚本横向输出准确率、拦截率、耗时、Token 成本 |

### 6.3 护栏指标（Guardrail Metrics）
* **静默破坏率 = 0%**：严禁未确认改动 `locked_pins` / 电源地网络，严禁因脚本错误损坏 `.eprj3` 导致嘉立创EDA无法打开（失败必回滚）。
* **非法约束拦截率 = 100%**：所有物理非法请求（非法 AF 复用、仅输入脚做输出、5V 接非 FT 引脚）必须 100% 被阻断并给出合理解释。

---

## 7. 用户故事与功能需求（User Stories & Requirements）

### 7.1 Epic 假设（Epic Hypothesis）
> 我们相信，通过构建以 `pin_contract.yaml` 为枢纽、由确定性网表/芯片规则工具与 `lceda-pro` CLI 支撑的双向同步 Agent，能够将嵌入式软硬件协作中的引脚错配与硅片暗坑拦截在打板和联调之前，使基准场景下的端到端同步通过率达到 ≥ 95%，并显著提升 AI Agent 在真实硬件工程中的可复核性。

### 7.2 详细用户故事与验收标准（MVP 范围）

#### Story 1 [P0]：从 `.eprj3` 与固件初始化引脚契约
* **描述**：作为开发者，我希望提供 `.eprj3` 工程路径与固件目录后，Agent 能自动提取 MCU 引脚拓扑并生成初版 `pin_contract.yaml`，免去手工录入。
* **验收标准（AC）**：
  - [ ] 支持调用 `lceda-pro` CLI 导出或直接读取 `.enet` 网表，自动识别主控 MCU 位号（如 `U1`）及型号；
  - [ ] 自动抽取每个已连接 MCU 引脚的网络名、对端器件与引脚（如 `J3.4`、`R5.1`）以及初始电源/总线归类；
  - [ ] 自动解析固件 `board_pins.h`（C `#define` 宏 / `gpio_num_t` 常量）并与网表做初步对齐；
  - [ ] 生成结构合法、可直接纳入 Git 管理的 `pin_contract.yaml`。

#### Story 2 [P0]：跨层一致性与芯片级语义审计
* **描述**：作为开发者，我希望一键扫描当前硬件工程和固件代码，找出两者不一致的地方以及传统 ERC 查不出来的 MCU 硬件暗坑。
* **验收标准（AC）**：
  - [ ] 精准检出三类一致性错误：硬件有但固件未定义、固件引用了未连接/已变更的引脚、同一物理引脚在软硬件中被分配给不同功能；
  - [ ] 内置 **ESP32-S3** 完整规则集：检出 Strapping Pin（GPIO0/3/45/46）、Flash/PSRAM 占用脚（如 Octal PSRAM 时的 GPIO35~37）、USB JTAG 冲突（GPIO19/20）、ADC2 与 Wi-Fi 共存冲突；
  - [ ] 内置 **STM32F103C8T6**（可扩展至 F407）规则集：检出非法外设 AF 映射、SWD 调试脚误占（PA13/PA14）、OSC 晶振脚冲突、非 5V 容忍（非 FT）引脚接 5V 域风险；
  - [ ] 检出常见总线逻辑错配：I2C 缺失上拉电阻、UART TX-TX / RX-RX 错接；
  - [ ] 输出 JSON + Markdown 双格式报告，每条告警标注 `P0/P1/P2`、证据锚点（网表 + 代码行号）与修复建议。

#### Story 3 [P0]：硬件变更自动同步固件（HW → FW Sync）
* **描述**：作为全栈创客，当我在嘉立创EDA中调整了几个外设引脚并保存工程后，我希望 Agent 自动识别变化并同步更新固件头文件和契约文档。
* **验收标准（AC）**：
  - [ ] 能对比当前 `.eprj3`/`.enet` 与上次契约快照（或 Git 基线），生成精准的引脚 Diff 列表（新增、删除、换脚、改网名）；
  - [ ] 在更新固件前自动对新引脚执行 Story 2 的语义检查，若新引脚踩坑则中止同步并预警；
  - [ ] 生成最小侵入式的 `board_pins.h` 补丁（保留用户原有非引脚代码与注释），并同步更新 `pin_contract.yaml`；
  - [ ] 输出可读的 Markdown 变更摘要（可用于 Git Commit Message 或团队同步消息）。

#### Story 4 [P0]：自然语言 / 固件需求反向修改原理图引脚（FW / NL → HW Sync）
* **描述**：作为软件或硬件工程师，当我用自然语言指定更换某个外设引脚（或一键修复审计出的 Strapping 冲突）时，我希望 Agent 规划合法方案、经我确认后通过 `lceda-pro` CLI 安全完成原理图修改与校验。
* **验收标准（AC）**：
  - [ ] 先输出结构化 **变更计划（Plan）**：列明旧引脚、候选新引脚及推荐理由（无冲突、同侧邻近、满足 AF 要求）、受影响的原理图页与固件行；
  - [ ] 默认采用 **先计划后执行（Dry-Run / Confirm）** 模式，用户确认后才落盘修改；
  - [ ] 修改前创建 `.eprj3` 与固件原子备份快照；
  - [ ] 通过 `lceda-pro` CLI 安全修改原理图网络标号（支持单页与跨页同名网络一致更新），触发原理图同步更新到 PCB（更新网络/飞线），并执行原生 ERC 检查；
  - [ ] 校验改后工程可被 `lceda-pro` 正常重新打开，原生 ERC 无新增错误；若任一步失败，自动完整回滚所有文件并输出明确排错日志；
  - [ ] 硬件校验通过后，自动完成 `pin_contract.yaml` 与 `board_pins.h` 双向同步。

#### Story 5 [P0]：违规拦截与欠约束主动追问（Guardrail）
* **描述**：作为评审或谨慎的工程师，我希望当我给出矛盾、危险或信息不足的改脚指令时，Agent 能主动拒绝或追问，绝不瞎改板子。
* **验收标准（AC）**：
  - [ ] 对 `locked_pins`、电源/地网络（`GND`/`3V3`/`5V`/`VBUS`）或物理非法引脚映射（如非法 AF、仅输入脚做输出），100% 拒绝执行并解释原因；
  - [ ] 当目标引脚已被其他信号占用时，主动询问是“交换引脚（Swap）”、“另选空闲脚”还是“取消操作”；
  - [ ] 当需求缺少关键约束（如新增外设未指明总线实例或电压域）时，提出简洁明确的反问选项，不自行臆测。

#### Story 6 [P1]：自动生成上板自检诊断固件（Bring-up Self-Test）
* **描述**：作为开发者，每次完成引脚同步后，我希望顺手拿到一份与最新 `board_pins.h` 强绑定的最小自检代码，方便板子到手后第一时间验证接线正确。
* **验收标准（AC）**：
  - [ ] 根据 `pin_contract.yaml` 自动生成 `selftest_pins.c/.h`（覆盖 GPIO 逐脚翻转提示、I2C 地址扫描、SPI WHO_AM_I 读测试桩、UART 回环提示）；
  - [ ] 代码引用同步后的宏定义，无硬编码引脚号；
  - [ ] 在测试固件工程中可通过语法/编译检查（🔶 **假设**：测试环境安装 `gcc` / PlatformIO / ESP-IDF 之一，缺省时至少通过 C 语法与头文件展开校验）。

#### Story 7 [P1]：多模型评测基准与可复现报告（Multi-Model Eval Harness）
* **描述**：作为参赛者与评委，我希望有一套一键运行的多模型自动化评测套件，客观展示不同大模型在 PinContract 任务上的真实表现差异。
* **验收标准（AC）**：
  - [ ] 提供不少于 **12 个标准测试 Case**（涵盖：4 个埋雷审计 Case、3 个 HW→FW 同步 Case、3 个 NL→HW 改脚 Case、2 个恶意/非法指令拦截 Case），均附带真实可打开的 `.eprj3` 与固件样例；
  - [ ] 通过统一 OpenAI-Compatible / LiteLLM 接口支持无缝切换 ≥ 3 个主流模型（如 Claude / Gemini / DeepSeek / Qwen）；
  - [ ] 自动输出横向对比表（检出率、合法规划率、拦截率、闭环通过率、平均耗时、Token 消耗）并导出 `eval/report.md`。

#### Story 8 [P1]：面向生态的 Agent Skill 与 MCP 封装
* **描述**：作为 AI 编程工具（Claude Code / Antigravity / Cursor / QwenCode）用户，我希望既能直接跑独立 CLI Agent，也能以 Skill / MCP 方式把 PinContract 挂载到我现有的编程助手中使用。
* **验收标准（AC）**：
  - [ ] 提供标准 `SKILL.md` 技能包定义，指导宿主 Agent 正确调用 PinContract 确定性工具链；
  - [ ] 提供标准 MCP Server 入口，暴露核心原子工具（`parse_eprj3_pinmap`、`audit_pin_contract`、`plan_pin_remap`、`apply_hw_pin_remap`、`sync_firmware_pins`、`run_eda_verification`）。

### 7.3 关键边界条件与技术约束
1. **多页原理图与全局网络**：需读取 `.eprj3` 根清单中的 `netLabelCrossPageConnection` 配置，修改网络标号时必须精准定位到目标 MCU 引脚分支，禁止粗暴全局字符串替换误伤无关网络。
2. **保护已有 PCB 走线**：在 FW/NL → HW 方向同步到 PCB 时，只执行网表同步（更新网络归属与飞线）并列出受影响的旧走线清单，**绝不静默自动删除工程师已布好的关键走线或覆铜**。
3. **非标器件属性容错**：部分开源工程的 MCU 符号引脚名不规范（如只写 `IO8`、`PA9/TX1` 或仅有引脚号），需在确定性解析器中建立标准化映射表，无法高置信度匹配时交由 Agent 结合 `Manufacturer Part` 确认并提示人工核对。

---

## 8. 明确不做（Out of Scope）

为确保在热身赛周期内交付极高完成度、零翻车的精品，以下能力**明确排除在 MVP 之外**：
1. **不做“一句话从零生成整块原理图/PCB”**：避免落入高幻觉红海，聚焦已有 `.eprj3` 工程的软硬协同闭环。
2. **不做 PCB 自动布线/等长调优**：改引脚后通过 CLI 更新 PCB 网络与飞线并给出受影响清单，具体重新布线留给人工或专业自动布线器。
3. **首版不做全芯片覆盖**：首版把 **ESP32-S3** 和 **STM32F103C8T6** 做到 100% 精准可靠（覆盖社区 70%+ 常见项目），同时用开放 YAML Schema 设计芯片库，方便后续社区 PR 扩展 STM32F4/H7、RP2040、CH32V 等。
4. **首版不做实机硬件仪器联动**：不强依赖用户接示波器/逻辑分析仪/JTAG；先交付可编译烧录的自检固件，将“串口读数自动回传校验”列为 V2 演进路线。
5. **首版不做复杂 Web 前端平台**：优先把 CLI 交互、清晰 Diff 报告、原生 EDA 联动与 MCP/Skill 生态做扎实；可选提供一个轻量静态 HTML 交互式引脚映射总览页用于 Demo 展示。

---

## 9. 依赖、风险与应对预案（Dependencies & Risks）

### 9.1 外部与技术依赖
* **嘉立创EDA专业版客户端与内置 CLI**：需本地安装支持 `.eprj3` 与 CLI 的客户端版本（已确认当前开发环境已安装 `D:\lceda-pro\lceda-pro.exe`，项目样例版本为 `4.1.126`）。
* **Git**：用于 `.eprj3` 与固件仓库的版本快照和 Diff 提取。
* **大模型 API**：支持 Function Calling / Tool Use 的云端或本地模型（推荐至少配置 3 个不同厂商模型用于多模型对比评测）。

### 9.2 核心风险与缓解措施
| 风险项 | 严重度 | 具体表现 | 缓解与兜底方案 |
| :--- | :---: | :--- | :--- |
| **`lceda-pro` CLI 原理图网络标签写回 API 存在限制或差异** | 高 | 🔶 **假设**：内置 CLI 支持通过 `eda.*` JS API 改写原理图网络标号并同步 PCB；若某些版本 API 不完整，可能无法直接用 API 改线 | **双路径策略**：优先走官方 `lceda-pro` CLI API 写入；同时实现经过校验的 `.esch2` 定向增量修改器作为备选，且**两种路径改完后必须由 `lceda-pro` CLI 重新打开并跑原生 ERC 作为最终权威验收** |
| **芯片约束知识库不准确导致误报/漏报** | 高 | 大模型直接背芯片引脚表极易产生幻觉（例如记错 STM32 某封装的 AF 脚） | 严禁让 LLM 靠记忆判断引脚复用！所有 Strapping/AF/ADC/FT 规则全部固化为基于官方 Datasheet 校验过的确定性 YAML 规则库，LLM 只负责消费工具返回的查表结果进行推理与解释 |
| **固件代码风格千差万别导致解析失败** | 中 | 不同项目可能用 `#define`、`constexpr`、CubeMX `.ioc`、Kconfig 或自定义结构体定义引脚 | MVP 先精准支持两类最规范的适配器：**C 头文件 `#define` 约定（ESP-IDF / Arduino / 通用 C）** 与 **STM32CubeMX `.ioc` 文件**，通过 AST/正则确定性解析 + LLM 辅助识别非标命名，修改前强制展示 Unified Diff |
| **CLI 调用时编辑器会话锁死或无头超时** | 中 | 桌面客户端弹窗阻塞或端口占用导致自动化流程卡死 | 在 `CliBridge` 层封装严格超时控制、健康检查、单实例会话复用与结构化错误码，失败自动回滚不留脏文件 |

---

## 10. 赛事交付规划、Demo 脚本与待定问题

### 10.1 赛事交付物清单（对齐评委验收视角）
1. **公开 Git 仓库**（持续、真实的开发 Commit 记录，包含完整源码、芯片约束库、Skill & MCP 封装）；
2. **2 套完整可复现的双端测试工程**（`.eprj3` 硬件工程 + 配套可编译固件仓库）：
   * 工程 A：`ESP32-S3 物联网传感器板`（含 OLED I2C、传感器 SPI、LED、按键、故意埋入的 Strapping/ADC2 冲突用例）；
   * 工程 B：`STM32F103 最小控制板`（含 CubeMX `.ioc` + HAL 头文件 + UART/PWM/I2C 外设）；
3. **多模型评测报告（`eval/report.md`）**：3 个主流模型在 12 个测试 Case 上的量化指标对比表；
4. **2 分钟紧凑演示视频（Demo 分镜建议）**：
   * `0:00–0:20` **痛点引入**：展示一套真实的 ESP32-S3 `.eprj3` + 固件仓库，点明传统 ERC 零报错但其实藏了致命暗坑；
   * `0:20–0:50` **高光 1（语义体检）**：运行 `pincontract audit`，瞬间抓出 GPIO45 Strapping 坑、ADC2-WiFi 冲突、固件引脚不一致；
   * `0:50–1:25` **高光 2（双向闭环）**：先故意发一个违规改脚指令看 Agent 精准拦截反问；再确认合法方案，**实时录屏展示 `lceda-pro` 原理图自动改标号 → 同步 PCB → 原生 ERC=0 → 固件 `board_pins.h` 与自检代码同步更新**；
   * `1:25–1:45` **高光 3（HW → FW 反向同步）**：在嘉立创EDA里手动挪一个 I2C 引脚，跑一键同步，秒出 Git Diff 和更新后的固件代码；
   * `1:45–2:00` **工程硬实力收尾**：亮出 3 模型 × 12 用例 Benchmark 成绩单与开源复现命令。

### 10.2 推荐研发里程碑（假设 10~14 天冲刺节奏）
* **Milestone 1（Day 1–3）底座打通**：验证 `lceda-pro` CLI 实际可用命令与 `eda.*` API 能力；完成 `.enet` / `.eprj3` 解析器与 ESP32-S3 / STM32F103 确定性芯片约束库。
* **Milestone 2（Day 4–6）单向闭环**：打通 `audit` 语义体检 + `HW → FW` 自动同步与补丁生成 + `pin_contract.yaml` 双向校验。
* **Milestone 3（Day 7–9）双向闭环**：打通 `FW / NL → HW` 计划确认、CLI 自动改图/同步 PCB/原生 ERC 复验、原子回滚与违规拦截追问。
* **Milestone 4（Day 10–12）评测与打磨**：构建 12 个评测 Case 与多模型 Benchmark 脚本，封装 Agent Skill & MCP Server，完善样例工程。
* **Milestone 5（Day 13–14）交付与录屏**：清理复现文档、录屏剪辑 2 分钟高能 Demo、在 OSHWHub 与 GitHub 开源提交。

### 10.3 待定问题（Open Questions）
1. 🔵 **待定 #1（主要开发语言）**：工具层与 Agent 编排层采用 **Python**（生态丰富、易于写多模型评测脚本与数据解析）还是 **TypeScript/Node.js**（与嘉立创EDA JS 扩展 API 同构、便于封装 MCP）？*建议：Python 主控 + 轻量 JS 片段注入 `lceda-pro` CLI。*
2. 🔵 **待定 #2（首版重点示范主控）**：2 套示范工程是否确定为 **ESP32-S3（ESP-IDF/PlatformIO）+ STM32F103（CubeMX/HAL）**，还是你有现成的个人开源 MCU `.eprj3` 工程可以直接作为原型底座？
3. 🔵 **待定 #3（首选测试模型组合）**：多模型评测计划选用哪 3 个模型（例如 Claude + DeepSeek + Qwen，或 Gemini + DeepSeek + Qwen）？
4. 🔵 **待定 #4（交付主形态权重）**：希望以**独立命令行 Agent 工具**为主打、附带 Skill/MCP，还是以 **Claude Code / 通用 Agent Skill** 作为第一入口？

---

### PRD 自检摘要
* **最强章节**：方案架构（第 5 章）与用户故事/验收标准（第 7 章）——明确划分了“确定性工具层”与“Agent 推理层”的边界，直接规避 AI 操作 EDA 的幻觉顽疾。
* **最需尽快验证的核心假设**：🔶 `lceda-pro` V4.1.126 CLI 对原理图网络标签的写入与 PCB 同步 API 的实操行为（建议作为 Day 1 第一号技术 Spike，先用本地已安装的 `lceda-pro.exe` 跑通最小脚本再全面铺开）。
