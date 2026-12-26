#ifndef __BOARD_PINS_H__
#define __BOARD_PINS_H__

// PinContract demo board —— ESP32-S3-WROOM-1-N16R8
// 宏风格刻意混用（整数 / GPIO_NUM_x 枚举 / 带括号），用于验证最小侵入补丁保持原风格。

#define PIN_STATUS_LED      4               // GPIO4  -> R8 -> D1 (LED_STAT)
#define PIN_OLED_I2C_SDA    8               /* I2C0 SDA */
#define PIN_OLED_I2C_SCL    9               // I2C0 SCL
#define PIN_UART_TX         GPIO_NUM_17     // UART1 TX -> J2.2 (RXD)
#define PIN_UART_RX         18              // UART1 RX <- J2.3 (TXD)
#define PIN_USER_BUTTON     (14)            // BTN_USER，低有效
#define PIN_ADC_VBAT        1               // ADC1_CH0，VBAT/2 分压

#endif // __BOARD_PINS_H__
