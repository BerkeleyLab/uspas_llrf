# The IPs that the core's tests and lint build with `uspas-llrf-core gen`,
# all in one ignored tree, build_ip/ (IP_BUILD; not build/, the SoC's here), one directory each: a test asks
# for the IP it needs ($(IP_BUILD)/ip_core_only/llrf_core_ip.f) and this rule
# writes it when the generator or the RTL it copies changed. Include it after
# dir_list.mk.
IP_BUILD = $(CORE_TOP)build_ip

# ip_core_only: the core-only map, localbus, the shipped sample (core lint,
# axil_lb_bridge); ip_axis and ip_plain: rtl/tests/llrf_core_ip
GEN_ARGS_ip_core_only = --bus lb
GEN_ARGS_ip_axis      = --bus axil --io axis --n-in 2
GEN_ARGS_ip_plain     = --bus lb --io plain --prefix ulc_ --cbuf-aw 13

GEN_DEPS = $(wildcard $(USPAS_LLRF_CORE_DIR)/*.py $(USPAS_LLRF_CORE_DIR)/designs/*.py)
GEN_DEPS += $(wildcard $(RTL_CORE_DIR)/*.sv $(RTL_CORE_DIR)/*.vlt $(LOCALBUS_DIR)/*.sv $(RTL_DSP_DIR)/*.sv $(RTL_DSP_DIR)/*.v)

$(IP_BUILD)/%/llrf_core_ip.f $(IP_BUILD)/%/gen/llrf_shell.json &: $(GEN_DEPS)
	python3 -m uspas_llrf_core gen --force --design core_only $(GEN_ARGS_$*) -o $(IP_BUILD)/$*
