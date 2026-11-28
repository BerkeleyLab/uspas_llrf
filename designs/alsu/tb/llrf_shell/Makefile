include ../../../../dir_list.mk
include $(TOP)settings.mk

DESIGN_DSP_DIR        = ../..
COCOTB_TOPLEVEL       = test_llrf_shell
COCOTB_TEST_MODULES   = test_llrf_shell

# the packages the wrapper takes its types from (sv2v leaves none in the expansion)
VERILOG_SOURCES += $(LOCALBUS_DIR)/localbus_pkg.sv $(APP_DSP_DIR)/llrf_shell_pkg.sv $(DESIGN_DSP_DIR)/design_pkg.sv
VERILOG_SOURCES += $(DESIGN_DSP_DIR)/llrf_shell_expand.v
VERILOG_SOURCES += test_llrf_shell.sv  # ALSU's design I/O
CUSTOM_SIM_DEPS += $(DESIGN_DSP_DIR)/llrf_shell.json

# module parameters
export PARAM_CBUF_AW     := 6
export PARAM_SIG_BUF_AW  := 6
# arc_inlk 0.5 s pulse = 1000 dsp_clk cycles in sim
export PARAM_F_DSP_HZ    := 2000
include  $(APP_DSP_DIR)/tests/cocotb_inc.mk

$(DESIGN_DSP_DIR)/llrf_shell_expand.v: FORCE
	$(MAKE) -C $(dir $@) $(notdir $@)

$(DESIGN_DSP_DIR)/llrf_shell.json: FORCE
	$(MAKE) -C $(dir $@) $(notdir $@)

# Sub-make targets depend on FORCE, so the owning directory's make always
# decides whether they are current (they used to be built only once).
.PHONY: FORCE
FORCE:

clean::
	rm -f $(DESIGN_DSP_DIR)/llrf_shell_expand.v
	rm -f $(DESIGN_DSP_DIR)/llrf_shell.json