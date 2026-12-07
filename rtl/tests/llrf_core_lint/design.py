"""Core-only register map (plan step 19b): llrf_core's registers, status
words and windows, without the Zest platform's blocks (rx_chain, tx_chain,
the EVR receiver) or the raw ADC buffers. make lint here checks llrf_core
alone with it; test_regmap.py checks the map."""

PLATFORM = []
RAW_ADC_BUF = False
