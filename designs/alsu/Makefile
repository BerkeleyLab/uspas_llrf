include ../../dir_list.mk
include $(TOP)settings.mk
include $(BUILD_DIR)/top_rules.mk
# the base shell with ALSU's design I/O (permits, ARC detectors)
DESIGN_PKG = design_pkg.sv
include $(DESIGNS_DIR)/rules.mk
clean::
	$(MAKE) -C tb/llrf_shell clean

include $(BUILD_DIR)/bottom_rules.mk
