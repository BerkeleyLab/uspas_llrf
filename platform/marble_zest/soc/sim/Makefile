include ../../../../dir_list.mk
include $(BUILD_DIR)/top_rules.mk
include $(SOC_COMMON_DIR)/common.mk

TARGET = system

# max. baudrate is F_CLK / 8
BOOTLOADER_BAUDRATE = 10416666
CFLAGS += -DSIMULATION
SRC_V  += $(VIVADO_BASE)/data/verilog/src/glbl.v
SRC_V  += $(COMMON_V) $(PICORV_DIR)/project/kc705/sim/i2c_model.v
SRC_V  += $(VIVADO_BASE)/data/verilog/src/unisims/XADC.v
SRC_V  += system_tb.v
OBJS   +=  0x000.lds

all: $(TARGET).vcd

$(TARGET).vcd: $(TARGET)32.hex
$(TARGET).elf: $(OBJS)
# SystemVerilog (system.sv, localbus_pkg.sv), and its own recipe so that the
# sources come in SRC_V's order: iverilog needs localbus_pkg.sv before the
# files that use it (the %_tb pattern rule puts system_tb.v first)
VFLAGS += -g2012
$(TARGET)_tb: $(SRC_V)
	$(VERILOG_TB)

include $(BUILD_DIR)/bottom_rules.mk
