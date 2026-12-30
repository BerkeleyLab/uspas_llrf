"""ullrf_cli without hardware: the status commands on a fake board with each
design's register map, the choice of the board, the .bit file check and the
clock_box protocol."""
import json

import leep.raw
import numpy as np
import pytest

from uspas_llrf import cli, dsp_config
from uspas_llrf.app.app import LLRFApp
from uspas_llrf.app.bsp import MarbleDevInfo
from uspas_llrf.cli import fpga, status, target
from uspas_llrf.cli.target import CliError
from uspas_llrf.tools import clock_box

from .test_design_maps import build_json

DESIGNS = ['uspas', 'alsu', 'awa', 'lemp']
BSP_BASE = 0x800000
IP = '192.0.2.42'


class FakeBoard:
    """Memory behind LEEP, for one design's map."""

    def __init__(self, design):
        self.design = design
        self.regmap = build_json(design)
        self.regmap['bsp_info_buf'] = dict(base_addr=BSP_BASE, addr_width=10, data_width=8, sign='unsigned', access='r')
        self.mem, self.writes = {}, []
        bsp = np.zeros(1, dtype=MarbleDevInfo.info_dtype)
        f_dsp = 1e3 / dsp_config[design.upper()]['DSP_CLK_CYCLE'] * 1.001
        bsp[0]['zest_status']['zest_frequencies'][status.DSP_CLK] = round(f_dsp / status.FCNT_MHZ)
        self.f_dsp = f_dsp
        for n, x in enumerate(bsp.tobytes()):
            self.mem[BSP_BASE + n] = x
        self.set(system_bist_pass=0, wave_samp_per=3, wave_trig_sel=3)

    def set(self, **regs):
        for name, vals in regs.items():
            info = self.regmap[name]
            for n, v in enumerate(np.atleast_1d(vals)):
                self.mem[info['base_addr'] + n] = int(v) & ((1 << info['data_width']) - 1)

    def readrom(self, dev):
        name = self.design + '.' * (len(self.design) % 2)  # as leep.build_rom pads it
        dev.regmap, dev.descript, dev.codehash = self.regmap, name, '1234abcd' * 5

    def exchange(self, dev, addrs, values=None):
        for a, v in zip(addrs, values):
            if v is not None:
                self.writes.append((a, v))
        return np.array([self.mem.get(a, 0) for a in addrs], dtype='>u4')


@pytest.fixture(autouse=True)
def no_user_config(monkeypatch, tmp_path):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.delenv('ULLRF_SN', raising=False)
    monkeypatch.delenv('ULLRF_IP', raising=False)


@pytest.fixture(params=DESIGNS)
def board(request, monkeypatch):
    b = FakeBoard(request.param)
    monkeypatch.setattr(leep.raw.LEEPDevice, '_readrom', lambda dev: b.readrom(dev))
    monkeypatch.setattr(leep.raw.LEEPDevice, '_exchange', lambda dev, a, v=None: b.exchange(dev, a, v))
    return b


def run_json(capsys, *args):
    cli.run([*args, '--ip', IP, '--json'])
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize('cmd', cli.STATUS)
def test_status_only_reads(board, capsys, cmd):
    cli.run([cmd, '--ip', IP])
    assert '==' in capsys.readouterr().out
    assert run_json(capsys, cmd)
    assert board.writes == []


def test_read_only_app(board):
    app = LLRFApp(f'{IP}:803', conf=board.design.upper(), read_only=True, wait=0, assert_system_bist=False)
    assert app.model.cic_mon.wave_samp_per == 3  # the board's
    for write in (lambda: app.write_reg('chan_keep', 1), lambda: app.reg_write([('wave_samp_per', 0)]),
                  lambda: setattr(app, 'wave_samp_per', 1), app.init_cw_demo):
        with pytest.raises(PermissionError):
            write()
    assert board.writes == []
    LLRFApp(f'{IP}:803', conf=board.design.upper(), wait=0, assert_system_bist=False)
    assert board.writes  # the default is unchanged


def test_info(board, capsys):
    cfg = dsp_config[board.design.upper()]
    step = cfg['NUM_DDS'] / cfg['DEN_DDS']
    h = int(step * (1 << 20))
    rem = cfg['NUM_DDS'] * (1 << 20) - h * cfg['DEN_DDS']
    mult = 4095 // cfg['DEN_DDS']
    board.set(rx_dds_phase_step=h << 12 | rem * mult, rx_dds_modulo=4096 - cfg['DEN_DDS'] * mult)
    rows = {r['item']: r['value'] for r in run_json(capsys, 'info')['info']}
    assert rows['design'] == board.design.upper() and rows['boot self-test'] == 'FAILED'
    assert '(measured)' in rows['DSP clock']
    assert float(rows['RX NCO'].split()[0]) == pytest.approx(step * board.f_dsp, abs=2e-3)


def test_inlk(board, capsys):
    app = status.Board(IP, 803)
    amp = np.zeros(16)
    amp[2] = 10000 * abs(app.model.inlk_gain)
    amp[8] = 10000 * abs(app.model.inlk_tx_gain)
    board.set(inlk_amp_hi=amp, inlk_inlk_mode=[0, 0, 3] + [0] * 13, inlk_permit_mask=0b110, rf_pwr_latch=0b1011,
              arc_permit_raw=0b101)
    cli.run(['inlk', '--ip', IP])
    text = capsys.readouterr().out
    assert "adc1: 'below low' does not trip" in text and "adc2: 'below low'" not in text
    d = run_json(capsys, 'inlk')
    rows = {r['channel']: r for r in d['RF power interlock']}
    assert rows['adc2']['high [cnt]'] == pytest.approx(10000, rel=1e-3)
    assert rows['drv0']['high [cnt]'] == pytest.approx(10000, rel=1e-3)
    assert (rows['adc2']['trips'], rows['adc2']['in use'], rows['adc2']['latch']) == ('above high', 'yes', 'TRIP')
    assert [r['now'] for r in d['arc detectors']] == ['OK', 'ARC', 'OK']


def test_fault_phase_as_rf(board, capsys):
    """The same phase word reads the same in inlk (fault) and rf (now)."""
    words = np.arange(-8, 8) * 7000
    board.set(mon_amp=np.full(16, 5000), mon_phs=words, fault_phs=words)
    now = [r['phase [deg]'] for r in run_json(capsys, 'rf')['RF monitor']]
    fault = [r['fault phase [deg]'] for r in run_json(capsys, 'inlk')['RF power interlock']]
    diff = (np.subtract(now, fault) + 180) % 360 - 180
    assert np.abs(diff).max() < 1e-6


def test_lemp_second_interlock_named(monkeypatch, capsys):
    b = FakeBoard('lemp')
    b.regmap['intlk_intlk_byp'] = dict(base_addr=0x900000, addr_width=0, data_width=8, sign='unsigned', access='rw')
    monkeypatch.setattr(leep.raw.LEEPDevice, '_readrom', lambda dev: b.readrom(dev))
    monkeypatch.setattr(leep.raw.LEEPDevice, '_exchange', lambda dev, a, v=None: b.exchange(dev, a, v))
    cli.run(['inlk', '--ip', IP])
    assert 'second interlock block' in capsys.readouterr().out


@pytest.mark.parametrize('closed', [False, True])
def test_loop_matches_app(board, capsys, closed):
    board.set(loop1_amp_setpoint=12345, loop1_phs_setpoint=-1000, loop1_amp_enable=closed)
    app = status.Board(IP, 803)
    amp, phs, is_closed = app.get_loop_setpoint('loop1')
    rows = {r['item']: r['loop 1'] for r in run_json(capsys, 'loop')['loops']}
    assert is_closed == closed and rows['amplitude loop'] == ('closed' if closed else 'open')
    assert rows['amplitude setpoint [cnt]'] == pytest.approx(amp)
    assert rows['phase setpoint [deg]'] == pytest.approx(phs) and rows['phs_setpoint (register)'] == -1000


def test_timing(board, capsys):
    board.set(evr_ts_valid=1, evr_live_ts_hi=1798500000, evr_live_ts_lo=77, trigger_delay=round(board.f_dsp * 5))
    rows = {r['item']: r['value'] for r in run_json(capsys, 'timing')['timing']}
    assert rows['trigger source'] == 'EVR'
    assert float(rows['trigger delay'].split()[0]) == pytest.approx(5, abs=0.01)
    assert rows['EVR timestamp'].startswith('1798500000 s + 77 ticks (2026-12-')
    assert (rows['event code'] is None) == (board.design == 'lemp')


def test_target(monkeypatch):
    with pytest.raises(CliError, match='no board given'):
        target.resolve()
    assert target.resolve(sn='000042').ip == target.resolve(sn='42').ip == '192.168.19.42'
    assert target.resolve(sn='1A2B').ip is None and target.sn_ip('255') is None
    with pytest.raises(CliError, match='add --ip'):
        target.resolve_ip(sn='1A2B')
    target.save('001A2B', '192.168.19.77')
    assert target.resolve().ip == target.resolve(sn='1a2b').ip == '192.168.19.77'
    monkeypatch.setenv('ULLRF_SN', '61')
    assert target.resolve()[:2] == ('61', '192.168.19.61')
    assert target.resolve(ip='192.168.18.61')[:2] == (None, '192.168.18.61')


def test_hex_serial_number(monkeypatch):
    monkeypatch.setattr(fpga, 'connected', lambda: ['000042', '0xF104', '0x42'])
    for sn in ('0xF104', '0xf104', 'F104', 'f104', '00F104'):
        assert fpga.find_marble(sn) == '0xF104'
    assert fpga.find_marble('42') == '000042' and fpga.find_marble('0x42') == '0x42'
    assert target.sn_ip('0xF104') is None and target.sn_ip('0x42') is None
    monkeypatch.setattr(fpga, 'connected', lambda: ['0x42'])
    with pytest.raises(CliError, match='no Marble with serial number 42'):
        fpga.find_marble('42')


def test_find_marble(monkeypatch):
    monkeypatch.setattr(fpga, 'connected', lambda: ['000042', '00001A2B', '1A2B'])
    assert fpga.find_marble('42') == fpga.find_marble('000042') == '000042'
    assert fpga.find_marble('1A2B') == '1A2B'  # exact
    with pytest.raises(CliError, match='several'):
        fpga.find_marble('1a2b')
    with pytest.raises(CliError, match='connected: 000042'):
        fpga.find_marble('43')
    with pytest.raises(CliError, match='letters and digits'):
        fpga.find_marble('42; exit')


def bit_header(part=fpga.PART):
    data = bytes.fromhex('0009' + '0ff0' * 4 + '000001')
    for key, text in zip('abcd', ('marble_zest_top;UserID=0', part, '2026/12/28', '20:25:45')):
        data += key.encode() + (len(text) + 1).to_bytes(2, 'big') + text.encode() + b'\0'
    return data


@pytest.fixture
def bitfile(tmp_path):
    path = tmp_path / 'marble_zest_top_uspas.0123abcd.bit'
    path.write_bytes(bit_header())
    return path


def test_read_bitfile(bitfile, tmp_path):
    b = fpga.read_bitfile(bitfile)
    assert (b.design, b.git_id, b.part) == ('uspas', '0123abcd', fpga.PART)
    other = tmp_path / 'x.bit'
    other.write_bytes(bit_header('7a100tfgg484'))
    with pytest.raises(CliError, match='not for the Marble'):
        fpga.read_bitfile(other)
    other.write_bytes(b'hello')
    with pytest.raises(CliError, match='not a .bit file'):
        fpga.read_bitfile(other)


def test_program(monkeypatch, bitfile):
    calls, checks = [], []

    class Done:
        returncode, stdout = 0, ''
    monkeypatch.setattr(fpga.shutil, 'which', lambda x: x)
    monkeypatch.setattr(fpga, 'connected', lambda: ['000042', '1A2B'])
    monkeypatch.setattr(fpga.subprocess, 'run', lambda cmd, **kw: calls.append(cmd) or Done)
    monkeypatch.setattr('uspas_llrf.tools.system_test.main', checks.append)
    # asks: without a terminal nothing is programmed
    monkeypatch.setattr('sys.stdin.isatty', lambda: False, raising=False)
    with pytest.raises(CliError, match='--yes'):
        cli.run(['fpga', 'program', '--sn', '42', str(bitfile)])
    with pytest.raises(CliError, match='add --ip'):
        cli.run(['fpga', 'program', '--sn', '1a2b', '--yes', str(bitfile)])
    assert not calls
    cli.run(['fpga', 'program', '--sn', '42', '--yes', str(bitfile)])
    assert calls[0][:3] == ['openocd', '-c', 'adapter serial 000042'] and str(bitfile) in calls[0][-1]
    assert checks == [['192.168.19.42', '--port', '803', '--git-id', '0123abcd']]
    assert len(calls) == 1 and fpga.MARBLE_CFG.is_file()


@pytest.mark.parametrize('usb, saved, error', [
    (['000042'], ('42', None), None),
    (['0xF104'], ('f104', '10.0.0.5'), None),
    (['000042', '000061'], ('42', None), 'several Marbles'),
    (['000061'], ('42', None), 'not the default board 42'),
    ([], ('42', None), 'on USB'),
    (['000042'], None, 'no default serial number'),
    (['000042'], (None, '192.168.19.42'), 'no default serial number'),
])
def test_program_default_board(monkeypatch, capsys, bitfile, usb, saved, error):
    """Without --sn: the default board, only if it is the only one on USB."""
    calls, checks = [], []

    class Done:
        returncode, stdout = 0, ''
    monkeypatch.setattr(fpga.shutil, 'which', lambda x: x)
    monkeypatch.setattr(fpga, 'connected', lambda: usb)
    monkeypatch.setattr(fpga.subprocess, 'run', lambda cmd, **kw: calls.append(cmd) or Done)
    monkeypatch.setattr('uspas_llrf.tools.system_test.main', checks.append)
    if saved:
        target.save(*saved)
    args = ['fpga', 'program', '--yes', str(bitfile)]
    if error:
        with pytest.raises(CliError, match=error):
            cli.run(args)
        assert not calls and not checks
        return
    cli.run(args)
    assert calls[0][2] == f'adapter serial {usb[0]}'
    assert checks[0][0] == (saved[1] or '192.168.19.42')
    assert f'Marble {usb[0]}, {checks[0][0]}' in capsys.readouterr().out


class FakeSerial:
    def __init__(self, *args, **kwargs):
        self.f, self.p, self.reply, self.sets = 460000000, 30, b'', []

    def reset_input_buffer(self):
        pass

    def write(self, data):
        cmd = data.decode()
        assert cmd.endswith('\n')
        name, _, val = cmd.strip().partition(' ')
        if val:
            self.sets.append(cmd.strip())
            setattr(self, name, int(val))
        self.reply = b'OK\n' if val else {'f?': f'f = {self.f} Hz\n', 'p?': f'p = {self.p}\n'}[name].encode()

    def readline(self):
        return self.reply

    def close(self):
        pass


def test_clock_box(monkeypatch, capsys):
    ser = FakeSerial()
    monkeypatch.setattr(clock_box.serial, 'Serial', lambda *a, **k: ser)
    cli.run(['util', 'clock_box', '--port', '/dev/x'])
    assert '460.000000 MHz, power level 30' in capsys.readouterr().out and not ser.sets
    cli.run(['util', 'clock_box', '--port', '/dev/x', '--design', 'alsu', '--power', '20'])
    assert ser.sets == ['f 458700000', 'p 20']
    with pytest.raises(SystemExit, match='outside'):
        cli.run(['util', 'clock_box', '--port', '/dev/x', '--power', '64'])
