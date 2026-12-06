# Marble + Zest top level for the lemp design; rules in platform/marble_zest/top_rules.mk
DESIGN = lemp
include ../../../dir_list.mk
# LEMP board IO in design_mid.vh: PMOD1 rear I/O board, PMOD2 trigger and
# event diagnostics, ZEST_PMOD1 SSSB, the HDMI LVDS trigger outputs, and
# interlock_wrapper on localbus segment 2
SYNTH_OPT += -DDESIGN_LB_SEG2
INTLK_DIR  = $(DESIGNS_DIR)/lemp/interlock
BLOCK_F   += $(INTLK_DIR)/interlock_wrapper.f
IP_JSON   += $(INTLK_DIR)/interlock_wrapper.json
XDC_FILES += design.xdc
include $(TOP_COMMON_DIR)/top_rules.mk

$(INTLK_DIR)/interlock_wrapper.json $(INTLK_DIR)/interlock_wrapper.f: FORCE
	$(MAKE) -C $(dir $@) $(notdir $@)
