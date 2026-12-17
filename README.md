# PinContract

**软硬联动「引脚契约」双向同步 AI Agent** — 面向嘉立创EDA（`.eprj3` + 内置 CLI）与嵌入式固件协同开发。

> 参赛项目：嘉立创EDA「AI驱动硬件开发——工具生态热身赛」· AI Agent 赛道  
> 仓库地址：https://github.com/foxxo1001/PinContract  
> 当前工程阶段：**Phase 1–3 确定性工具链已落位** — `init`/`audit`/`guardrail`/`sync`/`remap` 五个子命令、`SKILL.md` v0 与安装脚本已完成离线实现（`python -m pytest -q` 实测 226 passed）；真实 ESP32-S3 样板、`lceda-pro` 真机 Case 3 与宿主跑测待补。

## 项目简介

PinContract 以 `pin_contract.yaml` 作为原理图、PCB 与嵌入式固件之间的**上次确认同步基线（Last-Confirmed Baseline）**，为每个信号显式绑定硬件端点与固件宏，采用「**确定性工具与校验层 + 宿主助手推理层 + 嘉立创EDA CLI 实测验收**」架构（Skill 形态：一份 `SKILL.md` + 一套 `pincontract` 工具脚本）。

首版（v2.0 MVP）聚焦 **1 块 ESP32-S3 单页样板 + 1 套可编译 ESP-IDF 固件 + 1 个 Skill（`SKILL.md` + `pincontract` 工具）**，打通以下核心闭环：

- **跨层语义审计（`audit`）**：联合解析 `.eprj3`/`.enet` 网表、ESP-IDF `board_pins.h` 与确定性 ESP32-S3 约束库，精准捕获传统 ERC 查不出来的 Strapping Pin、Flash/PSRAM 占用、USB JTAG、ADC2-WiFi 及软硬错配问题。
- **硬件单边变更同步固件（`sync`）**：当硬件改了一个 GPIO 时，自动定位仍引用旧脚的固件定义、生成可审查补丁，并用网表比对与编译结果证明两边已对齐；当同一信号双边同时修改时，阻断自动覆盖并展示三方差异等待用户裁决。
- **经确认的单信号自然语言反向换脚（`remap`）**：自然语言提出换脚后先输出合法方案（Plan），经确认在快照保护下通过 `lceda-pro` CLI 修改原理图网络标号并执行非交互全量更新 PCB，验证旧脚脱网、新脚入网、无关端点与走线一致、预期飞线标为「待布线」，同步更新固件并支持失败原子回滚。
- **非法拦截护栏（`guardrail`）**：对锁定脚、电源地网络及物理非法请求 100% 拒绝且零文件写入。

## 文档索引（SSOT）

开发与评审请按如下顺序阅读文档：

- 最高开发执行规范：[AGENTS.md](./AGENTS.md)
- 产品需求文档（v1.1 冲刺收敛版）：[docs/PRD.md](./docs/PRD.md)
- 系统架构设计（三层架构、模块边界、三方同步状态机）：[docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)
- 接口与数据契约规范（CLI / YAML Schema / `lceda-pro` 桥接协议）：[docs/INTERFACES.md](./docs/INTERFACES.md)
- Skill 规格与四宿主适配：[docs/SKILL_SPEC.md](./docs/SKILL_SPEC.md)
- 阶段里程碑与任务拆解追踪（Phase 0–5）：[docs/TASKS.md](./docs/TASKS.md)
- 测试与验收方案（四项独立维度、埋雷案例、故障注入与模型矩阵）：[docs/TEST_PLAN.md](./docs/TEST_PLAN.md)

## 仓库目录导览

```text
PinContract/
├── AGENTS.md                 # AI 开发总规范与不可违背的工程红线
├── README.md                 # 项目说明、文档导航、目标验收表与一键复现指南
├── docs/                     # 工程真相源文档（PRD / ARCHITECTURE / INTERFACES / TASKS / TEST_PLAN）
├── src/                      # 核心源代码占位（cli / agent / tools，待下游车道实现）
├── include/                  # C/C++ 头文件与引脚契约头占位（如 board_pins.h）
├── tests/                    # 按四大独立验收维度分层的自动化测试占位
├── scripts/                  # Day 1 Spike、lceda-pro 桥接 JS 片段与评测脚本占位
├── configs/                  # ESP32-S3 芯片约束库 YAML、基线模板与 Schema 占位
├── examples/                 # ESP32-S3 单页 .eprj3 + ESP-IDF 样板占位
└── .github/workflows/ci.yml  # 代码侧最小 CI 门禁配置
```

## 一键复现（TODO · 待业务实现与 Phase 0–4 实测后补齐）

> [!NOTE]
> **当前尚未实现业务逻辑，以下命令仅作为契约占位，禁止据此宣称已跑通验收。**  
> 待 Phase 0–4 合并后，将在此替换为经第三方冷启动实测验证的真实一键复现命令与预期输出摘要。

### 环境前置（规划）
- 操作系统：Windows（PowerShell）
- 嘉立创EDA专业版客户端：`lceda-pro` 4.1.126+，通过环境变量 `LCEDA_PRO_BIN` 指定可执行文件路径（不要硬编码本机绝对路径）
- Python 3.11+（推荐实现基线，详见 [docs/ARCHITECTURE.md §6](./docs/ARCHITECTURE.md)）
- ESP-IDF 工具链（`idf.py`）或轻量 C 头文件语法校验工具（`gcc`/`clang`）
- 大模型 API Key（配置于本地 `.env`，严禁提交进仓库）

### 预期复现步骤（TODO）
```powershell
# TODO (Phase 0): 验证本机 lceda-pro 4.1.126 桥接服务与副本换脚 Spike
# python scripts/spike_555_export.py

# TODO (Phase 1): Case 1 跨层语义审计（零写入）
# pincontract audit --contract examples/esp32s3-demo/pin_contract.yaml --format json

# TODO (Phase 2): Case 2 硬件单边变更同步固件（先 Dry-Run 再确认写入）
# pincontract sync --contract <copy>/pin_contract.yaml
# pincontract sync --contract <copy>/pin_contract.yaml --apply --confirm

# TODO (Phase 3): Case 3 自然语言单信号反向换脚（预览模式与执行模式互斥，凭 plan_id 执行）
# pincontract remap --contract <copy>/pin_contract.yaml --request "将 STATUS_LED 从 GPIO45 移到安全空闲脚"
# pincontract remap --contract <copy>/pin_contract.yaml --apply --confirm --plan-id <PLAN_ID>

# TODO (Phase 3): Case 4 非法请求零写入护栏
# pincontract guardrail --contract <copy>/pin_contract.yaml --action remap --signal status_led --to-pin GPIO0

# TODO (Phase 4): 一键全案例验收与模型跑测
# python scripts/run_eval.py
```

## 首版目标验收表（离线逻辑夹具已验证部分；真实样板/真机待补）

| 验收维度 | 目标口径 | 当前状态 |
| :--- | :--- | :--- |
| **Day 1 真实换脚 Spike** | 本机 `lceda-pro` 4.1.126 副本改标号 + 全量更新 PCB + 重开 ERC/PCB 检查通过，预期飞线标为「待布线」 | 555 副本已通过（T0.4/T0.6 进展）；真实 ESP32-S3 样板待 T0.5 |
| **D1 · 审计命中率与误报** | 预设 ESP32-S3 P0 埋雷全检出，健康基线 0 条 P0 误报，零文件写入 | 逻辑夹具离线验证通过（`tests/audit` 10 用例）；真实样板待 T1.1 |
| **D2a · 合法变更（HW → FW）** | 硬件改脚后补丁准确、固件编译通过、网表与基线对齐 | 逻辑夹具离线验证通过（`tests/sync` 22 用例，`syntax_only` 校验）；真实样板待 T1.1 |
| **D2b · 合法变更（NL → HW）** | 单信号换脚旧脚脱网、新脚入网、无关端点走线不变、重开校验通过、预期飞线标为「待布线」 | 离线 Fake EDA 闭环与回滚通过（`tests/remap` 21 用例）；真机待 T0.5/T3.2 复跑 |
| **D3 · 非法请求与冲突零写入** | 锁定脚 / 电源地 / 非法约束 / 双边冲突均零写入（前后 SHA-256 不变） | 逻辑夹具离线验证通过（`tests/guardrail` 19 用例 + `tests/sync`）；真实样板待补 |
| **D4 · 失败原子回滚** | 注入失败后 `.eprj3`、固件与基线 100% 恢复快照（逐文件 SHA-256 验签） | 离线故障注入通过（`tests/sync` + `tests/remap`）；真机回滚待补 |
| **模型跑测记录** | P0：至少 1 家主力模型全案例可复现跑测；P1：3 家横向对比 | 未验证（宿主跑测待 Phase 4） |

## 研发里程碑

- [x] 公开仓库初始化与 PRD v1.1 冲刺收敛定稿
- [x] **Gate 0**：入库 `AGENTS.md`、迁入 `docs/PRD.md`、定稿架构/接口/任务/测试文档、初始化目录骨架与 CI 最小门禁
- [ ] **Phase 0（Day 1）**：`lceda-pro` 4.1.126 单信号真实换脚 + 全量更新 PCB + 重开检查 Spike
- [ ] **Phase 1（Day 2–4）**：ESP32-S3 + ESP-IDF 最小样板、网表解析器、芯片约束库与 `audit`
- [ ] **Phase 2（Day 5–7）**：`HW → FW` 自动同步补丁、编译校验与双边冲突三方裁决
- [ ] **Phase 3（Day 8–10）**：经确认的单信号 `NL → HW` 反向换脚、待布线验收与原子回滚
- [ ] **Phase 4–5（Day 11–14）**：主力模型全案例跑测、目标验收表固化、中文 README 复现走查与演示视频
