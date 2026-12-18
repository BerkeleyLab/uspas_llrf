# Common build rules and variables for LLRF DSP and Design modules
MODULE     = llrf_shell
GEN_DIR    = _gen
REGMAP_PY  = $(USPAS_LLRF_CORE_DIR)/regmap.py
DESIGN_PY ?= $(wildcard design.py)
# the design shell (SystemVerilog): shared blocks, generated register file.
# The default is the base shell, platform/marble_zest/llrf_shell.sv; a design
# with its own shell (lemp) sets SHELL_SRC = llrf_shell.sv before including
# this file. The core's sources (RTL_*_DIR, LOCALBUS_DIR) and the register-map
# generator (USPAS_LLRF_CORE_DIR) come from the installed core (dir_list.mk)
SHELL_SRC ?= $(PLATFORM_DIR)/llrf_shell.sv

.PHONY: all
all: $(MODULE).f $(MODULE).json

RTL_DSP_SRC += slow_bridge_shell.v sig_buf.v pulse_gen.v pi_scalar.v ph_acc_general.v
RTL_DSP_SRC += noniq_ddc.v interp_xdomain.v interpolator.v
RTL_DSP_SRC += dsp_core.v dds.v ddc.v dac_duc.v cic_timing.v
DSP_SRC     += timestamp.v serialize.v serializer_multichannel.v reg_tech_cdc.v reg_delay.v
DSP_SRC     += minmax.v fwashout.v freq_gcount.v freq_count.v flag_xdomain.v fiq_interp.v
DSP_SRC     += fchan_subset.v dpram.v double_inte_smp.v doublediff.v demand_gpt.v data_xdomain.v
DSP_SRC     += cpxmul_fullspeed.v circle_buf.v circle_buf_serial.v cic_wave_recorder.v cic_multichannel.v ccfilt.v
EVR_SRC     += tinyEVR.v todReceiver.v timing_core.v evr_ts_cdc.v evrSROC.v
LIB_SRC  = $(addprefix $(RTL_DSP_DIR)/, $(RTL_DSP_SRC))
LIB_SRC += $(addprefix $(DSP_DIR)/, $(DSP_SRC))
LIB_SRC += $(addprefix $(SERIAL_IO_DIR)/EVG_EVR/, $(EVR_SRC))
LIB_SRC += $(BEDROCK_DIR)/cordic/cstageg.v $(BEDROCK_DIR)/cordic/addsubg.v
LIB_SRC += $(BEDROCK_DIR)/localbus/jit_rad_gateway.v
LIB_SRC += cordicg_b22.v
# design-specific sources (designs/<d>/Makefile, before this file)
LIB_SRC += $(DESIGN_LIB_SRC)

VFLAGS_DEP += -I$(GEN_DIR)
VFLAGS += -g2012

cordicg_b22.v:
	$(PYTHON) $(CORDIC_DIR)/cordicgx.py 22 $@

# rw registers, status words and readback mux, and the whole JSON
# (uspas_llrf_core/regmap.py, extended by design.py)
# the design's I/O types (design_in_t, design_out_t): the base shell's, or the
# design's own with its shell (lemp sets DESIGN_PKG = design_pkg.sv)
DESIGN_PKG ?= $(PLATFORM_DIR)/design_pkg.sv
SV_SRC  = $(LOCALBUS_DIR)/localbus_pkg.sv $(GEN_DIR)/llrf_core_cfg_pkg.sv $(RTL_CORE_DIR)/llrf_core_pkg.sv $(RTL_CORE_DIR)/llrf_shell_pkg.sv $(DESIGN_PKG) $(GEN_DIR)/llrf_shell_regmap_pkg.sv
SV_SRC += $(addprefix $(RTL_CORE_DIR)/, monitor_inlk.sv arc_inlk.sv loop_ctrl.sv)
SV_SRC += $(addprefix $(LOCALBUS_DIR)/, lb_xdomain.sv lb_rd_mux.sv)
SV_SRC += $(addprefix $(RTL_FRONTEND_DIR)/, rx_chain.sv tx_chain.sv)
SV_SRC += $(addprefix $(RTL_CORE_DIR)/, cic_waves.sv diag.sv loops.sv)
SV_SRC += $(DESIGN_SV_SRC) $(GEN_DIR)/llrf_shell_regs.sv $(RTL_CORE_DIR)/llrf_core.sv $(SHELL_SRC)

GEN_SRC = $(addprefix $(GEN_DIR)/, llrf_core_cfg_pkg.sv $(MODULE)_regmap_pkg.sv $(MODULE)_regs.sv $(MODULE).json)
$(GEN_SRC) &: $(REGMAP_PY) $(USPAS_LLRF_CORE_DIR)/regdecl.py $(DESIGN_PY)
	$(PYTHON) $(REGMAP_PY) $(addprefix -d ,$(DESIGN_PY)) -o $(GEN_DIR)

$(MODULE).json: $(GEN_DIR)/$(MODULE).json
	cp $< $@

# where the installed core is (dir_list.mk), kept in a stamp that changes
# only when the core's directories do: the source lists below name its files,
# so another installation (a wheel instead of the editable checkout) rebuilds
# them even where its files are older than the lists
CORE_STAMP = $(GEN_DIR)/core_dirs
ifneq ($(USPAS_LLRF_CORE_RTL),)
core_dirs := $(USPAS_LLRF_CORE_RTL) $(USPAS_LLRF_CORE_PKG)
$(shell mkdir -p $(GEN_DIR) && echo '$(core_dirs)' | cmp -s - $(CORE_STAMP) || echo '$(core_dirs)' > $(CORE_STAMP))
endif

# source list: the include directory, then the SV sources and the Verilog
# library, one absolute path per line (Verilator -f and iverilog -c read it).
# The top level merges it (platform/marble_zest/top_rules.mk), the shell testbenches
# compile it (designs/<d>/tb/llrf_shell) and the CDC check converts it
# (platform/marble_zest/tests/llrf_shell_cdc)
$(MODULE).f: $(SV_SRC) $(LIB_SRC) $(CORE_STAMP)
	printf '%s\n' +incdir+$(abspath $(GEN_DIR)) $(abspath $(filter-out $(CORE_STAMP),$^)) > $@

# llrf_core alone: its SV sources without the shell, the Zest chains or the
# design's I/O types (rtl/tests/llrf_core_lint lints it with the core-only
# map; the AXI4-Lite bridge test, rtl/tests/axil_lb_bridge, compiles its list)
CORE_SRC = $(filter-out $(SHELL_SRC) $(DESIGN_PKG) %/rx_chain.sv %/tx_chain.sv, $(SV_SRC))
llrf_core.f: $(CORE_SRC) $(LIB_SRC) $(CORE_STAMP)
	printf '%s\n' +incdir+$(abspath $(GEN_DIR)) $(abspath $(filter-out $(CORE_STAMP),$^)) > $@

# lint of the SystemVerilog sources with Verilator: any warning fails, width
# warnings included (the cocotb TBs build with -Wno-width, which only the
# Verilog library needs; its warnings are waived in lint_waivers.vlt).
# TIMESCALEMOD: the SV files have no `timescale, some library files do.
# PINCONNECTEMPTY: an unused output is connected as .name(); PINMISSING
# still catches a port left out of the list. LINT_TOP and LINT_SRC: the top
# and its SV sources (rtl/tests/llrf_core_lint: llrf_core).
LINT_VERILATOR ?= verilator  # not $(VERILATOR): bedrock sets it to -Wall -Wno-fatal
LINT_TOP ?= $(MODULE)
LINT_SRC ?= $(SV_SRC)
.PHONY: lint
lint: $(LINT_SRC) $(LIB_SRC)
	$(LINT_VERILATOR) --lint-only -Wno-TIMESCALEMOD -Wno-PINCONNECTEMPTY --top-module $(LINT_TOP) $(VFLAGS_DEP) \
		$(RTL_CORE_DIR)/lint_waivers.vlt $(LINT_SRC) $(addprefix -v ,$(abspath $(LIB_SRC)))

# boot-time register values: the design directory sets the FSET and the
# register map, whatever DESIGN is in the environment
THIS_DESIGN := $(notdir $(CURDIR))
INIT_REGS_DEP = $(wildcard $(USPAS_LLRF_CORE_DIR)/*.py $(USPAS_LLRF_CORE_DIR)/model/*.py) $(USPAS_LLRF_CORE_DIR)/settings.json $(DESIGN_PY)
$(MODULE)_init_regs.json: $(INIT_REGS_DEP)
	$(PYTHON) -m uspas_llrf_core.model.llrf_shell -c $(FSET_$(THIS_DESIGN)) -d $(CURDIR) --write-init-reg $@

# the CDC check of the shell: platform/marble_zest/tests/llrf_shell_cdc (DESIGN=<d>)

CLEAN += $(MODULE).f llrf_core.f $(MODULE).json $(MODULE)_init_regs.json cordicg_b22.v
CLEAN_DIRS += $(GEN_DIR)
