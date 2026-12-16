TOP := $(dir $(lastword $(MAKEFILE_LIST)))
SUBMODULES_DIR     = $(TOP)submodules
BEDROCK_DIR        = $(SUBMODULES_DIR)/bedrock
SOC_COMMON_DIR     = $(PLATFORM_DIR)/soc
PLATFORM_DIR       = $(TOP)platform/marble_zest
TOP_COMMON_DIR     = $(PLATFORM_DIR)
BSP_DIR            = $(PLATFORM_DIR)/bsp
PLATFORM_TESTS_DIR = $(PLATFORM_DIR)/tests
EXAMPLES_DIR       = $(TOP)examples
DESIGNS_DIR        = $(TOP)designs

# The core (plan step 21b): its RTL and its Python package where it is
# installed, as `uspas-llrf-core config` names them: a wheel's, or this
# checkout's rtl/ and uspas_llrf_core/ with an editable install (pip install
# -e . -e app). Asked once per top-level make; sub-makes inherit the values.
ifndef USPAS_LLRF_CORE_RTL
USPAS_LLRF_CORE_RTL := $(shell uspas-llrf-core config --rtl-dir 2>/dev/null)
USPAS_LLRF_CORE_PKG := $(shell uspas-llrf-core config --pkg-dir 2>/dev/null)
endif
export USPAS_LLRF_CORE_RTL USPAS_LLRF_CORE_PKG
NO_CORE = $(error uspas-llrf-core is not installed: pip install -e . -e app)
RTL_DIR            = $(or $(USPAS_LLRF_CORE_RTL),$(NO_CORE))
USPAS_LLRF_CORE_DIR = $(or $(USPAS_LLRF_CORE_PKG),$(NO_CORE))
LOCALBUS_DIR       = $(RTL_DIR)/localbus
RTL_DSP_DIR        = $(RTL_DIR)/dsp
RTL_CORE_DIR       = $(RTL_DIR)/core
RTL_FRONTEND_DIR   = $(RTL_DIR)/frontend
# the core's unit tests and their cocotb rules (this checkout)
RTL_TESTS_DIR      = $(TOP)rtl/tests
MB_MOCKUP_DIR      = $(SUBMODULES_DIR)/modbus_mockup

include $(BEDROCK_DIR)/dir_list.mk
