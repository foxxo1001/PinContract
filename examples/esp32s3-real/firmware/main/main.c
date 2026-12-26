#include "board_pins.h"
#include "driver/gpio.h"

/*
 * PinContract 真实 ESP32-S3 样板固件骨架（ESP-IDF 工程）。
 * 真实项目在此使用 ESP-IDF 的 GPIO / I2C / UART 驱动；这里把 board_pins.h 的宏
 * 收进一张引脚表，既可被 ESP-IDF 的 idf.py build 编译，也能在无工具链的机器上
 * 走 gcc -fsyntax-only 语法门禁（桩头见 tests/fixtures/stub_include/driver/gpio.h）。
 */
static const gpio_num_t kBoardPins[] = {
    (gpio_num_t)PIN_STATUS_LED,
    (gpio_num_t)PIN_OLED_I2C_SDA,
    (gpio_num_t)PIN_OLED_I2C_SCL,
    (gpio_num_t)PIN_UART_TX,
    (gpio_num_t)PIN_UART_RX,
    (gpio_num_t)PIN_USER_BUTTON,
    (gpio_num_t)PIN_ADC_VBAT,
};

void app_main(void)
{
    for (unsigned i = 0; i < sizeof(kBoardPins) / sizeof(kBoardPins[0]); ++i) {
        (void)kBoardPins[i];
    }
}
