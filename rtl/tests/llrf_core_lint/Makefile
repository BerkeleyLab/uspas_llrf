# Lint of llrf_core alone, with the core-only register map (no platform
# block, no raw ADC buffer; plan step 19b; uspas_llrf_core/designs/
# core_only.py, the sample design of `uspas-llrf-core gen`): the core builds with any
# selection of the map. The sources are the manifest's (uspas_llrf_core/
# sources.py), as `uspas-llrf-core gen` writes them into build_ip/ip_core_only/
# (rtl/ip_rules.mk) with the map's generated files, so the lint needs
# nothing outside the core (plan step 21c) and checks the manifest too: a file missing from it fails here.
# axil_lb_bridge's test compiles the core from the same list. The front-ends
# for a guest (step 19c: the AXI4-Lite bridge, the AXI-Stream adapters) are
# linted alone, with the same warnings.
include ../../dir_list.mk

include ../../ip_rules.mk
IP = $(IP_BUILD)/ip_core_only
LINT_VERILATOR ?= verilator  # not $(VERILATOR): bedrock sets it to -Wall -Wno-fatal

.PHONY: lint lint_frontends lint_all
lint: $(IP)/llrf_core_ip.f
	$(LINT_VERILATOR) --lint-only -Wno-TIMESCALEMOD -Wno-PINCONNECTEMPTY --top-module llrf_core \
		$(IP)/rtl/core/lint_waivers.vlt -F $(IP)/llrf_core_ip.f

FRONTENDS = axil_lb_bridge axis_averager axis_interpolator
.PHONY: $(addprefix lint_,$(FRONTENDS))
lint_frontends: $(addprefix lint_,$(FRONTENDS))
lint_axil_lb_bridge: $(LOCALBUS_DIR)/axil_lb_bridge.sv
lint_axis_averager: $(RTL_DSP_DIR)/axis_averager.sv
lint_axis_interpolator: $(RTL_DSP_DIR)/axis_interpolator.sv
$(addprefix lint_,$(FRONTENDS)):
	$(LINT_VERILATOR) --lint-only -Wno-TIMESCALEMOD --top-module $(@:lint_%=%) $(LOCALBUS_DIR)/localbus_pkg.sv $<
lint_all: lint lint_frontends
.DEFAULT_GOAL := lint_all

.PHONY: clean
clean:
	rm -rf $(IP)
