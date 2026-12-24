# tests/fixtures/stub_include — 最小 ESP-IDF 桩头

仅用于无 ESP-IDF 工具链时的 `gcc -fsyntax-only` 语法门禁：

- `driver/gpio.h`：`gpio_num_t` 枚举桩（`GPIO_NUM_0`…`GPIO_NUM_48`），供 `examples/esp32s3-demo/firmware/main/main.c` 与 CI `header-compile` 门禁解析 `board_pins.h` 中的 `GPIO_NUM_x` 宏。

不参与真实 `idf.py build`；真实构建使用 ESP-IDF 自带头文件。
