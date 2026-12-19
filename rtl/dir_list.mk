# The core's directories, for its own unit tests (rtl/tests) and examples
# (examples/): the RTL and the Python package of this source tree, and its
# bedrock. Nothing outside the core's paths (plan step 21c), so the same
# file serves the core's repository after the split. A design that builds
# from an installed core takes the installed paths instead
# (`uspas-llrf-core config`).
CORE_TOP            := $(dir $(lastword $(MAKEFILE_LIST)))../
BEDROCK_DIR          = $(CORE_TOP)submodules/bedrock
RTL_DIR              = $(CORE_TOP)rtl
USPAS_LLRF_CORE_DIR  = $(CORE_TOP)uspas_llrf_core
LOCALBUS_DIR         = $(RTL_DIR)/localbus
RTL_DSP_DIR          = $(RTL_DIR)/dsp
RTL_CORE_DIR         = $(RTL_DIR)/core
RTL_FRONTEND_DIR     = $(RTL_DIR)/frontend
RTL_TESTS_DIR        = $(RTL_DIR)/tests

include $(BEDROCK_DIR)/dir_list.mk
