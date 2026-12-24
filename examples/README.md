# examples/ — 最小可运行软硬样板

> **当前状态**：`examples/esp32s3-demo/` 已落位——ESP32-S3 单页逻辑网表样板 + 可语法编译的 ESP-IDF 固件骨架 + 健康基线 `pin_contract.yaml`。

## 内容

- `examples/esp32s3-demo/`：
  - `hardware/`：ESP32-S3 单页逻辑网表夹具（`.eprj3` 入口占位 + `.enet` 拓扑）。
  - `firmware/`：ESP-IDF 工程骨架（`main/board_pins.h` + `main/main.c` + `CMakeLists.txt`）。
  - `pin_contract.yaml`：7 信号健康基线（`audit` Exit 0、0 findings）。
- **红线**：所有演示、Spike 与自动化写入测试均须在临时副本中运行，严禁直接破坏本目录原始样板文件；本目录不收纳 V2 范围的 STM32 或多页写回工程。
- **真实性边界**：`.eprj3`/`.enet` 是逻辑夹具，真实 `.eprj3` 工程（T0.5）与真机 `lceda-pro` 闭环（T0.6 / T3.3）仍待补跑。详见 [esp32s3-demo/README.md](./esp32s3-demo/README.md)。
- **复现**：仓库根运行 `python scripts/run_eval.py`（Case 0–5 + 故障注入，见 [docs/TEST_PLAN.md](../docs/TEST_PLAN.md)）。
