# Lint of llrf_core alone, with the core-only register map (no platform
# block, no raw ADC buffer; plan step 19b; uspas_llrf_core/designs/
# core_only.py, the sample design of `uspas-llrf-core gen`): the core builds with any
# selection of the map. The register map and the lint rule are the designs'
# (designs/rules.mk), with llrf_core as the top and its sources only. The
# front-ends for a guest (step 19c: the AXI4-Lite bridge, the AXI-Stream
# adapters) are linted alone, with the same warnings.
include ../../../dir_list.mk
include $(TOP)settings.mk
include $(BUILD_DIR)/top_rules.mk

LINT_TOP = llrf_core
DESIGN_PY = $(USPAS_LLRF_CORE_DIR)/designs/core_only.py
LINT_SRC = $(CORE_SRC)
include $(DESIGNS_DIR)/rules.mk

FRONTENDS = axil_lb_bridge axis_averager axis_interpolator
.PHONY: lint_frontends $(addprefix lint_,$(FRONTENDS)) lint_all
lint_frontends: $(addprefix lint_,$(FRONTENDS))
lint_axil_lb_bridge: $(LOCALBUS_DIR)/axil_lb_bridge.sv
lint_axis_averager: $(RTL_DSP_DIR)/axis_averager.sv
lint_axis_interpolator: $(RTL_DSP_DIR)/axis_interpolator.sv
$(addprefix lint_,$(FRONTENDS)):
	$(LINT_VERILATOR) --lint-only -Wno-TIMESCALEMOD --top-module $(@:lint_%=%) $(LOCALBUS_DIR)/localbus_pkg.sv $<
lint_all: lint lint_frontends
.DEFAULT_GOAL := lint_all

include $(BUILD_DIR)/bottom_rules.mk
