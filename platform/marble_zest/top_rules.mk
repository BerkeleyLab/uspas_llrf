# Board-level build for Marble + Zest, shared by every design.
# A design directory designs/<design>/marble/ sets DESIGN and includes this file:
#
#   DESIGN = uspas
#   include ../../dir_list.mk
#   include $(TOP_COMMON_DIR)/top_rules.mk
#
# Override hooks (set or extend them in designs/<design>/marble/Makefile before the include):
#   BLOCK_F    += extra blocks' source lists (<block>.f, merged with the others)
#   IP_JSON    += extra register maps merged into the config ROM
#   TOP_SRC    += extra top-level sources (Verilog, netlists)
#   XDC_FILES  += extra constraints, appended to system_top.xdc
#   PIN_MAP     pin map for top.xdc (default: platform/marble_zest/synth/pin_map.csv)
#   GT_TCL      GT setup TCL sourced by Vivado (default: EVR GTX)
#   SOC_DESIGN  soc/<name>/ used for firmware and SoC settings (default: DESIGN)
# Verilog hook: design_mid.vh (extra IP, the design's use of board pins, and
# the shell's design_in/design_out, typed by the design's design_pkg); a copy
# in designs/<design>/marble/ takes precedence over the one in platform/marble_zest/.
#
# The rules by task, included below: synth/synth.mk (Vivado, its CDC check),
# hw/hw.mk (programming, the hardware checks), lint/lint.mk (the board top's
# lint), topsim/topsim.mk (the Verilator simulation, its Yosys CDC check).

include $(TOP)settings.mk

SOC_DESIGN    ?= $(DESIGN)
SOC_BUILD_DIR  = $(DESIGNS_DIR)/$(DESIGN)/marble/soc_build
# Firmware, system.f and zest_fmc_dp.xdc are built per design in
# designs/<design>/marble/soc_build/ with the shared SoC synth Makefile
SOC_MAKE       = mkdir -p $(SOC_BUILD_DIR) && $(MAKE) -C $(SOC_BUILD_DIR) -f $(abspath $(SOC_COMMON_DIR)/synth/Makefile) DESIGN=$(SOC_DESIGN)

include $(SOC_COMMON_DIR)/common.mk
include $(BUILD_DIR)/top_rules.mk

TARGET   = marble_zest
vpath %.c $(BUILD_DIR)

.PHONY: all clean
# the first target, so the default; its bitfile is added below BITSTREAM
all:

SUB_IP_DIR = $(BSP_DIR)/ $(DESIGNS_DIR)/$(DESIGN)/

$(BSP_DIR)/marble_bsp.f: FORCE
	$(MAKE) -C $(dir $@) $(notdir $@)
$(SOC_BUILD_DIR)/system.f: FORCE
	$(SOC_MAKE) $(notdir $@)
$(DESIGNS_DIR)/$(DESIGN)/llrf_shell.f: FORCE
	$(MAKE) -C $(dir $@) $(notdir $@)

# Source lists: each block's make writes <block>.f (include directories, then
# its sources, absolute paths, one per line; Verilator -f and iverilog -c read
# it), and the top level merges them without duplicates (the bedrock modules
# the blocks share). Vivado (through the .d file), the lint and topsim read
# the merged list.
BLOCK_F := $(BSP_DIR)/marble_bsp.f $(SOC_BUILD_DIR)/system.f $(DESIGNS_DIR)/$(DESIGN)/llrf_shell.f $(BLOCK_F)
# designs/<design>/marble/ first: its design hooks take precedence over platform/marble_zest/'s
MERGE_F  = $(PYTHON) $(TOP_COMMON_DIR)/merge_src_lists.py -o $@ --incdir $(CURDIR) $(TOP_COMMON_DIR) \
	--src $(filter %.v %.sv,$^) -- $(filter %.f,$^)

# the board top (synthesis)
$(TARGET)_top.f: $(TOP_COMMON_DIR)/$(TARGET)_top.sv config_romx.v $(SERIAL_IO_DIR)/gmii_to_rgmii.v $(TOP_SRC) $(BLOCK_F) $(TOP_COMMON_DIR)/merge_src_lists.py
	$(MERGE_F)

IP_JSON := $(DESIGNS_DIR)/$(DESIGN)/llrf_shell.json $(BSP_DIR)/marble_bsp.json $(TOP_COMMON_DIR)/marble_zest_top.json $(IP_JSON)

# marble_bsp.json and llrf_shell.json: rules in platform/marble_zest/soc/llrf/rules.mk

# Sub-make targets depend on FORCE, so the owning directory's make always
# decides whether they are current (they used to be built only once).
.PHONY: FORCE
FORCE:

# merge_json.py checks that the names are unique; check_lb_map.py checks the
# addresses against the localbus decode of the top (segments, readback,
# overlays). The design's design_mid.vh, else the empty one in platform/marble_zest/.
DESIGN_MID_VH = $(firstword $(wildcard design_mid.vh) $(TOP_COMMON_DIR)/design_mid.vh)
# (the check needs only the names of the defines)
DEFINE_NAMES  = $(sort $(foreach d,$(filter -D%,$(SYNTH_OPT)),$(firstword $(subst =, ,$(d:-D%=%)))))
$(TARGET).json: $(IP_JSON) $(TOP_COMMON_DIR)/lint/check_lb_map.py $(TOP_COMMON_DIR)/marble_zest_mid.vh $(DESIGN_MID_VH)
	$(PYTHON) $(BUILD_DIR)/merge_json.py -o $@.tmp -i $(IP_JSON)
	$(PYTHON) $(TOP_COMMON_DIR)/lint/check_lb_map.py -m $@.tmp -j $(IP_JSON) \
		-v $(TOP_COMMON_DIR)/marble_zest_mid.vh $(DESIGN_MID_VH) $(addprefix -D ,$(DEFINE_NAMES))
	mv $@.tmp $@

config_romx.v: $(TARGET).json
	$(PYTHON) -m leep.build_rom -v $@ --placeholder_rev -j $< -d "$(DESIGN)"

# Used mostly to verify gitid reported by the LEEP Ethernet
GIT_ID = $(shell git rev-parse --verify HEAD)
GIT_32BIT_ID = $(shell git rev-parse --verify HEAD | cut -c1-8)
SYNTH_OPT += -DGIT_32BIT_ID=32'h$(GIT_32BIT_ID)
# -dirty with local changes to tracked files, as marble_zest_top.tcl decides
# (bedrock's get_dirty_git_id: git describe --dirty)
GIT_DIRTY = $(findstring -dirty,$(shell git describe --always --dirty --exclude "*"))
# the bitfile marble_zest_top.tcl writes (with its .bin), named after the
# commit: built by synth.mk, loaded by hw.mk's system_config
BITSTREAM = $(TARGET)_top_$(DESIGN).$(GIT_32BIT_ID)$(GIT_DIRTY).bit
all: $(BITSTREAM)

include $(TOP_COMMON_DIR)/synth/synth.mk
include $(TOP_COMMON_DIR)/hw/hw.mk
include $(TOP_COMMON_DIR)/lint/lint.mk
include $(TOP_COMMON_DIR)/topsim/topsim.mk

CLEAN += config_romx.v $(TARGET).json $(TARGET)_top.f
CLEAN_DIRS += $(SOC_BUILD_DIR)

include $(BUILD_DIR)/bottom_rules.mk
clean::
	@for d in $(SUB_IP_DIR); do \
	    $(MAKE) -C $$d clean; \
	done;
