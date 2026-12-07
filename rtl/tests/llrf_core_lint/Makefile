# Lint of llrf_core alone, with the core-only register map of design.py (no
# platform block, no raw ADC buffer; plan step 19b): the core builds with any
# selection of the map. The register map and the lint rule are the designs'
# (designs/rules.mk), with llrf_core as the top and its sources only.
include ../../../dir_list.mk
include $(TOP)settings.mk
include $(BUILD_DIR)/top_rules.mk

LINT_TOP = llrf_core
LINT_SRC = $(filter-out $(SHELL_SRC) $(DESIGN_PKG) %/rx_chain.sv %/tx_chain.sv, $(SV_SRC))
include $(DESIGNS_DIR)/rules.mk
.DEFAULT_GOAL := lint

include $(BUILD_DIR)/bottom_rules.mk
