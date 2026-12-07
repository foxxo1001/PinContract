# ARCHITECTURE.md — PinContract 系统架构设计

> **文档状态**：v1.0（MVP 骨架与契约基线，对应 [PRD.md](./PRD.md) v1.1 与 [AGENTS.md](../AGENTS.md)）  
> **适用范围**：首版聚焦 **1 块单页 ESP32-S3 `.eprj3` 样板 + 1 套可编译 ESP-IDF 固件 + 1 个 CLI 入口（`pincontract`）**。STM32、多页跨页写回、固件 Diff 自动改板、上板自检代码、MCP Server、Web 界面与自动布线均明确排除在首版架构之外。

---

## 1. 设计原则与核心信条

1. **确定性工具兜底 + 大模型语义推理**：
   - 网表解析、芯片规则校验、三方差异状态机、头文件补丁生成、编译门禁、`lceda-pro` CLI 调用、快照建立与原子回滚**100% 由确定性代码实现**。
   - LLM 仅负责自然语言意图解析、跨层诊断解释、候选安全脚权衡说明、欠约束追问与补丁摘要，**严禁 LLM 直接拼接 `.esch2`/`.epcb2` 底层坐标或凭记忆背芯片引脚表**。
2. **默认 Dry-Run，双层护栏，写前快照**：
   - 写入命令（`sync` / `remap`）默认 Dry-Run，输出结构化 Plan / Unified Diff。计划缓存与受保护制品隔离，见 [INTERFACES.md §5.4](./INTERFACES.md#54-计划缓存事务快照隔离与原子回滚协议)。
   - 修改受保护制品前必须经过**确定性 Guardrail 二次硬拦截**与**原子快照落盘**。写入事务在 `COMMITTED` 前失败时执行回滚与 SHA-256 验签。
3. **单向依赖，严禁跨层耦合**：
   - 依赖方向严格为：`CLI 入口层` → `AI Agent 编排层` → `确定性工具与验证层` → `外部制品（.eprj3 / board_pins.h / pin_contract.yaml / configs）`。
   - 确定性工具层绝不反向依赖 LLM 或 CLI 交互层，保证纯工具链路可独立单测与离线验收。

---

## 2. 三层系统架构总览

```mermaid
flowchart TD
    User["开发者 / 评委 / 自动化验收脚本"] --> CLI

    subgraph CLI["Layer 1 · CLI 入口层 (src/cli/)"]
        CmdAudit["pincontract audit"]
        CmdSync["pincontract sync"]
        CmdRemap["pincontract remap"]
        CmdGuard["pincontract guardrail"]
        CmdInit["pincontract init"]
    end

    CLI --> AgentLayer
    CmdGuard -->|"纯确定性直通（不经 LLM）"| GuardEngine
    CmdInit -->|"纯确定性抽取（不经 LLM）"| NetParser

    subgraph AgentLayer["Layer 2 · AI Agent 编排层 (src/agent/)"]
        IntentPlanner["意图解析与换脚规划器 (Planner)"]
        SemanticAuditor["跨层诊断解释器 (Auditor)"]
        ConflictDialog["三方冲突说明与追问器 (Clarifier)"]
        LlmAdapter["模型适配抽象层 (P0: 1家主力 / P1: 多厂商扩展)"]
        IntentPlanner <--> LlmAdapter
        SemanticAuditor <--> LlmAdapter
        ConflictDialog <--> LlmAdapter
    end

    AgentLayer -->|"结构化确定性 Tool Calling"| ToolLayer

    subgraph ToolLayer["Layer 3 · 确定性工具与验证层 (src/tools/)"]
        NetParser["网表解析与端点比对器 (.eprj3 / .enet)"]
        StateEngine["三方基线比对与状态机引擎"]
        McuRuleEngine["ESP32-S3 芯片约束引擎 (加载 configs/ YAML)"]
        GuardEngine["确定性非法拦截护栏引擎"]
        FwPatcher["ESP-IDF 头文件解析 / 最小侵入补丁 / 编译校验器"]
        LcedaBridge["lceda-pro 4.1.126+ CLI 桥接器 (含轻量 JS 片段)"]
        SnapshotTx["原子快照与 SHA-256 回滚管理器"]
    end

    ToolLayer --> Artifacts

    subgraph Artifacts["外部工程与真相源制品"]
        Eprj3["ESP32-S3 单页 .eprj3 工程 (.esch2 / .epcb2 / .enet)"]
        Baseline["pin_contract.yaml (上次确认同步基线)"]
        Firmware["ESP-IDF 固件 (include/board_pins.h + CMake)"]
        McuConfigs["configs/ ESP32-S3 约束库 YAML"]
        Snapshots[".pincontract_snapshots/ (Git 忽略的原子快照)"]
    end
```

---

## 3. 模块职责边界与代码目录映射

所有代码落位于 `src/`（详细字段与协议契约见 [INTERFACES.md](./INTERFACES.md)）：

| 层次 | 规划目录 | 核心职责（只做什么） | 明确边界（绝不做什么） |
| :--- | :--- | :--- | :--- |
| **Layer 1 · CLI 入口层** | `src/cli/` | 解析子命令参数（`audit`/`sync`/`remap`/`guardrail`/`init`）、加载配置、校验 `--apply` / `--confirm` / `--plan-id`、输出统一 stdout JSON/Markdown 与规范退出码 | 不内嵌芯片规则、不直接解析 `.enet`、不直接操作 `.eprj3` 或调用大模型 SDK |
| **Layer 2 · AI Agent 编排层** | `src/agent/` | 将自然语言换脚意图解析为结构化候选方案、结合工具层结果生成人类可读诊断与追问选项、编排多步只读探测与 Plan 呈现 | **无直接文件写权限**、不绕过 Guardrail、不生成 EDA 底层图形坐标、不硬编码引脚限制 |
| **Layer 3 · 网表与基线引擎** | `src/tools/netlist/` & `src/tools/contract/` | 解析 `.enet` / `.eprj3` 提取主控 `U1` 引脚-网络-端点拓扑；读写并 Schema 校验 `pin_contract.yaml`；运行三方同步状态机；计算规范化 SHA-256 哈希 | 不直接修改 `.esch2`/`.epcb2` 图形文件；不自行裁决双边冲突 |
| **Layer 3 · 芯片约束与护栏** | `src/tools/constraints/` & `src/tools/guardrail/` | 加载 `configs/` 下 ESP32-S3 profile YAML；执行 Strapping / Flash / Octal PSRAM / USB JTAG / ADC2-WiFi / 输入脚 / 总线拓扑审计；提供写前二次硬拦截与合法空闲脚筛选 | 不硬编码规则到业务逻辑中；不依赖 LLM 给出拦截结论 |
| **Layer 3 · 固件补丁与编译校验** | `src/tools/firmware/` | 解析 `board_pins.h` 宏定义（含行号与风格）；生成最小侵入 Unified Diff 补丁；调用 `idf.py build` 或 `gcc`/`clang -fsyntax-only` 验证编译通过 | 不重写无关业务代码、不破坏原有注释与宏格式、不发起硬件反向改板 |
| **Layer 3 · EDA CLI 桥接层** | `src/tools/lceda/` & `scripts/lceda_js/` | 通过 `LCEDA_PRO_BIN` 驱动 `lceda-pro`（`doctor`/`open`/`invoke --code-file`/`session close --destroy`/`abort`/`format validate`）；封装网表导出、单页网络标号修改、非交互全量更新 PCB、重开 ERC/PCB 校验与「待布线」飞线分类 | 不硬编码本机绝对路径；不直接手写 `.esch2`/`.epcb2` 原始坐标；严禁泄漏未关闭会话 |
| **Layer 3 · 事务快照与回滚** | `src/tools/tx/` | 写前对 `.eprj3`、固件目录、`pin_contract.yaml` 建立带逐文件 SHA-256 清单的原子快照。事务失败时先关闭 EDA 会话再完整恢复并逐文件验签 | 快照落点按 [INTERFACES.md §5.4](./INTERFACES.md#54-计划缓存事务快照隔离与原子回滚协议) 校验 |

---

## 4. 三方同步状态机（Baseline vs HW vs FW）

PinContract 将 `pin_contract.yaml` 定义为**上次确认同步基线（`Base`）**。每次执行 `audit` 或 `sync` 时，工具层读取当前硬件网表（`HW`）与当前固件宏（`FW`），按信号逐一进入确定性状态机：

```mermaid
stateDiagram-v2
    [*] --> ReadTriplet: 读取 Base / HW / FW

    ReadTriplet --> ALIGNED: HW == Base 且 FW == Base
    ReadTriplet --> HW_ONLY_CHANGED: HW != Base 且 FW == Base
    ReadTriplet --> FW_ONLY_CHANGED: HW == Base 且 FW != Base
    ReadTriplet --> BOTH_CONVERGED: HW != Base 且 FW != Base 且 HW == FW
    ReadTriplet --> CONFLICT_DIVERGED: HW != Base 且 FW != Base 且 HW != FW
    ReadTriplet --> ORPHAN_SIDE: 仅硬件或仅固件存在该信号

    ALIGNED --> SemanticCheck: 运行 ESP32-S3 芯片与总线审计
    SemanticCheck --> [*]: 输出分级告警 (零写入)

    HW_ONLY_CHANGED --> GuardrailCheck: 校验新 HW 引脚合法性 (target_pin_only + 保护网)
    GuardrailCheck --> BlockedZeroWrite: 命中 P0 拦截规则 (Exit 4)
    GuardrailCheck --> ClarifyZeroWrite: 命中需确认规则如 USB JTAG (Exit 5)
    GuardrailCheck --> GeneratePatch: 合法 -> 生成 board_pins.h Unified Diff
    GeneratePatch --> DryRunPlan: 默认 Dry-Run (Exit 0, 零写入)
    GeneratePatch --> SnapshotAndApply: 显式 --apply --confirm
    SnapshotAndApply --> CompileVerify: 写补丁 + 隔离构建目录编译校验
    CompileVerify --> CommitBaseline: 校验通过 -> 更新 pin_contract.yaml
    CompileVerify --> AtomicRollback: 校验失败 -> 回滚 + 原始字节 SHA-256 验签 (Exit 6/7)

    FW_ONLY_CHANGED --> ReportDrift: 报告固件单边漂移 (首版不自动改板, 零写入)

    BOTH_CONVERGED --> FastForwardCheck: 语义检查 + 编译核验
    FastForwardCheck --> CommitBaseline: 确认后快进基线
    FastForwardCheck --> BlockedZeroWrite: 新引脚不合法

    CONFLICT_DIVERGED --> BlockConflict: 阻断自动覆盖, 输出三方对照表 (Exit 3, 零写入)
    BlockConflict --> HW_ONLY_CHANGED: 用户选择 use_hw
    BlockConflict --> RemapWorkflow: 用户选择 use_fw_remap / set_pin (产出 plan_id 委托 remap)
    BlockConflict --> [*]: 用户选择 abort

    ORPHAN_SIDE --> [*]: 标记漏定义/孤立引脚告警 (sync 跳过写盘, 零写入)
    BlockedZeroWrite --> [*]
    ClarifyZeroWrite --> [*]
    DryRunPlan --> [*]
    ReportDrift --> [*]
    CommitBaseline --> [*]
    AtomicRollback --> [*]
    RemapWorkflow --> [*]
```

### 状态判定与动作摘要

| 状态枚举 | 精确判定条件 | `audit` 行为 | `sync` 行为 | 是否允许自动写盘 |
| :--- | :--- | :--- | :--- | :---: |
| `ALIGNED` | `HW == Base && FW == Base` | 仅做 ESP32-S3 芯片与总线语义检查 | 无变更跳过 | 否 |
| `HW_ONLY_CHANGED` | `HW != Base && FW == Base` | 报 `SYNC_DRIFT` 告警 + 新脚语义检查 | 校验通过后生成 `board_pins.h` 最小补丁，确认后应用、编译验证并更新基线 | 仅确认后 |
| `FW_ONLY_CHANGED` | `HW == Base && FW != Base` | 报固件单边漂移告警 | 首版**仅报告漂移，不自动改板**，引导用户核对或走显式 `remap` | 否 |
| `BOTH_CONVERGED` | `HW != Base && FW != Base && HW == FW` | 报基线落后告警 + 新脚语义检查 | 通过语义与编译核验后，经确认快进 `pin_contract.yaml` 基线 | 仅确认后 |
| `CONFLICT_DIVERGED` | `HW != Base && FW != Base && HW != FW` | 报 `P0` `THREE_WAY_CONFLICT` | **阻断自动覆盖（Exit 3）**，输出 `Base / HW / FW` 三方对照表等待 `--resolve` 裁决 | 绝不自动写 |
| `ORPHAN_HW` / `ORPHAN_FW` | 仅一侧存在端点或宏 | 报漏定义/孤立引脚告警 | 报告并跳过自动覆盖 | 否 |

---

## 5. 四大核心工作流数据流

### 5.1 工作流 A · 跨层语义审计（`pincontract audit`）
1. 读取 `pin_contract.yaml`，解析对应 `.enet` 网表（可选先通过 `lceda-pro` 刷新导出）与 `board_pins.h`。
2. 确定性运行三方状态机与 `configs/mcu/<profile>.yaml` 规则引擎，产出原始 `signal_states` 与 `findings`（含 `hw_anchor` / `fw_anchor` / `rule_id`）。
3. （可选）由 AI 编排层补充自然语言修复建议摘要，但**不改变任何确定性严重度或规则命中结果**。
4. 全程只读，附带前后 SHA-256 哈希输出 JSON/Markdown 报告。

### 5.2 工作流 B · 硬件单边变更同步固件（`pincontract sync`）
1. 复用审计链路识别全部 `HW_ONLY_CHANGED`、`BOTH_CONVERGED`、`CONFLICT_DIVERGED` 与 `ORPHAN_HW`/`ORPHAN_FW` 信号（孤立信号记录告警并跳过写入）。
2. 按 [INTERFACES.md §2.2](./INTERFACES.md) 优先级执行阻断判定：`Exit 4`（任一新脚命中 P0 硬拦截） > `Exit 3`（存在未 `--resolve` 的双边异值冲突） > `Exit 5`（任一新脚触发 `CLARIFY` 需人工确认）；任一阻断命中即整批零写入。
3. 对合法待同步信号生成最小侵入 `board_pins.h` Unified Diff。Dry-Run 成功时返回 `Exit 0`，受保护制品零写入。仅含反向裁决时生成委托计划并缓存，含待提交固件或基线变更时仅标记 `DELEGATE_REMAP`。
4. 确认执行后，有委托计划时先预检缓存，再提交同批次的固件与基线变更。建立原子快照 → 应用头文件补丁 → 隔离编译或语法验证 → 复核已同步信号 `HW == FW` → 更新 `pin_contract.yaml` → 采集写后摘要 → 标记 `COMMITTED`。事务失败时回滚，验签通过返回 `Exit 6`，失败返回 `Exit 7`，两种情况的 `delegated_plans` 均为 `[]`。
5. `COMMITTED` 后若有委托计划，则重新采集受保护制品的原始字节哈希，再生成并逐项持久化。任一计划失败时返回 `Exit 8`，`writes_performed: true`，按 [INTERFACES.md §2.2](./INTERFACES.md#22-pincontract-sync硬件单边变更同步固件--双边冲突裁决) 返回成功落盘的计划和 `delegated_plan_failures[]`，保留已提交事务。修复问题后用 `sync` 的 Dry-Run 从当前状态重新生成计划。无委托或计划全部落盘时返回 `Exit 0`，用户可以通过 `pincontract remap --apply --confirm --plan-id <id>` 确认执行已生成的计划。

### 5.3 工作流 C · 经确认的单信号反向换脚（`pincontract remap`）
```mermaid
sequenceDiagram
    actor User as 开发者
    participant CLI as pincontract CLI
    participant Agent as AI Planner
    participant Guard as 确定性 Guardrail
    participant Tx as Snapshot/Rollback
    participant EDA as lceda-pro Bridge
    participant FW as 固件补丁与编译校验

    User->>CLI: pincontract remap --request "..." (预览模式 Dry-Run)
    CLI->>Agent: 解析信号意图 + 读取网表/约束库
    Agent->>Guard: 源脚查锁定/电源地保护(from_pin_and_net), 目标脚查全部芯片约束(target_pin_only)
    alt 非法请求或欠约束
        Guard-->>CLI: BLOCK (Exit 4) / CLARIFY (Exit 5), 零写入
        CLI-->>User: 拒绝原因 + 合法备选 / 追问选项
    else 方案合法
        Guard-->>CLI: ALLOW + 计算确定性 plan_id (4键哈希投影, 排除 rationale) + 写入受保护树外独立计划缓存
        CLI-->>User: 输出结构化 Plan 与 plan_id (受保护制品零写入、零新增文件)
    end

    User->>CLI: pincontract remap --apply --confirm --plan-id <id> (互斥执行模式)
    CLI->>Guard: 校验 plan_id 完整性 + 复核 input_hashes 未变更 + 写前二次确定性硬拦截
    CLI->>Tx: 创建 .eprj3 + 固件 + 基线原子快照
    CLI->>EDA: open -> invoke(改单页网络标号) -> invoke(非交互全量更新PCB) -> save -> close --destroy
    CLI->>EDA: 重开工程 -> 导出新网表 + 复跑原生 ERC/PCB 检查 -> close --destroy
    CLI->>EDA: 校验: 旧脚脱网 / 新脚入网 / 其余端点与无关走线不变 / 预期飞线标为「待布线」
    alt EDA 执行或校验失败
        CLI->>Tx: 销毁会话并经 session list 复核 -> 全目标增删恢复 + 原始字节 SHA-256 验签
        CLI-->>User: Exit 6 (已 100% 回滚) 或 Exit 7 (回滚/会话销毁异常) + 诊断报告
    else 硬件校验通过
        CLI->>FW: 写入 board_pins.h 补丁 + 隔离构建目录编译校验
        alt 编译失败
            CLI->>Tx: 联动回滚全部(含 .eprj3 与固件) + 原始字节 SHA-256 验签
            CLI-->>User: Exit 6 (已 100% 回滚) 或 Exit 7 (回滚异常)
        else 全部通过
            CLI->>Tx: 推进 pin_contract.yaml 基线哈希与时间戳，标记事务 COMMITTED
            CLI-->>User: Exit 0 + 完整软硬对齐证据报告
        end
    end
```

### 5.4 工作流 D · 非法拦截与主动追问（`pincontract guardrail`）
- 独立子命令与写前内嵌守门共用同一确定性内核 `GuardEngine`。
- 严格区分规则作用端（详见 [INTERFACES.md §4.3](./INTERFACES.md)）：`from_pin_and_net` 规则（`locked_pins`、电源/地网络）在迁出端与迁入端同时拦截；`target_pin_only` 规则（Strapping、Flash/PSRAM、仅输入脚、ADC2-WiFi、USB JTAG）仅拦截迁入目标脚，确保允许从有风险的 `GPIO45` 安全迁出。
- 所有 `BLOCK`（Exit 4） / `CLARIFY`（Exit 5）路径均保证 `writes_performed: false` 并输出入口/出口原始字节哈希（外部验收脚本须独立二次复核）。

---

## 6. 技术栈基线与待拍板决策追踪

对照 [PRD.md §10.3](./PRD.md) 与 [AGENTS.md §8](../AGENTS.md)，本架构采用如下推荐基线并保留接口无关性（所有跨车道协作以 [INTERFACES.md](./INTERFACES.md) 为唯一契约）：

| 决策项 | 当前推荐基线 | 状态 | 架构解耦保障 |
| :--- | :--- | :--- | :--- |
| **1. 主力实现语言** | **Python 3.11+**（CLI + 确定性工具层 + Agent 编排）+ **极简 JS 片段**（通过 `lceda-pro invoke --code-file` 注入） | 🔵 推荐基线（待最终拍板） | CLI stdout JSON、YAML Schema 与 `lceda-pro` 桥接协议均与实现语言解耦 |
| **2. P0 主力大模型** | 通过统一 `LlmAdapter` 抽象（支持 OpenAI-compatible / Anthropic / Gemini 协议，密钥仅经 `.env` 注入）；P0 先跑透 1 家主力模型 | 🔵 待拍板具体厂商 | 确定性层不依赖任何特定模型 SDK，切换模型零侵入核心逻辑 |
| **3. 固件编译校验方式** | 双模式校验器：优先调用本机 `idf.py build`（`idf_build` 模式）；未装 ESP-IDF 时可显式切换轻量 `gcc`/`clang -fsyntax-only` 头文件语法桩（`syntax_only` 模式），报告中如实标注实际模式 | 🔵 待确认本机 `idf.py` 环境 | 两种模式输出统一 `compile_verification` 结构，禁止将 `syntax_only` 冒充为完整 `idf.py build` |
| **4. `lceda-pro` 真实写回与无头行为** | 基于 `lceda-pro 4.1.126.e878aa07`（环境变量 `LCEDA_PRO_BIN` 注入） | 🔶 待 Phase 0 Day 1 Spike 实测固化 | Phase 0 跑通后将真实 API 方法名、DRC/飞线行为回填至 [INTERFACES.md](./INTERFACES.md) |
