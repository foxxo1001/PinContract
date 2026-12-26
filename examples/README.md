# examples/ — 最小可运行软硬样板

> **当前状态**：
> - `examples/esp32s3-demo/`：ESP32-S3 单页**逻辑网表夹具** + 可语法编译的 ESP-IDF 固件骨架 + 健康基线 `pin_contract.yaml`，用于可重复的离线验收（`scripts/run_eval.py`）。
> - `examples/esp32s3-real/`：由本机 `lceda-pro 4.1.128` API 生成的**真实 `.eprj3` 文件夹化工程** + ESP-IDF 固件 + 健康基线，已跑通真机换脚/重开校验/编译（T0.5 / T0.6 / T3.3）。

## 内容

- `examples/esp32s3-demo/`（离线逻辑样板）：
  - `hardware/`：ESP32-S3 单页逻辑网表夹具（`.eprj3` 入口占位 + `.enet` 拓扑）。
  - `firmware/`：ESP-IDF 工程骨架（`main/board_pins.h` + `main/main.c` + `CMakeLists.txt`，`IDF_TARGET=esp32s3`）。
  - `pin_contract.yaml`：7 信号健康基线（`audit` Exit 0、0 findings）。
- `examples/esp32s3-real/`（真机样板，T0.5）：
  - `hardware/esp32s3-real/`：真实 `.eprj3` + `.esch2` + `.epcb2` + `exports/*.enet`（由 lceda-pro 导出）。
  - `firmware/`：ESP-IDF v6.1 可真实 `idf.py build` 的工程（`IDF_TARGET=esp32s3`）。
  - `pin_contract.yaml`：与真实网表/固件一致的健康基线（`audit` Exit 0、7/7 aligned、0 findings）。
- **红线**：所有演示、Spike 与自动化写入测试均须在临时副本中运行，严禁直接破坏本目录原始样板文件；本目录不收纳 V2 范围的 STM32 或多页写回工程。
- **复现**：仓库根运行 `python scripts/run_eval.py`（Case 0–5 + 故障注入，见 [docs/TEST_PLAN.md](../docs/TEST_PLAN.md)）；真机换脚证据与复现命令见 [examples/esp32s3-real/README.md](./esp32s3-real/README.md)、[docs/REAL_EDA_REPORT.md](../docs/REAL_EDA_REPORT.md) 与 [tests/fixtures/real_eda/](../tests/fixtures/real_eda/README.md)。
