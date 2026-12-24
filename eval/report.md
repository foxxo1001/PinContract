# PinContract 一键验收报告（离线）

- 生成时间：2026-12-24T22:32:48+08:00（开始 2026-12-24T22:32:18+08:00，总耗时 29.5s）
- 运行命令：`python scripts/run_eval.py`
- 运行目录：`eval/runs/local/20261224-223218`（每步 `argv` / `stdout.txt` / `stdout.json` / `meta.json` 已落盘；`eval/runs/` 已由 `.gitignore` 忽略）
- 宿主：Python 3.14.5 · Windows 11
- 样板：`examples/esp32s3-demo/` 的临时副本（不触碰原目录）

> **边界声明**：本报告是**离线确定性验收**。Case 3 与 D4 中 remap 的 `--apply` 因逻辑网表夹具不是真实 `lceda-pro` 工程，使用 `offline-simulated` EDA 执行器；**真实 ESP32-S3 `.eprj3` 工程、真机 Case 3 与宿主冒烟 H1–H7 尚未执行**，不得据此宣称真机通过。

## 分维度结果（独立统计，不混算总通过率）

| 维度 | 名称 | 用例通过 / 总数 | 状态 |
| :---: | :--- | :---: | :---: |
| **D1** | 审计命中率与误报控制 | 2/2 | PASS |
| **D2a** | 合法变更闭环 · HW → FW 同步 | 2/2 | PASS |
| **D2b** | 合法变更闭环 · NL → HW 单信号换脚 | 1/1 | PASS |
| **D3** | 非法请求与双边冲突零写入 | 3/3 | PASS |
| **D4** | 失败原子回滚 | 5/5 | PASS |

## 用例明细

| 维度 | 用例 | 标题 | 检查项 | 退出码序列 | 耗时(s) | 结果 | 备注 |
| :---: | :--- | :--- | :---: | :--- | :---: | :---: | :--- |
| D1 | `case0` | 健康基线零误报反证（Case 0） | 4/4 | 0 | 0.99 | PASS | — |
| D1 | `case1` | 跨层语义审计 9 项埋雷（Case 1） | 6/6 | 0, 2 | 1.38 | PASS | — |
| D2a | `case2` | 硬件单边变更同步固件（Case 2） | 7/7 | 0, 0, 0 | 3.05 | PASS | — |
| D2a | `case_sync_exit8` | 混合批次 COMMITTED 后委托计划缓存写失败（Exit 8，T2.3 专项） | 5/5 | 8, 0 | 2.13 | PASS | — |
| D2b | `case3` | 单信号反向换脚（Case 3，apply 走离线模拟 EDA） | 8/8 | 0, 0, 0 | 2.10 | PASS | preview / 缺 lceda 拒绝走真实 CLI；apply 因逻辑夹具非真实 .eprj3 工程，使用 offline-simulated EDA 执行器；真机 Case 3 待 T0.5/T3.3 补跑。 |
| D3 | `case3_guard` | remap 执行模式缺 lceda-pro 零写入（Exit 11） | 3/3 | 0, 11 | 1.84 | PASS | — |
| D3 | `case4` | 非法拦截与追问护栏（Case 4 / GRD-01~05） | 8/8 | 4, 4, 4, 4, 4, 5, 5 | 6.08 | PASS | — |
| D3 | `case5` | 双边冲突三方裁决（Case 5） | 6/6 | 3, 0, 0 | 2.88 | PASS | — |
| D4 | `fi04_sync` | FI-04 固件编译失败 → sync 回滚（Exit 6） | 4/4 | 6 | 1.12 | PASS | — |
| D4 | `fi01` | FI-01 EDA 换脚失败 → remap 回滚（Exit 6，离线模拟 EDA） | 4/4 | 0, 6 | 1.16 | PASS | — |
| D4 | `fi02` | FI-02 会话销毁失败/无法复核 → Exit 7（离线模拟 EDA） | 3/3 | 0, 7 | 1.13 | PASS | Exit 7 允许磁盘残留脏状态；只断言如实上报 ROLLBACK_FAILED + SESSION_STILL_ACTIVE。 |
| D4 | `fi03` | FI-03 重开校验失败 → remap 回滚（Exit 6，离线模拟 EDA） | 4/4 | 0, 6 | 1.15 | PASS | — |
| D4 | `fi04_remap` | FI-04 换脚后编译失败 → 联动回滚 .eprj3+固件+基线（Exit 6） | 5/5 | 0, 6 | 1.16 | PASS | — |

## 关键实测指标

- `case0`：`{"aligned": 7, "p0_count": 0, "p1_count": 0}`
- `case1`：`{"p0_count": 9, "p1_count": 3, "rule_ids_expected": 10, "rule_ids_hit": 10, "total_findings": 12}`
- `case2`：`{"aligned_after": 7, "compile_mode": "syntax_only", "compile_passed": true, "snapshot_status": "COMMITTED"}`
- `case_sync_exit8`：`{"delegated_plan_id": "0147698a76b15bb2", "error_code": "DELEGATED_PLAN_FAILED_AFTER_COMMIT", "exit_code": 8, "retry_exit": 0}`
- `case3`：`{"aligned_after": 7, "eda_mode": "offline-simulated", "from_pin": "GPIO4", "ratsnest_label": "待布线（Expected Unrouted）", "to_pin": "GPIO2"}`
- `case3_guard`：`{"error_code": "EDA_BRIDGE_UNAVAILABLE", "exit_code": 11}`
- `case4`：`{"blocked_exit4": 5, "clarify_exit5": 2, "requests": 7}`
- `case5`：`{"aligned_after": 7, "conflict_exit": 3, "resolve_exit": 0}`
- `fi04_sync`：`{"error_code": "COMPILE_VERIFICATION_FAILED", "exit_code": 6}`
- `fi01`：`{"error_code": "EDA_EXECUTION_FAILED", "exit_code": 6}`
- `fi02`：`{"anomalies": ["SESSION_STILL_ACTIVE"], "exit_code": 7}`
- `fi03`：`{"error_code": "EDA_VERIFICATION_FAILED", "exit_code": 6}`
- `fi04_remap`：`{"error_code": "COMPILE_VERIFICATION_FAILED", "exit_code": 6}`

## 失败明细

- 无（全部已执行检查通过）。

## Skill 静态检查（非宿主冒烟）

| 检查 | 结果 | 说明 |
| :--- | :---: | :--- |
| SKILL.md 存在 | PASS | — |
| frontmatter 仅 name + description 且 description <= 500 字符 | PASS | keys=['name', 'description'] description_len=391 |
| references/exit-codes.md 与 remap-plan.md 存在 | PASS | — |
| install_skill.py 存在 | PASS | — |

宿主冒烟 H1–H7：**未执行**（需要真实宿主会话，见 [docs/SKILL_SPEC.md §5.4](../docs/SKILL_SPEC.md)）。

## 未验证项（真实环境依赖）

- T0.5 / T0.6 / T3.3：真实 ESP32-S3 单页 `.eprj3` 工程、`lceda-pro` 真机 Case 3（含重开 ERC/PCB 与「待布线」实测）。
- `idf.py build` 真实 ESP-IDF 编译（本机离线验收使用 `--verify-mode syntax_only` 的 `gcc -fsyntax-only`）。
- FI-05（基线写盘失败 / 回滚验签失配）由 `tests/rollback/` 与 `tests/remap/` 单测覆盖，本脚本未重复注入。
- T4.2 / T4.3：主力宿主全案例跑测与四宿主 H1–H7 冒烟。

## 原始证据

- 每步产物：`eval/runs/local/20261224-223218/cases/<case_id>/steps/<step_id>/`（`stdout.txt`、`stdout.json`、`stderr.txt`、`meta.json`）
- 结构化汇总：`eval/runs/local/20261224-223218/summary.json`

**本次离线验收结论：全部已执行检查 PASS。**
