include ../../../dir_list.mk
include $(TOP)settings.mk

# axis_interpolator against uspas_llrf_core.model.axis.AxisInterpolator
DUT      = axis_interpolator
COCOTB_TOPLEVEL       = test_$(DUT)
COCOTB_TEST_MODULES   = test_$(DUT)

VERILOG_SOURCES += $(RTL_DSP_DIR)/$(DUT).sv test_$(DUT).sv

include ../cocotb_inc.mk
