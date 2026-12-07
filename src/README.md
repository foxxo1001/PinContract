# src/ — 核心源代码目录（占位骨架）

> **当前状态**：TODO（骨架占位，本阶段不实现业务逻辑）。

## 规划分层与职责边界

严格遵循 [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) 与 [docs/INTERFACES.md](../docs/INTERFACES.md) 的三层单向依赖架构：

- `src/cli/`：CLI 入口层（`audit` / `sync` / `remap` / `guardrail` / `init` 参数解析、退出码与统一 stdout JSON 输出）。
- `src/agent/`：AI Agent 编排层（自然语言意图解析、方案规划与追问；**无直接文件写权限**）。
- `src/tools/`：确定性工具与验证层（网表解析、三方状态机、ESP32-S3 约束评估、非法护栏、固件最小补丁与编译校验、`lceda-pro` CLI 桥接、原子快照与 SHA-256 回滚）。

> 动手编码前请先核对 `docs/INTERFACES.md` 与 `docs/TASKS.md`。
