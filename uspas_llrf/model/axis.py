"""The AXI-Stream front-ends of the portable core (rtl/dsp/axis_averager.sv,
rtl/dsp/axis_interpolator.sv), bit-accurate, one call per clock."""


class AxisAverager:
    """SAMP_NUM samples per beat into one: the sum times
    2**(OUT_DW - SAMP_DW) / SAMP_NUM, rounded down; registered (one clock),
    held through beats without tvalid."""

    def __init__(self, samp_dw=16, samp_num=16, out_dw=18):
        assert samp_num & (samp_num - 1) == 0 and out_dw >= samp_dw
        self.samp_dw, self.samp_num, self.out_dw = samp_dw, samp_num, out_dw
        self.shift = samp_num.bit_length() - 1 - (out_dw - samp_dw)
        self.data, self.valid = 0, 0

    def average(self, samples):
        """The value of a beat (signed samples)."""
        s = sum(samples)
        return s >> self.shift if self.shift >= 0 else s << -self.shift

    def step(self, samples, tvalid=1):
        """One clock: (data, valid) after the edge."""
        assert len(samples) == self.samp_num
        if tvalid:
            self.data = self.average(samples)
        self.valid = tvalid
        return self.data, self.valid


class AxisInterpolator:
    """One I/Q pair per clock into SAMP_NUM samples per beat, I and Q
    interleaved: pair k = prev + (cur - prev) * k / N, N = SAMP_NUM / 2,
    times 2**-(IN_DW - SAMP_DW), rounded down; registered."""

    def __init__(self, in_dw=18, samp_dw=16, samp_num=16):
        n = samp_num // 2
        assert n & (n - 1) == 0 and 2 * n == samp_num and in_dw >= samp_dw
        self.n, self.shift = n, n.bit_length() - 1 + in_dw - samp_dw
        self.prev = (0, 0)
        self.beat, self.tvalid = [0] * samp_num, 0

    def ramp(self, p, c):
        return [(p * self.n + (c - p) * k) >> self.shift for k in range(self.n)]

    def step(self, i, q, reset=0):
        """One clock: (signed samples of the beat, tvalid) after the edge."""
        if reset:
            self.prev, self.beat, self.tvalid = (0, 0), [0] * 2 * self.n, 0
        else:
            ri, rq = self.ramp(self.prev[0], i), self.ramp(self.prev[1], q)
            self.beat = [x for pair in zip(ri, rq) for x in pair]
            self.prev, self.tvalid = (i, q), 1
        return list(self.beat), self.tvalid
