#ifndef _SETTINGS_H_
#define _SETTINGS_H_
/* ----------------------------- */
/*  Global settings file */
/* ----------------------------- */

// Base addresses of Peripherals
#define BASE_GPIO              0x01000000
#define BASE_UART0             0x02000000    // Debug UART
#define BASE_LOCALBUS          0x03000000    // Localbus Bridge
#define BASE_XADC              0x04000000
#define BASE_ZEST              0x05000000    // zest if
#define BASE_I2C               BASE_GPIO

#define IRQ_UART0_RX            0x03

#define F_CLK                  125000000     // [Hz]

#define BOOTLOADER_DELAY    (F_CLK/1000)     // How long to wait in the bootloader

#ifndef BOOTLOADER_BAUDRATE
#define BOOTLOADER_BAUDRATE 115200
#endif

#define I2C_DELAY_US            3            //~half a clock period [us]

// GPIO PIN assignments (must match system.sv)
#define GPIO_PIN_I2C_SDA             0
#define GPIO_PIN_I2C_SCL             1
#define GPIO_PIN_PCA9548_RST         2
// The chassis I/O (trigger pins, up converter enables) is fixed per design in
// designs/<design>/marble/design_mid.vh, not set by firmware.

// LOCALBUS register address:
//   marble_zest_top.json:
#define LB_GIT_REV_ID         0x0

#ifndef USPAS_LLRF_FSET
#define USPAS_LLRF_FSET       "USPAS"
#endif

#define DEBUG_PRINT 0
#define debug_printf(...) \
        do { if (DEBUG_PRINT) printf(__VA_ARGS__); } while (0)

#define ARRAY_SIZE(arr) ((sizeof arr) / (sizeof arr[0]))

// Per-design overrides: designs/<design>/marble/soc/settings_design.h
#include "settings_design.h"

#endif
