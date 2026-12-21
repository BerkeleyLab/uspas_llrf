TOP := $(dir $(lastword $(MAKEFILE_LIST)))
BEDROCK_DIR        = $(TOP)bedrock
SOC_COMMON_DIR     = $(PLATFORM_DIR)/soc
PLATFORM_DIR       = $(TOP)platform/marble_zest
TOP_COMMON_DIR     = $(PLATFORM_DIR)
BSP_DIR            = $(PLATFORM_DIR)/bsp
PLATFORM_TESTS_DIR = $(PLATFORM_DIR)/tests
DESIGNS_DIR        = $(TOP)designs

# The core (plan steps 21b, 21c): its RTL and its Python package where it is
# installed, as `uspas-llrf-core config` names them: the installed wheel's, or a
# core checkout's rtl/ and uspas_llrf_core/ with an editable install (pip
# install -e <core checkout>). Asked once per top-level make; sub-makes inherit
# the values.
ifndef USPAS_LLRF_CORE_RTL
USPAS_LLRF_CORE_RTL := $(shell uspas-llrf-core config --rtl-dir 2>/dev/null)
USPAS_LLRF_CORE_PKG := $(shell uspas-llrf-core config --pkg-dir 2>/dev/null)
endif
export USPAS_LLRF_CORE_RTL USPAS_LLRF_CORE_PKG
NO_CORE = $(error uspas-llrf-core is not installed: pip install -e .)
RTL_DIR            = $(or $(USPAS_LLRF_CORE_RTL),$(NO_CORE))
USPAS_LLRF_CORE_DIR = $(or $(USPAS_LLRF_CORE_PKG),$(NO_CORE))
LOCALBUS_DIR       = $(RTL_DIR)/localbus
RTL_DSP_DIR        = $(RTL_DIR)/dsp
RTL_CORE_DIR       = $(RTL_DIR)/core
RTL_FRONTEND_DIR   = $(RTL_DIR)/frontend
MB_MOCKUP_DIR      = $(PROJECTS_DIR)/modbus_mockup

include $(BEDROCK_DIR)/dir_list.mk
