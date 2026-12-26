#ifndef __BOARD_PINS_H__
#define __BOARD_PINS_H__

// PinContract 真实 ESP32-S3 单页样板 —— ESP32-S3-WROOM-1-N16R8
// 引脚分配与真实工程 examples/esp32s3-real/hardware/esp32s3-real/ 的网表一致。
// 宏风格刻意混用（整数 / GPIO_NUM_x 枚举 / 带括号），用于验证最小侵入补丁保持原风格。

#define PIN_STATUS_LED      4               // GPIO4  -> R8 (1k) -> D1 (LED_STAT)
#define PIN_OLED_I2C_SDA    8               /* I2C0 SDA -> J3.4, R5 上拉 3V3 */
#define PIN_OLED_I2C_SCL    9               // I2C0 SCL -> J3.3, R6 上拉 3V3
#define PIN_UART_TX         GPIO_NUM_17     // UART1 TX -> J2.2
#define PIN_UART_RX         18              // UART1 RX <- J2.3
#define PIN_USER_BUTTON     (14)            // BTN_USER -> SW1 -> GND，低有效
#define PIN_ADC_VBAT        1               // ADC1_CH0，VBAT -> R1 -> GPIO1 -> R2 -> GND

#endif // __BOARD_PINS_H__
