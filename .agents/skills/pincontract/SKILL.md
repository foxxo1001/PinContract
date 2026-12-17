---
name: pincontract
description: PinContract 引脚契约工具（嘉立创EDA .eprj3 + ESP-IDF）。用于：审计原理图网表与 board_pins.h 的引脚一致性并查 ESP32-S3 芯片暗坑（Strapping / Flash / PSRAM / USB / ADC2、I2C 上拉、UART 错接）；硬件改脚后生成固件补丁并同步基线；把单个信号安全换到合法空闲 GPIO（先出 Plan，确认后经 lceda-pro 写回、重开校验、失败原子回滚）；非法请求零写入。触发词：引脚契约、pin contract、换脚、改脚、remap、同步固件、audit 引脚、lceda-pro、ESP32-S3 引脚检查。Use when auditing or re-pinning an EasyEDA Pro (.eprj3) project against ESP-IDF firmware.
---
## 这是什么

PinContract 是面向嘉立创EDA专业版（`.eprj3` + `lceda-pro` 4.1.126+）与 ESP-IDF 固件的软硬联动「引脚契约」确定性工具（`INTERFACES schema_version 1.0`，文档 v1.2）。
**我只调用 `pincontract` 工具脚本，不自己改文件**：听懂人话、解释结果、向用户追问与确认由我完成；网表解析、规则校验、补丁、Plan、EDA 写回、快照回滚全部由工具完成。

## 何时用 / 何时不用

- **用**：用户给出 `.eprj3` 工程 + ESP-IDF 固件，要求 (a) 体检引脚一致性/芯片暗坑；(b) 硬件改脚后同步 `board_pins.h`；(c) 把某个信号换到另一个 GPIO；(d) 写入前做护栏预检；(e) 初始化 `pin_contract.yaml`。
- **不用**：STM32/CubeMX；多页原理图跨页写回；PCB 布线（换脚后**不承诺布线**）；`.eprj2` 或在线工程；从零生成整板；MCP 封装（V2）。

## 前置环境自检

| 检查 | 命令 | 通过判据 | 不通过时 |
| :--- | :--- | :--- | :--- |
| EDA 桥接 | `lceda-pro doctor` | `connected == true`，`bridgeVersion` `>= 4.1.126` | 只读 `audit`（不带 `--export-netlist`）仍可跑；写入类流程停止并告知用户 |
| 工具可执行 | `pincontract --help` | 退出码 `0`（默认/JSON 调用下唯一非 JSON 输出） | 安装/修复 `pincontract` 包后再继续 |
| 可执行文件注入 | `$LCEDA_PRO_BIN`（或 `--lceda-bin`） | 存在且为 `lceda-pro` | 禁止硬编码路径 |
| Python | `python --version` | `>= 3.11` | — |
| 工程副本 | 我确认工作目录是**副本** | 原件样本哈希不动 | 先复制再跑任何写入类脚本 |

## 工具脚本速查表

| 脚本 | 用途 | 读写性质 | 关键退出码 |
| :--- | :--- | :--- | :--- |
| `pincontract init` | 从工程+固件生成初始 `pin_contract.yaml` | 写（仅新建/覆写基线） | `0`/`6`/`7`/`10`/`1` |
| `pincontract audit` | 三方状态 + 芯片/总线语义审计 | 只读 | `0`/`2`/`10`/`11`/`1` |
| `pincontract guardrail` | 确定性护栏预检与合法候选脚 | 只读 | `0`/`4`/`5`/`10`/`1` |
| `pincontract sync` | 硬件单边变更 → 固件补丁+基线；冲突裁决 | Dry-Run 只读 / `--apply --confirm` 写 | `0`/`3`/`4`/`5`/`6`/`7`/`8`/`10`/`11`/`12`/`1` |
| `pincontract remap` | 单信号换脚：预览出 Plan / 确认后写回+校验+回滚 | 预览写计划缓存 / 执行模式写 | `0`/`3`/`4`/`5`/`6`/`7`/`10`/`11`/`12`/`1` |
| `scripts/phase0_repin_spike.py` | Phase 0 回归演示（555 样本，仅开发验收） | 写副本工程 | `0`/`1`/`2` |

## 标准工作流

| 步骤 | 宿主动作 | 调用（示意，`<contract>` = `pin_contract.yaml` 路径） | 看哪些字段 | 分支 |
| :-: | :--- | :--- | :--- | :--- |
| **W0 自检** | 跑前置环境自检 | `lceda-pro doctor`、`pincontract --help` | `connected`、`bridgeVersion` | 任一不通过 → 不进写入类步骤 |
| **W1 初始化基线** | 首次没有契约文件时 | `pincontract init --eprj3 <入口.eprj3> --firmware-header <board_pins.h> --profile <profile> [--output ./pin_contract.yaml]` | `data.contract_path`、`data.signals_bound`、`unmatched_hw_pins[]`、`unmatched_fw_macros[]`、`writes_performed` | `Exit 10 CONTRACT_ALREADY_EXISTS` → 不加 `--force`，转 W2；`Exit 1` 核对 `cleanup_verified`；`Exit 7` 停止并提示人工清理 |
| **W2 审计** | 体检 | `pincontract audit --contract <contract> [--fail-on P0\|P1\|P2\|none]` | `data.summary`、`signal_states[].state`、`findings[].{severity,category,rule_id,hw_anchor,fw_anchor,recommendation}`、`writes_performed == false` | `Exit 0` 无超阈值告警；`Exit 2` 逐条解释（P0 优先） |
| **W3 护栏预检** | 把用户意图转成结构化参数 | `pincontract guardrail --contract <contract> --action remap --signal <id> [--to-pin GPIOx\|auto]`；或 `--action check_pin --to-pin GPIOx [--net <net>]` | `decision`、`blocked_by[]`、`alternatives[]`、`clarification_questions[]` | `ALLOW` → W5；`BLOCK`(4) 解释并只给 `alternatives[]`，**不绕过**；`CLARIFY`(5) 用问题追问 |
| **W4 硬件改脚同步固件** | 先 Dry-Run | `pincontract sync --contract <contract> [--verify-mode ...]` | `changes[].action`、`patches[].unified_diff`、`conflicts[]` | `Exit 0 dry_run` → 展示 Diff，用户同意后 `sync --apply --confirm`；`Exit 3` → 展示三方对照，用户四选一后 `--resolve <id>=<...>` 重跑；`Exit 4/5` 解释/追问 |
| **W5 换脚预览** | 原话转成 `--signal`/`--target-pin`，原话放 `--request` | `pincontract remap --contract <contract> --signal <id> --target-pin <GPIOx\|auto> [--request "<原话>"]` | `data.plan.{from_pin,to_pin,rationale,candidate_pins,affected_hw,affected_fw.unified_diff}`、`plan_id`、`guardrail_result.decision` | `Exit 0 dry_run` → 向用户逐项展示 Plan；`Exit 3` 先走 W4；`Exit 4/5` 同 W3 |
| **W6 换脚执行** | 用户显式确认后执行；固定带 `--headless` | `pincontract remap --contract <contract> --apply --confirm --plan-id <id> --headless [--verify-mode ...]` | `eda_execution.netlist_verification.*`、`pcb_check.expected_unrouted_ratsnest[]`（`label == "待布线（Expected Unrouted）"`）、`{erc_check,pcb_check}.passed`、`fw_verification.passed`、`snapshot.status`、`baseline_updated` | `Exit 0 applied` → 汇报证据；`Exit 6` → 已回滚，解释根因后回 W5；`Exit 7` → **停止**，人工恢复；`Exit 10 STALE_PLAN_INPUT_CHANGED`/`PLAN_TAMPERED` → 回 W5 重新预览 |
| **W7 Phase 0 回归演示** | 仅开发/验收 | `python scripts/phase0_repin_spike.py --mode full --sample-dir <555 样本根>` | `SUMMARY.json` 的 `stages.criteria` 12 项全 `true` | 只针对固化 555 样本，**不用于用户工程** |

## 安全规则（硬性）

| # | 规则 | 为什么（已验证事实/契约来源） |
| :-: | :--- | :--- |
| **R1 默认 Dry-Run** | `sync` / `remap` 不带 `--apply --confirm`（`remap` 还需 `--plan-id`）的任何调用都**不写**受保护制品；先把 Plan / Unified Diff 给用户看。唯一例外：`pincontract init` 新建一个**尚不存在**的基线文件（目标已存在即 `Exit 10 CONTRACT_ALREADY_EXISTS`，绝不覆盖），它不经 `--apply --confirm`，但受 R2 的原子写 + 失败清理约束 | INTERFACES §1.2 退出码表"允许写入条件"（仅两类显式写入：`sync`/`remap --apply --confirm`、`init` 写出基线）与 §2.5；PRD §1 / §5.3 |
| **R2 写前快照** | `sync` / `remap` 的 `--apply --confirm` 与 `init --force --confirm` 覆写模式，执行前工具自动在 `.pincontract_snapshots/<id>/` 建带逐文件 SHA-256 清单的快照；宿主执行后把 `data.snapshot.snapshot_dir` 告知用户。例外：`init` 新建模式没有既有基线可快照（`snapshot: null`），改由**临时文件 + 同目录原子 rename + 失败清理**保证不留半成品（§4.1） | INTERFACES §5.4、§2.5（`init` 新建）；Phase 0 §8 |
| **R3 非法零写入** | `Exit 3/4/5` = 工具已拒绝；宿主**不得换参数重试以绕过**（只能改用 `alternatives[]` 中用户明确选择的合法脚）；每次核对 `writes_performed == false`，并按 §3.5 **分型**核对哈希——`audit`/`guardrail`（Raw 型）比全部 6 个字段相等；`sync`/`remap`（Post 型）比共有 5 个度量字段相等且 `integrity_anomalies == []`；**不得**要求两个对象整体相等 | INTERFACES §1.3 组合矩阵、§2.5 两型摘要；PRD §6 指标 3 |
| **R4 失败回滚** | `Exit 6` = 已 100% 原子回滚（`snapshot.rollback_verified == true`），可修正后从预览重来；`Exit 7` = 回滚失败 → **停止一切写入**，提示用户按 `snapshot_dir` 与 `integrity_anomalies` 人工恢复，保留现场（`init` 新建的 `Exit 7` 没有快照，按 `integrity_anomalies` 指向的残留路径清理） | INTERFACES §5.4 回滚顺序；Phase 0 §8 |
| **R5 只在副本上跑、不手写坐标、只经工具写 EDA** | 所有写入类脚本只在工程副本上运行；不手写/拼接 EDA 坐标；`lceda-pro` 的写操作只由工具发起 | `AGENTS.md §4.1.1/4.1.2`；Phase 0 坑 1/4/5/6 |

## 退出码与状态解读

| 退出码 | 常量名 | 含义 | `writes_performed` | **宿主动作** |
| :---: | :--- | :--- | :---: | :--- |
| `0` | `OK` | 成功：审计无超阈值告警 / Dry-Run 出计划 / 确认写入并验签通过 / 护栏 ALLOW / init 写出 | 仅 apply 与 init 为 `true` | 读 `data` 如实汇报；`status == "applied"` 附快照目录与验签结果 |
| `1` | `INTERNAL_ERROR` | 未捕获内部异常；init 新建写盘失败但已清理 | `false` | 保留 `stderr` 报 bug；不重试写入 |
| `2` | `AUDIT_FINDINGS_P0` | 审计检出达到阈值的告警 | `false` | 逐条解释 `findings[]`（P0 优先）与 `recommendation` |
| `3` | `CONFLICT_REQUIRES_RESOLUTION` | 三方双边异值冲突，已阻断 | `false` | 展示 `conflicts[]` 三方对照，用户四选一后 `--resolve` 重跑 |
| `4` | `GUARDRAIL_BLOCKED` | 命中确定性护栏 | `false` | 解释 `blocked_by[]`，只给 `alternatives[]`；**不绕过** |
| `5` | `NEEDS_CLARIFICATION` | 目标脚已占用/需确认/欠约束 | `false` | 用 `clarification_questions[]` 追问，不自拟默认值 |
| `6` | `APPLY_FAILED_ROLLED_BACK` | 写入或写后校验失败，已 100% 原子回滚并验签 | `false` | 告知已回滚（核对 `snapshot.rollback_verified == true`），说明 `error.code` 根因，修正后从预览重来 |
| `7` | `ROLLBACK_FAILED_CRITICAL` | 回滚验签失败/会话未销毁/残留文件 | `true` | **停止一切写入**；展示 `integrity_anomalies[]` 与 `snapshot.snapshot_dir`，提示人工恢复 |
| `8` | `DELEGATED_PLAN_FAILED_AFTER_COMMIT` | 仅 `sync`：已提交，委托计划失败 | `true` | 说明固件与基线已提交；按 `delegated_plan_failures[]` 解释；修复后带原 `--resolve` 跑 `sync` Dry-Run 重新取 `plan_id` |
| `10` | `INVALID_INPUT_OR_SCHEMA` | 参数错误/路径冲突/计划过期或被篡改/Schema 失败 | `false` | 按 `error.code` 修正；`STALE_PLAN_INPUT_CHANGED`/`PLAN_TAMPERED` → 回预览重新生成 |
| `11` | `EDA_BRIDGE_UNAVAILABLE` | lceda-pro 缺失/版本低/会话失败 | `false` | 检查 `LCEDA_PRO_BIN` 与 `lceda-pro doctor` |
| `12` | `TOOLCHAIN_UNAVAILABLE` | 固件编译/语法校验工具链不可用 | `false` | 征得用户同意后传 `--verify-mode syntax_only`，并如实标注校验模式 |
| `13` | `LLM_PROVIDER_ERROR` | **保留未用**（v1.2 起不自调模型） | — | 若出现视为 bug（`Exit 1` 处理） |

## 追问与确认话术

**Exit 3（双边冲突）**
```
信号 `<signal_id>` 两边同时改了且不一致：
  基线 Base = <conflicts[].base.mcu_pin>（固件值 <base.fw_value>）
  硬件 HW  = <conflicts[].hw.mcu_pin>，网络 <hw.net>，端点 <hw.endpoints>
  固件 FW  = <conflicts[].fw.macro> = <fw.value>（<fw.file>:<fw.line>）
工具已阻断自动覆盖（零写入）。请选择：
  1) use_hw           以硬件为准同步固件
  2) use_fw_remap     以固件为准走换脚流程（会生成 plan_id，再经你确认执行）
  3) set_pin:GPIOx    指定第三个脚
  4) abort            中止
```
**Exit 5（需澄清）**：逐条打印 `clarification_questions[].prompt` 与 `options[]`，让用户选；不得自行补默认值。
**apply 前确认**：展示 `plan.from_pin → to_pin`、`rationale`、`candidate_pins`、`affected_hw.endpoints`、`affected_fw.unified_diff`、`plan_id`，并明确问"确认执行写入？（y/N）"；用户未明确同意不得调用 `--apply --confirm`。

## 禁止事项

1. **不得直接编辑受保护制品**：`.eprj3` 工程树、`.enet`、`board_pins.h`、`pin_contract.yaml`、`configs/` 只能经 `--apply --confirm` 的工具脚本变更。
2. **不得手写/拼接 EDA 坐标**，不得直接改 `.esch2` / `.epcb2`；不得绕过工具直接调 `lceda-pro` 做**写**操作（唯一例外：只读探活 `lceda-pro doctor`）。
3. **不得跳过预览直接执行 `sync` / `remap` 的写入模式**；不得替用户"确认"。唯一例外：`init` 新建一个**尚不存在**的基线文件无需预览、不带 `--apply --confirm`（目标已存在即 `Exit 10`，绝不覆盖），受 §4.1 的原子写 + 失败清理契约约束。
4. **不得凭记忆给引脚号或引脚约束**：一切以工具输出的 `rule_id` / `datasheet_ref` 为准。
5. **不得在原件样本上跑写入类脚本**：只在工程副本上（`AGENTS.md §4.1.2`）。
6. **不得把 Exit 3/4/5/6/7 说成"成功"**；不得省略 `writes_performed`。
7. **Exit 7 不得自动重试**：必须停止一切写入并提示人工按快照恢复（§3.3）。

## 字段细节

完整字段见 `references/exit-codes.md`、`references/remap-plan.md` 与仓库 `docs/SKILL_SPEC.md`。
