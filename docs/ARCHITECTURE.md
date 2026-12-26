# ARCHITECTURE.md — PinContract 系统架构设计

> **文档状态**：v2.0（Skill 形态定稿；对应 [PRD.md](./PRD.md) v2.0、[INTERFACES.md](./INTERFACES.md) v1.2、[SKILL_SPEC.md](./SKILL_SPEC.md) v1.0 与 [AGENTS.md](../AGENTS.md)）  
> **适用范围**：首版聚焦 **1 块单页 ESP32-S3 `.eprj3` 样板 + 1 套可编译 ESP-IDF 固件 + 1 个 Skill（`SKILL.md` + 确定性工具脚本）**。自调模型的编排层、STM32、多页跨页写回、固件 Diff 自动改板、上板自检代码、MCP Server、Web 界面与自动布线均明确排除在首版架构之外。  
> **v2.0 审查修订（[PR #6 review 6278214709](https://github.com/foxxo1001/PinContract/pull/6#pullrequestreview-6278214709)）**：§1 写明 `init` 新建是唯一不经 `--apply --confirm` 的写入（原子 rename + 失败清理代替快照）；§3 Layer 1 的 `--help` 例外限定默认/JSON 调用；§7 用户级安装根改为候选根（dsh 待 T4.3）。

> **v1.0 → v2.0 变更**：删除「Layer 2 · AI Agent 编排层（`src/agent/`）」，其职责（意图解析 / 诊断解释 / 追问）移交**宿主助手**；新增 **Layer 0 · `SKILL.md` 说明书层**（非代码）；原 Layer 3 工具层直接对宿主暴露为 `pincontract` 子命令；Phase 0 实测事实回填 §6。

---

## 1. 设计原则与核心信条

1. **宿主助手负责推理，确定性工具负责动手**：
   - 听懂人话、意图 → 结构化参数、跨层诊断解释、候选脚权衡说明、欠约束追问、向用户确认——全部由**宿主助手**（Codex / Kimi Code / zcode / dsh）完成，行为由 `SKILL.md` 约束。
   - 网表解析、芯片规则校验、三方差异状态机、头文件补丁生成、编译门禁、`lceda-pro` CLI 调用、快照建立与原子回滚——**100% 由确定性代码实现**，**不含任何模型调用**。
   - 任何一方都**严禁直接拼接 `.esch2`/`.epcb2` 底层坐标或凭记忆背芯片引脚表**；宿主不得直接编辑受保护制品。
2. **默认 Dry-Run，双层护栏，写前快照**：
   - 写入命令（`sync` / `remap`）默认 Dry-Run，输出结构化 Plan / Unified Diff；只有 `--apply --confirm`（`remap` 还需 `--plan-id`）齐全才写盘。计划缓存与受保护制品隔离，见 [INTERFACES.md §5.4](./INTERFACES.md#54-计划缓存事务快照隔离与原子回滚协议)。唯一不经 `--apply --confirm` 的写入是 `init` 新建一个**尚不存在**的基线文件（目标已存在即 `Exit 10`）：无既有制品可破坏、无前状态可快照，以临时文件 + 同目录原子 rename + 失败清理代替快照（[INTERFACES.md §2.5](./INTERFACES.md)）。
   - 修改**既有**受保护制品前必须经过**确定性 Guardrail 二次硬拦截**与**原子快照落盘**。写入事务在 `COMMITTED` 前失败时执行回滚与 SHA-256 验签（`init` 新建见上条例外：失败时删除临时文件、保证目标不存在，残留才报 `Exit 7`）。
3. **单向依赖，严禁跨层耦合**：
   - 依赖方向严格为：`宿主助手（推理）` → `SKILL.md（流程/安全规则，被宿主读取）` → `确定性工具脚本（pincontract）` → `外部制品（.eprj3 / board_pins.h / pin_contract.yaml / configs）`。
   - 工具脚本层绝不反向依赖任何宿主或模型，保证纯工具链路可独立单测、离线验收、在 CI 与命令行直接运行。

---

## 2. 系统架构总览（宿主 → SKILL.md → 工具脚本 → 制品）

```mermaid
flowchart TD
    User["开发者 / 评委"] <-->|"自然语言 / 确认"| Host

    subgraph L0["Layer 0 · SKILL.md 说明书层（非代码，.agents/skills/pincontract/SKILL.md）"]
        Skill["何时用 / 环境自检 / 工作流 W0–W7 / 安全规则 / 退出码解读 / 禁止事项"]
    end

    subgraph Host["宿主助手（Codex / Kimi Code / zcode / dsh）— Layer H · 推理层（仓库之外）"]
        Intent["意图解析：原话 → --signal / --target-pin / --resolve"]
        Explain["方案解释 / 三方对照 / 追问"]
        Confirm["apply 前取得用户显式确认"]
    end

    Host -.->|"发现并读取"| Skill
    Host -->|"shell 调用；只读 stdout 的 1 个 JSON；按退出码分支"| CLI

    subgraph CLI["Layer 1 · 工具脚本入口（pincontract 子命令，src/cli/）"]
        CmdInit["pincontract init"]
        CmdAudit["pincontract audit"]
        CmdGuard["pincontract guardrail"]
        CmdSync["pincontract sync"]
        CmdRemap["pincontract remap"]
    end

    CLI --> Engine

    subgraph Engine["Layer 2 · 确定性引擎层（src/tools/，可独立单测，无模型依赖）"]
        NetParser["网表解析与端点比对器 (.eprj3 / .enet)"]
        StateEngine["三方基线比对与状态机引擎"]
        McuRuleEngine["ESP32-S3 芯片约束引擎 (加载 configs/ YAML)"]
        GuardEngine["确定性非法拦截护栏引擎"]
        FwPatcher["ESP-IDF 头文件解析 / 最小侵入补丁 / 编译校验器"]
        LcedaBridge["lceda-pro 4.1.126+ headless 桥接器 (Phase 0 已验证 JS 原子脚本)"]
        SnapshotTx["原子快照与 SHA-256 回滚管理器"]
    end

    Engine --> Artifacts

    subgraph Artifacts["外部工程与真相源制品"]
        Eprj3["ESP32-S3 单页 .eprj3 工程 (.esch2 / .epcb2 / .enet)"]
        Baseline["pin_contract.yaml (上次确认同步基线)"]
        Firmware["ESP-IDF 固件 (include/board_pins.h + CMake)"]
        McuConfigs["configs/ ESP32-S3 约束库 YAML"]
        Snapshots[".pincontract_snapshots/ (Git 忽略的原子快照)"]
    end
```

- **宿主助手在仓库之外**：它自带模型；本仓库不包含任何模型 SDK、API Key 或提示词。
- **`SKILL.md` 是本仓库的"用户界面"**：它不是代码，却规定了宿主如何使用工具；其结构规格见 [SKILL_SPEC.md §2](./SKILL_SPEC.md)。
- **工具脚本对宿主与人类一视同仁**：宿主调用与人工命令行、CI 验收脚本走同一入口、同一 JSON 包络、同一退出码。

---

## 3. 各层职责边界与目录映射

所有代码落位于 `src/`（字段与协议契约见 [INTERFACES.md](./INTERFACES.md)）：

| 层次 | 规划目录 / 位置 | 核心职责（只做什么） | 明确边界（绝不做什么） |
| :--- | :--- | :--- | :--- |
| **Layer 0 · `SKILL.md` 说明书层** | `.agents/skills/pincontract/SKILL.md`（+ 可选 `references/`） | 告诉宿主：何时用/不用、环境自检、工具速查、工作流 W0–W7、五条安全规则、退出码 → 宿主动作、追问话术、七条禁止事项 | 不含可执行逻辑；不复制字段级契约（指向 `references/` 与 `docs/`）；不写宿主私有 frontmatter 键 |
| **Layer H · 宿主助手（仓库外）** | Codex / Kimi Code / zcode / dsh | 解析自然语言为结构化参数；按 SKILL.md 编排调用；解释 JSON；Exit 3/5 追问；apply 前确认；如实转述退出码与 `writes_performed` | **无直接文件写权限**；不手写 EDA 坐标；不凭记忆给引脚号；不替用户确认；不改写工具结论 |
| **Layer 1 · 工具脚本入口层** | `src/cli/` | 解析子命令参数（`init`/`audit`/`guardrail`/`sync`/`remap`）、加载配置、校验 `--apply` / `--confirm` / `--plan-id` / `--resolve`、输出统一 stdout JSON/Markdown 与规范退出码；默认/JSON 调用下 `--help` 为唯一非 JSON 输出（显式 `--format markdown` 输出 Markdown） | 不内嵌芯片规则、不直接解析 `.enet`、不直接操作 `.eprj3`；**不调用任何模型** |
| **Layer 2 · 网表与基线引擎** | `src/tools/netlist/` & `src/tools/contract/` | 解析 `.enet` / `.eprj3` 提取主控 `U1` 引脚-网络-端点拓扑；读写并 Schema 校验 `pin_contract.yaml`；运行三方同步状态机；计算规范化 SHA-256 哈希 | 不直接修改 `.esch2`/`.epcb2` 图形文件；不自行裁决双边冲突 |
| **Layer 2 · 芯片约束与护栏** | `src/tools/constraints/` & `src/tools/guardrail/` | 加载 `configs/` 下 ESP32-S3 profile YAML（数据与 Schema **已随 PR #5 落位**：`esp32_s3_generic` / `esp32_s3_n16r8` + `mcu_constraints.schema.json`；加载器与继承/规则匹配单测已落位 `tests/constraints`，T1.4）；执行 Strapping / Flash / Octal PSRAM / USB JTAG / ADC2-WiFi / 输入脚 / 总线拓扑审计；提供写前二次硬拦截与合法空闲脚筛选（`alternatives[]` / `candidate_pins[]`） | 不硬编码规则到业务逻辑中；不依赖任何模型给出拦截结论 |
| **Layer 2 · 固件补丁与编译校验** | `src/tools/firmware/` | 解析 `board_pins.h` 宏定义（含行号与风格）；生成最小侵入 Unified Diff 补丁；调用 `idf.py build` 或 `gcc`/`clang -fsyntax-only` 验证编译通过 | 不重写无关业务代码、不破坏原有注释与宏格式、不发起硬件反向改板 |
| **Layer 2 · EDA 桥接层** | `src/tools/lceda/`（`bridge.py` + `js/{discover,read_state,repin_simple,pcb_sync,export_netlist}.js`；`scripts/phase0_spikes/*.js` 保留为 Phase 0 回归证据） | 通过 `LCEDA_PRO_BIN` 驱动 `lceda-pro`（`doctor`/`open --headless`/`invoke --code-file`/`session close --destroy`/`abort`/`session list`）；封装网表导出、四步换脚写序列（摘脚 → 改导线 → 改标号 → 修对端）、非交互全量更新 PCB（`importChanges(undefined, true)` + `save()`）、重开 ERC/PCB 校验与「待布线」飞线分类 | 不硬编码本机绝对路径；不直接手写 `.esch2`/`.epcb2` 原始坐标；严禁泄漏未关闭会话；不使用实测为 no-op 的 `pcb_Net.setNetlist` |
| **Layer 2 · 事务快照与回滚** | `src/tools/tx/` | 写前对 `.eprj3`、固件目录、`pin_contract.yaml` 建立带逐文件 SHA-256 清单的原子快照；事务失败时**先销毁并复核 EDA 会话**，再完整恢复并逐文件验签 | 快照落点按 [INTERFACES.md §5.4](./INTERFACES.md#54-计划缓存事务快照隔离与原子回滚协议) 校验 |

> **已删除**：v1.0 的「Layer 2 · AI Agent 编排层（`src/agent/`：Planner / Auditor / Clarifier / LlmAdapter）」。`src/agent/` 目录不再规划；`src/README.md` 已随 T5.0 同步。

---

## 4. 三方同步状态机（Baseline vs HW vs FW）

PinContract 将 `pin_contract.yaml` 定义为**上次确认同步基线（`Base`）**。每次执行 `audit` 或 `sync` 时，**工具层**读取当前硬件网表（`HW`）与当前固件宏（`FW`），按信号逐一进入确定性状态机；需要人裁决的分支以退出码 + 结构化字段交给宿主去追问：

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
    BlockConflict --> HW_ONLY_CHANGED: 宿主回传 --resolve signal_id=use_hw
    BlockConflict --> RemapWorkflow: 宿主回传 use_fw_remap / set_pin (产出 plan_id 委托 remap)
    BlockConflict --> [*]: 宿主回传 abort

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
| `CONFLICT_DIVERGED` | `HW != Base && FW != Base && HW != FW` | 报 `P0` `THREE_WAY_CONFLICT` | **阻断自动覆盖（Exit 3）**，输出 `Base / HW / FW` 三方对照表等待宿主回传 `--resolve` 裁决 | 绝不自动写 |
| `ORPHAN_HW` / `ORPHAN_FW` | 仅一侧存在端点或宏 | 报漏定义/孤立引脚告警 | 报告并跳过自动覆盖 | 否 |

---

## 5. 四大核心工作流数据流（宿主编排，工具执行）

### 5.1 工作流 A · 跨层语义审计（`pincontract audit`，只读）
1. 读取 `pin_contract.yaml`，解析对应 `.enet` 网表（可选先通过 `lceda-pro` 刷新导出）与 `board_pins.h`。
2. 确定性运行三方状态机与 `configs/mcu/<profile>.yaml` 规则引擎，产出原始 `signal_states` 与 `findings`（含 `hw_anchor` / `fw_anchor` / `rule_id`）。
3. 宿主基于 `stdout` JSON 生成自然语言解释与修复建议摘要，但**不改变任何确定性严重度或规则命中结果**（工具不再调用模型，v1.0 的"可选 AI 摘要"步骤已删除）。
4. 全程只读，附带前后 SHA-256 哈希输出 JSON/Markdown 报告。

### 5.2 工作流 B · 硬件单边变更同步固件（`pincontract sync`）
1. 复用审计链路识别全部 `HW_ONLY_CHANGED`、`BOTH_CONVERGED`、`CONFLICT_DIVERGED` 与 `ORPHAN_HW`/`ORPHAN_FW` 信号（孤立信号记录告警并跳过写入）。
2. 按 [INTERFACES.md §2.2](./INTERFACES.md#22-pincontract-sync硬件单边变更同步固件--双边冲突裁决) 优先级执行阻断判定：`Exit 4`（任一新脚命中 P0 硬拦截） > `Exit 3`（存在未 `--resolve` 的双边异值冲突） > `Exit 5`（任一新脚触发 `CLARIFY` 需人工确认）；任一阻断命中即整批零写入。宿主据此向用户解释 / 展示三方对照 / 追问。
3. 对合法待同步信号生成最小侵入 `board_pins.h` Unified Diff。Dry-Run 成功时返回 `Exit 0`，受保护制品零写入。仅含反向裁决时生成委托计划并缓存，含待提交固件或基线变更时仅标记 `DELEGATE_REMAP`。
4. 用户确认后（宿主回传 `--apply --confirm`）：有委托计划时先预检缓存，再提交同批次的固件与基线变更。建立原子快照 → 应用头文件补丁 → 隔离编译或语法验证 → 复核已同步信号 `HW == FW` → 更新 `pin_contract.yaml` → 采集写后摘要 → 标记 `COMMITTED`。事务失败时回滚，验签通过返回 `Exit 6`，失败返回 `Exit 7`，两种情况的 `delegated_plans` 均为 `[]`。
5. `COMMITTED` 后若有委托计划，则重新采集受保护制品的原始字节哈希，再生成并逐项持久化。任一计划失败时返回 `Exit 8`，`writes_performed: true`，按 [INTERFACES.md §2.2](./INTERFACES.md#22-pincontract-sync硬件单边变更同步固件--双边冲突裁决) 返回成功落盘的计划和 `delegated_plan_failures[]`，保留已提交事务。修复问题后用 `sync` 的 Dry-Run 从当前状态重新生成计划。无委托或计划全部落盘时返回 `Exit 0`，用户可以通过 `pincontract remap --apply --confirm --plan-id <id>` 确认执行已生成的计划。

### 5.3 工作流 C · 经确认的单信号反向换脚（`pincontract remap`）
```mermaid
sequenceDiagram
    actor User as 开发者
    participant Host as 宿主助手（推理，仓库外）
    participant CLI as pincontract CLI
    participant Guard as 确定性 Guardrail
    participant Tx as Snapshot/Rollback
    participant EDA as lceda-pro Bridge (headless)
    participant FW as 固件补丁与编译校验

    User->>Host: "把 STATUS_LED 从 GPIO45 换到安全空闲脚"
    Host->>Host: 解析为 --signal status_led --target-pin auto（原话放 --request）

    Host->>CLI: pincontract remap --signal status_led --target-pin auto --request "..."（预览模式 Dry-Run）
    CLI->>Guard: 源脚查锁定/电源地保护(from_pin_and_net), 目标脚查全部芯片约束(target_pin_only)
    alt 非法请求或欠约束
        Guard-->>CLI: BLOCK (Exit 4) / CLARIFY (Exit 5), 零写入
        CLI-->>Host: 拒绝原因 + 合法备选 / 追问选项
        Host-->>User: 解释 blocked_by / 按 clarification_questions 追问
    else 方案合法
        Guard-->>CLI: ALLOW + 计算确定性 plan_id (4键哈希投影, 排除 rationale/request_text/candidate_pins) + 写入受保护树外独立计划缓存
        CLI-->>Host: 结构化 Plan 与 plan_id (受保护制品零写入、零新增文件)
        Host-->>User: 展示 Plan（from/to/理由/候选/受影响端点与宏/Diff）
    end

    User-->>Host: 显式确认
    Host->>CLI: pincontract remap --apply --confirm --plan-id <id> --headless（互斥执行模式）
    CLI->>Guard: 校验 plan_id 完整性 + 复核 input_hashes 未变更 + 写前二次确定性硬拦截
    CLI->>Tx: 创建 .eprj3 + 固件 + 基线原子快照
    CLI->>EDA: open --headless -> invoke(四步换脚写序列) -> invoke(importChanges+save) -> close --destroy + session list 复核
    CLI->>EDA: 重开工程 -> 导出新网表 + 复跑原生 ERC/PCB 检查 -> close --destroy
    CLI->>EDA: 校验: 旧脚脱网 / 新脚入网 / 其余端点与无关走线不变 / 预期飞线标为「待布线」
    alt EDA 执行或校验失败
        CLI->>Tx: 销毁会话并经 session list 复核 -> 全目标增删恢复 + 原始字节 SHA-256 验签
        CLI-->>Host: Exit 6 (已 100% 回滚) 或 Exit 7 (回滚/会话销毁异常) + 诊断报告
    else 硬件校验通过
        CLI->>FW: 写入 board_pins.h 补丁 + 隔离构建目录编译校验
        alt 编译失败
            CLI->>Tx: 联动回滚全部(含 .eprj3 与固件) + 原始字节 SHA-256 验签
            CLI-->>Host: Exit 6 (已 100% 回滚) 或 Exit 7 (回滚异常)
        else 全部通过
            CLI->>Tx: 推进 pin_contract.yaml 基线哈希与时间戳，标记事务 COMMITTED
            CLI-->>Host: Exit 0 + 完整软硬对齐证据报告 (eda_execution / fw_verification / snapshot)
        end
    end
    Host-->>User: 如实汇报（含 writes_performed、快照目录、待布线飞线）
```

### 5.4 工作流 D · 非法拦截与主动追问（`pincontract guardrail`）
- 独立子命令与写前内嵌守门共用同一确定性内核 `GuardEngine`。
- 严格区分规则作用端（详见 [INTERFACES.md §4.3](./INTERFACES.md)）：`from_pin_and_net` 规则（`locked_pins`、电源/地网络）在迁出端与迁入端同时拦截；`target_pin_only` 规则（Strapping、Flash/PSRAM、仅输入脚、ADC2-WiFi、USB JTAG）仅拦截迁入目标脚，确保允许从有风险的 `GPIO45` 安全迁出。
- 所有 `BLOCK`（Exit 4） / `CLARIFY`（Exit 5）路径均保证 `writes_performed: false` 并输出入口/出口原始字节哈希（外部验收脚本须独立二次复核）。
- **追问归宿主**：工具只输出 `clarification_questions[]`（`question_id` / `prompt` / `options`），由宿主原样向用户提问；工具不自拟默认值。

---

## 6. 技术栈基线与已拍板决策（2026-12-26）

对照 [PRD.md §10.3](./PRD.md) 与 [AGENTS.md §8](../AGENTS.md)，本架构采用如下已拍板基线并保留接口无关性（所有跨车道协作以 [INTERFACES.md](./INTERFACES.md) 为唯一契约）：

| 决策项 | 已拍板基线 | 状态 | 架构解耦保障 |
| :--- | :--- | :--- | :--- |
| **1. 主力实现语言** | **Python 3.11+**（工具脚本入口 + 确定性引擎）+ **JS 原子脚本**（通过 `lceda-pro invoke --code-file` 注入，Phase 0 已实测 5 个） | ✅ **已拍板（2026-12-26）**：**Python 3.11+** 定稿（Phase 0 驱动器已用 Python 标准库实现并实测；配合极简 JS 原子脚本） | stdout JSON、YAML Schema 与 `lceda-pro` 桥接协议均与实现语言解耦 |
| **2. 推理方（原「P0 主力大模型」）** | **宿主助手**：P0 主力宿主为 **DeepSeek Harness（dsh）**，经 `SKILL.md` 驱动工具；Codex / Kimi Code 作为 P1 横向对比仍待实测（zcode 本机未安装）；本仓库**不含** `LlmAdapter`、模型 SDK、API Key | ✅ **已拍板（2026-12-26）**：P0 宿主 = dsh；宿主跑测 T4.2/T4.3 待实测 | 工具层不依赖任何宿主；切换宿主零侵入核心逻辑；四宿主均原生支持 `SKILL.md` 并从 `.agents/skills/` 发现（[SKILL_SPEC.md §5](./SKILL_SPEC.md)） |
| **3. 固件编译校验方式** | 双模式校验器：优先调用本机 `idf.py build`（`idf_build` 模式）；未装 ESP-IDF 时可显式切换轻量 `gcc`/`clang -fsyntax-only` 头文件语法桩（`syntax_only` 模式）；本机已安装 ESP-IDF（`IDF_PATH` 参考 `D:\esp\v6.1\esp-idf`） | ✅ **已拍板（2026-12-26）**：双模式定稿；本机已装 ESP-IDF 可走 `idf_build`，报告中如实标注实际模式 | 两种模式输出统一 `compile_verification` / `fw_verification` 结构，禁止将 `syntax_only` 冒充为完整 `idf.py build` |
| **4. `lceda-pro` 真实写回与无头行为** | 基于 `lceda-pro 4.1.126.e878aa07`（环境变量 `LCEDA_PRO_BIN` 注入） | ✅ **Phase 0 已实测**（[PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md)）：headless 全链路可用、设计同步入口为 `pcb_Document.importChanges(undefined, true)` + `save()`、换脚须四步写序列、七条坑已固化 | 真实 API 方法名与 DRC/飞线行为已回填 [INTERFACES.md §5.2 / §8](./INTERFACES.md)；`remap` 的 `eda_execution` 字段（`netlist_verification` 四项、`expected_unrouted_ratsnest`）直接对应 Phase 0 判据 |

---

## 7. Skill 分发与宿主适配（摘要）

- **规范位置**：`.agents/skills/pincontract/SKILL.md`（四宿主均从项目级 `.agents/skills/` 发现）；用户工程经 `scripts/install_skill.py` 安装到 `<project>/.agents/skills/pincontract/`（四宿主通用的项目级根）或用户级**候选 / 默认回退根** `~/.agents/skills/pincontract/`（Codex / zcode / Kimi 已核实；dsh 的 `<agentsHome>` 默认值待 T4.3 确认，不一致时按宿主补装 `<dshHome>/skills/`）。
- **四宿主差异**（发现根、frontmatter 约束、触发方式、核对命令）逐项表见 [SKILL_SPEC.md §5.2](./SKILL_SPEC.md)，来源已标注；首次冒烟清单 H1–H7 见 §5.4。
- **对架构的约束**：SKILL.md 只能依赖 `pincontract` 命令与 `stdout` JSON，不得依赖任何宿主私有能力；工具脚本不得假设自己被哪个宿主调用（人工命令行与 CI 走同一入口）。
