# esp32s3-demo —— PinContract 最小完整样板

ESP32-S3-WROOM-1-N16R8 单页逻辑样板：7 个已绑定信号、1 套可语法编译的 ESP-IDF 固件骨架、1 份健康基线 `pin_contract.yaml`。

## 目录

```text
examples/esp32s3-demo/
├── pin_contract.yaml                 # 上次确认同步基线（由 pincontract init 生成并补充 bus/role/constraints）
├── hardware/esp32s3-demo/
│   ├── esp32s3-demo.eprj3            # 工程入口（逻辑夹具，非 lceda-pro 保存的真实工程）
│   └── exports/esp32s3-demo-Schematic.enet  # 嘉立创EDA JSON 格式网表（7 信号的真实拓扑）
└── firmware/
    ├── CMakeLists.txt                # ESP-IDF 工程入口
    └── main/
        ├── CMakeLists.txt
        ├── board_pins.h              # 引脚宏（整数 / GPIO_NUM_x / 括号 三种风格）
        └── main.c                    # ESP-IDF app_main 骨架，可被 gcc -fsyntax-only 编译
```

## 信号映射

| 信号 ID | 固件宏 | MCU 引脚 | 网络 | 角色 / 总线 | 对端端点 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `status_led` | `PIN_STATUS_LED` | GPIO4 | `LED_STAT` | OUTPUT / GPIO | `R8.1` |
| `oled_i2c_sda` | `PIN_OLED_I2C_SDA` | GPIO8 | `I2C0_SDA` | SDA / I2C0 + 上拉 | `J3.4`, `R5.1` |
| `oled_i2c_scl` | `PIN_OLED_I2C_SCL` | GPIO9 | `I2C0_SCL` | SCL / I2C0 + 上拉 | `J3.3`, `R6.1` |
| `uart_tx` | `PIN_UART_TX` | GPIO17 | `UART1_TXD` | TX / UART1 | `J2.2` |
| `uart_rx` | `PIN_UART_RX` | GPIO18 | `UART1_RXD` | RX / UART1 | `J2.3` |
| `user_button` | `PIN_USER_BUTTON` | GPIO14 | `BTN_USER` | INPUT / GPIO | `SW1.1` |
| `adc_vbat` | `PIN_ADC_VBAT` | GPIO1 | `VBAT_SENSE` | ADC_IN / ADC（ADC1_CH0） | `R1.2`, `R2.1` |

`locked_pins = [GPIO0, GPIO19, GPIO20]`；`baseline.mcu.wifi_enabled = true`（Wi-Fi 可用时 ADC2 不可用，本样板 ADC 避开 ADC2）。

## 真实性边界（必须如实理解）

- **逻辑网表夹具**：`esp32s3-demo.eprj3` 是占位入口，`.enet` 是按嘉立创EDA JSON 导出格式手工构造的拓扑（与 `tests/fixtures/esp32s3_logic/` 同源），用于 `init` / `audit` / `guardrail` / `sync` 的确定性闭环。
- **真实 `.eprj3` 与真机 `lceda-pro` 闭环**（T0.5 / T0.6 / T3.3 真机 Case 3）仍需在装有 lceda-pro 的机器上补跑；本样板不冒充已完成真机验收。
- **固件**：`firmware/` 是可被 `gcc -fsyntax-only` 校验的 ESP-IDF 工程骨架，桩头在 `tests/fixtures/stub_include/driver/gpio.h`；真实 `idf.py build` 需本机安装 ESP-IDF。

## 快速验证（一律在副本上操作）

PowerShell / bash 通用（仓库根执行，`<copy>` 为复制出的工作副本）：

```bash
# 0) 复制样板到临时副本（写入测试绝不在 examples/ 原目录进行）
python -c "import shutil; shutil.copytree('examples/esp32s3-demo', 'tmp/demo')"

# 1) 健康基线审计：Exit 0、0 findings、零写入
cd tmp/demo && python -m pincontract audit --constraints-dir <repo>/configs/mcu

# 2) 固件语法校验
gcc -x c -std=c11 -fsyntax-only -I <repo>/tests/fixtures/stub_include -I firmware/main firmware/main/main.c

# 3) 一键分项验收（Case 0–5 + D4 故障注入，输出 eval/report.md）
cd <repo> && python scripts/run_eval.py
```
