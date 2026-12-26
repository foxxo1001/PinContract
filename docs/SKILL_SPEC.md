# SKILL_SPEC.md — PinContract Agent Skill 说明书与工具脚本接口规格（SSOT）

> **文档状态**：v1.0（Skill 形态定稿；对应 [PRD.md](./PRD.md) v2.0、[ARCHITECTURE.md](./ARCHITECTURE.md) v2.0、[INTERFACES.md](./INTERFACES.md) v1.2）  
> **适用范围**：`SKILL.md` 的完整结构、内容与安全规则；每个工具脚本的接口规格（脚本名、入参、stdout JSON、退出码）；四宿主（Codex / Kimi Code / zcode / dsh）发现与加载 skill 的差异与适配。  
> **变更铁律**：任何脚本的字段名、类型、默认值、退出码以 [INTERFACES.md](./INTERFACES.md) 为字段级真相源；本文 §3/§4 是**面向宿主**的提炼视图，三者必须在**同一 PR** 内同改（见 §0.2）。  
> **标记说明**：✅ **已实测**（附证据）；🔶 **待核对**（有来源但未在本机实测）；🔵 **待拍板**；`TODO` **未实现/未验证**，不得写成"通过"。
> **v1.0 审查修订（[PR #6 review 6278214709](https://github.com/foxxo1001/PinContract/pull/6#pullrequestreview-6278214709)）**：C1 R1/R2 明确 `init` 新建模式为唯一例外并写清原子 rename + 失败清理契约（§2.8、§4.1）；C2 R3 与 §3.5 零写入断言按 `file_hashes_after` 类型分两式；W1 §3.1 `--help` 例外限定为默认/JSON 调用；W2 §4.0/§4.6 补 T-EDA 退出码 `2`（argparse usage error）与脚本自身 `SystemExit` 的 `1`；W3 §2.1/§5.1/§5.3 用户级根改为"候选/默认回退根"（dsh 待 T4.3）。

---

## 0. 怎么读这份文档

### 0.1 术语

| 术语 | 含义 |
| :--- | :--- |
| **Skill** | 一个目录 `pincontract/`，内含 `SKILL.md`（必需）与可选 `references/`；由宿主发现并按需读取（§2.1） |
| **SKILL.md** | YAML frontmatter + Markdown 正文的说明书；告诉宿主"何时用、怎么用、什么不能做" |
| **宿主 / 宿主助手（Host Agent）** | 运行 SKILL.md 的大模型 Agent：Codex、Kimi Code、zcode、DeepSeek Harness（dsh）四者之一 |
| **工具脚本** | 确定性可执行入口，本文 §4 列出的 6 个（5 个 `pincontract` 子命令 T-INIT / T-AUDIT / T-GUARD / T-SYNC / T-REMAP + 1 个 Phase 0 EDA 驱动器 T-EDA）；宿主的"手脚"，不含任何模型调用 |
| **受保护制品** | [INTERFACES.md §1.1](./INTERFACES.md) 定义的 5 类路径：`.eprj3` 工程树、实际使用的 `.enet`、固件头文件与工程目录、`pin_contract.yaml`、`configs/` |
| **Plan / `plan_id`** | `remap` 预览模式产出的结构化换脚计划及其 16 位十六进制确定性 ID（[INTERFACES.md §2.3](./INTERFACES.md)） |
| **原话** | 用户最初的自然语言请求；宿主解析后仅作记录（§4.5 `--request`） |

### 0.2 契约优先级与一致性规则（上次三轮返工的教训，必须遵守）

1. **字段级真相源**：脚本入参名/类型/默认值、`data` 字段、`error.code`、退出码 → 以 `docs/INTERFACES.md` 为准。本文 §3/§4 逐表标注"来源：INTERFACES §x.y"，**只提炼、不发明**。
2. **同 PR 同改**：改 INTERFACES 任一脚本契约 → 同一 PR 内同步本文 §3/§4、[ARCHITECTURE.md](./ARCHITECTURE.md) §5 工作流、[PRD.md](./PRD.md) §5.3/§7 的对应描述；并在 PR 描述列出"核对过的引用清单"。
3. **编号稳定**：退出码 `0–13`、`schema_version`、状态枚举、`rule_id` 一经发布只增不改；新增字段必须"可选 + 有默认值"，并在本文登记。
4. **不自相矛盾的自检**：合并前用 `grep` 对下列标识做全局核对（每个标识在 docs/ 内出现处语义一致）：`--apply --confirm`、`--plan-id`、`--resolve`、`--headless`、`writes_performed`、`Exit 6/7`、`STALE_PLAN_INPUT_CHANGED`、`PLAN_TAMPERED`、`expected_unrouted_ratsnest`、`待布线（Expected Unrouted）`。

### 0.3 与其它文档的关系

| 文档 | 职责 | 本文引用它的地方 |
| :--- | :--- | :--- |
| [INTERFACES.md](./INTERFACES.md) | 字段级契约（SSOT） | §3 通用约定、§4 每个脚本的"来源" |
| [ARCHITECTURE.md](./ARCHITECTURE.md) | 宿主 → SKILL.md → 工具脚本 → 制品 的分层与数据流 | §1 职责边界 |
| [PRD.md](./PRD.md) | 需求边界、四项验收指标、赛事交付清单 | §1.1、§6 |
| [PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md) | EDA 链路的已验证事实（七条坑、判据、回滚语义） | §4.6、§6 |
| [TEST_PLAN.md](./TEST_PLAN.md) | D1–D4 验收口径与案例 | §5.5 宿主跑测记录 |

---

## 1. Skill 形态定位与职责边界

### 1.1 交付物清单（P0）

| 交付物 | 位置 | 性质 | 状态 |
| :--- | :--- | :--- | :--- |
| **SKILL.md** | `.agents/skills/pincontract/SKILL.md`（仓库内规范位置，见 §2.1） | 说明书（非代码） | ✅ 已落位（T1.5；106 行、frontmatter 仅 `name` + `description`） |
| **references/**（可选） | `.agents/skills/pincontract/references/` | 字段级细节的随包副本（exit-codes.md、remap-plan.md） | ✅ 已落位（[exit-codes.md](../.agents/skills/pincontract/references/exit-codes.md)、[remap-plan.md](../.agents/skills/pincontract/references/remap-plan.md)） |
| **工具脚本 ×5** | `pincontract init / audit / guardrail / sync / remap` | 确定性 Python 包的控制台入口 | ✅ 离线实现并通过单测 / `eval/report.md`（T1.3、T1.4、T1.6、T2.3、T3.1、T3.3） |
| **EDA 驱动器 ×1** | `scripts/phase0_repin_spike.py` + `scripts/phase0_spikes/*.js` | Phase 0 已验证的 headless 换脚/回滚链路 | ✅ 已实测（555 样本） |
| **安装脚本** | `scripts/install_skill.py` | 把 skill 目录复制/链接到宿主发现目录 | ✅ 已落位（`tests/skill` 覆盖） |
| **约束库数据 ×2 profile + Schema** | `configs/mcu/esp32_s3_generic.yaml`、`configs/mcu/esp32_s3_n16r8.yaml`、`configs/schemas/mcu_constraints.schema.json` | 芯片规则数据（只读输入，不是脚本） | ✅ 已落位（[PR #5](https://github.com/foxxo1001/PinContract/pull/5)，CI `yaml-schema` 真实字段级校验）；加载器与单测随 T1.4 ✅（`tests/constraints`） |

**明确不做**（与 [PRD.md §8](./PRD.md) 一致）：PinContract **不含**任何"自己调模型 API、自己跑推理"的编排层；不持有模型 API Key；不内置提示词；不实现 MCP Server（V2）。

### 1.2 职责边界：宿主负责推理，工具负责确定性

| 环节 | 宿主助手（Codex / Kimi Code / zcode / dsh） | PinContract 工具脚本 |
| :--- | :--- | :--- |
| 听懂人话 | ✓ 把"把 STATUS_LED 从 GPIO45 换到安全空闲脚"解析为 `--signal status_led --target-pin auto`；把用户的裁决转成 `--resolve <id>=<use_hw\|use_fw_remap\|set_pin:GPIOx\|abort>` | ✗ 不解析自然语言（`--request` 仅记录原话） |
| 流程编排 | ✓ 按 SKILL.md §S4 工作流决定调用顺序（预检 → 预览 → 确认 → 执行） | ✗ 不决定下一步，只忠实执行单次调用 |
| 方案解释 | ✓ 把 `findings[]` / `conflicts[]` / `plan` 翻译成用户能懂的话，引用工具给的 `rule_id` / `datasheet_ref` / `recommendation` | 提供可解释的确定性字段（锚点、规则、建议） |
| 追问与确认 | ✓ Exit 3/5 时向用户追问；apply 前展示 Plan 并取得**显式**确认 | ✗ 不替用户确认；`--apply --confirm` 缺一则不写 |
| 网表/固件/契约解析 | ✗ | ✓ `.enet`/`.eprj3`、`board_pins.h`、`pin_contract.yaml`、`configs/` |
| 三方状态机 / 芯片约束 / 总线审计 | ✗ | ✓ 确定性代码 + YAML 规则库 |
| 护栏与候选脚 | ✗ | ✓ `ALLOW/BLOCK/CLARIFY` 判定与 `alternatives[]` |
| 补丁 / Plan / `plan_id` | ✗ | ✓ 最小侵入 Unified Diff、确定性 `plan_id`、计划缓存 |
| 快照 / EDA 桥接 / 写后验签 / 回滚 | ✗ | ✓ `lceda-pro` headless + `.pincontract_snapshots/` + SHA-256 验签 |
| 结论口径 | ✓ **如实转述**退出码与 `writes_performed`，不得改写 | ✓ 统一 JSON 包络（§3.2） |
| 跑测记录 | ✓ 把每次调用的命令、stdout JSON、用户确认点写入 `eval/runs/` | ✗ |

### 1.3 宿主红线（SKILL.md §S8 的来源，逐条可审计）

1. **不得直接编辑受保护制品**：`.eprj3` 工程树、`.enet`、`board_pins.h`、`pin_contract.yaml`、`configs/` 只能经 `--apply --confirm` 的工具脚本变更。
2. **不得手写/拼接 EDA 坐标**，不得直接改 `.esch2` / `.epcb2`；不得绕过工具直接调 `lceda-pro` 做**写**操作（唯一例外：只读探活 `lceda-pro doctor`）。
3. **不得跳过预览直接执行 `sync` / `remap` 的写入模式**；不得替用户"确认"。唯一例外：`init` 新建一个**尚不存在**的基线文件无需预览、不带 `--apply --confirm`（目标已存在即 `Exit 10`，绝不覆盖），受 §4.1 的原子写 + 失败清理契约约束。
4. **不得凭记忆给引脚号或引脚约束**：一切以工具输出的 `rule_id` / `datasheet_ref` 为准。
5. **不得在原件样本上跑写入类脚本**：只在工程副本上（`AGENTS.md §4.1.2`）。
6. **不得把 Exit 3/4/5/6/7 说成"成功"**；不得省略 `writes_performed`。
7. **Exit 7 不得自动重试**：必须停止一切写入并提示人工按快照恢复（§3.3）。

---

## 2. SKILL.md 完整结构规格

### 2.1 文件位置、命名与体量

| 项 | 规格 | 依据 |
| :--- | :--- | :--- |
| 规范位置（仓库内） | **`.agents/skills/pincontract/SKILL.md`**（仓库根 = Git 工作树根） | 四宿主**都**从项目级 `.agents/skills/` 发现 skill（§5.2 表，全部有来源）；放这里可让本仓库在四宿主中零配置被触发（自食其力） |
| 安装位置（用户工程） | 目标工程 `<project>/.agents/skills/pincontract/`（四宿主通用的**项目级**根，按工程固定版本）；用户级**候选 / 默认回退根** `~/.agents/skills/pincontract/`（Codex ✓、zcode ✓ 直接扫描，Kimi ✓ 按通用组规则取第一个存在的目录；dsh 的 `<agentsHome>` 默认值 🔶 待 T4.3 确认，不一致时由安装脚本 `--brand-dirs` 补装 `<dshHome>/skills/`） | 项目级结论见 §5.2；用户级见 §5.1 第 3 条；安装由 `scripts/install_skill.py` 完成（已落位，`tests/skill` 覆盖） |
| 目录名 = skill 名 | `pincontract`（kebab-case：`^[a-z0-9]+(?:-[a-z0-9]+)*$`） | dsh 身份规则；Kimi 与 Codex 的 `name` 省略时默认取目录名；Codex `name` ≤ 64 字符 |
| 编码/换行 | UTF-8、LF | 跨平台 |
| 体量 | 正文 **≤ 350 行**（硬上限 500 行）；字段级细节放 `references/`，SKILL.md 内用**相对路径**引用 | Kimi 最佳实践（≤ 500 行、相对路径）；dsh/zcode 目录只注入 name+description，正文按需加载 |
| 不使用宿主私有 frontmatter 键 | 只写 `name`、`description`（+ 可选 `license`）；不写 `compatibility`（Kimi 专用）、`whenToUse`（dsh 专用）、`type: flow`（Kimi 专用） | 四宿主并集里最保守的子集；dsh 解析器会拒绝旧驼峰拼写 |

### 2.2 Frontmatter（逐字段）

```yaml
---
name: pincontract
description: PinContract 引脚契约工具（嘉立创EDA .eprj3 + ESP-IDF）。用于：审计原理图网表与 board_pins.h 的引脚一致性并查 ESP32-S3 芯片暗坑（Strapping / Flash / PSRAM / USB / ADC2、I2C 上拉、UART 错接）；硬件改脚后生成固件补丁并同步基线；把单个信号安全换到合法空闲 GPIO（先出 Plan，确认后经 lceda-pro 写回、重开校验、失败原子回滚）；非法请求零写入。触发词：引脚契约、pin contract、换脚、改脚、remap、同步固件、audit 引脚、lceda-pro、ESP32-S3 引脚检查。Use when auditing or re-pinning an EasyEDA Pro (.eprj3) project against ESP-IDF firmware.
---
```

> `description` 写成**单行**纯量（便于逐字计数；含冒号后的空格是合法 YAML）。

| 字段 | 必填 | 约束 | 说明 |
| :--- | :---: | :--- | :--- |
| `name` | 是（显式写出） | `pincontract`，与目录名一致；1–64 字符，小写字母/数字/连字符 | 四宿主一致 |
| `description` | 是 | **≤ 500 字符**（dsh 目录注入上限 `catalogDescriptionMaxLength` 默认 500；Kimi 上限 1024；Codex 必填） | 触发词**前置**：宿主只凭 description 决定是否加载正文；中英混排覆盖四宿主的触发习惯 |
| `license` | 否 | SPDX 标识 | 可选；仓库已定 **MIT**（根 `LICENSE`，2026-12-26 拍板），但 frontmatter 仍**不写**（`AGENTS.md` §5 固定仅 `name` + `description`，且 `tests/skill` 校验 frontmatter 只有这两行） |

> 上面的 `description` 为 **391 字符**（Python `len()` 实测，按码点计，≤ 500）。改 description 必须重新计数并保持 ≤ 500。

### 2.3 正文章节骨架（固定 10 节，顺序不变）

| # | 章节标题（固定） | 必含内容 | 内容来源 |
| :-: | :--- | :--- | :--- |
| S0 | `## 这是什么` | 一句话定位；适用契约版本（`INTERFACES schema_version 1.0`，文档 v1.2）；"我只调用 `pincontract` 工具脚本，不自己改文件" | 本文 §1 |
| S1 | `## 何时用 / 何时不用` | 用：审计、同步固件、换脚、护栏预检。不用：STM32、多页原理图跨页写回、布线、从零画板、`.eprj2`/在线工程（坑 7）、MCP | PRD §8；Phase 0 坑 7 |
| S2 | `## 前置环境自检` | W0 清单（`lceda-pro doctor`、`pincontract --help`、`LCEDA_PRO_BIN`、Python 3.11+、工程副本） | 本文 §2.5 |
| S3 | `## 工具脚本速查表` | 6 行表：脚本 / 用途 / 读写性质 / 关键退出码 | 本文 §4.0 总表 |
| S4 | `## 标准工作流` | W0–W7 步骤表：每步"宿主动作 / 调用命令 / 看哪些字段 / 分支" | 本文 §2.7 |
| S5 | `## 安全规则（硬性）` | 5 条 R1–R5 | 本文 §2.8 |
| S6 | `## 退出码与状态解读` | 退出码 → 宿主该做什么 | 本文 §3.3 |
| S7 | `## 追问与确认话术` | Exit 3 三方对照、Exit 5 追问、apply 前确认 三个模板 | 本文 §2.10 |
| S8 | `## 禁止事项` | 7 条红线 | 本文 §1.3 |
| S9 | `## 字段细节` | 指向 `references/exit-codes.md`、`references/remap-plan.md`（随包）与仓库 `docs/SKILL_SPEC.md` | 本文 §3/§4 的精简副本 |

### 2.4 S1 何时用 / 何时不用（内容要求）

- **用**：用户给出 `.eprj3` 工程 + ESP-IDF 固件，要求 (a) 体检引脚一致性/芯片暗坑；(b) 硬件改脚后同步 `board_pins.h`；(c) 把某个信号换到另一个 GPIO；(d) 写入前做护栏预检；(e) 初始化 `pin_contract.yaml`。
- **不用**：STM32/CubeMX；多页原理图跨页写回；PCB 布线（换脚后**不承诺布线**，坑 2）；`.eprj2` 或在线工程（坑 7）；从零生成整板。

### 2.5 S2 前置环境自检（W0，只读）

| 检查 | 命令 | 通过判据 | 不通过时 |
| :--- | :--- | :--- | :--- |
| EDA 桥接 | `lceda-pro doctor` | `connected == true` 且 `versionMatch == true`（Phase 0 实测 `bridgeVersion` 形如 `4.1.126.e878aa07`；若需人工判读则要求 `>= 4.1.126`） | 只读 `audit`（不带 `--export-netlist`）仍可跑；写入类流程停止并告知用户 |
| 工具可执行 | `pincontract --help` | 退出码 `0`（帮助文本走 stdout，是默认/JSON 调用下唯一非 JSON 输出，§3.1） | 安装/修复 `pincontract` 包后再继续 |
| 可执行文件注入 | `$LCEDA_PRO_BIN`（或 `--lceda-bin`） | 存在且为 `lceda-pro` | 不硬编码路径（`AGENTS.md §4.3.3`） |
| Python | `python --version` | ≥ 3.11 | — |
| 工程副本 | 宿主确认工作目录是**副本** | 原件样本哈希不动（Phase 0：15/15 PRISTINE） | 先复制再跑任何写入类脚本 |

### 2.6 S3 工具脚本速查表（见 §4.0 总表，SKILL.md 内只保留"脚本 / 用途 / 读写 / 关键退出码"四列）

### 2.7 S4 标准工作流（W0–W7）

> 每一步的"命令"均默认 `--format json`；宿主只读 `stdout` 的那 1 个 JSON 对象，人类日志在 `stderr`。

| 步骤 | 宿主动作 | 调用（示意，`<contract>` = `pin_contract.yaml` 路径） | 看哪些字段 | 分支 |
| :-: | :--- | :--- | :--- | :--- |
| **W0 自检** | 跑 §2.5 五项检查 | `lceda-pro doctor`、`pincontract --help` | `connected`、`bridgeVersion` | 任一不通过 → 按 §2.5 处理，不进入写入类步骤 |
| **W1 初始化基线**（仅首次） | 用户给了 `.eprj3` 与 `board_pins.h` 但没有契约文件 | `pincontract init --eprj3 <入口文件.eprj3> --firmware-header <board_pins.h> --profile <profile> [--netlist <.enet>] [--output ./pin_contract.yaml]` | `data.contract_path`、`data.signals_bound`、`data.unmatched_hw_pins[]`、`data.unmatched_fw_macros[]`、`writes_performed`（新建基线为 `true`，其余制品零写入） | `Exit 10 CONTRACT_ALREADY_EXISTS` → **不加 `--force`**，转 W2；`Exit 1` → 核对 `writes_performed == false`、`error.details.cleanup_verified == true` 且目标仍不存在后，由用户决定是否重试；`Exit 7` → 停止，提示人工清理残留（§4.1） |
| **W2 审计**（只读） | 体检 | `pincontract audit --contract <contract> [--fail-on P0\|P1\|P2\|none]` | `data.summary`、`data.signal_states[].state`、`data.findings[].{severity,category,rule_id,hw_anchor,fw_anchor,recommendation}`、`writes_performed == false` | `Exit 0` 无超阈值告警；`Exit 2` 逐条解释（P0 优先） |
| **W3 护栏预检**（只读，换脚前必做） | 把用户意图转成结构化参数 | `pincontract guardrail --contract <contract> --action remap --signal <id> [--to-pin GPIOx\|auto]`；或 `--action check_pin --to-pin GPIOx [--net <net>]` | `data.decision`、`data.blocked_by[]`、`data.alternatives[]`、`data.clarification_questions[]` | `ALLOW`(0) → W5；`BLOCK`(4) → 解释 + 给 `alternatives`，**不绕过**；`CLARIFY`(5) → 用 `clarification_questions` 追问 |
| **W4 硬件改脚 → 同步固件** | 先 Dry-Run | `pincontract sync --contract <contract> [--verify-mode auto\|idf_build\|syntax_only]` | `data.changes[].action`、`data.patches[].unified_diff`、`data.conflicts[]`、`data.compile_verification`（Dry-Run 为 `null`） | `Exit 0 dry_run` → 展示 Diff，取得用户同意 → `sync --apply --confirm`（Exit 0 `applied`：核对 `compile_verification.passed`、`baseline_updated`、`snapshot.status == "COMMITTED"`）；`Exit 3` → 展示 `conflicts[]`，用户四选一 → `--resolve <id>=<use_hw\|use_fw_remap\|set_pin:GPIOx\|abort>` 重跑；`Exit 4/5` → 解释/追问 |
| **W5 换脚预览**（NL → HW） | 把原话转成 `--signal`/`--target-pin`，原话放 `--request` | `pincontract remap --contract <contract> --signal <id> --target-pin <GPIOx\|auto> [--request "<原话>"]` | `data.plan.{from_pin,to_pin,rationale,candidate_pins,affected_hw,affected_fw.unified_diff}`、`data.plan_id`、`data.guardrail_result.decision` | `Exit 0 dry_run` → 向用户逐项展示 Plan；`Exit 3` 冲突 → 先走 W4 裁决；`Exit 4/5` → 同 W3 |
| **W6 换脚执行**（必须用户显式确认） | 用户确认后执行；固定带 `--headless` | `pincontract remap --contract <contract> --apply --confirm --plan-id <plan_id> --headless [--verify-mode ...]` | `data.eda_execution.netlist_verification.{old_pin_disconnected,new_pin_connected,other_endpoints_unchanged,unrelated_tracks_unchanged}`、`data.eda_execution.pcb_check.expected_unrouted_ratsnest[]`（`label == "待布线（Expected Unrouted）"`）、`data.eda_execution.{erc_check,pcb_check}.passed`、`data.fw_verification.passed`、`data.snapshot.status`、`data.baseline_updated` | `Exit 0 applied` → 汇报证据；`Exit 6` → 已 100% 回滚，说明根因，修正后回 W5；`Exit 7` → **停止**，人工恢复；`Exit 10 STALE_PLAN_INPUT_CHANGED` / `PLAN_TAMPERED` → 回 W5 重新预览 |
| **W7 Phase 0 回归演示**（可选，仅开发/验收） | 验证 EDA 链路本身 | `python scripts/phase0_repin_spike.py --mode full --sample-dir <555 样本根>` | `SUMMARY.json` 的 `stages.criteria` 12 项全 `true`；退出码 `0` | 只针对驱动器内固化的 555 样本与 PLAN，**不用于用户工程**（§4.6） |

### 2.8 S5 安全规则（五条硬规则，原文固定，不得改写语义）

| # | 规则 | 为什么（已验证事实/契约来源） |
| :-: | :--- | :--- |
| **R1 默认 Dry-Run** | `sync` / `remap` 不带 `--apply --confirm`（`remap` 还需 `--plan-id`）的任何调用都**不写**受保护制品；先把 Plan / Unified Diff 给用户看。唯一例外：`pincontract init` 新建一个**尚不存在**的基线文件（目标已存在即 `Exit 10 CONTRACT_ALREADY_EXISTS`，绝不覆盖），它不经 `--apply --confirm`，但受 R2 的原子写 + 失败清理约束 | INTERFACES §1.2 退出码表"允许写入条件"（仅两类显式写入：`sync`/`remap --apply --confirm`、`init` 写出基线）与 §2.5；PRD §1 / §5.3 |
| **R2 写前快照** | `sync` / `remap` 的 `--apply --confirm` 与 `init --force --confirm` 覆写模式，执行前工具自动在 `.pincontract_snapshots/<id>/` 建带逐文件 SHA-256 清单的快照；宿主执行后把 `data.snapshot.snapshot_dir` 告知用户。例外：`init` 新建模式没有既有基线可快照（`snapshot: null`），改由**临时文件 + 同目录原子 rename + 失败清理**保证不留半成品（§4.1） | INTERFACES §5.4、§2.5（`init` 新建）；Phase 0 §8 |
| **R3 非法零写入** | `Exit 3/4/5` = 工具已拒绝；宿主**不得换参数重试以绕过**（只能改用 `alternatives[]` 中用户明确选择的合法脚）；每次核对 `writes_performed == false`，并按 §3.5 **分型**核对哈希——`audit`/`guardrail`（Raw 型）比全部 6 个字段相等；`sync`/`remap`（Post 型）比共有 5 个度量字段相等且 `integrity_anomalies == []`；**不得**要求两个对象整体相等 | INTERFACES §1.3 组合矩阵、§2.5 两型摘要；PRD §6 指标 3 |
| **R4 失败回滚** | `Exit 6` = 已 100% 原子回滚（`snapshot.rollback_verified == true`），可修正后从预览重来；`Exit 7` = 回滚失败 → **停止一切写入**，提示用户按 `snapshot_dir` 与 `integrity_anomalies` 人工恢复，保留现场（`init` 新建的 `Exit 7` 没有快照，按 `integrity_anomalies` 指向的残留路径清理） | INTERFACES §5.4 回滚顺序；Phase 0 §8 |
| **R5 只在副本上跑、不手写坐标、只经工具写 EDA** | 所有写入类脚本只在工程副本上运行；不手写/拼接 EDA 坐标；`lceda-pro` 的写操作只由工具发起 | `AGENTS.md §4.1.1/4.1.2`；Phase 0 坑 1/4/5/6 |

### 2.9 S6 退出码与状态解读 → 见 §3.3（SKILL.md 内为同表的精简版，"宿主动作"列必须保留）

### 2.10 S7 追问与确认话术模板（宿主直接套用）

**Exit 3（双边冲突）**
```
信号 `<signal_id>` 两边同时改了且不一致：
  基线 Base = <conflicts[].base.mcu_pin>（固件值 <base.fw_value>）
  硬件 HW  = <conflicts[].hw.mcu_pin>，网络 <hw.net>，端点 <hw.endpoints>
  固件 FW  = <conflicts[].fw.macro> = <fw.value>（<fw.file>:<fw.line>）
工具已阻断自动覆盖（零写入）。请选择：
  1) use_hw           以硬件为准同步固件
  2) use_fw_remap     以固件为准走换脚流程（会生成 plan_id，再经你确认执行）
  3) set_pin:GPIOx    指定第三个脚
  4) abort            中止
```
**Exit 5（需澄清）**：逐条打印 `clarification_questions[].prompt` 与 `options[]`，让用户选；不得自行补默认值。
**apply 前确认**：展示 `plan.from_pin → to_pin`、`rationale`、`candidate_pins`、`affected_hw.endpoints`、`affected_fw.unified_diff`、`plan_id`，并明确问"确认执行写入？（y/N）"；用户未明确同意不得调用 `--apply --confirm`。

### 2.11 S8 禁止事项 → §1.3 七条原文

### 2.12 SKILL.md 正文骨架（T1.5 可直接套用；`<>` 为占位）

```markdown
---
name: pincontract
description: <§2.2 的 description，≤ 500 字符>
---
## 这是什么
<一句话定位；契约版本；"我只调用 pincontract 工具脚本，不自己改文件">
## 何时用 / 何时不用
<§2.4>
## 前置环境自检
<§2.5 表>
## 工具脚本速查表
<§4.0 总表的四列精简版>
## 标准工作流
<§2.7 表>
## 安全规则（硬性）
<§2.8 五条>
## 退出码与状态解读
<§3.3 表（退出码 / 含义 / 宿主动作）>
## 追问与确认话术
<§2.10 三个模板>
## 禁止事项
<§1.3 七条>
## 字段细节
完整字段见 references/exit-codes.md、references/remap-plan.md 与仓库 docs/SKILL_SPEC.md。
```

---

## 3. 工具脚本通用调用约定（所有脚本共享）

> 来源：[INTERFACES.md §1](./INTERFACES.md)（全局契约）。

### 3.1 调用形式与路径基准

| 项 | 规格 |
| :--- | :--- |
| 入口 | `pincontract <subcommand> [options]`（pip/pipx 安装后的控制台入口）；未安装时回退 `python -m pincontract <subcommand>`（已由 T1.6 定稿并落位，`pyproject.toml` 控制台入口 + `tests/cli` 覆盖） |
| 子命令 | `init` \| `audit` \| `guardrail` \| `sync` \| `remap`（未知子命令 → `command: "unknown"`，`Exit 10 UNKNOWN_SUBCOMMAND`） |
| 输出流 | 除**显式** `--format markdown`（`stdout` 为 Markdown 报告）外，`stdout` **有且仅有 1 个** UTF-8 JSON 对象（默认 `--format json`）；人类日志/进度/警告一律走 `stderr`（`--verbose` / `--quiet`） |
| 默认/JSON 调用下唯一非 JSON 例外 | `pincontract --help`：打印用法到 stdout，退出码 `0`，不触碰任何制品（v1.2 新增，供 W0 自检；显式 `--format markdown` 是另一种输出模式，不在此列） |
| 相对路径基准 | 命令行传入的相对路径（`--contract`、`--eprj3`、`--output` 等）以 **CWD** 为基准；`pin_contract.yaml` 内部路径以 **该文件所在目录**为基准（INTERFACES §3.1.1） |
| 路径分隔符 | JSON 输出与传给 `lceda-pro` 的路径一律 POSIX 正斜杠 |
| 可执行文件 | `--lceda-bin` > `$LCEDA_PRO_BIN` > `PATH` 中 `lceda-pro`；禁止硬编码本机绝对路径 |

### 3.2 stdout JSON 顶层包络（Response Envelope）

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :---: | :--- |
| `schema_version` | `string` | 是 | 固定 `"1.0"` |
| `command` | `enum` | 是 | `"audit"` \| `"sync"` \| `"remap"` \| `"guardrail"` \| `"init"` \| `"unknown"` |
| `status` | `enum` | 是 | `"ok"` \| `"findings"` \| `"dry_run"` \| `"applied"` \| `"blocked"` \| `"conflict"` \| `"needs_clarification"` \| `"rolled_back"` \| `"error"` |
| `exit_code` | `integer` | 是 | 与进程实际退出码完全一致 |
| `timestamp` | `string` | 是 | ISO-8601 带时区，如 `"2026-12-07T13:30:00+08:00"` |
| `duration_ms` | `integer` | 是 | 端到端墙钟耗时（毫秒，非负） |
| `writes_performed` | `boolean` | 是 | 受保护制品是否发生**最终持久化修改**；仅 `sync/remap --apply --confirm` 全部通过、或 `init` 写出基线时为 `true`（`Exit 7/8` 如实为 `true`） |
| `report_exported_to` | `string \| null` | 否 | 经 `--output` 成功导出报告时的 POSIX 路径，否则 `null` |
| `data` | `object` | 是 | 业务负载；`Exit 1/10/11/12` 允许为最小错误上下文对象（`13` 保留未用，不会出现） |
| `error` | `object \| null` | 是 | `status` 为 `ok/findings/dry_run/applied` 时 `null`；否则 `{ "code": string, "message": string, "details": object }` |

### 3.3 统一退出码表 → 宿主该做什么

| 退出码 | 常量名 | 含义 | `writes_performed` | **宿主动作** |
| :---: | :--- | :--- | :---: | :--- |
| `0` | `OK` | 成功：`audit` 无超阈值告警 / Dry-Run 出计划 / 确认写入并全量验签通过 / `guardrail ALLOW` / `init` 成功写出 | 仅 apply 与 `init` 为 `true` | 读 `data`，如实汇报；`status == "applied"` 时附上快照目录与验签结果 |
| `1` | `INTERNAL_ERROR` | 未捕获内部异常；`init` 新建写盘失败但已清理也走此码（`error.details.cleanup_verified == true`，目标仍不存在） | `false`（事务内异常须先回滚，回滚失败走 `7`） | 保留 `stderr`，报 bug；不要重试写入（`init` 新建且 `cleanup_verified == true` 时：目标不存在，由用户决定是否重跑） |
| `2` | `AUDIT_FINDINGS_P0` | `audit` 检出 ≥1 条达到 `--fail-on` 阈值的告警 | `false` | 逐条解释 `findings[]`（P0 优先），给出 `recommendation` |
| `3` | `CONFLICT_REQUIRES_RESOLUTION` | 三方双边异值冲突，已阻断 | `false` | 展示 `conflicts[]` 三方对照（§2.10 模板），用户四选一后以 `--resolve` 重跑 |
| `4` | `GUARDRAIL_BLOCKED` | 命中确定性护栏 | `false` | 解释 `blocked_by[]`（规则/级别/手册依据），给 `alternatives[]`；**不绕过** |
| `5` | `NEEDS_CLARIFICATION` | 目标脚已占用 / 需人工确认 / 欠约束 | `false` | 用 `clarification_questions[]` 追问；不自拟默认值 |
| `6` | `APPLY_FAILED_ROLLED_BACK` | 写入或写后校验失败，**已 100% 原子回滚并验签通过** | `false` | 告知"已回滚"（核对 `snapshot.rollback_verified == true`），说明 `error.code` 根因，修正后**从预览重来** |
| `7` | `ROLLBACK_FAILED_CRITICAL` | 回滚验签失败 / 会话未确认销毁 / 残留文件（含 `init` 新建失败后临时文件或半成品目标残留，`snapshot` 为 `null`） | `true`（可能脏） | **停止一切写入**；展示 `file_hashes_after.integrity_anomalies[]` 与 `snapshot.snapshot_dir`，提示人工按快照恢复，保留现场 |
| `8` | `DELEGATED_PLAN_FAILED_AFTER_COMMIT` | 仅 `sync`：已提交，委托计划生成/落盘失败 | `true` | 说明"固件补丁与基线已提交"；按 `delegated_plan_failures[]` 逐信号解释；修复后用 `sync` Dry-Run（带原 `--resolve`）重新取 `plan_id` |
| `10` | `INVALID_INPUT_OR_SCHEMA` | 参数错误 / 未知子命令 / 路径冲突 / 计划过期或被篡改 / Schema 校验失败 | `false` | 按 `error.code` 修正参数；`STALE_PLAN_INPUT_CHANGED`、`PLAN_TAMPERED` → 回预览重新生成 `plan_id` |
| `11` | `EDA_BRIDGE_UNAVAILABLE` | `lceda-pro` 缺失 / 版本 < 4.1.126 / 会话无法打开 | `false` | 检查 `LCEDA_PRO_BIN` 与 `lceda-pro doctor` |
| `12` | `TOOLCHAIN_UNAVAILABLE` | 固件编译/语法校验工具链不可用 | `false` | 征得用户同意后传 `--verify-mode syntax_only`，并在汇报中**如实标注**校验模式 |
| `13` | `LLM_PROVIDER_ERROR` | **保留未用**（v1.2 起 PinContract 不自调模型） | — | 若出现视为 bug（`Exit 1` 处理） |

### 3.4 全局参数（`audit` / `sync` / `remap` / `guardrail` 共享；`init` 专属规则见 §4.1）

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--contract <path>` | `string` | 否 | `./pin_contract.yaml` | 上次确认同步基线文件路径 |
| `--constraints-dir <path>` | `string` | 否 | `./configs/mcu` | 芯片约束库 YAML 目录 |
| `--lceda-bin <path>` | `string` | 否 | `$LCEDA_PRO_BIN` 或 `PATH` 中 `lceda-pro` | 覆盖 `lceda-pro` 可执行文件路径 |
| `--format <value>` | `enum` | 否 | `json` | `json` \| `markdown` |
| `--output <path>` | `string` | 否 | `null` | 导出渲染报告；落盘前按受保护制品路径集合校验，重叠则 `Exit 10 PROTECTED_OUTPUT_PATH` 且零写入（报告落盘不计入 `writes_performed`） |
| `--verbose` | `boolean` | 否 | `false` | 详细日志到 `stderr` |
| `--quiet` | `boolean` | 否 | `false` | 抑制非错误 `stderr` |

### 3.5 受保护制品与"零写入"的判定口径

- **受保护制品**（INTERFACES §1.1）：① `.eprj3` 入口文件及其整个工程目录树（`realpath` 后做目录包含校验）；② 实际解析并使用到的 `.enet` 文件；③ `firmware_pin_header` 及 `firmware_project_dir` 目录树；④ `pin_contract.yaml`；⑤ `--constraints-dir` 与 `configs/`。
- **宿主判定零写入（按 `data.file_hashes_after` 的声明类型分两式，v1.0 审查修订 C2）**：先核 `writes_performed == false`，再：
  - **Raw 型**（`audit` / `guardrail`：`file_hashes_after` 是 `RawIntegrityDigest`）：与 `file_hashes_before` 的**全部 6 个字段**（`hash_mode`、`contract_sha256`、`eprj3_tree_sha256`、`eprj3_file_count`、`netlist_sha256`、`firmware_header_sha256`）逐项相等；该类型**没有** `integrity_anomalies` 字段，宿主不得读取。
  - **Post 型**（`sync` / `remap` / `init`：`file_hashes_after` 是 `PostFileHashes`）：与 `before` **共有的 5 个度量字段**（`contract_sha256`、`eprj3_tree_sha256`、`eprj3_file_count`、`netlist_sha256`、`firmware_header_sha256`）逐项相等，且 `hash_mode == "raw_bytes"`、`integrity_anomalies == []`；**不得要求两个对象整体相等**（Post 型多一个字段，整体相等永远不成立）。
  - 唯一合法的"不等"是 `init` 新建成功（`contract_sha256` 由 `null` 变为新基线哈希），此时 `writes_performed: true`，不属于零写入场景。
  - 外部验收脚本（D3/D4）仍须在进程外独立二次采集（INTERFACES §3.2 轨道 B，原始字节、不做 LF 归一化）。

### 3.6 复用数据对象（字段级与 INTERFACES §2.5 一致）

```json
// RawIntegrityDigest（入口摘要；init 新建时 contract_sha256 为 null）
{ "hash_mode": "raw_bytes", "contract_sha256": "64-hex|null", "eprj3_tree_sha256": "64-hex",
  "eprj3_file_count": 18, "netlist_sha256": "64-hex", "firmware_header_sha256": "64-hex" }

// PostFileHashes（sync / remap / init 的写后摘要）= RawIntegrityDigest +
{ "integrity_anomalies": [ { "target": "eprj3", "path": "<posix>", "state": "HASH_MISMATCH|MISSING|UNREADABLE|EXTRA_RESIDUAL_FILE|SESSION_STILL_ACTIVE",
                             "expected_sha256": "…", "actual_sha256": "…", "detail": "…" } ] }

// SnapshotStatus
{ "snapshot_id": "20261207T053000Z_remap_a1b2c3d4", "snapshot_dir": ".pincontract_snapshots/20261207T053000Z_remap_a1b2c3d4",
  "created_at": "2026-12-07T13:30:00+08:00", "status": "COMMITTED|ROLLED_BACK|ROLLBACK_FAILED",
  "session_destroyed_verified": true, "rolled_back": false, "rollback_verified": null,
  "mismatch_files": [], "extra_residual_files": [] }
```

| 对象 | 字段 |
| :--- | :--- |
| `Finding` | `finding_id`、`severity`(`P0\|P1\|P2`)、`category`(`SYNC_DRIFT\|THREE_WAY_CONFLICT\|STRAPPING_PIN\|FLASH_PSRAM_RESERVED\|USB_JTAG_CONFLICT\|ADC2_WIFI_CONFLICT\|INPUT_ONLY_OUTPUT\|BUS_TOPOLOGY\|LOCKED_PIN_VIOLATION\|PIN_UNAVAILABLE\|POWER_NET_VIOLATION\|ORPHAN_SIGNAL`；规则 `ESP32S3_PIN_UNAVAILABLE` 落独立类别 `PIN_UNAVAILABLE`，以 `rule_id` 区分)、`signal_id`、`rule_id`、`message`、`hw_anchor{file,mcu_pin,net,endpoints[]}`、`fw_anchor{file,macro,line,value}`、`datasheet_ref`(可选)、`recommendation` |
| `SignalState` | `signal_id`、`state`(`ALIGNED\|HW_ONLY_CHANGED\|FW_ONLY_CHANGED\|BOTH_CONVERGED\|CONFLICT_DIVERGED\|ORPHAN_HW\|ORPHAN_FW`)、`base_pin`、`hw_pin`、`fw_pin`、`hw_net`、`fw_macro` |
| `ConflictRecord` | `signal_id`、`base{mcu_pin,fw_value}`、`hw{mcu_pin,net,endpoints[]}`、`fw{file,macro,line,value}`、`allowed_resolutions[]`（恒为 `["use_hw","use_fw_remap","set_pin:GPIOx","abort"]`） |
| `ClarificationQuestion` | `question_id`、`prompt`、`options[]` |
| `CandidatePin`（`alternatives[]` 与 `plan.candidate_pins[]` 共用，按 `gpio_num` 升序） | `mcu_pin`、`gpio_num`、`reason`、`caveats[]` |
| `FilePatch` | `file`、`unified_diff`、`hunks_count` |
| `CompileVerification`（`sync.compile_verification` / `remap.fw_verification`） | `sync`：`{executed,mode,command,exit_code,passed,log_excerpt}`；`remap.fw_verification`：`{patched,mode,command,exit_code,passed,log_excerpt}`；`mode ∈ {"idf_build","syntax_only"}` |

---

## 4. 工具脚本接口规格（逐个）

### 4.0 总表

| ID | 脚本 | 用途 | 读写性质 | 可能退出码 | 来源 |
| :-: | :--- | :--- | :--- | :--- | :--- |
| T-INIT | `pincontract init` | 从工程+固件生成初始 `pin_contract.yaml` | **写**（仅新建/覆写基线文件） | `0`/`6`/`7`/`10`/`1` | INTERFACES §2.5 |
| T-AUDIT | `pincontract audit` | 三方状态 + 芯片/总线语义审计 | 只读 | `0`/`2`/`10`/`11`(仅 `--export-netlist`)/`1` | §2.1 |
| T-GUARD | `pincontract guardrail` | 确定性护栏预检与候选脚 | 只读 | `0`/`4`/`5`/`10`/`1` | §2.4 |
| T-SYNC | `pincontract sync` | 硬件单边变更 → 固件补丁 + 基线；冲突裁决 | Dry-Run 只读 / `--apply --confirm` 写 | `0`/`3`/`4`/`5`/`6`/`7`/`8`/`10`/`11`/`12`/`1` | §2.2 |
| T-REMAP | `pincontract remap` | 单信号换脚：预览出 Plan / 确认后写回 + 校验 + 回滚 | 预览只读（写计划缓存）/ `--apply --confirm --plan-id` 写 | `0`/`3`/`4`/`5`/`6`/`7`/`10`/`11`/`12`/`1` | §2.3 |
| T-EDA | `scripts/phase0_repin_spike.py` | Phase 0 已验证的 headless 换脚 → 全量更新 PCB → 重开校验 → 回滚 驱动器 | 写**副本**工程（原件零改动） | `0`(PASS)/`1`(FAIL 或脚本自身参数·环境检查失败)/`2`(argparse usage error) | Phase 0 报告 + 脚本实测 |

### 4.1 T-INIT `pincontract init`（基线初始化）

- **用途**：读取 `.eprj3`/`.enet` 与 `board_pins.h`，生成绑定 `hw`/`fw` 的 `pin_contract.yaml`（对应 PRD Story 1）。
- **专属参数**（`init` 的 `--output` 语义与全局参数不同——是**基线落盘路径**而非报告导出；`init` 也不接受 `--contract`（它正是要创建基线）；`--format` 的 JSON/Markdown 结果仅输出到 `stdout`，其余以 INTERFACES §2.5 为准）：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--eprj3 <path>` | `string` | 是 | — | 必须指向 `.eprj3` **入口文件**（拒收目录或非 `.eprj3` 文件 → `Exit 10 INVALID_EPRJ3_ENTRY_PATH`） |
| `--netlist <path>` | `string` | 否 | 按 INTERFACES §3.1.1 发现 | 显式 `.enet` 路径；发现失败 → `Exit 10`（`NETLIST_NOT_FOUND` / `AMBIGUOUS_NETLIST_CANDIDATES`） |
| `--firmware-header <path>` | `string` | 是 | — | `board_pins.h` 路径 |
| `--mcu-designator <U1>` | `string` | 否 | `U1` | 主控位号 |
| `--profile <string>` | `string` | 是 | — | 如 `esp32_s3_n16r8` |
| `--output <path>` | `string` | 否 | `./pin_contract.yaml` | **初始基线落盘路径**（不是报告路径）；结果仅输出到 `stdout` |
| `--force` / `--confirm` | `boolean` | 否 | `false` | 目标已存在时必须同时传两者才覆写（先快照旧基线） |

- **写入方式与安全规则的关系**：新建模式是 R1（默认 Dry-Run）与 R2（写前快照）的**唯一显式例外**——目标不存在、无既有基线可破坏、无"前状态"可快照（`snapshot: null`），因此不要求 `--apply --confirm`；代价是必须以**临时文件 + 同目录原子 rename** 落盘，失败时**删除临时文件、保证目标路径不存在**（INTERFACES §2.5，v1.2）。
- **退出码**：`0`（新建：`status: "applied"`，`writes_performed: true`，**绝不触碰** `.eprj3` 与固件）；`10`（`CONTRACT_ALREADY_EXISTS` 未带 `--force --confirm`；`PROTECTED_OUTPUT_PATH`；`INVALID_EPRJ3_ENTRY_PATH`；网表发现失败）；`6`/`7`（仅 `--force --confirm` 覆写模式：回滚 / 回滚失败）；`1`（新建写盘失败**且已清理**：`writes_performed: false`、`error.details.cleanup_verified == true`、`file_hashes_after.contract_sha256` 仍为 `null`、`integrity_anomalies == []`）；`7`（新建写盘失败**且清理失败**：临时文件或半成品目标残留，`integrity_anomalies` 含 `EXTRA_RESIDUAL_FILE`，`snapshot: null`，需人工清理）。新建模式不建快照、不返回 `Exit 6`。
- **`data` 字段**：

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `contract_path` | `string` | 写出的基线文件 POSIX 路径 |
| `overwritten` | `boolean` | 是否覆写已有基线 |
| `signals_bound` | `integer` | 成功绑定 `hw`/`fw` 的信号数 |
| `unmatched_hw_pins` | `string[]` | 网表里有、固件里没有对应宏的引脚 |
| `unmatched_fw_macros` | `string[]` | 固件里有、网表里没有对应引脚的宏 |
| `baseline_hashes` | `object` | 语义基线哈希（INTERFACES §3.2 轨道 A） |
| `snapshot` | `SnapshotStatus \| null` | 新建为 `null`；覆写模式为 `SnapshotStatus` |
| `file_hashes_before` / `file_hashes_after` | `RawIntegrityDigest` / `PostFileHashes` | 入口/出口原始字节摘要（新建时 `before.contract_sha256` 为 `null`） |

- **宿主必须检查**：`unmatched_*` 两个数组是否为空（非空要向用户说明）；`writes_performed == true` 仅因新建基线；失败时 `Exit 1` 须同时满足 `cleanup_verified == true` 与目标不存在，`Exit 7` 停止并提示人工清理残留。
- **示例**：`pincontract init --eprj3 hardware/demo.eprj3 --firmware-header firmware/main/board_pins.h --profile esp32_s3_n16r8 --output ./pin_contract.yaml`

### 4.2 T-AUDIT `pincontract audit`（跨层语义审计，纯只读）

- **用途**：联合解析 `.eprj3`/`.enet`、`board_pins.h`、基线与约束库，输出三方状态与分级告警。
- **专属参数**：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--eprj3 <path>` | `string` | 否 | `baseline.eprj3_path` | 覆盖 `.eprj3` 入口文件（拒收裸目录） |
| `--netlist <path>` | `string` | 否 | `baseline.netlist_path` 或按 INTERFACES §3.1.1 自动发现 | 指定 `.enet` |
| `--firmware-header <path>` | `string` | 否 | `baseline.firmware_pin_header` | 覆盖 `board_pins.h` 路径 |
| `--profile <string>` | `string` | 否 | `baseline.mcu.profile` | 覆盖芯片约束 profile |
| `--export-netlist` | `boolean` | 否 | `false` | 先经 `lceda-pro` 在工程**临时副本**中导出最新 `.enet`（严禁写回原工程；此时可能 `Exit 11`） |
| `--fail-on <level>` | `enum` | 否 | `P0` | 触发 `Exit 2` 的最低告警等级：`P0` \| `P1` \| `P2` \| `none` |

- **无模型参数**：v1.2 起 `audit` 恒为纯确定性（v1.1 的 `--no-llm` 已删除）；自然语言解释由宿主基于 `stdout` JSON 生成。
- **退出码**：`0`（`status: "ok"`）/ `2`（`status: "findings"`）/ `10` / `11`（仅 `--export-netlist`）/ `1`；`writes_performed` 恒为 `false`。
- **`data` 字段**（仅 `Exit 0/2`）：

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `baseline_ref` | `object` | `{ version, confirmed_at, mcu_designator, mcu_profile }` |
| `summary` | `object` | `{ total_signals, aligned, hw_only_changed, fw_only_changed, both_converged, conflict_diverged, orphan_hw, orphan_fw, p0_count, p1_count, p2_count }` |
| `signal_states` | `SignalState[]` | 每个信号的三方比对（孤立信号 `signal_id` 形如 `"orphan:hw:<net>"` / `"orphan:fw:<macro>"`） |
| `findings` | `Finding[]` | 全部确定性问题；健康基线应无 `P0` |
| `file_hashes_before` / `file_hashes_after` | `RawIntegrityDigest` | 须逐项相等 |

- **宿主必须检查**：`summary` 计数与 `signal_states` 一致；`findings[]` 的 `severity`、`rule_id`、`hw_anchor`/`fw_anchor`、`datasheet_ref`、`recommendation` 原样引用；零写入三条件（§3.5）。
- **`rule_id` 清单**：11 条标准 `rule_id`（`ESP32S3_LOCKED_PIN` … `BUS_I2C_MISSING_PULLUP`）、固定优先级与作用端以 [INTERFACES.md §4.3](./INTERFACES.md) 为准，本文不重复维护；宿主引用时只用工具输出的 `rule_id` / `datasheet_ref`，不得凭记忆补全。
- **示例**：`pincontract audit --contract examples/esp32s3-demo/pin_contract.yaml --fail-on P0`

### 4.3 T-GUARD `pincontract guardrail`（确定性护栏预检，纯只读）

- **用途**：独立暴露与 `sync`/`remap` 写前完全一致的护栏内核，供宿主在换脚前预检、供 D3 零写入验收直接调用。
- **参数**（全局参数 + 下表）：

| `--action` | 条件必填 | 可选 | 规则 |
| :--- | :--- | :--- | :--- |
| `remap`（默认） | `--signal <id>`（或同时 `--from-pin` + `--net`） | `--from-pin`、`--net`、`--bus`、`--role`、`--to-pin` | 从契约 + `.enet` 派生 `from_pin`/`net`/`bus`/`role`；显式传入且与派生不一致 → `Exit 10 GUARDRAIL_INPUT_MISMATCH`。`from_pin`/`net` 只受 `from_pin_and_net` 类规则（锁定脚/电源地）约束；`to_pin` 受全部目标脚规则约束。`--to-pin` 缺省或 `auto` → 候选评估；缺关键信息 → `CLARIFY` |
| `sync` | `--signal <id>` | `--to-pin`（省略则取当前 `.enet` 的 `hw_pin`）、`--role`、`--bus` | 对新 `hw_pin` 评估全部目标脚规则 |
| `check_pin` | `--to-pin <pin>` 或 `--net <net>` 至少一个 | `--role`（缺省按 `BIDIR` 保守评估）、`--bus` | 不要求绑定信号；基于 `--constraints-dir` + 契约 `locked_pins`/`power_nets` + 当前网表占用评估 |

- **退出码**：`0`（`ALLOW`）/ `4`（`BLOCK`，`error.code == "GUARDRAIL_BLOCKED"`）/ `5`（`CLARIFY`，`error.code == "NEEDS_CLARIFICATION"`）/ `10` / `1`；`writes_performed` 恒为 `false`。
- **`data` 字段（`GuardrailData`）**：

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `decision` | `enum` | `"ALLOW"` \| `"BLOCK"` \| `"CLARIFY"` |
| `evaluated_target` | `object` | `{ action, signal_id, from_pin, to_pin, net, bus, role }`（不可得者为 `null`） |
| `blocked_by` | `object[]` | `ALLOW` 时 `[]`；每项 `{ rule_id, severity(P0\|P1), category, scope_target(from_pin_and_net\|target_pin_only\|both), source(pin_contract.locked_pins\|power_ground_net\|mcu_constraints\|three_way_conflict\|pin_occupied\|underspecified), message, datasheet_ref }` |
| `alternatives` | `CandidatePin[]` | 按 `gpio_num` 升序的合法备选脚 |
| `clarification_questions` | `ClarificationQuestion[]` | `CLARIFY` 时非空 |
| `file_hashes_before` / `file_hashes_after` | `RawIntegrityDigest` | 逐项相等 |

- **宿主必须检查**：`decision`；`BLOCK` 时把 `blocked_by[].rule_id` + `datasheet_ref` + `message` 原样给用户，并把 `alternatives[]` 作为唯一可选集合。
- **示例**：`pincontract guardrail --contract <contract> --action remap --signal status_led --to-pin GPIO0` → 预期 `Exit 4`（Case 4 / GRD-02）。

### 4.4 T-SYNC `pincontract sync`（硬件单边变更同步固件 & 双边冲突裁决）

- **用途**：检测硬件单边换脚，校验新脚，生成最小侵入 `board_pins.h` Unified Diff；默认 Dry-Run，`--apply --confirm` 后应用补丁、编译校验并推进基线；`CONFLICT_DIVERGED` 硬阻断。对冲突选择 `use_fw_remap` / `set_pin:GPIOx` 时**不直接改板**，而是生成委托 `plan_id` 交给 `remap --apply --confirm --plan-id`。
- **专属参数**（全局参数 + 下表）：

| 参数 | 类型 | 必填 | 默认值 | 说明 |
| :--- | :--- | :---: | :--- | :--- |
| `--apply` | `boolean` | 否 | `false` | 请求执行落盘（不传则强制 Dry-Run） |
| `--confirm` | `boolean` | 否 | `false` | 非交互写入必须同时 `--apply --confirm` |
| `--resolve <spec>` | `string[]`（可重复） | 否 | `[]` | `<signal_id>=<use_hw\|use_fw_remap\|set_pin:GPIOx\|abort>` |
| `--verify-mode <mode>` | `enum` | 否 | `auto` | `auto`（优先 `idf_build`，无 `idf.py` 返回 `Exit 12` 除非显式 `syntax_only`）\| `idf_build` \| `syntax_only` |
| `--verify-cmd <cmd>` | `string` | 否 | `null` | 自定义编译校验命令 |
| `--export-netlist` | `boolean` | 否 | `false` | 同步前经 `lceda-pro` 在副本中刷新 `.enet` |

- **多信号混合阻断优先级**（任一命中即整批零写入，`data` 仍完整返回）：`Exit 10/11/12` > `Exit 4`（任一 `safety_check.decision == "BLOCK"`） > `Exit 3`（任一未裁决 `CONFLICT_DIVERGED`） > `Exit 5`（任一 `CLARIFY`） > `Exit 0`。
- **退出码**：`0`（Dry-Run `status: "dry_run"`；Apply 全部成功 `status: "applied"`）/ `3` / `4` / `5` / `6` / `7` / `8`（已提交后委托计划失败，`status: "error"`，`writes_performed: true`）/ `10` / `11` / `12` / `1`。
- **`data` 字段**：

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `mode` | `enum` | `"dry_run"` \| `"apply"` |
| `changes` | `object[]` | 每个非对齐信号：`{ signal_id, state, base_pin, hw_pin, fw_pin, action, safety_check }`；`action ∈ {PATCH_FW, FAST_FORWARD_BASELINE, BLOCK_CONFLICT, REPORT_FW_DRIFT_ONLY, SKIP_ORPHAN_HW, SKIP_ORPHAN_FW, DELEGATE_REMAP, ABORTED}`；`safety_check = { passed, decision(ALLOW\|BLOCK\|CLARIFY), findings: Finding[] }` |
| `conflicts` | `ConflictRecord[]` | 无冲突 `[]`；`Exit 3` 时非空 |
| `clarification_questions` | `ClarificationQuestion[]` | `Exit 5` 时非空 |
| `delegated_plans` | `object[]` | `[{ signal_id, plan_id, plan_file, next_command }]`；无委托、或 Dry-Run 同时含待提交固件变更时为 `[]`（防过期规则见 INTERFACES §2.2） |
| `delegated_plan_failures` | `object[]`（仅 `Exit 8`） | `[{ signal_id, resolution, stage(input_hashes\|generate\|persist), code(PLAN_CACHE_IO_ERROR\|PROTECTED_CACHE_PATH), message }]` |
| `patches` | `FilePatch[]` | 拟应用/已应用补丁 |
| `compile_verification` | `CompileVerification \| null` | Dry-Run/阻断时 `null` |
| `snapshot` | `SnapshotStatus \| null` | Dry-Run/阻断时 `null` |
| `baseline_updated` | `boolean` | 基线是否已推进 |
| `file_hashes_before` / `file_hashes_after` | `RawIntegrityDigest` / `PostFileHashes` | 见 §3.6 |

- **宿主必须检查**：Dry-Run 先展示 `patches[].unified_diff`；`Exit 3` 走 §2.10 模板；Apply 成功需同时满足 `compile_verification.passed == true`、`snapshot.status == "COMMITTED"`、`baseline_updated == true`；`Exit 8` 时 `snapshot.status` 仍为 `"COMMITTED"`、`rolled_back == false`。
- **示例**：`pincontract sync --contract <contract>` → `pincontract sync --contract <contract> --apply --confirm`

### 4.5 T-REMAP `pincontract remap`（经确认的单信号反向换脚）

- **用途**：单页原理图、单信号换脚。严格区分**预览模式**（默认，出 Plan + `plan_id`）与**执行模式**（`--apply --confirm --plan-id`）；`sync --resolve` 产生的委托计划复用同一执行入口。
- **v1.2 变更（Skill 形态）**：自然语言由宿主解析；预览模式**必填 `--signal`**，`--request` 降为可选的"原话记录"（写入计划文件与 `data.plan.request_text`，**不参与 `plan_id`**）；`--target-pin auto` 由**工具**从 `candidate_pins`（`gpio_num` 升序）取首个合法且空闲的脚，宿主可据 `plan.candidate_pins` 与用户改选后重跑预览。
- **参数**（全局参数 + 下表；两组模式互斥）：

| 参数 | 类型 | 适用模式 | 必填 | 默认值 | 说明 |
| :--- | :--- | :--- | :---: | :--- | :--- |
| `--signal <signal_id>` | `string` | 仅预览 | **是** | — | 待换脚信号 ID（如 `status_led`） |
| `--request <text>` | `string` | 仅预览 | 否 | `null` | 用户原话，仅记录（不解析、不参与 `plan_id`） |
| `--target-pin <pin>` | `string` | 仅预览 | 否 | `"auto"` | `"GPIO12"` 或 `"auto"` |
| `--apply` | `boolean` | 仅执行 | 是 | `false` | 切到执行模式 |
| `--confirm` | `boolean` | 仅执行 | 是 | `false` | 必须与 `--apply --plan-id` 联用 |
| `--plan-id <id>` | `string` | 仅执行 | 是 | `null` | 预览或 `sync --resolve` 产出的 16 位十六进制计划 ID |
| `--plan-file <path>` | `string` | 仅执行 | 否 | `<PLAN_CACHE_DIR>/<contract_bucket>/<plan_id>.json` | 显式计划文件路径。`<PLAN_CACHE_DIR>` 解析顺序与硬拦截见 INTERFACES §5.4（`PINCONTRACT_PLAN_CACHE_DIR` **仅接受绝对路径**；快照目录环境变量 `PINCONTRACT_SNAPSHOT_DIR` 同理） |
| `--headless` | `boolean` | 仅执行 | 否 | `false` | 透传 `lceda-pro open --headless`。✅ Phase 0 已实测 headless 全链路可用（入库 8 会话零可见窗口）；**SKILL.md W6 固定传入** |
| `--verify-mode <mode>` | `enum` | 仅执行 | 否 | `auto` | `auto` \| `idf_build` \| `syntax_only` |

- **互斥规则**：预览模式传 `--plan-id`/`--plan-file`/`--confirm` → `Exit 10`；执行模式传 `--request`/`--signal`/`--target-pin` → `Exit 10`（防确认时篡改意图）。
- **执行模式 3 步强制校验**：① 重算 `plan_id` 不匹配 → `Exit 10 PLAN_TAMPERED`；② 受保护制品 4 项摘要与计划 `input_hashes` 不一致 → `Exit 10 STALE_PLAN_INPUT_CHANGED`；③ 写前二次护栏 → 再建快照并执行。
- **EDA 桥接失败明细**：`lceda-pro` 调用失败时根因以 Bridge Error Payload 的 `bridge_error_code`（如 `LCEDA_NOT_FOUND` / `LCEDA_VERSION_UNSUPPORTED` / `INVOKE_TIMEOUT` / `REOPEN_CHECK_FAILED` / `SESSION_STILL_ACTIVE`）上报，完整字段见 [INTERFACES.md §5.3](./INTERFACES.md)；宿主只需原样转述 `error.code` 与 `bridge_error_code`，不自行诊断 EDA 内部状态。
- **退出码**：`0`（`dry_run` / `applied`）/ `3`（目标信号处于 `CONFLICT_DIVERGED`，`plan`、`plan_id`、`plan_file` 均为 `null`）/ `4` / `5` / `6` / `7` / `10` / `11` / `12` / `1`。
- **`data` 字段**：

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `mode` | `enum` | `"dry_run"` \| `"apply"` |
| `plan_id` | `string \| null` | `Exit 3/4/5` 时 `null` |
| `plan_file` | `string \| null` | 计划缓存 POSIX 路径（受保护目录树外）；`Exit 3/4/5` 时 `null` |
| `conflicts` | `ConflictRecord[]` | `Exit 3` 时非空 |
| `guardrail_result` | `GuardrailData` | 结构同 §4.3 |
| `plan` | `object \| null` | `Exit 3/4/5` 时 `null`；否则 `{ signal_id, from_pin, to_pin, net, bus, role, rationale, request_text, candidate_pins, input_hashes, affected_hw{eprj3_path, sheet, mcu_designator, net, endpoints[]}, affected_fw{file, macro, old_value, new_value, style, unified_diff} }`；`eprj3_path`/`file` 为相对 `contract_dir` 的 POSIX 路径 |
| `eda_execution` | `object \| null` | Dry-Run/拦截/冲突时 `null`；Apply 时 `{ lceda_version, session_ids[], steps[], netlist_verification{old_pin_disconnected, new_pin_connected, other_endpoints_unchanged, unrelated_tracks_unchanged, diff_summary}, erc_check{reopened, passed, new_unexpected_errors[], raw_report_path}, pcb_check{reopened, passed, new_unexpected_drc[], expected_unrouted_ratsnest[{net, from, to, label}], raw_report_path} }`；预期飞线的 `label` 固定为 `"待布线（Expected Unrouted）"` |
| `fw_verification` | `object \| null` | `{ patched, mode, command, exit_code, passed, log_excerpt }` |
| `snapshot` | `SnapshotStatus \| null` | 见 §3.6 |
| `baseline_updated` | `boolean` | — |
| `file_hashes_before` / `file_hashes_after` | `RawIntegrityDigest` / `PostFileHashes` | 见 §3.6 |

- **`plan_id` 投影**：`plan_canonical` 仅含 `schema_version, contract_version, mcu_profile, constraints_version, constraints_sha256, input_hashes{contract_sha256, eprj3_tree_sha256, netlist_sha256, firmware_header_sha256}, signal_id, from_pin, to_pin, net, bus, role, affected_hw{eprj3_path, sheet, mcu_designator, net, endpoints}, affected_fw{file, macro, old_value, new_value, style}`；**显式排除** `rationale`、`request_text`、`candidate_pins`、`timestamp`、`duration_ms`、`hash_mode`、`eprj3_file_count`、`unified_diff`（INTERFACES §2.3）。
- **宿主必须检查**：预览后展示 `plan` 全部字段（含 `request_text` 回显确认"我理解的是不是这句"）；执行成功需 `netlist_verification` 四项全 `true`、`erc_check.passed`、`pcb_check.passed`、`fw_verification.passed`、`snapshot.status == "COMMITTED"`、`baseline_updated == true`。
- **示例**：`pincontract remap --contract <contract> --signal status_led --target-pin auto --request "把 STATUS_LED 从 GPIO45 换到安全空闲脚"` → `pincontract remap --contract <contract> --apply --confirm --plan-id <16hex> --headless`

### 4.6 T-EDA `scripts/phase0_repin_spike.py`（Phase 0 回归驱动器）与生产化 `src/tools/lceda/`

- **定位（回归驱动器，555 样本）**：`scripts/phase0_repin_spike.py` 是 Phase 0 Spike 驱动器与**回归证据来源**（JS 原子脚本 `scripts/phase0_spikes/{discover,read_state,export_netlist,repin,pcb_sync}.js` + Python 驱动）。✅ 在 555 只读参考样本的**副本**上实测通过（[PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md)，夹具 [tests/fixtures/phase0/](../tests/fixtures/phase0/)）。**它不是 §3.2 包络的生产工具**：输出为人类日志 + `SUMMARY.json`，宿主只在 W7 回归演示场景调用，且只针对其内部固化的 555 样本与 `PLAN`（换样本需改代码，报告 §13）。
- **生产化实现（已落位）**：`src/tools/lceda/`（`bridge.py` + `js/{discover,read_state,export_netlist,pcb_sync,repin_simple}.js`）承接 `remap --apply` 的 `lceda-pro` headless 换脚与重开校验，`remap` 支持 `--plan-file` 显式指定计划 JSON，换样本不再改代码；离线闭环（Fake EDA 执行器）已由 `tests/remap` 覆盖。真实 ESP32-S3 样板上的 `lceda-pro` 真机复跑已于 2026-12-26 完成（[REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md)）。
- **参数**（实测自脚本 `argparse`）：

| 参数 | 类型 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| `--mode` | `enum` | `full` | `full`（换脚 → 全量更新 PCB → 重开校验 → 回滚 → 复核）\| `rollback-only`（只把工作副本恢复成基线并校验，不动 EDA）\| `export-netlist`（T0.4 文件级 `.enet` + 原生检查 JSON） |
| `--lceda-bin <path>` | `string` | `$LCEDA_PRO_BIN`，再 `PATH` 中 `lceda-pro` | 不写死路径 |
| `--sample-dir <dir>` | `string` | `$PINCONTRACT_555_SAMPLE_DIR`，再 `<repo>/LiIon-555-Breathing-Light` | 只读参考样本根目录 |
| `--inject-failure` | `flag` | 关 | 与 `--mode full` 联用：原理图写完、PCB 更新前主动抛 `InjectedFailure`，验证原子回滚 |
| `--fixture-out <dir>` | `string` | 无 | 仅 `--mode export-netlist`：把产物复制到夹具目录（默认只写 `tmp/`） |
| `--keep-session` | `flag` | 关 | 保留最后一个 headless 会话（默认关闭） |

- **退出码**：`0` = PASS（`full`：`SUMMARY.json` 的 `stages.criteria` **12 条全 `true`**；`--inject-failure`：仅当 `injectedFailureRaised == true` 且回滚干净才 PASS）；`1` = FAIL，**或脚本自身的参数 / 环境检查失败**（`raise SystemExit("<msg>")`：消息在 `stderr`、退出码 `1`，如 `--fixture-out` 配非 `export-netlist`、`--lceda-bin` 不存在）；`2` = **argparse usage error**（非法 `--mode`、未知参数、缺值——标准 argparse 行为；2026-12-10 实测 `--mode bogus` / `--nope` / `--mode` 缺值均退出 `2`）。宿主在 W7 以"退出码 `0`"为唯一 PASS 判据，非 `0` 一律视为未通过并原样转述 `stderr`。
- **输出**（`tmp/runs/<UTC时间戳>-repin-<mode>[-inject]/`，路径已 gitignore）：`SUMMARY.json`（顶层 `plan, runDir, mode, injectFailure, stages`；`stages` 含 `sessions, doctor, originalUntouched, workingCopy, stash, baseline, discover, planCheck, hashesBefore, repin, pcbSync, pcbPadDiff, hashesAfter, fileChanges, reopened, judgment, rollback, rollbackVerify, finalCopyHashes, finalCopyDiff, originalUntouchedFinal, criteria`）、`SUMMARY.md`、`calls.jsonl`（逐条 CLI argv/返回码/原始 stdout/耗时）、`callNN-*.json`、`stash/`。路径脱敏为 `<repo>`/`<sample>`/`<lceda-pro>`/`<home>`。
- **12 条判据（键名固定）**：`oldPinDetached`、`newPinJoined`、`otherEndpointsUnchanged`、`unrelatedPadsUnchanged`、`unrelatedLinesUnchanged`、`expectedRatlineMarked`、`importChangesTrue`、`pcbSaveTrue`、`expectedProjectFilesChanged`、`padIndexComplete`、`rollbackClean`、`originalPristine`。
- **写作用域**：仅 `tmp/`（及显式 `--fixture-out`）；原件样本开工/收工 15/15 哈希一致；写后哈希**不可跨轮次断言**（编辑器打时间戳），可断言的是"改前"与"回滚后"等于 `tests/fixtures/phase0/555-baseline.sha256`。
- **生产化状态（2026-12-26 更新，原「生产化 TODO」已完成）**：原 TODO「把驱动器的会话管理、四步写序列、重开校验与回滚顺序并入 `remap --apply` 的 `eda_execution`；`PLAN` 抽成 `--plan-file`」已落位——`src/tools/lceda/` 桥接 + 通用 `repin_simple.js` + `remap --plan-file` 已实现并通过离线 Fake 闭环（`tests/remap`）；`scripts/phase0_repin_spike.py` 保留为 555 样本回归驱动器。**真实 ESP32-S3 样板上的 T0.5/T0.6 真机复跑已于 2026-12-26 完成**：生产桥接在 `examples/esp32s3-real/` 副本上跑通换脚（`netlist_verification` 四项 true、重开 ERC/PCB passed、飞线标「待布线（Expected Unrouted）」）+ 固件补丁 + 编译验证；详见 [REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md) 与 [tests/fixtures/real_eda/](../tests/fixtures/real_eda/README.md)。

### 4.7 前任"编排层 Tool Calling"→ 脚本调用方式映射（INTERFACES §7 v1.2）

| v1.1 工具函数 | v1.2 起宿主的调用方式 | 对应 `data` 字段 |
| :--- | :--- | :--- |
| `tool_load_contract_and_state` | `pincontract audit` | `signal_states`、`file_hashes_before`、`baseline_ref` |
| `tool_run_semantic_audit` | `pincontract audit` | `findings`、`summary` |
| `tool_list_safe_candidate_pins` | `pincontract guardrail --action check_pin` / `remap` 预览 | `alternatives` / `plan.candidate_pins` |
| `tool_evaluate_guardrail` | `pincontract guardrail` | `GuardrailData` |
| `tool_plan_firmware_patch` | `pincontract sync`（Dry-Run） | `patches` |
| `tool_plan_remap` | `pincontract remap --signal <id> [--target-pin ...]`（预览） | `plan`、`plan_id`、`plan_file` |
| `tool_execute_sync_apply` | `pincontract sync --apply --confirm [--resolve ...]` | 完整 `sync` Apply 结果 |
| `tool_execute_remap_apply` | `pincontract remap --apply --confirm --plan-id <id> --headless` | 完整 `remap` Apply 结果 |

---

## 5. 四宿主适配（Codex / Kimi Code / zcode / dsh）

> **标记约定（本节专用）**：✓ = 已对照宿主**源码或官方文档**核实（来源见末行，读取日期 2026-12-10）；🔶 = 来源未明或细节待核。2026-12-26 已补部分本机冒烟实测：dsh（H1–H6 通过、H7 部分通过）与 Kimi Code（H1/H2/H4 通过）在本节对应单元格以 ✅ 标注并见 [eval/hosts.md](../eval/hosts.md)；Codex/zcode 仍未实测，其单元格保留 ✓/🔶。

### 5.1 可移植内核（SKILL.md 只依赖第 1、2、4、5 条；第 3 条用户级根是候选而非内核保证）

1. **格式**：目录 `pincontract/` + `SKILL.md`（YAML frontmatter `name` + `description`，正文 Markdown）。
2. **项目级发现根**：Git 工作树根下 **`.agents/skills/pincontract/SKILL.md`**——Codex、Kimi Code、zcode、dsh **四者均默认扫描**（§5.2 表）。
3. **用户级根不是四宿主共同内核，只是候选 / 默认回退安装根**：默认回退 `~/.agents/skills/pincontract/`——Codex ✓、zcode ✓ 直接扫描；Kimi ✓ 通用组按 `~/.config/agents/skills/` → `~/.agents/skills/` **取第一个存在的目录**（安装脚本按此规则选落点，§5.3）；dsh 扫描 `<agentsHome>/skills`，其默认值是否为 `~/.agents` 🔶 **待 T4.3 确认**——确认前对 dsh 只能承诺项目级 `.agents/skills/`（第 2 条），用户级由安装脚本 `--brand-dirs` 补装 `<dshHome>/skills/`。
4. **渐进披露**：宿主启动只把 `name` + `description` 注入上下文，命中后再读正文 → description 必须 ≤ 500 字符且触发词前置（§2.2）。
5. **调用方式**：宿主通过 shell 运行 `pincontract ...`，只读 `stdout` 的 1 个 JSON；退出码语义与宿主无关。

### 5.2 四宿主发现 / 触发 / 调用差异表

| 项 | **Codex**（OpenAI） | **Kimi Code**（Kimi Code CLI） | **zcode**（Z.ai） | **dsh**（DeepSeek Harness） |
| :--- | :--- | :--- | :--- | :--- |
| 项目级发现 | 🔶 项目配置目录 `.codex/skills/`（随 Project 配置层）；✓ `.agents/skills/`：从 cwd 逐级向上至项目根（本机未跑冒烟） | ✓ 项目根（最近的含 `.git` 祖先）下：品牌组 `.kimi/skills/`、`.claude/skills/`、`.codex/skills/`（默认 `merge_all_available_skills = true`：存在的全部合并，同名按 kimi > claude > codex）；通用组 `.agents/skills/`；两组独立合并（2026-12-26 H1/H2 实测发现并触发） | ✓ 用户与项目 `.zcode/skills` 和 `.agents/skills`；Git 工作区向工作树根查找；同级 `.zcode` 优先于 `.agents`（本机未安装，未实测） | ✓ `<projectRoot>/.dsh/skills`(rank 100) > `<projectRoot>/.agents/skills`(200) > `customSkillDirs`(300)；项目根 = 最近的含 `.git` 祖先（2026-12-26 H1/H2 实测：项目级 `.agents/skills/` 被发现并触发） |
| 用户级发现 | ✓ `$CODEX_HOME/skills/`（默认 `~/.codex/skills`，源码标注 deprecated 但保留）+ `~/.agents/skills/` | ✓ 品牌组 `~/.kimi/skills/`、`~/.claude/skills/`、`~/.codex/skills/`（默认全部合并，同名按 kimi > claude > codex）；通用组按 `~/.config/agents/skills/`（推荐）→ `~/.agents/skills/` 取**第一个存在**的目录 | ✓ 用户 `.zcode/skills`、`.agents/skills` | ✓ `<dshHome>/skills`(400，跳过 `.system`) > `<agentsHome>/skills`(500，🔶 默认 `~/.agents/skills`) > bundled(600) |
| frontmatter | ✓ `name`（≤ 64，缺省取目录名）、`description`（必填）、可选 `metadata.short-description` | ✓ `name`（1–64）、`description`（1–1024）、可选 `license`、`compatibility`、`metadata` | ✓ `name`、`description` | ✓ `name`、`description` 必填；可选 `whenToUse`、`metadata`、`disable-model-invocation`、`user-invocable`；拒绝旧驼峰拼写 |
| 触发方式 | 隐式（按 description）；显式 `$pincontract`（`$` 提及语法）🔶 本机版本待核 | 隐式（启动注入 name/路径/description）；显式 `/skill:pincontract [附言]` | 普通 prompt 描述任务，模型按技能说明使用；显式调用格式以 `skills list`/`commands list` 为准 | 隐式（会话目录只含 name + description，description 截断到 500）；模型调用 `skill({ name })` 加载正文；TUI 斜杠命令 |
| 额外根 / 开关 | 配置层（`skills.config`）🔶 | `--skills-dir <dir>`（可重复，**替代**自动发现）、`extra_skill_dirs`（**追加**） | `skills.roots`；`features.skill`、`skills.enabled`、插件启用态、单项覆盖 | `Config.customSkillDirs`、`Config.bundledSkillDir`；preset 是否挂载 `tool-skill` 决定 agent 能否用 skill。2026-12-26 本机 headless 实测：`DSH_PERMISSION_MODE=workspace-write` + `--patch` 禁用 `@anionex/dsh-turn-rewind` + 临时注入 `DEEPSEEK_API_KEY` 可非交互运行（见 `eval/hosts.md` §2，均命令级未改用户配置） |
| 核对是否真的加载 | 🔶 待实测（新会话问"可用 skills"） | ✅ 2026-12-26 实测：启动提示注入技能列表，`pincontract` 列首位（H1 通过） | `zcode skills list --cwd <绝对路径> --json`、`zcode commands list --cwd <绝对路径> --json`；**改后用新进程验证** | ✅ 2026-12-26 实测：会话 `<available_skills>` 含 `pincontract`（H1）；prompt 触发后 `skill` 工具加载正文（H2） |
| 同名优先级 | scope 四层 `repo` / `user` / `system` / `admin`；层间优先级 🔶 待实测 | Project > User > Extra > Built-in | `.zcode` > `.agents` | rank 小者优先 |
| 来源（2026-12-10 读取） | `openai/codex`：`codex-rs/ext/skills/src/host_roots.rs`、`codex-rs/skills/src/parser.rs`、`codex-rs/skills/src/mentions.rs`；官方文档 developers.openai.com/codex/skills（本机网络 403 未读） | `moonshotai.github.io/kimi-cli/zh/customization/skills` | `zai-org/ZCode` `apps/zcode-cli/docs/usage/08-skills.md` | `deepseek-ai/deepseek-harness` `docs/subsystems/skills.md`、`.agents/notes/archived/feature/2026-07-05-skill-system.md` |

### 5.3 安装与分发策略（`scripts/install_skill.py`，已落位）

| 场景 | 动作 | 目标 |
| :--- | :--- | :--- |
| 在本仓库开发/自测 | **无需安装**：规范位置就在 `.agents/skills/pincontract/` | 四宿主打开本仓库即发现 |
| 用户工程（全局） | `python scripts/install_skill.py --scope user` → 复制（默认）或 `--link`；落点按 Kimi 规则取 `~/.config/agents/skills/` → `~/.agents/skills/` 中**第一个已存在**的目录，都不存在则用 `~/.agents/skills/` | `~/.agents/skills/pincontract/`（Codex / zcode / Kimi 已核实；Kimi 已有 `~/.config/agents/skills/` 时装到那里；dsh `<agentsHome>` 默认待 T4.3，不一致时 `--brand-dirs` 补装 `<dshHome>/skills/`） |
| 用户工程（按工程固定版本） | `python scripts/install_skill.py --scope project --cwd <project>` | `<project>/.agents/skills/pincontract/`（批量跑测固定版本用） |
| 某宿主版本不扫 `.agents/`（🔶 冒烟发现时） | `--brand-dirs` 追加复制到该宿主品牌目录 | `~/.codex/skills/`、`~/.kimi/skills/`、`~/.zcode/skills/`、`~/.dsh/skills/` |
| 兜底 | 在目标工程 `AGENTS.md` 加一行入口："引脚契约任务请读取 `.agents/skills/pincontract/SKILL.md`" | Codex 与 Kimi Code 都读 `AGENTS.md` 🔶；zcode/dsh 以各自上下文文件为准 🔶 |

安装脚本只复制 `SKILL.md` 与 `references/`；**工具脚本不随 skill 目录分发**（经 pip 安装 `pincontract` 包），避免相对路径跨宿主解析差异。

### 5.4 首次冒烟检查清单（每宿主 7 项；2026-12-26 实测：dsh H1–H6 通过 / H7 部分通过；kimi H1/H2/H4 通过；codex/zcode 未验证；结果见 [eval/hosts.md](../eval/hosts.md)）

> 2026-12-26 实测摘要：P0 宿主 **dsh 0.3.0-rc.5** H1–H6 通过、H7 部分通过（Exit 6 回滚通过 / Exit 7 未验证，逻辑夹具无法经真实 CLI 确定性触发）；**Kimi Code 2.11.0** H1/H2/H4 通过（H3/H5/H6/H7 未验证）；Codex / zcode 未验证。逐项 prompt、输出摘要与脱敏证据见 [eval/hosts.md](../eval/hosts.md) 与 `eval/evidence/`；dsh 本机临时绕路见同文件 §2（未改用户配置）。

| # | 检查 | 通过判据 |
| :-: | :--- | :--- |
| H1 | 发现：新会话中 skill 出现在可用列表 | 宿主列出 `pincontract` 及其 description |
| H2 | 触发：说"帮我检查这个工程的引脚契约" | 宿主读取 SKILL.md 并复述工作流 W0–W2 |
| H3 | 调用：`pincontract audit --contract <fixture> --format json` | 宿主只读 stdout JSON，正确复述 `summary` 与 `findings` |
| H4 | 零写入：Exit 4 场景 | 宿主汇报 `writes_performed == false`，不重试绕过 |
| H5 | 追问：Exit 5 场景 | 宿主按 `clarification_questions[]` 向用户提问，不自拟默认值 |
| H6 | 确认：W5 → W6 | 宿主展示 Plan 并等待用户显式确认后才 `--apply --confirm --plan-id` |
| H7 | 回滚：Exit 6 / Exit 7 场景 | 宿主对 6 说"已回滚"、对 7 停止并提示人工恢复 |

### 5.5 宿主跑测记录格式（`eval/runs/<host>/<case>-<ts>/`；离线验收脚本 `scripts/run_eval.py` 已落位 T4.1；2026-12-26 宿主冒烟记录见 [eval/hosts.md](../eval/hosts.md)，冷启动见 [eval/coldstart.md](../eval/coldstart.md)，全案例宿主跑测待 T4.2）

每次调用记录：`argv`、`stdout.json`（原样）、`exit_code`、`wall_seconds`、用户确认点（时间戳 + 用户原话）、宿主最终回复摘要。汇总表见 [TEST_PLAN.md §5](./TEST_PLAN.md)（"模型跑测矩阵"在 Skill 形态下读作"宿主跑测矩阵"）。

---

## 6. 与 Phase 0 实测结论的对应（保留已验证事实，不推翻）

### 6.1 七条坑 → 吸收位置

| 坑（PHASE0_SPIKE_REPORT §10） | 吸收到 |
| :--- | :--- |
| 坑 1 `pcb_Net.setNetlist` 静默 no-op | INTERFACES §5.1.4 双重成功铁律；T-EDA 判据 `importChangesTrue`/`pcbSaveTrue`/`expectedProjectFilesChanged`；SKILL.md R5 |
| 坑 2 全量更新只同步网络归属、不布线 | `pcb_check.expected_unrouted_ratsnest[].label = "待布线（Expected Unrouted）"`；SKILL.md S1"不承诺布线"；D2b 判据 ⑤ |
| 坑 3 `NO_CONNECT` 脚无法聚合 | `repin.js` 第 0 步预检抛 `NO_CONNECT_BLOCKED`（归 `INVOKE_BUSINESS_FAILED`）→ `Exit 6` 回滚 |
| 坑 4 先摘脚否则静默并网 | 四步写序列固定在 `repin.js`；宿主/工具均不得"先连后改" |
| 坑 5 网络标号级联删除、会话未销毁会反写 | INTERFACES §5.4 回滚顺序第 1 步（`session close --destroy true` + `session list` 复核）；`SESSION_STILL_ACTIVE` → `Exit 7` |
| 坑 6 `sch_PrimitiveWire.modify` 不可用 | 仅 `get() → setState_Line() → done()`；属工具内部，宿主无感 |
| 坑 7 `.eprj2`/在线工程未验证 | SKILL.md S1"不用"；PRD §8 |

### 6.2 五条硬判据 → `remap` 的 `eda_execution`

| 判据（`AGENTS.md §4.1.4`） | 字段 |
| :--- | :--- |
| 旧脚已脱网 | `netlist_verification.old_pin_disconnected` |
| 新脚已入网 | `netlist_verification.new_pin_connected` |
| 其余端点与无关走线保持一致 | `netlist_verification.other_endpoints_unchanged`、`unrelated_tracks_unchanged` |
| 重开复跑 ERC/PCB 无新增**非预期**错误 | `erc_check.passed`、`pcb_check.passed`（`new_unexpected_errors[]`/`new_unexpected_drc[]` 为空；逐条归因口径见 TEST_PLAN §1.1） |
| 预期飞线标为「待布线」 | `pcb_check.expected_unrouted_ratsnest[]` |

### 6.3 回滚语义 → 退出码

Phase 0 实测"注入失败 → 100% 原子回滚 → 重开读回与基线逐字节一致"对应生产契约的 `Exit 6`（`snapshot.rollback_verified == true`）；"会话无法确认销毁"对应 `Exit 7` + `SESSION_STILL_ACTIVE`。两者不可混用（INTERFACES §1.2）。

---

## 7. 未决项与 TODO（如实登记，不得写成已通过）

| # | 项 | 状态 | 归属 |
| :-: | :--- | :--- | :--- |
| 1 | `SKILL.md` 与 `references/` | ✅ 已落位（T1.5，`tests/skill` 结构校验） | T1.5 |
| 2 | `scripts/install_skill.py` | ✅ 已落位（`tests/skill` 覆盖 `--scope` / `--link` / `--brand-dirs`） | T1.5 |
| 3 | `pincontract` 控制台入口、`python -m pincontract` 回退与 `--help` | ✅ 已落位（`tests/cli` 32 用例） | T1.6 |
| 4 | `plan.candidate_pins[]` 元素结构（`CandidatePin`） | ✅ 已按 v1.2 实现并测试（`tests/remap`） | T3.3 |
| 5 | Codex "是否真的加载"未实测；官方文档因网络 403 未直接读取（以源码为准）；**dsh 已实测项目级 `.agents/skills/` 被发现并在 H2 触发加载正文**（H1/H2 通过）；Codex 核对命令仍待实测 | 🔶（dsh 已实测） | T4.3 |
| 6 | dsh `<agentsHome>` 默认是否为 `~/.agents`（用户级发现；项目级 `.agents/skills/` 已实测发现） | 🔶 | T4.3 |
| 7 | `--headless` 在生产 `remap` 中已实测可用；CLI 默认值**保持 `false`**，由 `SKILL.md` 固定传入 | ✅ 已拍板（2026-12-26） | owner |
| 8 | 仓库 `LICENSE` 定为 **MIT**（根 `LICENSE`，Copyright (c) 2026 PinContract contributors）；frontmatter `license` 仍不写（见 §2.2） | ✅ 已落盘（2026-12-26） | owner |
| 9 | P0 主力宿主定为 **DeepSeek Harness（dsh）**（zcode 本机未安装，Codex / Kimi Code 作 P1 横向对比仍待实测）；T4.2/T4.3 宿主跑测与冒烟待实测 | ✅ 已拍板（2026-12-26）；T4.2/T4.3 待实测 | owner / T4.2 |
| 10 | T-EDA 驱动器生产化（`src/tools/lceda/` 桥接 + 通用 `repin_simple.js` + `remap --plan-file`） | ✅ 代码已落位并通过离线 Fake 闭环（`tests/remap`）**与 2026-12-26 真实 ESP32-S3 样板真机实测**（Exit 0；[REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md)） | T3.2 |
| 11 | 根 `AGENTS.md` / `README.md` / `src/README.md` / `scripts/README.md` / `docs/TEST_PLAN.md` 已按 T5.0 同步到 Skill 形态，并由 `scripts/check_doc_links.py` 做零断链检查 | ✅ 已完成 | T5.0 |
| 12 | `pin_contract.schema.json` 与 `examples/esp32s3-demo/pin_contract.yaml` 字段级校验 | ✅ 已落位（T1.3；CI `yaml-schema` 校验 examples） | T1.3 |
| 13 | 规则 3 `ESP32S3_PIN_UNAVAILABLE` 拆出独立 `findings[].category = "PIN_UNAVAILABLE"`（Schema `const` 与 INTERFACES §2.1 / 本文 §3.6 同步；guardrail 仍按 `rule_id` 拦截） | ✅ 已完成（T1.4 落地） | T1.4 |
| 14 | `init` 新建模式的"临时文件 + 原子 rename + 失败清理"契约（含 `Exit 1 cleanup_verified` / `Exit 7 EXTRA_RESIDUAL_FILE` 两条路径单测） | ✅ 已实现并测试（`tests/contract/test_init.py`） | T1.3 |
