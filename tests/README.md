# tests/ — 自动化测试与验收用例

> **当前状态**：已按 PRD 四大独立验收维度分层落位（16 个测试模块，`python -m pytest -q` 全绿），并由 [scripts/run_eval.py](../scripts/run_eval.py) 在示例样板副本上做端到端离线验收（见 [eval/report.md](../eval/report.md)）。真实 `lceda-pro` 用例默认跳过（`PINCONTRACT_RUN_EDA=1` 且设置 `LCEDA_PRO_BIN` 才启用收集/执行）。

## 分层结构

| 目录 | 维度 | 覆盖内容 |
| :--- | :---: | :--- |
| `tests/cli/` | — | `pincontract` 包络、退出码、`--help`、`unknown` 子命令、`init` 子进程 |
| `tests/netlist/`、`tests/contract/`、`tests/constraints/` | — | 网表/固件解析、双轨 SHA-256、`pin_contract.yaml` Schema 与 `init` 原子新建、约束库加载与 `extends` 合并 |
| `tests/audit/` | D1 | Case 0 健康基线零误报、Case 1 九项埋雷全检出、锚点与零写入 |
| `tests/sync/` | D2a | `sync` Dry-Run / Apply / 最小补丁 / 编译校验 / 三方冲突 `--resolve` 与回滚 |
| `tests/remap/` | D2b / D4 | `remap` Plan/`plan_id`、护栏、`STALE_PLAN_INPUT_CHANGED` / `PLAN_TAMPERED`、离线 Fake EDA 闭环与失败回滚 |
| `tests/guardrail/` | D3 | GRD-01~05 非法拦截、追问与零写入哈希断言 |
| `tests/rollback/` | D4 | 事务快照逐文件还原、`COMMITTED/ROLLED_BACK/ROLLBACK_FAILED`、布局隔离与 `Exit 10` 路径重叠 |
| `tests/skill/` | — | `SKILL.md` 结构 / R1–R5 逐字一致 / `install_skill.py` 安装结果 |
| `tests/examples/` | — | `examples/esp32s3-demo` 健康基线审计、契约自洽、固件 `gcc -fsyntax-only` 编译 |
| `tests/fixtures/` | — | 只读夹具：`esp32s3_logic/`（逻辑网表与固件）、`phase0/`（555 实测证据）、`stub_include/`（ESP-IDF `driver/gpio.h` 桩头） |

## 运行

```bash
python -m pytest -q                        # 纯确定性离线测试（CI 同源）
PINCONTRACT_RUN_EDA=1 python -m pytest -q  # 追加真实 lceda-pro 用例（需要 LCEDA_PRO_BIN）
python scripts/run_eval.py                 # 端到端离线验收（分维度）→ eval/report.md
```

- 所有写入类测试只在 `tmp_path` 副本上进行，绝不修改 `tests/fixtures/` 与 `examples/` 原件。
- 外部零写入/回滚断言由 `tests/support.py` 的 `tree_snapshot` 在 CLI 进程之外独立采集原始字节 SHA-256。
