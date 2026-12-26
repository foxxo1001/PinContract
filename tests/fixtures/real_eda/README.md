# tests/fixtures/real_eda/ —— 真机 EDA 换脚证据（T0.5 / T0.6 / T3.3）

2026-12-26 在真实 ESP32-S3 单页样板 `examples/esp32s3-real/` 的临时副本上，用生产 `pincontract remap`（`src/tools/lceda/bridge.py` + `--headless`）完成的单信号换脚证据。

## 文件

| 文件 | 内容 |
| :--- | :--- |
| `remap-real-run.json` | 脱敏后的运行摘要：环境（`lceda-pro 4.1.128.eafc08c8`）、预览与 Apply（Exit 0 / `writes_performed=true`）、`netlist_verification` 四项全 `true`、`erc_check` / `pcb_check` 通过、`expected_unrouted_ratsnest`（label `待布线（Expected Unrouted）`）、`fw_verification`（`syntax_only` patched+passed）、快照 `COMMITTED`、`baseline_updated=true`、改前/改后原始字节 SHA-256 |
| `eda-reopen-checks.json` | 重开工程后采集的原始 ERC/DRC 明细（换脚前 `CHECKFLOATPIN` 组含新脚、换脚后含旧脚；DRC 变化为新脚焊盘 `No Connection`）与 `netlist_verification`、待布线飞线列表 |
| `applied_board_pins.diff` | 实际应用的 `board_pins.h` 最小 Unified Diff（`PIN_STATUS_LED 4 → 2`，保留注释与混合宏风格） |
| `applied_pin_contract.diff` | 实际推进的 `pin_contract.yaml` Diff（`status_led` 改为 `GPIO2`、时间戳/哈希更新；`hw.pad_number` 由 `'4'` 置 `null` 是 remap 既有行为，Schema 允许） |
| `firmware_idf_build.txt` | 应用补丁后的固件副本用本机 ESP-IDF v6.1 真编译（`idf.py build`，target `esp32s3`）的输出摘录（`[1079/1079]`、`esp32s3_real.bin` 169856 B、rc=0） |

## 本次实测摘要

- 信号 `status_led`（net `LED_STAT`）：U1 pad 4（GPIO4）→ U1 pad 38（GPIO2），其余端点 `R8-1` 不变。
- `netlist_verification`：`old_pin_disconnected` / `new_pin_connected` / `other_endpoints_unchanged` / `unrelated_tracks_unchanged` 全 `true`。
- 重开 ERC：`CHECKFLOATPIN` 组从新脚改为旧脚（旧脚脱网的预期后果），无其它新增 → `erc_check.passed=true`。
- 重开 DRC：`No Connection` 总数 42→42，仅旧脚焊盘 `U1-4` 的条目换为新脚焊盘 `U1-38`（换脚未布线的预期后果）→ `pcb_check.passed=true`。
- 飞线：`LED_STAT` 1 条，`from` (198.556, -550.408) → `to` (1258.981, -597.126)，label = `待布线（Expected Unrouted）`。
- 固件：`syntax_only` patched+passed；另以真实 ESP-IDF v6.1 `idf.py build`（`set(IDF_TARGET esp32s3)`）编过改后副本（rc=0）。
- 快照：`COMMITTED`（`session_destroyed_verified=true`），基线推进后复跑 `audit` 仍 Exit 0 / 7 aligned / 0 findings。
- 原件：`examples/esp32s3-real/` 未被本次写入触碰；写入只在副本中发生。

## 复现（副本上运行）

```bash
cp -r examples/esp32s3-real tmp/real-copy && cd tmp/real-copy
PYTHONPATH=<repo> python -m src remap --constraints-dir <repo>/configs/mcu \
  --signal status_led --target-pin auto --request "把 status_led 换到安全空闲脚"
# 取上面 stdout 的 data.plan_id，在用户确认后：
LCEDA_PRO_BIN=<lceda-pro> PYTHONPATH=<repo> python -m src remap \
  --constraints-dir <repo>/configs/mcu \
  --apply --confirm --plan-id <plan_id> --headless --verify-mode syntax_only
```

完整说明见 [docs/REAL_EDA_REPORT.md](../../../docs/REAL_EDA_REPORT.md)。注意本夹具只证明**单页换脚与重开校验**；PCB 未重新布线，飞线/未布线属于预期中间态。
