# src/ — 核心源代码目录（占位骨架）

> **当前状态**：TODO（骨架占位，本阶段不实现业务逻辑）。

## 规划分层与职责边界

严格遵循 [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) v2.0 与 [docs/INTERFACES.md](../docs/INTERFACES.md) v1.2 的单向依赖架构：**宿主助手（推理）→ `SKILL.md`（流程与安全规则）→ 确定性工具脚本（`pincontract`）→ 外部制品**。

- `src/cli/`：`pincontract` 统一入口层（`init` / `audit` / `guardrail` / `sync` / `remap` 参数解析、退出码与统一 stdout JSON 输出）。
- `src/tools/`：确定性工具与验证层（网表解析、三方状态机、ESP32-S3 约束评估、非法护栏、固件最小补丁与编译校验、`lceda-pro` CLI 桥接、原子快照与 SHA-256 回滚）。
- **不含编排层**：听懂人话、推理与追问的职责归宿主助手；本目录不得出现任何模型调用、模型 SDK、API Key 或提示词，也不得反向依赖任何宿主（[docs/SKILL_SPEC.md](../docs/SKILL_SPEC.md) §1.2）。

> 动手编码前请先核对 `docs/INTERFACES.md` 与 `docs/TASKS.md`。
