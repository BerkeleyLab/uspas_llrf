include ../../../../dir_list.mk
include $(TOP)settings.mk

DUT      = triggers
COCOTB_TOPLEVEL       = test_$(DUT)
COCOTB_TEST_MODULES   = test_$(DUT)

include $(PLATFORM_TESTS_DIR)/core_cfg.mk
VERILOG_SOURCES += $(LOCALBUS_DIR)/localbus_pkg.sv $(CORE_CFG_PKG) $(RTL_CORE_DIR)/llrf_core_pkg.sv $(RTL_CORE_DIR)/llrf_shell_pkg.sv
VERILOG_SOURCES += $(DESIGNS_DIR)/lemp/$(DUT).sv test_$(DUT).sv

include $(PLATFORM_TESTS_DIR)/cocotb_inc.mk
