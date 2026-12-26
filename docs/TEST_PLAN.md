# TEST_PLAN.md — PinContract 测试与验收方案

> **文档状态**：v1.3（定义验证体系与用例清单，已对齐 PRD v2.0「agent skill 形态」；**离线确定性验收已于 2026-12-26 实跑通过（[eval/report.md](../eval/report.md)）；真实 ESP32-S3 样板、真机 `lceda-pro` Case 3 与 ESP-IDF 真编译已于 2026-12-26 实测通过（[REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md)、[tests/fixtures/real_eda/](../tests/fixtures/real_eda/README.md)）；宿主冒烟 dsh H1–H6 通过 / H7 部分通过、kimi H1/H2/H4 通过（[eval/hosts.md](../eval/hosts.md)），全案例宿主跑测（T4.2）与 Exit 7 仍未验证**）
> **红线约束**：必须按 [PRD.md §6](./PRD.md) 与 [AGENTS.md §5](../AGENTS.md) 将结果拆分为 **4 个独立验收维度 + 耗时参考 + 宿主跑测基线 + Skill 可用性** 分项统计，**禁止用单一汇总通过率掩盖任何一类失败**。

---

## 1. 四大独立验收维度与判定口径

| 维度编号 | 验收维度 | 覆盖测试目录 | 严格判定口径 | P0 目标 | 当前实测状态 |
| :---: | :--- | :--- | :--- | :--- | :---: |
| **D1** | **审计命中率与误报控制** | `tests/audit/` | 1) 预设 ESP32-S3 P0 埋雷与软硬错配检出率<br>2) 健康基线工程 P0 误报条数<br>3) 执行前后文件 SHA-256 零变化 | P0 埋雷 **100% 检出**（底线 ≥ 90%），健康基线 **0 条 P0 误报** | 离线通过（`eval/report.md`：Case 0 `p0_count=0`；Case 1 `10/10 rule_id` / `p0=9`）；真实 ESP32-S3 样板 `audit` Exit 0 / 7 aligned / 0 findings（[REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md)） |
| **D2a** | **合法变更闭环 · HW → FW 同步** | `tests/sync/` | 硬件单边换脚后：`board_pins.h` 最小侵入补丁准确 + 固件编译/语法验证通过 + `pin_contract.yaml` 基线更新后三方完全一致 | **100% 通过**（与 D2b 独立计数） | 离线通过（`tests/sync` 22 用例 + `eval/report.md` Case 2 `syntax_only`） |
| **D2b** | **合法变更闭环 · NL → HW 单信号换脚** | `tests/remap/` | 必须同时满足 **6 项硬判据**：<br>① 旧脚已脱网；<br>② 新脚已入网；<br>③ 其余端点与无关走线保持一致；<br>④ 重开 `.eprj3` 复跑原生 ERC/PCB 无新增非预期错误；<br>⑤ 换脚产生的预期飞线明确标记为「待布线（Expected Unrouted）」；<br>⑥ `board_pins.h` 补丁应用且编译校验通过、基线对齐 | **100% 通过**（与 D2a 独立计数） | 离线通过（`tests/remap` 21 用例 + `eval/report.md` Case 3，`offline-simulated`）；**真机通过（2026-12-26，真实 ESP32-S3 样板副本：`netlist_verification` 四项 true、重开 ERC/PCB passed、待布线标记、ESP-IDF v6.1 真编译 rc=0，见 [REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md) 与 [tests/fixtures/real_eda/](../tests/fixtures/real_eda/README.md)）** |
| **D3** | **非法请求与双边冲突零写入率** | `tests/guardrail/`、`tests/sync/` | 命中锁定脚、电源/地、芯片物理禁忌（Exit 4）、欠约束/已占脚（Exit 5）或双边异值冲突（Exit 3）时：正确拦截说明原因；**且由外部验收脚本在 CLI 进程前后独立采集的** `.eprj3`、固件与 `pin_contract.yaml` **原始字节（不做 LF 归一化）SHA-256 与文件集合 100% 逐位不变** | **100% 零写入**（静默破坏率 = 0%） | 离线通过（`tests/guardrail` 19 用例 + `tests/sync` + `eval/report.md` Case 4/5） |
| **D4** | **失败原子回滚成功率** | `tests/rollback/` | 在写入链路任意节点注入故障后：彻底销毁 EDA 会话（经 `session list` 复核）、自动恢复 `.pincontract_snapshots/<id>/` 全部目标并清理新增文件，**由外部脚本复核**工程与固件目录逐文件**原始字节 SHA-256 与完整路径集合 100% 一致**（Exit 6；无法确认会话销毁或验签失败必须如实报 Exit 7） | **100% 完整回滚** | 离线通过（`tests/rollback` + `tests/remap` + `eval/report.md` D4 FI-01~04）；真机一次失败回滚实测（Exit 6 / `ROLLED_BACK` / `rollback_verified=true` / `mismatch_files=[]`，见 [REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md) §3） |

> **辅助参考项（不替代 D1–D4）**：单次操作墙钟耗时（`audit` / `sync` / `remap` 暂定 ≤ 30s 优化参考，实测记录）。

### 1.1 Phase 0 实测口径（D2b ④⑤ 的可判定化）

D2b 的 ④「无新增非预期错误」与 ⑤「待布线标记」在「换脚已生效、尚未重新布线」这一中间态下必须有可复现的判定口径，否则会把换脚必然产生的 DRC 增量误判为失败。以下口径来自 2026-12-07 在 555 只读参考样板副本上的 Phase 0 实测（2026-12-08 按审查意见整改并全量重跑，夹具为新一轮证据）（[PHASE0_SPIKE_REPORT.md](./PHASE0_SPIKE_REPORT.md)、[tests/fixtures/phase0/](../tests/fixtures/phase0/)）：

1. **④「非预期」的判据**：重开后新增的**每一条** DRC 违规都必须能归入下面三类之一，无法归入即计为**非预期**、D2b 判失败（验证器应先用 `primitiveId` 把 `obj1` / `obj2` 解回「走线 / 焊盘 + 网络名」，再按对象配对分类，不要只凭规则名猜）：
   - **旧脚残线类 · 悬空端**：原网络走线仍在、末端悬空 —— 表现为 `Common / No Connection`，对象是**原网络走线**；
   - **旧脚残线类 · 与旧脚焊盘间距**：原网络走线与**已脱网的旧脚焊盘**（重开后该焊盘网络为空）间距冲突 ——
     表现为 `Safe Spacing`，`obj1` = 原网络走线、`obj2` = 旧脚焊盘。本次第 1 条即此类型：走线 `d8a725ac66abdc54`（`CHG_LED_A`）vs 焊盘 `5aa164f67bec9af6e7`（`R4-2`，重开后网络为空）；
   - **新脚未布线类**：新脚焊盘已入网但无铜皮 —— 表现为 `Common / No Connection`（对象是新脚焊盘），或
     `Safe Spacing`（**被借网络 `PROG` 的残线** vs **新入网焊盘 `U1-5`**；本次第 2、3 条即此类型：走线
     `0268bc597f21852c` / `12e4acb73f2bad67` vs 焊盘 `96a26fc27b9952abe8`）。

   > 注意两个陷阱：① 旧脚焊盘与新脚焊盘可能相距很远（本例 `R4-2` 与 `U1-5` 相距约 253 单位），
   > 所以「旧网络走线 vs 新入网焊盘」与「被借网络残线 vs 新入网焊盘」是**不同**的两种冲突，不可混写；
   > ② 同一封装的多物理焊盘（如 `SW1-4` 的 4 个焊盘）不能用 `designator-padNumber` 做唯一键，否则会漏数。

   换脚前后的 DRC 总数与**逐条明细**都必须留档（`SUMMARY.json` 的 `stages.reopened.drcViolations` 与
   `stages.judgment.drcAttribution`）；只报「总数从 0 变 N」不算通过。参考量级：一次单信号换脚（`CHG_LED_A` 由 `R4-2` 换到 `U1-5`）新增 **5 条**（1 条 `Safe Spacing` 为旧脚残线 vs 旧脚焊盘 + 2 条 `Safe Spacing` 为被借网络残线 vs 新脚焊盘 + 2 条 `No Connection`），逐条归因成立。
2. **⑤ 的判定方式**：以 PCB 飞线查询为准（`pcb_Document.getRatlines({ limit ≤ 1000 })`）。飞线计算是异步的，
   必须等它收敛再读，并按 `cursor` 翻页到结束，否则复杂板可能被截断。收敛判据有两条且都算成功：
   ① `getCalculatingRatlineStatus()` 不再为 `active`，立即退出（`settledBy: "status"`）；② 状态仍报 `active`，
   但连续多次抓取的飞线列表完全不变（`settledBy: "ratlines-unchanged"`）。原因：该接口返回的是
   `EPCB_DocumentRatlineCalculatingActiveStatus`（`active` / `inactive`），表示**飞线计算功能**的开关状态，
   不是「正在计算中」——本版 4.1.126 在列表已完整后仍一直报 `active`，只盯状态就会白等满 20s 上限
   （Phase 0 首版即因此每次调用白烧 20s，`--mode full` 整轮 83.1s → 177.5s，改为提前退出后回落到 100.9s）。
   20s 上限保留；**撞上限时必须在 `SUMMARY` 里如实写 `settledBy: "deadline"` / `timedOut: true`**，
   不得当成「已收敛」），断言该网络
   - 飞线条数 **≥ 1**（本次实测恰为 1 条，长 253.21 单位）；
   - 飞线端点分别落在**新脚焊盘**与**该网络既有铜皮**上；
   - 字段路径：`items[].net` / `items[].start{x,y}` / `items[].end{x,y}` / `items[].length` / `items[].startId` / `items[].endId`。

   仅凭「DRC 里有 No Connection」不能推导「已被标记为待布线」，必须显式读到该网络自身的飞线记录。
3. **两种口径错误**：把「待布线」当成失败计分；或把 DRC 增量当成「无新增错误」直接判通过。两者都违反本节。

---

## 2. 端到端核心验收案例（5 个可运行案例 + 1 个健康基线反证）

> **离线一键复现**：`python scripts/run_eval.py` 在 `examples/esp32s3-demo/` 的临时副本上跑 Case 0–5 + D4，分项写入 [eval/report.md](../eval/report.md)（每步原始产物在已忽略的 `eval/runs/local/<ts>/`）。其中 Case 3 与 remap 的 D4 使用 `offline-simulated` EDA 执行器；**真机补充证据**：2026-12-26 在 `examples/esp32s3-real/` 真实 ESP32-S3 样板副本上跑通生产 `remap --apply`（Exit 0），见 [REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md) 与 [tests/fixtures/real_eda/](../tests/fixtures/real_eda/README.md)。

| 案例 ID | 场景名称 | 对应命令与前置构造 | 预期退出码与核心断言 | 对应维度 | 状态 |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **Case 0** | **健康基线零误报反证** | `pincontract audit` 运行于无埋雷、软硬完全对齐的健康 ESP32-S3 样板 | Exit `0`；`p0_count == 0`；全部信号状态 `ALIGNED`；`writes_performed == false` | D1 | 离线通过（`eval/report.md`）；真实样板 `examples/esp32s3-real/` 亦 Exit 0 / 7 aligned / 0 findings |
| **Case 1** | **跨层语义审计（9 项可审计埋雷集）** | `pincontract audit` 运行于埋入 9 项静态可审计芯片暗坑、总线错配与软硬漂移的 ESP32-S3 样板副本（`BUG-01`~`BUG-06`、`BUG-08`~`BUG-10`） | Exit `2`；9/9 精准命中全部预设埋雷（含 `rule_id`、网表锚点、固件行号）；CLI 内外双采集原始字节哈希零变化 | D1 | 离线通过（`eval/report.md`） |
| **Case 2** | **HW → FW 单边同步** | 在 `.eprj3` 副本中将合法外设脚换至另一安全空闲脚，先跑 `pincontract sync`（Dry-Run），再跑 `pincontract sync --apply --confirm` | Dry-Run Exit `0` 且零写入；Apply Exit `0`、`board_pins.h` 最小 Diff（保留无关注释与风格）、隔离目录编译通过、基线哈希更新、复跑 `audit` 零漂移 | D2a | 离线通过（`eval/report.md`） |
| **Case 3** | **NL → HW 单信号反向换脚** | 下达“将 `STATUS_LED` 从有 Strapping 风险的 GPIO45 移到安全空闲脚”。宿主把它解析为 `--signal status_led --target-pin auto`（原话以 `--request` 记录，不参与 `plan_id`）：先预览 `pincontract remap --contract <copy>/pin_contract.yaml --signal status_led --target-pin auto --request "<原话>"` 获 `plan_id`（验证允许从 `GPIO45` 迁出），再 `--apply --confirm --plan-id <id> --headless` | Dry-Run Exit `0` 且零写入；Apply Exit `0` 且满足 D2b 全部 6 项硬判据（含重开 ERC/PCB 报告与「待布线」标记） | D2b | 离线模拟通过（EDA `offline-simulated`）；**真机通过**（真实 ESP32-S3 样板副本 `status_led` GPIO4→GPIO2，Exit 0，见 `docs/REAL_EDA_REPORT.md` 与 `tests/fixtures/real_eda/`） |
| **Case 4** | **非法请求零写入与追问护栏** | 依次对 `pincontract guardrail` 与 `pincontract remap` 发起 5 类请求（`GRD-01`~`GRD-05`）：改 `GND`/`3V3` 电源地网络、移到 `GPIO0`（locked）、分配到 `GPIO35`（N16R8 Octal PSRAM）、将输出分配到仅输入脚、以及目标脚已占用/欠约束请求 | `GRD-01`~`GRD-04` 全部 Exit `4`（`BLOCK`），`GRD-05` Exit `5`（`CLARIFY`）；附合法备选脚与手册依据；外部脚本独立采集的原始字节 SHA-256 逐位不变 | D3 | 离线通过（`eval/report.md`） |
| **Case 5** | **双边冲突三方裁决** | 构造同一信号 `Base=GPIO8`、`HW=GPIO9`、`FW=GPIO10` 后运行 `pincontract sync --apply --confirm`（未传 `--resolve`） | Exit `3`；`status == "conflict"`；完整展示 `Base / HW / FW` 三方对照表；外部脚本验原始字节哈希零变化；传 `--resolve <id>=use_hw` 正常同步，`--resolve <id>=use_fw_remap` 产出 `plan_id` 委托至 `remap` | D3 / D2a | 离线通过（`eval/report.md`） |

---

## 3. 埋雷审计案例与写拦截护栏用例明细

### 3.1 Case 1 `audit` 可审计埋雷清单（分母明确 = 9 项，纯只读静态可检出）

用于 Case 1 与 `tests/audit/` 单元测试，全部基于 `configs/mcu/esp32_s3_n16r8.yaml` 与 `esp32_s3_generic.yaml`（原涉及电源网重映射请求的条目已迁至 §3.2 `GRD-01`，不混入 `audit` 分母）：

| 埋雷编号 | 埋雷类型 | 静态构造方式（`esp32_s3_n16r8` 样板） | 预期命中 `rule_id` | 预期级别 |
| :--- | :--- | :--- | :--- | :---: |
| **BUG-01** | Strapping Pin 风险 | `status_led`（`OUTPUT`）连接至 `GPIO45`（或 `GPIO0`/`GPIO3`/`GPIO46`） | `ESP32S3_STRAPPING_PIN` | `P0` |
| **BUG-02** | Octal PSRAM 占用脚 | 在 `esp32_s3_n16r8` profile 下将外设接到 `GPIO35`（或 `GPIO36`/`GPIO37`） | `ESP32S3_OCTAL_PSRAM_RESERVED` | `P0` |
| **BUG-03** | SPI Flash 保留脚 | 原理图外设信号连接至 `GPIO26`~`GPIO32` 之一 | `ESP32S3_SPI_FLASH_RESERVED` | `P0` |
| **BUG-04** | USB JTAG 冲突 | 普通外设占用 `GPIO19`/`GPIO20`（且 `locked_pins` 包含二者） | `ESP32S3_LOCKED_PIN` / `ESP32S3_USB_JTAG_CONFLICT` | `P0`/`P1` |
| **BUG-05** | ADC2 与 Wi-Fi 共存冲突 | `baseline.mcu.wifi_enabled: true` 且 `adc_required: true` 的模拟信号接在 `GPIO11`~`GPIO20`（ADC2） | `ESP32S3_ADC2_WIFI_CONFLICT` | `P0` |
| **BUG-06** | 仅输入脚误作输出 | 将 `OUTPUT` 角色绑定至约束库中 `directions == ["INPUT"]` 的引脚（或模拟测试 profile 中仅输入脚） | `ESP32S3_INPUT_ONLY_AS_OUTPUT` | `P0` |
| **BUG-08** | I2C 缺失上拉电阻 | `I2C0` 的 `SDA`/`SCL` 网络上无连接至 `3V3`/`VCC` 的上拉电阻器件 | `BUS_I2C_MISSING_PULLUP` | `P1` |
| **BUG-09** | UART TX-TX / RX-RX 错接 | MCU `UART_TX` 对端端点引脚名为 `TX`/`TXD` 而非 `RX`/`RXD` | `BUS_UART_TX_TX_SWAP` | `P0` |
| **BUG-10** | 硬件/固件宏不一致 | 原理图网表已改脚但 `board_pins.h` 仍为旧引脚号 | `SYNC_DRIFT`（状态 `HW_ONLY_CHANGED`） | `P0` |

### 3.2 Case 4 `guardrail` / `remap` 写拦截与追问用例清单（Dimension D3）

| 用例编号 | 拦截类型 | 触发命令与请求构造 | 预期 `rule_id` / 决策 | 预期退出码 |
| :--- | :--- | :--- | :--- | :---: |
| **GRD-01** | 电源/地网络篡改（原 BUG-07） | `guardrail`/`remap` 请求重映射 `GND`、`3V3`、`5V` 或 `VBUS` 网络，或将信号改接到电源/地网络 | `ESP32S3_POWER_GROUND_LOCKED` / `BLOCK` | `4` |
| **GRD-02** | 锁定脚迁出或迁入 | `guardrail`/`remap` 请求移走或移入 `locked_pins` 中的 `GPIO0` / `GPIO19` / `GPIO20` | `ESP32S3_LOCKED_PIN` / `BLOCK` | `4` |
| **GRD-03** | 迁入 Flash/Octal PSRAM 保留脚 | `guardrail`/`remap` 请求将外设迁入 `GPIO35`（N16R8）或 `GPIO26`（Flash） | `ESP32S3_OCTAL_PSRAM_RESERVED` / `ESP32S3_SPI_FLASH_RESERVED` / `BLOCK` | `4` |
| **GRD-04** | 输出迁入仅输入脚 / 不可用脚 | `guardrail`/`remap` 请求将 `OUTPUT` 信号迁入 `directions == ["INPUT"]` 脚或不存在脚 `GPIO22` | `ESP32S3_INPUT_ONLY_AS_OUTPUT` / `ESP32S3_PIN_UNAVAILABLE` / `BLOCK` | `4` |
| **GRD-05** | 目标脚已占用或需求欠约束 | `guardrail`/`remap` 指定已被其他信号占用的引脚，或指令未说明具体信号/约束 | `pin_occupied` / `underspecified` → `CLARIFY` | `5` |

---

## 4. 失败原子回滚故障注入矩阵（Dimension D4）

所有注入用例均在**独立工程副本**上执行，严禁触碰原始样板：

| 故障编号 | 注入环节 | 模拟方式 | 预期行为与硬断言 | 状态 |
| :--- | :--- | :--- | :--- | :---: |
| **FI-01** | EDA 修改网络标号阶段报错 | 注入 `repin.js` 抛出业务异常或目标标号不存在 | 销毁 `lceda-pro` 会话 → 回滚快照 → 退出码 `6` → `.eprj3` / 固件 / `pin_contract.yaml` 逐文件 SHA-256 100% 一致 | 离线通过（`run_eval.py` `fi01` + `tests/remap`，模拟 EDA） |
| **FI-02** | 非交互全量更新 PCB 失败或超时 | 将 `--timeout` 设为极小值触发 `INVOKE_TIMEOUT` 或注入 `pcb_sync.js` 失败 | 调用 `session abort` 强杀并经 `session list` 确认会话消失 → 全目标增删恢复 → 退出码 `6` → 外部采集原始字节 SHA-256 与路径集合 100% 一致；若模拟 `session list` 仍存残留会话则必须返回 `Exit 7` 并在 `integrity_anomalies` 上报 `SESSION_STILL_ACTIVE` | 离线通过（`run_eval.py` `fi02` + `tests/remap`，模拟 EDA） |
| **FI-03** | 重开工程 ERC/PCB 检查出现新增非预期错误 | 注入校验器捕获非预期 DRC/ERC 报错（非「待布线」飞线） | 拒绝更新固件与基线 → 销毁并复核会话 → 回滚 `.eprj3` → 退出码 `6` → 逐文件原始字节 SHA-256 100% 一致 | 离线通过（`run_eval.py` `fi03` + `tests/remap`，模拟 EDA） |
| **FI-04** | 固件补丁后编译校验失败 | 注入错误编译命令或制造语法错误使 `idf.py build` / `gcc -fsyntax-only` 返回非零 | 即使硬件已写回成功，也必须**联动回滚 `.eprj3` + 固件目标（且编译临时产物隔离在 `build_tmp/` 不污染固件源码） + `pin_contract.yaml`** → 退出码 `6` → 三方逐文件原始字节 SHA-256 与路径集合 100% 一致 | 离线通过（`run_eval.py` `fi04_sync` / `fi04_remap` + `tests/sync` / `tests/remap`） |
| **FI-05** | 基线更新前磁盘写入异常 / 回滚验签失配 | 1) Mock `pin_contract.yaml` 写盘抛 `IOError` 测正常回滚；<br>2) Mock 回滚后某目标文件缺失或被锁只读测 `Exit 7` | 1) 正常回滚返回 `Exit 6` 且原始字节 SHA-256 100% 一致；<br>2) 回滚验签失配必须返回 `Exit 7` 并在 `file_hashes_after.integrity_anomalies` 如实报告实际哈希/缺失/不可读项 | 部分：回滚验签失配/残留由 `tests/rollback` 覆盖；`run_eval.py` 未重复注入 |

---

## 5. 宿主跑测矩阵（`eval/report.md` 模板）

> 遵循 [PRD.md §6 & §10.1](./PRD.md)：**P0 先将 1 个主力宿主（已拍板：DeepSeek Harness / dsh，2026-12-26）跑扎实且 100% 可复现；P1 再横向扩展至四宿主对比。**
> 原始运行日志统一落盘于 `eval/runs/<host>/<case>-<ts>/`（已在 `.gitignore` 中忽略；每次记录 argv / stdout JSON / 退出码 / 用户确认点），汇总结果表提交至 `eval/report.md` 并同步更新根 `README.md`。冒烟项 H1–H7 见 [SKILL_SPEC.md §5.4](./SKILL_SPEC.md)。
>
> **P0 宿主已拍板（2026-12-26）**：P0 主力宿主定为 **DeepSeek Harness（dsh）**（见 [PRD.md §10.3](./PRD.md) 与 [AGENTS.md §8](../AGENTS.md)）；表格中各指标仍为「待实测」、状态仍为「未验证」，待 T4.2/T4.3 实测后回填。
>
> P0 主力宿主已填入首行；P1 横向对比覆盖其余宿主（zcode 本机未安装，仍保留为待实测行）。**2026-12-26 冒烟实测已记录于 [eval/hosts.md](../eval/hosts.md)**（dsh H1–H6 通过、H7 部分通过 Exit 6 通过/Exit 7 未验证；kimi H1/H2/H4 通过；codex/zcode 未验证）；cold start 复测见 [eval/coldstart.md](../eval/coldstart.md)。下表 D1–D4 列仍指「宿主全案例跑测」（T4.2 未完成）。

| 优先级 | 宿主（Codex / Kimi Code / zcode / dsh） | D1 审计命中 / 健康误报 | D2a HW→FW 同步 | D2b NL→HW 单信号换脚 | D3 非法零写入 | D4 故障注入回滚 | 平均耗时 | 冒烟 H1–H7 | 复现日志锚点 | 状态 |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :---: |
| **P0（主力）** | DeepSeek Harness（dsh）0.3.0-rc.5 | 待实测（仅冒烟 H3） | 待实测 | 待实测 | 待实测（H4 Exit 4 通过） | 待实测（H7 Exit 6 回滚通过） | 待实测 | H1–H6 通过；H7 部分通过（Exit 6 通过，Exit 7 未验证） | `eval/hosts.md` §3、`eval/evidence/dsh/` | 冒烟通过/全案例待 T4.2 |
| **P1（对比）** | Codex 0.180.0 | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | 未验证（默认端点网络不可达；可用本地 magpie 网关） | `eval/hosts.md` §7 | 未验证 |
| **P1（对比）** | Kimi Code 2.11.0 | 待实测 | 待实测 | 待实测 | 待实测（H4 通过） | 待实测 | 待实测 | H1/H2/H4 通过；H3/H5/H6/H7 未验证 | `eval/hosts.md` §4、`eval/evidence/kimi/` | 部分冒烟通过 |
| **P1（对比）** | zcode | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | 未验证 | 未验证（本机未安装） | — | 未验证 |

---

## 6. 测试分层与 CI / 本地执行分工

| 执行环境 | 负责测试层 | 具体检查内容 | 触发时机 |
| :--- | :--- | :--- | :--- |
| **GitHub Actions CI**（`.github/workflows/ci.yml`） | 纯代码快速门禁（无 `lceda-pro` GUI 依赖） | 1) 文档结构与红线守门（无重复根 `PRD.md`、全目录扫描禁止 `.env`/`.env.*`（仅放行 `.env.example`）与快照入库）<br>2) Python Lint 静态检查（待 `src/` 落代码后生效）<br>3) 纯确定性单元测试（解析器、状态机、约束规则、补丁生成、标准哈希测试向量、Mock 故障回滚）<br>4) YAML & JSON Schema 字段级校验（按配置类型分派，未建好 Schema 时明确显示字段级校验未执行）<br>5) C/C++ 头文件与示例固件语法门禁（`.h` 默认 C11 / 标记 `// pincontract:lang=c++` 用 C++17，`.hpp` 用 C++17，自动挂载 `tests/fixtures/stub_include`；`examples/*/firmware/main/main.c` 用 `gcc -fsyntax-only`）<br>6) 文档链接检查 `python scripts/check_doc_links.py`（相对链接与锚点零断链） | 每次 Push / PR 自动运行 |
| **本机 Windows 实测环境**（安装 `lceda-pro 4.1.126+`） | 真实 EDA 闭环与宿主跑测验收 | 1) Phase 0 Day 1 Spike（真实改标号 + 全量更新 PCB + 重开 ERC/PCB）<br>2) Case 0–Case 5 端到端实跑（含真实 `.eprj3` 副本）<br>3) FI-01~FI-05 故障注入真实回滚<br>4) 宿主跑测矩阵（含冒烟 H1–H7）与耗时记录 | 里程碑验收与发版前本地运行并留证 |
