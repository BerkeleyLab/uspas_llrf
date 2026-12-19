include ../../dir_list.mk

# llrf_core_ip, the IP that `uspas-llrf-core gen` writes (step 19d), from the
# core-only map: ip_axis/ (AXI4-Lite, AXI-Stream, 2 receive channels) and
# ip_plain/ (localbus, baseband, all channels, module names prefixed ulc_,
# a 2^13 circle buffer).
# Both are linted from their own file lists (Verilator -F: paths relative to
# the list), ip_plain together with guest_modules.v, modules of the
# unprefixed names; the cocotb smoke test runs on ip_axis/.
IPS = ip_axis ip_plain
LINT_TOP_ip_axis  = llrf_core_ip
LINT_TOP_ip_plain = ulc_llrf_core_ip
LINT_EXTRA_ip_plain = guest_modules.v
include ../../ip_rules.mk  # writes them to build_ip/ (GEN_ARGS_ip_axis, GEN_ARGS_ip_plain)

COCOTB_TOPLEVEL       = llrf_core_ip
COCOTB_TEST_MODULES   = test_llrf_core_ip
COMPILE_ARGS         += -F $(IP_BUILD)/ip_axis/llrf_core_ip.f
CUSTOM_COMPILE_DEPS  += $(IP_BUILD)/ip_axis/llrf_core_ip.f

export PARAM_CBUF_AW     := 6
export PARAM_SIG_BUF_AW  := 6
include $(RTL_TESTS_DIR)/cocotb_inc.mk

.PHONY: lint_ip
lint_ip: $(foreach d,$(IPS),$(IP_BUILD)/$d/llrf_core_ip.f)
	$(foreach d,$(IPS),verilator --lint-only -Wno-TIMESCALEMOD -Wno-PINCONNECTEMPTY --top-module $(LINT_TOP_$d) \
		$(IP_BUILD)/$d/rtl/core/lint_waivers.vlt -F $(IP_BUILD)/$d/llrf_core_ip.f $(LINT_EXTRA_$d) &&) true
all: lint_ip
.DEFAULT_GOAL := all

clean::
	rm -rf $(addprefix $(IP_BUILD)/,$(IPS))
