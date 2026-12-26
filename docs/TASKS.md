# TASKS.md — PinContract 阶段里程碑与任务拆解追踪

> **文档状态**：v2.0（按 [PRD.md](./PRD.md) v2.0「agent skill 为主体」形态重排；契约以 [INTERFACES.md](./INTERFACES.md) v1.2 与 [SKILL_SPEC.md](./SKILL_SPEC.md) v1.0 为准；实时维护进度）
> **规则**：严禁未实测先勾 `[x]`；每项任务完成时须附可复现证据（命令、日志、哈希或测试输出）。
> **owner 决策记录（2026-12-26）**：主力实现语言 = **Python 3.11+**；P0 主力宿主 = **DeepSeek Harness（dsh）**（zcode 本机未安装，Codex / Kimi Code 作 P1 横向对比仍待实测）；固件编译校验 = **双模式**（优先 `idf.py build` / `idf_build`，未装 ESP-IDF 时显式 `gcc`/`clang -fsyntax-only` 语法桩 / `syntax_only`，禁止冒充完整 build；本机已装 ESP-IDF，`IDF_PATH=D:\esp\v6.1\esp-idf`）；`remap --headless` 默认**保持 `false`** 由 `SKILL.md` 固定传入；仓库 LICENSE = **MIT**（见根 `LICENSE`）。仍遵循「未实测不勾选」原则。
> **v2.0 审查修订（[PR #6 review 6278214709](https://github.com/foxxo1001/PinContract/pull/6#pullrequestreview-6278214709)）**：T1.3 补 `init` 新建"原子 rename + 失败清理"验收（`Exit 1 cleanup_verified` / `Exit 7 EXTRA_RESIDUAL_FILE`）；T1.5 要求 R1–R5 与 SKILL_SPEC §2.8 逐字一致；T1.6 的 `--help` 例外限定默认/JSON 调用；§0.2 新增第 4 项五处同义核对。

> **v1.0 → v2.0 变更**：删除「AI Agent 编排层（`src/agent/`）」相关任务；原 P1「轻量 SKILL.md 封装」升级为 P0 主体（T1.5）；Phase 1 改为约束库数据 / 解析器+基线 / EDA 桥接+回滚 / Skill 骨架四条无依赖车道第一天并行；Phase 4 的"模型跑测"改为"宿主跑测"；新增 §0.1 分工原则与 T5.0 文档同步任务。

---

## 0. 当前全局状态总览

| 阶段 | 对应周期 | 阶段目标 | 当前状态 | 阻塞 / 关键依赖 |
| :--- | :--- | :--- | :---: | :--- |
| **Gate 0 · 工程骨架与契约** | Day 0–1 | 规范入库、目录骨架、核心设计/契约/测试文档、CI 最小门禁 | **已完成**（T0.7 已随 PR #6 合并） | — |
| **Phase 0 · 风险前置 Spike** | Day 1 | 本机 `lceda-pro` 4.1.126 headless 单信号真实换脚 + 全量更新 PCB + 重开 ERC/PCB 检查 + 原子回滚 | **已完成**（T0.4 ✅；555 副本闭环 ✅；T0.5 真实 ESP32-S3 样板 `examples/esp32s3-real/` + ESP-IDF v6.1 真编译 ✅；T0.6 真机换脚/重开校验 ✅，见 [REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md)） | — |
| **Phase 1 · 契约底座 + Skill 骨架** | Day 2–4 | 四条无依赖车道并行：约束库数据 / 解析器+基线 / EDA 桥接+回滚 / `SKILL.md` v0 + `pincontract` 统一入口 | **已完成**（T1.2 ✅ PR #5；T1.3/T1.5/T1.6/T2.2 离线验收 ✅；T0.5 真实样板 ✅；T3.2 生产桥接真机实测 ✅；dsh H1/H2 通过） | 跨模型 PR 审（P4） |
| **Phase 2 · 只读工具闭环** | Day 5–6 | 三方状态机 + `pincontract audit`、`pincontract guardrail`；SKILL.md W0–W3 冒烟 | **已完成**（T1.4/T3.1 ✅；`eval/report.md` D1/D3 全 PASS；真实样板 `audit` Exit 0/7 aligned/0 findings；dsh H3/H4/H5 通过，kimi H1/H2/H4 通过） | 跨模型 PR 审（P4） |
| **Phase 3 · 写入闭环** | Day 7–10 | `pincontract sync`、`pincontract remap`（预览 + 执行 + `eda_execution`）、故障注入回滚；SKILL.md W4–W6 | **离线 + 真机闭环完成**（T2.1/T2.3/T3.3/T3.2 ✅；`eval/report.md` D2a/D2b/D4 全 PASS；真实样板 Case 3 真机 Exit 0、重开 ERC/PCB 通过、待布线标记、ESP-IDF 真编译通过，见 [REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md)）；T3.4 宿主 H3–H6 通过、H7 Exit 6 通过 / Exit 7 未验证 | H7 Exit 7 未验证；跨模型 PR 审 |
| **Phase 4 · 宿主跑透与验收固化** | Day 11–12 | 主力宿主跑满全部案例 + 固化目标验收表；四宿主冒烟 H1–H7 | **部分完成**：T4.1 离线验收已落位；dsh H1–H6 通过、H7 部分通过（Exit 6 通过 / Exit 7 未验证）；kimi H1/H2/H4 通过（见 `eval/hosts.md`）；T4.2 全案例跑测与四宿主全覆盖未完成 | T4.2 全案例宿主跑测；H7 Exit 7 可实测性；codex/zcode 未验证 |
| **Phase 5 · 交付打磨与录屏** | Day 13–14 | 文档同步、中文 README 一键复现冷启动复测、2 分钟演示视频、提交赛事 | **T5.0 ✅；T5.1 README 冷启动复测已跑通并回填偏差**（`eval/coldstart.md`）；T5.2 演示视频未录（已备演示脚本见 `docs/DEMO_SCRIPT.md`） | 录屏需人工执行 |

### 0.1 分工原则（v2.0 新增，协调者与所有车道遵守）

| # | 原则 | 适用对象 | 执行方式 |
| :-: | :--- | :--- | :--- |
| **P1** | **难文档由强模型一次写对** | `docs/SKILL_SPEC.md`、`SKILL.md` 正文、`docs/INTERFACES.md` 的任何字段级变更、`configs/schemas/*.json`、`pin_contract.yaml` Schema | 交给强模型在**一个**会话内写完，不在多个弱会话间拼接；产出后按 §0.1 P4 做跨模型审查；合并前跑 §0.2 的全局一致性核对 |
| **P2** | **无依赖车道第一天并行** | 车道 A 约束库数据（T1.2，✅ 已随 PR #5 落位）/ 车道 B 解析器+基线（T0.5、T1.1、T1.3）/ 车道 C EDA 桥接+回滚（T2.2、T3.2）/ 车道 S Skill 骨架（T1.5、T1.6） | 四车道只以 [INTERFACES.md](./INTERFACES.md) 为耦合点，各自独立 worktree 与 PR；互不等待、互不合并对方分支 |
| **P3** | **小改动协调者直核直合** | 文档错别字/链接修复、`tests/fixtures/` 证据替换、单文件非契约变更（不改 INTERFACES 字段）、CI 配置微调、README 同步 | 协调者直接核对 diff 后合并，不开跨模型审查；仍须 CI 绿 |
| **P4** | **审查分级** | (a) **难文档与写逻辑**：`SKILL.md` / `SKILL_SPEC.md` / INTERFACES 变更 / Schema / 任何带写入或回滚的代码（`tx/`、`lceda/`、`remap`、`sync --apply`）→ **跨模型审**（由与作者不同的模型/宿主复审，重点核对字段级一致性与红线）；(b) **小改动** → 协调者核（同 P3）；(c) 只读解析器与纯数据 YAML → 协调者核 + CI 门禁 | 跨模型审的结论写进 PR 评论；被审出字段级不一致的 PR 退回重写，不"边合边改" |
| **P5** | **契约变更同 PR 同改** | 任何改 INTERFACES 字段名/类型/默认值/退出码的 PR | 同一 PR 内同步 `docs/SKILL_SPEC.md` §3/§4、`docs/ARCHITECTURE.md` §5、`docs/PRD.md` §5.3/§7 的对应描述，并在 PR 描述贴出 §0.2 核对结果 |

### 0.2 合并前全局一致性核对（协调者脚本化执行，结果贴 PR）

```bash
# 1) 关键标识在 docs/ 内的语义一致（人工逐条确认，不能只看数量）
grep -rn --include=*.md -E "\-\-apply --confirm|\-\-plan-id|\-\-resolve|\-\-headless|writes_performed|STALE_PLAN_INPUT_CHANGED|PLAN_TAMPERED|expected_unrouted_ratsnest|待布线（Expected Unrouted）" docs/
# 2) Markdown 相对链接零断链（含锚点）
python scripts/check_doc_links.py            # T5.0 已落地，CI repo-guardrails 同步执行
# 3) 退出码表三处同源：INTERFACES §1.2 / SKILL_SPEC §3.3 / SKILL_SPEC §4.0 总表
# 4) 写入/快照/零写入表述五处同义：SKILL_SPEC §2.8 R1–R5 ↔ INTERFACES §1.2 "允许写入条件" & §2.5 两型摘要 ↔ PRD §1 & §9.2 ↔ ARCHITECTURE §1 ↔ 本文 T1.3/T1.5
#    （init 新建 = 唯一不经 --apply --confirm 的写入；零写入断言按 file_hashes_after 类型分 Raw/Post 两式）
```

---

## 1. Gate 0 · 工程骨架与接口契约（Serial Gate，最先合并）— T0.0–T0.3、T0.7 已完成

- [x] **T0.0** 入库最高开发规范 `AGENTS.md`（禁止复制 `.pi/` 与修改 `LiIon-555-Breathing-Light/`）
  - 依赖：无
  - 验收证据：`git log` 首笔提交包含 `AGENTS.md`；工作区无 `.pi/` 与样本改动。
- [x] **T0.1** 迁移根 `PRD.md` 至 `docs/PRD.md` 并修正相对路径引用，移除根部重复正文
  - 依赖：T0.0
  - 验收证据：`docs/PRD.md` 存在且根 `PRD.md` 已移除；全仓库 Git 跟踪 Markdown 相对链接静态扫描 0 断链。
- [x] **T0.2** 完成 `docs/ARCHITECTURE.md`、`docs/INTERFACES.md`、`docs/TASKS.md`、`docs/TEST_PLAN.md`
  - 依赖：T0.1
  - 验收证据：四份文档齐全；`INTERFACES.md` 字段级覆盖 CLI 五子命令、`pin_contract.yaml`、ESP32-S3 约束库与 `lceda-pro` 桥接协议。
- [x] **T0.3** 建立标准目录骨架 `src/`、`include/`、`tests/`、`scripts/`、`configs/`、`examples/` 最小占位，更新根 `README.md` 与 `.github/workflows/ci.yml`
  - 依赖：T0.2
  - 验收证据：目录占位无业务逻辑；CI 工作流在 PR 上实际运行转绿；无虚假「已通过」声明。
- [x] **T0.7（v2.0 新增）** 按「agent skill 为主体」重写总计划：`docs/PRD.md` v2.0、`docs/ARCHITECTURE.md` v2.0、`docs/INTERFACES.md` v1.2（含 PR #5 提请的 4 处契约对账回填）、新增 `docs/SKILL_SPEC.md` v1.0、`docs/TASKS.md` v2.0
  - 依赖：T0.2、PR #5（约束库数据，用于 INTERFACES §4 对账）
  - 验收证据：§0.2 核对通过（结果贴 PR）；CI 绿；PR 不 merge，等待 owner 审；合并后由协调者勾选。
  - 完成记录：[PR #6](https://github.com/foxxo1001/PinContract/pull/6) 已合入 `origin/main`（merge commit `34025e4`，2026-12-13），由协调者于 2026-12-16 在 `p1-tooling` 分支回勾。

---

## 2. Phase 0 · 风险前置技术 Spike（Day 1，对应 PRD §7.2 Story 0）

> **红线提醒（AGENTS.md §4.1）**：Phase 0 已验证的事实（七条坑、五条判据、回滚语义）以 [PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md) 为准并已回填 `docs/INTERFACES.md` §5.2/§8；未验证的（真实 ESP32-S3 样板、固件编译）仍不得凭臆测编写上层 `remap` 业务写入代码。

- [x] **T0.4** 验证本机 `lceda-pro 4.1.126` 环境与 555 只读参考样板网表/检查导出链路（前置探测）
  - 依赖：Gate 0、`LCEDA_PRO_BIN`、本地只读参考样板目录（环境变量 `PINCONTRACT_555_SAMPLE_DIR` 指向**含 `.eprj3` 入口文件的样板根目录**，默认路径为 `<repo>/LiIon-555-Breathing-Light`，内含 `LiIon-555-Breathing-Light.eprj3`；PowerShell 设置示例：`$env:PINCONTRACT_555_SAMPLE_DIR = "<repo>\LiIon-555-Breathing-Light"`）
  - 产出：`scripts/phase0_repin_spike.py`（仅在临时副本目录操作）、实测日志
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
- [x] **T0.5** 查实 `lceda-pro` 内部 JS API 并搭建最小真实 ESP32-S3 单页样板 + 可编译 ESP-IDF 固件（对齐 PRD §7.2 Story 0）
  - 依赖：T0.4
  - 产出：`scripts/phase0_spikes/` 已实测 5 个原子脚本（API 签名见报告 §11，已回填 `docs/INTERFACES.md` §8）、最小真实 ESP32-S3 单页 `.eprj3`（含 LED/I2C/按键等已布线外设）与可编译 ESP-IDF 固件骨架（`board_pins.h` + `CMakeLists.txt`，落位 `examples/esp32s3-demo/`）
  - 验收证据：命令日志记录经 `lceda-pro doc api` 核实的真实 API 签名与 `--headless` 实测可用性结论（✅ 已有，报告 §10–§11）；**ESP32-S3 最小样板与 ESP-IDF 固件实际通过编译/语法验证并留存构建日志**（前置过渡非 MCU 副本仅作为 API 探测，不得替代本退出证据）。
  - 完成记录（2026-12-26）：真实 ESP32-S3 文件夹化 `.eprj3` 样板落位 **`examples/esp32s3-real/`**（U1=ESP32-S3-WROOM-1-N16R8 + R8/D1/R5/R6/R3/R1/R2/SW1/J2/J3，7 个健康信号），由 `scripts/build_real_esp32s3_sample.py` + `scripts/real_eda_js/` 经 lceda-pro 4.1.128 无头 API 程序化创建（不手写坐标/底层文件），真实导出网表 `exports/esp32s3-real-Schematic.enet`（44,859 B）；`pin_contract.yaml` 与真实工程/网表/固件自洽并通过 `audit` Exit 0 / 7 aligned / 0 findings；固件 `examples/esp32s3-real/firmware/`（`set(IDF_TARGET esp32s3)`）用本机 ESP-IDF v6.1 真实 `idf.py build` 通过（`[1079/1079]`，`esp32s3_real.bin` 169,856 B）。证据与边界见 [REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md) 与 [tests/fixtures/real_eda/](../tests/fixtures/real_eda/README.md)。
- [x] **T0.6** 在真实 ESP32-S3 单页样板副本上跑通 1 次单信号换脚 + 非交互全量更新 PCB + 重开 ERC/PCB 检查闭环
  - 依赖：T0.5
  - 产出：Phase 0 Spike 验收报告补充章节（含真实 ESP32-S3 样板前后 `.enet` Diff、走线对比、重开 ERC/PCB JSON 与 ESP-IDF 固件编译校验记录）
  - 验收证据：自动化比对证明**旧脚脱网、新脚入网、其余端点与无关走线不变**；重开后预期飞线正确标记为「待布线（Expected Unrouted）」；旧脚残线真实 DRC 行为已记录并沉淀为校验规则；同步更新后固件编译验证通过。
  - 进展（2026-12-07 首次实测；2026-12-08 按审查意见整改后全量重跑；2026-12-08 收尾轮（飞线等待改为提前退出）四模式再重跑，夹具与报告哈希均指向本次运行；555 阶段当时未勾选）：
    - 闭环已跑通：改网络标号 → `pcb_Document.importChanges(undefined, true)` + `pcb_Document.save()` 非交互全量更新 PCB → `session close --destroy true` + `session list` 复核会话已不再是 alive 后重开读回校验。
    - 换脚事实：`CHG_LED_A` 由 `R4-2`（旧脚）换到 `U1-5`（新脚），被借网络 `PROG` 的幸存脚 `R3-1` 保持不变。
    - 自动化比对全过（`--mode full` 的 12 条判据逐条 PASS）：旧脚脱网（焊盘网络 `CHG_LED_A` → 空）、新脚入网（`PROG` → `CHG_LED_A`）、其余 **102 个物理焊盘**中除目标两脚外零变化、**457 条走线零变化**、`CHG_LED_A` 新增 **1 条** 253.21 单位待布线飞线、`importChanges`/`save` 均为 `true`、三个目标工程文件确实改写。
    - 重开后 DRC 0→5、ERC 1→3，已按 primitiveId 逐条归因（原网络残线 vs 已脱网旧脚焊盘；被借网络残线 vs 新入网焊盘；新脚未布线），明细与「原理图写完后注入失败 → 100% 原子回滚」证据见 [docs/PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md) 与 [tests/fixtures/phase0/](../tests/fixtures/phase0/)。
  - 完成记录（2026-12-26）：在 `examples/esp32s3-real/` 的临时副本上经生产 `pincontract remap --apply --confirm --plan-id 005a6ee39b04a377 --headless` 完成真实单信号换脚（`status_led`：U1 pad4/GPIO4 → pad38/GPIO2），`eda_execution.netlist_verification` 四项全 `true`（旧脚脱网/新脚入网/其余端点与无关走线不变），重开 ERC/PCB 检查无新增非预期错误（ERC 旧脚悬空/新脚不再悬空为预期；DRC 42→42 仅旧脚焊盘 No Connection 换新脚焊盘），预期飞线 1 条标 `待布线（Expected Unrouted）`，固件补丁 + `syntax_only` 通过且改后副本真实 ESP-IDF `idf.py build` rc=0，快照 `COMMITTED`、基线推进后 `audit` 仍 7/7 aligned；原始样本未被触碰，会话无残留。证据：`docs/REAL_EDA_REPORT.md`、`tests/fixtures/real_eda/`（含 `eda-reopen-checks.json`、`remap-real-run.json`、`firmware_idf_build.txt`）。555 样本的旧脚残线 DRC 行为仍保留在 [PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md) §6，并由桥接分类器 `_drc_unexpected` 按 TEST_PLAN §1.1 口径归因。

---

## 3. Phase 1 · 契约底座 + Skill 骨架（Day 2–4；四条无依赖车道第一天并行）

> 四车道只以 [INTERFACES.md](./INTERFACES.md) v1.2 为耦合点；各自独立 worktree 与 PR；难文档/契约变更走 §0.1 P1/P4。

### 车道 A · 约束库数据（纯数据 + Schema，协调者核 + CI 门禁）

- [x] **T1.2** 编写 ESP32-S3 确定性芯片约束库 YAML（`configs/mcu/esp32_s3_generic.yaml` 与 `esp32_s3_n16r8.yaml`）及字段级 JSON Schema（`configs/schemas/mcu_constraints.schema.json`）
  - 依赖：Gate 0
  - 产出：`configs/mcu/*.yaml`、`configs/schemas/mcu_constraints.schema.json`、`configs/README.md`（本地校验命令与设计约定）
  - 验收证据：覆盖全部 11 条核心 `rule_id` 与结构化 `peripheral_matrix` 并附数据手册章节号；CI `yaml-schema` 门禁实跑真实字段级 JSON Schema 校验并通过（且反例 `version: 9` 实测被拦截）。
  - 证据（[PR #5](https://github.com/foxxo1001/PinContract/pull/5)，2026-12-10 合并，5 项 CI 全绿）：两个 profile 过 Schema；9 条反向对照全部被拦（含 `version: 9`、删 `safe_candidate`、改规则 7 优先级 70→99）；`extends` 合并实测 49 脚 / 11 规则 / 14 锁定脚，优先级 10→110 与契约表逐项一致。
  - **v2.0 重划范围**（与 PR #5 范围声明一致）：原 T1.2 产出中的 `configs/schemas/pin_contract.schema.json` 并入 **T1.3**（随 `pincontract init` 落位）；`src/tools/constraints/` 加载器与「继承覆盖 / 规则匹配」单测并入 **T1.4**。PR #5 提请 docs 车道对账的 4 处契约偏差已随 T0.7 回填 INTERFACES §2.1 / §4 / §4.2 / §4.3（`GPIO33~37`、`audit_topology`、合并语义与 `replace_dedicated_functions` 预留键、规则 3 类别注记）；拆出 `PIN_UNAVAILABLE` 独立类别列为 T1.4 可选项。

### 车道 B · 解析器 + 基线（含 ESP32-S3 样板）

- [x] **T0.5**（见 §2）ESP32-S3 单页样板 + 可编译 ESP-IDF 固件 —— 已落位 `examples/esp32s3-real/`（完成记录见 §2 T0.5）。
- [ ] **T1.1** 在 Phase 0 最小 ESP32-S3 样板基础上补齐 Case 0 健康基线与 Case 1 埋雷集测试夹具（`examples/esp32s3-demo/`）
  - 依赖：T0.5
  - 产出：`examples/esp32s3-demo/` 健康基线版与 Case 1 9 项可审计埋雷验证夹具、ESP-IDF 桩头目录 `tests/fixtures/stub_include/`
  - 验收证据：健康基线版 `lceda-pro` 原生 ERC/PCB 零错误；固件 `board_pins.h` 通过编译与 CI `header-compile` 门禁。
- [x] **T1.3** 实现 `.eprj3`/`.enet` 网表解析器、`board_pins.h` 宏解析器与 `pin_contract.yaml` 基线初始化（`pincontract init`）
  - 依赖：T1.1（或 Phase 0 真实 `.enet` 样本）
  - 产出：`src/tools/netlist/`、`src/tools/firmware/parser.py`、`src/tools/contract/`、`src/cli/init.py`、`configs/schemas/pin_contract.schema.json`（`pin_contract.yaml` v1.0 字段级 Schema，自 T1.2 并入）
  - 验收证据：能从样板自动生成符合 `docs/INTERFACES.md` §3 的 `pin_contract.yaml`（含规范化 SHA-256 哈希与时间戳）；`init` 的 stdout JSON 与退出码严格匹配 INTERFACES §2.5（新建 `Exit 0 applied`、已存在 `Exit 10 CONTRACT_ALREADY_EXISTS`、裸目录 `Exit 10 INVALID_EPRJ3_ENTRY_PATH`）；新建写入走临时文件 + 同目录原子 rename，故障注入证明：写盘失败 → 删除临时文件、目标不存在、`Exit 1` + `error.details.cleanup_verified == true` + `file_hashes_after.contract_sha256 == null`；清理失败 → `Exit 7` + `integrity_anomalies[].state == "EXTRA_RESIDUAL_FILE"`；新建模式不建快照、不返回 `Exit 6`（INTERFACES §2.5）；CI `yaml-schema` 对 `examples/**/pin_contract*.yaml` 做真实字段级校验（反例 `version: 9` 被拦）；单元测试全绿。
  - 进展（2026-12-16 历史进展）：`src/tools/netlist/`、`src/tools/firmware/parser.py`、`src/tools/contract/`、`src/cli/init.py`、`configs/schemas/pin_contract.schema.json` 已落位；`tests/contract/`（哈希 / Schema 等价 / init 新建与覆写 / 故障注入 cleanup_verified 与 EXTRA_RESIDUAL_FILE）与 `examples/esp32s3-demo/pin_contract.yaml` 已由 `init` 生成并补充角色/约束（CI `yaml-schema` 字段级校验覆盖）；`tests/cli/test_init_cli.py`（真实子进程 stdout 单 JSON 与 UTF-8）全绿，`python -m pytest -q` 实测 **150 passed**、`python -m ruff check .` 通过。本地夹具为 `tests/fixtures/esp32s3_logic/` 手工逻辑替身（非真实样板）；`examples/**/pin_contract*.yaml` 的 CI Schema 校验与真实 `.enet` 证据随后已由 T0.5 真实样板与下方完成记录补齐。
  - 完成记录（2026-12-26）：真实 ESP32-S3 样板 `examples/esp32s3-real/` 已落位并由 `init` 从真实 lceda-pro 导出 `.enet` + 固件头生成基线（再补充 bus/role/constraints），`examples/**/pin_contract*.yaml` 均通过字段级 Schema 与哈希自洽校验；`audit` 在真实样板上 Exit 0 / 7 aligned / 0 findings。

### 车道 C · EDA 桥接 + 回滚（写逻辑，跨模型审）

- [x] **T2.2** 实现事务原子快照与 SHA-256 逐文件回滚管理器（`.pincontract_snapshots/`）
  - 依赖：Gate 0
  - 产出：`src/tools/tx/snapshot.py`、`tests/rollback/`
  - 验收证据：故障注入单测证明 `.eprj3`、固件与 `pin_contract.yaml` 100% 逐文件 SHA-256 还原，`manifest.json` 状态正确跃迁（`COMMITTED` / `ROLLED_BACK` / `ROLLBACK_FAILED`）。
  - 路径验收需覆盖 `--constraints-dir` 指向工作区根时的默认快照回退，以及环境变量和系统缓存候选重叠时的 `Exit 10` 零写入拦截。见 [INTERFACES.md §5.4](./INTERFACES.md#54-计划缓存事务快照隔离与原子回滚协议)。
  - 进展（2026-12-16 历史进展）：`src/tools/tx/snapshot.py`、`layout.py`、`plan_cache.py` 与 `tests/rollback/`（`test_snapshot_tx.py` / `test_tx_layout.py`，26 用例）已落位，覆盖逐文件原始字节还原（含 CRLF 保持）、`COMMITTED` / `ROLLED_BACK` / `ROLLBACK_FAILED` 状态跃迁、会话 destroy 先于文件恢复、`EXTRA_RESIDUAL_FILE`、工作区根回退与环境变量/系统缓存重叠 `Exit 10` 零写入；`python -m pytest -q` 实测 **150 passed**。
  - 完成记录（2026-12-26）：全量测试保持通过（232 passed）；真实 EDA 写入路径已实际产生 `COMMITTED` 快照与一次 `ROLLED_BACK` 回滚（`rollback_verified=true` / `mismatch_files=[]`），见 `docs/REAL_EDA_REPORT.md` §3。
- [x] **T3.2** 把 Phase 0 已验证的 EDA 链路生产化：`lceda-pro` 4.1.126+ headless 桥接器 + 原子脚本归位（含重开 ERC/PCB 校验与「待布线」分类器）
  - 依赖：Phase 0 报告（已实测的 5 个 JS 原子脚本与七条坑）
  - 产出：`src/tools/lceda/`（`bridge.py` + `js/{discover,read_state,repin_simple,pcb_sync,export_netlist}.js`）；`scripts/phase0_spikes/*.js` 保持为回归证据；目录表已同步 `AGENTS.md §2` 与 `docs/INTERFACES.md §5.2`
  - 验收证据：校验 `ok: true` + 业务载荷双重成功；异常与超时后 100% 销毁会话无窗口泄漏（`session list` 复核）；实现旧脚脱网/新脚入网/无关端点与走线不变/预期飞线标记「待布线」四项硬断言（输出字段即 INTERFACES §2.3 `eda_execution.netlist_verification` 与 `pcb_check.expected_unrouted_ratsnest`）；驱动器 `PLAN` 抽成配置，换样本不再改代码。
  - 进展（2026-12-17）：`src/tools/lceda/bridge.py` 与 `src/tools/lceda/js/`（`discover.js`/`read_state.js`/`pcb_sync.js`/`export_netlist.js` + 通用空闲目标脚 `repin_simple.js`）已落位；`LcedaProExecutor` 封装 `doctor`/`open --headless`/`invoke`/`session close --destroy`/`session list` 会话销毁复核与重开校验数据构造；`tests/remap/` 使用 Fake EDA 执行器验证了闭环与回滚（21 用例）。
  - 完成记录（2026-12-26）：生产桥接在真实 ESP32-S3 样板副本上真机跑通（lceda-pro 4.1.128，步骤 `baseline_read`→`repin_schematic`→`pcb_import_changes_and_save`→`export_updated_netlist`→`reopen_and_read`，每步外层 `ok:true` + JS 业务断言，所有会话 `session close --destroy true` + `session list` 复核无 alive 残留）；`repin_simple.js` 按 4.1.128 实测改为「删旧导线 + 正交路由 + `addNetLabel`」并新增通用正交避障路由；桥接按 TEST_PLAN §1.1 对 ERC/DRC 增量做 `primitiveId` 归因过滤（`_erc_unexpected`/`_drc_unexpected`），在真实写入/重开路径输出四项 `netlist_verification=true` 与 `待布线（Expected Unrouted）` 飞线；`PLAN` 经 `--plan-file`/计划缓存配置，换样本不改代码（`scripts/build_real_esp32s3_sample.py` 可重建样板硬件工程）。`docs/INTERFACES.md §5.2` 与 `AGENTS.md §2` 已同步生产脚本角色与目录表。证据：`docs/REAL_EDA_REPORT.md`、`tests/fixtures/real_eda/`。

### 车道 S · Skill 骨架（难文档，强模型一次写对 + 跨模型审）

- [x] **T1.5** 按 [SKILL_SPEC.md §2](./SKILL_SPEC.md) 落地 `SKILL.md` v0 与安装脚本
  - 依赖：本 PR（SKILL_SPEC v1.0）；T5.0 中「根 `AGENTS.md` §2 目录表加入 `.agents/skills/`」须先于或随本任务合并（当前目录表未列该目录）
  - 产出：`.agents/skills/pincontract/SKILL.md`（≤ 350 行；frontmatter 仅 `name` + `description` ≤ 500 字符）、`.agents/skills/pincontract/references/`（`exit-codes.md`、`remap-plan.md`，从 SKILL_SPEC §3/§4 精简）、`scripts/install_skill.py`（`--scope user|project`、`--link`、`--brand-dirs`）
  - 验收证据：frontmatter 经四宿主规则校验（kebab-case 名、description 计数 ≤ 500）；正文 10 节齐全且与 SKILL_SPEC §2.12 骨架一致，S5 的 R1–R5 与 SKILL_SPEC §2.8 **逐字一致**（含 `init` 新建例外与 SKILL_SPEC §3.5 分型零写入断言）；在主力宿主中通过冒烟 H1–H2（被发现、被触发并复述工作流）；`install_skill.py` 安装后目标目录只含 `SKILL.md` 与 `references/`。
  - 进展（2026-12-17 历史进展）：`.agents/skills/pincontract/SKILL.md`（106 行，frontmatter 仅 `name` + `description`，description 391 字符）、`references/exit-codes.md`、`references/remap-plan.md` 与 `scripts/install_skill.py`（`--scope user|project`、`--link`、`--brand-dirs`）已落位；`tests/skill/test_skill.py` 4 用例覆盖 frontmatter/10 节顺序/R1–R5 与禁止事项逐字核对/安装目标只含 `SKILL.md` 与 `references/`/Kimi 用户级根与品牌目录/`--link`；`AGENTS.md §2` 目录表已加入 `.agents/skills/pincontract/`。
  - 完成记录（2026-12-26）：P0 主力宿主 dsh 0.3.0-rc.5 冒烟 H1（项目级 `.agents/skills` 被发现）与 H2（读取 SKILL.md 并复述工作流 W0–W2/W3–W6）通过；kimi 2.11.0 H1/H2 也通过（`eval/hosts.md`、`eval/evidence/`）。
- [x] **T1.6** 建立 `pincontract` 统一入口骨架：stdout JSON 包络、退出码、`--help`、`unknown` 子命令、打包
  - 依赖：Gate 0
  - 产出：`pyproject.toml`（控制台入口 `pincontract`、支持 `python -m pincontract`）、`src/cli/main.py`（包络/退出码/`--format`/全局参数；`--help` 为默认/JSON 调用下唯一非 JSON 输出，显式 `--format markdown` 输出 Markdown）、`tests/cli/`
  - 验收证据：五个子命令在"未实现"状态下返回 `Exit 1 INTERNAL_ERROR` 包络而非崩溃；`pincontract foo` 返回 INTERFACES §1.3 示例 B 的 `unknown` 包络（`Exit 10 UNKNOWN_SUBCOMMAND`）；`pincontract --help` 退出码 0；单测覆盖包络字段与退出码表（0–13 含保留的 13）。
  - 进展（2026-12-16 历史进展）：`pyproject.toml`、`src/cli/main.py`、`render.py`、`src/tools/exit_codes.py`、`errors.py` 与 `tests/cli/`（32 用例，含 `test_init_cli.py` 真实子进程用例）已落位；`tmp/venv` 内 `pip install -e . --no-deps` 成功，控制台入口 `pincontract --help` 退出码 0、`pincontract foo` 输出 `UNKNOWN_SUBCOMMAND` 包络并返回 10，`python -m pincontract --help` 可用；`python -m pytest -q` 实测 **150 passed**、`python -m ruff check .` 通过。
  - 完成记录（2026-12-26）：`tests/cli` 32 用例 + 真实子进程入口校验保持全绿；`eval/coldstart.md` 复测 `pincontract --help`/`pincontract foo`/`python -m pincontract`/`python -m src` 全部符合契约；2026-12-26 全量测试 **232 passed**。

---

## 4. Phase 2 · 只读工具闭环（Day 5–6，对应 Story 2 & Story 5 只读部分）

- [x] **T1.4** 实现三方状态机引擎与跨层语义审计命令（`pincontract audit`），并落位约束库加载器
  - 依赖：T1.2、T1.3、T1.6
  - 产出：`src/cli/audit.py`、`src/tools/contract/state_machine.py`、`src/tools/constraints/`（加载 `configs/mcu/*.yaml` + Schema 校验 + `extends` 合并 + 规则匹配，自 T1.2 并入）、`tests/audit/`、`tests/constraints/`
  - 验收证据：Case 1 预设 ESP32-S3 P0 埋雷（GPIO45 Strapping、PSRAM、ADC2+Wi-Fi、I2C 缺上拉、UART 错接、软硬错配）100% 检出；健康基线 0 条 P0 误报；stdout JSON 严格匹配 `INTERFACES.md` §2.1；零写入哈希断言通过；**不调用任何模型**（无 `--no-llm` 参数）；单测验证 `extends` 合并（49 脚 / 11 规则 / 14 锁定脚）与 11 条 `rule_id` 按 `priority` 10→110 匹配。可选项：拆出 `findings[].category = "PIN_UNAVAILABLE"`（须先改 `mcu_constraints.schema.json` 的 `const`，再同步 INTERFACES §2.1 与 SKILL_SPEC §3.6）。
  - 进展（2026-12-16，分支 `p1-tooling`，**部分实现，未勾选**）：约束库加载器与规则引擎 `src/tools/constraints/` 落位，`tests/constraints/test_loader.py`（9 用例）覆盖 Schema 校验、`extends` 合并 49 脚 / 11 规则 / 14 锁定脚、反例 `version: 9` 拦截与循环继承检测；`src/tools/contract/state_machine.py` 与 `src/tools/audit/engine.py` 草稿已可导入（本轮修正相对导入层级）。**尚缺**：`src/cli/audit.py` 未接线（`audit` 子命令仍返回 `SUBCOMMAND_NOT_IMPLEMENTED`）、`tests/audit/` 0 用例，Case 1 检出与误报验收未实跑。
  - 进展（2026-12-17 历史进展）：`src/cli/audit.py` 已接线（`--eprj3`/`--netlist`/`--firmware-header`/`--profile`/`--fail-on`/`--output` 受保护路径校验，纯只读，`--export-netlist` 待 T3.2 真机链路）；`src/tools/audit/engine.py` 修正状态机告警 `rule_id`（`SYNC_DRIFT`/`THREE_WAY_CONFLICT`/`ORPHAN_SIGNAL`）；`tests/audit/test_audit.py` 10 用例全绿（Case 0 健康基线 0 P0/0 误报；Case 1 9 项埋雷 10 个 `rule_id` 全检出含网表/固件双锚点；`--fail-on` 四档；报告导出；`PROTECTED_OUTPUT_PATH` 零写入；外部原始字节哈希不变）。后续已由完成记录补齐（真实 ESP32-S3 样板 `audit` Exit 0 / 7 aligned / 0 findings）。
  - 进展（2026-12-24）：`examples/esp32s3-demo/` 健康基线（含角色/总线/约束）`audit` Exit 0、0 findings，`tests/examples/test_example_demo.py` + `eval/report.md` Case 0 覆盖；Case 1 九项埋雷在 `run_eval.py` 中 10/10 `rule_id` 命中。
  - 进展（2026-12-26）：可选项 `PIN_UNAVAILABLE` 独立类别已完成——`configs/schemas/mcu_constraints.schema.json`（`category` 枚举 + 规则 3 `const`）、`configs/mcu/esp32_s3_generic.yaml`（规则 3 `category: PIN_UNAVAILABLE`）、`docs/INTERFACES.md` §2.1、`docs/SKILL_SPEC.md` §3.6/§7 #13 与 `tests/`（`tests/audit`、`tests/constraints`、`tests/guardrail`）已同步更新；`python -m pytest -q` 实测 **232 passed**（2026-12-26 复跑确认）。
  - 完成记录（2026-12-26）：真实 ESP32-S3 样板 `examples/esp32s3-real/` 上 `audit` Exit 0 / 7 aligned / 0 findings / 零写入；Case 0（0 findings/7 aligned）与 Case 1（9 项埋雷、10/10 `rule_id` 命中）在 `run_eval` 与 `tests/audit` 通过；真实 `--export-netlist` 由 T3.2 生产桥接覆盖（`audit` 只读主路径不需调用）。
- [x] **T3.1** 实现确定性非法拦截与追问内核（`pincontract guardrail` + 写前二次硬拦截）
  - 依赖：T1.2、T1.4、T1.6
  - 产出：`src/tools/guardrail/`、`src/cli/guardrail.py`、`tests/guardrail/`
  - 验收证据：Case 4（`GPIO0`/`GND`/`3V3`/PSRAM/仅输入脚作输出）100% 返回 Exit 4 且四项文件 SHA-256 零变化；已占用/欠约束场景返回 Exit 5 并输出合法备选（`alternatives[]`）与追问选项（`clarification_questions[]`）；`--action check_pin` 可不绑定信号独立探测。
  - 进展（2026-12-17）：`src/tools/guardrail/core.py`、`src/cli/guardrail.py` 与 `tests/guardrail/test_guardrail.py`（19 用例）全绿：GRD-01 电源/地网络、GRD-02 锁定脚迁入/迁出、GRD-03 Flash/Octal PSRAM、GRD-04 仅输入/不可用脚均 Exit 4；GRD-05 已占用/欠约束与 USB JTAG 均 Exit 5 并带 `clarification_questions[]`；`GUARDRAIL_INPUT_MISMATCH` Exit 10；`--action sync` 可检当前 hw_pin；外部原始字节哈希逐项不变。
  - 完成记录（2026-12-26）：`run_eval` Case 4（8/8 检查通过：Exit 4/5 与零写入）与 `tests/guardrail` 覆盖 GRD-01~05 及 `PIN_UNAVAILABLE` 类别（GPIO22）；宿主 dsh 实测 H4（Exit 4 零写入）与 H5（Exit 5 按 `clarification_questions[]` 追问）通过（见 `eval/hosts.md`）。

---

## 5. Phase 3 · 写入闭环（Day 7–10，对应 Story 3 & Story 4 & Story 5 写前护栏）

- [x] **T2.1** 实现 `board_pins.h` 最小侵入式 Unified Diff 补丁生成器与双模式编译校验器（`idf_build` / `syntax_only`）
  - 依赖：T1.3
  - 产出：`src/tools/firmware/patcher.py`、`src/tools/firmware/verifier.py`、`tests/sync/`
  - 验收证据：补丁仅改目标宏数值并保持原宏风格（`45` vs `GPIO_NUM_45`）与无关注释；编译校验失败时返回非零退出码并截取日志；编译输出隔离在事务 `build_tmp/`。
  - 完成记录（2026-12-17）：`src/tools/firmware/patcher.py`、`src/tools/firmware/verifier.py` 落位；`tests/sync/test_patcher.py`（4 用例）验证最小侵入 token 替换/保留括号与 `GPIO_NUM_` 前缀/CRLF/BOM/非法宏与越界拒绝；`tests/sync/test_verifier.py`（5 用例）验证 `syntax_only` 通过/失败、`--verify-cmd` 覆盖、缺 `idf.py` 时 `Exit 12`、`idf_build` 命令将 `-B` 指向隔离 `build_tmp`；`python -m pytest -q` 实测 **226 passed**、`python -m ruff check .` 通过。
- [x] **T2.3** 实现 `pincontract sync`（默认 Dry-Run、单边同步、编译验证、基线推进与 `CONFLICT_DIVERGED` 三方裁决）
  - 依赖：T1.4、T2.1、T2.2、T1.6
  - 产出：`src/cli/sync.py`、`tests/sync/`
  - 验收证据：Case 2（HW→FW 单边同步）通过编译且三方对齐；Case 5（双边异值冲突）返回 Exit 3 且零写入；`--resolve` 四种裁决路径单测全绿。
  - 混合批次应注入 `COMMITTED` 后的缓存 I/O 失败，验证 `Exit 8` 如实报告已提交文件、成功计划及逐信号失败，并验证 Dry-Run 重试可从已提交状态取得计划。见 [INTERFACES.md §2.2](./INTERFACES.md#22-pincontract-sync硬件单边变更同步固件--双边冲突裁决)。
  - 进展（2026-12-17 历史进展）：`src/tools/sync/engine.py`、`src/cli/sync.py` 与 `tests/sync/test_sync.py`（12 用例）全绿：Dry-Run 生成最小 Unified Diff 且零写入；`--apply --confirm --verify-mode syntax_only` 应用补丁、校验、推进基线并复跑 `audit` 三方对齐（7/7 ALIGNED）；新脚命中 PSRAM/Strapping Exit 4、USB JTAG Exit 5、双边冲突 Exit 3 与 `--resolve` 的 `use_hw`/`use_fw_remap`/`set_pin:GPIOx`/`abort` 路径；编译失败 Exit 6 且外部哈希 100% 还原；缺工具链 Exit 12 零写入。**未完成**：真实样板 Case 2/5 验收。
  - 进展（2026-12-24）：补 `COMMITTED` 后委托计划缓存写失败的 Exit 8 专项用例（`tests/sync/test_sync.py::test_exit8_after_commit_when_delegated_plan_persist_fails`，以及 `scripts/run_eval.py` 的 `case_sync_exit8` 真 CLI 注入）：Exit 8 如实报告已提交固件/基线与逐信号失败，`--resolve uart_tx=use_fw_remap` Dry-Run 重试从已提交状态取得委托计划。
  - 完成记录（2026-12-26）：`tests/sync`（含 Case 2/Case 5/`--resolve` 四路径/Exit 8）与 `run_eval` 的 `case2`/`case5`/`case_sync_exit8` 全 PASS；`syntax_only` 与 ESP-IDF v6.1 `idf_build` 路径均已实测（`examples/esp32s3-real/firmware` 真编译 rc=0）。
- [x] **T3.3** 实现 `pincontract remap` 完整闭环（预览出带 `plan_id` 的 Plan → 确认后写回 + 校验 + 固件同步 + 失败回滚）
  - 依赖：T2.2、T2.3、T3.1、T3.2、T1.6
  - 产出：`src/cli/remap.py`、`tests/remap/`、`tests/rollback/`
  - 验收证据：预览模式 `--signal <id> --target-pin auto`（原话 `--request` 仅记录进 `plan.request_text`，不参与 `plan_id`）；Case 3 端到端在 ESP32-S3 工程副本实跑通过（`--headless`），`eda_execution.netlist_verification` 四项全 `true`、`pcb_check.expected_unrouted_ratsnest[].label == "待布线（Expected Unrouted）"`；5 类回滚故障注入全部返回 Exit 6 且 SHA-256 逐文件 100% 还原；`Exit 10 STALE_PLAN_INPUT_CHANGED` / `PLAN_TAMPERED` 用例通过。**不含任何意图解析代码**（由宿主完成）。
  - 进展（2026-12-17 历史进展）：`src/cli/remap.py`、`src/tools/remap/engine.py`、`src/tools/remap/plan.py` 与 `tests/remap/test_remap.py`（21 用例）已落位：预览 Plan/`plan_id`（`request_text` 不参与）、auto 候选排序、允许从 GPIO45 Strapping 迁出、Exit 3/4/5 零写入、互斥参数 Exit 10、`PLAN_TAMPERED`/`STALE_PLAN_INPUT_CHANGED`/`PLAN_NOT_FOUND`、缺 `lceda-pro` Exit 11 零写入；Fake EDA 执行器下应用补丁+编译校验+基线推进并通过 `audit` 7/7 ALIGNED；EDA 失败/校验失败/编译失败均 Exit 6 逐文件还原；会话销毁失败 Exit 7 并报 `SESSION_STILL_ACTIVE`。**未完成**：真实 `lceda-pro` 真机 Case 3 与真机回滚（依赖 T0.5/T3.2）；跨模型审。
  - 进展（2026-12-24）：`scripts/run_eval.py` Case 3 用真实 CLI 跑预览（Exit 0 dry_run / 16 位 `plan_id` / 外部零写入）与缺 `lceda-pro` 拒绝（Exit 11 零写入）；apply 经 `offline-simulated` EDA 执行器验证 6 项硬判据与回滚，并在 `eval/report.md` 如实标注。
  - 完成记录（2026-12-26）：真实 ESP32-S3 样板副本上 Case 3 端到端真机实跑通过（`--headless`，`plan_id=005a6ee39b04a377`，Exit 0 / `applied`），`netlist_verification` 四项全 `true`、`erc_check.passed=true`、`pcb_check.passed=true`、`expected_unrouted_ratsnest[].label == "待布线（Expected Unrouted）"`、`fw_verification.passed=true`、快照 `COMMITTED`、`baseline_updated=true`；开发期一次真机导出校验失败返回 Exit 6 且 `rollback_verified=true` / `mismatch_files=[]`；离线 5 类回滚故障注入、`Exit 10 STALE_PLAN_INPUT_CHANGED`/`PLAN_TAMPERED` 由 `tests/remap` + `tests/rollback` + `run_eval` 覆盖。证据：`docs/REAL_EDA_REPORT.md`、`tests/fixtures/real_eda/`。
- [ ] **T3.4** `SKILL.md` v1：补齐 W4–W6 工作流、Exit 3/5 追问话术、apply 前确认模板、Exit 6/7 处置
  - 依赖：T2.3、T3.3、T1.5
  - 产出：`.agents/skills/pincontract/SKILL.md` 更新、`references/remap-plan.md`
  - 验收证据：在主力宿主中通过冒烟 H3–H7（调用 / 零写入 / 追问 / 确认 / 回滚）；正文仍 ≤ 350 行；跨模型审通过。
  - 进展（2026-12-17）：W4–W6、Exit 3/5 话术、apply 前确认模板、Exit 6/7 处置已随 SKILL.md v0（106 行）与 `references/remap-plan.md` 落位并通过 `tests/skill` 结构校验。
  - 进展（2026-12-26，**未勾选**）：P0 宿主 dsh 冒烟 H3/H4/H5/H6 通过、H7 部分通过（Exit 6 通过、Exit 7 未验证）；`SKILL.md` 保持 106 行并通过 `tests/skill`；跨模型审与 H7 Exit 7 仍待补（`eval/hosts.md`）。

---

## 6. Phase 4 · 宿主跑透、评测固化与 P1 加分项（Day 11–12，对应 Story 6）

- [ ] **T4.1** 编写一键端到端验收与宿主跑测记录脚本（`scripts/run_eval.py`）
  - 依赖：T1.4、T2.3、T3.1、T3.3
  - 产出：`scripts/run_eval.py`、输出落盘 `eval/runs/<host>/<case>-<ts>/`（已忽略；含每次工具调用的 argv / stdout JSON / 退出码 / 用户确认点）及汇总报告 `eval/report.md`
  - 验收证据：自动分别统计四大独立验收维度 + 墙钟耗时 + Skill 可发现性 H1–H7，绝不混算总通过率。
  - 进展（2026-12-24）：`scripts/run_eval.py` 落位并在 `examples/esp32s3-demo/` 临时副本上实跑 13 个用例（Case 0–5、Exit 8 混合批次、FI-01~04），按 D1/D2a/D2b/D3/D4 独立统计、记录每步 argv/stdout/退出码/耗时到 `eval/runs/local/<ts>/`，汇总写 `eval/report.md`（D1 2/2、D2a 2/2、D2b 1/1、D3 3/3、D4 5/5 PASS）；Skill 仅做静态结构检查（4/4）。
  - 进展（2026-12-26）：宿主冒烟记录落位 `eval/hosts.md`（dsh H1–H6 通过、H7 部分通过 Exit 6 通过/Exit 7 未验证；kimi H1/H2/H4 通过）；`run_eval.py` 保持不复跑宿主而只做离线确定性验收；**仍未勾选**：H1–H7 全量（尤其 Exit 7）与主力宿主全案例跑测（T4.2）。
- [ ] **T4.2** 选定 1 个主力宿主完整跑通全部 5 个可运行案例与故障注入，回填目标验收表
  - 依赖：T4.1、P0 宿主 dsh（2026-12-26 拍板）
  - 产出：`eval/report.md`、更新根 `README.md` 与 `docs/TEST_PLAN.md` 实测数据
  - 验收证据：可复现命令 + 原始日志锚点 + 四项维度实测分项表 + 冒烟 H1–H7 结果。
  - 进展（2026-12-26，**未勾选**）：P0 宿主 dsh 已实测 H1–H6 通过、H7 部分通过（Exit 6 场景通过 / Exit 7 未验证）；未在 dsh 中完整执行 Case 0–5 + D4 全量（`eval/hosts.md`）。
- [ ] **T4.3** 四宿主冒烟实测（Codex / Kimi Code / zcode / dsh 各跑 H1–H7）
  - 依赖：T1.5、T3.4
  - 产出：`eval/hosts.md`（每宿主：发现路径实测值、frontmatter 接受情况、触发方式、核对命令、H1–H7 结果）
  - 验收证据：把 [SKILL_SPEC.md §5.2](./SKILL_SPEC.md) 中标 🔶 的项逐条改为 ✅ 或如实记录差异（如 dsh `<agentsHome>` 默认值、Codex 核对命令）；不适用项写明原因。
  - 进展（2026-12-26，**未勾选**）：`eval/hosts.md` 已记录 dsh H1–H6 通过 / H7 部分通过、kimi H1/H2/H4 通过；codex 默认端点网络不可达（可经本地 magpie 网关绕路但未跑冒烟）、zcode 本机未安装；dsh `<agentsHome>` 用户级默认值仍未确证（项目级 `.agents/skills` 已实测发现）。
- [ ] **T4.4 [P1 加分]** 多宿主横向对比表
  - 依赖：T4.2、T4.3（仅在 P0 全部 100% 通过后启动）
  - 产出：`eval/report.md` 四宿主横向对比表
  - 验收证据：同一套案例脚本产出各宿主真实分项数据。

---

## 7. Phase 5 · 文档同步、交付打磨、冷启动复测与演示录屏（Day 13–14）

- [x] **T5.0** 同步仓库内旧表述到 Skill 形态（小改动，协调者直核直合）
  - 依赖：本 PR 合并
  - 产出：根 `AGENTS.md`（§1.1 项目定位、§1.2「1 个 CLI 入口」、§2 目录表加 `.agents/skills/`、§5 `src/` 行去掉"AI 编排层"、§8 待拍板项 #2 改为主力宿主）、根 `README.md`（项目简介、文档索引加 `SKILL_SPEC.md`、当前阶段与里程碑改为 Skill 形态、环境前置去掉"大模型 API Key"、复现步骤加 skill 安装并把 Case 3 的 `remap --request "…"` 改为 `--signal status_led --target-pin auto --request "…"`）、`src/README.md`（删 `src/agent/`）、`scripts/README.md`（`scripts/lceda_js/` 改为实测脚本名 `scripts/phase0_spikes/*.js`）、`docs/TEST_PLAN.md`（§0 红线约束的"模型跑测基线"改读为"宿主跑测基线 + Skill 可用性"，对应 [PRD.md §6](./PRD.md) 第 6/7 行；§2 Case 3 的调用方式同步为宿主解析后的 `--signal`；FI-01/FI-02 的 `remap_netlabel.js`/`update_pcb_and_save.js` 改为 `repin.js`/`pcb_sync.js`；§5 "模型跑测矩阵"改为"宿主跑测矩阵"并增加 H1–H7 冒烟列）、`scripts/check_doc_links.py`（§0.2 第 2 项）
  - 验收证据：`grep -rn "AI 编排层\|src/agent\|LLM_PROVIDER_ERROR.*大模型\|no-llm\|大模型 API Key\|lceda_js" --include=*.md .` 零命中（`docs/` 中说明"已删除"的历史记述除外）；文档链接扫描零断链。
  - 完成记录（2026-12-24）：`AGENTS.md`、`README.md`、`src/README.md`、`scripts/README.md`、`tests/README.md`、`configs/README.md`、`include/README.md`、`docs/TEST_PLAN.md` 已同步到 Skill 实际状态；新增 `scripts/check_doc_links.py`（GitHub slug 锚点规则）并接入 CI `repo-guardrails`；全仓 27 个 Markdown 相对链接/锚点 0 断链。
- [ ] **T5.1** 完善根 `README.md` 一键复现指南与异常处理手册，第三方视角冷启动全流程复测
  - 依赖：T4.2、T5.0
  - 验收证据：全新目录/副本严格按 README 命令逐条执行全部案例通过（含"在宿主里一句话触发"与"命令行直跑"两条路径），更新实际命令与输出示例。
  - 进展（2026-12-24）：根 `README.md` 已重写为一键复现指南（离线 `pytest`/`ruff`/`run_eval.py`/`check_doc_links.py` + 手工分步 + skill 安装 + 真实性边界与未验证项）。
  - 进展（2026-12-26，**未勾选**）：全新临时副本冷启动复测通过（`pip install -e ".[dev]"` → pytest 232 passed/107s → ruff → run_eval 13/13 PASS → doc links 0 断链；手工分步与 skill 安装亦通过），偏差与 README 修改已回填（`eval/coldstart.md`）；dsh 宿主路径 H1–H6 实测通过（`eval/hosts.md`），但第三方冷启动「宿主里一句话」全链路仍待 T4.2 完整跑测。
- [ ] **T5.2** 录制 2 分钟紧凑演示视频并完成赛事提交自检
  - 依赖：T5.1
  - 验收证据：覆盖「在宿主里一句话 → 先出方案 → 确认后安全换脚 → 重开检查 + 待布线标记 + 零静默破坏」与「硬件改脚 → 自动同步固件 + 编译对齐」两大核心镜头；仓库提交历史连续清晰、无敏感凭证或临时快照残留。
  - 进展（2026-12-26，**未勾选**）：2 分钟屏幕录像需人工录制（编码代理不伪造视频）；已准备可逐步演示的脚本文档 [DEMO_SCRIPT.md](./DEMO_SCRIPT.md)。

---

## 8. 下游并行车道协作提示（依赖图）

```text
[Gate 0: 已合并（含 T0.7 随 PR #6 合并）] ── [四车道据此开工]
   ├── Lane A (Phase 1): 约束库数据 configs/mcu/*.yaml + configs/schemas/mcu_constraints.schema.json   [T1.2 ✅ PR #5 已合并；余 pin_contract.schema.json 随 T1.3]
   ├── Lane B (Phase 1): ESP32-S3 样板+固件 → 夹具 → 解析器 → pincontract init            [T0.5 → T1.1 → T1.3]
   ├── Lane C (Phase 1): 快照/回滚管理器 → Phase 0 EDA 链路生产化                        [T2.2, T3.2]
   └── Lane S (Phase 1): SKILL.md v0 + install_skill.py → pincontract 统一入口骨架        [T1.5, T1.6]
                 │
                 ▼
Phase 2 (只读闭环):   audit [T1.4]  guardrail [T3.1]                 ← 依赖 A + B + S
Phase 3 (写入闭环):   patcher/verifier [T2.1]  sync [T2.3]  remap [T3.3]  SKILL.md v1 [T3.4]   ← 依赖 C + Phase 2
Phase 4 (宿主跑透):   run_eval [T4.1]  主力宿主 [T4.2]  四宿主冒烟 [T4.3]  对比 [T4.4 P1]
Phase 5 (交付):       文档同步 [T5.0]  README 冷启动 [T5.1]  录屏 [T5.2]
```
