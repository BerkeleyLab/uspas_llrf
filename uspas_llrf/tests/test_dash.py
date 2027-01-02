"""The dashboard with several browser pages on one board, without hardware."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import leep.raw
import pytest

from uspas_llrf import dsp_config
from uspas_llrf.app.app import LLRFApp
from uspas_llrf.app.dash import create_dash_app
from uspas_llrf_core.model.llrf_shell import WaveTrigSel
from uspas_llrf_core.model.slow_bridge import CBUF_STAT1_RECORD_TYPE, SLOW_DATA_OFFSET

from .test_cli import FakeBoard


class Board(FakeBoard):
    """Takes time for each exchange, and notices a second one meanwhile."""
    delay, busy, overlaps = 0, False, 0

    def exchange(self, dev, addrs, values=None):
        self.overlaps += self.busy
        self.busy = True
        time.sleep(self.delay)
        self.busy = False
        self.mem.update((a, v) for a, v in zip(addrs, values or []) if v is not None)
        return super().exchange(dev, addrs, values or [None] * len(addrs))

    def record(self, fault):
        """The record that the next flips hand over."""
        words = [0] * 256
        words[SLOW_DATA_OFFSET] = 0 if fault else CBUF_STAT1_RECORD_TYPE
        self.set(dsp_slow_data=words, llrf_circle_ready=3)


class Page:
    """A browser page: its controls' values, and the callbacks it asks for."""

    def __init__(self, dash_app):
        self.http = dash_app.server.test_client()
        self.values = {}
        self._controls(self.http.get('/_dash-layout').json)
        self.callbacks = self.http.get('/_dash-dependencies').json

    def _controls(self, node):
        if isinstance(node, list):
            for child in node:
                self._controls(child)
        elif isinstance(node, dict) and 'props' in node:
            props = node['props']
            for name, value in props.items():
                self.values[props.get('id'), name] = value
            self._controls(props.get('children'))

    def fire(self, output, trigger=None):
        """Run the callback that sets output ('id.property')."""
        cb = next(c for c in self.callbacks if output in c['output'].strip('.').split('...'))
        multi = cb['output'].startswith('..')
        outputs = [dict(zip(('id', 'property'), o.rsplit('.', 1))) for o in cb['output'].strip('.').split('...')]

        def values(deps):
            return [{**d, 'value': self.values.get((d['id'], d['property']))} for d in deps]

        r = self.http.post('/_dash-update-component', json=dict(
            output=cb['output'], outputs=outputs if multi else outputs[0], inputs=values(cb['inputs']),
            state=values(cb['state']), changedPropIds=[trigger] if trigger else []))
        assert r.status_code == 200, r.data
        new = json.loads(r.data)['response']
        for id_, props in new.items():
            self.values.update({(id_, name): v for name, v in props.items()})
        return new

    def refresh(self):
        return self.fire('wfm-graph.figure', 'live-interval.n_intervals')


@pytest.fixture
def board(monkeypatch):
    b = Board('uspas')
    monkeypatch.setattr(leep.raw.LEEPDevice, '_readrom', lambda dev: b.readrom(dev))
    monkeypatch.setattr(leep.raw.LEEPDevice, '_exchange', lambda dev, a, v=None: b.exchange(dev, a, v))
    b.set(system_bist_pass=1, wave_trig_sel=int(WaveTrigSel.Always))
    b.record(fault=False)
    return b


@pytest.fixture
def dash_app(board):
    return create_dash_app(LLRFApp('192.0.2.42:803', conf='USPAS', wait=0))


def test_page_load(board, dash_app):
    """A page shows the present settings, and loading it writes nothing."""
    board.set(wave_samp_per=9, loop0_Kp_amp=321, drv1_pulse_mode=1, loop1_pulse_start=4, cbuf_post_delay=7)
    board.writes.clear()
    page = Page(dash_app)
    assert page.values['wave-samp-per', 'value'] == 9
    assert page.values['loop0-kp-amp', 'value'] == 321
    assert page.values['loop0-pulse-enable', 'value'] == []
    assert page.values['loop1-pulse-enable', 'value'] == ['en']
    assert page.values['loop1-pulse-start', 'value'] == pytest.approx(4 * dsp_config["USPAS"]["DSP_CLK_CYCLE"])
    assert page.values['cbuf-post-delay', 'value'] == 7
    board.set(wave_samp_per=5)  # by another page, before this one's first callback
    page.fire('wave-samp-status.children')
    assert board.writes == []
    page.values['wave-samp-per', 'value'] = 2
    page.fire('wave-samp-status.children', 'wave-samp-per.value')
    assert Page(dash_app).values['wave-samp-per', 'value'] == 2


def test_pages_take_turns(board, dash_app):
    pages = [Page(dash_app) for _ in range(3)]
    board.delay = 1e-4
    start = threading.Barrier(6)

    def use(n):
        start.wait()
        if n < 3:
            return pages[n].refresh()['status-text']['children']
        return Page(dash_app).fire('bsp-status.children')['bsp-status']['children']

    with ThreadPoolExecutor(6) as pool:
        texts = list(pool.map(use, range(6)))
    assert [t.split(' at ')[0] for t in texts] == ['Updated'] * 3 + ['Read'] * 3
    assert board.overlaps == 0


def test_fault_record_reaches_every_page(board, dash_app):
    first, second = Page(dash_app), Page(dash_app)
    second.values['hold-on-fault', 'value'] = []
    assert first.refresh()['slow-fault-badge']['children'] == 'normal record'
    board.record(fault=True)
    new = first.refresh()
    assert new['slow-fault-badge']['children'] == 'FAULT RECORD'
    assert new['auto-refresh-check']['value'] == []
    board.record(fault=False)  # the board has handed it over: it is gone there
    new = second.refresh()
    assert new['slow-fault-badge']['children'] == 'FAULT RECORD'
    assert new['wfm-graph']['figure']['layout']['title']['text'].endswith('[FAULT RECORD]')
    assert 'auto-refresh-check' not in new
    for page in (first, second, Page(dash_app)):  # once each, and not on a later page
        assert page.refresh()['slow-fault-badge']['children'] == 'normal record'


def test_waiting_for_trigger(board, dash_app):
    """A page with an old trigger setting doesn't wait long, and shows the
    record that another page took."""
    first, second = Page(dash_app), Page(dash_app)
    board.set(wave_trig_sel=int(WaveTrigSel.External), llrf_circle_ready=0)
    t0 = time.monotonic()
    new = second.refresh()
    assert time.monotonic() - t0 < 0.9
    assert new['status-text']['children'].startswith('Waiting for External trigger')
    assert 'wfm-graph' not in new
    second.fire('signal-select.options', 'wfm-source-select.value')
    board.record(fault=False)
    first.refresh()
    board.set(llrf_circle_ready=0)
    new = second.refresh()
    assert 'showing the waveform of' in new['status-text']['children']
    assert new['wfm-graph']['figure']['data']


def test_demo_button_updates_fields(board, dash_app):
    page = Page(dash_app)
    page.values['init-loopback-btn', 'n_clicks'] = 1
    page.fire('init-status.children', 'init-loopback-btn.n_clicks')
    again = Page(dash_app)
    for n in range(2):
        for x in ('amp-setp', 'phs-setp', 'kp-amp', 'ki-amp', 'kp-phs', 'ki-phs', 'pulse-enable'):
            key = f'loop{n}-{x}', 'value'
            if x == 'amp-setp':  # rounded in the register
                assert page.values[key] == pytest.approx(again.values[key], abs=1)
            else:
                assert page.values[key] == again.values[key], key


def test_drive_buttons(board, dash_app):
    page = Page(dash_app)
    for n in range(2):
        for state, value in (('off', 0), ('on', 1)):
            board.writes.clear()
            page.fire(f'loop{n}-status-msg.children', f'loop{n}-drive-{state}-btn.n_clicks')
            assert board.writes == [(board.regmap[f'soft_drive{n}_enable']['base_addr'], value)]


@pytest.mark.parametrize('source, xaxis', [('cic', 'xaxis2'), ('iq', 'xaxis2'), ('raw', 'xaxis')])
def test_time_axis(board, dash_app, source, xaxis):
    """In µs, as the IOC's."""
    board.set(sig_buf_ready=0xff, sig_iq_buf_ready=0xfffff)
    llrf = LLRFApp('192.0.2.42:803', conf='USPAS', wait=0)
    df = dict(cic=llrf.get_cic_wfm_df, iq=llrf.get_iq_wfms_df, raw=llrf.get_raw_bufs_df)[source]()
    page = Page(dash_app)
    page.values['wfm-source-select', 'value'] = source
    layout = page.refresh()['wfm-graph']['figure']['layout']
    assert layout[xaxis]['title']['text'] == 'Time [µs]'
    assert page.values['status-text', 'children'].endswith(f'Duration: {df.index[-1] / 1e3:.4g} µs')
