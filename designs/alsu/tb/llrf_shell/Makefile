include ../../../../dir_list.mk
include $(TOP)settings.mk

DESIGN_DSP_DIR        = ../..
COCOTB_TOPLEVEL       = test_llrf_shell
COCOTB_TEST_MODULES   = test_llrf_shell

# the design's shell from its source list (designs/rules.mk: the include
# directory, the packages first, the SV sources, the Verilog library), then
# the wrapper; COMPILE_ARGS, as cocotb also passes EXTRA_ARGS to the simulation
COMPILE_ARGS    += -f $(DESIGN_DSP_DIR)/llrf_shell.f
CUSTOM_COMPILE_DEPS += $(DESIGN_DSP_DIR)/llrf_shell.f
VERILOG_SOURCES += test_llrf_shell.sv  # ALSU's design I/O
CUSTOM_SIM_DEPS += $(DESIGN_DSP_DIR)/llrf_shell.json

# module parameters
export PARAM_CBUF_AW     := 6
export PARAM_SIG_BUF_AW  := 6
# arc_inlk's test/reset pulse: 2**10 dsp_clk cycles in sim (2**27 in
# hardware); test_arc_inlk reads the width from the environment
export ARC_INLK_PULSE_CW := 10
COMPILE_ARGS    += -DARC_INLK_PULSE_CW=$(ARC_INLK_PULSE_CW)
include  $(PLATFORM_TESTS_DIR)/cocotb_inc.mk

$(DESIGN_DSP_DIR)/llrf_shell.f: FORCE
	$(MAKE) -C $(dir $@) $(notdir $@)

$(DESIGN_DSP_DIR)/llrf_shell.json: FORCE
	$(MAKE) -C $(dir $@) $(notdir $@)

# Sub-make targets depend on FORCE, so the owning directory's make always
# decides whether they are current (they used to be built only once).
.PHONY: FORCE
FORCE:

clean::
	rm -f $(DESIGN_DSP_DIR)/llrf_shell.f
	rm -f $(DESIGN_DSP_DIR)/llrf_shell.json