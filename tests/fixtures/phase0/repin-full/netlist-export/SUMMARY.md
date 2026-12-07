# Phase 0 T0.4 file-level export — PASS

- what: 在只读参考样本的临时副本上，headless 导出 `.enet` 网表文件与原生检查 JSON
- run dir: `<repo>\tmp\runs\20261207T071154Z-repin-export-netlist`
- export dir: `<repo>\tmp\runs\20261207T071154Z-repin-export-netlist\exports`
- fixture out: `<repo>\tests\fixtures\phase0\repin-full\netlist-export`
- lceda-pro: `4.1.126.e878aa07` (connected=True, versionMatch=True)

## 导出的文件

| 文件 | API 名称 | API size | 磁盘字节 | sha256 | wrote | exists | ok |
|---|---|---|---|---|---|---|---|
| `sch-JLCEDA.enet` | `Schematic.enet` | 107502 | 107502 | `759458f642657abe` | `True` | `True` | **True** |
| `sch-PROTEL2.enet` | `Schematic.net` | 41976 | 41976 | `b9d5fb2ec6c2e284` | `True` | `True` | **True** |
| `pcb-JLCEDA.enet` | `PCB.enet` | 77572 | 77572 | `ea4947f8df62de79` | `True` | `True` | **True** |

## 文件级导出的内容校验

- `sch-PROTEL2.enet` 与内存 `sch_Netlist.getNetlist(PROTEL2)` **逐字符相等 = True** (37338 chars / in-memory 37338)

- `sch-JLCEDA.enet` vs 样本自带交付物 `<sample>\exports\555-Schematic.enet`: 2731/2732 行逐字符相同、1 行不同，**仅 projectId 不同 = True**
- `pcb-JLCEDA.enet` vs 样本自带交付物 `<sample>\exports\555-PCB.enet`: 2435/2436 行逐字符相同、1 行不同，**仅 projectId 不同 = True**
- `sch-PROTEL2.enet` 的文件 SHA-256 与换脚夹具记录的基线网表 `b9d5fb2ec6c2e284` **完全相同 = True** → 文件级导出的就是同一个基线设计

## Negative control（证明写入 API 不是静默 no-op）

- 写入不存在的目录 `<repo>/tmp/runs/20261207T071154Z-repin-export-netlist/exports/does-not-exist/` → `saveFileToFileSystem` 返回 `False` / 抛错 `None`，`existsPathInFileSystem` 返回 `False` → **True**

## 原生检查 JSON

- `native-checks.json` sha256 `8b995d1724da2515`；ERC 条数 1，DRC `passed` （0 条）

- `warn` / `ATTRMATCHCODE`: `Q1($1I8)`

## 零写入与零改动

- 临时副本导出前即基线：**True**
- 临时副本导出后仍为基线：**True** `{"changed": [], "missing": [], "added": []}`
- 参考样本开工前 PRISTINE：**True**
- 参考样本收工后 PRISTINE：**True** `[]`
