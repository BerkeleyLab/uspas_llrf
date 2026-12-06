include $(PICORV_DIR)/rules.mk
include $(TOP)settings.mk
APP_COMMON_DIR = $(SOC_COMMON_DIR)
SOC_DESIGN_DIR = $(DESIGNS_DIR)/$(DESIGN)/marble/soc
INC_DIR       += -I$(BOARD_SUPPORT_DIR)/marble_soc/firmware -I$(BOARD_SUPPORT_DIR)/zest_soc/firmware
VIVADO_BASE    = $(dir $(shell which vivado))..

vpath %.c $(APP_COMMON_DIR)
vpath system.sv $(APP_COMMON_DIR)

.PHONY: all
.DEFAULT_GOAL := all

%_tb: %_tb.v
	$(VERILOG_TB)

SRC_V  = $(LOCALBUS_DIR)/localbus_pkg.sv picorv32.v system.sv uart_rx.v uart_tx.v mpack.v munpack.v pico_pack.v
SRC_V += memory_pack.v # memory2_pack.v
SRC_V += stream_fifo.v shortfifo.v fifo.v uart_fifo_pack.v uart_stream.v
SRC_V += sfr_pack.v gpio_pack.v gpioz_pack.v spi_engine.v \
		 uart_pack.v wfm_pack.v awg_pack.v xilinx7/xadc_pack.v
SRC_V += lb_bridge.v lb_merge.v lb_reading.v
SRC_V += $(DSP_DIR)/flag_xdomain.v $(DSP_DIR)/freq_gcount.v $(DSP_DIR)/freq_count.v $(DSP_DIR)/dpram.v
SRC_V += $(DSP_DIR)/data_xdomain.v $(DSP_DIR)/reg_tech_cdc.v
SRC_V += $(DSP_DIR)/phaset.v $(DSP_DIR)/phase_diff.v

SRCS   =  system.c print.c i2c_soft.c timer.c console.c evr_gt_wrapper.c design_hooks.c
SRCS  +=  printf.c iserdes.c
SRCS  +=  settings.h
# By name and vpath, so their objects are built in the build directory: they
# include settings.h, which includes designs/<design>/marble/soc/settings_design.h, so each
# design needs its own (an object next to the source would be shared)
SRCS  +=  marble.c zest.c
vpath %.c $(BOARD_SUPPORT_DIR)/marble_soc/firmware $(BOARD_SUPPORT_DIR)/zest_soc/firmware
SRCS  +=  init_zest.c
SRCS  +=  init_marble.c
OBJS  =  $(subst .c,.o,$(filter %.c, $(SRCS))) startup_irq.o

#size of the blockRam [bytes]
BLOCK_RAM_SIZE ?= 32768
SYNTH_OPT += -DBLOCK_RAM_SIZE=$(BLOCK_RAM_SIZE)
CFLAGS += -DGIT_VERSION=\"$(GIT_VERSION)\" -I$(APP_COMMON_DIR) -I$(SOC_DESIGN_DIR)
CFLAGS += -DBOOTLOADER_BAUDRATE=$(BOOTLOADER_BAUDRATE)
CFLAGS += -ffunction-sections
CFLAGS += -nostartfiles
CFLAGS += -DNONSTD_PRINTF
CFLAGS += -DUSPAS_LLRF_FSET=\"$(FSET)\"

CLEAN += init_zest.o init_marble.o
# files a design's design.mk generates (designs/alsu/marble/soc: Modbus map), cleaned for any
# DESIGN because sim/, top_sim/ and synth/ are shared between designs
CLEAN += modbus_registers.h modbus_bus_handlers.c

# Per-design firmware settings, included after the base lists so that
# designs/<design>/marble/soc/design.mk can extend SRC_V, SRCS and CFLAGS and set
# BLOCK_RAM_SIZE or SOC_INIT_DIR (board init files, default designs/<design>/marble/soc/).
SOC_INIT_DIR = $(SOC_DESIGN_DIR)
include $(SOC_DESIGN_DIR)/design.mk
vpath %.c $(SOC_INIT_DIR)

include $(APP_COMMON_DIR)/llrf/rules.mk
