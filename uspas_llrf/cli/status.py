"""The status commands: rf, inlk, bsp, loop, info, timing. They only read
(LLRFApp(read_only=True)), so they are safe beside a running IOC or
dashboard, and they work when the boot self-test failed.

Each returns a list of Table. A register the board's bitstream does not have
reads None and is shown as '-'.
"""
import re
import subprocess
import time
from collections import namedtuple
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from uspas_llrf_core.regmap import DacDriveSel, InlkFaultMode, WaveTrigSel

from uspas_llrf.app.app import LLRFApp
from uspas_llrf.app.board import design_conf
from uspas_llrf.cli.target import CliError

# rows: lists of values, one per column; notes: lines printed below the table
Table = namedtuple('Table', 'name columns rows notes', defaults=[()])

MODES = {InlkFaultMode.LoLo: 'below low', InlkFaultMode.LoHi: 'between',
         InlkFaultMode.HiLo: 'outside', InlkFaultMode.HiHi: 'above high'}
DAC_DRIVE = {DacDriveSel.I0Q0: 'DAC0 = drive 0 I, DAC1 = drive 0 Q', DacDriveSel.I1Q1: 'DAC0 = drive 1 I, DAC1 = drive 1 Q',
             DacDriveSel.I0I1: 'DAC0 = drive 0 I, DAC1 = drive 1 I', DacDriveSel.Q0Q1: 'DAC0 = drive 0 Q, DAC1 = drive 1 Q'}
DSP_CLK = 3  # index in zest_frequencies
FCNT_MHZ = 125 / (1 << 16)  # frequency counters: gate of 2**16 cycles of 125 MHz


class Board(LLRFApp):
    """The board at ip:port, read only, with its design's calibration."""

    def __init__(self, ip, port, timeout=5.0):
        addr = f'{ip}:{port}'
        t_end = time.monotonic() + timeout
        while True:  # the first packets may wait for ARP
            try:
                conf = design_conf(self.device(addr))
                self.conf_name = conf
                super().__init__(addr, conf=conf, read_only=True, timeout=0.5, wait=0, assert_system_bist=False)
                return
            except (OSError, RuntimeError) as e:
                if time.monotonic() >= t_end:
                    raise CliError(f'no answer from {addr} within {timeout:g} s ({type(e).__name__}); is the board '
                                   'programmed, and is this computer on its network?')
            except ValueError as e:
                raise CliError(str(e))
            time.sleep(0.3)

    @staticmethod
    def device(addr):
        from leep.raw import LEEPDevice
        return LEEPDevice(addr, timeout=0.5)

    def regs(self, *names):
        """{name: value} in one read; None for registers the map lacks."""
        have = [n for n in names if n in self.regmap]
        vals = dict(zip(have, self.reg_read(have))) if have else {}
        return {n: vals.get(n) for n in names}

    def dsp_mhz(self):
        """(DSP clock [MHz], whether it is measured): the firmware's counter,
        or the design's nominal clock if that is implausible."""
        nominal = self.fs / 1e6
        try:
            f = float(self.get_bsp_info().data[0]['zest_status']['zest_frequencies'][DSP_CLK]) * FCNT_MHZ
        except (KeyError, RuntimeError, ValueError, IndexError):
            f = 0.0
        return (f, True) if abs(f / nominal - 1) < 0.05 else (nominal, False)


def u32(v):
    return int(v) & 0xffffffff


def scaled(v, scale):
    return None if v is None else float(v) * scale


def bit(v, n=0):
    return None if v is None else (int(v) >> n) & 1


def words(value, texts):
    """texts[value], or None for a register that is missing."""
    return None if value is None else texts[value]


OK = ('TRIP', 'OK')
YES = ('no', 'yes')
ON = ('off', 'on')


def bist(b):
    return 'passed' if bit(b.regs('system_bist_pass')['system_bist_pass']) else 'FAILED'


def nco_mhz(step, modulo, f_clk):
    """Output of a DDS with a 20 + 12-bit phase step and modulo."""
    step = u32(step)
    return ((step >> 12) + (step & 0xfff) / (4096 - int(modulo))) / (1 << 20) * f_clk


def commit_date(git_id):
    """When the commit was made (this computer's time zone), from the checkout
    this package is in; None if that has no such commit, or there is no git.
    The bitstream holds its git ID but no build time."""
    if not re.fullmatch('[0-9a-f]{8,40}', git_id):
        return None
    cmd = ['git', '-C', str(Path(__file__).parent), 'show', '-s', '--format=%cd',
           '--date=format-local:%Y-%m-%d %H:%M', git_id + '^{commit}']
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() or None if r.returncode == 0 else None


def info(b, boot_log=False):
    f_dsp, measured = b.dsp_mhz()
    r = b.regs(*[f'{x}_dds_{y}' for x in ('rx', 'tx') for y in ('phase_step', 'modulo', 'phase_shift')])
    date = commit_date(b.codehash)
    rows = [['design', b.conf_name],
            ['git ID', b.codehash + (f', committed {date}' if date else '')],
            ['boot self-test', bist(b)],
            ['DSP clock', f"{f_dsp:.3f} MHz ({'measured' if measured else 'NOT measured, nominal'})"]]
    for x, f_clk in (('rx', f_dsp), ('tx', 2 * f_dsp)):
        if r[f'{x}_dds_phase_step'] is not None:
            f = nco_mhz(r[f'{x}_dds_phase_step'], r[f'{x}_dds_modulo'], f_clk)
            phs = int(r[f'{x}_dds_phase_shift']) * 360 / (1 << 19)
            rows.append([f'{x.upper()} NCO', f'{f:.6f} MHz, phase {phs:.3f} deg'])
    tables = [Table('info', ['item', 'value'], rows)]
    if boot_log:
        from uspas_llrf.tools.boot_log import read_boot_log
        log = read_boot_log(b)
        tables.append(Table('boot log', ['line'], [[x] for x in log.text.splitlines()]))
    return tables


def rf(b):
    df = b.get_rfmon()
    chans = [[ch, float(df.loc[ch, 'Amp [cnt]']), float(df.loc[ch, 'Phs [deg]'])] for ch in b.signals]
    f_dsp, _ = b.dsp_mhz()
    rows = []
    for n in range(b.n_dac):
        r = b.regs(f'drv{n}_pulse_mode', f'soft_drive{n}_enable', f'drv{n}_enable_out', f'loop{n}_pulse_start',
                   f'loop{n}_pulse_high_len', f'loop{n}_pulse_res_shift')
        mode, soft, out, start, length, shift = r.values()
        rows.append([f'drive {n}', words(mode, ('CW', 'pulsed')), words(soft, ON), words(out, ON),
                     None if start is None else u32(start) / f_dsp, None if length is None else u32(length) / f_dsp, shift])
    sel = b.regs('dac_drive_sel')['dac_drive_sel']
    return [Table('RF monitor', ['channel', 'amplitude [cnt]', 'phase [deg]'], chans),
            Table('drive', ['drive', 'mode', 'software enable', 'output', 'pulse start [us]', 'pulse length [us]',
                            'pulse_res_shift'], rows, [] if sel is None else [DAC_DRIVE[int(sel)]])]


def inlk(b):
    r = b.regs('mon_amp', 'inlk_amp_lo', 'inlk_amp_hi', 'inlk_inlk_mode', 'fault_amp', 'fault_phs',
               'rf_pwr_status', 'rf_pwr_latch', 'rf_pwr_first_fault_status', 'inlk_permit_mask')
    cgains = [b.model.inlk_gain] * b.n_adc + [b.model.inlk_tx_gain] * b.n_dac
    gains = np.abs(cgains).tolist()

    def phase(v, gain):
        """A 17-bit phase [deg] at the ADC or drive, as in rf."""
        return None if v is None else float(np.angle(np.exp(2j * np.pi * v / (1 << 17)) / gain, deg=True))

    def at(name, ch):
        return None if r[name] is None else int(r[name][ch])
    rows, notes = [], []
    for ch, (sig, g) in enumerate(zip(b.signals, gains)):
        mode, used = at('inlk_inlk_mode', ch), bit(r['inlk_permit_mask'], ch)
        rows.append([sig, scaled(at('mon_amp', ch), 1 / g), scaled(at('inlk_amp_lo', ch), 1 / g),
                     scaled(at('inlk_amp_hi', ch), 1 / g), words(mode, MODES), words(used, YES),
                     words(bit(r['rf_pwr_status'], ch), OK), words(bit(r['rf_pwr_latch'], ch), OK),
                     words(bit(r['rf_pwr_first_fault_status'], ch), OK), scaled(at('fault_amp', ch), 1 / g),
                     phase(at('fault_phs', ch), cgains[ch])])
        if used and mode == InlkFaultMode.LoLo:
            notes.append(f"{sig}: 'below low' does not trip on high power")
    if 'intlk_intlk_byp' in b.regmap:
        notes.append("This design has a second interlock block (registers intlk_*), which is not shown here.")
    a = b.regs('arc_permit_raw', 'arc_permit_latch', 'arc_permit_mask')
    arcs = [[f'arc{n}', words(bit(a['arc_permit_raw'], n), ('ARC', 'OK')), words(bit(a['arc_permit_latch'], n), OK),
             words(bit(a['arc_permit_mask'], n), YES)] for n in range(3)]
    names = {'rf_pwr_permit_sum': 'RF power interlock', 'arc_permit_sum': 'arc interlock',
             'fast_permit_out': 'fast permit output', 'hpa_permit_out': 'amplifier permit output',
             'drive_permit_in': 'external drive permit', 'slow_permit_in': 'external slow permit',
             'ext_permit_bypass': 'external permits bypassed', 'drive_permit_out': 'drive permit (result)',
             **{f'drv{n}_permit_bypass': f'drive {n} ignores all permits' for n in range(b.n_dac)}}
    permits = [[text, words(bit(v), YES if n.endswith('_bypass') else ('NO', 'yes')), n]
               for (n, v), text in zip(b.regs(*names).items(), names.values())]
    return [Table('RF power interlock', ['channel', 'amplitude [cnt]', 'low [cnt]', 'high [cnt]', 'trips', 'in use',
                                         'now', 'latch', 'first fault', 'fault amp [cnt]', 'fault phase [deg]'], rows, notes),
            Table('arc detectors', ['detector', 'now', 'latch', 'in use'], arcs),
            Table('permits', ['permit', 'state', 'register'], permits)]


def bsp(b):
    from uspas_llrf.app.dash import format_bsp_records
    records = format_bsp_records(b.get_bsp_info())
    return [Table('board', ['component', 'parameter', 'value'],
                  [[f"{r['Category']} {r['Component']}", r['Parameter'], r['Value']] for r in records])]


def loop(b):
    rows = {}
    f_dsp, _ = b.dsp_mhz()
    for n in range(b.n_dac):
        p = f'loop{n}_'
        names = ['adc_chan', 'amp_enable', 'phs_enable', 'amp_reset', 'phs_reset', 'amp_setpoint', 'phs_setpoint',
                 'max_amp_setpoint', 'Kp_amp', 'Ki_amp', 'Kp_phs', 'Ki_phs', 'amp_err', 'phs_err', 'pi_hold']
        r = {k[len(p):]: v for k, v in b.regs(*[p + x for x in names]).items()}
        sync = n == 1 and bit(b.regs('loop1_phs_setpoint_sync')['loop1_phs_setpoint_sync'])
        closed = bool(r['amp_enable'])
        gain = abs(b.model.rx.gain) if closed else 1 / abs(b.model.tx.gain)
        col = {'input': f"adc{int(r['adc_chan'])}",
               'amplitude loop': 'closed' if closed else 'open',
               'phase loop': 'closed' if r['phs_enable'] else 'open',
               'amplitude reset': words(bit(r['amp_reset']), ON), 'phase reset': words(bit(r['phs_reset']), ON),
               'amplitude setpoint [cnt]': float(r['amp_setpoint']) / gain,
               'amplitude setpoint is': 'at the ADC' if closed else 'at the DAC',
               'phase setpoint [deg]': float(r['phs_setpoint']) * 360 / (1 << 18),
               'phase setpoint is': 'added to loop 0 with its ramp' if sync else 'its own',
               'PI hold after pulse start [us]': None if r['pi_hold'] is None else int(r['pi_hold']) / f_dsp}
        for x in ('amp_setpoint', 'phs_setpoint', 'max_amp_setpoint', 'Kp_amp', 'Ki_amp', 'Kp_phs', 'Ki_phs',
                  'amp_err', 'phs_err'):
            col[f'{x} (register)'] = None if r[x] is None else int(r[x])
        for k, v in col.items():
            rows.setdefault(k, []).append(v)
    return [Table('loops', ['item', *[f'loop {n}' for n in range(b.n_dac)]], [[k, *v] for k, v in rows.items()],
                  ['The amplitude setpoint is the field, in counts at the ADC, if the loop is closed; the drive, in counts '
                   'at the DAC, if it is open.'])]


def timing(b):
    f_dsp, _ = b.dsp_mhz()
    r = b.regs('wave_trig_sel', 'trigger_delay', 'int_trigger_period', 'buf_delay', 'trig_count', 'evcode',
               'evr_oc_delay', 'evr_evcnt', 'evr_ts_valid', 'evr_live_ts_lo', 'evr_live_ts_hi', 'evr_hb_valid',
               'evr_pps_valid', 'evr_oc_valid', 'gt_refclk_frequency', 'gt_rx_clk_frequency', 'event_sel',
               'trig_acc_delay', 'trig_stb_delay')

    def us(name):
        return None if r[name] is None else f'{u32(r[name]) / f_dsp:.3f} us'

    def num(name):
        return None if r[name] is None else u32(r[name])

    def mhz(name):
        return None if r[name] is None else f'{u32(r[name]) * FCNT_MHZ:.3f} MHz'
    sel = r['wave_trig_sel']
    rows = [['trigger source', None if sel is None else
             WaveTrigSel(int(sel)).name if int(sel) in list(WaveTrigSel) else f'unknown ({int(sel)})'],
            ['trigger delay', us('trigger_delay')], ['internal trigger period', us('int_trigger_period')],
            ['buffer delay', us('buf_delay')], ['trigger count', num('trig_count')],
            ['event code', num('evcode')], ['event count', num('evr_evcnt')],
            ['output clock delay (register)', num('evr_oc_delay')]]
    if r['event_sel'] is not None:  # LEMP
        rows += [['event selected', num('event_sel')], ['EVR trigger delay, accelerate', us('trig_acc_delay')],
                 ['EVR trigger delay, standby', us('trig_stb_delay')]]
    valid = bit(r['evr_ts_valid'])
    rows.append(['EVR timestamp valid', words(valid, ('NO', 'yes'))])
    ts = None
    if valid and r['evr_live_ts_hi'] is not None:
        sec = u32(r['evr_live_ts_hi'])
        ts = f"{sec} s + {num('evr_live_ts_lo')} ticks ({datetime.fromtimestamp(sec, timezone.utc):%Y-%m-%d %H:%M:%S} UTC)"
    rows.append(['EVR timestamp', ts])
    rows += [[text, words(bit(r[n]), ('NO', 'yes'))] for text, n in (
        ('heartbeat valid', 'evr_hb_valid'), ('PPS valid', 'evr_pps_valid'), ('output clock valid', 'evr_oc_valid'))]
    rows += [['timing link reference', mhz('gt_refclk_frequency')], ['timing link receive clock', mhz('gt_rx_clk_frequency')]]
    return [Table('timing', ['item', 'value'], rows)]


def cell(v):
    if v is None:
        return '-'
    if isinstance(v, (float, np.floating)):
        return f'{v:.3f}' if abs(v) < 100 else f'{v:.1f}'
    return str(v)


def to_text(tables):
    out = []
    for t in tables:
        rows = [t.columns, *[[cell(v) for v in r] for r in t.rows]]
        width = [max(len(r[c]) for r in rows) for c in range(len(t.columns))]
        out.append(f'== {t.name} ==')
        for r in rows:
            out.append('  '.join(v.ljust(w) for v, w in zip(r, width)).rstrip())
        out += [f'* {n}' for n in t.notes]
        out.append('')
    return '\n'.join(out).rstrip()


def to_dict(tables):
    """For JSON: {table: [{column: value}]}, NumPy scalars as Python's."""
    return {t.name: [{c: v.item() if isinstance(v, np.generic) else v for c, v in zip(t.columns, r)}
                     for r in t.rows] for t in tables}
