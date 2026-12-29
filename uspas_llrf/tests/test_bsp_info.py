"""The Marble power readout (uspas_llrf/app/bsp.py). The firmware's power and
shunt voltage are wrong, so both are calculated from voltage, current and
resistance. No hardware needed."""
import numpy as np
import pytest

from uspas_llrf.app.bsp import MarbleDevInfo
from uspas_llrf.app.dash import format_bsp_records


@pytest.fixture
def info():
    """A board drawing 13.8 W from 12 V, with the firmware's raw values:
    power wrapped to 13.4 mW, shunt voltage 10 times too large and wrapped."""
    bsp = MarbleDevInfo()
    data = np.zeros(1, dtype=bsp.info_dtype)
    ina = data[0]['marble_info']['ina219'][0]
    ina['refdes'], ina['name'] = b'U57', b'12V'
    ina['rshunt_mOhm'], ina['current_lsb_uA'] = 27, 100
    ina['vbus'], ina['current'] = 12000, -1148000
    ina['power'], ina['vshunt'] = 13400, 14240
    bsp.decode_data(np.frombuffer(data.tobytes(), np.uint8))
    return bsp


def test_ina219_values(info):
    v = info.ina219_values(info.data[0]['marble_info']['ina219'][0])
    assert v['vbus'] == pytest.approx(12.0)
    assert v['current'] == pytest.approx(-1.148)
    assert v['power'] == pytest.approx(13.776)
    assert v['vshunt'] == pytest.approx(-30.996e-3)


def test_text_and_dashboard(info):
    text = repr(info)
    assert '13.78 W' in text and '-31.0 mV' in text
    row = next(r for r in format_bsp_records(info) if 'U57' in r['Component'])
    assert row['Value'] == '12.00 V | -1148.0 mA | 13.78 W | -31.00 mV'
