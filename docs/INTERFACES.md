# INTERFACES.md — PinContract 接口与数据契约规范（SSOT）

> **文档状态**：v1.2（Skill 形态定稿：移除自调模型编排残留、`remap` 预览改由宿主解析意图、§7 改为宿主调用边界、§5/§8 回填 Phase 0 实测；字段级 SSOT，下游实现车道唯一接口真相源，严格遵循「先契约后实现」规则）  
> **适用范围**：CLI 子命令契约、`pin_contract.yaml` Schema、ESP32-S3 芯片约束库 YAML Schema、`lceda-pro` 4.1.126+ 桥接协议、`include/` 头文件宏规范及**宿主助手（Codex / Kimi Code / zcode / dsh）调用边界**。  
> **变更铁律**：任何下游车道修改字段名、类型、退出码或桥接命令前，必须先更新本文档并同步评审；面向宿主的提炼视图 [SKILL_SPEC.md](./SKILL_SPEC.md) §3/§4 必须在同一 PR 内同改。  
> **v1.1 → v1.2 变更清单**：① 删除 `audit --no-llm`（`audit` 恒为纯确定性）；② 退出码 `13` 改为**保留未用**；③ `remap` 预览模式改为**必填 `--signal`**，`--request` 降为可选原话记录（新增 `plan.request_text`，不参与 `plan_id`），`--target-pin auto` 仅由工具挑选；④ 定义 `plan.candidate_pins[]` 元素结构（同 `alternatives[]`）；⑤ 新增 `pincontract --help` 作为唯一非 JSON 输出例外；⑥ §5.2 原子脚本名对齐 Phase 0 实测、§8 回填；⑦ §7 由「AI 编排层 Tool Calling」改为「宿主调用边界」；⑧ **按 [PR #5](https://github.com/foxxo1001/PinContract/pull/5) 约束库数据对账**：§4 与 §4.3 规则 5 的 Octal PSRAM 占用脚由「GPIO35~37」回填为 **GPIO33~GPIO37**（datasheet 实际占用，为原范围的超集）；⑨ §4.3 `rules[].scope_target` 枚举补入 `audit_topology`（规则 10/11 已在用，Schema 已收录）；⑩ §4.2 补 `extends` 对 `rules` / `default_locked_pins` / `power_ground_nets.protected_patterns` 的合并语义，并注明 `replace_dedicated_functions` 为**预留键、当前 Schema 不接受**；⑪ §2.1 约定规则 3 `ESP32S3_PIN_UNAVAILABLE` 使用独立 `category = "PIN_UNAVAILABLE"`（T1.4 落地；v1.2 初版曾暂落 `LOCKED_PIN_VIOLATION`，现已拆分并与 Schema `const` 同步）；⑫ **（PR #6 审查 C1）** §2.5 为 `init` **新建**模式写清写入契约：它是唯一不经 `--apply --confirm` 的写入，无既有基线可快照（`snapshot: null`），改为临时文件 + 同目录原子 rename，失败清理后 `Exit 1`（`cleanup_verified`）、残留 `Exit 7`（`EXTRA_RESIDUAL_FILE`），不走 `Exit 6`；⑬ **（C2）** §2.5 零写入断言按 `file_hashes_after` 声明类型分两式：Raw 型（`audit`/`guardrail`）比全部 6 字段，Post 型（`sync`/`remap`/`init`）比共有 5 个度量字段并另查 `integrity_anomalies`，不得要求整体相等；⑭ **（W1）** `pincontract --help` 的"唯一非 JSON 例外"限定为默认/JSON 调用（显式 `--format markdown` 另当别论）。

---

## 1. 全局 CLI 契约（`pincontract`）

### 1.1 全局约定与受保护路径规则
- **入口命令**：`pincontract <subcommand> [options]`
- **输出流分离**：
  - `stdout`：在 `--format json`（默认）模式下，**有且仅输出 1 个合法 UTF-8 JSON 对象**，禁止混入调试日志或进度条。
  - `stderr`：存放人类可读进度日志、警告与调试信息（受 `--verbose` / `--quiet` 控制）。
- **路径编码与解析基准**：
  - CLI 命令行参数传入的相对路径（如 `--contract`、`--eprj3`、`--output`）以**当前工作目录（CWD）**为解析基准；
  - `pin_contract.yaml` 内部记录的所有相对路径以**该 `pin_contract.yaml` 所在目录**为解析基准（详见 §3.1.1）；
  - JSON 输出与传给 `lceda-pro` 的路径均规范为 POSIX 正斜杠（`/`），避免 Windows 反斜杠在 Shell 与 JSON 中转义损坏。
- **受保护制品路径集合（Protected Artifact Paths）**：
  - `.eprj3` 入口文件及其所在整个工程目录树（`eprj3_project_dir = dirname(realpath(eprj3_path))`，解析 `realpath` 后做目录包含校验，防符号链接或 `..` 路径穿越）；
  - **实际解析并使用到的网表 `.enet` 文件路径**（即 `--netlist`、或 `baseline.netlist_path`、或按 §3.1.1 发现的实际 `.enet` 的 `realpath`，无论其位于 `eprj3_project_dir` 内部还是工程树外部如 `exports/current.enet`）；
  - `firmware_pin_header` 及 `firmware_project_dir` 目录树；
  - `pin_contract.yaml` 基线文件路径；
  - `--constraints-dir`（默认 `configs/mcu/`）及 `configs/` 下配置文件。
- **路径校验规则**。候选与上述集合的每个条目均按 `realpath` 解析（待创建路径先解析已存在的祖先），再按文件系统规则逐路径分量比较。候选与任一条目重合或落入受保护目录树即视为重叠。候选为目录时，包含任一受保护条目也视为重叠。
- **全局参数**（`audit` / `sync` / `remap` / `guardrail` 共享；`init` 专属规则见 §2.5）。另：除**显式** `--format markdown`（`stdout` 为 Markdown 报告）外，任何调用的 `stdout` 都恰好是 1 个 JSON；在此默认/JSON 调用下，`pincontract --help` 是**唯一非 JSON 输出例外**（用法走 `stdout`、退出码 `0`、不触碰任何制品），供宿主做环境自检（v1.2 新增）：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--contract <path>` | `string` | 否 | `./pin_contract.yaml` | 上次确认同步基线文件路径 |
| `--constraints-dir <path>` | `string` | 否 | `./configs/mcu` | 芯片约束库 YAML 目录 |
| `--lceda-bin <path>` | `string` | 否 | `$env:LCEDA_PRO_BIN` 或 `PATH` 中 `lceda-pro` | 覆盖 `lceda-pro` 可执行文件路径（禁止硬编码） |
| `--format <value>` | `enum` | 否 | `json` | 输出格式：`json` \| `markdown` |
| `--output <path>` | `string` | 否 | `null` | **仅限 `audit`/`sync`/`remap`/`guardrail` 导出渲染报告**。落盘前按 §1.1 的完整受保护制品路径集合校验。若重叠，立即拒绝执行且零写入，返回 `Exit 10`（`error.code = "PROTECTED_OUTPUT_PATH"`）。独立报告落盘不计入 `writes_performed` |
| `--verbose` | `boolean` | 否 | `false` | 输出详细诊断日志到 `stderr` |
| `--quiet` | `boolean` | 否 | `false` | 抑制非错误 `stderr` 日志 |

### 1.2 统一退出码表（Exit Codes）

所有自动化测试、验收脚本与 CI 门禁**必须**依据下表判定结果：

| 退出码 | 常量名 | 含义 | 允许的受保护制品写入条件 |
| :---: | :--- | :--- | :--- |
| `0` | `OK` | 执行成功（`audit` 无超阈值告警；`sync`/`remap` Dry-Run 产出计划或确认写入并全量验签通过；`guardrail` 判定 `ALLOW`；`init` 成功写出初始基线） | 仅以下两类显式操作允许 `writes_performed: true`：<br>1) `sync` / `remap` 传入 `--apply --confirm` 且全部校验通过；<br>2) `init` 写出目标 `pin_contract.yaml`（新建或 `--force --confirm` 覆写，绝不触碰 `.eprj3` 与固件）。其余场景恒为 `false` |
| `1` | `INTERNAL_ERROR` | 未捕获内部异常；亦用于 `init` **新建**写盘失败但临时文件已清理、目标仍不存在的情形（`error.details.cleanup_verified == true`，见 §2.5） | `false`（事务内的异常须先回滚，回滚失败返回 `Exit 7`；`init` 新建失败须先清理，清理失败返回 `Exit 7`） |
| `2` | `AUDIT_FINDINGS_P0` | `audit` 检出至少 1 条达到 `--fail-on` 阈值的告警（默认 `P0`） | `false`（强制零写入） |
| `3` | `CONFLICT_REQUIRES_RESOLUTION` | 检出三方双边异值冲突（`CONFLICT_DIVERGED`），已阻断自动覆盖等待裁决 | `false`（强制零写入） |
| `4` | `GUARDRAIL_BLOCKED` | 命中确定性护栏（锁定脚、电源/地、芯片物理非法约束等），已硬拦截 | `false`（强制零写入） |
| `5` | `NEEDS_CLARIFICATION` | 目标引脚已占用、需人工确认或需求欠约束，停止写入并主动追问 | `false`（强制零写入） |
| `6` | `APPLY_FAILED_ROLLED_BACK` | 写入或写后校验（CLI / ERC / PCB / 编译）失败，已销毁 EDA 会话、完成 100% 原子回滚并经逐文件原始字节 SHA-256 验签通过 | `false`（受保护磁盘状态与写前 100% 一致） |
| `7` | `ROLLBACK_FAILED_CRITICAL` | 写入失败且原子回滚验签失败、存在多余残留文件或无法确认 EDA 会话已销毁（最高危异常，需人工按快照恢复；含 `init` 新建失败后临时文件/半成品目标残留——`integrity_anomalies` 记 `EXTRA_RESIDUAL_FILE`，`snapshot` 为 `null`，需人工清理） | 可能处于部分修改/脏状态（`writes_performed: true`） |
| `8` | `DELEGATED_PLAN_FAILED_AFTER_COMMIT` | `sync --apply --confirm` 已提交，至少一项委托计划未能生成或落盘 | `true`（固件补丁与基线已按批次提交，见 §2.2） |
| `10` | `INVALID_INPUT_OR_SCHEMA` | CLI 参数错误、未知子命令、路径冲突（如 `PROTECTED_OUTPUT_PATH`）、目标已存在未授权覆盖、计划输入过期、缺失/歧义文件或 YAML/JSON Schema 校验失败 | `false`（强制零写入） |
| `11` | `EDA_BRIDGE_UNAVAILABLE` | `lceda-pro` 缺失、版本 `< 4.1.126`、桥接服务不可达或会话无法打开 | `false`（强制零写入） |
| `12` | `TOOLCHAIN_UNAVAILABLE` | 固件编译/语法验证工具链不可用（且未显式指定可用替代模式） | `false`（强制零写入） |
| `13` | `LLM_PROVIDER_ERROR` | **保留未用**。v1.1 为「大模型 API 未配置、调用失败、超时或结构化输出校验失败」；v1.2 起 PinContract 不自调任何模型（推理归宿主助手），任何子命令均不再返回 `13`，仅为兼容旧测试保留码位 | — |

### 1.3 统一 stdout JSON 顶层包络（Response Envelope）与按退出码合法组合

每个子命令（含未知子命令解析失败）在 `--format json` 下的 `stdout` 顶层结构固定如下：

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `schema_version` | `string` | 是 | 固定 `"1.0"` |
| `command` | `enum` | 是 | `"audit"` \| `"sync"` \| `"remap"` \| `"guardrail"` \| `"init"` \| `"unknown"`（未知子命令或顶层参数解析失败时为 `"unknown"`；默认/JSON 调用下 `pincontract --help` 为唯一不输出 JSON 的例外，显式 `--format markdown` 时 `stdout` 为 Markdown，见 §1.1） |
| `status` | `enum` | 是 | `"ok"` \| `"findings"` \| `"dry_run"` \| `"applied"` \| `"blocked"` \| `"conflict"` \| `"needs_clarification"` \| `"rolled_back"` \| `"error"` |
| `exit_code` | `integer` | 是 | 与进程实际退出码完全一致 |
| `timestamp` | `string` | 是 | ISO-8601 带时区时间戳，如 `"2026-12-07T13:30:00+08:00"` |
| `duration_ms` | `integer` | 是 | 端到端墙钟耗时（毫秒，非负整数） |
| `writes_performed` | `boolean` | 是 | 受保护制品（`.eprj3`、固件、`pin_contract.yaml`）是否发生最终持久化修改 |
| `report_exported_to` | `string \| null` | 否 | 仅当通过 `--output` 成功导出独立报告时填写目标 POSIX 路径，否则为 `null` |
| `data` | `object` | 是 | 负载对象：按下方退出码组合表，业务正常/业务阻断态遵守子命令完整 Schema；前置/环境/内部错误态（`Exit 10/11/12/13/1`）允许为最小错误上下文对象，**不要求**填充尚未加载到的必填业务字段（如 `baseline_ref`、`file_hashes`） |
| `error` | `object \| null` | 是 | `status` 为 `ok`/`findings`/`dry_run`/`applied` 时为 `null`；其余状态必须为 `{ "code": string, "message": string, "details": object }` |

#### 按退出码的 `(status, writes_performed, data, error)` 合法组合矩阵

| 退出码 | 允许的 `status` | `writes_performed` | `data` 契约要求 | `error` 要求 |
| :---: | :--- | :---: | :--- | :--- |
| `0` | `"ok"` / `"dry_run"` / `"applied"` | 受保护制品已持久化修改的 Apply/`init`=`true`，其余为 `false` | 完整子命令 Schema | `null` |
| `2` | `"findings"` | `false` | 完整 `audit` Schema | `null` |
| `3` | `"conflict"` | `false` | 完整 `sync`/`remap` Schema（`conflicts` 非空） | 非 `null`（`code: "THREE_WAY_CONFLICT"`） |
| `4` | `"blocked"` | `false` | 完整子命令 Schema（含 `blocked_by`/`changes`） | 非 `null`（`code: "GUARDRAIL_BLOCKED"`） |
| `5` | `"needs_clarification"` | `false` | 完整子命令 Schema（`clarification_questions` 非空） | 非 `null`（`code: "NEEDS_CLARIFICATION"`） |
| `6` | `"rolled_back"` | `false` | 完整 `sync`/`remap`/`init` Schema（`snapshot.rollback_verified == true`；`file_hashes_after` 的 4 项哈希字段及 `eprj3_file_count` 与 `file_hashes_before` 逐项相等，且 `file_hashes_after.integrity_anomalies == []`，见 §2.5） | 非 `null`（写明触发回滚的根因 `code`） |
| `7` | `"error"` | `true`（磁盘可能已脏） | 完整回滚诊断 Schema（含 `snapshot` 与 `PostFileHashes` 实测哈希及 `integrity_anomalies`，见 §2.5；`init` 新建模式下 `snapshot` 为 `null`，以 `integrity_anomalies` 的 `EXTRA_RESIDUAL_FILE` 为准） | 非 `null`（`code: "ROLLBACK_FAILED_CRITICAL"`） |
| `8` | `"error"` | `true` | 仅 `sync`，返回完整 `data`（`mode: "apply"`、`snapshot.status: "COMMITTED"`、`delegated_plan_failures` 非空，见 §2.2） | 非 `null`（`code: "DELEGATED_PLAN_FAILED_AFTER_COMMIT"`，`details.contract_path` 为已提交基线的绝对 POSIX 路径） |
| `10` / `11` / `12` / `13`（保留未用） / `1` | `"error"` | `false`（`Exit 1` 若在事务内须先回滚） | **最小错误上下文对象**（如 `{ "missing_path": "..." }`、`{ "raw_subcommand": "..." }` 或 `{}`），不强制子命令完整业务字段 | 非 `null`（明确具体 `code` 与 `details`） |

#### 缺失输入与未知子命令 JSON 输出示例

**示例 A：`pincontract audit` 缺失基线文件（`Exit 10`）**
```json
{
  "schema_version": "1.0",
  "command": "audit",
  "status": "error",
  "exit_code": 10,
  "timestamp": "2026-12-07T14:00:00+08:00",
  "duration_ms": 4,
  "writes_performed": false,
  "data": {
    "missing_path": "./pin_contract.yaml"
  },
  "error": {
    "code": "CONTRACT_NOT_FOUND",
    "message": "未找到基线文件 ./pin_contract.yaml，请检查 --contract 路径或先运行 pincontract init。",
    "details": {
      "resolved_path": "D:/work/pin_contract.yaml"
    }
  }
}
```

**示例 B：未知子命令 `pincontract foo`（`Exit 10`）**
```json
{
  "schema_version": "1.0",
  "command": "unknown",
  "status": "error",
  "exit_code": 10,
  "timestamp": "2026-12-07T14:00:01+08:00",
  "duration_ms": 2,
  "writes_performed": false,
  "data": {
    "raw_subcommand": "foo",
    "valid_subcommands": ["audit", "sync", "remap", "guardrail", "init"]
  },
  "error": {
    "code": "UNKNOWN_SUBCOMMAND",
    "message": "未知子命令 'foo'，支持: audit, sync, remap, guardrail, init。",
    "details": {}
  }
}
```

---

## 2. 子命令参数、退出码与 `data` Schema

### 2.1 `pincontract audit`（跨层语义审计，纯只读）

**用途**：联合解析 `.eprj3`/`.enet`、ESP-IDF `board_pins.h`、`pin_contract.yaml` 基线与 ESP32-S3 约束库，输出三方状态与分级告警。

**专属参数**：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--eprj3 <path>` | `string` | 否 | 取 `baseline.eprj3_path` | 覆盖 `.eprj3` 入口文件路径（相对 CWD，拒收裸目录） |
| `--netlist <path>` | `string` | 否 | 取 `baseline.netlist_path` 或按 §3.1.1 自动发现 | 指定 `.enet` 网表路径（相对 CWD） |
| `--firmware-header <path>` | `string` | 否 | 取 `baseline.firmware_pin_header` | 覆盖 `board_pins.h` 路径（相对 CWD） |
| `--profile <string>` | `string` | 否 | 取 `baseline.mcu.profile` | 覆盖芯片约束 profile |
| `--export-netlist` | `boolean` | 否 | `false` | 是否先通过 `lceda-pro` 在工程临时副本中导出最新 `.enet`（严禁写回原工程目录） |
| `--fail-on <level>` | `enum` | 否 | `P0` | 触发退出码 `2` 的最低告警等级：`P0` \| `P1` \| `P2` \| `none` |

**无模型参数**：v1.2 起 `audit` **恒为纯确定性**（v1.1 的 `--no-llm` 已删除）；PinContract 不调用任何模型，自然语言解释由宿主助手基于 `stdout` JSON 生成。

**可能退出码**：`0`、`2`、`10`、`11`（仅 `--export-netlist` 时）、`1`。  
**写入约束**：`writes_performed` 恒为 `false`。

**`data` 字段级 Schema**（仅 `Exit 0` / `Exit 2` 适用；错误退出码见 §1.3 组合矩阵）：

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `baseline_ref` | `object` | 是 | `{ "version": string, "confirmed_at": string, "mcu_designator": string, "mcu_profile": string }` |
| `summary` | `object` | 是 | `{ "total_signals": int, "aligned": int, "hw_only_changed": int, "fw_only_changed": int, "both_converged": int, "conflict_diverged": int, "orphan_hw": int, "orphan_fw": int, "p0_count": int, "p1_count": int, "p2_count": int }` |
| `signal_states` | `array<SignalState>` | 是 | 每个信号的三方比对结果 |
| `signal_states[].signal_id` | `string` | 是 | 信号唯一 ID（孤立引脚用 `"orphan:hw:<net>"` 或 `"orphan:fw:<macro>"`） |
| `signal_states[].state` | `enum` | 是 | `"ALIGNED"` \| `"HW_ONLY_CHANGED"` \| `"FW_ONLY_CHANGED"` \| `"BOTH_CONVERGED"` \| `"CONFLICT_DIVERGED"` \| `"ORPHAN_HW"` \| `"ORPHAN_FW"` |
| `signal_states[].base_pin` | `string \| null` | 是 | 基线引脚（如 `"GPIO45"`；孤立信号为 `null`） |
| `signal_states[].hw_pin` | `string \| null` | 是 | 当前硬件网表引脚（`ORPHAN_FW` 时为 `null`） |
| `signal_states[].fw_pin` | `string \| null` | 是 | 当前固件宏对应引脚（`ORPHAN_HW` 时为 `null`） |
| `signal_states[].hw_net` | `string \| null` | 是 | 当前硬件网络名 |
| `signal_states[].fw_macro` | `string \| null` | 是 | 固件宏名 |
| `findings` | `array<Finding>` | 是 | 全部检出的确定性问题列表（健康基线应无 `P0`） |
| `findings[].finding_id` | `string` | 是 | 确定性 ID，如 `"FND-001"` |
| `findings[].severity` | `enum` | 是 | `"P0"` \| `"P1"` \| `"P2"` |
| `findings[].category` | `enum` | 是 | `"SYNC_DRIFT"` \| `"THREE_WAY_CONFLICT"` \| `"STRAPPING_PIN"` \| `"FLASH_PSRAM_RESERVED"` \| `"USB_JTAG_CONFLICT"` \| `"ADC2_WIFI_CONFLICT"` \| `"INPUT_ONLY_OUTPUT"` \| `"BUS_TOPOLOGY"` \| `"LOCKED_PIN_VIOLATION"` \| `"PIN_UNAVAILABLE"` \| `"POWER_NET_VIOLATION"` \| `"ORPHAN_SIGNAL"`。注：规则 3 `ESP32S3_PIN_UNAVAILABLE`（引脚不存在 / 模组未引出）自 T1.4 起输出独立类别 `PIN_UNAVAILABLE`（与 `configs/schemas/mcu_constraints.schema.json` 的 `const` 一致）；`LOCKED_PIN_VIOLATION` 仅由规则 1 `ESP32S3_LOCKED_PIN` 使用，消费方仍以 `rule_id` 区分 |
| `findings[].signal_id` | `string \| null` | 是 | 关联信号 ID |
| `findings[].rule_id` | `string` | 是 | 命中的约束库或状态机规则 ID（如 `"ESP32S3_STRAPPING_PIN"`） |
| `findings[].message` | `string` | 是 | 中文问题描述 |
| `findings[].hw_anchor` | `object \| null` | 是 | `{ "file": string, "mcu_pin": string \| null, "net": string \| null, "endpoints": string[] }` |
| `findings[].fw_anchor` | `object \| null` | 是 | `{ "file": string, "macro": string \| null, "line": int \| null, "value": int \| null }` |
| `findings[].datasheet_ref` | `string \| null` | 否 | 芯片手册章节或规则来源依据 |
| `findings[].recommendation` | `string` | 是 | 修复建议 |
| `file_hashes_before` | `RawIntegrityDigest` | 是 | CLI 入口采集的受保护制品**原始字节**哈希与文件数摘要（不做 LF 归一化，见 §2.5 & §3.2） |
| `file_hashes_after` | `RawIntegrityDigest` | 是 | CLI 出口采集的受保护制品**原始字节**哈希与文件数摘要（须与 `before` 逐项相等；外部验收脚本亦须在进程外独立二次采集比对） |

---

### 2.2 `pincontract sync`（硬件单边变更同步固件 & 双边冲突裁决）

**用途**：检测硬件单边换脚变更，校验新引脚安全性，生成最小侵入 `board_pins.h` Unified Diff；默认 Dry-Run，确认后应用补丁、编译校验并更新 `pin_contract.yaml`；双边异值冲突时硬阻断。若用户对冲突选择硬件改板方向（`use_fw_remap` / `set_pin:GPIOx`），**不直接改板**，而是生成并持久化标准 `plan_id` 委托至 `pincontract remap --apply --confirm --plan-id <id>` 统一确认入口。

**专属参数**：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--apply` | `boolean` | 否 | `false` | 请求执行固件与基线落盘修改（不传则强制 Dry-Run） |
| `--confirm` | `boolean` | 否 | `false` | 显式确认标记；非交互模式写入必须同时传 `--apply --confirm` |
| `--resolve <spec>` | `string[]` | 否 | `[]` | 可重复传参，用于裁决 `CONFLICT_DIVERGED`：`<signal_id>=<use_hw\|use_fw_remap\|set_pin:GPIOx\|abort>`。其中 `use_fw_remap` / `set_pin:GPIOx` 不在此命令直接改 `.eprj3`，而是委托至 `pincontract remap --apply --confirm --plan-id <id>`（生成时机见下方「委托计划防过期规则」） |
| `--verify-mode <mode>` | `enum` | 否 | `auto` | 编译校验模式：`auto`（优先 `idf_build`，无 `idf.py` 时返回 Exit 12 除非显式传 `syntax_only`）\| `idf_build` \| `syntax_only` |
| `--verify-cmd <cmd>` | `string` | 否 | `null` | 自定义固件编译校验命令（覆盖默认命令） |
| `--export-netlist` | `boolean` | 否 | `false` | 同步前是否经 `lceda-pro` 在副本中刷新 `.enet` |

**可能退出码**包括 `0`、`3`（双边冲突未裁决）、`4`（新脚命中 P0 硬拦截）、`5`（新脚触发 `CLARIFY` 需人工确认）、`6`（编译或写入失败且已 100% 回滚）、`7`（回滚失败）、`8`（已提交，委托计划生成或落盘失败）、`10`、`11`、`12`、`1`。

**多信号混合阻断退出码优先级**（任一阻断命中即**整批零写入**，同时在 `data` 中完整返回全部信号状态供一次排障）：
1. 前置输入/Schema/环境错误 → `Exit 10` / `11` / `12`（最高优先，直接退出）
2. 存在任一待同步信号 `safety_check.decision == "BLOCK"` → **`Exit 4`（`status: "blocked"`）**
3. 无 `BLOCK`，但存在任一未裁决 `CONFLICT_DIVERGED` → **`Exit 3`（`status: "conflict"`）**
4. 无 `BLOCK` 且无未裁决冲突，但存在任一待同步信号 `safety_check.decision == "CLARIFY"` → **`Exit 5`（`status: "needs_clarification"`）**
5. 全部可执行项合法 → Dry-Run 成功时返回 `Exit 0`（`status: "dry_run"`，受保护制品零写入）。`--apply --confirm` 执行事务写盘与编译验证，事务失败按回滚结果返回 `Exit 6/7`。事务提交及后续委托计划均成功时返回 `Exit 0`（`status: "applied"`），提交后的委托计划失败返回 `Exit 8`。

**混合批次委托计划防过期规则（同命令同时含固件同步与反向裁决）**：
- **`--apply --confirm` 模式**在有委托计划时先按 §5.4 预检计划缓存，再执行并提交同批次全部合法 `PATCH_FW` / `FAST_FORWARD_BASELINE` 变更（写固件补丁 → 隔离编译校验 → 更新 `pin_contract.yaml` → 采集写后摘要 → 事务 `COMMITTED`）。提交成功后重新采集当前受保护制品的原始字节哈希（`input_hashes`），调用 `tool_plan_remap` 为 `use_fw_remap` / `set_pin:GPIOx` 信号生成委托计划，逐项原子落盘至独立缓存（§5.4）。事务失败走 `Exit 6/7`，此时 `delegated_plans = []`。
- **Dry-Run 模式（未传 `--apply`）**：若本批次**不存在**待写盘的 `PATCH_FW` / `FAST_FORWARD_BASELINE` 变更（仅处理反向裁决），直接基于当前磁盘哈希生成并持久化 `delegated_plans[]`；若本批次**同时存在**待写盘的固件/基线变更，Dry-Run 阶段仅在 `changes[]` 标记 `action = "DELEGATE_REMAP"` 且 `delegated_plans = []`（避免产出会被随后的 `sync --apply` 立即作废的过期计划），待用户执行 `sync --apply --confirm` 提交其余变更后自动产出基于最新状态的最终 `plan_id`。

**提交后委托计划失败（`Exit 8`）**

- `writes_performed: true`。`data.snapshot.status` 保持 `"COMMITTED"`，`rolled_back` 为 `false`，`rollback_verified` 为 `null`。`data.baseline_updated: true` 表示该基线已落盘，`data.patches[]` 仅列出已落盘的固件补丁（仅快进基线时为 `[]`），`data.file_hashes_after` 使用提交时采集的写后摘要。计划阶段不触发回滚，`Exit 6/7` 仅用于事务内失败。
- 单项生成或落盘失败时继续处理其余计划。`data.delegated_plans[]` 保留本次已完整落盘的计划，`data.delegated_plan_failures[]` 逐信号报告失败。若共用的 `input_hashes` 采集失败，每个待委托信号各记一条失败。无已提交事务的缓存 I/O 异常返回 `Exit 1`。
- 修复失败原因后，以相同的基线、网表和约束输入重新运行 `pincontract sync --contract <path> --resolve <signal_id>=<原裁决>` 的 Dry-Run。省略 `--apply` 和 `--confirm`，为仍处于 `CONFLICT_DIVERGED` 的信号传入原裁决（包括已成功生成计划但尚未执行的信号），跳过已对齐信号。无新增待同步变更时，命令会从当前已提交状态生成计划并返回新的 `delegated_plans[]`。随后可用其中的 `plan_id` 确认执行 `remap`，输入与原预览相同时计划 ID 保持一致。

**`data` 字段级 Schema**：

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `mode` | `enum` | 是 | `"dry_run"` \| `"apply"` |
| `changes` | `array<SyncChange>` | 是 | 每个非对齐信号的处置清单 |
| `changes[].signal_id` | `string` | 是 | 信号 ID（孤立信号用 `"orphan:hw:<net>"` / `"orphan:fw:<macro>"`） |
| `changes[].state` | `enum` | 是 | 三方状态机枚举（含 `ORPHAN_HW` / `ORPHAN_FW`） |
| `changes[].base_pin` | `string \| null` | 是 | 基线引脚（孤立信号为 `null`） |
| `changes[].hw_pin` | `string \| null` | 是 | 当前硬件引脚（`ORPHAN_FW` 为 `null`） |
| `changes[].fw_pin` | `string \| null` | 是 | 当前固件引脚（`ORPHAN_HW` 为 `null`） |
| `changes[].action` | `enum` | 是 | `"PATCH_FW"` \| `"FAST_FORWARD_BASELINE"` \| `"BLOCK_CONFLICT"` \| `"REPORT_FW_DRIFT_ONLY"` \| `"SKIP_ORPHAN_HW"` \| `"SKIP_ORPHAN_FW"` \| `"DELEGATE_REMAP"` \| `"ABORTED"` |
| `changes[].safety_check` | `object` | 是 | `{ "passed": boolean, "decision": "ALLOW"\|"BLOCK"\|"CLARIFY", "findings": Finding[] }`。<br>• `ORPHAN_HW`：仍对 `hw_pin` 执行芯片约束检查，记录 `ORPHAN_SIGNAL` 及可能芯片告警，因 `action = "SKIP_ORPHAN_HW"` 不触发写入；<br>• `ORPHAN_FW`：无物理引脚可校验，记 `passed: true, decision: "ALLOW", findings: [ORPHAN_SIGNAL]`，`action = "SKIP_ORPHAN_FW"` |
| `conflicts` | `array<ConflictRecord>` | 是 | 双边冲突三方对照表（无冲突时为 `[]`） |
| `conflicts[].signal_id` | `string` | 是 | 冲突信号 ID |
| `conflicts[].base` | `object` | 是 | `{ "mcu_pin": string, "fw_value": int }` |
| `conflicts[].hw` | `object` | 是 | `{ "mcu_pin": string, "net": string, "endpoints": string[] }` |
| `conflicts[].fw` | `object` | 是 | `{ "file": string, "macro": string, "line": int, "value": int }` |
| `conflicts[].allowed_resolutions` | `string[]` | 是 | `["use_hw", "use_fw_remap", "set_pin:GPIOx", "abort"]` |
| `clarification_questions` | `array<ClarificationQuestion>` | 是 | 触发 `Exit 5` 时非空，其余为 `[]` |
| `delegated_plans` | `array<object>` | 是 | 当 `--resolve` 选择 `use_fw_remap` / `set_pin:GPIOx` 且满足上方防过期规则时，返回已落盘至独立计划缓存目录（§5.4）的委托换脚计划：`[{ "signal_id": string, "plan_id": string, "plan_file": string, "next_command": string }]`（无委托或 Dry-Run 含待提交固件变更时为 `[]`） |
| `delegated_plan_failures` | `array<DelegatedPlanFailure>` | 仅 `Exit 8` | 非空，每个失败的委托信号一项，其余退出码省略 |
| `delegated_plan_failures[].signal_id` | `string` | 是 | 委托信号 ID |
| `delegated_plan_failures[].resolution` | `string` | 是 | 原裁决选项 `use_fw_remap` 或具体的 `set_pin:GPIOx` |
| `delegated_plan_failures[].stage` | `enum` | 是 | `"input_hashes"`（采集提交后哈希）\| `"generate"`（生成计划）\| `"persist"`（校验最终缓存路径或落盘） |
| `delegated_plan_failures[].code` | `string` | 是 | 具体失败码，缓存 I/O 失败为 `PLAN_CACHE_IO_ERROR`，缓存路径重叠为 `PROTECTED_CACHE_PATH` |
| `delegated_plan_failures[].message` | `string` | 是 | 具体诊断信息 |
| `patches` | `array<FilePatch>` | 是 | 拟应用/已应用的最小侵入补丁列表：`[{ "file": string, "unified_diff": string, "hunks_count": int }]` |
| `compile_verification` | `object \| null` | 是 | Dry-Run/阻断时为 `null`；Apply 时为 `{ "executed": boolean, "mode": "idf_build"\|"syntax_only", "command": string, "exit_code": int, "passed": boolean, "log_excerpt": string }` |
| `snapshot` | `SnapshotStatus \| null` | 是 | Dry-Run/阻断时为 `null`；Apply 时含快照与回滚验签状态（见 §2.5） |
| `baseline_updated` | `boolean` | 是 | `pin_contract.yaml` 是否已推进 |
| `file_hashes_before` | `RawIntegrityDigest` | 是 | 执行前受保护制品原始字节哈希 |
| `file_hashes_after` | `PostFileHashes` | 是 | 执行后受保护制品原始字节哈希（详见 §2.5：Dry-Run/`Exit 3`/`4`/`5`/`6` 时仅比对 4 项哈希字段与 `eprj3_file_count` 逐项相等且 `integrity_anomalies == []`；`Exit 7` 如实上报实际哈希、缺失路径与不可读项；`Exit 8` 为提交时采集的写后摘要） |

`DelegatedPlanFailure` 示例

```json
{
  "signal_id": "status_led",
  "resolution": "set_pin:GPIO12",
  "stage": "persist",
  "code": "PLAN_CACHE_IO_ERROR",
  "message": "计划缓存磁盘空间不足"
}
```

---

### 2.3 `pincontract remap`（自然语言发起的经确认单信号反向换脚）

**用途**：限定单页原理图、单信号换脚。严格区分**预览模式（Dry-Run）**与**执行模式（Apply）**两组互斥参数，避免预览与写入意图漂移；`sync --resolve` 产生的反向换脚委托计划也复用同一执行入口。

**两种互斥调用模式、缓存落点与参数规则**：
1. **预览模式（默认，不传 `--apply`）**：
   - **必填 `--signal <signal_id>`**（v1.2：自然语言由宿主助手解析为结构化参数，工具不解析自然语言）；可选 `--request <text>`（仅记录用户原话，写入计划文件与 `data.plan.request_text`，**不参与 `plan_id`**）；可选 `--target-pin <GPIOx|auto>`（`auto` 时由**工具**从 `plan.candidate_pins`（`gpio_num` 升序）取首个合法且空闲的脚）；
   - **禁止**传入 `--plan-id`、`--plan-file` 或 `--confirm`（同时传入返回 `Exit 10` `INVALID_INPUT_OR_SCHEMA`）；
   - 若目标信号当前处于三方双边异值冲突（`CONFLICT_DIVERGED`），直接阻断并返回 `Exit 3`（`status: "conflict"`，`data.conflicts` 非空，`plan`/`plan_id`/`plan_file` 均为 `null`，零写入）；
   - 通过确定性 Guardrail 后，计算确定性 `plan_id`，按 §5.4 的 `resolve_plan_cache_dir()` 将计划持久化至 `<PLAN_CACHE_DIR>/<contract_bucket>/<plan_id>.json`。缓存与 §1.1 的受保护制品路径集合隔离，`writes_performed` 为 `false`。
2. **执行模式（传入 `--apply`）**：
   - 必须同时提供 `--apply --confirm --plan-id <id>`。可选 `--plan-file <path>` 覆盖查找路径。缺省时，使用与预览相同的 `resolve_plan_cache_dir()` 查找 `<PLAN_CACHE_DIR>/<contract_bucket>/<plan_id>.json`，`PINCONTRACT_PLAN_CACHE_DIR` 仅接受绝对路径（§5.4）；
   - **禁止**同时传入 `--request` / `--signal` / `--target-pin`（防止确认执行时篡改预览意图；混传返回 `Exit 10` `INVALID_INPUT_OR_SCHEMA`）；
   - 按 `plan_id` 加载计划 JSON 后执行 **3 步强制校验**：
     ① 重新按下方精确投影构造 `plan_canonical` 并校验 `computed_plan_id == --plan-id`（防计划文件被篡改，不匹配返 `Exit 10` `PLAN_TAMPERED`）；
     ② 重新计算当前工作区受保护制品原始字节哈希，校验 4 项摘要与计划中 `input_hashes` 100% 一致（若预览后文件已变更，返 `Exit 10` `STALE_PLAN_INPUT_CHANGED` 拒绝写入）；
     ③ 写前再跑一次确定性 Guardrail 二次硬拦截，随后创建原子快照并执行 EDA + 固件闭环。

**参数总表**：

| 参数 | 类型 | 适用模式 | 必填 | 默认值 | 说明 |
| :--- | :--- | :--- | :---: | :--- | :--- |
| `--signal <signal_id>` | `string` | 仅预览 | **是** | — | 结构化指定单个待换脚信号 ID（宿主已把自然语言解析为此） |
| `--request <text>` | `string` | 仅预览 | 否 | `null` | 用户原话，仅作记录（如「将 STATUS_LED 从 GPIO45 移到安全空闲脚」）：写入计划文件与 `data.plan.request_text`，不解析、不参与 `plan_id` |
| `--target-pin <pin>` | `string` | 仅预览 | 否 | `"auto"` | 目标引脚（如 `"GPIO12"`；`"auto"` 由**工具**从 `candidate_pins`（`gpio_num` 升序）取首个合法且空闲脚，宿主可据 `plan.candidate_pins` 与用户改选后重跑预览） |
| `--apply` | `boolean` | 仅执行 | 执行必填 | `false` | 切换到执行写回模式 |
| `--confirm` | `boolean` | 仅执行 | 执行必填 | `false` | 显式确认标记，必须与 `--apply --plan-id` 联用 |
| `--plan-id <id>` | `string` | 仅执行 | 执行必填 | `null` | 预览阶段（或 `sync --resolve`）产出的 16 位十六进制确定性计划 ID |
| `--plan-file <path>` | `string` | 仅执行 | 否 | `<PLAN_CACHE_DIR>/<contract_bucket>/<plan_id>.json` | 显式指定计划 JSON 路径，按 §5.4 校验与 §1.1 受保护制品路径集合的重叠情况 |
| `--headless` | `boolean` | 仅执行 | 否 | `false` | 透传给 `lceda-pro open --headless`。✅ Phase 0 已实测 `--headless true` 全链路可用（入库 8 个会话零可见窗口，见 [PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md) §0）；[SKILL_SPEC.md](./SKILL_SPEC.md) §2.7 的 W6 固定传入 |
| `--verify-mode <mode>` | `enum` | 仅执行 | 否 | `auto` | 固件编译校验模式：`auto` \| `idf_build` \| `syntax_only` |

**`plan_id` 确定性生成规范（精确字段投影与路径基准）**：
- **路径基准统一**：`plan.affected_hw.eprj3_path` 与 `plan.affected_fw.file` 均采用**相对 `contract_dir` 的规范化 POSIX 相对路径**（与 `pin_contract.yaml` §3.1.1 一致，确保同一工程在不同克隆路径/盘符下生成完全一致的 `plan_id`）。
- **精确投影结构 `plan_canonical`（有且仅包含以下键，严禁多塞或漏键）**：
  ```json
  {
    "schema_version": "1.0",
    "contract_version": "1.0",
    "mcu_profile": "esp32_s3_n16r8",
    "constraints_version": "1.0",
    "constraints_sha256": "<64-hex>",
    "input_hashes": {
      "contract_sha256": "<64-hex>",
      "eprj3_tree_sha256": "<64-hex>",
      "netlist_sha256": "<64-hex>",
      "firmware_header_sha256": "<64-hex>"
    },
    "signal_id": "status_led",
    "from_pin": "GPIO45",
    "to_pin": "GPIO12",
    "net": "LED_STAT",
    "bus": "GPIO",
    "role": "OUTPUT",
    "affected_hw": {
      "eprj3_path": "hardware/esp32s3-demo/esp32s3-demo.eprj3",
      "sheet": "Sheet1",
      "mcu_designator": "U1",
      "net": "LED_STAT",
      "endpoints": ["D1.A", "R8.1"]
    },
    "affected_fw": {
      "file": "firmware/main/board_pins.h",
      "macro": "PIN_STATUS_LED",
      "old_value": 45,
      "new_value": 12,
      "style": "integer"
    }
  }
  ```
- **投影与排除硬规则**：
  - `plan_canonical.input_hashes` 从 `plan.input_hashes`（类型为 `RawIntegrityDigest`）中**仅投影** `contract_sha256`、`eprj3_tree_sha256`、`netlist_sha256`、`firmware_header_sha256` 这 4 个摘要键，**显式剔除** `hash_mode` 与 `eprj3_file_count`（禁止直接将完整的 `RawIntegrityDigest` 对象序列化）；
  - `plan_canonical.affected_fw` 从 `plan.affected_fw` 中**仅投影** `file`、`macro`、`old_value`、`new_value`、`style`，**显式剔除** `unified_diff`；
  - **显式排除** `plan.rationale`、`plan.request_text`、`plan.candidate_pins`、`timestamp`、`duration_ms`；`affected_hw.endpoints` 按 UTF-8 字典序升序排列；`plan.candidate_pins` 展示顺序按 `gpio_num` 整数升序排列；
  - 序列化：`plan_canonical` 按 §3.2 规范 JSON（UTF-8、`sort_keys=true`、`separators=(",", ":")`、`ensure_ascii=false`）序列化后取 SHA-256，全长 64 位存入计划文件 `plan_sha256`，前 16 位小写十六进制作为 `plan_id`。

**可能退出码**：`0`、`3`、`4`、`5`、`6`、`7`、`10`、`11`、`12`、`1`（`13` 保留未用，v1.2 起不会出现）。

**`data` 字段级 Schema**：

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `mode` | `enum` | 是 | `"dry_run"` \| `"apply"` |
| `plan_id` | `string \| null` | 是 | 16 位十六进制确定性计划 ID；`Exit 3/4/5`（冲突/`BLOCK`/`CLARIFY`）时为 `null` |
| `plan_file` | `string \| null` | 是 | 持久化计划文件 POSIX 路径（位于受保护目录树外的 `<PLAN_CACHE_DIR>`）；`Exit 3/4/5` 时为 `null` |
| `conflicts` | `array<ConflictRecord>` | 是 | 双边冲突三方对照表，条目结构严格复用 §2.2 `ConflictRecord`（`{ signal_id, base, hw, fw, allowed_resolutions }`）。无冲突时为 `[]`；返回 `Exit 3`（`status: "conflict"`）时**必须非空** |
| `guardrail_result` | `GuardrailData` | 是 | 确定性护栏判定结果（结构同 §2.4） |
| `plan` | `object \| null` | 是 | `Exit 3/4/5` 时为 `null`；合法时包含：`signal_id`、`from_pin`、`to_pin`、`net`、`bus`、`role`、`rationale`（展示文案，不参与 `plan_id`）、`request_text`（`string \| null`，v1.2 新增：预览时 `--request` 的原话记录，不参与 `plan_id`）、`candidate_pins`（按 `gpio_num` 升序；元素结构同 §2.4 `alternatives[]`：`{ mcu_pin, gpio_num, reason, caveats[] }`，v1.2 定义）、`input_hashes`（`RawIntegrityDigest`，计算 `plan_id` 时按上方 4 键投影）、`affected_hw`（`{ eprj3_path (相对 contract_dir), sheet, mcu_designator, net, endpoints[] }`）、`affected_fw`（`{ file (相对 contract_dir), macro, old_value, new_value, style, unified_diff }`） |
| `eda_execution` | `object \| null` | 是 | Dry-Run 或拦截/冲突时为 `null`；Apply 时包含：`lceda_version`、`session_ids[]`、`steps[]`、`netlist_verification`（`old_pin_disconnected`, `new_pin_connected`, `other_endpoints_unchanged`, `unrelated_tracks_unchanged`, `diff_summary`）、`erc_check`（`reopened`, `passed`, `new_unexpected_errors[]`, `raw_report_path`）、`pcb_check`（`reopened`, `passed`, `new_unexpected_drc[]`, `expected_unrouted_ratsnest: [{ net, from, to, label: "待布线（Expected Unrouted）" }]`, `raw_report_path`） |
| `fw_verification` | `object \| null` | 是 | `{ "patched": boolean, "mode": "idf_build"\|"syntax_only", "command": string, "exit_code": int, "passed": boolean, "log_excerpt": string }` |
| `snapshot` | `SnapshotStatus \| null` | 是 | 快照与回滚验签状态（见 §2.5） |
| `baseline_updated` | `boolean` | 是 | `pin_contract.yaml` 是否已更新 |
| `file_hashes_before` | `RawIntegrityDigest` | 是 | 写前受保护制品原始字节哈希 |
| `file_hashes_after` | `PostFileHashes` | 是 | 写后受保护制品原始字节哈希（Dry-Run/`Exit 3`/`4`/`5`/`6` 仅比对 4 项哈希字段与 `eprj3_file_count` 相等且 `integrity_anomalies == []`；`Exit 7` 如实上报实际哈希与异常明细） |

#### `pincontract remap` 双边冲突阻断示例（`Exit 3`）
```json
{
  "schema_version": "1.0",
  "command": "remap",
  "status": "conflict",
  "exit_code": 3,
  "timestamp": "2026-12-07T14:20:00+08:00",
  "duration_ms": 18,
  "writes_performed": false,
  "data": {
    "mode": "dry_run",
    "plan_id": null,
    "plan_file": null,
    "conflicts": [
      {
        "signal_id": "oled_i2c_sda",
        "base": { "mcu_pin": "GPIO8", "fw_value": 8 },
        "hw": { "mcu_pin": "GPIO9", "net": "I2C0_SDA", "endpoints": ["J3.4", "R5.1"] },
        "fw": { "file": "firmware/main/board_pins.h", "macro": "PIN_OLED_I2C_SDA", "line": 14, "value": 10 },
        "allowed_resolutions": ["use_hw", "use_fw_remap", "set_pin:GPIOx", "abort"]
      }
    ],
    "guardrail_result": {
      "decision": "BLOCK",
      "evaluated_target": {
        "action": "remap",
        "signal_id": "oled_i2c_sda",
        "from_pin": "GPIO9",
        "to_pin": "GPIO12",
        "net": "I2C0_SDA",
        "bus": "I2C0",
        "role": "SDA"
      },
      "blocked_by": [
        {
          "rule_id": "THREE_WAY_CONFLICT",
          "severity": "P0",
          "category": "THREE_WAY_CONFLICT",
          "scope_target": "both",
          "source": "three_way_conflict",
          "message": "信号 oled_i2c_sda 存在双边异值冲突（Base=GPIO8, HW=GPIO9, FW=GPIO10），请先通过 sync --resolve 裁决。",
          "datasheet_ref": null
        }
      ],
      "alternatives": [],
      "clarification_questions": [],
      "file_hashes_before": {
        "hash_mode": "raw_bytes",
        "contract_sha256": "1111111111111111111111111111111111111111111111111111111111111111",
        "eprj3_tree_sha256": "2222222222222222222222222222222222222222222222222222222222222222",
        "eprj3_file_count": 18,
        "netlist_sha256": "3333333333333333333333333333333333333333333333333333333333333333",
        "firmware_header_sha256": "4444444444444444444444444444444444444444444444444444444444444444"
      },
      "file_hashes_after": {
        "hash_mode": "raw_bytes",
        "contract_sha256": "1111111111111111111111111111111111111111111111111111111111111111",
        "eprj3_tree_sha256": "2222222222222222222222222222222222222222222222222222222222222222",
        "eprj3_file_count": 18,
        "netlist_sha256": "3333333333333333333333333333333333333333333333333333333333333333",
        "firmware_header_sha256": "4444444444444444444444444444444444444444444444444444444444444444"
      }
    },
    "plan": null,
    "eda_execution": null,
    "fw_verification": null,
    "snapshot": null,
    "baseline_updated": false,
    "file_hashes_before": {
      "hash_mode": "raw_bytes",
      "contract_sha256": "1111111111111111111111111111111111111111111111111111111111111111",
      "eprj3_tree_sha256": "2222222222222222222222222222222222222222222222222222222222222222",
      "eprj3_file_count": 18,
      "netlist_sha256": "3333333333333333333333333333333333333333333333333333333333333333",
      "firmware_header_sha256": "4444444444444444444444444444444444444444444444444444444444444444"
    },
    "file_hashes_after": {
      "hash_mode": "raw_bytes",
      "contract_sha256": "1111111111111111111111111111111111111111111111111111111111111111",
      "eprj3_tree_sha256": "2222222222222222222222222222222222222222222222222222222222222222",
      "eprj3_file_count": 18,
      "netlist_sha256": "3333333333333333333333333333333333333333333333333333333333333333",
      "firmware_header_sha256": "4444444444444444444444444444444444444444444444444444444444444444",
      "integrity_anomalies": []
    }
  },
  "error": {
    "code": "THREE_WAY_CONFLICT",
    "message": "信号 oled_i2c_sda 存在双边异值冲突，已阻断自动换脚规划。",
    "details": {
      "signal_id": "oled_i2c_sda"
    }
  }
}
```

---

### 2.4 `pincontract guardrail`（确定性非法拦截与追问校验器，纯只读）

**用途**：独立暴露与 `sync`/`remap` 完全一致的确定性二次硬拦截内核，供脚本预检、自动化护栏单测与零写入验收直接调用。

**按 `--action` 区分的条件必填参数与派生/冲突规则**：

| `--action` | 条件必填参数 | 可选参数 | 拓扑派生顺序与冲突判定 |
| :--- | :--- | :--- | :--- |
| `remap`（默认） | 必填 `--signal <id>`（或同时传 `--from-pin` + `--net`）；`--to-pin` 可选（缺省或 `"auto"` 进入候选评估；若缺少决定唯一操作的关键信息则输出 `CLARIFY` Exit 5） | `--from-pin`、`--net`、`--bus`、`--role`、`--to-pin` | 1) 若传 `--signal`，从 `pin_contract.yaml` + 当前 `.enet` 派生真实的 `from_pin`、`net`、`bus`、`role`；<br>2) 若同时显式传入 `--from-pin` / `--net` / `--bus` / `--role` 且与派生结果不一致 → **立即返回 `Exit 10`（`error.code = "GUARDRAIL_INPUT_MISMATCH"`）**，防止伪造参数绕过护栏；<br>3) 对 `from_pin` / `net` 仅施加 `from_pin_and_net` 类保护规则（锁定脚/电源地），对 `to_pin` 施加全部目标脚规则（见 §4.3） |
| `sync` | 必填 `--signal <id>` | `--to-pin`（省略时直接从当前 `.enet` 派生最新 `hw_pin`）、`--role`、`--bus` | 与上述一致：若显式 `--to-pin`/`--role`/`--bus` 与当前 `.enet`/契约绑定冲突，返 `Exit 10`（`GUARDRAIL_INPUT_MISMATCH`）；对新 `hw_pin` 评估全部目标脚规则 |
| `check_pin` | 至少提供 `--to-pin <pin>` 或 `--net <net_name>`（用于独立探测单个引脚或网络是否可分配，不要求绑定已有 `--signal`） | `--role`（未传则按通用 `BIDIR` 保守评估）、`--bus` | 若同时提供 `--signal`，按上表做一致性校验；否则直接基于 `--constraints-dir` + 契约 `locked_pins`/`power_nets` 与当前网表占用表评估 |

**可能退出码**：`0`（`ALLOW`）、`4`（`BLOCK`）、`5`（`CLARIFY`）、`10`（参数缺失/冲突/Schema 错误）、`1`。  
**写入约束**：`writes_performed` 恒为 `false`。

**`data` 字段级 Schema（`GuardrailData`）**：

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `decision` | `enum` | 是 | `"ALLOW"` \| `"BLOCK"` \| `"CLARIFY"` |
| `evaluated_target` | `object` | 是 | `{ "action": string, "signal_id": string \| null, "from_pin": string \| null, "to_pin": string \| null, "net": string \| null, "bus": string \| null, "role": string \| null }` |
| `blocked_by` | `array<object>` | 是 | `ALLOW` 时为 `[]`；每项含 `{ "rule_id": string, "severity": "P0"\|"P1", "category": string, "scope_target": "from_pin_and_net"\|"target_pin_only"\|"both", "source": "pin_contract.locked_pins"\|"power_ground_net"\|"mcu_constraints"\|"three_way_conflict"\|"pin_occupied"\|"underspecified", "message": string, "datasheet_ref": string \| null }` |
| `alternatives` | `array<object>` | 是 | 按 `gpio_num` 升序排列的合法备选安全脚清单：`[{ "mcu_pin": string, "gpio_num": int, "reason": string, "caveats": string[] }]` |
| `clarification_questions` | `array<ClarificationQuestion>` | 是 | `CLARIFY` 时非空：`[{ "question_id": string, "prompt": string, "options": string[] }]` |
| `file_hashes_before` | `RawIntegrityDigest` | 是 | CLI 入口采集的受保护制品原始字节哈希 |
| `file_hashes_after` | `RawIntegrityDigest` | 是 | CLI 出口采集的受保护制品原始字节哈希（须与 `before` 逐项相等） |

---

### 2.5 辅助子命令 `pincontract init` 与复用对象定义

#### `pincontract init`（对应 PRD Story 1，基线初始化）
- **专属参数与落盘/覆盖规则**：
  - `--eprj3 <path>`（必填，必须指向 `.eprj3` 入口文件，与 §3.1/§3.1.1 保持一致；传入目录或不存在文件返回 `Exit 10` `INVALID_EPRJ3_ENTRY_PATH`）、`--netlist <path>`（可选，显式指定 `.enet` 路径）、`--firmware-header <path>`（必填）、`--mcu-designator <U1>`（默认 `U1`）、`--profile <string>`（必填，如 `esp32_s3_n16r8`）、`--output <path>`（默认 `./pin_contract.yaml`，**特指初始基线落盘路径，而非报告导出路径**；`init` 的 JSON/Markdown 结果仅输出到 `stdout`）、`--force`（默认 `false`）、`--confirm`（默认 `false`）。
  - **受保护路径拦截**。按 §1.1 的完整受保护制品路径集合校验 `--output`，其中目标基线自身是否可写按下方新建及覆盖规则判断。与集合中的其他条目重叠时立即拒绝且零写入，返回 `Exit 10`（`PROTECTED_OUTPUT_PATH`）。
  - **新建 vs 覆盖条件与退出码**：
    - 目标 `pin_contract.yaml` **不存在**（新建模式）：写出初始基线并返回 `Exit 0`（`status: "applied"`, `writes_performed: true`），绝不修改 `.eprj3` 与固件。**这是唯一不经 `--apply --confirm` 的写入**——没有既有基线可破坏，也没有"前状态"可快照（故 `snapshot: null`），因此以**临时文件 + 同目录原子 rename** 落盘（v1.2 明确，PR #6 审查 C1）：rename 成功才算写出；写盘失败则**删除临时文件、保证目标路径不存在**后返回 `Exit 1`（`writes_performed: false`，`file_hashes_after.contract_sha256` 仍为 `null`、`integrity_anomalies: []`，`error.details` 含 `cleanup_verified: true` 与 `target_path`）；若清理失败（临时文件或半成品目标残留）返回 `Exit 7`（`writes_performed: true`，`integrity_anomalies` 记 `EXTRA_RESIDUAL_FILE` 指向残留路径，`snapshot: null`，需人工清理）。新建模式不建快照、不返回 `Exit 6`。
    - 目标 `pin_contract.yaml` **已存在**且未同时传 `--force --confirm`：拒绝覆盖且零写入，返回 **`Exit 10`（`CONTRACT_ALREADY_EXISTS`）**。
    - 目标 `pin_contract.yaml` **已存在**且同时传 `--force --confirm`：先为旧 `pin_contract.yaml` 建快照再覆写；成功返回 `Exit 0`（`writes_performed: true`）；写盘失败则回滚旧基线并返回 `Exit 6`（回滚失败返 `Exit 7`）。
- **`data` 字段**：`contract_path`、`overwritten`（bool）、`signals_bound`（int）、`unmatched_hw_pins`（string[]）、`unmatched_fw_macros`（string[]）、`baseline_hashes`（语义基线哈希）、`snapshot`（`SnapshotStatus | null`，必填；新建模式恒为 `null`——含新建失败的 `Exit 1`/`Exit 7`，`--force --confirm` 覆写模式为 `SnapshotStatus`，用于 `Exit 6/7` 回滚报告）、`file_hashes_before`（`RawIntegrityDigest`）、`file_hashes_after`（`PostFileHashes`）。

#### 复用对象 `RawIntegrityDigest`（原始字节零写入/写前摘要）
```json
{
  "hash_mode": "raw_bytes",
  "contract_sha256": "64-hex-or-null-for-init-new",
  "eprj3_tree_sha256": "64-hex",
  "eprj3_file_count": 18,
  "netlist_sha256": "64-hex",
  "firmware_header_sha256": "64-hex"
}
```

- **零写入断言（Raw 型，v1.2 明确）**：`audit` / `guardrail` 的 `file_hashes_after` 也是本类型，须与 `file_hashes_before` 的**全部 6 个字段**（`hash_mode`、`contract_sha256`、`eprj3_tree_sha256`、`eprj3_file_count`、`netlist_sha256`、`firmware_header_sha256`）逐项相等；本类型**没有** `integrity_anomalies` 字段，消费方不得读取。

#### 复用对象 `PostFileHashes`（`sync` / `remap` / `init` 写后与回滚实测摘要）
- **与 `RawIntegrityDigest` 的比较口径**：由于 `PostFileHashes` 比 `RawIntegrityDigest` 多出 `integrity_anomalies` 字段，Dry-Run/`Exit 3`/`4`/`5`/`6` 的相等断言**仅比较两者共有的 5 个度量字段**（`contract_sha256`、`eprj3_tree_sha256`、`eprj3_file_count`、`netlist_sha256`、`firmware_header_sha256`）逐项相等，且 `hash_mode == "raw_bytes"` 与 `integrity_anomalies == []`。即零写入断言按 `file_hashes_after` 的**声明类型**分两式（v1.2 明确，PR #6 审查 C2）：Raw 型比全部 6 字段，Post 型比共有 5 个度量字段并另查 `integrity_anomalies`，**不得要求两个对象整体相等**（Post 型多一个字段，整体相等永远不成立）。唯一合法的"不等"是 `init` 新建成功（`contract_sha256` 由 `null` 变为新基线哈希），此时 `writes_performed: true`，不属零写入场景；
- **`Exit 7`（`ROLLBACK_FAILED_CRITICAL`）时**：取消上述相等要求，按磁盘现场如实填写实际重算哈希（目标缺失或不可读时对应哈希填 `null`），并在 `integrity_anomalies` 逐项上报：
```json
{
  "hash_mode": "raw_bytes",
  "contract_sha256": "actual-64-hex-or-null",
  "eprj3_tree_sha256": null,
  "eprj3_file_count": 17,
  "netlist_sha256": "actual-64-hex-or-null",
  "firmware_header_sha256": "actual-64-hex-or-null",
  "integrity_anomalies": [
    {
      "target": "eprj3",
      "path": "hardware/esp32s3-demo/sch/Sheet1.esch2",
      "state": "HASH_MISMATCH",
      "expected_sha256": "aaa...",
      "actual_sha256": "bbb...",
      "detail": "编辑器会话未释放导致快照被覆写"
    }
  ]
}
```
> `integrity_anomalies[].state` 枚举：`"HASH_MISMATCH"` \| `"MISSING"` \| `"UNREADABLE"` \| `"EXTRA_RESIDUAL_FILE"` \| `"SESSION_STILL_ACTIVE"`；`target` 取 `"contract"` \| `"eprj3"` \| `"netlist"` \| `"firmware_header"` 之一（与 4 项摘要键对应；`init` 新建失败后的临时文件 / 半成品目标残留记为 `target: "contract"` + `state: "EXTRA_RESIDUAL_FILE"`，`path` 为残留路径）。

#### 复用对象 `SnapshotStatus`
```json
{
  "snapshot_id": "20261207T053000Z_remap_a1b2c3d4",
  "snapshot_dir": ".pincontract_snapshots/20261207T053000Z_remap_a1b2c3d4",
  "created_at": "2026-12-07T13:30:00+08:00",
  "status": "COMMITTED",
  "session_destroyed_verified": true,
  "rolled_back": false,
  "rollback_verified": null,
  "mismatch_files": [],
  "extra_residual_files": []
}
```

---

## 3. `pin_contract.yaml` 完整 Schema（v1.0）

`pin_contract.yaml` 是原理图、PCB 与固件之间的**上次确认同步基线（Last-Confirmed Baseline）**，必须纳入 Git 版本管理。

### 3.1 字段规范

| 路径 | 类型 | 必填 | 约束 / 说明 |
| :--- | :--- | :---: | :--- |
| `version` | `string` | 是 | Schema 版本号，当前固定 `"1.0"`（必须为字符串，拒绝整数如 `9`） |
| `baseline` | `object` | 是 | 上次确认同步基线元数据 |
| `baseline.confirmed_at` | `string` | 是 | ISO-8601 带时区时间戳，如 `"2026-12-07T12:00:00+08:00"` |
| `baseline.confirmed_by` | `string` | 是 | 确认来源标识，如 `"init"` / `"cli:sync"` / `"cli:remap"` |
| `baseline.eprj3_path` | `string` | 是 | 相对 `pin_contract.yaml` 所在目录的 POSIX 路径（禁止绝对路径），**必须指向 `.eprj3` 入口文件**（匹配 `\.eprj3$`，拒收裸目录路径） |
| `baseline.netlist_path` | `string \| null` | 否 | 相对 `pin_contract.yaml` 所在目录的 `.enet` 路径；为 `null` 时按 §3.1.1 规则发现 |
| `baseline.firmware_pin_header` | `string` | 是 | 相对 `pin_contract.yaml` 所在目录的 ESP-IDF `board_pins.h` 路径 |
| `baseline.firmware_project_dir` | `string \| null` | 否 | 相对 `pin_contract.yaml` 所在目录的 ESP-IDF 工程根目录（含 `CMakeLists.txt`） |
| `baseline.hashes` | `object` | 是 | 上次确认时的**语义基线哈希**集合（全小写 64 位 SHA-256，匹配 `^[0-9a-f]{64}$`） |
| `baseline.hashes.eprj3_tree_sha256` | `string` | 是 | `.eprj3` 工程目录树语义聚合 SHA-256（见 §3.2） |
| `baseline.hashes.netlist_sha256` | `string` | 是 | `.enet` LF 归一化内容 SHA-256 |
| `baseline.hashes.firmware_header_sha256` | `string` | 是 | `board_pins.h` LF 归一化内容 SHA-256 |
| `baseline.hashes.contract_content_sha256` | `string` | 否 | 剥离易变元数据后的规范 JSON SHA-256（见 §3.2） |
| `baseline.mcu` | `object` | 是 | 主控芯片信息 |
| `baseline.mcu.designator` | `string` | 是 | 原理图位号，如 `"U1"` |
| `baseline.mcu.part` | `string` | 是 | 完整型号，如 `"ESP32-S3-WROOM-1-N16R8"` |
| `baseline.mcu.profile` | `string` | 是 | 关联 `configs/mcu/<profile>.yaml`，如 `"esp32_s3_n16r8"` |
| `baseline.mcu.wifi_enabled` | `boolean` | 否 | 默认 `false`；为 `true` 时激活 ADC2 与 Wi-Fi 共存冲突审计 |
| `locked_pins` | `array<string>` | 是 | 禁止自动重映射的 MCU 引脚名数组（格式 `^GPIO[0-9]+$`），可为空数组 `[]` |
| `locked_pin_reasons` | `map<string, string>` | 否 | 可选，为 `locked_pins` 提供可读理由说明 |
| `power_nets` | `array<string>` | 否 | 工程额外受保护电源/地网络名（与约束库默认保护模式取并集） |
| `signals` | `array<SignalEntry>` | 是 | 已绑定软硬关系的信号列表（至少 1 项） |
| `signals[].id` | `string` | 是 | 唯一信号标识（正则 `^[a-z][a-z0-9_]{1,63}$`） |
| `signals[].bus` | `enum` | 是 | `"GPIO"` \| `"I2C0"` \| `"I2C1"` \| `"SPI2"` \| `"SPI3"` \| `"UART0"` \| `"UART1"` \| `"UART2"` \| `"PWM"` \| `"ADC"` |
| `signals[].role` | `enum` | 是 | `"INPUT"` \| `"OUTPUT"` \| `"BIDIR"` \| `"SDA"` \| `"SCL"` \| `"TX"` \| `"RX"` \| `"MOSI"` \| `"MISO"` \| `"SCLK"` \| `"CS"` \| `"ADC_IN"` \| `"PWM_OUT"` |
| `signals[].hw` | `object` | 是 | `{ "mcu_pin": "^GPIO[0-9]+$", "pad_number"?: string\|null, "net": string, "endpoints": string[] (字典序), "sheet"?: string }` |
| `signals[].fw` | `object` | 是 | `{ "file": string (相对 contract_dir), "macro": "^[A-Z][A-Z0-9_]*$", "value": int, "style"?: "integer"\|"gpio_num_enum" }` |
| `signals[].constraints` | `object` | 否 | `{ "voltage_domain"?: string, "pullup_required"?: bool, "adc_required"?: bool, "allow_strapping"?: bool, "locked"?: bool }` |

#### 3.1.1 路径解析基准与 `.enet` 发现规则
1. **统一解析基准**：`pin_contract.yaml` 中所有路径字段（`baseline.eprj3_path`、`baseline.netlist_path`、`baseline.firmware_pin_header`、`baseline.firmware_project_dir`、`signals[].fw.file`）均必须为相对路径（禁止盘符或 `/` 开头的绝对路径，违者返 `Exit 10`），并一律以 **`contract_dir = dirname(realpath(contract_path))`** 为基准解析。
2. **`.eprj3` 工程目录定位（Schema 与加载器严格一致）**：
   - `baseline.eprj3_path` 与 CLI `--eprj3` **一律只接受 `.eprj3` 入口文件路径**（须存在且为常规文件、扩展名 `.eprj3`，例如 `hardware/esp32s3-demo/esp32s3-demo.eprj3`），**拒收裸目录路径**（传入目录或非 `.eprj3` 文件一律返回 `Exit 10` `INVALID_EPRJ3_ENTRY_PATH`）；
   - 工程树根目录固定定义为 `eprj3_project_dir = dirname(realpath(eprj3_path))`。
3. **`baseline.netlist_path` 为 `null` 时的 `.enet` 确定性发现规则**：
   - 扫描 `eprj3_project_dir` 及其 `exports/` 子目录中的 `*.enet` 文件（排除隐藏目录与备份文件）：
     - **Step 1**：优先匹配原理图网表命名 `*-Schematic.enet` 或 `schematic.enet`（区分真实嘉立创导出同时存在的 `*-Schematic.enet` 与 `*-PCB.enet`）。若恰好命中 **1 个** → 选中；若命中 ≥ 2 个 → 返回 `Exit 10`（`AMBIGUOUS_NETLIST_CANDIDATES`）。
     - **Step 2**：若 Step 1 为 0 个，则统计全部 `*.enet` 候选：
       - 恰好 **1 个** → 选中；
       - **0 个** → 若传入 `--export-netlist` 则先通过 `lceda-pro` 在副本中导出；否则返回 **`Exit 10`（`NETLIST_NOT_FOUND`）**；
       - **≥ 2 个** → 拒绝猜测，返回 **`Exit 10`（`AMBIGUOUS_NETLIST_CANDIDATES`）**并在 `error.details.candidates` 列出全部候选相对路径，提示显式配置 `baseline.netlist_path` 或传 `--netlist`。

### 3.2 双轨 SHA-256 哈希算法约定与标准测试向量

为兼顾跨平台基线稳定性（Windows CRLF vs Linux LF）与零写入/回滚的字节级严密性，全仓库严格区分两套确定性哈希算法：

1. **轨道 A · 语义基线哈希（仅用于 `pin_contract.yaml` 的 `baseline.hashes`）**：
   - **文本 vs 二进制判定**：文件若含 NUL 字节（`0x00`）或扩展名属于二进制白名单（`.png`, `.jpg`, `.jpeg`, `.pdf`, `.zip`, `.bin`, `.elf`, `.o`, `.a`, `.ico`）视为**二进制文件**，直接按原始字节取 SHA-256；其余 UTF-8 文本文件（如 `.yaml`, `.h`, `.c`, `.enet`, `.eprj3`, `.esch2`, `.epcb2`, `.json`, `.tsv`, `.csv`）先将 `\r\n` 与孤立 `\r` 替换为 `\n` 后取 SHA-256。
2. **轨道 B · 原始字节完整性哈希（用于 CLI `file_hashes_before`/`file_hashes_after`、零写入断言、快照 `manifest.json` 与回滚验签）**：
   - **一律不做任何换行归一化**，全部文件按磁盘原始字节（raw bytes）逐一计算 SHA-256。即便工具把 CRLF 改写为 LF 也会立刻触发哈希不等告警。
   - **双层零写入采集责任**：CLI 需在入口与出口分别采集 `file_hashes_before` 与 `file_hashes_after`；自动化验收测试（D3 / D4）**必须**在 CLI 进程外部独立做一次调用前与调用后的逐文件原始字节 SHA-256 与路径集合全等断言，不得仅依赖 CLI 自报结果。
3. **`.eprj3` 目录树纳入/排除与聚合算法**（两轨道共用同一路径清单规则，差异仅在于单文件采用轨道 A 或轨道 B 哈希）：
   - **排除规则**：递归遍历 `eprj3_project_dir` 时，忽略所有以 `.` 开头的隐藏目录及文件（如 `.git/`、`.cache/`、`.lceda_tmp/`、`.vscode/`、`.DS_Store`），以及 `__pycache__/`、`node_modules/`、`*.bak`、`*.tmp`、`*~`、`Thumbs.db`（注：按 §5.4 计划缓存与事务快照目录本身即禁止落入 `eprj3_project_dir` 内部，不依赖排除规则兜底）。
   - **聚合格式**：纳入的常规文件按相对 `eprj3_project_dir` 的 POSIX 路径 UTF-8 字节序升序排列，每行拼装 `<rel_posix_path>\0<file_sha256>\n`，对整段清单 UTF-8 字节流取 SHA-256（小写 64 位十六进制）。
4. **`contract_content_sha256` 规范 JSON 序列化规则**：
   - 解析 `pin_contract.yaml` 后深拷贝，删除 `baseline.confirmed_at`、`baseline.confirmed_by`、`baseline.hashes` 三个键；
   - 将列表确定性排序：`locked_pins`、`power_nets`、`signals[].hw.endpoints` 按 UTF-8 字典序升序，`signals` 按 `id` 字典序升序；
   - 序列化为规范 JSON（UTF-8、`sort_keys=True`、`separators=(",", ":")`、`ensure_ascii=False`），对 UTF-8 字节流取 SHA-256。

#### 标准哈希测试向量（经 Python 实算验证，下游单测必须全部命中）

- **向量 A（CRLF vs LF 区分）**：
  - LF 输入：`#define PIN_STATUS_LED 45\n#define PIN_OLED_I2C_SDA 8\n`
  - CRLF 输入：`#define PIN_STATUS_LED 45\r\n#define PIN_OLED_I2C_SDA 8\r\n`
  - 轨道 A（语义基线，LF 归一化）：LF 与 CRLF **相等** = `d4ade1e50dfcea074c8f84d751cbea29c6f984bd7ff0aab3894e55c3f18a30dc`
  - 轨道 B（原始字节零写入断言）：
    - LF 原始字节 SHA-256 = `d4ade1e50dfcea074c8f84d751cbea29c6f984bd7ff0aab3894e55c3f18a30dc`
    - CRLF 原始字节 SHA-256 = `1c3e06a1a85e58e7cebb1f9d5fba335d6ea1a4e82c2616683767c9b970ec6c5e`（两者不等！）
- **向量 B（不同 YAML 键顺序的 `contract_content_sha256` 规范 JSON 等价）**：
  - 无论 `version`/`baseline`/`locked_pins`/`signals` 及嵌套键在 YAML 中如何重排，剔除易变字段后生成的规范 JSON 均为：
    `{"baseline":{"eprj3_path":"hardware/demo.eprj3","firmware_pin_header":"firmware/main/board_pins.h","mcu":{"designator":"U1","part":"ESP32-S3-WROOM-1-N16R8","profile":"esp32_s3_n16r8","wifi_enabled":true}},"locked_pins":["GPIO0","GPIO19","GPIO20"],"signals":[{"bus":"GPIO","fw":{"file":"firmware/main/board_pins.h","macro":"PIN_STATUS_LED","value":45},"hw":{"endpoints":["D1.A","R8.1"],"mcu_pin":"GPIO45","net":"LED_STAT"},"id":"status_led","role":"OUTPUT"}],"version":"1.0"}`
  - 预期 `contract_content_sha256` = `5f3b703997cf4d9782cece23161bf963f47f024e79f583618767784a432232a5`

### 3.3 示例（合规最小样例，可复制修改使用）
```yaml
version: "1.0"
baseline:
  confirmed_at: "2026-12-07T12:00:00+08:00"
  confirmed_by: "init"
  eprj3_path: "hardware/esp32s3-demo/esp32s3-demo.eprj3"
  netlist_path: "hardware/esp32s3-demo/exports/esp32s3-demo-Schematic.enet"
  firmware_pin_header: "firmware/main/board_pins.h"
  firmware_project_dir: "firmware"
  hashes:
    eprj3_tree_sha256: "0000000000000000000000000000000000000000000000000000000000000000"
    netlist_sha256: "0000000000000000000000000000000000000000000000000000000000000000"
    firmware_header_sha256: "0000000000000000000000000000000000000000000000000000000000000000"
    contract_content_sha256: "b91d690973b259c6dfcc661123717507d035ed504151cb8885232811cd1b9b76"
  mcu:
    designator: "U1"
    part: "ESP32-S3-WROOM-1-N16R8"
    profile: "esp32_s3_n16r8"
    wifi_enabled: true

locked_pins:
  - "GPIO0"
  - "GPIO19"
  - "GPIO20"

signals:
  - id: "status_led"
    bus: "GPIO"
    role: "OUTPUT"
    hw:
      mcu_pin: "GPIO45"
      net: "LED_STAT"
      endpoints: ["D1.A", "R8.1"]
      sheet: "Sheet1"
    fw:
      file: "firmware/main/board_pins.h"
      macro: "PIN_STATUS_LED"
      value: 45
      style: "integer"
    constraints:
      voltage_domain: "3V3"
```

---

## 4. ESP32-S3 约束库 YAML Schema（`configs/mcu/*.yaml`）

首版内置两个 profile：`esp32_s3_generic`（通用芯片级规则）与 `esp32_s3_n16r8`（继承通用规则并叠加 Octal PSRAM 占用 **GPIO33~GPIO37**；v1.2 按 [PR #5](https://github.com/foxxo1001/PinContract/pull/5) 落位的约束库数据与 datasheet 回填，v1.1 写作的「GPIO35~37」为其子集）。两个 profile 与 `configs/schemas/mcu_constraints.schema.json` **已落位**（PR #5，CI `yaml-schema` 做真实字段级校验）；所有规则必须标注数据手册章节与严重级别。

### 4.1 顶层结构规范

| 路径 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `version` | `string` | 是 | Schema 版本，固定 `"1.0"`（必须为字符串） |
| `profile` | `string` | 是 | 唯一 profile ID（与文件名一致，如 `"esp32_s3_n16r8"`） |
| `family` | `string` | 是 | 芯片家族，首版固定 `"ESP32-S3"` |
| `extends` | `string \| null` | 否 | 父 profile 名称（如 `"esp32_s3_generic"`） |
| `datasheet_ref` | `object` | 是 | `{ "document": string, "version": string, "url": string }` |
| `power_ground_nets` | `object` | 是 | `{ "rule_id": "ESP32S3_POWER_GROUND_LOCKED", "severity": "P0", "protected_patterns": string[] }`（至少覆盖 `GND`/`AGND`/`DGND`/`3V3`/`3.3V`/`5V`/`VBUS`/`VCC`/`VDD`/`VBAT`） |
| `default_locked_pins` | `array<LockedPinRule>` | 是 | 每项含 `mcu_pin`, `category`, `rule_id`, `severity` (`"P0"\|"P1"`), `guardrail_action` (`"BLOCK"\|"WARN"\|"CLARIFY"`), `scope_target` (`"from_pin_and_net"\|"target_pin_only"`), `overridable` (bool), `reason`, `datasheet_section` |
| `pins` | `map<string, PinSpec>` | 是 | **结构化复用矩阵与单脚能力表**（Key 为 `"GPIO0"` .. `"GPIO48"`） |
| `rules` | `array<AuditRuleSpec>` | 是 | 跨引脚/外设级确定性规则清单（见 §4.3） |

### 4.2 结构化复用矩阵单脚对象 `PinSpec` Schema

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `gpio_num` | `integer` | 是 | GPIO 编号（`0..48`） |
| `available` | `boolean` | 是 | 芯片/模组实际可用且引出（如 ESP32-S3 不存在 GPIO22~25，设为 `false`） |
| `directions` | `array<enum>` | 是 | 支持方向子集：`["INPUT", "OUTPUT", "BIDIR"]`（仅输入脚填 `["INPUT"]`） |
| `voltage_domain` | `string` | 是 | 供电域，如 `"VDD3P3_RTC"` / `"VDD_SPI"` / `"VDD3P3_CPU"` |
| `internal_pullup` | `boolean` | 是 | 是否具备内部上拉电阻 |
| `internal_pulldown` | `boolean` | 是 | 是否具备内部下拉电阻 |
| `reserved_for` | `enum \| null` | 是 | `null` \| `"SPI_FLASH"` \| `"OCTAL_PSRAM"` \| `"USB_JTAG"` \| `"XTAL"` \| `"NOT_PRESENT"` |
| `strapping` | `object` | 是 | `{ "is_strapping": boolean, "boot_function": string \| null, "default_pull": string \| null, "severity": "P0"\|"P1"\|null, "rule_id": string \| null }` |
| `adc` | `object` | 是 | `{ "unit": "ADC1"\|"ADC2"\|null, "channel": int \| null, "wifi_conflict": boolean }` |
| `peripheral_matrix` | `object` | 是 | **结构化外设复用矩阵**（禁止使用无约束自由文本判定合法性）：<br>• `gpio_matrix_routable`: `{ "i2c": bool, "spi": bool, "uart": bool, "pwm": bool }`（可经 GPIO 交换矩阵路由的外设族，需同时满足该角色的方向需求：如 `MISO`/`RX`/`INPUT` 需 `"INPUT"`，`MOSI`/`SCLK`/`CS`/`TX`/`SCL`/`PWM_OUT`/`OUTPUT` 需 `"OUTPUT"`，`SDA`/`BIDIR` 需 `"BIDIR"` 或同时具备 `"INPUT"+"OUTPUT"`）；<br>• `dedicated_functions`: `array<{ "peripheral": "SPI2"\|"SPI3"\|"UART0"\|"UART1"\|"UART2"\|"USB_JTAG"\|"JTAG"\|"XTAL"\|"SPI0_1_FLASH"\|"OCTAL_PSRAM", "role": "MISO"\|"MOSI"\|"SCLK"\|"CS"\|"TX"\|"RX"\|"D-"\|"D+"\|"MTMS"\|"MTDI"\|"MTCK"\|"MTDO"\|"XTAL_32K_P"\|"XTAL_32K_N"\|"FLASH_BUS"\|"PSRAM_BUS", "routing": "IO_MUX_DIRECT"\|"FIXED_ONLY", "priority_note"?: string }>`；<br>• `rtc_gpio`: `boolean` |
| `safe_candidate` | `boolean` | 是 | `remap --target-pin auto` 是否允许优先推荐该脚（Strapping / Flash / PSRAM / USB JTAG / 不可用脚必须为 `false`） |
| `notes` | `string` | 否 | 补充说明 |

**`extends` 继承合并与缺省判定语义**：
- `pins.<GPIOx>` 采用按键深合并；`gpio_matrix_routable` 按外设键覆盖；`dedicated_functions` 按 `(peripheral, role)` 复合键合并（子 profile 同键覆盖、新键追加）。v1.1 提到的 `replace_dedicated_functions: true`（整表替换）为**预留扩展键**：当前 `configs/schemas/mcu_constraints.schema.json` 的 `PinSpec` 为封闭 12 键（`additionalProperties: false`），**不接受该键**，两个已落位 profile 也均未使用；如需启用须先扩展 Schema 并同步本表（v1.2 按 PR #5 对账）；
- **其余顶层集合的合并语义**（v1.2 按 PR #5 回填，与两个 profile 的 YAML 头注释及本地 `extends` 合并实测一致）：`rules` 按 `rule_id` 合并（同 `rule_id` 整条覆盖、新 `rule_id` 追加，合并后仍按 `priority` 升序评估）；`default_locked_pins` 按 `mcu_pin` 合并（同脚覆盖、新脚追加）；`power_ground_nets.protected_patterns` 取并集（去重后按 UTF-8 字典序）；`datasheet_ref` 由子 profile 覆盖；
- 缺省值：未出现在 `gpio_matrix_routable` 且不在 `dedicated_functions` 中的外设角色默认判定为**不可路由（`false`）**；
- 判定示例（`SPI2.MISO`）：满足 `available == true`、`reserved_for == null`、`"INPUT" in directions`，且 `(dedicated_functions 含 {peripheral: "SPI2", role: "MISO"}) OR (gpio_matrix_routable.spi == true)` 即合法（`IO_MUX_DIRECT` 直连脚优先于普通矩阵路由脚，但均合法）。

### 4.3 规则表 `AuditRuleSpec`、条件键规范与作用端（迁出 vs 迁入）

每条 `rules[]` 包含：`rule_id`、`category`、`severity`（`"P0"|"P1"|"P2"`）、`guardrail_action`（`"BLOCK"|"WARN"|"CLARIFY"`）、`scope_target`（`"from_pin_and_net" | "target_pin_only" | "audit_topology"`）、`priority`（整数，越小越优先）、`condition`、`message_template`、`datasheet_section`。

#### `scope_target` 作用端语义（防止误拦合法迁出！）
- **`from_pin_and_net`（不可动保护，迁出端与迁入端同时拦截）**：适用于 `ESP32S3_LOCKED_PIN`（`pin_contract.locked_pins`）、`ESP32S3_POWER_GROUND_LOCKED`、`signal.constraints.locked == true`。禁止将锁定脚或电源/地网络移走，也禁止将其他信号移入它们。
- **`target_pin_only`（目标脚能力与芯片避坑，迁入端生效）**：适用于 `ESP32S3_STRAPPING_PIN`、`ESP32S3_SPI_FLASH_RESERVED`、`ESP32S3_OCTAL_PSRAM_RESERVED`、`ESP32S3_PIN_UNAVAILABLE`、`ESP32S3_INPUT_ONLY_AS_OUTPUT`、`ESP32S3_USB_JTAG_CONFLICT`、`ESP32S3_ADC2_WIFI_CONFLICT`。
  - 在 `audit` 中检查信号**当前绑定引脚**；
  - 在 `remap` / `sync` 护栏中**仅检查目标引脚（`to_pin` / 新 `hw_pin`）**，从而允许 Case 3 将 `status_led` 从有风险的 `GPIO45`（Strapping Pin）安全**迁出**到空闲脚，同时 100% 禁止**迁入**任何 Strapping/Flash/PSRAM/仅输入输出禁忌脚！
- **`audit_topology`（总线拓扑审计，无迁出/迁入语义，v1.2 补入枚举）**：仅用于规则 10 `BUS_UART_TX_TX_SWAP` 与规则 11 `BUS_I2C_MISSING_PULLUP`，只在 `audit` 中检查连接拓扑，`guardrail` 不按该类规则拦截；Schema `audit_rule_spec.scope_target` 已收录该值，而 `locked_pin_rule.scope_target`（`default_locked_pins[]`）仍只允许前两个值。

#### 允许的 `condition` 规范键与匹配语义
`condition` 对象内所有提供的非空键采用**逻辑 AND**；数组值采用**成员包含（IN）**匹配：
- `pins`: `string[]`（引脚名集合）
- `reserved_for`: `string[]`（匹配 `PinSpec.reserved_for`）
- `is_strapping`: `boolean`（匹配 `PinSpec.strapping.is_strapping`）
- `pin_available`: `boolean`（匹配 `PinSpec.available`）
- `require_direction_missing`: `boolean`（目标角色所需方向不在 `PinSpec.directions` 中）
- `requires_wifi`: `boolean`（匹配 `baseline.mcu.wifi_enabled`）
- `adc_unit`: `"ADC1" | "ADC2"`（匹配 `PinSpec.adc.unit`）
- `adc_required`: `boolean`（匹配 `signal.constraints.adc_required || signal.bus == "ADC"`）
- `bus_in`: `string[]` / `role_in`: `string[]`
- `net_regex`: `string`（不区分大小写正则匹配网络名）
- `not_exempt_by`: `string`（如 `"allow_strapping"`：当 `signal.constraints.allow_strapping == true` 时不触发）

#### 标准 `rule_id` 与固定评估优先级
1. `ESP32S3_LOCKED_PIN`（`priority: 10`, `P0`, `BLOCK`, `from_pin_and_net`）
2. `ESP32S3_POWER_GROUND_LOCKED`（`priority: 20`, `P0`, `BLOCK`, `from_pin_and_net`）
3. `ESP32S3_PIN_UNAVAILABLE`（`priority: 30`, `P0`, `BLOCK`, `target_pin_only`）— GPIO22~25 等未引出/不存在脚
4. `ESP32S3_SPI_FLASH_RESERVED`（`priority: 40`, `P0`, `BLOCK`, `target_pin_only`）— GPIO26~32
5. `ESP32S3_OCTAL_PSRAM_RESERVED`（`priority: 50`, `P0`, `BLOCK`, `target_pin_only`）— `esp32_s3_n16r8` 的 GPIO33~GPIO37（v1.2 回填；v1.1 写作 GPIO35~37，为子集）
6. `ESP32S3_INPUT_ONLY_AS_OUTPUT`（`priority: 60`, `P0`, `BLOCK`, `target_pin_only`）— `directions == ["INPUT"]` 承接输出/双向角色
7. `ESP32S3_STRAPPING_PIN`（`priority: 70`, `P0`, `BLOCK`, `target_pin_only`, `not_exempt_by: "allow_strapping"`）— GPIO0/3/45/46
8. `ESP32S3_ADC2_WIFI_CONFLICT`（`priority: 80`, `P0`, `BLOCK`, `target_pin_only`）— `wifi_enabled && adc_required && adc.unit == "ADC2"`
9. `ESP32S3_USB_JTAG_CONFLICT`（`priority: 90`, `P1`, `CLARIFY`, `target_pin_only`；若列入 `locked_pins` 已在第 1 步被 `BLOCK`）— GPIO19/20
10. `BUS_UART_TX_TX_SWAP`（`priority: 100`, `P0`, `WARN`, `audit_topology`）— UART 对端 TX-TX / RX-RX 错接
11. `BUS_I2C_MISSING_PULLUP`（`priority: 110`, `P1`, `WARN`, `audit_topology`）— I2C SDA/SCL 缺上拉电阻

---

## 5. `lceda-pro` 4.1.126+ 桥接协议

> **实测版本依据**：命令面已对照本机 `JLCEDA Pro 4.1.126.e878aa07`（`lceda-pro --help` 与子命令 `--help`）核验；编辑器内部扩展 API 签名与无头/DRC 行为**已由 Phase 0 Spike 实测确认**（2026-12-08 收尾轮，见 [PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md) §10–§11）并回填 §8；仍**不得凭记忆臆造**未在报告中出现的 API。

### 5.1 环境与 Windows 调用规范（高危避坑铁律）
1. **可执行文件定位**：优先 `--lceda-bin`，其次 `$env:LCEDA_PRO_BIN`，最后从 `PATH` 查找 `lceda-pro`；严禁硬编码绝对路径。
2. **PowerShell stdout 捕获陷阱**：`lceda-pro.exe` 在 PowerShell 中直接 `$x = & lceda-pro ...` 会丢失 stdout；Python 桥接层必须用 `subprocess.run(..., stdout=PIPE, stderr=PIPE, text=True, encoding="utf-8")`，PowerShell 脚本必须经 `| Out-String` 或 `Start-Process -Wait -RedirectStandardOutput` 捕获。
3. **JS 注入长度限制**：统一使用 `--code-file <path/to/script.js>`（规避 Windows ~32 KB 命令行长度上限 `ENAMETOOLONG`），参数经 `--args '<json_object>'` 传入并在 JS 内通过 `__CLI__.args` 读取。
4. **`ok: true` 非业务成功铁律**：`lceda-pro invoke` 外层 `ok: true` 与退出码 `0` 仅表示 JS 跑完；JS 脚本必须返回 `{ success: true, op, data }` 并在业务失败时主动 `throw`，Python 桥接器必须双重校验外层 `envelope.ok == true` 且内层 `result.success == true`。
5. **`.eprj3` 双向同步特性**：`open` 打开的 `.eprj3` 与编辑器实时双向同步；回滚前必须先销毁会话并经 `session list` 复核消失，否则编辑器会把内存脏状态反写覆盖快照。

### 5.2 标准命令序列（Bridge Command Protocol）

| 步骤 | `lceda-pro` 命令 | 参数要点 | 用途与断言 |
| :---: | :--- | :--- | :--- |
| **1. 探活** | `lceda-pro doctor` | 无 | 校验桥接服务可用与客户端版本 `>= 4.1.126` |
| **2. 开会话** | `lceda-pro open` | `--path <posix_eprj3_entry_path> --headless true`（✅ Phase 0 已实测 headless 对 `openDocument` / `importChanges` / `save` / `sch_Drc.check` / `pcb_Drc.checkDetailed` / `getRatlines` 完整支持） | 打开**工程副本**并获取 `session_id`；工程树需 `dmt_Project.waitForReady()` 后再轮询页表 |
| **3. 业务调用** | `lceda-pro invoke` | `--session <id> --code-file <script.js> --args '<json>' --timeout <ms>` | 执行原子脚本（默认 `timeout=60000`）。✅ Phase 0 实测脚本（`scripts/phase0_spikes/`，报告 §11）保留为回归证据；生产桥接副本在 `src/tools/lceda/js/`：`discover.js`（语义发现/几何读取）、`read_state.js`（ERC/网表/焊盘/飞线/DRC 全量读）、`repin_simple.js`（通用空闲目标脚换脚：删旧导线 + 正交路由 + `addNetLabel`）、`pcb_sync.js`（`importChanges(undefined, true)` + `save()`）、`export_netlist.js`（文件级 `.enet` + 原生检查 JSON）。2026-12-26 真机实测 `eda_execution.steps[]` 步骤名：`baseline_read` / `repin_schematic` / `pcb_import_changes_and_save` / `export_updated_netlist` / `reopen_and_read`（见 [REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md)） |
| **4. 格式校验** | `lceda-pro format validate` | `<file_path>` | 可选：写后对修改过的 `.esch2`/`.epcb2` 做静态格式校验（2026-12-26 实测 4.1.128：`.esch2` 为 `ok:true` + 1 warning `COMPANION_MISSING` / 1 info；`.epcb2` 报编辑器自带默认记录的 5 条 `SCHEMA_REQUIRED`，不阻塞打开/保存/重开；文件夹 `.eprj3` 本身不支持该命令） |
| **5. 关会话** | `lceda-pro session close` | `--session <id> --destroy true` | 置于 `finally` 中，强制传 `--destroy true` 防窗口进程泄漏 |
| **6. 强杀与复核** | `lceda-pro session abort` + `session list` | `--session <id>` | `invoke` 超时或 `session close` 失败时强杀，并调用 `session list` 确认目标 `session_id` 已完全不在列表中 |

> **重开验收硬流程（`remap` 专用）**：改标号、全量更新 PCB 并保存后，必须先 `session close --destroy true`（经 `session list` 确认已关闭），再重新 `open` 修改后的 `.eprj3` 执行网表导出 + 原生检查（✅ Phase 0 驱动器 `reopen_and_read()` 已固化该顺序，对应脚本 `read_state.js` + `export_netlist.js`）。

### 5.3 桥接失败上报协议（Bridge Error Payload）
统一结构：`bridge_error_code`（`"LCEDA_NOT_FOUND"` \| `"LCEDA_VERSION_UNSUPPORTED"` \| `"BRIDGE_UNREACHABLE"` \| `"SESSION_OPEN_FAILED"` \| `"INVOKE_EXECUTION_ERROR"` \| `"INVOKE_BUSINESS_FAILED"` \| `"INVOKE_TIMEOUT"` \| `"REOPEN_CHECK_FAILED"` \| `"SESSION_CLOSE_FAILED"` \| `"SESSION_STILL_ACTIVE"`）、`stage`、`command_argv`、`process_exit_code`、`raw_envelope`、`execution_state`、`session_cleaned_up`（bool）、`message`。

### 5.4 计划缓存、事务快照隔离与原子回滚协议

- **预览计划缓存目录（与受保护目录树完全隔离，预览与执行共用同一解析函数 `resolve_plan_cache_dir()`）**：
  - 缓存落点按下列优先级解析。
    1. 执行模式显式传入 `--plan-file <path>` 时直接读取该文件。相对参数仍以 CWD 解析（§1.1）。
    2. 环境变量 `PINCONTRACT_PLAN_CACHE_DIR`（若已配置）仅接受绝对路径。相对值如 `out/plan-cache`，或 Windows 未指定驱动器的 `\out`、驱动器相对路径 `D:out`，均返回 `Exit 10`（`INVALID_INPUT_OR_SCHEMA`）。
    3. **系统级用户缓存目录（默认）**：Windows 为 `%LOCALAPPDATA%/PinContract/plans/`（缺省回退 `%TEMP%/PinContract/plans/`），Linux/macOS 为 `${XDG_CACHE_HOME:-$HOME/.cache}/pincontract/plans/`。
  - 缓存文件固定路径：`<PLAN_CACHE_DIR>/<contract_bucket>/<plan_id>.json`，其中 `contract_bucket = sha256(realpath(contract_path).as_posix().encode("utf-8")).hexdigest()[:12]`，预览模式写入与执行模式按 `--plan-id` 取回严格复用同一公式。
  - **硬拦截校验**。按 §1.1 的完整受保护制品路径集合校验自动落点的缓存根目录和分桶目录。`sync` Apply 有待生成的委托计划时须在事务前完成缓存配置及目录校验。读写前同样校验最终计划文件路径（含显式 `--plan-file`）。重叠时返回 `Exit 10`（`PROTECTED_CACHE_PATH`）且零写入。若在 `sync` 提交后才发现重叠，按 §2.2 返回 `Exit 8`，逐项记录 `PROTECTED_CACHE_PATH`。
- **写入事务快照目录（`sync` / `remap` Apply 与 `init` 覆写共用）**
  - 默认、环境变量和系统缓存候选均在创建任何快照或修改受保护制品前，按 §1.1 的**完整受保护制品路径集合**校验候选根目录与单次事务目录。按下列顺序选择落点。
    1. 优先使用工作区根目录下的 `.pincontract_snapshots/`（已纳入 `.gitignore`）。如有重叠（例如 `--constraints-dir` 恰为工作区根目录），继续检查下一候选。
    2. 若配置了 `PINCONTRACT_SNAPSHOT_DIR`，采用通过校验的该目录。若有重叠，返回 `Exit 10`（`PROTECTED_CACHE_PATH`）且零写入。
    3. 若未配置 `PINCONTRACT_SNAPSHOT_DIR`，检查系统缓存目录 `<LOCALAPPDATA|XDG_CACHE_HOME>/PinContract/snapshots/<contract_bucket>/`。若有重叠，同样返回 `Exit 10`（`PROTECTED_CACHE_PATH`）且零写入。
  - 单次写入事务目录：`<SNAPSHOT_ROOT>/<YYYYMMDDTHHMMSSZ>_<command>_<8位随机hex>/`
    ```text
    <SNAPSHOT_ROOT>/20261207T053000Z_remap_a1b2c3d4/
    ├── manifest.json            # 事务元数据、目标路径映射、逐文件原始字节 SHA-256、完整相对路径集合、状态机
    ├── eprj3_backup/            # eprj3_project_dir 完整深拷贝
    ├── firmware_backup/         # 受影响固件目标路径完整拷贝
    ├── contract_backup/
    │   └── pin_contract.yaml    # 写前基线文件拷贝
    └── build_tmp/               # 编译临时输出隔离目录（防止污染固件源码目录）
    ```
- **编译输出隔离铁律**：
  - `idf_build` 模式必须将构建目录定向到事务隔离区：`idf.py -C <firmware_project_dir> -B <snapshot_dir>/build_tmp build`，严禁在受保护固件目录下生成 `build/` 产物；
  - `syntax_only` 模式使用 `-fsyntax-only` 不产出目标文件。
- **事务提交前发生写入或验签失败时的回滚顺序**（`COMMITTED` 后的委托计划失败按 §2.2 处理）。
  1. **销毁并复核 EDA 会话**：执行 `session close --destroy true` → 失败则执行 `session abort` → 再调用 `lceda-pro session list` 复核目标 `session_id` 已不在活动列表。**若无法确认会话已彻底销毁（`session list` 仍存在该会话或桥接无响应），禁止宣称回滚成功**，必须标记 `manifest.json.status = "ROLLBACK_FAILED"`、`session_destroyed_verified = false`，记录 `SESSION_STILL_ACTIVE` 异常并返回 **`Exit 7`**。
  2. **全目标增删恢复**：对**全部事务目标**（`eprj3_project_dir`、`firmware` 受影响目标路径、`pin_contract.yaml`）同时执行：① 删除本次事务执行期间新产生的多余文件与空目录；② 用 `*_backup/` 完整覆盖恢复原始文件。
  3. **完整路径集合 + 逐文件原始字节 SHA-256 复核**：扫描恢复后的全部事务目标目录，断言：① 路径集合完全等于 `manifest.json` 记录集合（无缺失、无 `EXTRA_RESIDUAL_FILE`）；② 每个文件磁盘原始字节 SHA-256 与 `manifest.json` 100% 一致。
  4. **回滚结果裁决**：步骤 1–3 全部通过 → `manifest.json.status = "ROLLED_BACK"`，`rollback_verified = true`，返回 **`Exit 6`**；任意一项未通过 → `manifest.json.status = "ROLLBACK_FAILED"`，`rollback_verified = false`，在 `file_hashes_after.integrity_anomalies` 如实填报差异、缺失、不可读项或残留路径，返回 **`Exit 7`**。

---

## 6. `include/` 固件头文件宏约定与补丁规范

1. **支持解析的 ESP-IDF 引脚宏格式**（位于 `board_pins.h`）：
   - 整型宏：`#define PIN_STATUS_LED 45`（支持任意空格/Tab 对齐与行尾 `// ...`、`/* ... */` 注释）
   - 枚举宏：`#define PIN_STATUS_LED GPIO_NUM_45`（及带括号写法 `#define PIN_STATUS_LED (45)` / `(GPIO_NUM_45)`）
2. **最小侵入补丁约束**：
   - 仅替换目标宏行内的引脚编号 token，保持原宏 `style`、缩进空白与行尾注释；严禁改动其他宏与条件编译块；输出标准 Unified Diff。
3. **CI 头文件语法门禁约定**：
   - `.h` 默认按 C11（`gcc -x c -std=c11 -fsyntax-only`）校验；若 `.h` 仅限 C++ 编译须在文件首 5 行显式标注 `// pincontract:lang=c++`；`.hpp` 统一按 C++17（`g++ -x c++ -std=c++17 -fsyntax-only`）校验；依赖 ESP-IDF 宏时使用 `tests/fixtures/stub_include/` 桩头目录。

---

## 7. 宿主助手调用边界（Skill 形态，v1.2 取代「AI 编排层 Tool Calling 接口边界」）

v1.2 起 PinContract **不含任何自调模型的编排层**：听懂人话、推理、方案解释与追问由**宿主助手**（Codex / Kimi Code / zcode / dsh，按 [SKILL_SPEC.md](./SKILL_SPEC.md) §2 的 `SKILL.md` 行事）负责；宿主**只能通过下表的 `pincontract` 子命令**与系统交互，不得直接编辑受保护制品、不得手写 EDA 坐标、不得跳过预览直接 `--apply --confirm`。v1.1 的 8 个编排层工具函数按「等价调用方式」一列映射（字段级细节见 [SKILL_SPEC.md §4.7](./SKILL_SPEC.md)）：

| v1.1 工具函数 | 等价调用方式（v1.2） | 只读/写入 | 入参摘要 | 返回摘要 | 护栏约束 |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `tool_load_contract_and_state` | `pincontract audit` | 只读 | 全局参数 | 三方状态表、`RawIntegrityDigest`、`baseline_ref` | 无写权限 |
| `tool_run_semantic_audit` | `pincontract audit` | 只读 | 全局参数、`--fail-on` | 确定性 `Finding[]` 与 `summary` | 无写权限 |
| `tool_list_safe_candidate_pins` | `pincontract guardrail --action check_pin` / `pincontract remap`（预览） | 只读 | `--to-pin` / `--signal` | `alternatives[]` / `plan.candidate_pins`（按 `gpio_num` 升序） | 自动过滤锁定脚、已占脚与 P0 禁忌脚 |
| `tool_evaluate_guardrail` | `pincontract guardrail` | 只读 | `--action`, `--signal`, `--from-pin`, `--to-pin`, `--net`, `--bus`, `--role` | `GuardrailData`（`ALLOW`/`BLOCK`/`CLARIFY`） | 不可绕过 |
| `tool_plan_firmware_patch` | `pincontract sync`（Dry-Run） | 只读 | 全局参数、`--resolve` | `patches[]`（最小侵入 Unified Diff 预览） | 仅生成 Diff，不写盘 |
| `tool_plan_remap` | `pincontract remap --signal <id> [--target-pin <pin>]`（预览） | 只读（写独立缓存） | 全局参数、`--signal`、`--target-pin`、`--request` | 结构化 `plan` + 确定性 `plan_id` + 持久化 `plan_file`（写入受保护树外的 `<PLAN_CACHE_DIR>`，见 §5.4） | 先跑确定性 Guardrail，非 `ALLOW` 拒出 Plan；零修改受保护制品 |
| `tool_execute_sync_apply` | `pincontract sync --apply --confirm [--resolve ...]` | **写入** | 全局参数、`--resolve` | `sync` Apply 完整结果与验签，含提交后的 `delegated_plans[]` 及 `Exit 8` 的 `delegated_plan_failures[]`（§2.2） | 强制二次护栏、快照与编译隔离验签。事务内失败按 `Exit 6/7` 回滚 |
| `tool_execute_remap_apply` | `pincontract remap --apply --confirm --plan-id <id> --headless` | **写入** | 全局参数、`--plan-id`、`--plan-file` | `remap` Apply 完整结果与重开验签 | 强制 `plan_id` 完整性校验 + `input_hashes` 新鲜度校验 + 二次护栏 + 快照 + 重开 ERC/PCB 验收 + 失败回滚；宿主须先向用户展示 Plan 并取得显式确认 |

---

## 8. 附录：Phase 0 Spike 实测回填（✅ 已于 2026-12-08 回填，来源 [PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md)）

以下三项在 Phase 0 跑通前曾**禁止凭猜测写死**；现按报告 §10「与 §8 三条待回填项的对应」逐条回填（报告为准，本节只是摘要）：
- [x] `lceda-pro open --headless true` 在 4.1.126 上对非交互全量更新 PCB 与 ERC/PCB 检查的支持情况：**完整支持**。`--headless true` 会话可执行 `openDocument` / `importChanges` / `save` / `sch_Drc.check` / `pcb_Drc.checkDetailed` / `getRatlines`；入库 8 个会话全程 headless、零可见窗口。注意工程树需 `dmt_Project.waitForReady()` 后再轮询 `getAllSchematicPagesInfo()`，否则刚 `open` 会拿到空页表。
- [x] 原子 JS 脚本经 `lceda-pro doc api` 核实的精确内部 API 签名：见报告 §11；已验证脚本为 `scripts/phase0_spikes/{discover,read_state,export_netlist,repin,pcb_sync}.js`（§5.2 第 3 步）。关键事实：`pcb_Net.setNetlist` 是静默 no-op（坑 1），设计同步入口是 `pcb_Document.importChanges(undefined, true)` + `pcb_Document.save()`；换脚须「摘脚 → 改导线 → 改标号 → 修对端」四步（坑 4/5/6）。
- [x] 全量更新后旧引脚已有铜皮/走线的真实 DRC 表现及预期飞线字段路径：DRC 新增 `Safe Spacing`（原网络残线 vs 已脱网旧脚焊盘；被借网络残线 vs 新入网焊盘）与 `No Connection`（新脚未布线、旧走线悬空），须由上层按 `primitiveId` 逐条归因为「预期」（TEST_PLAN §1.1）；飞线字段路径为 `getRatlines()` 的 `items[].net / .start{x,y} / .end{x,y} / .length / .startId / .endId`，收敛判据为「状态离开 `active` 或连续多次抓取列表不变」（报告 §5 判据 5）。

> 未覆盖项（报告 §13）：布线闭环、`.eprj2` 与在线工程（坑 7）、多页跨页写回、器件/封装替换、批量换脚；参考样本为 555 灯板而非 ESP32-S3 样板（T0.5/T0.6 仍开放）。
