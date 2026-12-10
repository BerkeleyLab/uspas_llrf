"""axis_interpolator.sv against uspas_llrf_core.model.axis.AxisInterpolator:
bit-accurate on every clock with random input and reset, plus the gain, the
latency of a step, the I/Q order of the slots and tvalid/tready."""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge

from uspas_llrf_core.model.axis import AxisInterpolator

IN_DW, SAMP_DW = 18, 16
IMAX, IMIN = (1 << IN_DW - 1) - 1, -(1 << IN_DW - 1)
NUMS = (16, 4)


def unpack(v, n):
    """Signed samples of a beat, slot k at [SAMP_DW*k +: SAMP_DW]."""
    v, mask, half = int(v), (1 << SAMP_DW) - 1, 1 << SAMP_DW - 1
    return [((v >> SAMP_DW * k & mask) ^ half) - half for k in range(n)]


class TB:
    def __init__(self, dut):
        self.dut = dut
        dut.reset.value = 0
        dut.i_in.value = 0
        dut.q_in.value = 0
        dut.tready.value = 1
        cocotb.start_soon(Clock(dut.clk, 4, unit='ns').start())
        self.models = {n: AxisInterpolator(IN_DW, SAMP_DW, n) for n in NUMS}

    async def clock(self, i, q, reset=0, tready=1):
        """One clock; returns {n: (samples, tvalid)} after the edge, checked
        against the model."""
        dut = self.dut
        await FallingEdge(dut.clk)
        dut.i_in.value, dut.q_in.value, dut.reset.value, dut.tready.value = i, q, reset, tready
        await RisingEdge(dut.clk)
        await ReadOnly()
        got = {}
        for n in NUMS:
            g = (unpack(getattr(dut, f'tdata{n}').value, n), int(getattr(dut, f'tvalid{n}').value))
            exp = self.models[n].step(i, q, reset)
            assert g == exp, f'SAMP_NUM {n}: (beat, tvalid) {g}, model {exp}, input {(i, q, reset)}'
            got[n] = g
        return got


@cocotb.test()
async def test_random(dut):
    """Random input, full scale included, with random reset and tready."""
    rng = random.Random(1)
    tb = TB(dut)
    await tb.clock(0, 0, reset=1)

    def value():
        kind = rng.random()
        return IMAX if kind < 0.05 else IMIN if kind < 0.1 else rng.randint(IMIN, IMAX)

    for _ in range(2000):
        await tb.clock(value(), value(), int(rng.random() < 0.02), rng.randint(0, 1))


@cocotb.test()
async def test_step(dut):
    """Reset holds tvalid low; then a step from 0 to (a, b) ramps over the
    beat of its clock and is reached at pair 0 of the next: I at even
    slots, Q at odd, gain 2**-(IN_DW - SAMP_DW). tready low changes nothing."""
    tb = TB(dut)
    for _ in range(3):
        got = await tb.clock(0, 0, reset=1)
        assert all(g == ([0] * n, 0) for n, g in got.items()), f'during reset: {got}'
    await tb.clock(0, 0)
    a, b = 100 << IN_DW - SAMP_DW + 4, -(60 << IN_DW - SAMP_DW + 4)
    got = await tb.clock(a, b, tready=0)
    for n, (beat, tvalid) in got.items():
        pairs = n // 2
        assert tvalid == 1
        assert beat[0::2] == [(a * k // pairs) >> IN_DW - SAMP_DW for k in range(pairs)], f'SAMP_NUM {n}: I {beat}'
        assert beat[1::2] == [(b * k // pairs) >> IN_DW - SAMP_DW for k in range(pairs)], f'SAMP_NUM {n}: Q {beat}'
    got = await tb.clock(a, b, tready=0)
    for n, (beat, tvalid) in got.items():
        assert beat == [a >> IN_DW - SAMP_DW, b >> IN_DW - SAMP_DW] * (n // 2), f'SAMP_NUM {n}: settled {beat}'


@cocotb.test()
async def test_full_scale(dut):
    """Ramps between the extremes stay in range (the model check), and
    settle at the input."""
    tb = TB(dut)
    await tb.clock(0, 0, reset=1)
    for i, q in ((IMAX, IMIN), (IMIN, IMAX), (IMAX, IMIN), (IMAX, IMAX), (IMIN, IMIN), (IMIN, IMIN)):
        got = await tb.clock(i, q)
    for n, (beat, _) in got.items():
        assert beat == [IMIN >> IN_DW - SAMP_DW] * n, f'SAMP_NUM {n}: {beat}'
