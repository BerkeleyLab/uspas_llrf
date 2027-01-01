"""The Marble power readout (uspas_llrf/app/bsp.py). The firmware's power and
shunt voltage are wrong, so both are calculated from voltage, current and
resistance. The FPGA's XADC data follows the older data, whose offsets the
EPICS IOCs use too. No hardware needed."""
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


def test_offsets():
    """As the static assertions in platform/marble_zest/soc/system.c."""
    fields = np.dtype(MarbleDevInfo.info_dtype).fields
    assert {k: v[1] for k, v in fields.items()} == {'marble_info': 0, 'zest_status': 336, 'xadc': 400}


def test_xadc(info):
    def row():
        return next(r for r in format_bsp_records(info) if r['Component'] == 'FPGA XADC')['Value']

    assert info.xadc_values(info.data[0]['xadc']) is None  # an older bitstream
    assert row() == '-' and 'not reported' in repr(info)
    data = info.data.copy()
    data[0]['xadc'] = (-512, 1001, 1799, 1000)
    data[0]['marble_info']['qsfp'][0]['module_present'] = True
    data[0]['marble_info']['qsfp'][0]['temperature'] = -3
    info.decode_data(np.frombuffer(data.tobytes(), np.uint8))
    assert row() == '-5.1 C | 1.001 V | 1.799 V | 1.000 V'
    assert '1.799 V' in repr(info) and 'Temp       :    -3 C' in repr(info)
