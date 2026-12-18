"""Bit-accurate, cycle-level models of rtl/dsp/pulse_gen.v and the pulse
and sinusoidal modulation in rtl/core/loop_ctrl.sv, used as cocotb
scoreboards. The sinusoid (loop_ctrl's dds) is an input to step(): the dds
itself is checked by rtl/tests/sin_dds.

Each step() is one dsp_clk rising edge: next values are computed from the
current register state and the inputs, then committed.
"""


def wrap_signed(value, width):
    """value modulo 2**width, as a two's-complement signed int."""
    value &= (1 << width) - 1
    return value - (1 << width) if value >> (width - 1) else value


class PulseGen:
    """pulse_gen.v: pulse_dval for count in [start, start+high_len),
    pulse_idx = (count - start) >> res and pulse_cycle = count - start
    registered with pulse_dval. The pulse ends once the count reaches
    start + high_len, at once if a shorter setting puts that behind it.
    A trigger is taken only RETRIGGER_IDLE clocks after a pulse ends: with
    triggers every P clocks, start + high_len must be at most
    P - RETRIGGER_IDLE, or every other trigger is missed."""
    RETRIGGER_IDLE = 2

    def __init__(self, aw=32):
        self.aw = aw
        self.mask = (1 << aw) - 1
        self.mask1 = (1 << (aw + 1)) - 1
        self.end_val = 0
        self.pc = 0
        self.counting = 0
        self.dval = 0
        self.idx = 0
        self.cycle = 0

    @property
    def last(self):
        return int(self.counting and self.pc >= self.end_val)

    def step(self, trigger, start, high_len, stb=1, res=0):
        is_last = self.pc >= self.end_val
        in_pulse = self.counting and self.pc >= start and not is_last
        if self.counting and is_last:
            counting = 0
        elif trigger:
            counting = 1
        else:
            counting = self.counting
        if not self.counting and trigger:
            pc = 0
        elif self.counting:
            pc = (self.pc + stb) & self.mask1
        else:
            pc = 0
        self.dval = int(in_pulse)
        self.cycle = ((self.pc - start) & self.mask) if in_pulse else 0
        self.idx = self.cycle >> res
        self.end_val = (start + high_len) & self.mask1
        self.pc = pc
        self.counting = counting


class PulseModulator:
    """loop_ctrl.sv pulse counter, modulation tables, sinusoidal modulation
    and modulated setpoints.

    The setpoints follow pulse_idx/pulse_dval by 4 clocks: the table read
    (dpram latches the index), the table's output register, the sum and the
    output register (saturate and clamp). The sinusoid is not gated by the
    pulse: when enabled, the dds output of that clock enters the sum.
    """

    def __init__(self, dwbb=18, pulse_aw=32, mod_aw=14):
        self.dwbb = dwbb
        self.mod_aw = mod_aw
        self.mod_size = 1 << mod_aw
        self.sat_max = (1 << (dwbb - 1)) - 1
        self.sat_min = -(1 << (dwbb - 1))
        self.pulse = PulseGen(pulse_aw)
        self.amp_mod_table = [0] * self.mod_size
        self.phs_mod_table = [0] * self.mod_size
        # configuration (loop_ctrl inputs)
        self.pulse_start = 0
        self.pulse_high_len = 0
        self.res_shift = 0
        self.mod_len = 0
        self.amp_mod_enable = 0
        self.phs_mod_enable = 0
        self.amp_sin_enable = 0
        self.phs_sin_enable = 0
        self.amp_setpoint = 0
        self.max_amp_setpoint = 0
        self.phs_setpoint = 0
        self.phs_offset = 0
        self.amp_loop_enable = 0
        # registers
        self.mod_addr = 0
        self.amp_mod_r = 0      # the table's output register
        self.phs_mod_r = 0
        self.amp_mod_gate = [0, 0]  # aligned with the index, then with amp_mod_r
        self.phs_mod_gate = [0, 0]
        self.amp_sum = 0
        self.phs_sum = 0
        self.amp_sp = 0
        self.phs_sp = 0

    def sat(self, x):
        return max(self.sat_min, min(self.sat_max, x))

    def drive_on(self, drive_permit, pulse_mode):
        return int(drive_permit and (self.pulse.dval if pulse_mode else 1))

    def step(self, trigger=0, sin=0):
        """One dsp_clk edge; sin is the dds output (cos_out) before it."""
        p = self.pulse
        mod_len = min(self.mod_len, self.mod_size)
        in_mod = p.dval and p.idx < mod_len
        amp_mod = wrap_signed(self.amp_mod_table[self.mod_addr], self.dwbb)
        phs_mod = wrap_signed(self.phs_mod_table[self.mod_addr], self.dwbb)
        amp_sum = (self.amp_setpoint + (self.amp_mod_r if self.amp_mod_gate[1] else 0)
                   + (sin if self.amp_sin_enable else 0))
        phs_sum = wrap_signed(self.phs_setpoint + (self.phs_mod_r if self.phs_mod_gate[1] else 0)
                              + (sin if self.phs_sin_enable else 0) + self.phs_offset, self.dwbb)
        amp = self.sat(self.amp_sum)
        if not self.amp_loop_enable and amp > self.max_amp_setpoint:
            amp = self.max_amp_setpoint
        # commit
        self.amp_sp, self.phs_sp = amp, self.phs_sum
        self.amp_sum, self.phs_sum = amp_sum, phs_sum
        self.amp_mod_r, self.phs_mod_r = amp_mod, phs_mod
        self.amp_mod_gate = [int(in_mod and self.amp_mod_enable), self.amp_mod_gate[0]]
        self.phs_mod_gate = [int(in_mod and self.phs_mod_enable), self.phs_mod_gate[0]]
        self.mod_addr = p.idx & (self.mod_size - 1)
        p.step(trigger, self.pulse_start, self.pulse_high_len, 1, self.res_shift)


def gen_mod_tables(kind, n, amp_scale=0, phs_scale=0, max_amp_setpoint=None, dwbb=18, seed=None):
    """Amplitude and phase modulation tables of n entries, as int lists in
    setpoint units (what loop_ctrl adds to amp_setpoint and phs_setpoint).

    kind: 'zero', 'ramp' (0 to scale), 'sine' (one period of scale amplitude)
    or 'random' (uniform in [-scale, scale], seeded).
    Amplitude entries are clipped to +-max_amp_setpoint (default: the dwbb
    range); phase entries wrap, as the phase setpoint does.
    """
    import math
    import random
    sat_max = (1 << (dwbb - 1)) - 1
    amp_lim = sat_max if max_amp_setpoint is None else min(int(max_amp_setpoint), sat_max)
    rng = random.Random(seed)
    shapes = {
        'zero': lambda k, s: 0,
        'ramp': lambda k, s: s * k / max(n - 1, 1),
        'sine': lambda k, s: s * math.sin(2 * math.pi * k / n),
        'random': lambda k, s: rng.uniform(-s, s),
    }
    if kind not in shapes:
        raise ValueError(f"kind {kind!r} not in {sorted(shapes)}")
    amp = [max(-amp_lim, min(amp_lim, round(shapes[kind](k, amp_scale)))) for k in range(n)]
    phs = [wrap_signed(round(shapes[kind](k, phs_scale)), dwbb) for k in range(n)]
    return amp, phs
