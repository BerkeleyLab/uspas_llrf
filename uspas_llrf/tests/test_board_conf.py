"""The dashboard finds the configuration of every design from the name in the
board's config ROM, as leep.build_rom writes and LEEPDevice reads it."""
import leep.raw
import pytest
from leep.build_rom import sixteen

from uspas_llrf import dsp_config
from uspas_llrf.app import app, dash


@pytest.mark.parametrize('conf', dsp_config)
def test_board_conf(monkeypatch, conf):
    name = b''.join(w.to_bytes(2, 'big') for w in sixteen(conf.lower().encode(), pad=b'.')).decode()

    def readrom(dev):
        dev.regmap, dev.descript = {}, name
    monkeypatch.setattr(leep.raw.LEEPDevice, '_readrom', readrom)
    monkeypatch.setattr(app.LLRFApp, 'wait_ready', staticmethod(lambda addr: 0.0))
    assert dash.board_conf('192.0.2.42:803') == conf
