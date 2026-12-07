# tests/fixtures/phase0/ — Phase 0 换脚 Spike 实测证据夹具

> **只读夹具**：本目录全部内容为 2026-12-07 在 `JLCEDA Pro 4.1.126.e878aa07` + `lceda-pro` CLI
> 上真实跑出来的证据快照，供下游 `tests/remap/`、`tests/rollback/` 与回归对比使用。
> **严禁在测试中就地修改**：任何写入型用例必须先复制到临时目录再执行（对齐 `tests/README.md`
> 与 `AGENTS.md §4.1.2`）。

报告正文： [`docs/PHASE0_SPIKE_REPORT.md`](../../../docs/PHASE0_SPIKE_REPORT.md)
运行脚本： [`scripts/phase0_repin_spike.py`](../../../scripts/phase0_repin_spike.py)

## 1. `555-baseline.sha256` — 只读参考样本的原件基线

覆盖仓库外只读参考样本 `LiIon-555-Breathing-Light/`（USB-C 5V / 1S 锂电 / TLC555 呼吸灯）全部
15 个文件，格式为 GNU `sha256sum` 可校验格式（`<sha256> *<rel_posix_path>`）。

**哈希轨道**：本文件是 **轨道 B · 原始字节完整性哈希**（`docs/INTERFACES.md §3.2`），即磁盘原始字节
直接取 SHA-256，**未做任何 CRLF→LF 归一化**。不得当作轨道 A（语义基线哈希）使用。

**直接从 `tmp/original-before.sha256` 转换而来**，只做了一个不改变任何哈希值的变换：
把写死的本机样本根目录前缀替换为相对路径，并去掉采集时残留的行首 `\` 转义字符。
转换后可校验性反而是**增强**的——原文件因绝对路径只能在采集机上校验：

```bash
# 在只读参考样本根目录下执行，期望 15 行全部 OK
cd <path/to>/LiIon-555-Breathing-Light
sha256sum -c <repo>/tests/fixtures/phase0/555-baseline.sha256
```

## 2. `repin-full/` — 一次成功换脚的完整证据

对应运行 `python scripts/phase0_repin_spike.py --mode full`（`tmp/runs/20261207T062515Z-repin-full/`）。

| 文件 | 内容 |
| :--- | :--- |
| `SUMMARY.md` | 人读结论：四条 PCB 行为判断、前后哈希、回滚、DRC 明细 |
| `SUMMARY.json` | 机读全量：stages、判据布尔值、焊盘网络映射、飞线、哈希 |
| `calls.jsonl` | 逐条 CLI 调用原始记录（命令 argv、返回码、原始 stdout/stderr、耗时），15 条 |

关键事实：`CHG_LED_A` 由 `R4-2` 换到 `U1-5`；`R4-2` 脱网、`U1-5` 入网、其余焊盘 0 变化、
`CHG_LED_A` 出现 1 条 253.21 单位待布线飞线；DRC 0→5（全部为换脚未重布的预期后果）。

## 3. `repin-inject/` — 故障注入后 100% 原子回滚的证据

对应运行 `python scripts/phase0_repin_spike.py --mode full --inject-failure`
（`tmp/runs/20261207T062656Z-repin-full-inject/`）：在原理图写入完成、PCB 更新之前主动抛异常，
验证 D4 维度的原子回滚。

关键事实：恢复后 4 个工程文件哈希与 `555-baseline.sha256` 逐文件相等（`changed/missing/added` 全空），
重开工程读回的网表与焊盘网络与基线完全一致，参考样本仍为 15/15 PRISTINE。

## 4. `repin-full/netlist-export/` — T0.4 文件级导出证据（`.enet` + 原生检查 JSON）

对应运行 `python scripts/phase0_repin_spike.py --mode export-netlist \
--fixture-out tests/fixtures/phase0/repin-full/netlist-export`
（`tmp/runs/20261207T071154Z-repin-export-netlist/`）。

| 文件 | 内容 |
| :--- | :--- |
| `sch-JLCEDA.enet` | 原理图网表 · 嘉立创 EDA 专业版格式（107502 B，sha256 `759458f642657abe…`） |
| `sch-PROTEL2.enet` | 原理图网表 · Protel2 文本格式（41976 B，sha256 `b9d5fb2ec6c2e284…`） |
| `pcb-JLCEDA.enet` | PCB 网表 · 嘉立创 EDA 专业版格式（77572 B，sha256 `ea4947f8df62de79…`） |
| `native-checks.json` | 原生检查结果转录：`sch_Drc.check` / `pcb_Drc.getDrcResult()` / `pcb_Drc.checkDetailed` |
| `SUMMARY.md` / `SUMMARY.json` | 该轮人读结论与机读全量（导出文件哈希、交叉校验、反向对照、零改动断言） |
| `calls.jsonl` | 该轮 CLI 原始调用记录（doctor / open / invoke / session close） |

关键事实：三个文件均由 `sch_ManufactureData.getNetlistFile` / `pcb_ManufactureData.getNetlistFile`
经 `sys_FileSystem.saveFileToFileSystem` 实际落盘（`File.size` 与磁盘字节逐一相等，非静默 no-op）；
`sch-PROTEL2.enet` 的哈希与 `repin-full/SUMMARY.json` 记录的**基线网表哈希完全一致**，
两份 JLCEDA 格式导出与样本自带交付物 `exports/555-Schematic.enet` / `exports/555-PCB.enet`
逐行对比**只有 `projectId` 一行不同**（该字段由工程路径派生）；参考样本与临时副本前后均 15/15 PRISTINE。

## 5. 阅读须知（避免下游误用）

1. **日志中的路径已脱敏**：`<repo>` = 仓库根、`<sample>` = 只读参考样本根、`<lceda-pro>` = CLI 可执行文件、
   `<home>` = 采集机用户目录。脱敏只替换路径前缀，不影响任何哈希、坐标、网络名与返回码。
2. **`after` 哈希不是跨轮次稳定值**：编辑器写入时会打 ticket/时间戳，同一个换脚两次运行得到的
   `*.eprj3` / `*.epcb2` / `*.esch2` 写后哈希每次都不同（夹具里那一组只是本轮的值）。
   **可跨轮次断言的是 `before` 与 `rollback`**，两者逐字节等于 `555-baseline.sha256`；
   下游若要做「写后哈希」断言，只能断言「与 before 不同」，不能断言等于某个常量。
3. **本夹具不含工程本体**：样本 `.eprj3` 目录不在仓库内（`AGENTS.md §2` 明确其只作只读参考保留）。
   需要重跑时用 `--sample-dir` 指向本机样本路径。
4. **`netlist-export/` 的 `.enet` 有“哪一行可断言”的区别**：`sch-PROTEL2.enet` 是纯文本网表、不含路径派生字段，
   其 SHA-256 可跨运行跨路径断言（本次为 `b9d5fb2ec6c2e284…`，与 `repin-full/SUMMARY.json` 的
   `baselineNetlistSha256` 相同）；`sch-JLCEDA.enet` / `pcb-JLCEDA.enet` 头部带 `projectId`（由工程所在
   路径派生），**只能断言“除该行外逐行相同”**，不能断言整文件哈希跨路径相等。
   `native-checks.json` 的 `pcbDrcResult.checkedAt` 是每次检查的时间戳，所以**它的哈希逐轮不同**，
   只能断言结构与口径（`state` / `totalCount` / `schematicERC` 条目），不能断言哈希常量。
5. **落盘可信度**：`saveFileToFileSystem` 的 `true` 不是落盘证据，夹具里的可靠性来自三件事——
   `File.size` 与磁盘字节逐一相等、`existsPathInFileSystem` 为真、以及**反向对照**（写入不存在目录返回 `false`）。
   重跑时若只想复现导出、不写夹具目录，去掉 `--fixture-out` 即可。
