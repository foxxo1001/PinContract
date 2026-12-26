# PinContract `remap` Plan 与 `plan_id` 速查

> 真相源：[docs/INTERFACES.md](../../../../docs/INTERFACES.md) §2.3 / §5.4。本文件供宿主展示 Plan 与核对字段使用。

## 两种互斥模式

| 模式 | 必填 | 禁止 | 说明 |
| :--- | :--- | :--- | :--- |
| 预览（默认） | `--signal <signal_id>` | `--plan-id` / `--plan-file` / `--confirm` | 可选 `--target-pin <GPIOx|auto>`（默认 `auto`）与 `--request "<原话>"`（仅记录，不参与 `plan_id`）；护栏通过后写计划缓存，受保护制品零写入 |
| 执行（`--apply`） | `--apply --confirm --plan-id <id>` | `--signal` / `--request` / `--target-pin` | 可选 `--plan-file`、`--headless`（W6 固定传入）、`--verify-mode` |

## `data.plan` 字段

- `signal_id`、`from_pin`、`to_pin`、`net`、`bus`、`role`
- `rationale`（展示文案，不参与 `plan_id`）
- `request_text`（用户原话记录，不参与 `plan_id`）
- `candidate_pins[]`：`{ mcu_pin, gpio_num, reason, caveats[] }`，按 `gpio_num` 升序
- `input_hashes`：`RawIntegrityDigest`
- `affected_hw`：`{ eprj3_path, sheet, mcu_designator, net, endpoints[] }`（路径相对 `contract_dir`）
- `affected_fw`：`{ file, macro, old_value, new_value, style, unified_diff }`

## `plan_id` 确定性生成

`plan_canonical` **有且仅有**以下键（禁止多塞/漏键）：

```json
{
  "schema_version": "1.0",
  "contract_version": "1.0",
  "mcu_profile": "<profile>",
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
    "eprj3_path": "hardware/demo/demo.eprj3",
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

- `input_hashes` 仅投影 4 个摘要键（剔除 `hash_mode`、`eprj3_file_count`）；
- `affected_fw` 仅投影 `file/macro/old_value/new_value/style`（剔除 `unified_diff`）；
- 排除 `rationale`、`request_text`、`candidate_pins`、`timestamp`、`duration_ms`；
- `endpoints` 按 UTF-8 字典序升序；
- 规范 JSON（`sort_keys=true`、紧凑分隔符、`ensure_ascii=false`）SHA-256 全长 64 位写入计划文件 `plan_sha256`，前 16 位小写十六进制即 `plan_id`。

## 执行前 3 步强制校验

1. 重算 `plan_canonical` 与 `plan_id`（以及 `plan_sha256`），不匹配 → `Exit 10 PLAN_TAMPERED`；
2. 重算当前 `input_hashes` 4 项摘要，与计划不一致 → `Exit 10 STALE_PLAN_INPUT_CHANGED`；
3. 写前再跑确定性 Guardrail 二次硬拦截，然后创建原子快照并执行 EDA + 固件闭环。

## 执行验收字段（`data.eda_execution`）

- `netlist_verification`：`old_pin_disconnected`、`new_pin_connected`、`other_endpoints_unchanged`、`unrelated_tracks_unchanged`、`diff_summary`
- `erc_check`：`reopened`、`passed`、`new_unexpected_errors[]`
- `pcb_check`：`reopened`、`passed`、`new_unexpected_drc[]`、`expected_unrouted_ratsnest[]`（每条 `label == "待布线（Expected Unrouted）"`）
- `fw_verification`：`{ patched, mode, command, exit_code, passed, log_excerpt }`
- `snapshot.status`：`COMMITTED` / `ROLLED_BACK` / `ROLLBACK_FAILED`

## 失败处置

- `Exit 6`：已 100% 回滚（`snapshot.rollback_verified == true`），说明根因后让用户从 W5 重新预览；
- `Exit 7`：**停止一切写入**，按 `snapshot_dir` 与 `integrity_anomalies[]` 人工恢复；
- `Exit 10 PLAN_TAMPERED` / `STALE_PLAN_INPUT_CHANGED`：回到 W5 重新生成 `plan_id`。
