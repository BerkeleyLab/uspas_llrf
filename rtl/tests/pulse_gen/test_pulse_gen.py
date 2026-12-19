import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge

from uspas_llrf_core import PulseGen


class TB:
    def __init__(self, dut):
        self.dut = dut
        self.aw = int(dut.AW.value)
        self.model = PulseGen(self.aw)
        dut.trigger.value = 0
        dut.start.value = 0
        dut.high_len.value = 0
        dut.stb_in.value = 1
        dut.res.value = 0
        cocotb.start_soon(Clock(dut.clk, 8, unit="ns").start())

    async def idle(self):
        """End a pulse left running by an earlier test (start = high_len = 0:
        the end is behind any count) and restart the model idle."""
        dut = self.dut
        for _ in range(3):
            await FallingEdge(dut.clk)
            dut.trigger.value = 0
            dut.start.value = 0
            dut.high_len.value = 0
        await RisingEdge(dut.clk)
        await ReadOnly()
        assert int(dut.pulse_dval.value) == 0
        self.model = PulseGen(self.aw)

    async def cycle(self, trigger=0, start=None, high_len=None, stb=1, res=None):
        """Drive inputs on the falling edge, step the model on the rising
        edge, and check pulse_dval, pulse_idx, pulse_cycle and pulse_last against it."""
        dut = self.dut
        await FallingEdge(dut.clk)
        if start is not None:
            dut.start.value = start
        if high_len is not None:
            dut.high_len.value = high_len
        if res is not None:
            dut.res.value = res
        dut.trigger.value = trigger
        dut.stb_in.value = stb
        await RisingEdge(dut.clk)
        self.model.step(trigger, int(dut.start.value), int(dut.high_len.value),
                        stb, int(dut.res.value))
        await ReadOnly()
        m = self.model
        assert int(dut.pulse_dval.value) == m.dval, "pulse_dval"
        assert int(dut.pulse_idx.value) == m.idx, "pulse_idx"
        assert int(dut.pulse_cycle.value) == m.cycle, "pulse_cycle"
        assert int(dut.pulse_last.value) == m.last, "pulse_last"
        return int(dut.pulse_dval.value), int(dut.pulse_idx.value)


@cocotb.test(timeout_time=2, timeout_unit='us')
@cocotb.parametrize(
    start=[0, 3, 8],
    high_len=[1, 5, 10],
    res=[0, 1, 3],
)
async def test_pulse(dut, start, high_len, res):
    """One pulse: pulse_dval for high_len strobes from start, index from the
    pulse start."""
    tb = TB(dut)
    await tb.cycle(start=start, high_len=high_len, res=res)
    await tb.cycle()
    await tb.cycle(trigger=1)
    dvals, idxs = [], []
    for _ in range(start + high_len + 3):
        d, i = await tb.cycle()
        dvals.append(d)
        if d:
            idxs.append(i)
    assert sum(dvals) == high_len
    assert idxs == [ix >> res for ix in range(high_len)]


@cocotb.test(timeout_time=2, timeout_unit='us')
async def test_stb(dut):
    """The count, and so pulse_dval length and pulse_idx, advance on stb_in only."""
    tb = TB(dut)
    start, high_len = 2, 6
    await tb.cycle(start=start, high_len=high_len)
    await tb.cycle()
    await tb.cycle(trigger=1)
    stb_count = 0
    for n in range(80):
        stb = int(n % 3 == 0)
        await tb.cycle(stb=stb)
        stb_count += stb
    assert stb_count > start + high_len
    assert tb.model.counting == 0


@cocotb.test(timeout_time=2, timeout_unit='us')
async def test_retrigger(dut):
    """A trigger during a pulse does not restart it."""
    tb = TB(dut)
    await tb.cycle(start=1, high_len=8)
    await tb.cycle()
    await tb.cycle(trigger=1)
    dvals = []
    for n in range(14):
        d, _ = await tb.cycle(trigger=int(n == 4))
        dvals.append(d)
    assert sum(dvals) == 8


@cocotb.test(timeout_time=4, timeout_unit='us')
@cocotb.parametrize(idle=[PulseGen.RETRIGGER_IDLE, PulseGen.RETRIGGER_IDLE - 1])
async def test_retrigger_gap(dut, idle):
    """Triggers every start + high_len + idle clocks: each starts a pulse
    when idle is RETRIGGER_IDLE, every other one when it is a clock less."""
    tb = TB(dut)
    await tb.idle()
    start, high_len, n_trig = 2, 5, 8
    period = start + high_len + idle
    await tb.cycle(start=start, high_len=high_len)
    pulses, prev = 0, 0
    for t in range(n_trig * period):
        d, _ = await tb.cycle(trigger=int(t % period == 0))
        pulses += d and not prev
        prev = d
    assert pulses == (n_trig if idle >= PulseGen.RETRIGGER_IDLE else n_trig // 2), pulses


@cocotb.test(timeout_time=60, timeout_unit='us')
async def test_no_wrap(dut):
    """start + high_len beyond 2**AW: the pulse still lasts high_len strobes (P6)."""
    tb = TB(dut)
    full = 1 << tb.aw
    start, high_len = full - 100, 300
    assert start + high_len > full
    await tb.cycle(start=start, high_len=high_len, res=2)
    await tb.cycle()
    await tb.cycle(trigger=1)
    dvals, idxs = 0, []
    for _ in range(start + high_len + 3):
        d, i = await tb.cycle()
        dvals += d
        if d:
            idxs.append(i)
    assert dvals == high_len
    assert idxs == [ix >> 2 for ix in range(high_len)]


@cocotb.test(timeout_time=200, timeout_unit='us')
async def test_random(dut):
    """Random pulses, strobes, resolutions and triggers against the model."""
    tb = TB(dut)
    rng = random.Random(1)
    full = 1 << tb.aw
    for _ in range(40):
        start = rng.choice([0, rng.randrange(16), rng.randrange(full)])
        high_len = rng.choice([1, rng.randrange(1, 32), rng.randrange(1, full)])
        start, high_len = min(start, 600), min(high_len, 600)
        res = rng.randrange(1 << int(dut.RW.value))
        await tb.cycle(start=start, high_len=high_len, res=res)
        await tb.cycle()
        await tb.cycle(trigger=1)
        for _ in range(start + high_len + 20):
            await tb.cycle(trigger=int(rng.random() < 0.01),
                           stb=int(rng.random() < 0.8))


@cocotb.test(timeout_time=20, timeout_unit='us')
@cocotb.parametrize(
    case=['high_len_behind', 'start_behind', 'high_len_ahead'],
)
async def test_shorten(dut, case):
    """A shorter high_len or start written during a pulse: if the new end is
    behind the count, the pulse ends on the next clock (with ==, the count
    would run on to 2**(AW+1)); if it is ahead, the pulse ends there. A
    trigger then starts a full pulse of the new settings."""
    tb = TB(dut)
    await tb.idle()
    # (start, high_len) before and after the write, at a count of about 200
    before, after = {'high_len_behind': ((100, 400), (100, 20)),   # end 500 -> 120
                     'start_behind': ((100, 120), (10, 120)),      # end 220 -> 130
                     'high_len_ahead': ((100, 400), (100, 150)),   # end 500 -> 250
                     }[case]
    await tb.cycle(start=before[0], high_len=before[1])
    await tb.cycle()
    await tb.cycle(trigger=1)
    for _ in range(200):
        await tb.cycle()
    assert tb.model.dval and tb.model.pc > 150
    pc_at_write = tb.model.pc
    await tb.cycle(start=after[0], high_len=after[1])
    end = sum(after)
    clocks = 1
    while tb.model.counting:
        await tb.cycle()
        clocks += 1
        assert clocks < 1000, "pulse did not end"
    if end <= pc_at_write:
        assert clocks <= 3, f"ended {clocks} clocks after the write"
    else:
        assert clocks >= end - pc_at_write, f"ended {clocks} clocks after the write"
    # a new pulse has the new settings
    await tb.cycle()
    await tb.cycle(trigger=1)
    dvals = 0
    for _ in range(end + 5):
        d, _ = await tb.cycle()
        dvals += d
    assert dvals == after[1]
    assert tb.model.counting == 0
