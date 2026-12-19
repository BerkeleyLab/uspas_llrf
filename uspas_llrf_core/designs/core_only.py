"""Core-only register map (plan step 19b): llrf_core's registers, status
words and windows, without the Zest platform's blocks (rx_chain, tx_chain,
the EVR receiver) or the raw ADC buffers. `uspas-llrf-core gen --design
core_only` builds a guest's IP with it; rtl/tests/llrf_core_lint lints
llrf_core alone in that IP, and tests/test_regmap.py checks the map."""

PLATFORM = []
RAW_ADC_BUF = False
