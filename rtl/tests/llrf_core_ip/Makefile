include ../../../dir_list.mk
include $(TOP)settings.mk

# llrf_core_ip, the IP that `uspas-llrf-core gen` writes (step 19d), from the
# core-only map: ip_axis/ (AXI4-Lite, AXI-Stream, 2 receive channels) and
# ip_plain/ (localbus, baseband, all channels, module names prefixed ulc_,
# a 2^13 circle buffer).
# Both are linted from their own file lists (Verilator -F: paths relative to
# the list), ip_plain together with guest_modules.v, modules of the
# unprefixed names; the cocotb smoke test runs on ip_axis/.
IPS = ip_axis ip_plain
GEN_ARGS_ip_axis  = --bus axil --io axis --n-in 2
GEN_ARGS_ip_plain = --bus lb --io plain --prefix ulc_ --cbuf-aw 13
LINT_TOP_ip_axis  = llrf_core_ip
LINT_TOP_ip_plain = ulc_llrf_core_ip
LINT_EXTRA_ip_plain = guest_modules.v
GEN_DEPS = $(wildcard $(USPAS_LLRF_CORE_DIR)/*.py $(USPAS_LLRF_CORE_DIR)/designs/*.py)
GEN_DEPS += $(wildcard $(RTL_CORE_DIR)/*.sv $(LOCALBUS_DIR)/*.sv $(RTL_DSP_DIR)/*.sv $(RTL_DSP_DIR)/*.v)

COCOTB_TOPLEVEL       = llrf_core_ip
COCOTB_TEST_MODULES   = test_llrf_core_ip
COMPILE_ARGS         += -F ip_axis/llrf_core_ip.f
CUSTOM_COMPILE_DEPS  += ip_axis/llrf_core_ip.f

export PARAM_CBUF_AW     := 6
export PARAM_SIG_BUF_AW  := 6
include $(RTL_TESTS_DIR)/cocotb_inc.mk

$(addsuffix /llrf_core_ip.f,$(IPS)): %/llrf_core_ip.f: $(GEN_DEPS)
	python3 -m uspas_llrf_core gen --force --design core_only $(GEN_ARGS_$*) -o $*

.PHONY: lint_ip
lint_ip: $(addsuffix /llrf_core_ip.f,$(IPS))
	$(foreach d,$(IPS),verilator --lint-only -Wno-TIMESCALEMOD -Wno-PINCONNECTEMPTY --top-module $(LINT_TOP_$d) \
		$d/rtl/core/lint_waivers.vlt -F $d/llrf_core_ip.f $(LINT_EXTRA_$d) &&) true
all: lint_ip
.DEFAULT_GOAL := all

clean::
	rm -rf $(IPS)
