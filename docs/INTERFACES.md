# INTERFACES.md — PinContract 接口与数据契约规范（SSOT）

> **文档状态**：v1.0（下游实现车道唯一接口真相源，严格遵循「先契约后实现」规则）  
> **适用范围**：CLI 子命令契约、`pin_contract.yaml` Schema、ESP32-S3 芯片约束库 YAML Schema、`lceda-pro` 4.1.126+ 桥接协议、`include/` 头文件宏规范及 Agent Tool Calling 边界。  
> **变更铁律**：任何下游车道修改字段名、类型、退出码或桥接命令前，必须先更新本文档并同步评审。

---

## 1. 全局 CLI 契约（`pincontract`）

### 1.1 全局约定
- **入口命令**：`pincontract <subcommand> [options]`
- **输出流分离**：
  - `stdout`：在 `--format json`（默认）模式下，**有且仅输出 1 个合法 UTF-8 JSON 对象**，禁止混入调试日志或进度条。
  - `stderr`：存放人类可读进度日志、警告与调试信息（受 `--verbose` / `--quiet` 控制）。
- **路径编码**：配置文件、JSON 输出与传给 `lceda-pro` 的路径均规范为 POSIX 正斜杠（`/`），避免 Windows 反斜杠在 Shell 与 JSON 中转义损坏。
- **全局参数**（所有子命令共享）：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--contract <path>` | `string` | 否 | `./pin_contract.yaml` | 上次确认同步基线文件路径 |
| `--constraints-dir <path>` | `string` | 否 | `./configs/mcu` | 芯片约束库 YAML 目录 |
| `--lceda-bin <path>` | `string` | 否 | `$env:LCEDA_PRO_BIN` 或 `PATH` 中 `lceda-pro` | 覆盖 `lceda-pro` 可执行文件路径（禁止硬编码） |
| `--format <value>` | `enum` | 否 | `json` | 输出格式：`json` \| `markdown` |
| `--output <path>` | `string` | 否 | `null` | 可选，将渲染结果同时写入指定文件（不改变零写入审计契约时仅用于显式导出报告） |
| `--verbose` | `boolean` | 否 | `false` | 输出详细诊断日志到 `stderr` |
| `--quiet` | `boolean` | 否 | `false` | 抑制非错误 `stderr` 日志 |

### 1.2 统一退出码表（Exit Codes）

所有自动化测试、验收脚本与 CI 门禁**必须**依据下表判定结果：

| 退出码 | 常量名 | 含义 | 是否允许已发生文件写入 |
| :---: | :--- | :--- | :---: |
| `0` | `OK` | 执行成功（`audit` 无超阈值告警；`sync`/`remap` Dry-Run 产出合法 Plan 或确认写入并全量验签通过；`guardrail` 判定 `ALLOW`） | 仅 `--apply --confirm` 成功时为 `true` |
| `1` | `INTERNAL_ERROR` | 未捕获内部异常 | 不保证（若在事务内须先回滚） |
| `2` | `AUDIT_FINDINGS_P0` | `audit` 检出至少 1 条达到 `--fail-on` 阈值的告警（默认 `P0`） | `false` |
| `3` | `CONFLICT_REQUIRES_RESOLUTION` | 检出三方双边异值冲突（`CONFLICT_DIVERGED`），已阻断自动覆盖等待裁决 | `false`（强制零写入） |
| `4` | `GUARDRAIL_BLOCKED` | 命中确定性护栏（锁定脚、电源/地、芯片物理非法约束等），已硬拦截 | `false`（强制零写入） |
| `5` | `NEEDS_CLARIFICATION` | 目标引脚已占用或需求欠约束，停止写入并主动追问 | `false`（强制零写入） |
| `6` | `APPLY_FAILED_ROLLED_BACK` | 写入或写后校验（CLI / ERC / PCB / 编译）失败，已 100% 原子回滚并经 SHA-256 验证 | `false`（磁盘与写前 100% 一致） |
| `7` | `ROLLBACK_FAILED_CRITICAL` | 写入失败且原子回滚 SHA-256 验签失败（最高危异常，需人工按快照恢复） | 可能不一致 |
| `10` | `INVALID_INPUT_OR_SCHEMA` | CLI 参数错误、文件不存在、或 YAML/JSON Schema 校验失败 | `false` |
| `11` | `EDA_BRIDGE_UNAVAILABLE` | `lceda-pro` 缺失、版本 `< 4.1.126`、桥接服务不可达或会话无法打开 | `false` |
| `12` | `TOOLCHAIN_UNAVAILABLE` | 固件编译/语法验证工具链不可用（且未显式指定可用替代模式） | `false` |
| `13` | `LLM_PROVIDER_ERROR` | 大模型 API 未配置、调用失败、超时或结构化输出校验失败 | `false` |

### 1.3 统一 stdout JSON 顶层包络（Response Envelope）

每个子命令在 `--format json` 下的 `stdout` 顶层结构固定如下：

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `schema_version` | `string` | 是 | 固定 `"1.0"` |
| `command` | `string` | 是 | `"audit"` \| `"sync"` \| `"remap"` \| `"guardrail"` \| `"init"` |
| `status` | `string` | 是 | `"ok"` \| `"findings"` \| `"dry_run"` \| `"applied"` \| `"blocked"` \| `"conflict"` \| `"needs_clarification"` \| `"rolled_back"` \| `"error"` |
| `exit_code` | `integer` | 是 | 与进程实际退出码完全一致 |
| `timestamp` | `string` | 是 | ISO-8601 带时区时间戳，如 `"2026-12-07T13:30:00+08:00"` |
| `duration_ms` | `integer` | 是 | 端到端墙钟耗时（毫秒，非负整数） |
| `writes_performed` | `boolean` | 是 | 本次运行是否对 `.eprj3`、固件或 `pin_contract.yaml` 产生了最终持久化修改 |
| `data` | `object` | 是 | 子命令专属业务负载（见第 2 节） |
| `error` | `object \| null` | 是 | 成功/正常 Dry-Run 时为 `null`；失败或拦截时为 `{ "code": string, "message": string, "details": object }` |

---

## 2. 子命令参数、退出码与 `data` Schema

### 2.1 `pincontract audit`（跨层语义审计，纯只读）

**用途**：联合解析 `.eprj3`/`.enet`、ESP-IDF `board_pins.h`、`pin_contract.yaml` 基线与 ESP32-S3 约束库，输出三方状态与分级告警。

**专属参数**：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--eprj3 <path>` | `string` | 否 | 取 `baseline.eprj3_path` | 覆盖 `.eprj3` 工程目录路径 |
| `--netlist <path>` | `string` | 否 | 取 `baseline.netlist_path` 或自动探测 | 指定 `.enet` 网表路径 |
| `--firmware-header <path>` | `string` | 否 | 取 `baseline.firmware_pin_header` | 覆盖 `board_pins.h` 路径 |
| `--profile <string>` | `string` | 否 | 取 `baseline.mcu.profile` | 覆盖芯片约束 profile |
| `--export-netlist` | `boolean` | 否 | `false` | 是否先通过 `lceda-pro` 在工程副本/只读会话中导出最新 `.enet` |
| `--fail-on <level>` | `enum` | 否 | `P0` | 触发退出码 `2` 的最低告警等级：`P0` \| `P1` \| `P2` \| `none` |
| `--no-llm` | `boolean` | 否 | `false` | 跳过 AI 摘要润色，仅输出纯确定性结果（CI/纯工具测试使用） |

**可能退出码**：`0`、`2`、`10`、`11`（仅 `--export-netlist` 时）、`13`（仅启用 LLM 且调用失败时）、`1`。  
**写入约束**：`writes_performed` 恒为 `false`。

**`data` 字段级 Schema**：

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `baseline_ref` | `object` | 是 | `{ "version": string, "confirmed_at": string, "mcu_designator": string, "mcu_profile": string }` |
| `summary` | `object` | 是 | `{ "total_signals": int, "aligned": int, "hw_only_changed": int, "fw_only_changed": int, "both_converged": int, "conflict_diverged": int, "orphan_hw": int, "orphan_fw": int, "p0_count": int, "p1_count": int, "p2_count": int }` |
| `signal_states` | `array<SignalState>` | 是 | 每个信号的三方比对结果 |
| `signal_states[].signal_id` | `string` | 是 | 信号唯一 ID（孤立引脚用 `"orphan:<net_or_macro>"`） |
| `signal_states[].state` | `enum` | 是 | `"ALIGNED"` \| `"HW_ONLY_CHANGED"` \| `"FW_ONLY_CHANGED"` \| `"BOTH_CONVERGED"` \| `"CONFLICT_DIVERGED"` \| `"ORPHAN_HW"` \| `"ORPHAN_FW"` |
| `signal_states[].base_pin` | `string \| null` | 是 | 基线引脚（如 `"GPIO45"`） |
| `signal_states[].hw_pin` | `string \| null` | 是 | 当前硬件网表引脚 |
| `signal_states[].fw_pin` | `string \| null` | 是 | 当前固件宏对应引脚（规范化为 `"GPIO<n>"`） |
| `signal_states[].hw_net` | `string \| null` | 是 | 当前硬件网络名 |
| `signal_states[].fw_macro` | `string \| null` | 是 | 固件宏名 |
| `findings` | `array<Finding>` | 是 | 全部检出的确定性问题列表（健康基线应为空或无 `P0`） |
| `findings[].finding_id` | `string` | 是 | 确定性哈希 ID，如 `"FND-001"` |
| `findings[].severity` | `enum` | 是 | `"P0"` \| `"P1"` \| `"P2"` |
| `findings[].category` | `enum` | 是 | `"SYNC_DRIFT"` \| `"THREE_WAY_CONFLICT"` \| `"STRAPPING_PIN"` \| `"FLASH_PSRAM_RESERVED"` \| `"USB_JTAG_CONFLICT"` \| `"ADC2_WIFI_CONFLICT"` \| `"INPUT_ONLY_OUTPUT"` \| `"BUS_TOPOLOGY"` \| `"LOCKED_PIN_VIOLATION"` \| `"POWER_NET_VIOLATION"` \| `"ORPHAN_SIGNAL"` |
| `findings[].signal_id` | `string \| null` | 是 | 关联信号 ID |
| `findings[].rule_id` | `string` | 是 | 命中的约束库或状态机规则 ID（如 `"ESP32S3_STRAPPING_PIN"`） |
| `findings[].message` | `string` | 是 | 中文问题描述 |
| `findings[].hw_anchor` | `object \| null` | 是 | `{ "file": string, "mcu_pin": string \| null, "net": string \| null, "endpoints": string[] }` |
| `findings[].fw_anchor` | `object \| null` | 是 | `{ "file": string, "macro": string \| null, "line": int \| null, "value": int \| null }` |
| `findings[].datasheet_ref` | `string \| null` | 否 | 芯片手册章节或规则来源依据 |
| `findings[].recommendation` | `string` | 是 | 修复建议 |
| `file_hashes` | `FileHashes` | 是 | `{ "contract_sha256": string, "eprj3_tree_sha256": string, "netlist_sha256": string, "firmware_header_sha256": string }` |

---

### 2.2 `pincontract sync`（硬件单边变更同步固件 & 双边冲突裁决）

**用途**：检测硬件单边换脚变更，校验新引脚安全性，生成最小侵入 `board_pins.h` Unified Diff；默认 Dry-Run，确认后应用补丁、编译校验并更新 `pin_contract.yaml`；双边异值冲突时硬阻断。

**专属参数**：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--apply` | `boolean` | 否 | `false` | 请求执行落盘修改（不传则强制 Dry-Run） |
| `--confirm` | `boolean` | 否 | `false` | 显式确认标记；非交互模式写入必须同时传 `--apply --confirm` |
| `--resolve <spec>` | `string[]` | 否 | `[]` | 可重复传参，用于裁决冲突：`<signal_id>=<use_hw\|use_fw_remap\|set_pin:GPIOx\|abort>` |
| `--verify-mode <mode>` | `enum` | 否 | `auto` | 编译校验模式：`auto`（优先 `idf_build`，无 `idf.py` 时报错除非显式选 `syntax_only`）\| `idf_build` \| `syntax_only` |
| `--verify-cmd <cmd>` | `string` | 否 | `null` | 自定义固件编译校验命令（覆盖默认命令） |
| `--export-netlist` | `boolean` | 否 | `false` | 同步前是否经 `lceda-pro` 刷新 `.enet` |

**可能退出码**：`0`、`3`（冲突未裁决）、`4`（新脚非法被拦截）、`6`（编译或写入失败且已回滚）、`7`、`10`、`11`、`12`、`1`。

**`data` 字段级 Schema**：

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `mode` | `enum` | 是 | `"dry_run"` \| `"apply"` |
| `changes` | `array<SyncChange>` | 是 | 每个非对齐信号的处置清单 |
| `changes[].signal_id` | `string` | 是 | 信号 ID |
| `changes[].state` | `enum` | 是 | 三方状态机枚举 |
| `changes[].base_pin` | `string` | 是 | 基线引脚 |
| `changes[].hw_pin` | `string` | 是 | 当前硬件引脚 |
| `changes[].fw_pin` | `string` | 是 | 当前固件引脚 |
| `changes[].action` | `enum` | 是 | `"PATCH_FW"` \| `"FAST_FORWARD_BASELINE"` \| `"BLOCK_CONFLICT"` \| `"REPORT_FW_DRIFT_ONLY"` \| `"DELEGATE_REMAP"` \| `"ABORTED"` |
| `changes[].safety_check` | `object` | 是 | `{ "passed": boolean, "decision": "ALLOW"\|"BLOCK"\|"CLARIFY", "findings": Finding[] }` |
| `conflicts` | `array<ConflictRecord>` | 是 | 双边冲突三方对照表（无冲突时为 `[]`） |
| `conflicts[].signal_id` | `string` | 是 | 冲突信号 ID |
| `conflicts[].base` | `object` | 是 | `{ "mcu_pin": string, "fw_value": int }` |
| `conflicts[].hw` | `object` | 是 | `{ "mcu_pin": string, "net": string, "endpoints": string[] }` |
| `conflicts[].fw` | `object` | 是 | `{ "file": string, "macro": string, "line": int, "value": int }` |
| `conflicts[].allowed_resolutions` | `string[]` | 是 | `["use_hw", "use_fw_remap", "set_pin:GPIOx", "abort"]` |
| `patches` | `array<FilePatch>` | 是 | 拟应用/已应用的最小侵入补丁列表 |
| `patches[].file` | `string` | 是 | 目标固件头文件相对路径 |
| `patches[].unified_diff` | `string` | 是 | 标准 Unified Diff 文本 |
| `patches[].hunks_count` | `integer` | 是 | 改动块数量 |
| `compile_verification` | `object \| null` | 是 | Dry-Run 为 `null`；Apply 为 `{ "executed": boolean, "mode": "idf_build"\|"syntax_only", "command": string, "exit_code": int, "passed": boolean, "log_excerpt": string }` |
| `snapshot` | `SnapshotStatus \| null` | 是 | Dry-Run 或阻断时为 `null`；Apply 时含快照与回滚验签状态（见 2.5） |
| `baseline_updated` | `boolean` | 是 | `pin_contract.yaml` 是否已推进 |
| `file_hashes_before` | `FileHashes` | 是 | 执行前各目标文件 SHA-256 |
| `file_hashes_after` | `FileHashes` | 是 | 执行后各目标文件 SHA-256（Dry-Run/阻断/回滚时必须与 `before` 完全一致） |

---

### 2.3 `pincontract remap`（自然语言发起的经确认单信号反向换脚）

**用途**：限定单页原理图、单信号换脚。先产出经约束库与网表验证的 Plan（带确定性 `plan_id`）；用户显式确认后，在原子快照保护下驱动 `lceda-pro` 改标号、非交互全量更新 PCB、重开检查并同步固件，任何失败 100% 回滚。

**专属参数**：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--request <text>` | `string` | 条件必填 | `null` | 自然语言换脚指令（与 `--signal` 二选一或同时提供） |
| `--signal <signal_id>` | `string` | 条件必填 | `null` | 结构化指定单个待换脚信号 ID（跳过或约束自然语言解析） |
| `--target-pin <pin>` | `string` | 否 | `"auto"` | 目标引脚（如 `"GPIO12"` 或 `"auto"` 由工具+模型从合法空闲脚挑选） |
| `--apply` | `boolean` | 否 | `false` | 执行实际写回（不传则强制 Dry-Run 仅输出 Plan） |
| `--confirm` | `boolean` | 否 | `false` | 显式确认标记，与 `--apply` 同时使用 |
| `--plan-id <id>` | `string` | `--apply` 时必填 | `null` | 绑定 Dry-Run 产出的确定性计划哈希，防止预览与写入方案漂移 |
| `--headless` | `boolean` | 否 | `false` | 透传给 `lceda-pro open --headless`（以 Phase 0 Spike 实测为准） |
| `--verify-mode <mode>` | `enum` | 否 | `auto` | 固件编译校验模式：`auto` \| `idf_build` \| `syntax_only` |

**可能退出码**：`0`、`3`、`4`、`5`（目标脚被占用或欠约束需追问）、`6`（写回/校验失败已回滚）、`7`、`10`、`11`、`12`、`13`、`1`。

**`data` 字段级 Schema**：

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `mode` | `enum` | 是 | `"dry_run"` \| `"apply"` |
| `plan_id` | `string \| null` | 是 | 规范化 `plan` 的 SHA-256 前 16 位十六进制；`BLOCK`/`CLARIFY` 时为 `null` |
| `guardrail_result` | `GuardrailData` | 是 | 确定性护栏判定结果（结构同 2.4） |
| `plan` | `object \| null` | 是 | `BLOCK`/`CLARIFY` 时为 `null`；合法时包含完整换脚方案： |
| `plan.signal_id` | `string` | 是 | 目标信号 ID（首版严格单信号） |
| `plan.from_pin` | `string` | 是 | 原 MCU 引脚（如 `"GPIO45"`） |
| `plan.to_pin` | `string` | 是 | 目标 MCU 引脚（如 `"GPIO12"`） |
| `plan.net` | `string` | 是 | 网络标号（如 `"LED_STAT"`） |
| `plan.bus` | `string` | 是 | 总线类型 |
| `plan.role` | `string` | 是 | 信号方向/角色 |
| `plan.rationale` | `string` | 是 | 选择该脚的确定性约束依据与 LLM 说明 |
| `plan.candidate_pins` | `string[]` | 是 | 确定性引擎筛出的合法空闲备选引脚清单 |
| `plan.affected_hw` | `object` | 是 | `{ "eprj3_path": string, "sheet": string, "mcu_designator": string, "net": string, "endpoints": string[] }` |
| `plan.affected_fw` | `object` | 是 | `{ "file": string, "macro": string, "old_value": int, "new_value": int, "unified_diff": string }` |
| `eda_execution` | `object \| null` | 是 | Dry-Run 或拦截时为 `null`；Apply 时记录实测闭环证据： |
| `eda_execution.lceda_version` | `string` | 是 | 实测客户端版本（如 `"4.1.126.e878aa07"`） |
| `eda_execution.session_ids` | `string[]` | 是 | 创建并销毁过的会话 ID 列表 |
| `eda_execution.steps` | `array<object>` | 是 | `[{ "name": string, "ok": boolean, "duration_ms": int, "error": string \| null }]` |
| `eda_execution.netlist_verification` | `object` | 是 | `{ "old_pin_disconnected": boolean, "new_pin_connected": boolean, "other_endpoints_unchanged": boolean, "unrelated_tracks_unchanged": boolean, "diff_summary": string }` |
| `eda_execution.erc_check` | `object` | 是 | `{ "reopened": boolean, "passed": boolean, "new_unexpected_errors": array<object>, "raw_report_path": string \| null }` |
| `eda_execution.pcb_check` | `object` | 是 | `{ "reopened": boolean, "passed": boolean, "new_unexpected_drc": array<object>, "expected_unrouted_ratsnest": array<{ "net": string, "from": string, "to": string, "label": "待布线（Expected Unrouted）" }>, "raw_report_path": string \| null }` |
| `fw_verification` | `object \| null` | 是 | `{ "patched": boolean, "mode": "idf_build"\|"syntax_only", "command": string, "exit_code": int, "passed": boolean, "log_excerpt": string }` |
| `snapshot` | `SnapshotStatus \| null` | 是 | 快照与回滚验签状态（见 2.5） |
| `baseline_updated` | `boolean` | 是 | `pin_contract.yaml` 是否已更新 |
| `file_hashes_before` | `FileHashes` | 是 | 写前文件哈希 |
| `file_hashes_after` | `FileHashes` | 是 | 写后文件哈希 |

---

### 2.4 `pincontract guardrail`（确定性非法拦截与追问校验器，纯只读）

**用途**：独立暴露与 `sync`/`remap` 完全一致的确定性二次硬拦截内核，供脚本预检、自动化护栏单测与零写入验收直接调用。

**专属参数**：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--action <type>` | `enum` | 否 | `remap` | 待校验动作：`remap` \| `sync` \| `check_pin` |
| `--signal <signal_id>` | `string` | 否 | `null` | 已有信号 ID |
| `--from-pin <pin>` | `string` | 否 | `null` | 原引脚（如 `"GPIO45"`） |
| `--to-pin <pin>` | `string` | 否 | `null` | 目标引脚（如 `"GPIO0"`） |
| `--net <net_name>` | `string` | 否 | `null` | 网络名（如 `"GND"` / `"3V3"`） |
| `--bus <bus>` | `string` | 否 | `null` | 总线类型 |
| `--role <role>` | `string` | 否 | `null` | 信号角色（如 `"OUTPUT"`） |

**可能退出码**：`0`（`ALLOW`）、`4`（`BLOCK`）、`5`（`CLARIFY`）、`10`、`1`。  
**写入约束**：`writes_performed` 恒为 `false`。

**`data` 字段级 Schema（`GuardrailData`）**：

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `decision` | `enum` | 是 | `"ALLOW"` \| `"BLOCK"` \| `"CLARIFY"` |
| `evaluated_target` | `object` | 是 | `{ "action": string, "signal_id": string \| null, "from_pin": string \| null, "to_pin": string \| null, "net": string \| null, "role": string \| null }` |
| `blocked_by` | `array<object>` | 是 | `ALLOW` 时为 `[]`；每项含 `{ "rule_id": string, "severity": "P0"\|"P1", "category": string, "source": "pin_contract.locked_pins"\|"power_ground_net"\|"mcu_constraints"\|"three_way_conflict"\|"pin_occupied"\|"underspecified", "message": string, "datasheet_ref": string \| null }` |
| `alternatives` | `array<object>` | 是 | 合法备选安全脚清单：`[{ "mcu_pin": string, "gpio_num": int, "reason": string, "caveats": string[] }]` |
| `clarification_questions` | `array<object>` | 是 | `CLARIFY` 时非空：`[{ "question_id": string, "prompt": string, "options": string[] }]` |
| `file_hashes` | `FileHashes` | 是 | 零写入自证哈希 |

---

### 2.5 辅助子命令与复用对象定义

#### `pincontract init`（对应 PRD Story 1，基线初始化）
- **参数**：`--eprj3 <path>`（必填）、`--firmware-header <path>`（必填）、`--mcu-designator <U1>`（默认 `U1`）、`--profile <string>`（必填，如 `esp32_s3_n16r8`）、`--output <path>`（默认 `./pin_contract.yaml`）、`--force`（默认 `false`，已有基线时不覆盖）。
- **`data` 字段**：`contract_path`、`signals_bound`（int）、`unmatched_hw_pins`（string[]）、`unmatched_fw_macros`（string[]）、`baseline_hashes`（`FileHashes`）。

#### 复用对象 `SnapshotStatus`
```json
{
  "snapshot_id": "20261207T053000Z_remap_a1b2c3d4",
  "snapshot_dir": ".pincontract_snapshots/20261207T053000Z_remap_a1b2c3d4",
  "created_at": "2026-12-07T13:30:00+08:00",
  "status": "COMMITTED",
  "rolled_back": false,
  "rollback_verified": null,
  "mismatch_files": []
}
```
> `status` 枚举：`"CREATED"` \| `"COMMITTED"` \| `"ROLLED_BACK"` \| `"ROLLBACK_FAILED"`。当 `rolled_back` 为 `true` 时，`rollback_verified` 必须为 `boolean`（逐文件 SHA-256 校验结果）。

---

## 3. `pin_contract.yaml` 完整 Schema（v1.0）

`pin_contract.yaml` 是原理图、PCB 与固件之间的**上次确认同步基线（Last-Confirmed Baseline）**，必须纳入 Git 版本管理。

### 3.1 字段规范

| 路径 | 类型 | 必填 | 约束 / 说明 |
| :--- | :--- | :---: | :--- |
| `version` | `string` | 是 | Schema 版本号，当前固定 `"1.0"` |
| `baseline` | `object` | 是 | 上次确认同步基线元数据 |
| `baseline.confirmed_at` | `string` | 是 | ISO-8601 带时区时间戳，如 `"2026-12-07T12:00:00+08:00"` |
| `baseline.confirmed_by` | `string` | 是 | 确认来源标识，如 `"init"` / `"cli:sync"` / `"cli:remap"` |
| `baseline.eprj3_path` | `string` | 是 | 相对路径（POSIX `/`），指向 `.eprj3` 工程目录 |
| `baseline.netlist_path` | `string \| null` | 否 | 相对路径，指定 `.enet` 文件；为 `null` 时从 `eprj3_path` 自动发现 |
| `baseline.firmware_pin_header` | `string` | 是 | 相对路径，指向 ESP-IDF `board_pins.h` |
| `baseline.firmware_project_dir` | `string \| null` | 否 | 相对路径，指向含 `CMakeLists.txt` 的 ESP-IDF 工程根目录 |
| `baseline.hashes` | `object` | 是 | 上次确认时的基准哈希集合（全小写 64 位 SHA-256） |
| `baseline.hashes.eprj3_tree_sha256` | `string` | 是 | `.eprj3` 目录树规范化聚合 SHA-256（匹配 `^[0-9a-f]{64}$`） |
| `baseline.hashes.netlist_sha256` | `string` | 是 | `.enet` 规范化内容 SHA-256 |
| `baseline.hashes.firmware_header_sha256` | `string` | 是 | `board_pins.h` 规范化内容 SHA-256 |
| `baseline.hashes.contract_content_sha256` | `string` | 否 | 排除 `baseline.hashes` 与 `confirmed_at` 后的规范化 JSON SHA-256 |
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
| `signals[].hw` | `object` | 是 | 硬件侧绑定信息 |
| `signals[].hw.mcu_pin` | `string` | 是 | 规范化引脚名，匹配 `^GPIO[0-9]+$` |
| `signals[].hw.pad_number` | `string \| null` | 否 | 模组/封装物理焊盘号（如 `"39"`） |
| `signals[].hw.net` | `string` | 是 | 原理图网络标号（非空） |
| `signals[].hw.endpoints` | `array<string>` | 是 | 字典序排序的对端器件引脚列表，格式 `<Designator>.<Pin>`，如 `["D1.A", "R8.1"]` |
| `signals[].hw.sheet` | `string` | 否 | 单页原理图页名，默认 `"Sheet1"` |
| `signals[].fw` | `object` | 是 | 固件侧绑定信息 |
| `signals[].fw.file` | `string` | 是 | 固件头文件相对路径 |
| `signals[].fw.macro` | `string` | 是 | C 宏标识符（正则 `^[A-Z][A-Z0-9_]*$`） |
| `signals[].fw.value` | `integer` | 是 | GPIO 编号（与 `hw.mcu_pin` 数字部分对应） |
| `signals[].fw.style` | `enum` | 否 | `"integer"`（默认，如 `45`）\| `"gpio_num_enum"`（如 `GPIO_NUM_45`） |
| `signals[].constraints` | `object` | 否 | 信号级附加约束：`{ "voltage_domain": string, "pullup_required": boolean, "adc_required": boolean, "allow_strapping": boolean, "locked": boolean }` |

### 3.2 规范化 SHA-256 哈希算法约定（所有车道必须一致）
1. **单文件哈希**（`firmware_header_sha256`、`netlist_sha256`、`contract_sha256`）：
   - 文本文件以原始字节读取后，将 `\r\n` 规范化为 `\n`，计算标准 SHA-256 并输出 64 位小写十六进制字符串（消除 Windows CRLF 差异导致的误报）。
2. **`.eprj3` 目录树聚合哈希**（`eprj3_tree_sha256`）：
   - 递归遍历 `.eprj3` 目录，忽略 `*.bak`、`.DS_Store`、`Thumbs.db` 及隐藏缓存目录。
   - 按相对路径 POSIX 字符串 UTF-8 字典序升序排列，对每个文件逐行拼装 `<rel_posix_path>\0<file_sha256>\n`，对整段清单字节流取 SHA-256。
3. **零写入与回滚断言标准**：
   - 非法拦截/Dry-Run 前后，上述全部 4 项哈希必须逐位相等；
   - 原子回滚前后，事务 `manifest.json` 记录的逐文件原始字节 SHA-256 必须 100% 逐文件相等。

### 3.3 示例（合规最小样例）
```yaml
version: "1.0"
baseline:
  confirmed_at: "2026-12-07T12:00:00+08:00"
  confirmed_by: "init"
  eprj3_path: "examples/esp32s3-demo/hardware/esp32s3-demo.eprj3"
  netlist_path: "examples/esp32s3-demo/hardware/esp32s3-demo.eprj3/netlist.enet"
  firmware_pin_header: "examples/esp32s3-demo/firmware/main/board_pins.h"
  firmware_project_dir: "examples/esp32s3-demo/firmware"
  hashes:
    eprj3_tree_sha256: "0000000000000000000000000000000000000000000000000000000000000000"
    netlist_sha256: "0000000000000000000000000000000000000000000000000000000000000000"
    firmware_header_sha256: "0000000000000000000000000000000000000000000000000000000000000000"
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
      file: "examples/esp32s3-demo/firmware/main/board_pins.h"
      macro: "PIN_STATUS_LED"
      value: 45
      style: "integer"
    constraints:
      voltage_domain: "3V3"
```

---

## 4. ESP32-S3 约束库 YAML Schema（`configs/mcu/*.yaml`）

首版内置两个 profile：`esp32_s3_generic`（通用芯片级规则）与 `esp32_s3_n16r8`（继承通用规则并叠加 Octal PSRAM 占用 GPIO35~37）。所有规则必须标注数据手册章节与严重级别。

### 4.1 顶层结构规范

| 路径 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `version` | `string` | 是 | Schema 版本，固定 `"1.0"` |
| `profile` | `string` | 是 | 唯一 profile ID（与文件名一致，如 `"esp32_s3_n16r8"`） |
| `family` | `string` | 是 | 芯片家族，首版固定 `"ESP32-S3"` |
| `extends` | `string \| null` | 否 | 父 profile 名称（如 `"esp32_s3_generic"`）；加载器按 `pins` 键级深合并、`default_locked_pins` / `rules` 按 `rule_id`/`mcu_pin` 覆盖合并 |
| `datasheet_ref` | `object` | 是 | `{ "document": string, "version": string, "url": string }` |
| `power_ground_nets` | `object` | 是 | 电源/地网络硬拦截定义 |
| `power_ground_nets.rule_id` | `string` | 是 | 固定 `"ESP32S3_POWER_GROUND_LOCKED"` |
| `power_ground_nets.severity` | `enum` | 是 | 固定 `"P0"` |
| `power_ground_nets.protected_patterns` | `array<string>` | 是 | 不区分大小写的正则列表，至少覆盖 `GND`、`AGND`、`DGND`、`3V3`、`3.3V`、`5V`、`VBUS`、`VCC`、`VDD`、`VBAT` |
| `default_locked_pins` | `array<LockedPinRule>` | 是 | 芯片/模组级默认锁定或禁止分配引脚 |
| `default_locked_pins[].mcu_pin` | `string` | 是 | 引脚名（如 `"GPIO35"`） |
| `default_locked_pins[].category` | `enum` | 是 | `"STRAPPING_PIN"` \| `"FLASH_PSRAM_RESERVED"` \| `"USB_JTAG_CONFLICT"` \| `"UNAVAILABLE_PIN"` |
| `default_locked_pins[].rule_id` | `string` | 是 | 规则 ID |
| `default_locked_pins[].severity` | `enum` | 是 | `"P0"` \| `"P1"` |
| `default_locked_pins[].guardrail_action` | `enum` | 是 | `"BLOCK"` \| `"WARN"` \| `"CLARIFY"` |
| `default_locked_pins[].overridable` | `boolean` | 是 | 是否允许用户在 `signal.constraints` 中显式豁免（Flash/PSRAM 为 `false`） |
| `default_locked_pins[].reason` | `string` | 是 | 中文工程原因说明 |
| `default_locked_pins[].datasheet_section` | `string` | 是 | 数据手册章节号 |
| `pins` | `map<string, PinSpec>` | 是 | **复用矩阵与单脚能力表**（Key 为 `"GPIO0"` .. `"GPIO48"`） |
| `rules` | `array<AuditRuleSpec>` | 是 | 跨引脚/外设级确定性规则清单（见 4.3） |

### 4.2 复用矩阵单脚对象 `PinSpec` Schema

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
| `peripheral_matrix` | `object` | 是 | 表达 ESP32-S3 GPIO 交换矩阵外设复用能力：`{ "i2c_capable": boolean, "spi_capable": boolean, "uart_capable": boolean, "pwm_capable": boolean, "rtc_gpio": boolean, "fixed_functions": string[] }` |
| `safe_candidate` | `boolean` | 是 | `remap --target-pin auto` 是否允许优先推荐该脚（Strapping / Flash / PSRAM / USB JTAG / 不可用脚必须为 `false`） |
| `notes` | `string` | 否 | 补充说明 |

### 4.3 规则表 `AuditRuleSpec` Schema（必须内置的核心 `rule_id`）

每条 `rules[]` 包含：`rule_id`（必填）、`category`（必填）、`severity`（`"P0"|"P1"|"P2"`）、`guardrail_action`（`"BLOCK"|"WARN"|"CLARIFY"`）、`condition`（结构化匹配条件对象，如 `{ "requires_wifi": true, "adc_unit": "ADC2" }`）、`message_template`（必填）、`datasheet_section`（必填）。

首版必须定义的标准 `rule_id` 清单：
- `ESP32S3_LOCKED_PIN`（`P0` / `BLOCK`）— 命中 `pin_contract.yaml` 的 `locked_pins`
- `ESP32S3_POWER_GROUND_LOCKED`（`P0` / `BLOCK`）— 命中电源/地网络保护列表
- `ESP32S3_SPI_FLASH_RESERVED`（`P0` / `BLOCK`）— GPIO26~32（SPI0/1 内部 Flash）
- `ESP32S3_OCTAL_PSRAM_RESERVED`（`P0` / `BLOCK`）— `esp32_s3_n16r8` 的 GPIO35~37（Octal PSRAM）
- `ESP32S3_PIN_UNAVAILABLE`（`P0` / `BLOCK`）— 芯片不存在或模组未引出引脚（如 GPIO22~25）
- `ESP32S3_INPUT_ONLY_AS_OUTPUT`（`P0` / `BLOCK`）— 将输出/双向角色分配至 `directions == ["INPUT"]` 引脚
- `ESP32S3_STRAPPING_PIN`（`P0` / `BLOCK` 或经显式 `allow_strapping` 降级）— GPIO0 / GPIO3 / GPIO45 / GPIO46
- `ESP32S3_USB_JTAG_CONFLICT`（`P1` / `CLARIFY`；若列入 `locked_pins` 则升级为 `P0` / `BLOCK`）— GPIO19 / GPIO20
- `ESP32S3_ADC2_WIFI_CONFLICT`（`P0` 或 `P1` 视 `adc_required && wifi_enabled`）— Wi-Fi 启用时占用 ADC2（GPIO11~20）作模拟采集
- `BUS_I2C_MISSING_PULLUP`（`P1` / `WARN`）— I2C SDA/SCL 网络未检测到上拉电阻至 `3V3`/`VCC`
- `BUS_UART_TX_TX_SWAP`（`P0` / `WARN`）— UART 对端存在 TX-TX 或 RX-RX 错接

---

## 5. `lceda-pro` 4.1.126+ 桥接协议

> **实测版本依据**：本协议命令面已对照本机安装的 `JLCEDA Pro 4.1.126.e878aa07`（`lceda-pro --help` 与子命令 `--help`）核验；编辑器内部扩展 API 的具体调用方法名与非交互全量更新 PCB 的 DRC 行为，须由 **Phase 0 Day 1 Spike** 实测确认并回填附录，**不得凭记忆臆造**。

### 5.1 环境与 Windows 调用规范（高危避坑铁律）
1. **可执行文件定位**：优先读 `--lceda-bin`，其次读环境变量 `LCEDA_PRO_BIN`，最后从 `PATH` 查找 `lceda-pro`。严禁在代码中硬编码本机路径。
2. **PowerShell stdout 捕获陷阱**：`lceda-pro.exe` 是 Windows GUI/Electron 可执行程序，PowerShell 中直接使用 `$x = & lceda-pro ...` 会得到**空字符串**。
   - Python 桥接层必须使用 `subprocess.run([bin_path, ...], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", timeout=...)`。
   - PowerShell 脚本必须通过 `| Out-String` 或 `Start-Process -Wait -RedirectStandardOutput` 捕获。
3. **JS 注入长度限制**：`lceda-pro invoke` 严禁将长脚本拼在 `--code` 中（Windows 命令行上限约 32 KB 会触发 `ENAMETOOLONG` 且无 JSON 包络）；**统一使用 `--code-file <path/to/script.js>`**，参数通过 `--args '<json_object>'` 传入，JS 内经 `__CLI__.args` 读取。
4. **`ok: true` 非业务成功铁律**：`lceda-pro invoke` 外层返回 `ok: true` 且退出码 `0` **仅代表 JS 片段执行完成，不代表 EDA 业务操作成功**。
   - 所有桥接 JS 脚本必须遵守统一返回协议：`return { success: true, op: "<op_name>", data: { ... } }`；
   - 任意业务校验不满足时，JS 脚本必须显式 `throw new Error(JSON.stringify({ code: "<ERR_CODE>", message: "..." }))`；
   - Python 桥接器必须**双重校验**：外层 `envelope.ok == true` **且** 业务载荷 `result.success == true`。
5. **`.eprj3` 双向同步特性**：`open` 打开的 `.eprj3` 目录与编辑器处于双向同步状态（磁盘改动自动重载、编辑器保存自动落盘）。因此**回滚前必须先彻底销毁编辑器会话**，否则编辑器可能把内存脏状态重新写回磁盘覆盖快照！

### 5.2 标准命令序列（Bridge Command Protocol）

| 步骤 | `lceda-pro` 命令 | 参数要点 | 用途与断言 |
| :---: | :--- | :--- | :--- |
| **1. 探活** | `lceda-pro doctor` | 无 | 探测本地桥接服务可用性与客户端版本（断言 `>= 4.1.126`） |
| **2. 开会话** | `lceda-pro open` | `--path <posix_eprj3_path>`（可选 `--headless true`，视 Phase 0 实测支持度） | 打开**工程副本**并获取 `session_id` |
| **3. 业务调用** | `lceda-pro invoke` | `--session <id> --code-file <script.js> --args '<json>' --timeout <ms>` | 执行 4 类原子脚本（默认 `timeout=60000`）：<br>• `scripts/lceda_js/export_netlist.js`（导出最新 `.enet` 与网络端点）<br>• `scripts/lceda_js/remap_netlabel.js`（修改单页原理图目标引脚网络标号）<br>• `scripts/lceda_js/update_pcb_and_save.js`（非交互全量更新 PCB 并保存落盘）<br>• `scripts/lceda_js/run_native_checks.js`（复跑原生 ERC 与 PCB DRC 检查，提取飞线与错误清单） |
| **4. 格式校验** | `lceda-pro format validate` | `<file_path>`（按 `format validate --help`） | 可选：写后对修改过的 `.esch2`/`.epcb2` 做静态格式校验 |
| **5. 关会话** | `lceda-pro session close` | `--session <id> --destroy true` | **必须传 `--destroy true`** 并置于 `finally` 块中，防止每次调用泄漏编辑器窗口进程 |
| **6. 强杀兜底** | `lceda-pro session abort` | `--session <id>` | 仅当 `invoke` 超时（`REQUEST_TIMEOUT`，编辑器内 JS 可能仍在运行）或 `session close` 失败时调用，确保彻底释放窗口与锁 |

> **重开验收硬流程（`remap` 专用）**：修改与保存完成后，必须先 `session close --destroy true` 彻底关闭会话，再重新 `open` 修改后的 `.eprj3` 并运行 `export_netlist.js` + `run_native_checks.js`，防止内存缓存掩盖落盘缺陷。

### 5.3 桥接失败上报协议（Bridge Error Payload）

当任意一步失败时，桥接层必须向上层抛出/返回结构化 `BridgeError`：

| 字段名 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `bridge_error_code` | `enum` | 是 | `"LCEDA_NOT_FOUND"` \| `"LCEDA_VERSION_UNSUPPORTED"` \| `"BRIDGE_UNREACHABLE"` \| `"SESSION_OPEN_FAILED"` \| `"INVOKE_EXECUTION_ERROR"` \| `"INVOKE_BUSINESS_FAILED"` \| `"INVOKE_TIMEOUT"` \| `"REOPEN_CHECK_FAILED"` \| `"SESSION_CLOSE_FAILED"` |
| `stage` | `string` | 是 | 失败阶段名，如 `"doctor"` / `"open"` / `"remap_netlabel"` / `"update_pcb"` / `"reopen_checks"` |
| `command_argv` | `string[]` | 是 | 实际执行命令参数数组（脱敏） |
| `process_exit_code` | `integer \| null` | 是 | 子进程退出码 |
| `raw_envelope` | `object \| null` | 是 | `lceda-pro` 返回的原始 JSON（若无法解析则为 `null`） |
| `execution_state` | `string \| null` | 否 | 超时场景下从 `error.cause.executionState` 提取的执行态 |
| `session_cleaned_up` | `boolean` | 是 | 对应会话是否已确认关闭/销毁 |
| `message` | `string` | 是 | 人类可读中文故障说明 |

### 5.4 快照与原子回滚落盘协议

- **落盘位置**：工作区根目录 `.pincontract_snapshots/`（已加入 `.gitignore`，严禁入库）。
- **单次事务目录**：`.pincontract_snapshots/<YYYYMMDDTHHMMSSZ>_<command>_<8位随机hex>/`
- **目录结构**：
  ```text
  .pincontract_snapshots/20261207T053000Z_remap_a1b2c3d4/
  ├── manifest.json            # 事务元数据、目标路径映射、逐文件 SHA-256 与状态机
  ├── eprj3_backup/            # 目标 .eprj3 目录完整深拷贝
  ├── firmware_backup/         # 受影响固件头文件（或固件目录）完整拷贝
  └── contract_backup/
      └── pin_contract.yaml    # 写前基线文件备份
  ```
- **`manifest.json` 必填字段**：`schema_version` (`"1.0"`)、`snapshot_id`、`command`、`created_at`、`status` (`"CREATED"|"COMMITTED"|"ROLLED_BACK"|"ROLLBACK_FAILED"`)、`targets`（`eprj3_path` / `firmware_header_path` / `contract_path`）、`files`（`[{ "scope": "eprj3"|"firmware"|"contract", "rel_path": string, "sha256": string, "size_bytes": int }]`）。
- **回滚铁律顺序**：
  1. 销毁所有关联 `lceda-pro` 会话（`session close --destroy true` → 失败则 `session abort`）；
  2. 删除目标 `.eprj3` 中本次执行新产生的多余文件，再用 `*_backup/` 完整覆写恢复；
  3. 逐文件重算 SHA-256 并与 `manifest.json.files` 全量比对；
  4. 100% 匹配 → 更新 `manifest.json.status = "ROLLED_BACK"`，CLI 返回退出码 `6`；任意失配 → 更新为 `"ROLLBACK_FAILED"`，记录 `mismatch_files`，CLI 返回退出码 `7`。

---

## 6. `include/` 固件头文件宏约定与补丁规范

1. **支持解析的 ESP-IDF 引脚宏格式**（位于 `board_pins.h`）：
   - 整型宏：`#define PIN_STATUS_LED 45`（支持任意空格/Tab 对齐与行尾 `// ...`、`/* ... */` 注释）
   - 枚举宏：`#define PIN_STATUS_LED GPIO_NUM_45`（及带括号写法 `#define PIN_STATUS_LED (45)` / `(GPIO_NUM_45)`）
2. **最小侵入补丁约束**：
   - 补丁生成器**仅替换目标宏行内的引脚编号 token**，并保持该宏原有 `style`（原为 `GPIO_NUM_45` 则改为 `GPIO_NUM_12`，原为 `45` 则改为 `12`）；
   - 严禁重排其他宏、修改缩进空白、删除注释或改动条件编译块（`#ifdef`）；
   - 必须输出标准 Unified Diff（`--- a/<path>` / `+++ b/<path>`），并经语法/编译验证通过后才推进基线。

---

## 7. AI 编排层 Tool Calling 接口边界

AI Agent 编排层只能通过下表声明的确定性工具函数与系统交互：

| 工具名 | 只读/写入 | 入参摘要 | 返回摘要 | 护栏约束 |
| :--- | :---: | :--- | :--- | :--- |
| `tool_load_contract_and_state` | 只读 | `contract_path`, `export_netlist` | 三方状态表、`FileHashes`、芯片 profile | 无写权限 |
| `tool_run_semantic_audit` | 只读 | `contract_path`, `constraints_dir` | 确定性 `Finding[]` 与 `summary` | 无写权限 |
| `tool_list_safe_candidate_pins` | 只读 | `contract_path`, `signal_id`, `role`, `bus` | 合法空闲 `PinSpec[]` 及避坑依据 | 自动过滤锁定脚、已占脚与 P0 禁忌脚 |
| `tool_evaluate_guardrail` | 只读 | `action`, `signal_id`, `from_pin`, `to_pin`, `net`, `role` | `GuardrailData`（`ALLOW`/`BLOCK`/`CLARIFY`） | 不可绕过 |
| `tool_plan_firmware_patch` | 只读 | `contract_path`, `changes[]` | 最小侵入 `Unified Diff` 预览 | 仅生成内存 Diff，不写盘 |
| `tool_plan_remap` | 只读 | `contract_path`, `signal_id`, `to_pin` | 结构化 `plan` + 确定性 `plan_id` | 先调 `tool_evaluate_guardrail`，非 `ALLOW` 拒出 Plan |
| `tool_execute_sync_apply` | **写入** | `contract_path`, `resolutions[]`, `confirm=true` | `sync` Apply 完整结果与验签 | 强制二次护栏 + 快照 + 编译验签 + 失败回滚 |
| `tool_execute_remap_apply` | **写入** | `contract_path`, `plan_id`, `confirm=true` | `remap` Apply 完整结果与重开验签 | 强制 `plan_id` 一致性校验 + 二次护栏 + 快照 + 重开 ERC/PCB 验收 + 失败回滚 |

---

## 8. 附录：Phase 0 Spike 待实测回填项（TODO）

以下细节在 Phase 0 Day 1 Spike 跑通前**禁止凭猜测写死**，Spike 完成后由对应车道回填本节：
- [ ] `lceda-pro open --headless true` 在 4.1.126 上对非交互全量更新 PCB 与 ERC/PCB 检查的完整支持情况；
- [ ] `export_netlist.js`、`remap_netlabel.js`、`update_pcb_and_save.js`、`run_native_checks.js` 经 `lceda-pro doc api` 核实的精确内部 API 签名；
- [ ] 非交互全量更新 PCB 后，旧引脚已有铜皮/走线的真实 DRC 表现及预期飞线在检查报告 JSON 中的精确字段路径。
