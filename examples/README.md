# examples/ — 最小可运行软硬样板目录（占位骨架）

> **当前状态**：TODO（骨架占位，待 Phase 1 落入首版 ESP32-S3 单页 `.eprj3` + 可编译 ESP-IDF 固件样板）。

## 规划内容与边界

- `examples/esp32s3-demo/`：
  - `hardware/`：单页 ESP32-S3 `.eprj3` 样板（含健康基线与 Case 1 埋雷验证配置）。
  - `firmware/`：可编译 ESP-IDF 固件（`main/board_pins.h` + `CMakeLists.txt`）。
  - `pin_contract.yaml`：对应上次确认同步基线。
- **红线**：所有演示、Spike 与自动化写入测试均须在临时副本中运行，严禁直接破坏本目录原始样板文件；本目录不收纳 V2 范围的 STM32 或多页写回工程。
