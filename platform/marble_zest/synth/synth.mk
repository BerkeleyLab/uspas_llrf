# Vivado: the bitstream, and the check of its CDC report (top_rules.mk).
SYNTH_DIR = $(TOP_COMMON_DIR)/synth
.PHONY: cdc_check cdc_baseline

# Connection to swap-git-ID feature; see comments in that file
GITID_TCL = $(BUILD_DIR)/vivado_tcl/swap_gitid.tcl

GT_TCL  ?= $(BEDROCK_DIR)/serial_io/EVG_EVR/gt_tcl/evr_gtx.tcl
PIN_MAP ?= $(SYNTH_DIR)/pin_map.csv

$(SOC_BUILD_DIR)/system32.dat: FORCE
	$(SOC_MAKE) system32.dat

$(SOC_BUILD_DIR)/zest_fmc_dp.xdc: FORCE
	$(SOC_MAKE) zest_fmc_dp.xdc

top.xdc: $(BOARD_SUPPORT_DIR)/marble/Marble.xdc $(PIN_MAP)
	$(PYTHON) $(BADGER_DIR)/tests/meta-xdc.py $^ > $@

system_top.xdc: $(SYNTH_DIR)/timing.xdc $(SOC_BUILD_DIR)/zest_fmc_dp.xdc top.xdc $(XDC_FILES)
	cat $^ > $@

# Vivado's file list (marble_zest_top.tcl): the merged source list, its
# +incdir+ lines included, then the constraints and the firmware image
$(TARGET)_top.d: $(TARGET)_top.f system_top.xdc $(SOC_BUILD_DIR)/system32.dat
	{ cat $<; printf '%s\n' $(abspath $(filter-out $<,$^)); } > $@

#: Build bitstream. Its name carries the commit, so a new commit rebuilds it,
#: and the sources of a clean commit are fixed. A dirty tree always rebuilds:
#: the rule doesn't list the sources (they are in $(TARGET)_top.d).
$(BITSTREAM): $(SYNTH_DIR)/$(TARGET)_top.tcl $(GT_TCL) $(GITID_TCL) $(TARGET)_top.d bit_stamp_mod $(if $(GIT_DIRTY),FORCE)
	$(VIVADO_CMD) -source $< -tclargs $(TARGET)_top.d $(DESIGN) "$(SYNTH_OPT)" $(GITID_TCL) $(GT_TCL)

#: Vivado's CDC report (report_cdc after implementation, with the waivers of
#: cdc_waivers.tcl) against the design's baseline, cdc_baseline.json: fails
#: on a Critical count above it (plan 14e). cdc_baseline records a new one.
CDC_REPORT = _xilinx/$(TARGET)_top_$(DESIGN).runs/cdc_report.rpt
cdc_check:
	$(PYTHON) $(SYNTH_DIR)/cdc_summary.py $(CDC_REPORT) --check cdc_baseline.json
cdc_baseline:
	$(PYTHON) $(SYNTH_DIR)/cdc_summary.py $(CDC_REPORT) --write cdc_baseline.json

CLEAN += system_top.xdc top.xdc system32.dat *.bin *.bit $(IP_BIT_D) $(TARGET)_top.prm bit_stamp_mod $(TARGET)_top.d *.log *.jou
CLEAN_DIRS += .Xil _xilinx bit_stamp_mod.dSYM
