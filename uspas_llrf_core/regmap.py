"""llrf_shell register map: declaration, address allocation and generated
outputs (plan §2.4). Replaces newad for llrf_shell; the declaration classes
and the allocation are in regdecl.py, shared with marble_bsp's map
(platform/marble_zest/bsp/bsp_regmap.py).

The base map is base_regs() (rw registers), base_status() (status words),
base_blocks() (readback windows) and base_aliases(). A design extends the
registers in designs/<d>/design.py, which defines design(rm) returning the
register list; rm is this module. The design also selects what the map
has (plan step 19b): the platform blocks outside llrf_core (PLATFORM, from
PLATFORM_BLOCKS; BASE_PLATFORM by default) and the raw ADC buffers
(RAW_ADC_BUF). This module is the single source of register facts:
besides the generated outputs below, the model's boot-time registers
(init_registers(), LLRFShell) and the register encodings (WaveTrigSel,
DacDriveSel, InlkFaultMode) come from here.

Outputs, written by the command line below:
- llrf_core_cfg_pkg.sv: the core's configuration, N_ADC, N_DRIVE and
  RAW_ADC_BUF, which llrf_core_pkg.sv imports;
- llrf_shell_regmap_pkg.sv: cfg_<domain>_t and status_<domain>_t structs,
  ADDR_* constants, MAP_SIG_BUF_AW, MAP_MOD_AW, MAP_FF_AW, MAP_CBUF_AW and
  MAP_DSP_STATUS_ADDR
  (slot 0 of the dsp status bank, axil_lb_bridge's prefill address). The
  registers of a block instance form one field of the block's config type,
  cfg_<domain>.<inst> of type <inst>_cfg_t (llrf_core_pkg.sv, or
  llrf_shell_pkg.sv for the shell's own blocks), or an array of them for
  indexed registers. Every domain has its cfg_<domain>_t, a placeholder bit
  when it has no register, so llrf_core's ports do not depend on the design;
- llrf_shell_regs.sv: register storage and decode, the readback mirror, the
  status banks, the write strobes of writable windows (modulation and
  feed-forward tables)
  and the readback mux over every window. Its ports are those of the full
  base map, so llrf_core's connections do not depend on the selection: a
  window the map leaves out keeps its port, unused;
- llrf_shell.json: the whole register map (leep schema).

rw register addresses are allocated as newad did (newad.py -l -m -w 17
-b 0x11000): largest tables first, then by name.

This module uses the standard library only: the design build runs it as a
script, without importing the uspas_llrf_core package.
"""
import argparse
import dataclasses
import json
import os
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path

try:
    from . import regdecl
except ImportError:  # run as a script (the design build): regdecl.py is next to it
    import regdecl

# register domain -> localbus copy in llrf_shell (data_xdomain from lb_clk)
DOMAINS = {'lb': 'lb', 'dsp': 'lb_dsp', 'dac': 'lb_dac', 'evr': 'lb_evr'}
LB_HI = regdecl.LB_HI
RW_BASE = 0x11000    # rw register window, mirrored for readback
MIRROR_MAX_AW = regdecl.MIRROR_MAX_AW
N_DRIVE = 2          # feedback loops (llrf_core_cfg_pkg.sv)
N_ADC = 8            # receive channels (llrf_core_cfg_pkg.sv)
SIG_BUF_AW = 11      # signal buffer depth 2^SIG_BUF_AW (D1); designs may override
SIG_BUF_BASE = 0x12000
MOD_AW = 14          # modulation table depth 2^MOD_AW (loop_ctrl)
MOD_BASE = 0x20000   # amplitude and phase tables of each loop (§1.1)
FF_AW = 12           # feed-forward table depth 2^FF_AW (loop_ctrl, D45)
FF_BASE = 0x08000    # amplitude and phase feed-forward tables of each loop (D45)
DSP_STATUS_BASE = 0x20  # the dsp_clk status bank; a read of slot 0 prefills it (axil_lb_bridge)
CBUF_BASE = 0x30000
CBUF_AW = 16          # circle buffer depth 2^CBUF_AW per bank; designs and gen --cbuf-aw may lower it
CBUF_MAX_AW = ((1 << (LB_HI + 1)) - CBUF_BASE).bit_length() - 1  # the window ends at the segment's top
DESIGNS_DIR = Path(__file__).resolve().parents[1] / 'designs'

# Renames and additions against the step-1 baseline JSON; test_regmap_compat
# allows exactly these differences (plan §2.4.1).
RENAMES = {
    'arc_test_arc_dev': ['arc_test_mask', 'arc_test_stb'],                # D18, step 3
    'pulse_modes': ['drv0_pulse_mode', 'drv1_pulse_mode'],                # D11, step 7c
    'soft_drive_enable': ['soft_drive0_enable', 'soft_drive1_enable'],    # D11, step 7c
    'evg_permit_out': ['drv0_enable_out', 'drv1_enable_out'],             # D41, 19e
    'lut0_len': ['loop0_mod_len'],                                        # pip-ii, step 7d
    'lut1_len': ['loop1_mod_len'],
    'pulse_res_shift': ['loop0_pulse_res_shift', 'loop1_pulse_res_shift'],
    'pulse_modulation_enable': ['loop0_amp_mod_enable', 'loop1_amp_mod_enable'],
    'pulse0_lut': ['loop0_amp_mod'],
    'pulse1_lut': ['loop1_amp_mod'],
    # network analyzer -> each loop's sinusoidal modulation, step 13 (D32)
    **{f'ntw_{old}': [f'loop{n}_{new}' for n in range(2)] for old, new in (
        ('lo_amp', 'sin_amplitude'), ('modulo', 'sin_modulo'), ('phase_step_h', 'sin_phase_step_h'),
        ('phase_step_l', 'sin_phase_step_l'), ('amp_enable', 'amp_sin_enable'), ('phs_enable', 'phs_sin_enable'))},
}
ADDITIONS = ['arc_testing',                                               # D18, step 3
             *[f'loop{n}_{x}' for n in range(2) for x in ('phs_mod', 'phs_mod_enable')],  # step 7d
             'buf_delay',                                                 # LEMP, step 8
             *[f'loop{n}_{x}_setpoint_mod' for n in range(2) for x in ('amp', 'phs')],
             *[f'loop{n}_{x}_ff' for n in range(2) for x in ('amp', 'phs')]]  # D45
# registers whose data_width changed on purpose: name -> new width
WIDTH_CHANGES = {f'loop{n}_pulse_{f}': 32 for n in range(2) for f in ('start', 'high_len')}  # step 7d
REMOVALS = ['iq_buf',                     # 2K designs: only LEMP keeps it (D1), step 7b
            'dac0_raw_out', 'dac1_raw_out',  # awa: zero-valued buffers retired (§1.3), step 7b
            # ntw status words; their slots hold the loops' modulated setpoints, step 13
            'amp_setpoint_ntw', 'phs_setpoint_ntw', 'ntw_cos_debug', 'ntw_phase_debug']


class WaveTrigSel(IntEnum):
    Internal = 0
    External = 1
    Software = 2
    EVR = 3
    Always = 4
    Mixed = 5


class DacDriveSel(IntEnum):
    I0Q0 = 0
    I1Q1 = 1
    I0I1 = 2
    Q0Q1 = 3


class InlkFaultMode(IntEnum):
    LoLo = 0b00  # V < lower_thresh and V < upper_thresh
    LoHi = 0b01  # lower_thresh <= V < upper_thresh
    HiLo = 0b10  # upper_thresh <= V < lower_thresh (shouldn't happen)
    HiHi = 0b11  # V >= lower_thresh and V >= upper_thresh


@dataclass
class Reg(regdecl.Reg):
    """A shell register (regdecl.Reg). domain: one of DOMAINS, 'dsp' unless
    given. inst: the config struct <inst>_cfg_t is in llrf_core_pkg.sv (or
    llrf_shell_pkg.sv).
    init: value the firmware writes at boot (init_llrf.c); the model
    overrides it with values derived from the DSP configuration."""
    domain: str = 'dsp'

    def __post_init__(self):
        assert self.domain in DOMAINS, (self.name, self.domain)
        super().__post_init__()


def loop_reg(n, port, width=1, **kw):
    """Register of feedback loop n: member port of cfg_dsp.loop[n]
    (loop_cfg_t, the loops block)."""
    return Reg(f'loop{n}_{port}', width, inst='loop', index=n, **kw)


def loop_regs(n):
    w = 18
    return [loop_reg(n, 'amp_setpoint', w, signed=True, init=0),
            loop_reg(n, 'max_amp_setpoint', w, signed=True, init=0,
                     description='amplitude drive limit (+-), open and closed loop'),
            loop_reg(n, 'phs_setpoint', w, signed=True, init=0),
            loop_reg(n, 'Kp_amp', w, signed=True, init=0),
            loop_reg(n, 'Kp_phs', w, signed=True, init=0),
            loop_reg(n, 'Ki_amp', w, signed=True, init=0),
            loop_reg(n, 'Ki_phs', w, signed=True, init=0),
            loop_reg(n, 'amp_enable', init=0),
            loop_reg(n, 'phs_enable', init=0),
            loop_reg(n, 'amp_reset', init=0),
            loop_reg(n, 'phs_reset', init=0)] + sin_regs(n)


def sin_regs(n):
    """Sinusoidal modulation of loop n (loop_ctrl's dds, 32 + 12-bit phase
    step, D32, D34): the CW excitation for the loop's transfer function,
    free-running."""
    return [loop_reg(n, 'amp_sin_enable', init=0),
            loop_reg(n, 'phs_sin_enable', init=0),
            loop_reg(n, 'sin_amplitude', 18, init=0),
            loop_reg(n, 'sin_modulo', 12, init=0),
            loop_reg(n, 'sin_phase_step_h', 32, init=0),
            loop_reg(n, 'sin_phase_step_l', 12, init=0)]


# Platform blocks: the registers and status words of the blocks outside
# llrf_core that the Zest shells have (rtl/frontend/, the EVR receiver). A
# design selects the blocks its shell has, PLATFORM in design.py (default:
# BASE_PLATFORM); the map leaves out the others' names. PLATFORM = [] is
# llrf_core's map alone.
PLATFORM_BLOCKS = {
    'rx_chain': ['rx_dds_phase_step', 'rx_dds_phase_shift', 'rx_dds_modulo', 'rx_dds_amplitude'],
    'tx_chain': ['dac_drive_sel', 'tx_dds_phase_step', 'tx_dds_phase_shift', 'tx_dds_modulo',
                 'tx_dds_amplitude', 'duc_spectral_flip', 'tx_afe_spectral_flip'],
    # event receiver: event count and timestamp (timing_core, LEMP's timing_core_local)
    'evr': ['evr_evcnt', 'evr_ts_valid'],
    # timing_core's event code, output clock and heartbeat/PPS
    'timing_core': ['evcode', 'evr_oc_delay', 'evr_hb_valid', 'evr_pps_valid', 'evr_oc_valid',
                    'evr_oc_frequency'],
}
# the base shell's blocks (platform/marble_zest/llrf_shell.sv): the PLATFORM of a design
# without one (uspas, alsu, awa, pip-ii)
BASE_PLATFORM = ['rx_chain', 'tx_chain', 'evr', 'timing_core']


def platform_drop(platform):
    """Names of the platform blocks a design leaves out (platform: the
    selected PLATFORM_BLOCKS keys)."""
    unknown = set(platform) - set(PLATFORM_BLOCKS)
    assert not unknown, f"PLATFORM: unknown blocks {sorted(unknown)}, known {list(PLATFORM_BLOCKS)}"
    return {name for blk, names in PLATFORM_BLOCKS.items() if blk not in platform for name in names}


def base_regs():
    """Registers shared by all designs, in the order of the decode."""
    regs = [
        Reg('circle_buf_flip', domain='lb', kind='strobe'),
        Reg('sig_buf_flip', domain='lb', kind='strobe'),
        Reg('dsp_tag', 8),
        # buffer syncs from a drive permit drop to the fault record freeze;
        # 0 (power-up value) disables the freeze, see cic_waves.sv
        Reg('cbuf_post_delay', 16, init=1),
        Reg('wave_samp_per', 7, init=1),
        Reg('chan_keep', 10, init=0),
        Reg('cic_base_period', 7, init=14),
        Reg('cic_wave_shift', 4, init=0),
        Reg('inlk_wave_shift', 4, init=0),
        Reg('inlk_permit_mask', 10, init=0, inst='inlk'),
        Reg('arc_permit_mask', 8, init=0, inst='arc'),
        Reg('rx_dds_phase_step', 32, init=0),
        Reg('rx_dds_phase_shift', 19, signed=True, init=0),
        Reg('rx_dds_modulo', 12, init=0),
        Reg('rx_dds_amplitude', 18, init=0),
        Reg('rx_phase_offset', 19, signed=True, init=0),
        Reg('tx_phase_offset', 19, signed=True, init=0),
        Reg('prl_adc_chan', 3, init=0),
        *[loop_reg(n, 'adc_chan', 3, init=0) for n in range(N_DRIVE)],
        *[r for n in range(N_DRIVE) for r in loop_regs(n)],
        Reg('dsp_reset', kind='strobe'),
        *[loop_reg(n, f'pulse_{f}', 32, init=v) for n in range(N_DRIVE)
          for f, v in (('start', 0), ('high_len', 10))],
        # pulse modulation (loop_ctrl); all 0 keeps CW behavior
        *[r for n in range(N_DRIVE) for r in (
            loop_reg(n, 'pulse_res_shift', 4, init=0),
            loop_reg(n, 'mod_len', MOD_AW + 1, init=0, description='modulation table entries used'),
            loop_reg(n, 'amp_mod_enable', init=0),
            loop_reg(n, 'phs_mod_enable', init=0))],
        *[Reg(f'drv{n}_pulse_mode', init=0) for n in range(N_DRIVE)],
        *[Reg(f'soft_drive{n}_enable', init=1) for n in range(N_DRIVE)],
        Reg('system_bist_pass'),
        Reg('wave_trig_sel', 3, enum=WaveTrigSel, init=WaveTrigSel.Always),
        Reg('trigger_delay', 24, init=0),
        Reg('buf_delay', 32, init=0, description='dsp clocks from wave_trig to the signal and circle buffer captures'),
        Reg('int_trigger_period', 32, init=5750000),
        Reg('soft_trigger', kind='strobe'),
        Reg('slow_snap_cic', init=0),
        Reg('ext_permit_bypass'),
        Reg('dac_drive_sel', 2, domain='dac', enum=DacDriveSel, init=DacDriveSel.I0Q0),
        Reg('tx_dds_phase_step', 32, domain='dac', init=0),
        Reg('tx_dds_phase_shift', 19, domain='dac', signed=True, init=0),
        Reg('tx_dds_modulo', 12, domain='dac', init=0),
        Reg('tx_dds_amplitude', 18, domain='dac', init=0),
        Reg('duc_spectral_flip', domain='dac', init=0),
        Reg('tx_afe_spectral_flip', domain='dac', init=0),
        Reg('evcode', 8, domain='evr', init=0),
        Reg('evr_oc_delay', 7, domain='evr'),
        # monitor_inlk inlk
        Reg('inlk_amp_lo', 16, aw=4, inst='inlk'),
        Reg('inlk_amp_hi', 16, aw=4, inst='inlk'),
        Reg('inlk_reset_inlk', kind='strobe', inst='inlk'),
        Reg('inlk_inlk_mode', 2, aw=4, inst='inlk', enum=InlkFaultMode),
        # arc_inlk arc
        Reg('arc_reset_latch', kind='strobe', inst='arc'),
        Reg('arc_reset_arc_dev', kind='strobe', inst='arc'),
        Reg('arc_test_mask', 8, inst='arc'),
        Reg('arc_test_stb', kind='strobe', inst='arc'),
    ]
    return regs


@dataclass
class Status(regdecl.Status):
    """A shell status word (regdecl.Status). 'lb' banks hold lb_clk values
    and are registered on lb_read; the 'dsp' bank holds dsp_clk values, read
    through jit_rad_gateway (prefill, then read)."""

    def __post_init__(self):
        assert self.domain in ('lb', 'dsp'), (self.name, self.domain)
        super().__post_init__()


# readback windows and aliases: nothing shell-specific
Block = regdecl.Block
Alias = regdecl.Alias


def base_status():
    """Status words shared by the designs (step 7a: today's addresses)."""
    lb = [('rf_pwr_hi', 10), ('rf_pwr_lo', 10), ('rf_pwr_status', 10),
          ('rf_pwr_first_fault_status', 10), ('rf_pwr_latch', 10), ('rf_pwr_permit_sum', 1),
          ('arc_permit_raw', 3), ('arc_permit_latch', 3), ('arc_permit_sum', 1)]
    status = [Status(name, w, 1 + ix) for ix, (name, w) in enumerate(lb)]
    status += [Status(f'loop{n}_{x}_err', 15, 10 + 2 * n + ix, signed=True)
               for n in range(N_DRIVE) for ix, x in enumerate(('amp', 'phs'))]
    status += [Status('evr_evcnt', 32, 0x0e), Status('evr_ts_valid', 1, 0x0f),
               Status('evr_hb_valid', 1, 0x11), Status('evr_pps_valid', 1, 0x12),
               Status('evr_oc_valid', 1, 0x13), Status('evr_oc_frequency', 28, 0x14),
               Status('arc_testing', 1, 0x15)]
    # dsp_clk bank: evr_live_ts_lo must be slot 0, so the 64-bit timestamp
    # is read consistently (see jit_rad_gateway_demo.v)
    dsp = [('evr_live_ts_lo', 32, False), ('evr_live_ts_hi', 32, False),
           ('loop0_amp_setpoint_mod', 18, True), ('loop0_phs_setpoint_mod', 18, True),
           ('sig_buf_count', 32, False), ('loop1_amp_setpoint_mod', 18, True), ('loop1_phs_setpoint_mod', 18, True),
           ('trig_count', 32, False), ('fast_permit_out', 1, False), ('drive_permit_in', 1, False),
           ('slow_permit_in', 1, False), ('drv0_enable_out', 1, False), ('hpa_permit_out', 1, False),
           ('drive_permit_out', 1, False), ('drv1_enable_out', 1, False)]
    status += [Status(name, w, DSP_STATUS_BASE + ix, domain='dsp', signed=s) for ix, (name, w, s) in enumerate(dsp)]
    return status


def place_status(status, new, domain='lb'):
    """status plus new [(name, width)] words at the addresses after the
    last word of domain (D24: design words are placed, not pinned)."""
    addr = max(s.addr for s in status if s.domain == domain) + 1
    placed = [Status(name, width, addr + ix, domain=domain) for ix, (name, width) in enumerate(new)]
    banks = {s.addr >> 4: s.domain for s in status}
    for s in placed:
        assert banks.get(s.addr >> 4, domain) == domain, f"{s.name}: bank {s.addr >> 4:x} is not {domain}"
    return status + placed


def sig_buf_bases(sig_buf_aw, raw_adc_buf=True):
    """Packed signal buffers (§1.1): raw ADC (if raw_adc_buf), then I and Q
    of the ADC and drive channels, each 2^sig_buf_aw deep, from SIG_BUF_BASE."""
    size, n_ch = 1 << sig_buf_aw, N_ADC + N_DRIVE
    raw = SIG_BUF_BASE
    i_base = raw + (N_ADC * size if raw_adc_buf else 0)
    q_base = i_base + n_ch * size
    assert q_base + n_ch * size <= MOD_BASE, f"signal buffers overrun 0x{MOD_BASE:x}"
    return raw, i_base, q_base


def base_blocks(sig_buf_aw=SIG_BUF_AW, raw_adc_buf=True, cbuf_aw=CBUF_AW):
    """Readback windows shared by the designs; raw_adc_buf: the raw ADC
    buffers and their ready bits (sig_buf_ready); cbuf_aw: the circle
    buffer's window, one bank of the buffer."""
    assert 1 <= cbuf_aw <= CBUF_MAX_AW, f"CBUF_AW {cbuf_aw}: 1 to {CBUF_MAX_AW}"
    sig = [f'adc{c}' for c in range(N_ADC)] + [f'drv{n}' for n in range(N_DRIVE)]
    size = 1 << sig_buf_aw
    raw, i_base, q_base = sig_buf_bases(sig_buf_aw, raw_adc_buf)
    raw_ready = [Block('sig_buf_ready', 0x10801, 0, N_ADC, 'rd_sig_buf_ready')] if raw_adc_buf else []
    n_raw = N_ADC if raw_adc_buf else 0
    return [
        Block('llrf_circle_ready', 0x10800, 0, 2, 'rd_circle_ready'),
        *raw_ready,
        Block('sig_iq_buf_ready', 0x10802, 0, 20, 'rd_sig_iq_buf_ready'),
        Block('dsp_slow_data', 0x10900, 8, 16, 'rd_slow'),
        Block('mon_amp', 0x10a00, 4, 16, 'rd_mon_amp', signed=True),
        Block('mon_phs', 0x10a10, 4, 17, 'rd_mon_phs', signed=True),
        Block('fault_amp', 0x10a20, 4, 16, 'rd_fault_amp', signed=True,
              description='Monitor amplitude latched at the first fault, per channel'),
        *[Block(f'adc{c}_buf', raw + size * c, sig_buf_aw, 16, 'rd_adc_buf', c, signed=True)
          for c in range(n_raw)],
        *[Block(f'{s}_i_buf', i_base + size * c, sig_buf_aw, 18, 'rd_sig_i_buf', c, signed=True)
          for c, s in enumerate(sig)],
        *[Block(f'{s}_q_buf', q_base + size * c, sig_buf_aw, 18, 'rd_sig_q_buf', c, signed=True)
          for c, s in enumerate(sig)],
        # modulation tables of loop n: amplitude, then phase (loop_ctrl)
        *[Block(f'loop{n}_{x}_mod', MOD_BASE + ((2 * n + ix) << MOD_AW), MOD_AW, 18, f'rd_{x}_mod', n,
                signed=True, write=True, description=f'loop {n} {x} modulation table')
          for n in range(N_DRIVE) for ix, x in enumerate(('amp', 'phs'))],
        # feed-forward tables of loop n: amplitude, then phase, added to the
        # loop's drive (loop_ctrl, D45); all zeros (the boot state) is none
        *[Block(f'loop{n}_{x}_ff', FF_BASE + ((2 * n + ix) << FF_AW), FF_AW, 18, f'rd_{x}_ff', n,
                signed=True, write=True, description=f'loop {n} {x} feed-forward table')
          for n in range(N_DRIVE) for ix, x in enumerate(('amp', 'phs'))],
        Block('circle_data', CBUF_BASE, cbuf_aw, 24, 'rd_cbuf', signed=True),
    ]


def base_aliases():
    return [
        # slow_bridge fields inside dsp_slow_data
        Alias('dsp_slow_cbuf_stat1', 0x10911, 0, 16),
        Alias('dsp_slow_cbuf_stat2', 0x10912, 0, 16),
        Alias('dsp_slow_cbuf_count', 0x10913, 0, 16),
        Alias('dsp_slow_tag', 0x10914, 0, 16),
        Alias('dsp_slow_tag_old', 0x10915, 0, 16),
        Alias('dsp_slow_adc_min', 0x10916, 3, 16, signed=True),
        Alias('dsp_slow_adc_max', 0x1091e, 3, 16, signed=True),
    ]


@dataclass
class RegMap(regdecl.RegMap):
    sig_buf_aw: int = SIG_BUF_AW
    raw_adc_buf: bool = True
    cbuf_aw: int = CBUF_AW


def init_registers(regs):
    """Dataclass of the registers written at boot (init is not None), with
    their init values as defaults. Assignments are checked: unknown names
    and values that do not fit the register raise."""
    boot = {r.name: r for r in regs if r.init is not None}

    def setattr_checked(self, name, value):
        if name not in boot:
            raise AttributeError(f"{name} is not a boot-time register")
        object.__setattr__(self, name, boot[name].value(value))

    fields = [(r.name, int, dataclasses.field(default=r.init)) for r in boot.values()]
    return dataclasses.make_dataclass('LLRFInitRegisters', fields,
                                      namespace={'__setattr__': setattr_checked})


def insert_after(regs, name, new):
    """Insert the registers in new after the register called name."""
    ix = [r.name for r in regs].index(name) + 1
    regs[ix:ix] = new
    return regs


check = regdecl.check
inst_cfgs = regdecl.inst_cfgs


def allocate(regs, base=RW_BASE):
    """regdecl.allocate(), from the shell's rw window by default."""
    return regdecl.allocate(regs, base)


def regmap_json(regs):
    addr, _, _ = allocate(regs)
    return {r.name: {'access': 'rw' if r.aw <= MIRROR_MAX_AW else 'w',
                     'addr_width': r.aw,
                     'base_addr': addr[r.name],
                     'data_width': r.width,
                     'description': r.description,
                     'sign': 'signed' if r.signed else 'unsigned'}
            for r in regs}


# --- generated outputs: llrf_shell_regmap_pkg.sv, llrf_shell_regs.sv and
# the whole llrf_shell.json

ROM_COMPAT = (0x800, 8)   # reads 0: old LEEP config ROM location


def shell_json(m):
    """llrf_shell.json: registers, status words, blocks and aliases."""
    def entry(access, base, aw, width, signed, description):
        return {'access': access, 'addr_width': aw, 'base_addr': base, 'data_width': width,
                'description': description, 'sign': 'signed' if signed else 'unsigned'}
    j = regmap_json(m.regs)
    for s in m.status:
        j[s.name] = entry('r', s.addr, 0, s.width, s.signed, s.description)
    for b in m.blocks + m.aliases:
        j[b.name] = entry('rw' if getattr(b, 'write', False) else 'r', b.base, b.aw, b.width, b.signed,
                          b.description)
    assert len(j) == len(m.regs) + len(m.status) + len(m.blocks) + len(m.aliases), "duplicate names"
    return j


def windows(m):
    """Readback windows (name, base, aw, rdata expression) of the lb_rd_mux."""
    _, mirror_base, mirror_aw = allocate(m.regs)
    banks = sorted({s.addr >> 4 for s in m.status})
    win = [(f'status_bank_{b:x}', b << 4, 4, f'status_bank_{b:x}') for b in banks]
    win += [('rom_compat', *ROM_COMPAT, "32'h0"), ('mirror', mirror_base, mirror_aw, 'mirror_out')]
    win += [(b.name, b.base, b.aw, b.port + ('' if b.index is None else f'[{b.index}]')) for b in m.blocks]
    spans = sorted((base, base + (1 << aw), name) for name, base, aw, _ in win)
    for (_, end, a), (start, _, b) in zip(spans, spans[1:]):
        assert end <= start, f"readback windows {a} and {b} overlap"
    return win


def field(name, width, signed=False):
    return f"        logic {'signed ' if signed else ''}[{width - 1}:0] {name};\n"


def cfg_domains(m):
    """Register domains with at least one register (a cfg_<domain>_t each)."""
    return [dom for dom in DOMAINS if any(r.domain == dom and not r.aw for r in m.regs)]


def cfg_fields(m, dom):
    """Members of cfg_<dom>_t: plain registers, and one <inst>_cfg_t
    member (array if indexed) where the instance's first register is."""
    cfgs, out = inst_cfgs(m.regs), []
    for r in m.regs:
        if r.domain != dom or r.aw:
            continue
        if not r.inst:
            out.append(field(r.name, r.width))
        elif r is cfgs[r.inst][0][0]:
            n = len(cfgs[r.inst])
            dims = f" [{n - 1}:0]" if r.index is not None else ""
            out.append(f"        {r.inst}_cfg_t{dims} {r.inst};\n")
    return "".join(out)


def core_pkg_sv(m, source):
    """llrf_core_cfg_pkg.sv: the core's configuration (llrf_core_pkg.sv
    imports its values)."""
    return (f"// Generated by uspas_llrf_core/regmap.py from {source}; do not edit.\n"
            "package llrf_core_cfg_pkg;\n"
            f"    localparam int N_ADC = {N_ADC};    // receive channels\n"
            f"    localparam int N_DRIVE = {N_DRIVE};  // feedback loops\n"
            f"    localparam bit RAW_ADC_BUF = 1'b{int(m.raw_adc_buf)};  // raw ADC buffers (adcN_buf)\n"
            "endpackage\n")


def pkg_sv(m, source):
    addr, _, mirror_aw = allocate(m.regs)
    out = [f"// Generated by uspas_llrf_core/regmap.py from {source}; do not edit.\n",
           "package llrf_shell_regmap_pkg;\n", "    import llrf_core_pkg::*;\n", "    import llrf_shell_pkg::*;\n"]
    for dom in DOMAINS:
        fields = cfg_fields(m, dom) if dom in cfg_domains(m) else field('unused', 1)
        out.append(f"    typedef struct packed {{\n{fields}    }} cfg_{dom}_t;\n")
    for dom in ('lb', 'dsp'):
        st = [s for s in m.status if s.domain == dom]
        fields = "".join(field(s.name, s.width, s.signed) for s in st)
        out.append(f"    typedef struct packed {{\n{fields}    }} status_{dom}_t;\n")
    out.append(f"    localparam int MIRROR_WIDTH = {mirror_aw};\n")
    out.append(f"    localparam int MAP_SIG_BUF_AW = {m.sig_buf_aw};  // signal buffer windows\n")
    out.append(f"    localparam int MAP_MOD_AW = {MOD_AW};  // modulation table windows\n")
    out.append(f"    localparam int MAP_FF_AW = {FF_AW};  // feed-forward table windows\n")
    out.append(f"    localparam int MAP_CBUF_AW = {m.cbuf_aw};  // circle buffer window\n")
    out.append(f"    localparam logic [{LB_HI}:0] MAP_DSP_STATUS_ADDR = 18'h{DSP_STATUS_BASE:05x};"
               "  // dsp status bank, slot 0\n")
    for r in m.regs:
        out.append(f"    localparam logic [{LB_HI}:0] ADDR_{r.name.upper()} = 18'h{addr[r.name]:05x};\n")
    for b in m.blocks:
        out.append(f"    localparam logic [{LB_HI}:0] ADDR_{b.name.upper()} = 18'h{b.base:05x};\n")
    out.append("endpackage\n")
    return "".join(out)


ext32 = regdecl.ext32


def decode_sv(r, addr):
    lb, msb, name = DOMAINS[r.domain], r.width - 1, r.name
    hit = f"({lb}_addr[{LB_HI}:{r.aw}] == {LB_HI + 1 - r.aw}'h{addr >> r.aw:x})"
    out = f"wire we_{name} = {lb}_write & {hit};\n"
    if r.aw:
        return out + (f"dpram #(.aw({r.aw}), .dw({r.width})) dp_{name} (\n"
                      f"    .clka({lb}_clk), .addra({lb}_addr[{r.aw - 1}:0]), .dina({lb}_data[{msb}:0]),"
                      f" .wena(we_{name}), .douta(),\n"
                      f"    .clkb({lb}_clk), .addrb({name}_addr), .doutb({name}));\n")
    out += f"logic [{msb}:0] {name} = 0;\n"
    if r.kind == 'strobe':
        out += f"always_ff @(posedge {lb}_clk) {name} <= we_{name} ? {lb}_data[{msb}:0] : {r.width}'b0;\n"
    else:
        out += f"always_ff @(posedge {lb}_clk) if (we_{name}) {name} <= {lb}_data[{msb}:0];\n"
    return out + ("" if r.inst else f"assign cfg_{r.domain}.{name} = {name};\n")


def inst_assign_sv(regs):
    """Config struct of each instance (element), as a named assignment
    pattern: a member missing on either side fails to compile."""
    out = []
    for inst, cfg in inst_cfgs(regs).items():
        for rs in cfg:
            r0 = rs[0]
            lhs = f"cfg_{r0.domain}.{inst}" + ("" if r0.index is None else f"[{r0.index}]")
            members = ", ".join(f"{r.port}: {r.name}" for r in rs)
            out.append(f"assign {lhs} = '{{{members}}};\n")
    return "\n// block configs (<inst>_cfg_t)\n" + "".join(out) if out else ""


def regs_sv(m, source):
    addr, mirror_base, mirror_aw = allocate(m.regs)
    tables = [r for r in m.regs if r.aw]
    ports = {}
    for b in base_blocks(m.sig_buf_aw) + m.blocks:  # the full base map's ports (llrf_core)
        n = ports.setdefault(b.port, 0)
        ports[b.port] = max(n, 0 if b.index is None else b.index + 1)
    # every port typed (input wire, output logic): the file has
    # `default_nettype none, under which Vivado rejects an untyped port
    io = ["    input wire lb_clk,", f"    input wire [{LB_HI}:0] lb_addr,",
          "    input wire lb_write,", "    input wire lb_read,",
          "    input wire [31:0] lb_wdata,", "    input wire lb_prefill,", "    output logic [31:0] lb_rdata,",
          f"    output logic [{LB_HI}:0] lb_addr_d1,",
          "    input wire dsp_clk,", "    input wire dac_clk,", "    input wire gt_rxclk,"]
    io += [f"    output cfg_{dom}_t cfg_{dom}," for dom in DOMAINS]
    for r in tables:
        io += [f"    input wire [{r.aw - 1}:0] {r.name}_addr,", f"    output logic [{r.width - 1}:0] {r.name},"]
    io += ["    input wire status_lb_t status_lb,", "    input wire status_dsp_t status_dsp,",
           "    output logic xfer_snap,  // dsp_clk strobe: snapshot multi-word dsp status"]
    used = {b.port for b in m.blocks}
    io += [f"    input wire [31:0] {p}" + (f" [{n}]" if n else "") + ","
           + ("" if p in used else "  // no window in this map") for p, n in ports.items()]
    wports = {}
    for b in m.blocks:
        if b.write:
            n = wports.setdefault(b.wr_port, 0)
            wports[b.wr_port] = max(n, 0 if b.index is None else b.index + 1)
    io += ["    output logic " + (f"[{n - 1}:0] " if n else "") + f"{p}," for p, n in wports.items()]
    io[-1] = io[-1].rstrip(',')
    out = [f"// Generated by uspas_llrf_core/regmap.py from {source}; do not edit.\n",
           "// rw registers (with the readback mirror), status words and the readback mux.\n",
           "module llrf_shell_regs\n    import llrf_shell_regmap_pkg::*;\n"
           "#(\n    parameter int LB_RD_PIPE = 0  // lb_rd_mux: read cycles added (READ_DELAY 3 + LB_RD_PIPE)\n) (\n",
           "\n".join(io), "\n);\n\n",
           "wire [31:0] lb_data = lb_wdata;\n",
           "wire lb_dsp_clk = dsp_clk, lb_dac_clk = dac_clk, lb_evr_clk = gt_rxclk;\n",
           "wire lb_dsp_write, lb_dac_write, lb_evr_write;\n",
           f"wire [{LB_HI}:0] lb_dsp_addr, lb_dac_addr, lb_evr_addr;\n",
           "wire [31:0] lb_dsp_data, lb_dac_data, lb_evr_data;\n",
           "lb_xdomain lb_xdomain (\n    .lb_clk(lb_clk), .lb_write(lb_write), .lb_addr(lb_addr), .lb_data(lb_data),\n"
           "    .lb_dsp_clk(lb_dsp_clk), .lb_dsp_write(lb_dsp_write), .lb_dsp_addr(lb_dsp_addr), .lb_dsp_data(lb_dsp_data),\n"
           "    .lb_dac_clk(lb_dac_clk), .lb_dac_write(lb_dac_write), .lb_dac_addr(lb_dac_addr), .lb_dac_data(lb_dac_data),\n"
           "    .lb_evr_clk(lb_evr_clk), .lb_evr_write(lb_evr_write), .lb_evr_addr(lb_evr_addr),"
           " .lb_evr_data(lb_evr_data)\n);\n\n"]
    out += [decode_sv(r, addr[r.name]) for r in m.regs]
    out += [f"assign cfg_{dom} = '0;  // no {dom} register\n" for dom in DOMAINS if dom not in cfg_domains(m)]
    out.append(inst_assign_sv(m.regs))
    out.append(f"\n// readback mirror of the rw registers\nwire [31:0] mirror_out;\n"
               f"wire mirror_write = lb_write & (lb_addr[{LB_HI}:{mirror_aw}] =="
               f" {LB_HI + 1 - mirror_aw}'h{mirror_base >> mirror_aw:x});\n"
               f"dpram #(.aw({mirror_aw}), .dw(32)) mirror (\n"
               f"    .clka(lb_clk), .addra(lb_addr[{mirror_aw - 1}:0]), .dina(lb_data), .wena(mirror_write), .douta(),\n"
               f"    .clkb(lb_clk), .addrb(lb_addr[{mirror_aw - 1}:0]), .doutb(mirror_out));\n")
    for bank in sorted({s.addr >> 4 for s in m.status}):
        st = [s for s in m.status if s.addr >> 4 == bank]
        dom = {s.domain for s in st}
        assert len(dom) == 1, f"status bank {bank:x} mixes domains"
        cases = "".join(f"        4'h{s.addr & 15:x}: status_bank_{bank:x} <= "
                        f"{ext32(f'status_{s.domain}.{s.name}', s.width, s.signed)};\n" for s in st)
        if dom == {'lb'}:
            out.append(f"\nlogic [31:0] status_bank_{bank:x} = 0;\n"
                       f"always_ff @(posedge lb_clk) if (lb_read) begin\n    case (lb_addr[3:0])\n{cases}"
                       f"        default: status_bank_{bank:x} <= 32'hfaceface;\n    endcase\nend\n")
        else:
            assert 'xfer_bank' not in "".join(out), "one dsp status bank only"
            out.append(f"\n// dsp_clk status: jit_rad == Just In Time Readout Across Domains\n"
                       f"wire xfer_clk, xfer_strobe, lb_error;\nwire [3:0] xfer_addr;\n"
                       f"logic [31:0] xfer_bank = 0;\nwire [31:0] status_bank_{bank:x};\n"
                       f"jit_rad_gateway #(.passthrough(0)) xfer_bank_gateway (\n"
                       f"    .lb_clk(lb_clk), .lb_addr(lb_addr[3:0]), .lb_strobe(lb_read),"
                       f" .lb_odata(status_bank_{bank:x}),\n"
                       f"    .lb_prefill(lb_prefill), .lb_error(lb_error),\n"
                       f"    .app_clk(dsp_clk), .xfer_clk(xfer_clk), .xfer_strobe(xfer_strobe),\n"
                       f"    .xfer_addr(xfer_addr), .xfer_odata(xfer_bank), .xfer_snap(xfer_snap)\n);\n"
                       f"always_ff @(posedge xfer_clk) begin\n    case (xfer_addr)\n"
                       f"{cases.replace(f'status_bank_{bank:x} <=', 'xfer_bank <=')}"
                       f"        default: xfer_bank <= 32'hfaceface;\n    endcase\nend\n")
    wr = "".join(f"assign {b.wr_port}{'' if b.index is None else f'[{b.index}]'} = lb_write & "
                 f"(lb_addr[{LB_HI}:{b.aw}] == {LB_HI + 1 - b.aw}'h{b.base >> b.aw:x});  // {b.name}\n"
                 for b in m.blocks if b.write)
    if wr:
        out.append(f"\n// writes to the writable windows (lb_clk domain)\n{wr}")
    win = windows(m)
    bases = ", ".join(f"18'h{base:05x}" for _, base, _, _ in reversed(win))
    waws = ", ".join(f"5'd{aw}" for _, _, aw, _ in reversed(win))
    rdata = "".join(f"assign rd_win[{ix}] = {expr};  // {name}\n" for ix, (name, _, _, expr) in enumerate(win))
    out.append(f"\n// readback: window i covers [BASE[i], BASE[i] + 2^WAW[i])\n"
               f"wire [31:0] rd_win [{len(win)}];\n{rdata}"
               f"lb_rd_mux #(\n    .N({len(win)}),\n    .BASE({{{bases}}}),\n    .WAW({{{waws}}}),\n"
               f"    .PIPE(LB_RD_PIPE)\n) lb_rd_mux (\n"
               f"    .lb_clk(lb_clk), .lb_read(lb_read), .lb_addr(lb_addr), .rdata(rd_win),\n"
               f"    .lb_addr_d1(lb_addr_d1), .lb_rdata(lb_rdata)\n);\n\nendmodule\n")
    return "".join(out)


def design_file(design):
    """<design>/design.py, or None if the design uses the base map. design
    is a design's directory, or a design's name in this repository's
    designs/ (a source tree; an installed core has no designs/ beside it, so
    a build from one names the directory, step 21b)."""
    if design is None:
        return None
    d = Path(design)
    if not d.is_dir():
        d = DESIGNS_DIR / design
    assert d.is_dir(), f"unknown design {design}"
    f = d / 'design.py'
    return f if f.exists() else None


def design_scope(fname=None):
    """Namespace of designs/<d>/design.py (empty for the base map). It may
    define SIG_BUF_AW, CBUF_AW, PLATFORM (the PLATFORM_BLOCKS the design has),
    RAW_ADC_BUF, design(rm) returning the registers, status(rm) returning
    the status words and aliases(rm, m) returning extra aliases; rm is this
    module."""
    scope = {}
    if fname:
        with open(fname) as f:
            exec(compile(f.read(), str(fname), 'exec'), scope)
    return scope


def load_design(fname=None):
    """Registers of a design: design(rm) from fname, or the base map,
    without the platform blocks the design leaves out."""
    import sys
    rm = sys.modules[__name__]
    scope = design_scope(fname)
    drop = platform_drop(scope.get('PLATFORM', BASE_PLATFORM))
    regs = [r for r in scope.get('design', lambda rm: rm.base_regs())(rm) if r.name not in drop]
    check(regs)
    return regs


def load_map(fname=None, cbuf_aw=None):
    """Register map of a design: registers from load_design(), status words
    from status(rm) or the base (without the platform blocks the design
    leaves out), blocks with the design's SIG_BUF_AW, CBUF_AW (cbuf_aw, if
    given, instead) and RAW_ADC_BUF, and aliases."""
    import sys
    rm = sys.modules[__name__]
    scope = design_scope(fname)
    sig_buf_aw = scope.get('SIG_BUF_AW', SIG_BUF_AW)
    raw_adc_buf = scope.get('RAW_ADC_BUF', True)
    cbuf_aw = scope.get('CBUF_AW', CBUF_AW) if cbuf_aw is None else cbuf_aw
    drop = platform_drop(scope.get('PLATFORM', BASE_PLATFORM))
    status = [s for s in scope.get('status', lambda rm: rm.base_status())(rm) if s.name not in drop]
    m = RegMap(load_design(fname), status, base_blocks(sig_buf_aw, raw_adc_buf, cbuf_aw), base_aliases(),
               sig_buf_aw, raw_adc_buf, cbuf_aw)
    if 'aliases' in scope:
        m.aliases += scope['aliases'](rm, m)
    windows(m)
    return m


def main():
    parser = argparse.ArgumentParser(description=(__doc__ or '').split('\n\n')[0])
    parser.add_argument('-d', '--design', help='design.py (default: base map)')
    parser.add_argument('-o', '--outdir', required=True, help='output directory')
    args = parser.parse_args()
    write_outputs(load_map(args.design), args.design or 'base_regs()', args.outdir)


def write_outputs(m, source, outdir, stamp='', metadata=None):
    """The four outputs of map m into outdir: the three SV files, each
    after stamp (comment lines, `uspas-llrf-core gen`'s), and the JSON,
    with a __metadata__ entry if metadata is given (leep skips it)."""
    os.makedirs(outdir, exist_ok=True)
    for fname, text in (('llrf_core_cfg_pkg.sv', core_pkg_sv(m, source)),
                        ('llrf_shell_regmap_pkg.sv', pkg_sv(m, source)),
                        ('llrf_shell_regs.sv', regs_sv(m, source))):
        with open(os.path.join(outdir, fname), 'w') as f:
            # a mistyped net is an error, not an implicit 1-bit wire; the
            # Verilog library after this file is unaffected
            f.write(stamp + "`default_nettype none\n\n" + text + "\n`default_nettype wire\n")
    regs = shell_json(m)
    if metadata is not None:
        regs = {'__metadata__': metadata, **regs}
    with open(os.path.join(outdir, 'llrf_shell.json'), 'w') as f:
        json.dump(regs, f, sort_keys=True, indent=4, separators=(',', ': '))
        f.write('\n')


if __name__ == '__main__':
    main()
