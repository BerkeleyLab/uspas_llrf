"""pi_scalar.v (dsp_core's amplitude and phase PI controllers) against
uspas_llrf_core.model.dsp.PIController, the model uspas_llrf.app.bode uses:
bit-accurate on every clock, and the impulse response in closed form, which
checks LATENCY and C(z) = z**-LATENCY (Kp + Ki / (1 - z**-1)) / 2**EW; the
amplitude clamp and its anti-windup; the feed-forward."""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge

from uspas_llrf_core.model.dsp import PIController

KW, EW = PIController.KW, PIController.EW
SMAX, SMIN = (1 << KW - 1) - 1, -(1 << KW - 1)
INPUTS = ['reset', 'enable', 'kp', 'ki', 'setpoint', 'measured', 'max_out', 'ff']
SIGNED = ('kp', 'ki', 'setpoint', 'measured', 'max_out', 'ff')


class TB:
    def __init__(self, dut):
        self.dut = dut
        for name in INPUTS:
            getattr(dut, name).value = 0
        dut.max_out.value = SMAX
        cocotb.start_soon(Clock(dut.clk, 8, unit='ns').start())
        self.log = []  # (drive_amp, drive_phs) after each rising edge

    async def reset(self):
        """Clear the state a previous test left (one simulation runs them all)."""
        self.set(reset=1)
        for _ in range(2):
            await RisingEdge(self.dut.clk)
        await FallingEdge(self.dut.clk)
        self.set(reset=0)

    def set(self, **kw):
        for name, v in kw.items():
            getattr(self.dut, name).value = v

    async def run(self, n, models=None, stimulus=None):
        """n clocks: inputs set on the falling edge (stimulus(k) returns a
        dict), the models stepped with them at the rising edge, the outputs
        compared after it."""
        dut = self.dut
        for k in range(n):
            await FallingEdge(dut.clk)
            if stimulus:
                self.set(**stimulus(k))
            await RisingEdge(dut.clk)
            ins = {name: getattr(dut, name).value.to_signed() if name in SIGNED
                   else int(getattr(dut, name).value) for name in INPUTS}
            await ReadOnly()
            got = (dut.drive_amp.value.to_signed(), dut.drive_phs.value.to_signed())
            self.log.append(got)
            if models:
                exp = []
                for m in models:
                    m.kp, m.ki, m.max_out = ins['kp'], ins['ki'], ins['max_out']
                    exp.append(m.step(ins['setpoint'], ins['measured'], ins['enable'], ins['reset'], ins['ff']))
                assert got == tuple(exp), f'clock {k}: (amp, phs) drive {got}, model {tuple(exp)}, inputs {ins}'


@cocotb.test()
async def test_random(dut):
    """Random gains, setpoints, measurements, enable, reset, drive limits
    and feed-forward, including errors large enough to clip to EW bits,
    phase errors that wrap and drives held by the clamp."""
    rng = random.Random(1)
    tb = TB(dut)
    models = [PIController(wrap=False), PIController(wrap=True)]
    state = dict(kp=0, ki=0, enable=0, reset=0, setpoint=0, measured=0, max_out=SMAX, ff=0)

    def stimulus(k):
        if k % 200 == 0:
            state.update(kp=rng.randint(-3000, 3000), ki=rng.randint(-200, 200),
                         max_out=rng.choice([SMAX, rng.randint(0, SMAX), rng.randint(0, 3000)]))
        if rng.random() < 0.01:
            state['enable'] = 1 - state['enable']
        state['reset'] = int(rng.random() < 0.005)
        if rng.random() < 0.02:  # a feed-forward step, often to zero
            state['ff'] = rng.choice([0, rng.randint(SMIN, SMAX), rng.randint(-3000, 3000)])
        if rng.random() < 0.05:  # a jump, often beyond the EW-bit clip
            state['setpoint'] = rng.randint(SMIN, SMAX)
        state['measured'] = max(SMIN, min(SMAX, state['setpoint'] + rng.randint(-40000, 40000)
                                          if rng.random() < 0.1 else
                                          state['setpoint'] + rng.randint(-300, 300)))
        return dict(state)
    await tb.run(20000, models, stimulus)


@cocotb.test()
async def test_impulse_response(dut):
    """An error of 2**10 for one clock, with Kp = 3 * 2**5 and Ki = 2**5
    (each product a multiple of 2**EW): C(z) = z**-LATENCY (Kp + Ki / (1 -
    z**-1)) / 2**EW gives drive[n] = 3 delta[n - LATENCY] + u[n - LATENCY],
    n counted from the sample holding the error. The log holds the drive
    after each rising edge, i.e. drive[k + 1] at index k."""
    tb = TB(dut)
    await tb.reset()
    tb.set(kp=3 << 5, ki=1 << 5, enable=1, setpoint=0, measured=0)
    await tb.run(10)
    start = len(tb.log)
    await tb.run(30, stimulus=lambda k: dict(measured=-(1 << 10) if k == 0 else 0))
    lat = PIController.LATENCY
    drive = [0] + [a for a, _ in tb.log[start:]]  # drive[n], n = 0 the error's sample
    exp = [0] * lat + [3 + 1] + [1] * (len(drive) - lat - 1)
    assert drive == exp, f'impulse response {drive}, expected {exp}'
    assert [0] + [p for _, p in tb.log[start:]] == exp, 'phase loop differs'


@cocotb.test()
async def test_windup(dut):
    """An error the clamped drive cannot remove (setpoint 10000, measured 0,
    max_out 5000) for 2000 clocks holds the amplitude drive at 5000. When
    the measurement then passes the setpoint, the drive leaves the clamp
    within LATENCY + 2 clocks: the integrator stopped at the clamp instead
    of winding up. The open-loop drive is clamped too, on both sides."""
    tb = TB(dut)
    models = [PIController(wrap=False), PIController(wrap=True)]
    await tb.reset()
    tb.set(kp=1 << 10, ki=1 << 8, enable=0, setpoint=10000, measured=0, max_out=5000)
    await tb.run(2000, models, lambda k: dict(enable=1))
    assert tb.log[-1][0] == 5000, f'drive {tb.log[-1][0]}, expected the clamp 5000'
    start = len(tb.log)
    await tb.run(20, models, lambda k: dict(measured=12000))
    left = next((k for k, (a, _) in enumerate(tb.log[start:]) if a < 5000), None)
    assert left is not None and left <= PIController.LATENCY + 2, f'drive left the clamp after {left} clocks'
    await tb.run(4, models, lambda k: dict(enable=0, setpoint=-20000))
    assert tb.log[-1][0] == -5000, f'open-loop drive {tb.log[-1][0]}, expected -5000'


@cocotb.test()
async def test_feedforward(dut):
    """The feed-forward reaches both drives one clock after it enters, in
    open and closed loop, and the amplitude clamp covers it."""
    tb = TB(dut)
    models = [PIController(wrap=False), PIController(wrap=True)]
    await tb.reset()
    tb.set(kp=0, ki=0, enable=0, setpoint=1000, measured=1000, max_out=SMAX, ff=0)
    await tb.run(4, models)
    for enable, base in ((0, 1000), (1, 0)):
        await tb.run(3, models, lambda k: dict(enable=enable, ff=0))
        start = len(tb.log)
        await tb.run(3, models, lambda k: dict(ff=2500))
        assert [a for a, _ in tb.log[start:]] == [base + 2500] * 3, f'enable {enable}: {tb.log[start:]}'
        await tb.run(2, models, lambda k: dict(ff=0, max_out=3000 - base))
        await tb.run(2, models, lambda k: dict(ff=6000))
        assert tb.log[-1][0] == 3000 - base, f'enable {enable}: clamp {tb.log[-1]}'
        await tb.run(2, models, lambda k: dict(ff=0, max_out=SMAX))
