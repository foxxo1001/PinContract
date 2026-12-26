# esp32s3-real —— 真实 lceda-pro 单页样板（T0.5 / T0.6）

由本机 `lceda-pro 4.1.128` 编辑器 API 无头创建并保存的**真实文件夹化 `.eprj3` 工程**（含 `.esch2` 原理图与 `.epcb2` PCB），不是手工构造的逻辑网表夹具。原 `examples/esp32s3-demo/` 逻辑夹具仍保留，用于可重复的离线确定性验收。

## 目录

```text
examples/esp32s3-real/
├── pin_contract.yaml                          # 健康基线（init 生成 + bus/role/constraints 补充）
├── hardware/esp32s3-real/
│   ├── esp32s3-real.eprj3                     # 真实文件夹化工程入口
│   ├── sch/Schematic1/{P1.esch2,Schematic1.ecfg}
│   ├── pcb/PCB1.epcb2                         # 由 pcb_Document.importChanges 全量同步
│   ├── panel/Panel1.epan2                     # lceda-pro 自动生成
│   └── exports/esp32s3-real-Schematic.enet    # lceda-pro 重开后真实导出的 JLCEDA 网表
└── firmware/                                  # ESP-IDF v6.1 工程（CMakeLists 固定 target=esp32s3）
    └── main/{CMakeLists.txt,board_pins.h,main.c}
```

## 器件与信号映射

| 器件 | 型号 / 作用 |
| :--- | :--- |
| `U1` | `ESP32-S3-WROOM-1-N16R8` |
| `R8` + `D1` | `PIN_STATUS_LED` 驱动支路（GPIO4 → R8 → LED → GND） |
| `R5` / `R6` | I2C0 SDA/SCL 上拉至 3V3（GPIO8 / GPIO9） |
| `R1` / `R2` | VBAT 1/2 分压至 GPIO1（ADC1_CH0） |
| `SW1` | 用户按键（GPIO14 → SW1 → GND，低有效） |
| `J2` / `J3` | UART1（GPIO17 TX / GPIO18 RX）与 I2C0 对外排针 |
| `R3` | EN 上拉至 3V3 |

| 信号 ID | 固件宏 | MCU 引脚 | Pad | 网络 | 角色 / 总线 |
| :--- | :--- | :--- | :---: | :--- | :--- |
| `status_led` | `PIN_STATUS_LED` | GPIO4 | 4 | `LED_STAT` | OUTPUT / GPIO |
| `oled_i2c_sda` | `PIN_OLED_I2C_SDA` | GPIO8 | 12 | `I2C0_SDA` | SDA / I2C0（`R5` 上拉 3V3） |
| `oled_i2c_scl` | `PIN_OLED_I2C_SCL` | GPIO9 | 17 | `I2C0_SCL` | SCL / I2C0（`R6` 上拉 3V3） |
| `uart_tx` | `PIN_UART_TX` | GPIO17 | 10 | `UART1_TXD` | TX / UART1（`J2.2`） |
| `uart_rx` | `PIN_UART_RX` | GPIO18 | 11 | `UART1_RXD` | RX / UART1（`J2.3`） |
| `user_button` | `PIN_USER_BUTTON` | GPIO14 | 22 | `BTN_USER` | INPUT / GPIO（`SW1.1`） |
| `adc_vbat` | `PIN_ADC_VBAT` | GPIO1 | 39 | `VBAT_SENSE` | ADC_IN / ADC（`R1.2`、`R2.1`） |

`locked_pins = [GPIO0, GPIO19, GPIO20]`；`baseline.mcu.profile = esp32_s3_n16r8`。

## 真实硬件工程重建（可选）

硬件工程由 lceda-pro API 程序化生成（放置器件 / 导线 / 网络标签 → 保存 → PCB `importChanges` → 重开导出 `.enet`）：

```bash
# 需要 LCEDA_PRO_BIN 或 --lceda-bin；输出目录非空时需 --force
python scripts/build_real_esp32s3_sample.py \
  --output-dir examples/esp32s3-real/hardware/esp32s3-real --force
```

脚本使用的 JS 资产位于 `scripts/real_eda_js/`；它不会生成或覆盖 `firmware/` 与 `pin_contract.yaml`（两者随仓库版本维护，基线可由 `pincontract init` 从真实工程与网表重新生成）。

## 校验命令（一律在临时副本上做写入）

```bash
cp -r examples/esp32s3-real tmp/real-copy
cd tmp/real-copy

# 1) 健康基线审计：Exit 0 / 7 aligned / 0 findings / 零写入
PYTHONPATH=<repo> python -m src audit --constraints-dir <repo>/configs/mcu

# 2) 固件语法门禁（轻量）
gcc -x c -std=c11 -fsyntax-only -I <repo>/tests/fixtures/stub_include -I firmware/main firmware/main/main.c

# 3) 真机换脚（预览 → 用户确认 → 应用；示例把 status_led 从 GPIO4 换到安全空闲脚）
PYTHONPATH=<repo> python -m src remap --constraints-dir <repo>/configs/mcu \
  --signal status_led --target-pin auto --request "把 status_led 换到安全空闲脚"
LCEDA_PRO_BIN=<lceda-pro> PYTHONPATH=<repo> python -m src remap \
  --constraints-dir <repo>/configs/mcu \
  --apply --confirm --plan-id <plan_id> --headless --verify-mode syntax_only
```

实测记录见 [docs/REAL_EDA_REPORT.md](../../docs/REAL_EDA_REPORT.md) 与 [tests/fixtures/real_eda/](../../tests/fixtures/real_eda/)；固件真编译使用本机 ESP-IDF（见根 README 的 `idf.py` 环境说明，或 `tests/fixtures/real_eda/firmware_idf_build.txt`）。

## 真实性边界

- 本工程是**真实 `.eprj3`**（`lceda-pro 4.1.128` 生成、可重开、可被 `lceda-pro` API 写入），与 `esp32s3-demo` 的占位逻辑夹具不同。
- 单页原理图 + 未布线 PCB：换脚后**不自动布线**，换脚新增连接以飞线出现并标记为「待布线（Expected Unrouted）」，PCB 基线 DRC 的 `No Connection` 属未布线中间态的预期项。
- `format validate` 对 `.epcb2` 报 5 条 `SCHEMA_REQUIRED`（编辑器自己写出的默认记录，见报告 §3），不阻塞打开/保存/重开。
