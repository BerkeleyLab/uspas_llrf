# CDC check of a design's shell (cdc_snitch): the shell, from the design's
# source list (designs/rules.mk), inside llrf_shell_skin.v, which registers
# its inputs in their clock domains. CI runs it for uspas.
include ../../../../dir_list.mk
include $(TOP)settings.mk
include $(BUILD_DIR)/top_rules.mk

DESIGN ?= uspas
SHELL_F = $(DESIGNS_DIR)/$(DESIGN)/llrf_shell.f
SV2V   ?= sv2v

.PHONY: all
all: llrf_shell_cdc.txt

$(SHELL_F): FORCE
	$(MAKE) -C $(dir $@) $(notdir $@)

# One plain-Verilog file for Yosys: sv2v converts the SV sources (it drops
# comments, and with them the Verilator lint pragmas of the Verilog library),
# and the Verilog library, the source list's other lines with its include
# directory, is preprocessed
llrf_shell_expand.v: $(SHELL_F)
	$(SV2V) --version
	$(SV2V) $$(sed -n 's/^+incdir+/-I/p' $< | tr '\n' ' ') $$(grep '\.sv$$' $<) > $@.sv2v
	grep -v '\.sv$$' $< > $@.lib.f
	$(VERILOG) -E -o $@.lib -c $@.lib.f
	cat $@.sv2v $@.lib > $@
	rm -f $@.sv2v $@.lib $@.lib.f

# bedrock's %_yosys.json rule, with the skin and the two bedrock modules the
# shell's Verilog library leaves out
SHELL_EXTRA_V = $(DSP_DIR)/half_filt.v $(DSP_DIR)/sat_add.v
llrf_shell_yosys.json: llrf_shell_skin.v llrf_shell_expand.v $(SHELL_EXTRA_V) $(BUILD_DIR)/cdc_snitch_proc.ys
	$(YOSYS_JSON_PRECHECK)
	$(YOSYS) --version
	$(YOSYS) $(YOSYS_QUIET) -p "read_verilog $(YOSYS_JSON_OPTION) $(filter %.v, $^); script $(filter %_proc.ys, $^); write_json $@"

# llrf_shell_cdc.txt: bedrock's %_cdc.txt rule

# the owning directory's make decides whether the source list is current
.PHONY: FORCE
FORCE:

CLEAN += llrf_shell_expand.v llrf_shell_yosys.json llrf_shell_cdc.txt
include $(BUILD_DIR)/bottom_rules.mk
