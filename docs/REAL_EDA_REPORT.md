# REAL_EDA_REPORT.md — 真实 ESP32-S3 样板与真机 EDA 闭环实测报告

> **实测日期**：2026-12-26（本机 Windows 11）  
> **对应任务**：T0.5（真实 ESP32-S3 单页样板 + 可编译 ESP-IDF 固件）、T0.6 / T3.2 / T3.3（真机单信号换脚 + 全量更新 PCB + 重开校验 + 编译验证）  
> **证据夹具**：[tests/fixtures/real_eda/](../tests/fixtures/real_eda/README.md)

## 1. 环境与范围

| 项 | 实测值 |
| :--- | :--- |
| lceda-pro | `4.1.128.eafc08c8`（`doctor`：`connected:true`, `versionMatch:true`；运行模式 `HALF_OFFLINE`） |
| 调用方式 | `--headless true` 无头会话；结束用 `session close --destroy true` + `session list` 复核（无 alive 残留） |
| Python | 3.14.5（项目要求 >= 3.11） |
| 固件编译 | ESP-IDF **v6.1**（`IDF_PATH=<idf>`），`idf.py build`，target `esp32s3`；轻量模式 `gcc -fsyntax-only` + `tests/fixtures/stub_include/` |
| 硬件样板 | `examples/esp32s3-real/hardware/esp32s3-real/`（真实文件夹化 `.eprj3` + `.esch2` + `.epcb2`，非逻辑夹具） |

**范围边界**：单页原理图 + 未布线 PCB 的单信号换脚闭环；不含自动布线、多页跨页写回、器件/封装替换、`.eprj2`/在线工程（V2 范围）。

## 2. T0.5 真实样板（`examples/esp32s3-real/`）

### 2.1 创建方式

全部通过 lceda-pro 编辑器 API 无头完成（脚本 `scripts/build_real_esp32s3_sample.py` + `scripts/real_eda_js/`，不手写 `.esch2`/`.epcb2` 底层文件）：

1. `dmt_Project.createProject(..., EPRJ3)` 新建文件夹工程 → `openProject` 等待默认 `Board1/Schematic1/P1/PCB1` 自动生成；
2. `lib_Device.search` 搜真实库器件，`sch_SourcePrimitiveComponent.add` 放置 `U1`（ESP32-S3-WROOM-1-N16R8）与 10 个外设/无源器件（`R8/D1/R5/R6/R3/R1/R2/SW1/J2/J3`）；
3. 用 `sch_SourcePin.getGeometry` 读取实时引脚坐标，`sch_SourcePrimitiveWire.add` + `sch_SourcePrimitiveAttribute.addNetLabel` 建立 7 个健康信号网络与电源/地；
4. `sch_Document.save()` → `pcb_Document.importChanges(undefined, true)` → `pcb_Document.save()`；
5. 把工程目录复制入仓库后重开（`lceda-pro open --path ... --headless true`），由真实导出链路生成 `exports/esp32s3-real-Schematic.enet`（JLCEDA 格式，44,859 B）；
6. 由 `pincontract init` 从真实工程/真实网表/固件头生成基线，再补充 `bus`/`role`/`constraints`（与 `examples/esp32s3-demo` 同构的 7 信号健康基线）。

生成器自动附带的 `eprj3-intro.md`（库说明文档）已从样板移除并在生成脚本中同步剔除，避免把外部文档锚点带进仓库（`check_doc_links.py` 通过）。

### 2.2 信号与基线（`pin_contract.yaml`）

7 个信号：`status_led`(GPIO4/`LED_STAT`)、`oled_i2c_sda`(GPIO8/`I2C0_SDA`)、`oled_i2c_scl`(GPIO9/`I2C0_SCL`)、`uart_tx`(GPIO17/`UART1_TXD`)、`uart_rx`(GPIO18/`UART1_RXD`)、`user_button`(GPIO14/`BTN_USER`)、`adc_vbat`(GPIO1/`VBAT_SENSE`)；`locked_pins=[GPIO0,GPIO19,GPIO20]`；`profile=esp32_s3_n16r8`、`wifi_enabled=true`。

**健康基线审计**：在临时副本上 `python -m src audit --constraints-dir configs/mcu` → **Exit 0 / status ok / `aligned=7` / `p0_count=0` / `p1/p2=0` / `findings=[]` / `writes_performed=false`**（写入前后外部哈希无变化）。基线哈希与当前真实工程树/真实导出网表/固件头逐项自洽（`validate_contract` 通过）。

### 2.3 固件编译

- 轻量门禁：`gcc -x c -std=c11 -fsyntax-only` + `tests/fixtures/stub_include` 通过（`tests/examples` 与 `remap` 默认 `syntax_only` 均使用）。
- **真实 ESP-IDF 编译**：`examples/esp32s3-real/firmware/CMakeLists.txt` 固定 `set(IDF_TARGET esp32s3)`；用 ESP-IDF v6.1 在临时副本 `idf.py build` → **rc=0，`[1079/1079]`，生成 `esp32s3_real.bin`（169,856 B）与 ELF**（摘录见 `tests/fixtures/real_eda/firmware_idf_build.txt`；该次构建的 `board_pins.h` 为换脚补丁后的副本 `PIN_STATUS_LED=2`）。
- 本机环境备注（仅本机工具链布局，不影响仓库代码）：`IDF_TOOLS_PATH=D:\Espressif`、`IDF_PYTHON_ENV_PATH=D:\Espressif\tools\python\v6.1\venv`、`IDF_PYTHON_CHECK_CONSTRAINTS=0`，并在 pwsh 中清空 `MSYSTEM*` 后加载 `export.ps1`；操作步骤见 `docs/REAL_EDA_REPORT.md` 证据与 `eval/coldstart.md`。
- 同步更新 `examples/esp32s3-demo/firmware/CMakeLists.txt` 也补上 `set(IDF_TARGET esp32s3)`（此前未声明 target，`idf.py build` 默认会编成 esp32）。

### 2.4 格式校验（如实记录）

| 文件 | `lceda-pro format validate --file` 结果 |
| :--- | :--- |
| `sch/Schematic1/P1.esch2` | `ok:true`，warning 1（`COMPANION_MISSING`）+ info 1（`REF_UNVERIFIABLE`） |
| `pcb/PCB1.epcb2` | `ok:false`，5 条 `SCHEMA_REQUIRED`（`PREFERENCE.preferenceConfig` 与 4 个 `PRIMITIVE.display` 默认记录，编辑器自身写出，不阻塞打开/保存/重开）+ info 1 |
| `esp32s3-real.eprj3` | `UNSUPPORTED_FORMAT`（该命令只针对 `.esch2`/`.epcb2`/`.epan2` 源文件；文件夹工程入口由 `open --path` 验证） |

## 3. T0.6 / T3.2 / T3.3 真机换脚闭环

在 `examples/esp32s3-real/` 的临时副本上，通过生产 CLI 执行（完整命令与数据字段见 `tests/fixtures/real_eda/remap-real-run.json`）：

```bash
# 1) 预览（不写工程，只产出 Plan/plan_id；request 仅回显）
PYTHONPATH=<repo> python -m src remap --constraints-dir <repo>/configs/mcu \
  --signal status_led --target-pin auto --request "把 status_led 换到安全空闲脚"
# → Exit 0 / status dry_run / plan_id=005a6ee39b04a377 / from GPIO4 → to GPIO2（auto 选中空闲 GPIO2）

# 2) 用户显式确认后执行（生产桥接 src/tools/lceda/bridge.py + --headless）
LCEDA_PRO_BIN=<lceda-pro> PYTHONPATH=<repo> python -m src remap \
  --constraints-dir <repo>/configs/mcu \
  --apply --confirm --plan-id 005a6ee39b04a377 --headless --verify-mode syntax_only
# → Exit 0 / status applied / writes_performed=true / snapshot COMMITTED / baseline_updated=true
```

### 3.1 执行链路（`eda_execution.steps[]`，全部真实 `lceda-pro` 会话）

`lceda_version=4.1.128.eafc08c8`；步骤：`baseline_read` → `repin_schematic` → `pcb_import_changes_and_save` → `export_updated_netlist` → `reopen_and_read`。  
主路径：先读几何发现锚点（`discover.js`/`read_state.js`）→ 删除旧 `LED_STAT` 导线、按实时坐标重路由正交线并添加网络标号（`repin_simple.js`，`sch_SourcePrimitiveWire.add` + `addNetLabel`）→ `pcb_Document.importChanges(undefined, true)` + `save()`（`pcb_sync.js`）→ 导出更新后 `.enet`（`export_netlist.js`）→ 销毁会话后**重新打开**副本读回 ERC/DRC/飞线/走线（`read_state.js`）。每步 `ok:true` 且业务断言在 JS 内 `throw`；每个会话 `session close --destroy true` 后 `session list` 复核无 alive 残留。

### 3.2 D2b 六项硬判据（实测）

| 判据 | 实测结果 |
| :--- | :--- |
| ① 旧脚已脱网 | `netlist_verification.old_pin_disconnected = true`（`U1-4` 的 `LED_STAT` 端点在换后网表消失/脱网；后续 ERC 新增的 `CHECKFLOATPIN` 指向 `U1` 脚 `4`，为预期旧脚悬空） |
| ② 新脚已入网 | `new_pin_connected = true`（`U1-38` = GPIO2 在 `LED_STAT` 网络中；`diff_summary: LED_STAT: U1 pin 4(GPIO4) -> 38(GPIO2); endpoints ['R8-1'] unchanged=True`） |
| ③ 其余端点与无关走线不变 | `other_endpoints_unchanged = true`（`R8-1` 保持）；`unrelated_tracks_unchanged = true`（PCB 无走线基线，两侧逐项比对一致） |
| ④ 重开 ERC/PCB 无新增非预期错误 | `erc_check.passed=true`、`new_unexpected_errors=[]`（仅旧脚变悬空的 `CHECKFLOATPIN` 组原子被归为预期）；`pcb_check.passed=true`、`new_unexpected_drc=[]`（42→42 条 `No Connection`，仅旧脚焊盘 `U1-4` 换为新脚焊盘 `U1-38`，按 `primitiveId` 解回网络归为「新脚未布线」预期类） |
| ⑤ 预期飞线标记「待布线」 | `pcb_check.expected_unrouted_ratsnest = [{net: LED_STAT, from:(198.556,-550.408), to:(1258.981,-597.126), label: "待布线（Expected Unrouted）"}]`（重开后由 `pcb_Document.getRatlines` 实测读到，非凭 DRC 推断） |
| ⑥ 固件补丁 + 编译校验 + 基线对齐 | `fw_verification={patched:true, mode:"syntax_only", exit_code:0, passed:true}`；`board_pins.h` 仅改 `PIN_STATUS_LED 4→2` 一行（保留注释/混合风格，见 `applied_board_pins.diff`）；独立真编译：改后副本 `idf.py build`（ESP32-S3）rc=0；`snapshot.status=COMMITTED`、`baseline_updated=true`、`audit` 复跑 7/7 aligned/0 findings |

**原件与哈希**：写入只发生在临时副本；`examples/esp32s3-real/` 原件在运行前后逐字节不变（换脚前原始哈希与改后副本哈希见 `tests/fixtures/real_eda/remap-real-run.json` 的 `hashes_raw_bytes`）。快照目录 `.pincontract_snapshots/<id>/` 含写入前备份与 `eda-reopen-checks.json`（原始 ERC/DRC/飞线/重开校验明细）。

**开发期真机失败回滚**：本次调试中一次 `remap --apply` 因导出载荷校验误判返回 `Exit 6`，`snapshot.status=ROLLED_BACK`、`rollback_verified=true`、`mismatch_files=[]`、`session_destroyed_verified=true`，副本恢复到与改前逐字节一致（随后修复该校验并重跑成功）。这说明真机失败路径的自动回滚与逐文件哈希验签在真实 lceda-pro 写入后实际生效。

## 4. 结论文与未覆盖

- **T0.5 达标**：真实 ESP32-S3 单页 `.eprj3`（`lceda-pro 4.1.128` API 生成，可重开）+ ESP-IDF v6.1 可真实编译固件 + 健康基线（audit Exit 0/0 findings）。
- **T0.6 / T3.2 / T3.3（真机部分）达标**：生产桥接在真实工程副本上完成换脚 + 非交互全量更新 PCB + 重开 ERC/PCB 校验（无新增非预期错误）+ 预期飞线标为「待布线」+ 固件补丁/编译验证 + 基线推进；会话无残留。
- **未覆盖/边界**：换脚后 PCB 未重新布线（预期飞线与未布线 DRC 属中间态，布线属 V2）；无多页/批量/器件替换；真实失败注入的 5 类 D4 用例仍在离线 `tests/rollback` 覆盖（真机侧仅上述一次真实失败回滚记录）；`zcode` 宿主未安装、Codex 经本地网关联调等见 `eval/hosts.md`。
