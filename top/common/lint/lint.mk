# Verilator lint of the board top (top_rules.mk).
LINT_DIR = $(TOP_COMMON_DIR)/lint

#: lint of the board top with Verilator: the connections between the blocks
#: (widths, missing ports, multiple drivers). The warnings inside the blocks
#: are waived here; each block is linted in its own directory (make lint in
#: designs/<design>/). The Xilinx primitives are the port-only black boxes of
#: Yosys's cell library (Vivado's unisim models do not elaborate in Verilator).
LINT_VERILATOR ?= verilator  # not $(VERILATOR): bedrock sets it to -Wall -Wno-fatal
YOSYS_XILINX   ?= $(abspath $(dir $(shell which yosys))../share/yosys/xilinx)
# the primitives, and the ports of the GT IP that Vivado generates
LINT_LIB        = $(CURDIR)/xilinx_lint_cells.v $(YOSYS_XILINX)/cells_sim.v $(abspath $(LINT_DIR)/evr_gt_stub.v)
# GIT_32BIT_ID: its quote would need shell quoting; the lint uses the default
LINT_DEFS       = $(filter-out -DGIT_32BIT_ID=%,$(SYNTH_OPT))
# blocks the lint reads by their ports only (header up to the port list's
# closing ");"): zest.v, whose array of reg_tech_cdc instances writing an
# unpacked array Verilator does not support
LINT_PORTS_ONLY = $(abspath $(BOARD_SUPPORT_DIR)/zest_soc/zest.v)
.PHONY: lint
lint: $(TARGET)_top_lint.f $(TARGET)_top_lint.vlt xilinx_lint_cells.v ports_only.v
	$(LINT_VERILATOR) --lint-only -Wno-TIMESCALEMOD --top-module $(TARGET)_top $(LINT_DEFS) \
		$(TARGET)_top_lint.vlt -f $(TARGET)_top_lint.f $(CURDIR)/ports_only.v $(addprefix -v ,$(LINT_LIB))

$(TARGET)_top_lint.f: $(TARGET)_top.f
	grep -vxF $(addprefix -e ,$(LINT_PORTS_ONLY)) $< > $@
ports_only.v: $(LINT_PORTS_ONLY) $(LINT_DIR)/lint.mk
	for f in $(LINT_PORTS_ONLY); do echo "// ports of $$f"; awk '/^module /,/^\);/' $$f; echo endmodule; done > $@

xilinx_lint_cells.v: $(YOSYS_XILINX)/cells_xtra.v $(LINT_DIR)/xilinx_lint_cells.py
	$(PYTHON) $(LINT_DIR)/xilinx_lint_cells.py $< -o $@

# waivers: every block source, the primitive library and the port-only blocks
$(TARGET)_top_lint.vlt: $(BLOCK_F) $(LINT_DIR)/lint.mk
	{ echo '`verilator_config'; \
	  grep -hv '^+' $(BLOCK_F) | sort -u | sed 's/.*/lint_off -file "&"/'; \
	  for f in $(LINT_LIB) $(CURDIR)/ports_only.v; do \
	    for r in "" "-rule SPECIFYIGN "; do echo "lint_off $$r-file \"$$f\""; done; done; } > $@

CLEAN += $(TARGET)_top_lint.f $(TARGET)_top_lint.vlt xilinx_lint_cells.v ports_only.v
