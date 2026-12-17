# PinContract 退出码与宿主处置速查

> 真相源：[docs/SKILL_SPEC.md](../../../../docs/SKILL_SPEC.md) §3.3、[docs/INTERFACES.md](../../../../docs/INTERFACES.md) §1.2。本文件为宿主速查精简版。

| 退出码 | 常量名 | 含义 | `writes_performed` | 宿主动作 |
| :---: | :--- | :--- | :---: | :--- |
| `0` | `OK` | 成功 / Dry-Run / Apply 通过 / ALLOW / init 写出 | 仅 apply 与 init 为 `true` | 如实汇报 `data`；`applied` 时附快照目录与验签结果 |
| `1` | `INTERNAL_ERROR` | 未捕获内部异常；init 新建写盘失败但已清理 | `false` | 保留 `stderr` 报 bug；不重试写入 |
| `2` | `AUDIT_FINDINGS_P0` | `audit` 检出达到 `--fail-on` 阈值的告警 | `false` | 逐条解释 `findings[]`（P0 优先）与 `recommendation` |
| `3` | `CONFLICT_REQUIRES_RESOLUTION` | 三方双边异值冲突，已阻断 | `false` | 展示 `conflicts[]` 三方对照，用户选择后 `--resolve` 重跑 |
| `4` | `GUARDRAIL_BLOCKED` | 命中确定性护栏（锁定脚/电源地/芯片物理约束） | `false` | 解释 `blocked_by[]` 与 `datasheet_ref`，只给 `alternatives[]`；不绕过 |
| `5` | `NEEDS_CLARIFICATION` | 目标脚已占用/需人工确认/欠约束 | `false` | 用 `clarification_questions[]` 追问，不自拟默认值 |
| `6` | `APPLY_FAILED_ROLLED_BACK` | 写入/写后校验失败，已 100% 原子回滚并验签 | `false` | 告知已回滚（`snapshot.rollback_verified == true`），解释 `error.code`，修正后从预览重来 |
| `7` | `ROLLBACK_FAILED_CRITICAL` | 回滚验签失败/会话未销毁/残留文件 | `true` | **停止一切写入**；展示 `integrity_anomalies[]` 与 `snapshot_dir`，人工恢复 |
| `8` | `DELEGATED_PLAN_FAILED_AFTER_COMMIT` | 仅 `sync`：已提交，委托计划失败 | `true` | 说明固件与基线已提交；按 `delegated_plan_failures[]` 解释；修复后带原 `--resolve` 跑 `sync` Dry-Run 取新 `plan_id` |
| `10` | `INVALID_INPUT_OR_SCHEMA` | 参数错误/路径冲突/计划过期或被篡改/Schema 失败 | `false` | 按 `error.code` 修正；`STALE_PLAN_INPUT_CHANGED`、`PLAN_TAMPERED` → 回预览重新生成 |
| `11` | `EDA_BRIDGE_UNAVAILABLE` | lceda-pro 缺失/版本低/会话失败 | `false` | 检查 `LCEDA_PRO_BIN` 与 `lceda-pro doctor` |
| `12` | `TOOLCHAIN_UNAVAILABLE` | 固件编译/语法校验工具链不可用 | `false` | 征得用户同意后传 `--verify-mode syntax_only`，并如实标注校验模式 |
| `13` | `LLM_PROVIDER_ERROR` | **保留未用**（v1.2 起不自调模型） | — | 若出现视为 bug（按 Exit 1 处理） |

## 零写入核对口径

- **Raw 型**（`audit` / `guardrail`）：`file_hashes_after` 与 `file_hashes_before` 的全部 6 个字段相等（`hash_mode`、`contract_sha256`、`eprj3_tree_sha256`、`eprj3_file_count`、`netlist_sha256`、`firmware_header_sha256`）；Raw 型没有 `integrity_anomalies` 字段。
- **Post 型**（`sync` / `remap` / `init`）：共有 5 个度量字段逐项相等，且 `hash_mode == "raw_bytes"`、`integrity_anomalies == []`；不得要求两个对象整体相等。
- 外部验收脚本须在 CLI 进程外独立二次采集原始字节 SHA-256。

## 常见错误码

- `CONTRACT_NOT_FOUND` / `CONTRACT_SCHEMA_INVALID` / `INVALID_EPRJ3_ENTRY_PATH` / `INVALID_NETLIST_PATH`
- `PROTECTED_OUTPUT_PATH` / `PROTECTED_CACHE_PATH`
- `GUARDRAIL_INPUT_MISMATCH` / `SIGNAL_NOT_FOUND`
- `THREE_WAY_CONFLICT` / `GUARDRAIL_BLOCKED` / `NEEDS_CLARIFICATION`
- `PLAN_NOT_FOUND` / `PLAN_TAMPERED` / `STALE_PLAN_INPUT_CHANGED`
- `EDA_BRIDGE_UNAVAILABLE` / `TOOLCHAIN_UNAVAILABLE`
- `APPLY_FAILED_ROLLED_BACK`（具体根因见 `error.code`，如 `COMPILE_VERIFICATION_FAILED`、`EDA_VERIFICATION_FAILED`）/ `ROLLBACK_FAILED_CRITICAL`
