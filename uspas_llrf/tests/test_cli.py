"""ullrf_cli without hardware: the status commands on a fake board with each
design's register map, the choice of the board, the .bit file check and the
clock_box protocol."""
import json
import subprocess

import leep.raw
import numpy as np
import pytest

from uspas_llrf import cli, dsp_config
from uspas_llrf.app.app import LLRFApp
from uspas_llrf.app.bsp import MarbleDevInfo
from uspas_llrf.cli import fpga, status, target
from uspas_llrf.cli.target import CliError
from uspas_llrf.tools import ci_bitfiles, clock_box, system_test
from uspas_llrf.tools.boot_log import BootLog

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


def test_commit_date(tmp_path, monkeypatch, capsys):
    """The commit's date if the checkout has the commit, else only the git ID."""
    def git(*args):
        return subprocess.run(['git', '-C', str(tmp_path), '-c', 'user.name=t', '-c', 'user.email=t@example.com',
                               '-c', 'commit.gpgsign=false', *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    monkeypatch.setenv('GIT_COMMITTER_DATE', '2027-01-01T08:20:00+0000')
    monkeypatch.setenv('TZ', 'America/Los_Angeles')
    monkeypatch.setattr(status, '__file__', str(tmp_path / 'status.py'))
    git('init')
    git('commit', '--allow-empty', '-m', 'x')
    sha = git('rev-parse', 'HEAD')
    assert status.commit_date(sha) == '2027-01-01 00:20'
    assert status.commit_date('1234abcd' * 5) is None and status.commit_date('--help') is None
    with monkeypatch.context() as m:
        m.setenv('PATH', '')
        assert status.commit_date(sha) is None  # no git

    b = FakeBoard('uspas')
    monkeypatch.setattr(leep.raw.LEEPDevice, '_readrom', lambda dev: b.readrom(dev))
    monkeypatch.setattr(leep.raw.LEEPDevice, '_exchange', lambda dev, a, v=None: b.exchange(dev, a, v))
    for date, want in ((None, '1234abcd' * 5), ('2027-01-01 00:20', '1234abcd' * 5 + ', committed 2027-01-01 00:20')):
        monkeypatch.setattr(status, 'commit_date', lambda git_id, date=date: date)
        rows = {r['item']: r['value'] for r in run_json(capsys, 'info')['info']}
        assert rows['git ID'] == want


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


@pytest.mark.parametrize('loop', ['loop0', 'loop1'])
@pytest.mark.parametrize('close', [False, True])
def test_setpoint_changes_in_reset(board, loop, close):
    """Closing or opening a loop: its setpoints change only while the PI is
    enabled and in reset (drive zero), so neither value acts in the other
    state; the phase loop opens before the amplitude loop. Opening switches
    the amplitude modulation off, also in reset; closing leaves it."""
    app = LLRFApp(f'{IP}:803', conf=board.design.upper(), wait=0, assert_system_bist=False)
    names = {info['base_addr']: name for name, info in board.regmap.items()}
    state = {f'{loop}_{x}': int(not close) for x in ('amp_enable', 'phs_enable')}
    state.update({f'{loop}_{x}': 0 for x in ('amp_reset', 'phs_reset')})
    mod = {f'{loop}_{x}': 1 for x in ('amp_mod_enable', 'phs_mod_enable', 'amp_sin_enable', 'phs_sin_enable')}
    board.set(**state, **mod)
    board.writes.clear()
    (app.close_loop if close else app.open_loop)(loop, 3000, 45)
    seen = []
    for addr, val in board.writes:
        name = names[addr]
        seen.append(name)
        board.mem[addr] = int(val)
        if name in state:
            state[name] = int(val)
        else:
            assert all(state.values()), (name, state)
    assert {f'{loop}_amp_setpoint', f'{loop}_phs_setpoint'} < set(seen)
    assert state == {f'{loop}_amp_enable': close, f'{loop}_phs_enable': close,
                     f'{loop}_amp_reset': 0, f'{loop}_phs_reset': 0}
    assert close or seen.index(f'{loop}_phs_enable') < seen.index(f'{loop}_amp_enable')
    assert {x for x in mod if not app.read_reg(x)} == (
        set() if close else {f'{loop}_amp_mod_enable', f'{loop}_amp_sin_enable'})
    amp, phs, closed = app.get_loop_setpoint(loop)
    assert abs(amp - 3000) < 2 and abs(phs - 45) < 0.01 and closed == close


@pytest.mark.parametrize('was_closed', [False, True])
def test_init_loop_holds_drive(board, was_closed):
    """init_loop(close_loop=True) on an open loop: enabled and in reset before
    the closed-loop setpoint is written, until close_loop(); a closed loop is
    not interrupted; close_loop=False touches neither."""
    app = LLRFApp(f'{IP}:803', conf=board.design.upper(), wait=0, assert_system_bist=False)
    names = {info['base_addr']: name for name, info in board.regmap.items()}
    ctl = [f'loop0_{x}' for x in ('amp_reset', 'phs_reset', 'amp_enable', 'phs_enable')]
    closed = [0, 0, 1, 1]

    def run(call):
        board.writes.clear()
        call()
        for addr, val in board.writes:
            board.mem[addr] = int(val)
        return [names[addr] for addr, _ in board.writes]
    board.set(**dict(zip(ctl, closed if was_closed else [0] * 4)))
    order = run(lambda: app.init_loop('loop0', close_loop=True, amp_setp_adc=3000))
    if was_closed:
        assert not set(ctl) & set(order)
    else:
        assert max(map(order.index, ctl)) < order.index('loop0_amp_setpoint')
        assert app.reg_read(ctl) == [1, 1, 1, 1]
    amp, _, is_closed = app.get_loop_setpoint('loop0')
    assert is_closed and abs(amp - 3000) < 2
    run(lambda: app.close_loop('loop0'))
    assert app.reg_read(ctl) == closed
    run(lambda: app.open_loop('loop0'))
    assert not set(ctl) & set(run(lambda: app.init_loop('loop0', amp_setp_adc=3000)))


def test_timing(board, capsys):
    board.set(evr_ts_valid=1, evr_live_ts_hi=1798500000, evr_live_ts_lo=77, trigger_delay=round(board.f_dsp * 5))
    rows = {r['item']: r['value'] for r in run_json(capsys, 'timing')['timing']}
    assert rows['trigger source'] == 'EVR'
    assert float(rows['trigger delay'].split()[0]) == pytest.approx(5, abs=0.01)
    assert rows['EVR timestamp'].startswith('1798500000 s + 77 ticks (2026-12-')
    assert (rows['event code'] is None) == (board.design == 'lemp')


def test_reg_dump(board, capsys):
    """Every register, also signed arrays (leep 1.0.3's dump stops there)
    and those that can only be written."""
    board.set(loop0_phs_setpoint=-1000, inlk_amp_hi=np.arange(16))
    board.regmap['wo'] = dict(base_addr=0x900000, addr_width=6, data_width=8, sign='unsigned', access='w')
    board.regmap['__metadata__'] = {}
    d = run_json(capsys, 'reg', 'dump')
    assert set(d) == set(board.regmap) - {'__metadata__'}
    assert d['loop0_phs_setpoint'] == [-1000] and d['inlk_amp_hi'] == list(range(8)) and d['wo'] is None
    assert any(i.get('sign') == 'signed' and i['addr_width'] for i in board.regmap.values() if i)
    cli.run(['reg', 'dump', '--ip', IP])
    out = capsys.readouterr().out
    assert '-1000 (0x3fc18)' in out and '0 1 2 3 4 5 6 7 ... (16 entries)' in out and 'write only' in out
    cli.run(['reg', 'dump', 'INLK_amp', '--full', '--ip', IP])
    out = capsys.readouterr().out
    assert '+8: 8 9 10 11 12 13 14 15' in out and 'loop0' not in out
    assert board.writes == []


def test_reg_read_write(board, capsys):
    exchange, info = board.exchange, board.regmap

    def store(dev, addrs, values=None):  # writes change the memory
        ret = exchange(dev, addrs, values)
        board.mem.update({a: int(v) for a, v in zip(addrs, values) if v is not None})
        return ret
    board.exchange = store
    cli.run(['reg', 'loop0_phs_setpoint=-1000', 'inlk_amp_hi+2=0x10,17', 'loop0_phs_setpoint', '--ip', IP])
    assert board.writes == [(info['loop0_phs_setpoint']['base_addr'], 0xfffffc18),
                            (info['inlk_amp_hi']['base_addr'] + 2, 16), (info['inlk_amp_hi']['base_addr'] + 3, 17)]
    out = capsys.readouterr().out
    assert out.count('loop0_phs_setpoint  -1000 (0x3fc18)') == 2 and '+2: 16 17' in out
    assert run_json(capsys, 'reg', 'inlk_amp_hi+1:3') == {'inlk_amp_hi+1': [0, 16, 17]}
    cli.run(['reg', 'loop0_phs_setpoint=0x3ffff', '--ip', IP])  # its bits
    assert 'loop0_phs_setpoint  -1 (0x3ffff)' in capsys.readouterr().out


@pytest.mark.parametrize('arg, error', [('dump', 'while reading .* and others'), ('dsp_tag', 'while reading dsp_tag'),
                                        ('dsp_tag=1', 'while writing dsp_tag .*may or may not')])
def test_reg_no_answer(board, arg, error):
    """The board stops answering after the connection."""
    def exchange(*_):
        raise TimeoutError('timed out')
    board.exchange = exchange
    with pytest.raises(CliError, match=error):
        cli.run(['reg', arg, '--ip', IP])


@pytest.mark.parametrize('arg, error', [
    ('loop0_phs_setpoin=1', 'similar: loop0_phs_setpoint'), ('phs_setpoint', 'similar: loop0_phs_setpoint'),
    ('loop0_phs_setpoint=131072', 'outside -131072 to 131071'), ('dsp_tag=-1', 'outside 0 to 255'),
    ('dsp_tag=1.5', 'not a whole number'), ('dsp_tag=', 'not a whole number'), ('dsp_tag+1=1', 'one entry'),
    ('inlk_amp_hi+15=1,2', '16 entries'), ('trig_count=1', 'read only'), ('0x11000=1', 'no register'),
    ('dsp_tag:1=1', 'only for reading'), ('dsp tag=1', 'expected NAME')])
def test_reg_refuses(board, arg, error):
    """Nothing is written if any argument is wrong."""
    with pytest.raises(CliError, match=error):
        cli.run(['reg', 'dsp_tag=3', arg, '--ip', IP])
    assert board.writes == []


def test_app_without_bist(board):
    """assert_system_bist=False also connects to a board whose self-test
    failed, with the default wait."""
    board.set(system_bist_pass=0, bsp_info_buf=np.ones(4, dtype=int))
    kw = dict(conf=board.design.upper(), read_only=True, wait=0.1)
    LLRFApp(f'{IP}:803', assert_system_bist=False, **kw)
    with pytest.raises(TimeoutError, match='self-test not passed'):
        LLRFApp(f'{IP}:803', **kw)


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
    (['000061'], (None, '192.168.18.61'), 'target --sn 000061 --ip 192.168.18.61'),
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


def test_target_address_only(monkeypatch, capsys):
    """Saving only an address says what 'fpga program' also needs."""
    monkeypatch.setattr(fpga, 'connected', lambda: ['000061'])
    hint = 'ullrf_cli fpga target --sn 000061 --ip 192.168.18.61'
    cli.run(['fpga', 'target', '--ip', '192.168.18.61'])
    assert hint in capsys.readouterr().out
    cli.run(hint.split()[1:])
    out = capsys.readouterr().out
    assert 'serial number 000061, address 192.168.18.61' in out and 'needs' not in out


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


@pytest.mark.parametrize('cmd', cli.TOOLS, ids=' '.join)
def test_tool_usage(capsys, cmd):
    with pytest.raises(SystemExit):
        cli.run([*cmd, '--help'])
    assert capsys.readouterr().out.startswith(f"usage: ullrf_cli {' '.join(cmd)} [-h]")


@pytest.mark.parametrize('args, designs', [
    ('19610', None), ('19610 --designs alsu awa', ['alsu', 'awa']), ('--designs alsu awa 19610', ['alsu', 'awa']),
    ('--designs alsu 19610 --dest /x', ['alsu']), ('--designs alsu --dest /x 19610', ['alsu'])])
def test_ci_bitfile_args(args, designs):
    a = ci_bitfiles.parse_args(args.split())
    assert (a.pipeline, a.designs) == (19610, designs)


def test_ci_bitfile_needs_pipeline(capsys):
    with pytest.raises(SystemExit):
        ci_bitfiles.parse_args(['--designs', 'alsu'])
    assert 'required: PIPELINE' in capsys.readouterr().err


@pytest.mark.parametrize('evr, bist, message', [
    ('PASS', 1, None), ('FAIL', 0, 'failed at EVR Init (no link'), (None, 0, 'not within 0 s')])
def test_system_test_self_test(monkeypatch, capsys, evr, bist, message):
    """A failed boot step ends the wait; without one in the log, the timeout does."""
    class Dev:
        codehash = 'a4b7719b' * 5

        def reg_read(self, names):
            return [bist]
    log = '==== LLRF Init         ==== : PASS.\n' + (f'==== EVR Init          ==== : {evr}.\n' if evr else '')
    monkeypatch.setattr(system_test, 'ping', lambda ip: True)
    monkeypatch.setattr(system_test.leep, 'open', lambda addr: Dev())
    monkeypatch.setattr(system_test, 'read_boot_log', lambda dev: BootLog(log, len(log), len(log), 4096))
    monkeypatch.setattr(system_test.time, 'sleep', lambda s: pytest.fail('waited after a final result'))
    args = [IP, '--git-id', 'a4b7719b', '--timeout', '60' if evr else '0']
    if message is None:
        system_test.main(args)
        assert 'system test passed' in capsys.readouterr().out
    else:
        with pytest.raises(SystemExit):
            system_test.main(args)
        assert message in capsys.readouterr().out
