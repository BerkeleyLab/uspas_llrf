include ../../../dir_list.mk
include $(TOP)settings.mk

# pi_scalar (dsp_core's PI controller) against uspas_llrf_core.model.dsp.PIController
DUT      = pi_scalar
COCOTB_TOPLEVEL       = test_$(DUT)
COCOTB_TEST_MODULES   = test_$(DUT)

VERILOG_SOURCES += $(RTL_DSP_DIR)/$(DUT).v test_$(DUT).sv

include ../cocotb_inc.mk
