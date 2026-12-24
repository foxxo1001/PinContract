# esp32s3-demo 硬件目录（逻辑网表夹具）

- `esp32s3-demo.eprj3`：工程入口占位文件（`docType` / `editorVersion`），供 `pin_contract.yaml` 的 `baseline.eprj3_path` 指向。
- `exports/esp32s3-demo-Schematic.enet`：嘉立创EDA JSON 导出格式的 7 信号网表（U1 ESP32-S3-WROOM-1-N16R8 + LED/I2C/UART/按键/ADC 外设）。

**边界**：此目录不是 lceda-pro 保存的真实 `.eprj3` 工程；真实 ESP32-S3 单页工程（T0.5）与真机 Case 3 闭环（T3.3 / T0.6）仍待补跑。所有写入类验证请在副本上进行（`AGENTS.md §4.1.2`）。
