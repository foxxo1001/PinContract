# tests/ — 自动化测试与验收目录（占位骨架）

> **当前状态**：TODO（骨架占位，尚未写入测试用例；所有验收项均标为未验证）。

## 按 PRD 四大独立维度分层规划

严格遵循 [AGENTS.md §5](../AGENTS.md) 与 [docs/TEST_PLAN.md](../docs/TEST_PLAN.md)，禁止用单一总通过率掩盖单类失败：

- `tests/audit/`：D1 — 埋雷审计命中率与健康基线 0 误报测试。
- `tests/sync/`：D2a — `HW → FW` 单边同步、最小侵入补丁、编译校验与 `CONFLICT_DIVERGED` 裁决测试。
- `tests/remap/`：D2b — `NL → HW` 单信号反向换脚与重开 ERC/PCB 验收测试。
- `tests/guardrail/`：D3 — 锁定脚、电源/地与非法约束 100% 零写入（SHA-256 哈希断言）测试。
- `tests/rollback/`：D4 — 故障注入（FI-01~FI-05）100% 原子回滚断言测试。
- `tests/fixtures/`：只读测试夹具（测试写入必须在临时副本上执行，严禁修改原始样本）。
