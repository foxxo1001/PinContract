# PHASE0_SPIKE_REPORT — 单信号真实换脚（Day 1 · 对应 Story 0）

> **状态**：已完成，实测通过（headless 全链路，零可见窗口）。
> **日期**：2026-12-07　**执行环境**：本机 `JLCEDA Pro 4.1.126.e878aa07` + `lceda-pro` CLI
> **参考样本**：`LiIon-555-Breathing-Light/`（仓库外只读样本：USB-C 5V / 1S 锂电 / TLC555 呼吸灯 / 电源路径）
> **可复现脚本**：[`scripts/phase0_repin_spike.py`](../scripts/phase0_repin_spike.py) + [`scripts/phase0_spikes/`](../scripts/phase0_spikes/)
> **证据夹具**：[`tests/fixtures/phase0/`](../tests/fixtures/phase0/)（含原始 CLI 调用日志与 SUMMARY）

## 0. 结论摘要

- **这条路在本机跑得通**：改网络标号 → 非交互全量更新 PCB → 关会话重开读回校验 → 原子回滚，全部经 `lceda-pro` CLI 在 **headless** 下完成；18 个会话全程 `headless=true`，**没有弹出过任何可见窗口**。
- **`AGENTS.md §4.1.4` 五条硬验收判据逐条满足**（见第 5 节），其中「其余端点与无关走线保持一致」是 102 个焊盘里**只有 2 个**发生变化。
- **`pcb_Net.setNetlist` 不是设计同步入口**：它返回 `true` 却零改动。真正的入口是 `pcb_Document.importChanges(undefined, true)` + `pcb_Document.save()`。
- **换脚不是一次属性写入**：受本 EDA 数据结构与合并行为限制，必须「摘脚 → 改导线 → 改网络标号 → 修对端」四步（第 3、10 节）。
- **`importChanges` 只同步焊盘网络归属，不删旧走线、不重新布线**，因此换脚后 DRC 必然新增，必须由上层明确「预期/非预期」分类（第 6 节）。

## 1. 环境与范围

| 项 | 值 |
| :--- | :--- |
| EDA | `JLCEDA Pro 4.1.126.e878aa07`（`lceda-pro doctor` → `connected: true`、`versionMatch: true`） |
| 工程格式 | `.eprj3` **文件夹**工程（`format: "folder"`，与编辑器双向同步） |
| 打开方式 | `lceda-pro open --path <copy.eprj3> --headless true` |
| 写作用域 | 仅工程**副本**；参考样本全程只读，前后哈希一致 |
| 未覆盖 | `.eprj2` 工程、在线工程（第 14 节） |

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

焊盘网络实际变化（**102 个焊盘里只有 2 个**）：

```text
R4-2: CHG_LED_A -> ""          (旧脚脱网)
U1-5: PROG      -> CHG_LED_A   (新脚入网)
```

## 5. 重开校验（`AGENTS.md §4.1.4` 五条硬判据）

**流程**：`session close --destroy true` → `session list` 复核会话已消失 → 重新 `open --headless` →
`export_netlist` + 原生 ERC/DRC + 焊盘网络 + 飞线全量重读。等价于 `docs/INTERFACES.md §5.2` 的「重开验收硬流程」。

| # | 判据（原文） | 结果 | 证据 |
| :-: | :--- | :--- | :--- |
| 1 | 旧脚已脱网 | **PASS** | `R4-2` 焊盘网络 `CHG_LED_A` → ``（空）；ERC 新增 `CHECKFLOATPIN` 且明确指向 `R4` 的 `2` 号脚 |
| 2 | 新脚已入网 | **PASS** | `U1-5` 焊盘网络 `PROG` → `CHG_LED_A`；原理图网表 `CHG_LED_A = {D2-1, U1-5}` |
| 3 | 其余端点与无关走线保持一致 | **PASS** | 除上述两个脚外 **0 个焊盘**网络变化；`D2-1` 仍 `CHG_LED_A`、`R3-1` 仍 `PROG`；PCB 网络数 21 → 21 |
| 4 | 重开复跑原生 ERC/PCB 检查无**新增非预期**错误 | **PASS（有新增，但逐条归因为预期）** | DRC 0 → 5、ERC 1 → 3，全部为「换脚后尚未重新布线」的直接后果，逐条见第 6 节；无一条来自工具链自身 |
| 5 | 预期飞线标记为「待布线（Expected Unrouted）」 | **PASS** | 飞线 0 → 1：`net=CHG_LED_A`，(482.28,584.79)→(541.5,338.6)，长 253.21；起点是新 `U1-5` 焊盘，终点是旧 `CHG_LED_A` 铜皮端点 |

> 判据 4 的口径提醒：换脚**完成**与换脚**布线完成**是两件事。本次只做换脚与全量同步，不做布线，
> 因此 DRC 一定新增；上层校验器必须把「预期未布线」与「非预期错误」分开统计，否则会永远判失败。

## 6. DRC / ERC 明细（重开后）

DRC 0 → 5（`state: failed`）：

| 规则 | 错误类型 | 对象 1 | 对象 2 | 位置 |
| :--- | :--- | :--- | :--- | :--- |
| `copperThickness1oz` | `Safe Spacing` | `d8a725ac66abdc54`（走线） | `5aa164f67bec9af6e7`（SMD 焊盘） | (541.5, 338.6) |
| `copperThickness1oz` | `Safe Spacing` | `0268bc597f21852c`（走线） | `96a26fc27b9952abe8`（SMD 焊盘 = `U1-5`） | (482.30, 584.8) |
| `copperThickness1oz` | `Safe Spacing` | `12e4acb73f2bad67`（走线） | `96a26fc27b9952abe8`（SMD 焊盘 = `U1-5`） | (481, 586.6) |
| `Common` | `No Connection` | `96a26fc27b9952abe8`（SMD 焊盘 = `U1-5`） | — | (482.28, 584.79) |
| `Common` | `No Connection` | `d8a725ac66abdc54`（走线） | — | (585.25, 338.6) |

归因：前 3 条是旧 `CHG_LED_A` 走线（仍连着 `D2-1` 一侧铜皮）与新入网的 `U1-5` 焊盘之间的间距冲突；
后 2 条分别是「新脚还没布线」和「旧走线到 `R4-2` 的那一段悬空」——**全部是换脚未重布的必然结果**。

ERC 1 → 3（均为 `warn`）：

| 规则 | 对象 | 归因 |
| :--- | :--- | :--- |
| `SHOWDANDLING` | `$1N244` | 第 4 步补的 `R3-1` stub 悬空端（预期） |
| `CHECKFLOATPIN` | `R4` 脚 `2` | 旧脚脱网（判据 1 的直接证据） |
| `ATTRMATCHCODE` | `Q1($1I8)` | **改动前就存在**，非本次引入 |

## 7. 文件哈希（改前 / 改后 / 回滚后）

| 文件 | 改前 | 改后 | 回滚后 |
| :--- | :--- | :--- | :--- |
| `LiIon-555-Breathing-Light.eprj3` | `fc28328c671eb5b6…` | `21c6c3d7d6879c68…` | `fc28328c671eb5b6…` ✔ |
| `pcb/PCB2.epcb2` | `79078318e4892a6b…` | `fbe91b5ab0c67263…` | `79078318e4892a6b…` ✔ |
| `sch/Schematic1/P1.esch2` | `1d6672ea7481f6a9…` | `f0fc3371d6672786…` | `1d6672ea7481f6a9…` ✔ |
| `sch/Schematic1/Schematic1.ecfg` | `f7e9fe90f9ca42e5…` | 未变 | `f7e9fe90f9ca42e5…` ✔ |

**稳定性说明（重要）**：`改后` 哈希**不能跨轮次断言**——编辑器写入会打 ticket/时间戳，同一换脚两次运行
三个文件的写后哈希都不同。**可断言的稳定量是「改前」与「回滚后」**，两者逐字节等于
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
- 回滚顺序对齐 `docs/INTERFACES.md §5.4`：先 `session close --destroy true` 并用 `session list` 复核会话消失，
  再覆盖文件——否则编辑器会把内存脏状态反写覆盖快照（坑 5 相邻风险）。

## 9. 参考样本零改动

| 时点 | 结果 |
| :--- | :--- |
| 开工前 | 15/15 文件哈希 == 基线 → **PRISTINE** |
| 收工后 | 15/15 文件哈希 == 基线 → **PRISTINE**，`changed files: none` |

全部写操作只落在副本 `tmp/555-spike/…`；`LiIon-555-Breathing-Light/` 与 `docs/` 未被脚本触碰；
未安装任何额外依赖。

## 10. 七条实测坑（Phase 0 结论固化）

> 这七条是上层 `remap` 实现必须吸收的前提，请勿再踩第二次。

| # | 坑 | 实测现象 | 正确做法 |
| :-: | :--- | :--- | :--- |
| **坑 1** | `pcb_Net.setNetlist` 是静默 no-op | 两次不同入参（原理图 Protel2 网表 / PCB 自己的网表改名）都返回 `true`，`PCB2.epcb2` 哈希与焊盘网络零变化 | 用 `pcb_Document.importChanges(undefined, true)` + `pcb_Document.save()`，并以**文件哈希**验落盘 |
| **坑 2** | 全量更新只同步「网络归属」，不清理不布线 | `importChanges` 后旧网络残走线仍在、新连接无铜皮；DRC 0→5 | 换脚闭环必须把「预期未布线」单独分类；要么补布线，要么明确不承诺布线 |
| **坑 3** | `NO_CONNECT` 脚无法被聚合 | 把信号换到被标 `NO_CONNECT` 的脚（本工程 `U2-3`、`SW1-1`）时 `sch_SourcePrimitiveWire.remove` 返回 `NO_CONNECT_BLOCKED`（"本次连接涉及标记为 NO_CONNECT 的网络，无法聚合"） | 换脚前先检查目标脚是否 `NO_CONNECT`（`ISCH_PrimitivePin.getState_NoConnected`），并把拒绝原因显式回报用户 |
| **坑 4** | 加脚必须先摘脚，否则**静默并网** | 直接画线到已有导线的引脚，EDA 把两条导线**合并成一条**（`PROG` 线段被追加进 `CHG_LED_A`，两网络合一） | 顺序固定：`removePinWires(目标脚)` → 改/建导线。绝不先连后改 |
| **坑 5** | 网络标号是导线的**子属性**，会级联删除 | `removePinWires` / 删导线后，挂在它下面的 `NET` 属性一起消失，信号名丢失 | 标号必须显式重建（`addNetLabel`）或改挂到新导线上；同时注意落盘 `key` 是 `NET` 而 API 读出来是 `"Name"`，`sch_PrimitiveAttribute.getAll()` **不含**网络标号，要用 `getAll(<导线id>)` 或 `get(<标号id>)` 才读得到 |
| **坑 6** | `sch_PrimitiveWire.modify` 不可用 | 扁平数组抛 `EXECUTION_ERROR: modify failed!`；嵌套数组返回对象但**不落盘**（`get()` 仍是旧 line） | 改导线只能 `get() → setState_Line() → done()`（async 图元约定）；`sch_SourcePrimitiveWire` 侧根本没有 `modify` |
| **坑 7** | 网页/在线工程未验证 | `.eprj3` 文件夹工程的双向同步与 `save()` 语义已实测；`.eprj2` 与在线工程走上传链路，失败只体现为服务端未变化 | 首版只承诺 `.eprj3` 文件夹工程；`.eprj2`/在线工程须另做一轮 Spike 后再开放 |

### 与 `docs/INTERFACES.md §8` 三条待回填项的对应

§8 由接口契约车道统一回填，这里给出可直接抄用的实测答复：

| §8 待回填项 | 实测答复 |
| :--- | :--- |
| `open --headless true` 对非交互全量更新 PCB 与 ERC/PCB 检查的完整支持情况 | **完整支持**。`--headless true` 会话可执行 `openDocument` / `importChanges` / `save` / `sch_Drc.check` / `pcb_Drc.checkDetailed` / `getRatlines`；18 个会话全程 headless，零可见窗口触发。注意工程树需 `dmt_Project.waitForReady()` 后再轮询 `getAllSchematicPagesInfo()`，否则刚 `open` 会拿到空页表 |
| 4 个原子 JS 脚本的精确内部 API 签名 | 见第 12 节（本文按 `lceda-pro doc api` 逐个核实） |
| 全量更新后旧引脚已有铜皮/走线的真实 DRC 表现及预期飞线的字段路径 | DRC 表现为 `Safe Spacing`（旧走线 vs 新入网焊盘）+ `No Connection`（新脚未布线、旧走线悬空），见第 6 节；飞线字段路径为 `getRatlines()` 的 `items[].net / .start{x,y} / .end{x,y} / .length / .startId / .endId` |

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
```

统一返回包络：`{ok: true, value} | {ok: false, error: {code, message, cause}}`；
**外层 `ok: true` 只表示 JS 跑完**，业务判据必须在 JS 内 `throw`（对齐 `docs/INTERFACES.md §5.1.4`）。

## 12. 证据夹具

| 路径 | 内容 |
| :--- | :--- |
| [`tests/fixtures/phase0/555-baseline.sha256`](../tests/fixtures/phase0/555-baseline.sha256) | 参考样本 15 个文件的原件基线（哈希轨道 B，相对路径，`sha256sum -c` 可直接校验） |
| [`tests/fixtures/phase0/repin-full/`](../tests/fixtures/phase0/repin-full/) | 成功换脚一轮的 `SUMMARY.md` / `SUMMARY.json` / `calls.jsonl`（15 条 CLI 原始调用） |
| [`tests/fixtures/phase0/repin-inject/`](../tests/fixtures/phase0/repin-inject/) | 故障注入 + 原子回滚一轮的同套证据 |
| [`tests/fixtures/phase0/README.md`](../tests/fixtures/phase0/README.md) | 夹具阅读须知（脱敏约定、哈希轨道、哪些值可断言） |

## 13. 未覆盖 / 下一步

1. **布线闭环**：本次只验证「换脚 + 全量同步 + 校验」。旧走线清理与新连接布线未做（坑 2），是 Phase 3
   `remap` 完整闭环的一部分，需要单独的走线删除/布线能力与预期飞线分类器。
2. **`.eprj2` 与在线工程**未测（坑 7）。
3. **多页原理图跨页写回**、**器件/封装替换换脚**、**批量换脚**未测，属 V2 范围。
4. 参考样本是 555 灯板，**不是 ESP32-S3 样板**；`T0.5/T0.6` 要求的真实 ESP32-S3 样板换脚需在样板就位后
   用同一脚本复跑一次（脚本已把 `--sample-dir` 参数化，换样本无需改代码）。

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
