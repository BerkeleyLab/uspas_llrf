"""axis_averager.sv against uspas_llrf_core.model.axis.AxisAverager: bit-accurate
on every clock with random samples and tvalid gaps, plus the gain at full
scale, the latency and the sample order of a beat."""
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge

from uspas_llrf_core.model.axis import AxisAverager

SAMP_DW, OUT_DW = 16, 18
SMAX, SMIN = (1 << SAMP_DW - 1) - 1, -(1 << SAMP_DW - 1)
NUMS = (16, 2)


def pack(samples):
    """Sample k at [SAMP_DW*k +: SAMP_DW]."""
    mask = (1 << SAMP_DW) - 1
    return sum((s & mask) << SAMP_DW * k for k, s in enumerate(samples))


class TB:
    def __init__(self, dut):
        self.dut = dut
        for n in NUMS:
            getattr(dut, f'tdata{n}').value = 0
            getattr(dut, f'tvalid{n}').value = 0
        cocotb.start_soon(Clock(dut.clk, 4, unit='ns').start())
        self.models = {n: AxisAverager(SAMP_DW, n, OUT_DW) for n in NUMS}

    async def beat(self, beats):
        """One clock; beats: {n: (samples, tvalid)}. Returns {n: (data,
        valid)} after the edge, checked against the model."""
        dut = self.dut
        await FallingEdge(dut.clk)
        for n, (samples, tvalid) in beats.items():
            getattr(dut, f'tdata{n}').value = pack(samples)
            getattr(dut, f'tvalid{n}').value = tvalid
        await RisingEdge(dut.clk)
        await ReadOnly()
        got = {}
        for n, (samples, tvalid) in beats.items():
            assert int(getattr(dut, f'tready{n}').value) == 1, f'SAMP_NUM {n}: tready low'
            g = (getattr(dut, f'data{n}').value.to_signed(), int(getattr(dut, f'valid{n}').value))
            exp = self.models[n].step(samples, tvalid)
            assert g == exp, f'SAMP_NUM {n}: (data, valid) {g}, model {exp}, samples {samples}, tvalid {tvalid}'
            got[n] = g
        return got


@cocotb.test()
async def test_random(dut):
    """Random samples, full-scale ones included, with random tvalid gaps."""
    rng = random.Random(1)
    tb = TB(dut)

    def samples(n):
        kind = rng.random()
        if kind < 0.05:
            return [SMAX] * n
        if kind < 0.1:
            return [SMIN] * n
        return [rng.randint(SMIN, SMAX) for _ in range(n)]

    for _ in range(2000):
        await tb.beat({n: (samples(n), int(rng.random() < 0.7)) for n in NUMS})


@cocotb.test()
async def test_gain_latency(dut):
    """A constant beat x reads x * 2**(OUT_DW - SAMP_DW) one clock later; a
    beat without tvalid changes nothing."""
    tb = TB(dut)
    gain = 1 << OUT_DW - SAMP_DW
    for x in (0, 1, -1, 1234, -4321, SMAX, SMIN):
        got = await tb.beat({n: ([x] * n, 1) for n in NUMS})
        for n in NUMS:
            assert got[n] == (x * gain, 1), f'SAMP_NUM {n}: constant {x} reads {got[n]}'
        got = await tb.beat({n: ([x + 7] * n, 0) for n in NUMS})
        for n in NUMS:
            assert got[n] == (x * gain, 0), f'SAMP_NUM {n}: a beat without tvalid changed data: {got[n]}'


@cocotb.test()
async def test_sample_order(dut):
    """One sample in each slot in turn: every slot weighs the same."""
    tb = TB(dut)
    for n in NUMS:
        for k in range(n):
            s = [0] * n
            s[k] = 1 << SAMP_DW - 2
            got = await tb.beat({n: (s, 1)})
            exp = (s[k] << OUT_DW - SAMP_DW) // n
            assert got[n][0] == exp, f'SAMP_NUM {n}: slot {k} reads {got[n][0]}, expected {exp}'
