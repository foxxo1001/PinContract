# TASKS.md — PinContract 阶段里程碑与任务拆解追踪

> **文档状态**：v1.0（按 [PRD.md](./PRD.md) v1.1 与 [AGENTS.md](../AGENTS.md) 拆解，实时维护进度）  
> **规则**：严禁未实测先勾 `[x]`；每项任务完成时须附可复现证据（命令、日志、哈希或测试输出）。

---

## 0. 当前全局状态总览

| 阶段 | 对应周期 | 阶段目标 | 当前状态 | 阻塞 / 关键依赖 |
| :--- | :--- | :--- | :---: | :--- |
| **Gate 0 · 工程骨架与契约** | Day 0–1 | 规范入库、目录骨架、四份核心设计/契约/测试文档、CI 最小门禁 | **进行中（本 PR）** | 下游四条实现车道的串行前置门禁（Serial Gate） |
| **Phase 0 · 风险前置 Spike** | Day 1 | 本机 `lceda-pro 4.1.126` 副本单信号真实换脚 + 全量更新 PCB + 重开 ERC/PCB 检查 | 未开始 | 依赖 Gate 0 与本机 `LCEDA_PRO_BIN` |
| **Phase 1 · 样板与契约底座** | Day 2–4 | ESP32-S3 单页 `.eprj3` + ESP-IDF 样板、网表解析器、基线引擎、ESP32-S3 约束库、`audit` | 未开始 | 依赖 Gate 0（部分依赖 Phase 0 `.enet` 样本格式实测） |
| **Phase 2 · HW→FW 同步与冲突裁决** | Day 5–7 | 硬件单边变更生成 `board_pins.h` 补丁、编译校验、基线推进、双边冲突三方裁决 | 未开始 | 依赖 Phase 1 |
| **Phase 3 · NL→HW 反向换脚与回滚** | Day 8–10 | `remap` Plan 确认、原子快照与回滚、CLI 改标号 + 全量更新 PCB + 待布线验收、非法拦截护栏 | 未开始 | 强依赖 **Phase 0 Spike 结论** + Phase 1/2 |
| **Phase 4 · 单模型跑透与验收固化** | Day 11–12 | 选定 1 家 P0 主力模型跑满 5 个案例 + 故障注入并固化目标验收表（P1：3 家对比 + `SKILL.md`） | 未开始 | 依赖 Phase 1–3 与待定项 #2 拍板 |
| **Phase 5 · 交付打磨与录屏** | Day 13–14 | 中文 README 一键复现冷启动复测、2 分钟演示视频、提交赛事 | 未开始 | 依赖 Phase 4 |

---

## 1. Gate 0 · 工程骨架与接口契约（Serial Gate，最先合并）

- [x] **T0.0** 入库最高开发规范 `AGENTS.md`（禁止复制 `.pi/` 与修改 `LiIon-555-Breathing-Light/`）
  - 依赖：无
  - 验收证据：`git log` 首笔提交包含 `AGENTS.md`；工作区无 `.pi/` 与样本改动。
- [x] **T0.1** 迁移根 `PRD.md` 至 `docs/PRD.md` 并修正相对路径引用，移除根部重复正文
  - 依赖：T0.0
  - 验收证据：`docs/PRD.md` 存在且根 `PRD.md` 已移除；全仓库 Git 跟踪 Markdown 相对链接静态扫描 0 断链（本地只读 555 参考样板以纯路径与环境变量 `PINCONTRACT_555_SAMPLE_DIR` 说明获取来源，不放失效 GitHub 相对链接）。
- [x] **T0.2** 完成 `docs/ARCHITECTURE.md`、`docs/INTERFACES.md`、`docs/TASKS.md`、`docs/TEST_PLAN.md`
  - 依赖：T0.1
  - 验收证据：四份文档齐全；`INTERFACES.md` 字段级覆盖 CLI 四子命令、`pin_contract.yaml`、ESP32-S3 约束库与 `lceda-pro` 桥接协议。
- [x] **T0.3** 建立标准目录骨架 `src/`、`include/`、`tests/`、`scripts/`、`configs/`、`examples/` 最小占位，更新根 `README.md` 与 `.github/workflows/ci.yml`
  - 依赖：T0.2
  - 验收证据：目录占位无业务逻辑；CI 工作流在 PR 上实际运行转绿；无虚假「已通过」声明。

---

## 2. Phase 0 · 风险前置技术 Spike（Day 1，对应 Story 0）

> **红线提醒（AGENTS.md §4.1）**：未跑通本阶段并回填 `docs/INTERFACES.md` §8 前，**禁止**凭臆测编写上层 `remap` 业务写入代码。

- [x] **T0.4** 验证本机 `lceda-pro 4.1.126` 环境与 555 只读参考样板网表/检查导出链路（前置探测）
  - 依赖：Gate 0、`LCEDA_PRO_BIN`、本地只读参考样板目录（环境变量 `PINCONTRACT_555_SAMPLE_DIR` 指向**含 `.eprj3` 入口文件的样板根目录**，默认路径为 `<repo>/LiIon-555-Breathing-Light`，内含 `LiIon-555-Breathing-Light.eprj3`；PowerShell 设置示例：`$env:PINCONTRACT_555_SAMPLE_DIR = "<repo>\LiIon-555-Breathing-Light"`）
  - 产出：`scripts/spike_555_export.py`（仅在临时副本目录操作）、实测日志
  - 验收证据：`lceda-pro doctor` 返回版本 `>= 4.1.126`；成功定位 `$env:PINCONTRACT_555_SAMPLE_DIR\LiIon-555-Breathing-Light.eprj3` 并在临时副本导出 `.enet` 与原生检查 JSON，原始只读 555 样本目录逐文件原始字节 SHA-256 零变化。
  - 进展（2026-12-07，555 只读参考样板副本实测；本项验收证据已全部满足，**已勾选**）：
    - `lceda-pro doctor` 返回 `connected: true` / `bridgeVersion 4.1.126.e878aa07` / `versionMatch: true`。
    - 在临时副本上完成 headless 打开与**文件级 `.enet` 导出**：`sch_ManufactureData.getNetlistFile` / `pcb_ManufactureData.getNetlistFile` → `sys_FileSystem.saveFileToFileSystem`，实际落盘三个文件（107502 / 41976 / 77572 字节，`File.size` 与磁盘字节逐一相等）。
    - **原生检查 JSON**：`sch_Drc.check` + `pcb_Drc.getDrcResult()` → `native-checks.json`（ERC 1 条 `warn / ATTRMATCHCODE`、DRC `passed` 0 条）。
    - 内容交叉校验：`sch-PROTEL2.enet` 与内存 `sch_Netlist.getNetlist(PROTEL2)` 逐字符相等，其 SHA-256 `b9d5fb2ec6c2e284…` 与换脚夹具记录的基线网表哈希完全相同；两份 JLCEDA 格式导出与样本自带交付物 `exports/555-Schematic.enet` / `exports/555-PCB.enet` 逐行对比**仅路径派生的 `projectId` 一行不同**。
    - 写入可以证实不是静默 no-op：`File.size` = 磁盘字节、`existsPathInFileSystem` 为真，且反向对照（写入不存在的目录）返回 `false`。
    - 只读样本目录开工与收工均 **15/15 逐文件原始字节 SHA-256 一致**；临时副本导出前后同为基线。
    - 证据：[tests/fixtures/phase0/repin-full/netlist-export/](../tests/fixtures/phase0/repin-full/netlist-export/)、[docs/PHASE0_SPIKE_REPORT.md §1.1](./PHASE0_SPIKE_REPORT.md)；复现命令 `python scripts/phase0_repin_spike.py --mode export-netlist`。
    - 实现落在 `scripts/phase0_repin_spike.py` + `scripts/phase0_spikes/`，取代本行原产出的 `scripts/spike_555_export.py` 命名；样本目录用 `--sample-dir` / `$env:PINCONTRACT_555_SAMPLE_DIR` 注入。
- [ ] **T0.5** 查实 `lceda-pro` 内部 JS API 并搭建最小真实 ESP32-S3 单页样板 + 可编译 ESP-IDF 固件（对齐 PRD Story 0 第 214 行）
  - 依赖：T0.4
  - 产出：`scripts/lceda_js/` 最小 Spike 脚本、最小真实 ESP32-S3 单页 `.eprj3`（含 LED/I2C/按键等已布线外设）与可编译 ESP-IDF 固件骨架（`board_pins.h` + `CMakeLists.txt`，落位 `examples/esp32s3-demo/`）、更新 `docs/INTERFACES.md` §8
  - 验收证据：命令日志记录经 `lceda-pro doc api` 核实的真实 API 签名与 `--headless` 实测可用性结论；**ESP32-S3 最小样板与 ESP-IDF 固件实际通过编译/语法验证并留存构建日志**（前置过渡非 MCU 副本仅作为 API 探测，不得替代本退出证据）。
- [ ] **T0.6** 在真实 ESP32-S3 单页样板副本上跑通 1 次单信号换脚 + 非交互全量更新 PCB + 重开 ERC/PCB 检查闭环
  - 依赖：T0.5
  - 产出：Phase 0 Spike 验收报告（含真实 ESP32-S3 样板前后 `.enet` Diff、走线对比、重开 ERC/PCB JSON 与 ESP-IDF 固件编译校验记录）
  - 验收证据：自动化比对证明**旧脚脱网、新脚入网、其余端点与无关走线不变**；重开后预期飞线正确标记为「待布线（Expected Unrouted）」；旧脚残线真实 DRC 行为已记录并沉淀为校验规则；同步更新后固件编译验证通过。
  - 进展（2026-12-07 首次实测；2026-12-08 按审查意见整改后全量重跑；2026-12-08 收尾轮（飞线等待改为提前退出）四模式再重跑，夹具与报告哈希均指向本次运行；本项**仍未勾选**）：
    - 闭环已跑通：改网络标号 → `pcb_Document.importChanges(undefined, true)` + `pcb_Document.save()` 非交互全量更新 PCB → `session close --destroy true` + `session list` 复核会话已不再是 alive 后重开读回校验。
    - 换脚事实：`CHG_LED_A` 由 `R4-2`（旧脚）换到 `U1-5`（新脚），被借网络 `PROG` 的幸存脚 `R3-1` 保持不变。
    - 自动化比对全过（`--mode full` 的 12 条判据逐条 PASS）：旧脚脱网（焊盘网络 `CHG_LED_A` → 空）、新脚入网（`PROG` → `CHG_LED_A`）、其余 **102 个物理焊盘**中除目标两脚外零变化、**457 条走线零变化**、`CHG_LED_A` 新增 **1 条** 253.21 单位待布线飞线、`importChanges`/`save` 均为 `true`、三个目标工程文件确实改写。
    - 重开后 DRC 0→5、ERC 1→3，已按 primitiveId 逐条归因（原网络残线 vs 已脱网旧脚焊盘；被借网络残线 vs 新入网焊盘；新脚未布线），明细与「原理图写完后注入失败 → 100% 原子回滚」证据见 [docs/PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md) 与 [tests/fixtures/phase0/](../tests/fixtures/phase0/)。
  - **未完成（故不勾选）**：本项要求跑在**真实 ESP32-S3 单页样板**上，并含前后 `.enet` Diff、走线对比与 **ESP-IDF 固件编译校验**；555 样板的不是 ESP32-S3 样板、也没有固件可编译。待 T0.5 的样板与固件就位后用同一脚本复跑：`--sample-dir` 只解耦了「555 样本放在哪」，**换样板仍需改代码**——入口文件 `LiIon-555-Breathing-Light.eprj3`、`REPO_FILES`、`tests/fixtures/phase0/555-baseline.sha256`、`ENET_REFERENCE` 与 `PLAN` 里的信号/引脚/导线几何都是 555 的值，需一并替换或先抽成独立配置。

---

## 3. Phase 1 · 样板完备化与契约底座（Day 2–4，对应 Story 1 & Story 2）

- [ ] **T1.1** 在 Phase 0 最小 ESP32-S3 样板基础上补齐 Case 0 健康基线与 Case 1 埋雷集测试夹具（`examples/esp32s3-demo/`）
  - 依赖：T0.5
  - 产出：`examples/esp32s3-demo/` 健康基线版与 Case 1 9 项可审计埋雷验证夹具、ESP-IDF 桩头目录 `tests/fixtures/stub_include/`
  - 验收证据：健康基线版 `lceda-pro` 原生 ERC/PCB 零错误；固件 `board_pins.h` 通过编译与 CI `header-compile` 门禁。
- [ ] **T1.2** 编写 ESP32-S3 确定性芯片约束库 YAML（`configs/mcu/esp32_s3_generic.yaml` 与 `esp32_s3_n16r8.yaml`）及 JSON Schema（`configs/schemas/*.json`）
  - 依赖：Gate 0
  - 产出：`configs/mcu/*.yaml`、`configs/schemas/mcu_constraints.schema.json`、`configs/schemas/pin_contract.schema.json`、`src/tools/constraints/`
  - 验收证据：覆盖全部 11 条核心 `rule_id` 与结构化 `peripheral_matrix` 并附数据手册章节号；CI `yaml-schema` 门禁实跑真实字段级 JSON Schema 校验并通过（且反例 `version: 9` 实测被拦截）；单测验证继承覆盖与规则匹配。
- [ ] **T1.3** 实现 `.eprj3`/`.enet` 网表解析器、`board_pins.h` 宏解析器与 `pin_contract.yaml` 基线初始化（`pincontract init`）
  - 依赖：T1.1（或 Phase 0 真实 `.enet` 样本）
  - 产出：`src/tools/netlist/`、`src/tools/firmware/parser.py`、`src/tools/contract/`
  - 验收证据：能从样板自动生成符合 `docs/INTERFACES.md` §3 的 `pin_contract.yaml`（含规范化 SHA-256 哈希与时间戳）；单元测试全绿。
- [ ] **T1.4** 实现三方状态机引擎与跨层语义审计命令（`pincontract audit`）
  - 依赖：T1.2、T1.3
  - 产出：`src/cli/audit.py`、`src/tools/contract/state_machine.py`、`src/agent/auditor.py`、`tests/audit/`
  - 验收证据：Case 1 预设 ESP32-S3 P0 埋雷（GPIO45 Strapping、PSRAM、ADC2+Wi-Fi、I2C 缺上拉、UART 错接、软硬错配）100% 检出；健康基线 0 条 P0 误报；stdout JSON 严格匹配 `INTERFACES.md` §2.1；零写入哈希断言通过。

---

## 4. Phase 2 · 硬件单边变更同步固件 & 双边冲突裁决（Day 5–7，对应 Story 3）

- [ ] **T2.1** 实现 `board_pins.h` 最小侵入式 Unified Diff 补丁生成器与双模式编译校验器（`idf_build` / `syntax_only`）
  - 依赖：T1.3
  - 产出：`src/tools/firmware/patcher.py`、`src/tools/firmware/verifier.py`、`tests/sync/`
  - 验收证据：补丁仅改目标宏数值并保持原宏风格（`45` vs `GPIO_NUM_45`）与无关注释；编译校验失败时返回非零退出码并截取日志。
- [ ] **T2.2** 实现事务原子快照与 SHA-256 逐文件回滚管理器（`.pincontract_snapshots/`）
  - 依赖：Gate 0
  - 产出：`src/tools/tx/snapshot.py`、`tests/rollback/`
  - 验收证据：故障注入单测证明 `.eprj3`、固件与 `pin_contract.yaml` 100% 逐文件 SHA-256 还原，`manifest.json` 状态正确跃迁。
  - 路径验收需覆盖 `--constraints-dir` 指向工作区根时的默认快照回退，以及环境变量和系统缓存候选重叠时的 `Exit 10` 零写入拦截。见 [INTERFACES.md §5.4](./INTERFACES.md#54-计划缓存事务快照隔离与原子回滚协议)。
- [ ] **T2.3** 实现 `pincontract sync`（默认 Dry-Run、单边同步、编译验证、基线推进与 `CONFLICT_DIVERGED` 三方裁决）
  - 依赖：T1.4、T2.1、T2.2
  - 产出：`src/cli/sync.py`、`tests/sync/`
  - 验收证据：Case 2（HW→FW 单边同步）通过编译且三方对齐；Case 5（双边异值冲突）返回 Exit 3 且零写入；`--resolve` 四种裁决路径单测全绿。
  - 混合批次应注入 `COMMITTED` 后的缓存 I/O 失败，验证 `Exit 8` 如实报告已提交文件、成功计划及逐信号失败，并验证 Dry-Run 重试可从已提交状态取得计划。见 [INTERFACES.md §2.2](./INTERFACES.md#22-pincontract-sync硬件单边变更同步固件--双边冲突裁决)。

---

## 5. Phase 3 · 经确认的单信号反向换脚与非法护栏（Day 8–10，对应 Story 4 & Story 5）

- [ ] **T3.1** 实现确定性非法拦截与追问内核（`pincontract guardrail` + 写前二次硬拦截）
  - 依赖：T1.2、T1.4
  - 产出：`src/tools/guardrail/`、`src/cli/guardrail.py`、`tests/guardrail/`
  - 验收证据：Case 4（`GPIO0`/`GND`/`3V3`/PSRAM/仅输入脚作输出）100% 返回 Exit 4 且四项文件 SHA-256 零变化；已占用/欠约束场景返回 Exit 5 并输出合法备选与追问选项。
- [ ] **T3.2** 封装生产级 `lceda-pro` 4.1.126+ 桥接器与 4 个原子 JS 脚本（含重开 ERC/PCB 校验与「待布线」分类器）
  - 依赖：**T0.6（Phase 0 Spike 结论）**
  - 产出：`src/tools/lceda/`、`scripts/lceda_js/`
  - 验收证据：校验 `ok: true` + 业务载荷双重成功；异常与超时后 100% 销毁会话无窗口泄漏；实现旧脚脱网/新脚入网/无关端点与走线不变/预期飞线标记「待布线」四项硬断言。
- [ ] **T3.3** 实现 AI 意图规划器与 `pincontract remap` 完整闭环（Dry-Run 出带 `plan_id` 的 Plan → 确认后写回 + 校验 + 固件同步 + 失败回滚）
  - 依赖：T2.2、T2.3、T3.1、T3.2
  - 产出：`src/agent/planner.py`、`src/cli/remap.py`、`tests/remap/`、`tests/rollback/`
  - 验收证据：Case 3 端到端在 ESP32-S3 工程副本实跑通过；5 类回滚故障注入全部返回 Exit 6 且 SHA-256 逐文件 100% 还原。

---

## 6. Phase 4 · 单模型跑透、评测固化与 P1 加分项（Day 11–12，对应 Story 6 & Story 7）

- [ ] **T4.1** 编写一键端到端验收与模型跑测脚本（`scripts/run_eval.py`）
  - 依赖：T1.4、T2.3、T3.1、T3.3
  - 产出：`scripts/run_eval.py`、输出落盘 `eval/runs/`（已忽略）及汇总报告 `eval/report.md`
  - 验收证据：自动分别统计四大独立验收维度 + 墙钟耗时，绝不混算总通过率。
- [ ] **T4.2** 选定 1 家 P0 主力模型完整跑通全部 5 个可运行案例与故障注入，回填目标验收表
  - 依赖：T4.1、待定项 #2 拍板
  - 产出：`eval/report.md`、更新根 `README.md` 与 `docs/TEST_PLAN.md` 实测数据
  - 验收证据：可复现命令 + 原始日志锚点 + 四项维度实测分项表。
- [ ] **T4.3 [P1 加分]** 横向补跑第 2、第 3 家模型厂商对比表
  - 依赖：T4.2（仅在 P0 全部 100% 通过后启动）
  - 产出：`eval/report.md` 三模型横向对比表
  - 验收证据：同一套案例脚本产出三家真实分项数据。
- [ ] **T4.4 [P1 加分]** 编写轻量 `SKILL.md` 封装 `pincontract` CLI
  - 依赖：T4.2（严禁做 MCP Server，仅轻量 Skill）
  - 产出：仓库 `SKILL.md`
  - 验收证据：宿主 Agent 可依据 `SKILL.md` 调用 `audit`/`sync`/`remap`/`guardrail` 完成闭环。

---

## 7. Phase 5 · 交付打磨、冷启动复测与演示录屏（Day 13–14）

- [ ] **T5.1** 完善根 `README.md` 一键复现指南与异常处理手册，第三方视角冷启动全流程复测
  - 依赖：T4.2
  - 验收证据：全新目录/副本严格按 README 命令逐条执行全部案例通过，更新实际命令与输出示例。
- [ ] **T5.2** 录制 2 分钟紧凑演示视频并完成赛事提交自检
  - 依赖：T5.1
  - 验收证据：覆盖「硬件改脚 → 自动同步固件 + 编译对齐」与「自然语言安全换脚 → 重开检查 + 待布线标记 + 零静默破坏」两大核心镜头；仓库提交历史连续清晰、无敏感凭证或临时快照残留。

---

## 8. 下游并行车道协作提示（依赖图）

```text
[Gate 0: docs-scaffold (本 PR)]  <-- 必须最先合并
   ├── Lane A (Phase 0): lceda-pro 4.1.126 Spike + scripts/lceda_js/ 实测回填 INTERFACES.md §8
   ├── Lane B (Phase 1): ESP32-S3 样板工程 (examples/esp32s3-demo/) + configs/mcu/*.yaml 约束库
   ├── Lane C (Phase 1-2): 确定性引擎 (netlist/contract/state_machine/firmware patcher/tx snapshot/guardrail)
   └── Lane D (Phase 2-3): CLI + AI Agent 编排层 (依赖 Lane A 的真实桥接签名 + Lane B/C 的契约实现)
```
