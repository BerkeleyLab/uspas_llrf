TOP := $(dir $(lastword $(MAKEFILE_LIST)))
SUBMODULES_DIR     = $(TOP)submodules
BEDROCK_DIR        = $(SUBMODULES_DIR)/bedrock
SOC_COMMON_DIR     = $(PLATFORM_DIR)/soc
PLATFORM_DIR       = $(TOP)platform/marble_zest
TOP_COMMON_DIR     = $(PLATFORM_DIR)
BSP_DIR            = $(PLATFORM_DIR)/bsp
RTL_DIR            = $(TOP)rtl
LOCALBUS_DIR       = $(RTL_DIR)/localbus
RTL_DSP_DIR        = $(RTL_DIR)/dsp
RTL_CORE_DIR       = $(RTL_DIR)/core
RTL_FRONTEND_DIR   = $(RTL_DIR)/frontend
RTL_TESTS_DIR      = $(RTL_DIR)/tests
EXAMPLES_DIR       = $(TOP)examples
DESIGNS_DIR        = $(TOP)designs
USPAS_LLRF_CORE_DIR = $(TOP)uspas_llrf_core
MB_MOCKUP_DIR      = $(SUBMODULES_DIR)/modbus_mockup

include $(BEDROCK_DIR)/dir_list.mk
