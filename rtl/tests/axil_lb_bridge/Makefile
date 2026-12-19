include ../../dir_list.mk

# axil_lb_bridge on llrf_core's register file: the core from the manifest's
# source list with the core-only register map (the IP that
# rtl/ip_rules.mk builds, the bridge included), then the wrapper
include ../../ip_rules.mk
CORE_IP               = $(IP_BUILD)/ip_core_only
COCOTB_TOPLEVEL       = test_axil_lb_bridge
COCOTB_TEST_MODULES   = test_axil_lb_bridge

COMPILE_ARGS    += -F $(CORE_IP)/llrf_core_ip.f
CUSTOM_COMPILE_DEPS += $(CORE_IP)/llrf_core_ip.f
VERILOG_SOURCES += test_axil_lb_bridge.sv
CUSTOM_SIM_DEPS += $(CORE_IP)/gen/llrf_shell.json

export PARAM_CBUF_AW     := 6
export PARAM_SIG_BUF_AW  := 6
include $(RTL_TESTS_DIR)/cocotb_inc.mk

