# The core's configuration package, _gen/llrf_core_cfg_pkg.sv (N_ADC,
# N_DRIVE, RAW_ADC_BUF), which llrf_core_pkg.sv imports: generated with the
# base register map (uspas_llrf_core/regmap.py). A unit test's Makefile includes
# this file and lists $(CORE_CFG_PKG) before llrf_core_pkg.sv.
CORE_CFG_PKG = _gen/llrf_core_cfg_pkg.sv

# the rules below do not change the including Makefile's default goal
core_cfg_goal := $(.DEFAULT_GOAL)
$(CORE_CFG_PKG): $(USPAS_LLRF_CORE_DIR)/regmap.py $(USPAS_LLRF_CORE_DIR)/regdecl.py
	python3 $< -o $(dir $@)
clean::
	rm -rf _gen
.DEFAULT_GOAL := $(core_cfg_goal)
