# src/ — `pincontract` 包源码与确定性工具层

> **当前状态**：已实现五个子命令与确定性工具引擎（`python -m pytest -q` 全绿，`python scripts/run_eval.py` 离线验收全 PASS）。本目录**不含**任何模型调用、模型 SDK、API Key 或提示词。

## 分层与职责

严格遵循 [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) v2.0 与 [docs/INTERFACES.md](../docs/INTERFACES.md) v1.2 的单向依赖架构：**宿主助手（推理）→ `SKILL.md`（流程与安全规则）→ 确定性工具脚本（`pincontract`）→ 外部制品**。

- `src/cli/`：`pincontract` 统一入口层（`init` / `audit` / `guardrail` / `sync` / `remap` 参数解析、stdout 单 JSON 包络、退出码）。
- `src/tools/`：确定性工具与验证层：

| 子包 | 职责 |
| :--- | :--- |
| `netlist/` | `.enet`（嘉立创EDA JSON / PROTEL2）解析与 MCU 引脚拓扑抽取 |
| `contract/` | `pin_contract.yaml` Schema 校验、双轨 SHA-256、`init` 原子新建/覆写、三方状态机 |
| `constraints/` | `configs/mcu/*.yaml` 加载、`extends` 合并、规则匹配 |
| `audit/` | `pincontract audit` 跨层语义审计引擎（零写入） |
| `guardrail/` | 确定性非法拦截与追问内核（`ALLOW` / `BLOCK` / `CLARIFY`） |
| `firmware/` | `board_pins.h` 解析、最小侵入 Unified Diff 补丁、`idf_build` / `syntax_only` 编译校验 |
| `sync/` | `pincontract sync`：Dry-Run → 补丁 → 编译校验 → 基线推进；三方冲突裁决 |
| `remap/` | `pincontract remap`：Plan / `plan_id` 预览 → 确认写回 → 重开校验 → 固件同步 → 回滚 |
| `tx/` | 写前原子快照、逐文件 SHA-256 回滚、计划缓存与布局隔离 |
| `lceda/` | `lceda-pro` 4.1.126+ 无头桥接器与 JS 原子脚本（`js/*.js`） |

- **R1 默认 Dry-Run**：所有写入须显式 `--apply --confirm`（`remap` 还需 `--plan-id`）；唯一例外是 `init` 新建不存在的基线文件。
- **R2 写前快照 + 100% 原子回滚**：`tx/` 保证失败时 `.eprj3`、固件与基线逐文件原始字节还原。
- **R3 非法零写入**：`guardrail` 提示词与二次硬拦截在确定性层实现，不依赖任何模型判断。

> 动手编码前请先核对 `docs/INTERFACES.md` 与 `docs/TASKS.md`。
