# PHASE0_SPIKE_REPORT — 单信号真实换脚（Day 1 · 对应 Story 0）

> **状态**：已完成，实测通过（headless 全链路，零可见窗口）。
> **日期**：2026-12-07 首轮实测｜2026-12-08 按审查意见整改后全量重跑｜2026-12-08 收尾轮重跑（飞线等待改为提前退出，夹具与本文哈希全部对齐本次运行）　**执行环境**：本机 `JLCEDA Pro 4.1.126.e878aa07` + `lceda-pro` CLI
> **参考样本**：`LiIon-555-Breathing-Light/`（仓库外只读样本：USB-C 5V / 1S 锂电 / TLC555 呼吸灯 / 电源路径）
> **可复现脚本**：[`scripts/phase0_repin_spike.py`](../scripts/phase0_repin_spike.py) + [`scripts/phase0_spikes/`](../scripts/phase0_spikes/)
> **证据夹具**：[`tests/fixtures/phase0/`](../tests/fixtures/phase0/)（含原始 CLI 调用日志与 SUMMARY）

## 0. 结论摘要

- **这条路在本机跑得通**：改网络标号 → 非交互全量更新 PCB → 关会话重开读回校验 → 原子回滚，全部经 `lceda-pro` CLI 在 **headless** 下完成；本轮入库的三份 `calls.jsonl` 合计 **8 个会话**（换脚 4 + 故障注入 3 + 导出 1）全程 `headless=true`，**没有弹出过任何可见窗口**（首轮探索调试轮次的会话未入库，不在此计数内）。
- **`--mode full` 的 `ok` 不再只看回滚哈希**：12 条判据（旧脚脱网／新脚入网／其余端点不变／其余焊盘不变／457 条走线不变／预期飞线／`importChanges===true`／`save===true`／三个目标工程文件确实改写／焊盘索引覆盖全部 102 个物理焊盘／回滚干净／原件 PRISTINE）全部 PASS 才算 PASS，任一条失败即 FAIL（第 4.1 节）。
- **`AGENTS.md §4.1.4` 五条硬验收判据逐条满足**（见第 5 节），其中「其余端点与无关走线保持一致」是 **102 个物理焊盘里只有 2 个焊盘**发生变化、**457 条走线零变化**。
- **`pcb_Net.setNetlist` 不是设计同步入口**：它返回 `true` 却零改动。真正的入口是 `pcb_Document.importChanges(undefined, true)` + `pcb_Document.save()`。
- **换脚不是一次属性写入**：受本 EDA 数据结构与合并行为限制，必须「摘脚 → 改导线 → 改网络标号 → 修对端」四步（第 3、10 节）。
- **`.enet` 与原生检查 JSON 已做成文件级导出**：`sch_ManufactureData.getNetlistFile` / `pcb_ManufactureData.getNetlistFile` 在 headless 下可用，配合 `sys_FileSystem.saveFileToFileSystem` 真正落盘；导出的 Protel2 网表文件 SHA-256 与换脚判据所用基线网表**逐字节相同**（第 1.1 节）。
- **`importChanges` 只同步焊盘网络归属，不删旧走线、不重新布线**，因此换脚后 DRC 必然新增，必须由上层明确「预期/非预期」分类（第 6 节）。

## 1. 环境与范围

| 项 | 值 |
| :--- | :--- |
| EDA | `JLCEDA Pro 4.1.126.e878aa07`（`lceda-pro doctor` → `connected: true`、`versionMatch: true`） |
| 工程格式 | `.eprj3` **文件夹**工程（`format: "folder"`，与编辑器双向同步） |
| 打开方式 | `lceda-pro open --path <copy.eprj3> --headless true` |
| 写作用域 | 仅工程**副本**；参考样本全程只读，前后哈希一致 |
| 未覆盖 | `.eprj2` 工程、在线工程（第 13 节） |

换脚对象：

| 项 | 值 |
| :--- | :--- |
| 信号 | `CHG_LED_A`（充电指示灯 LED 阳极网络） |
| 旧脚 | `R4-2`（画布坐标 635,960）—— 移出 `CHG_LED_A` |
| 新脚 | `U1-5`（MCP73831 的 PROG 脚，495,875）—— 并入 `CHG_LED_A` |
| 被借网络的幸存脚 | `R3-1`（440,895）—— 仍留在 `PROG` |
| 新导线几何 | (695,960) → (695,910) → (495,910) → (495,875) |

新导线路径经过程序化碰撞校验（见附录 A）：**与 99 个引脚、48 条既有导线的所有线段均无交点**，
既不会误连到别的脚，也不会被 EDA 吸附合并。

### 1.1 T0.4 文件级导出链路：`.enet` + 原生检查 JSON（2026-12-07 首次实测，2026-12-08 重跑一致）

T0.4 的验收证据要求「在临时副本导出 `.enet` 与原生检查 JSON」。本报告此前的证据只有**内存里的**网表字符串
（`sch_Netlist.getNetlist`）与 ERC/DRC 对象，缺「文件」这一半；本节补上实测，链路与证据如下。

**链路**（全部 headless，零可见窗口）：

```text
eda.sch_ManufactureData.getNetlistFile(name, ESYS_NetlistType.JLCEDA_PRO) -> File
eda.sch_ManufactureData.getNetlistFile(name, ESYS_NetlistType.PROTEL2)    -> File
eda.pcb_ManufactureData.getNetlistFile(name, ESYS_NetlistType.JLCEDA_PRO) -> File
eda.sys_FileSystem.saveFileToFileSystem("<绝对目录>/", File, "<文件名>") -> boolean
```

复现：

```bash
python scripts/phase0_repin_spike.py --mode export-netlist \
    --sample-dir <path/to>/LiIon-555-Breathing-Light
```

导出的三个文件（夹具见 [`tests/fixtures/phase0/repin-full/netlist-export/`](../tests/fixtures/phase0/repin-full/netlist-export/)）：

| 文件 | API | API 自带名 | `File.size` | 磁盘字节 | 磁盘 SHA-256 |
| :--- | :--- | :--- | ---: | ---: | :--- |
| `sch-JLCEDA.enet` | `sch_ManufactureData.getNetlistFile` | `Schematic.enet` | 107502 | 107502 | `759458f642657abe…` |
| `sch-PROTEL2.enet` | `sch_ManufactureData.getNetlistFile` | `Schematic.net` | 41976 | 41976 | `b9d5fb2ec6c2e284…` |
| `pcb-JLCEDA.enet` | `pcb_ManufactureData.getNetlistFile` | `PCB.enet` | 77572 | 77572 | `ea4947f8df62de79…` |

**这确实不是静默 no-op（与坑 1 相反的结论，且已做反向对照）**：

| 检查 | 结果 |
| :--- | :--- |
| `saveFileToFileSystem` 返回值 | `true`（3/3） |
| `File.size` vs 磁盘字节 | 3/3 相等，差 0 字节 |
| `existsPathInFileSystem(写入路径)` | `true`（3/3）；对不存在的路径返回 `false` |
| **反向对照**：写入不存在的目录 | 返回 `false`、`existsPathInFileSystem` 返回 `false` → 失败会被如实上报 |

**内容正确性三重交叉校验**：

1. `sch-PROTEL2.enet` 的文件文本与同一会话内 `sch_Netlist.getNetlist(PROTEL2)` **逐字符相等**（37338 字符）。
2. 该文件的 SHA-256 `b9d5fb2ec6c2e284…` 与换脚夹具记录的**基线网表哈希**（
   [`repin-full/SUMMARY.json`](../tests/fixtures/phase0/repin-full/SUMMARY.json) 的
   `stages.rollbackVerify.baselineNetlistSha256`）**完全相同** —— 导出的就是换脚判据依据的同一份设计。
3. 两份 JLCEDA 格式导出与样本自带交付物逐行对比：`sch-JLCEDA.enet` 与
   `<sample>/exports/555-Schematic.enet` 2731/2732 行相同、`pcb-JLCEDA.enet` 与
   `<sample>/exports/555-PCB.enet` 2435/2436 行相同，**唯一不同的那行是 `projectId`**
   （该字段由工程所在路径派生，副本路径与样本原路径不同，属预期差异）。

**原生检查 JSON**：`native-checks.json` 由 `sch_Drc.check(true,false,true)` + `pcb_Drc.checkDetailed`
+ `pcb_Drc.getDrcResult()` 的结果转录，内容为 ERC 1 条 `warn / ATTRMATCHCODE`（`Q1($1I8)`，改动前即存在）、
DRC `passed` / 0 条 —— 与样本自带交付的 `<sample>/exports/555-Native-Checks.json`
记录（`pcbDRC: []`、`nativeDrcDetails.state: passed`、同一条 `ATTRMATCHCODE`）一致。

**零改动**：导出前后临时副本 15/15 文件哈希均等于基线，只读参考样本开工与收工均 PRISTINE（15/15），
导出产物只落在 `tmp/runs/<时间戳>/exports/`（及显式 `--fixture-out` 指定的夹具目录）。

**调用约束（实测，非 no-op 坑）**：

| 观测 | 结论 |
| :--- | :--- |
| `sys_FileSystem.saveFile(File)` 自带 `notRecommendedFor: cli`「会弹保存对话框」 | CLI 下**不可用**，必须走 `saveFileToFileSystem(uri, File, fileName)`；`uri` 以 `/` 结尾才被识别为目录 |
| `sys_FileSystem.readFileFromFileSystem` 能读工程自身的 `.eprj3`，但对**本会话刚写入仓库 tmp 目录**的文件返回 `undefined` | 读回校验受客户端路径白名单限制，**落盘证明只能由驱动侧对文件取哈希**（与 `pcb_Document.save()` 同一条规矩） |
| `sch_ManufactureData.getNetlistFile` 在 **PCB 文档为 active** 时返回 `undefined`（不是 File，探针未判空即把它交给 `saveFileToFileSystem`），随后才抛 `EXECUTION_ERROR: Failed to execute 'readAsDataURL' on 'FileReader': parameter 1 is not of type 'Blob'`；同一调用在原理图 active 时返回正常 File | **必须在目标文档为 active 时取网表并立刻落盘**，不要攒到最后批量导出（`--mode export-netlist` 已按此顺序写入，并把 `apiReturned` / `writerInput` / `threw` 三段分开记录，避免把「API 返回 undefined」误写成「File 坏了」） |
| `pcb_Drc.getDrcResult()` 只回放「最近一次检查」；在 `checkDetailed` **之前**调用得到 `state: "notChecked"` | 先 `checkDetailed` 再 `getDrcResult`，并对 `notChecked` 显式抛错 |

## 2. 怎么复现

```bash
# 全流程：换脚 → 全量更新 PCB → 重开校验 → 回滚 → 复核
python scripts/phase0_repin_spike.py --mode full \
    --sample-dir <path/to>/LiIon-555-Breathing-Light

# 回滚演练：原理图写完后主动注入失败，验证 100% 原子回滚
python scripts/phase0_repin_spike.py --mode full --inject-failure \
    --sample-dir <path/to>/LiIon-555-Breathing-Light

# 只把工作副本恢复成基线并校验（不动 EDA）
python scripts/phase0_repin_spike.py --mode rollback-only

# T0.4 文件级导出：`.enet` 网表文件 + 原生检查 JSON（只产出物到 tmp/，不动工程）
python scripts/phase0_repin_spike.py --mode export-netlist \
    --sample-dir <path/to>/LiIon-555-Breathing-Light \
    --fixture-out tests/fixtures/phase0/repin-full/netlist-export   # 可选：发布到夹具目录
```

- **依赖**：Python 3.11+ 标准库即可，无第三方包；`lceda-pro` 由 `--lceda-bin` / `$LCEDA_PRO_BIN` / `PATH` 三级解析（**不写死路径**）。
- **样本基线**：默认读取 [`tests/fixtures/phase0/555-baseline.sha256`](../tests/fixtures/phase0/555-baseline.sha256)；工作副本落在 `tmp/555-spike/LiIon-555-Breathing-Light/`（`tmp/` 已 gitignore）。
- **产物**：`tmp/runs/<UTC时间戳>-<模式>/`，含 `calls.jsonl`（每条 CLI 的 argv / 返回码 / 原始 stdout / 耗时）、`callNN-*.json`（每个探针完整返回）、`stash/`（写前快照）、`SUMMARY.md` / `SUMMARY.json`。
- **脱敏**：落盘证据中的本机路径统一替换为 `<repo>` / `<sample>` / `<lceda-pro>` / `<home>`，不影响任何哈希、坐标或返回码。

## 3. 换脚做了什么（四步写序列）

| # | 调用 | 作用 |
| :-: | :--- | :--- |
| 1 | `sch_SourcePrimitiveWire.removePinWires({…, primitiveId: <U1>, pinId: <U1-5>})` | 把**新脚**从它原来的网络（`PROG`）上摘下来 |
| 2 | `sch_PrimitiveWire.get(<CHG_LED_A 导线>).setState_Line([[...]]); .done()` | 把 `CHG_LED_A` 的导线改道到新脚，**导线图元 id 不变** |
| 3 | `sch_SourcePrimitiveAttribute.updateNetLabel({…, primitiveId: <标号>, x: 600, y: 910})` | **改网络标号**：锚点跟随新导线几何 |
| 4 | `sch_SourcePrimitiveWire.add(<R3-1 stub>)` + `sch_SourcePrimitiveAttribute.addNetLabel("PROG")` | 补回被借网络的另一端，使 `R3-1` 仍叫 `PROG` |

### 为什么不是「一次属性写入」

1. 本工程的每个信号网络都是**一整条导线图元**，网络标号是**挂在该导线下的属性图元**（落盘 `key: "NET"`）。
   所以「哪个脚属于哪个信号」由导线几何决定，改标号本身不会让信号换脚。
2. 先画线到新脚再改标号会**并网**：实测第一次尝试时，导线终点落在已布线的 `U1-5` 上，EDA 直接把
   `PROG` 的线段**静默追加合并**进 `CHG_LED_A` 的导线（`CHG_LED_A` 与 `PROG` 合成一个网络）。
   因此第 1 步「先摘脚」是硬前提（坑 4）。
3. 摘脚会连同导线一起删掉，而标号是导线的子属性，会被**级联删除**（坑 5）。所以标号必须在第 3/4 步重建或重新挂靠。

## 4. 非交互全量更新 PCB

| 调用 | 返回 | 是否真的改了盘 | 结论 |
| :--- | :--- | :--- | :--- |
| `pcb_Net.setNetlist(ESYS_NetlistType.PROTEL2, <原理图网表>)` | `true` | **否**（`PCB2.epcb2` 哈希不变、焊盘零变化） | ❌ 不是同步入口 |
| `pcb_Net.setNetlist(…, <PCB 自己的网表，改一个网络名>)` | `true` | **否** | ❌ 复现，排除「入参格式不对」 |
| `pcb_Document.importChanges(undefined, true)` | `true` | 是（**内存态**）—— 焊盘网络按原理图差异更新 | ✅ 设计同步入口 |
| `pcb_Document.save()` | `true` | 是 —— `PCB2.epcb2` 哈希变化 | ✅ 落盘（返回值不能当落盘证据，须核哈希） |

`importChanges` 的 `force=true` 跳过「导入更新」确认弹窗、全量导入并**等导入完成再返回**，这是
CLI/headless 下「更新/转换原理图到 PCB」的等价入口（`docs/INTERFACES.md §5.2` 的 `update_pcb_and_save.js`）。

焊盘网络实际变化（**102 个物理焊盘里只有 2 个**；`SW1-4` 是一个封装上的 4 个物理焊盘，
`judge()` 按 `(designator-pad, x, y)` 建索引，因此 102 ≠ 99，不会把同名焊盘静默去重）：

```text
R4-2: CHG_LED_A -> ""          (旧脚脱网)
U1-5: PROG      -> CHG_LED_A   (新脚入网)
```

### 4.1 `--mode full` 的 `ok` 到底是什么

`ok` 不再是“回滚哈希干净”一条，而是 `SUMMARY.md` 里那张 **Acceptance criteria** 表 12 条全部为 PASS：

| 判据 | 来源 | 防的是什么 |
| :--- | :--- | :--- |
| `oldPinDetached` / `newPinJoined` | 重开后 PCB 焊盘网络 | 换脚根本没生效 |
| `otherEndpointsUnchanged` / `unrelatedPadsUnchanged` | 重开后逐焊盘比对（全 102 个物理焊盘） | 误改其它网络；同名焊盘被静默去重 |
| `unrelatedLinesUnchanged` | 重开后逐走线比对（457 条，按 net/layer/端点） | 无关铜皮被动过 |
| `expectedRatlineMarked` | `getRatlines()` 里该网络 ≥ 1 条飞线 | 把“没布线”当成 “没改动” |
| `importChangesTrue` / `pcbSaveTrue` | `pcb_sync.js` 内的业务布尔（false 直接 `throw`） | 静默 no-op（坑 1） |
| `expectedProjectFilesChanged` | 改前/改后文件哈希（3 个目标工程文件必须变） | “内存改了、盘上没写” |
| `padIndexComplete` | 物理焊盘数 == 索引数（102） | 焊盘被去重而漏检 |
| `rollbackClean` / `originalPristine` | 回滚后全树哈希 + 原件 15 文件哈希 | 回滚不完整 / 动了原件 |

失败即退出码非 0 并出 `FAIL` 摘要；`SUMMARY.json` 的 `stages.criteria` 逐条留布尔值。

## 5. 重开校验（`AGENTS.md §4.1.4` 五条硬判据）

**流程**：`session close --destroy true` → `session list` 复核目标 `sessionId` 不再是 `alive`（仍在列表但 `status` 为 `closed`，必要时再 `session abort`）→ 重新 `open --headless` →
`export_netlist` + 原生 ERC/DRC + 焊盘网络 + 飞线全量重读。等价于 `docs/INTERFACES.md §5.2` 的「重开验收硬流程」。
该复核已固化在 `scripts/phase0_repin_spike.py` 的 `close_session()` 里：每次关闭都实际调用 `session list`，结果落在入库夹具的
`calls.jsonl`（`session-list-<tag>` 记录，换脚一轮 4 次、故障注入一轮 3 次），不再只写在文档里。

| # | 判据（原文） | 结果 | 证据 |
| :-: | :--- | :--- | :--- |
| 1 | 旧脚已脱网 | **PASS** | `R4-2` 焊盘网络 `CHG_LED_A` → ``（空）；ERC 新增 `CHECKFLOATPIN` 且明确指向 `R4` 的 `2` 号脚 |
| 2 | 新脚已入网 | **PASS** | `U1-5` 焊盘网络 `PROG` → `CHG_LED_A`；原理图网表 `CHG_LED_A = {D2-1, U1-5}` |
| 3 | 其余端点与无关走线保持一致 | **PASS** | 除上述两个脚外 **0 个焊盘**网络变化（全 102 个物理焊盘逐脚比对）、**457 条走线逐条按 net/layer/端点比对 0 变化**；`D2-1` 仍 `CHG_LED_A`、`R3-1` 仍 `PROG`；PCB 网络数 21 → 21（`judgment.unrelatedLinesUnchanged = true`、`lineCount 457 -> 457`） |
| 4 | 重开复跑原生 ERC/PCB 检查无**新增非预期**错误 | **PASS（有新增，但逐条归因为预期）** | DRC 0 → 5、ERC 1 → 3，全部为「换脚后尚未重新布线」的直接后果，逐条见第 6 节；无一条来自工具链自身 |
| 5 | 预期飞线标记为「待布线（Expected Unrouted）」 | **PASS** | 飞线 0 → 1：`net=CHG_LED_A`，(482.28,584.79)→(541.5,338.6)，长 253.21；起点是新 `U1-5` 焊盘，终点是旧 `CHG_LED_A` 铜皮端点 |

> 判据 4 的口径提醒：换脚**完成**与换脚**布线完成**是两件事。本次只做换脚与全量同步，不做布线，
> 因此 DRC 一定新增；上层校验器必须把「预期未布线」与「非预期错误」分开统计，否则会永远判失败。

> 判据 5 的读取口径：`getCalculatingRatlineStatus()` 返回的是 `EPCB_DocumentRatlineCalculatingActiveStatus`
> （`active` / `inactive`，`lceda-pro doc api` 注明是「飞线计算**功能**状态」），本版 4.1.126 在列表已完整后仍一直答 `active`，
> 所以等待改为「状态离开 `active` 或连续多次抓取的列表不再变化即退出」，20s 只作硬上限。本次实测三次探测均为
> `settledBy=ratlines-unchanged`、`polls=3`、`waitedMs≈1.4–1.5s`；改前每次白等满 20s，`--mode full` 整轮 177.5s → 本次 100.9s。

## 6. DRC / ERC 明细（重开后）

DRC 0 → 5（`state: failed`）：

| 规则 | 错误类型 | 对象 1 | 对象 2 | 位置 |
| :--- | :--- | :--- | :--- | :--- |
| `copperThickness1oz` | `Safe Spacing` | `d8a725ac66abdc54`（走线） | `5aa164f67bec9af6e7`（SMD 焊盘） | (541.5, 338.6) |
| `copperThickness1oz` | `Safe Spacing` | `0268bc597f21852c`（走线） | `96a26fc27b9952abe8`（SMD 焊盘 = `U1-5`） | (482.30, 584.8) |
| `copperThickness1oz` | `Safe Spacing` | `12e4acb73f2bad67`（走线） | `96a26fc27b9952abe8`（SMD 焊盘 = `U1-5`） | (481, 586.6) |
| `Common` | `No Connection` | `96a26fc27b9952abe8`（SMD 焊盘 = `U1-5`） | — | (482.28, 584.79) |
| `Common` | `No Connection` | `d8a725ac66abdc54`（走线） | — | (585.25, 338.6) |

归因（由 `judge()` 的 `drcAttribution` 按 primitiveId 自动解析，不是手写结论）：

- 第 1 条 = **原网络残线 vs 已脱网的旧脚焊盘**：`d8a725ac66abdc54` 是旧 `CHG_LED_A` 走线（仍连着 `D2-1` 一侧铜皮），
  `5aa164f67bec9af6e7` 是 `R4-2` 焊盘（重开后网络已为空）；
- 第 2、3 条 = **被借网络残线 vs 新入网焊盘**：`0268bc597f21852c` / `12e4acb73f2bad67` 是被借网络 `PROG` 的残留走线，
  `96a26fc27b9952abe8` 是 `U1-5` 焊盘（重开后网络为 `CHG_LED_A`）；`R4-2` 与 `U1-5` 相距约 253 单位，
  旧 `CHG_LED_A` 走线**并不在** `U1-5` 附近；
- 后 2 条 `No Connection` 分别是「新脚还没布线」与「旧走线到 `R4-2` 的那一段悬空」——**全部是换脚未重布的必然结果**。

ERC 1 → 3（均为 `warn`）：

| 规则 | 对象 | 归因 |
| :--- | :--- | :--- |
| `SHOWDANDLING` | `$1N244` | 第 4 步补的 `R3-1` stub 悬空端（预期） |
| `CHECKFLOATPIN` | `R4` 脚 `2` | 旧脚脱网（判据 1 的直接证据） |
| `ATTRMATCHCODE` | `Q1($1I8)` | **改动前就存在**，非本次引入 |

## 7. 文件哈希（改前 / 改后 / 回滚后）

下表取自入库夹具同源的 `--mode full` 运行 `tmp/runs/20261208T092808Z-repin-full/`（`tests/fixtures/phase0/repin-full/SUMMARY.json`）：

| 文件 | 改前 | 改后 | 回滚后 |
| :--- | :--- | :--- | :--- |
| `LiIon-555-Breathing-Light.eprj3` | `fc28328c671eb5b6…` | `16a623e0a2927a52…` | `fc28328c671eb5b6…` ✔ |
| `pcb/PCB2.epcb2` | `79078318e4892a6b…` | `0a24eb9eeb77f272…` | `79078318e4892a6b…` ✔ |
| `sch/Schematic1/P1.esch2` | `1d6672ea7481f6a9…` | `fc9df84e6fb5d74c…` | `1d6672ea7481f6a9…` ✔ |
| `sch/Schematic1/Schematic1.ecfg` | `f7e9fe90f9ca42e5…` | 未变 | `f7e9fe90f9ca42e5…` ✔ |

**稳定性说明（重要）**：`改后` 哈希**不能跨轮次断言**——编辑器写入会打 ticket/时间戳，同一换脚两次运行
三个文件的写后哈希都不同（本轮即与上一轮入库夹具不同，两者都正确）。**可断言的稳定量是「改前」与「回滚后」**，两者逐字节等于
[`tests/fixtures/phase0/555-baseline.sha256`](../tests/fixtures/phase0/555-baseline.sha256)（哈希轨道 B，原始字节）。

## 8. 原子回滚（故障注入实测）

```
python scripts/phase0_repin_spike.py --mode full --inject-failure
```

在原理图写完之后、PCB 更新之前主动抛异常（模拟中途失败）：

```text
[3] re-pin …   schematic CHG_LED_A pins: ['D2-1','U1-5']   schematic PROG pins: ['R3-1']
!! aborted: INJECTED FAILURE: aborting after the schematic write, before the PCB update
[recovery] restoring the working copy from the stash
[recovery] hash diff vs baseline: CLEAN
[recovery] netlist identical to baseline: True; pads identical: True
[recovery] injected failure rolled back cleanly -> treating this run as PASS
```

- 恢复后 4 个工程文件的哈希差集：`{"changed": [], "missing": [], "added": []}`（全树 15/15 与基线一致）。
- **不只是哈希一致**：重开工程读回的网表 SHA-256 `b9d5fb2ec6c2e284…`（与基线同一值），焊盘网络映射逐键相等；
  回滚后 DRC 0、飞线 0、ERC 1（回到基线的既有 `ATTRMATCHCODE`）。
- 回滚顺序对齐 `docs/INTERFACES.md §5.4`：先 `session close --destroy true` 并用 `session list` 复核目标会话不再是 `alive`
  （异常路径同时置 `session = None`，避免 `finally` 二次关闭；`reopen_and_read()` 用 `try/finally` 保证读失败也释放会话），
  再覆盖文件——否则编辑器会把内存脏状态反写覆盖快照（坑 5 相邻风险）。
- 该轮脚本的 `injectedFailureRaised` 为 `true`，即**只有**注入点抛出的 `InjectedFailure` 才把故障注入轮次判为 PASS；
  注入点之前的真实崩溃仍会以 FAIL 退出（不再被回滚干净这一条件掩盖）。

## 9. 参考样本零改动

| 时点 | 结果 |
| :--- | :--- |
| 开工前 | 15/15 文件哈希 == 基线 → **PRISTINE** |
| 收工后 | 15/15 文件哈希 == 基线 → **PRISTINE**，`changed files: none` |

全部写操作只落在副本 `tmp/555-spike/…`；`LiIon-555-Breathing-Light/` 与 `docs/` 未被脚本触碰；
未安装任何额外依赖。

## 10. 七条实测坑（Phase 0 结论固化）

> 这七条是上层 `remap` 实现必须吸收的前提，请勿再踩第二次。
> 导出链路另有一条**已实测、但不属于“坑”**的调用约束（`getNetlistFile` 必须在目标文档为 active 时调用，
> 否则 `saveFileToFileSystem` 会抛 `FileReader` 类型错），见第 1.1 节末尾的「调用约束」表。

| # | 坑 | 实测现象 | 正确做法 |
| :-: | :--- | :--- | :--- |
| **坑 1** | `pcb_Net.setNetlist` 是静默 no-op | 两次不同入参（原理图 Protel2 网表 / PCB 自己的网表改名）都返回 `true`，`PCB2.epcb2` 哈希与焊盘网络零变化 | 用 `pcb_Document.importChanges(undefined, true)` + `pcb_Document.save()`，并以**文件哈希**验落盘 |
| **坑 2** | 全量更新只同步「网络归属」，不清理不布线 | `importChanges` 后旧网络残走线仍在、新连接无铜皮；DRC 0→5 | 换脚闭环必须把「预期未布线」单独分类；要么补布线，要么明确不承诺布线 |
| **坑 3** | `NO_CONNECT` 脚无法被聚合 | 把信号换到被标 `NO_CONNECT` 的脚（本工程 `U2-3`、`SW1-1`）时 `sch_SourcePrimitiveWire.remove` 返回 `NO_CONNECT_BLOCKED`（"本次连接涉及标记为 NO_CONNECT 的网络，无法聚合"） | **已固化进 `repin.js` 第 0 步**：写之前先用 `sch_PrimitiveComponent.getAllPinsByPrimitiveId(targetComponentId)` 找到目标脚并读 `getState_NoConnected()`，为 `true` 直接 `throw NO_CONNECT_BLOCKED`（实测：`U2-3`、`SW1-1` 会抛，`U1-5` 为 `false` 放行）；注意 `sch_PrimitivePin.getAllPrimitiveId()` 在**图页**里恒返回 `[]`（那个类只管符号编辑器引脚），不要用它找目标脚 |
| **坑 4** | 加脚必须先摘脚，否则**静默并网** | 直接画线到已有导线的引脚，EDA 把两条导线**合并成一条**（`PROG` 线段被追加进 `CHG_LED_A`，两网络合一） | 顺序固定：`removePinWires(目标脚)` → 改/建导线。绝不先连后改 |
| **坑 5** | 网络标号是导线的**子属性**，会级联删除 | `removePinWires` / 删导线后，挂在它下面的 `NET` 属性一起消失，信号名丢失 | 标号必须显式重建（`addNetLabel`）或改挂到新导线上；同时注意落盘 `key` 是 `NET` 而 API 读出来是 `"Name"`，`sch_PrimitiveAttribute.getAll()` **不含**网络标号，要用 `getAll(<导线id>)` 或 `get(<标号id>)` 才读得到 |
| **坑 6** | `sch_PrimitiveWire.modify` 不可用 | 扁平数组抛 `EXECUTION_ERROR: modify failed!`；嵌套数组返回对象但**不落盘**（`get()` 仍是旧 line） | 改导线只能 `get() → setState_Line() → done()`（async 图元约定）；`sch_SourcePrimitiveWire` 侧根本没有 `modify` |
| **坑 7** | 网页/在线工程未验证 | `.eprj3` 文件夹工程的双向同步与 `save()` 语义已实测；`.eprj2` 与在线工程走上传链路，失败只体现为服务端未变化 | 首版只承诺 `.eprj3` 文件夹工程；`.eprj2`/在线工程须另做一轮 Spike 后再开放 |

### 与 `docs/INTERFACES.md §8` 三条待回填项的对应

§8 由接口契约车道统一回填，这里给出可直接抄用的实测答复：

| §8 待回填项 | 实测答复 |
| :--- | :--- |
| `open --headless true` 对非交互全量更新 PCB 与 ERC/PCB 检查的完整支持情况 | **完整支持**。`--headless true` 会话可执行 `openDocument` / `importChanges` / `save` / `sch_Drc.check` / `pcb_Drc.checkDetailed` / `getRatlines`；本轮 8 个入库会话全程 headless，零可见窗口触发。注意工程树需 `dmt_Project.waitForReady()` 后再轮询 `getAllSchematicPagesInfo()`，否则刚 `open` 会拿到空页表 |
| 4 个原子 JS 脚本的精确内部 API 签名 | 见第 11 节（本文按 `lceda-pro doc api` 逐个核实） |
| 全量更新后旧引脚已有铜皮/走线的真实 DRC 表现及预期飞线的字段路径 | DRC 表现为 `Safe Spacing`（两种：原网络残线 vs **已脱网的旧脚焊盘**；被借网络残线 vs **新入网焊盘**）+ `No Connection`（新脚未布线、旧走线悬空），见第 6 节；飞线字段路径为 `getRatlines()` 的 `items[].net / .start{x,y} / .end{x,y} / .length / .startId / .endId` |

## 11. 实测 API 签名（`lceda-pro doc api` 核实）

```text
// 工程/文档
eda.dmt_Project.waitForReady()                                  -> boolean
eda.dmt_Project.getCurrentProjectInfo()                         -> {uuid, friendlyName, name, teamUuid, description}
eda.dmt_Schematic.getAllSchematicPagesInfo()                     -> Array<{uuid, name, parentSchematicUuid, titleBlockData}>
eda.dmt_Pcb.getAllPcbsInfo()                                    -> Array<{uuid, name, parentBoardName}>
eda.dmt_EditorControl.openDocument(documentUuid)                -> tabId | undefined
eda.dmt_EditorControl.waitForDocumentReady(tabId, timeoutMs)     -> boolean
eda.dmt_EditorControl.activateDocument(tabId)                    -> boolean
eda.sch_Document.waitForAllDocsConsistent({timeoutMs})           -> {ok, timeout, startTime, endTime}
eda.sch_Document.save()                                          -> boolean
eda.sch_SourceDocument.waitForPersistReady({projectId, timeoutMs})-> {ok, value:{waitedMs, pendingDocs}}

// 原理图读取
eda.sch_PrimitiveWire.getAll()                                   -> ISCH_PrimitiveWire[]
eda.sch_PrimitiveAttribute.getAll(parentPrimitiveId?)             -> ISCH_PrimitiveAttribute[]   // 不含网络标号
eda.sch_PrimitiveAttribute.get(primitiveId)                       -> ISCH_PrimitiveAttribute
eda.sch_SourcePrimitiveComponent.get({projectId, schematicName, pageName, primitiveId})
                                                                 -> {ok, value:{primitiveId, designator, pins[{pinId, pinNumber, pinName, x, y}]}}
eda.sch_Netlist.getNetlist(ESYS_NetlistType.PROTEL2)              -> string（Protel2 文本网表）
eda.sch_Drc.check(true, false, true)                              -> ISCH_DrcError[]

// 原理图写入
eda.sch_PrimitiveWire.get(id).setState_Line(line) + .done()       // 改导线（唯一可用路径）
eda.sch_SourcePrimitiveWire.add({…, line, net})                   -> {ok, value:{primitiveId, net}}
eda.sch_SourcePrimitiveWire.remove({…, primitiveId})              -> {ok} | {ok:false, error:{code:"NO_CONNECT_BLOCKED"|…}}
eda.sch_SourcePrimitiveWire.removePinWires({…, primitiveId, pinId})-> {ok, value:{pinId, removedWires}}
eda.sch_SourcePrimitiveAttribute.updateNetLabel({…, primitiveId, net, x, y, rotation})
                                                                 -> {ok, value:{primitiveId, net}}
eda.sch_SourcePrimitiveAttribute.addNetLabel({…, net, x, y, rotation?, mirror?})
                                                                 -> {ok, value:{primitiveId, net}}

// PCB
eda.pcb_Document.importChanges(uuid?, force=true)                 -> boolean（force 跳过弹窗并等待完成）
eda.pcb_Document.save()                                           -> boolean（返回值 ≠ 已落盘，须核哈希）
eda.pcb_Document.startCalculatingRatline() / getCalculatingRatlineStatus()
eda.pcb_Document.getRatlines({limit <= 1000, cursor?, net?})      -> {items: IPCB_Ratline[], total, hasMore}
eda.pcb_PrimitiveComponent.getAll() / .getAllPinsByPrimitiveId(id) -> 器件 / 焊盘（含 getState_Net）
eda.pcb_Net.setNetlist(ESYS_NetlistType, netlist)                 -> boolean（实测 no-op，勿用）
eda.pcb_Drc.checkDetailed({includeGroups:true})                   -> {state, totalCount, failedItems, violations[], groups[]}
eda.pcb_Drc.getDrcResult()                                        -> {state, totalCount, failedItems, violations[], checkedAt}
                                                                     // 只回放最近一次检查；未检查过时为 state:"notChecked"

// 文件级导出（T0.4，第 1.1 节）
eda.sch_ManufactureData.getNetlistFile(fileName?, netlistType?)    -> File | undefined
eda.pcb_ManufactureData.getNetlistFile(fileName?, netlistType?)    -> File | undefined
                                                                     // JLCEDA_PRO -> *.enet，PROTEL2 -> *.net（File.name）
eda.sys_FileSystem.saveFileToFileSystem(uri, fileData, fileName?)  -> boolean（uri 结尾带 / 视为目录；失败返回 false）
eda.sys_FileSystem.existsPathInFileSystem(uri)                     -> boolean
eda.sys_FileSystem.readFileFromFileSystem(uri)                     -> File | undefined（受客户端路径白名单限制）
eda.sys_FileSystem.saveFile(fileData, fileName?)                   -> 交互式保存对话框（CLI 不可用）
eda.sys_Environment.getEditorCurrentVersion()                      -> string（"4.1.126"；带 commit 后缀的 `4.1.126.e878aa07` 来自 `lceda-pro doctor` 的 `bridgeVersion`，两者不要混用）
```

统一返回包络：`{ok: true, value} | {ok: false, error: {code, message, cause}}`；
**外层 `ok: true` 只表示 JS 跑完**，业务判据必须在 JS 内 `throw`（对齐 `docs/INTERFACES.md §5.1.4`）。

## 12. 证据夹具

| 路径 | 内容 |
| :--- | :--- |
| [`tests/fixtures/phase0/555-baseline.sha256`](../tests/fixtures/phase0/555-baseline.sha256) | 参考样本 15 个文件的原件基线（哈希轨道 B，相对路径，`sha256sum -c` 可直接校验） |
| [`tests/fixtures/phase0/repin-full/`](../tests/fixtures/phase0/repin-full/) | 成功换脚一轮的 `SUMMARY.md` / `SUMMARY.json` / `calls.jsonl`（19 条 CLI 原始调用，含 4 次 `session list` 复核） |
| [`tests/fixtures/phase0/repin-full/netlist-export/`](../tests/fixtures/phase0/repin-full/netlist-export/) | T0.4 文件级导出证据：三个 `.enet` 导出原件 + `native-checks.json`（ERC/DRC 原生结果）+ 该轮 `SUMMARY.md` / `SUMMARY.json` / `calls.jsonl` |
| [`tests/fixtures/phase0/repin-inject/`](../tests/fixtures/phase0/repin-inject/) | 故障注入 + 原子回滚一轮的同套证据 |
| [`tests/fixtures/phase0/README.md`](../tests/fixtures/phase0/README.md) | 夹具阅读须知（脱敏约定、哈希轨道、哪些值可断言） |

## 13. 未覆盖 / 下一步

1. **布线闭环**：本次只验证「换脚 + 全量同步 + 校验」。旧走线清理与新连接布线未做（坑 2），是 Phase 3
   `remap` 完整闭环的一部分，需要单独的走线删除/布线能力与预期飞线分类器。
2. **`.eprj2` 与在线工程**未测（坑 7）。
3. **多页原理图跨页写回**、**器件/封装替换换脚**、**批量换脚**未测，属 V2 范围。
4. 参考样本是 555 灯板，**不是 ESP32-S3 样板**；`T0.5/T0.6` 要求的真实 ESP32-S3 样板换脚需在样板就位后
   用同一脚本复跑一次（`--sample-dir` 只解耦了「555 样本放在哪」，**不是换样本即可直接用**：入口文件
   `LiIon-555-Breathing-Light.eprj3`、`REPO_FILES`、`tests/fixtures/phase0/555-baseline.sha256`、`ENET_REFERENCE`
   与 `PLAN` 里的信号/引脚/导线几何都仍是 555 的值，换样板时要一并替换，或先把它们抽成独立配置文件）。
5. **真实 ESP32-S3 样板复跑已完成（2026-12-26，T0.5/T0.6/T3.2/T3.3）**：真实文件夹化 `.eprj3` 样板落位
   `examples/esp32s3-real/`，真机单信号换脚（`status_led` GPIO4→GPIO2）+ 全量更新 PCB + 重开 ERC/PCB 校验 +
   ESP-IDF v6.1 `idf.py build` 已通过；详见 [REAL_EDA_REPORT.md](./REAL_EDA_REPORT.md) 与
   [tests/fixtures/real_eda/](../tests/fixtures/real_eda/README.md)。本报告 §5–§9 的 555 结论仍是 Phase 0
   已实测事实与回归夹具（`scripts/phase0_repin_spike.py` 保留）。

## 附录 A · 新导线路径的碰撞校验

新导线必须既不压到任何别的引脚（会误连），也不落在既有导线的端点/线段上（会被吸附合并）。
上表几何是这样筛出来的（对 99 个引脚 + 48 条导线的全部线段逐段判定）：

```python
def on_seg(pt, a, b):
    (x, y), (x1, y1), (x2, y2) = pt, a, b
    if x1 == x2 == x:
        return min(y1, y2) < y < max(y1, y2)
    if y1 == y2 == y:
        return min(x1, x2) < x < max(x1, x2)
    return False

for a, b in zip(route, route[1:]):
    assert not [p for p in pins if on_seg(p, a, b)]          # 不压脚
    assert not [w for w in wire_points if on_seg(w, a, b)]   # 不压既有导线
```

候选路径 (695,960)→(695,910)→(495,910)→(495,875) 的结果：**引脚交点 0、导线交点 0**。
（对照：绕行 y=990 的另一条候选会与 `A12/B12` 附近的 GND 走线相交，被排除。）
