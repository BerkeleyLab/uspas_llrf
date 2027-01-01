#include <stddef.h>
#include <stdint.h>
#include "settings.h"
#include "irqs.h"
#include "printf.h"
#include "uart.h"
#include "i2c_soft.h"
#include "gpio.h"
#include "timer.h"
#include "system.h"
#include "localbus.h"
#include "marble.h"
#include "zest.h"
#include "marble_regs_addr.h"
#include "xadc.h"
#include "llrf.h"
#include "evr_gt_wrapper.h"
#include "string.h"
#include "design_hooks.h"
#ifdef SIMULATION
#include "llrf_regs_addr.h"
#endif

extern marble_init_t marble_init_data;
extern zest_init_t zest_init_data;
extern init_llrf_data_t llrf_init_data;
extern marble_dev_t marble;
extern zest_status_t zest;

void _putchar(char c){
    UART_PUTC( BASE_UART0, c );
}

volatile char last_char=0;
uint32_t *irq(uint32_t *regs, uint32_t irqs)
{
    design_irq(irqs);

    if (irqs & (1 << IRQ_UART0_RX)) {
        // Ctrl + T = reset
        last_char = UART_GETC(BASE_UART0);
        if (last_char == 0x14) {
            _picorv32_irq_reset();
        }
    }
    return regs;
}

// Run the command of the last key, if there is one. last_char is cleared only
// then, and before the command: a key whose interrupt comes at any other time
// stays for the next call.
static void poll_console(void) {
    char key = last_char;
    if (key) {
        last_char = 0;
        console(key);
    }
}

void memcpy_lb_dma(uint32_t base, unsigned char *buffer, size_t len) {
    for (size_t ix=0; ix<len; ix++) {
        write_lb_reg(base + ix, *buffer++);
    }
}

#ifdef DESIGN_FAST_MAIN_LOOP
// Milliseconds since reset, from the CPU cycle counter
static uint32_t uptime_ms(void) {
    uint64_t cs = _picorv32_rd_cycle_64();
    return cs / (F_CLK / 1000);
}
#endif

// bsp_info_buf, read by uspas_llrf/app/bsp.py (MarbleDevInfo) and the EPICS
// IOCs at fixed offsets: marble_dev_t without its last member xadc, then
// zest_status_t, then xadc. Append new data after xadc; do not move these.
#define BSP_INFO_ZEST  offsetof(marble_dev_t, xadc)
#define BSP_INFO_XADC  (BSP_INFO_ZEST + sizeof(zest_status_t))
_Static_assert(BSP_INFO_ZEST == 336, "bsp_info_buf: the zest status moved");
_Static_assert(BSP_INFO_XADC == 400, "bsp_info_buf: the XADC data moved");

static void update_bsp_status(void) {
    if (marble_init_data.enable_poll_status) {
        get_marble_info(&marble);
        memcpy_lb_dma(BSP_INFO_BUF, (unsigned char *)&marble, BSP_INFO_ZEST);
        memcpy_lb_dma(BSP_INFO_BUF + BSP_INFO_XADC, (unsigned char *)&marble.xadc, sizeof(marble.xadc));
    }
    if (zest_init_data.enable_poll_status) {
        get_zest_status(&zest);
        memcpy_lb_dma(BSP_INFO_BUF + BSP_INFO_ZEST, (unsigned char *)&zest, sizeof(zest));
    }
}

void init(void) {
    UART_INIT( BASE_UART0, BOOTLOADER_BAUDRATE );       // Debug print (USB serial)
    _picorv32_irq_enable(1 << IRQ_UART0_RX);
    // GPIO pin config
    SET_GPIO1( BASE_GPIO, GPIO_OE_REG, GPIO_PIN_PCA9548_RST, 1 );
    i2c_init( GPIO_PIN_I2C_SDA, GPIO_PIN_I2C_SCL );
    // reset PCA9548
    SET_GPIO1( BASE_GPIO, GPIO_OUT_REG, GPIO_PIN_PCA9548_RST, 0 );
    SET_GPIO1( BASE_GPIO, GPIO_OUT_REG, GPIO_PIN_PCA9548_RST, 1 );
    // The trigger pins and up converter enables are fixed per design in
    // designs/<design>/marble/design_mid.vh (designs/README.md, Chassis I/O).
}

int main(void) {
    bool pass=true;
    // restart the boot log (marble_bsp.sv), so it keeps what this program
    // prints and not the bootloader's output
    write_lb_reg(RESTART_BOOT_LOG, 1);
    write_lb_reg(RESTART_BOOT_LOG, 0);
    init();
#ifdef SIMULATION
#ifdef XSIM_DBG  // top_sim
    pass = init_zest_dbg(BASE_ZEST);
#else        // system_tb.v, faster
    uint32_t xadc_data;
    int temp;

    SET_SFR1(BASE_XADC + XADC_BASE2_SFR, 0, SFR_BIT_XADC_RESET, 1);
    xadc_data = GET_REG(BASE_XADC + (XADC_CHAN_TEMP<<2));
    temp = (xadc_data>>4) * 503.975 / 4096 - 273.15;
    printf("Simulating read XADC...:\n");
    printf("Temp reg: %#lx, %d degC\n", xadc_data, temp);
    pass &= xadc_data == 0x9772;

    printf("Simulating LLRF init...:\n");
    pass &= init_llrf(&llrf_init_data);
#endif  // #ifdef XSIM_DBG
    printf(pass ? "PASS\n":"FAIL\n");
    // topsim (platform/marble_zest/top_rules.mk) reads it over LEEP
    set_llrf_bist_pass(pass);
#ifdef TOPSIM
    // the console, which topsim_test.py uses over LEEP
    while(1) {
        poll_console();
    }
#endif
#else   // #ifdef SIMULATION
    printf(" _   _ ____  ____   _    ____    _     _     ____  _____ \n");
    printf("| | | / ___||  _ \\ / \\  / ___|  | |   | |   |  _ \\|  ___|\n");
    printf("| | | \\___ \\| |_) / _ \\ \\___ \\  | |   | |   | |_) | |_   \n");
    printf("| |_| |___) |  __/ ___ \\ ___) | | |___| |___|  _ <|  _|  \n");
    printf(" \\___/|____/|_| /_/   \\_\\____/  |_____|_____|_| \\_\\_|    \n");

    debug_printf("=== VERBOSE MODE ===\n");
    printf("FSET: %s\n", USPAS_LLRF_FSET);
    printf("GIT_REV_ID: %x\n", (uint32_t)read_lb_reg(LB_GIT_REV_ID));

    pass &= init_marble(&marble_init_data);
    // the Marble status (about 3 kB of the boot log) only in verbose mode:
    // the console's 'm' command prints it, and get_bsp_info() reads it
    if (DEBUG_PRINT) print_marble_status();
    printf("==== Marble Init       ==== : %s.\n", pass?"PASS":"FAIL");
    pass &= init_zest(BASE_ZEST, &zest_init_data);
    printf("==== ZEST Init         ==== : %s.\n", pass?"PASS":"FAIL");
    pass &= init_llrf(&llrf_init_data);
    printf("==== LLRF Init         ==== : %s.\n", pass?"PASS":"FAIL");
    if (marble_init_data.enable_evr_gt) {
        pass &= init_evr_gt();
        printf("==== EVR Init          ==== : %s.\n", pass?"PASS":"FAIL");
    }
    design_init();

    set_llrf_soft_drive_enable(pass);
    set_llrf_bist_pass(pass);

#ifdef DESIGN_FAST_MAIN_LOOP
    // No fixed delay, so design_poll() runs as often as possible (ALSU Modbus)
    uint32_t time_ms = 0, new_time_ms = 0;
#else
    unsigned cnt=0;
#endif
    while(1) {
        poll_console();
        design_poll();

#ifdef DESIGN_FAST_MAIN_LOOP
        new_time_ms = uptime_ms();
        if ((new_time_ms - time_ms) >= 1000) {  // update rate 1 Hz
            update_bsp_status();
            time_ms = new_time_ms;
        }
#else
        // 20 Hz cycle time
        DELAY_US(50000);
        cnt++;
        if (cnt % 20 == 0) {    // update rate 1 Hz
            update_bsp_status();
        }
#endif
    }

#endif   // #ifdef SIMULATION
    return 0;
}
