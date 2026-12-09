include ../../../dir_list.mk
include $(TOP)settings.mk

# axil_lb_bridge on llrf_core's register file: the core from its source list
# with the core-only register map (rtl/tests/llrf_core_lint, designs/rules.mk),
# then the bridge and the wrapper
CORE_DIR              = $(RTL_TESTS_DIR)/llrf_core_lint
COCOTB_TOPLEVEL       = test_axil_lb_bridge
COCOTB_TEST_MODULES   = test_axil_lb_bridge

COMPILE_ARGS    += -f $(CORE_DIR)/llrf_core.f
CUSTOM_COMPILE_DEPS += $(CORE_DIR)/llrf_core.f
VERILOG_SOURCES += $(LOCALBUS_DIR)/axil_lb_bridge.sv test_axil_lb_bridge.sv
CUSTOM_SIM_DEPS += $(CORE_DIR)/llrf_shell.json

export PARAM_CBUF_AW     := 6
export PARAM_SIG_BUF_AW  := 6
include $(RTL_TESTS_DIR)/cocotb_inc.mk

$(CORE_DIR)/llrf_core.f $(CORE_DIR)/llrf_shell.json: FORCE
	$(MAKE) -C $(dir $@) $(notdir $@)

.PHONY: FORCE
FORCE:
