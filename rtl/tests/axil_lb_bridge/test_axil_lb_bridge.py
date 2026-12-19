"""axil_lb_bridge.sv on llrf_core's register file (core-only map,
uspas_llrf_core/designs/core_only.py), driven by cocotbext-axi's AXI4-Lite
master: every register written and read back, the dsp status bank's
multi-word snapshot consistent, back-to-back and concurrent transactions,
partial strobes, unmapped addresses. Throughout, monitors on the segment
check the localbus timing the core needs: lb_read held READ_DELAY cycles on
one address, WRITE_GAP cycles after a write, a prefill only before a read of
the bank's slot 0 and PREFILL_WAIT cycles ahead of it, and jit_rad_gateway's
lb_error never set."""
import json
import random
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Combine, ReadOnly, RisingEdge, Timer
from cocotbext.axi import AxiLiteBus, AxiLiteMaster, AxiResp

from uspas_llrf_core import designs
from uspas_llrf_core.regmap import DSP_STATUS_BASE, load_map

CORE_DIR = Path(__file__).resolve().parents[3] / 'build_ip' / 'ip_core_only'  # rtl/ip_rules.mk
REGS = {k: v for k, v in json.loads((CORE_DIR / 'gen' / 'llrf_shell.json').read_text()).items()
        if k != '__metadata__'}  # gen's record of how it made the map
MAP = {r.name: r for r in load_map(str(Path(designs.__file__).parent / 'core_only.py')).regs}
READ_DELAY, WRITE_GAP, PREFILL_WAIT = 3, 8, 32  # the bridge's defaults
TS_STEP = (1 << 26) + 1  # the timestamp's low word wraps every 64 dsp clocks
UPPER = 0x8000_0000      # an address bit above the segment: not decoded


def mask(width):
    return (1 << width) - 1


class TB:
    def __init__(self, dut):
        self.dut = dut
        self.errors = []
        self.prefills = 0
        self.ts_history = []  # (sim time, evr_timestamp), every dsp clock
        dut.s_axi_aresetn.value = 0
        dut.evr_timestamp.value = 0
        cocotb.start_soon(Clock(dut.lb_clk, 10, unit='ns').start())
        cocotb.start_soon(Clock(dut.dsp_clk, 8, unit='ns').start())
        self.axi = AxiLiteMaster(AxiLiteBus.from_prefix(dut, 's_axi'), dut.lb_clk, dut.s_axi_aresetn,
                                 reset_active_level=False)

    async def start(self):
        cocotb.start_soon(self.timestamp())
        await ClockCycles(self.dut.lb_clk, 5)
        self.dut.s_axi_aresetn.value = 1
        await ClockCycles(self.dut.lb_clk, 5)
        cocotb.start_soon(self.monitor())
        # the core comes out of reset: lb_xdomain and the gateway settle
        await ClockCycles(self.dut.lb_clk, 20)

    async def timestamp(self):
        """evr_timestamp: a 64-bit count by TS_STEP from near a low-word
        wrap, so a snapshot taken from two instants shows."""
        dut, ts = self.dut, 0x0000_0007_ffff_ff00
        while True:
            await RisingEdge(dut.dsp_clk)
            ts = (ts + TS_STEP) & mask(64)
            dut.evr_timestamp.value = ts
            self.ts_history.append((cocotb.utils.get_sim_time('ns'), ts))

    async def monitor(self):
        """The segment, every lb_clk: the bridge's timing (see the module
        docstring) and lb_error."""
        dut, errors = self.dut, self.errors
        regs = dut.core.regs
        last_write = last_prefill = None
        read_run, read_addr = 0, None
        cycle = 0
        while True:
            await RisingEdge(dut.lb_clk)
            await ReadOnly()
            cycle += 1
            write, read, prefill = int(dut.lb_write.value), int(dut.lb_read.value), int(dut.lb_prefill.value)
            addr = int(dut.lb_addr.value)
            if int(regs.lb_error.value):
                errors.append(f'cycle {cycle}: lb_error')
            if (write or prefill or (read and not read_run)) and last_write is not None \
                    and cycle - last_write < WRITE_GAP:
                errors.append(f'cycle {cycle}: a transaction {cycle - last_write} cycles after a write')
            if write:
                last_write = cycle
            if prefill:
                self.prefills += 1
                last_prefill = cycle
                if addr != DSP_STATUS_BASE:
                    errors.append(f'cycle {cycle}: prefill at 0x{addr:05x}')
            if read:
                if read_run and addr != read_addr:
                    errors.append(f'cycle {cycle}: lb_addr changed during a read')
                if not read_run and addr == DSP_STATUS_BASE and (last_prefill is None
                                                                 or cycle - last_prefill < PREFILL_WAIT):
                    errors.append(f'cycle {cycle}: read of slot 0 without a prefill {PREFILL_WAIT} cycles ahead')
                read_run, read_addr = read_run + 1, addr
            elif read_run:
                if read_run != READ_DELAY:
                    errors.append(f'cycle {cycle}: lb_read held {read_run} cycles')
                read_run = 0

    def check(self):
        assert not self.errors, '\n'.join(self.errors[:20])

    async def write(self, addr, value, upper=0):
        resp = await self.axi.write(upper | addr * 4, (value & mask(32)).to_bytes(4, 'little'))
        assert resp.resp == AxiResp.OKAY, f'write 0x{addr:05x}: {resp.resp}'

    async def read(self, addr, upper=0):
        resp = await self.axi.read(upper | addr * 4, 4)
        assert resp.resp == AxiResp.OKAY, f'read 0x{addr:05x}: {resp.resp}'
        return int.from_bytes(resp.data, 'little')

    def domain_value(self, name):
        """The register's copy in its clock domain (the generated register
        file), after lb_xdomain."""
        return int(getattr(self.dut.core.regs, name).value)

    def snapshot_ok(self, ts, t0, t1):
        """ts is one evr_timestamp value driven between t0 and t1 (ns)."""
        return any(t0 <= t <= t1 and v == ts for t, v in self.ts_history)


def rw_regs():
    """The single-word rw registers: name, address, width, kind."""
    return [(name, e['base_addr'], e['data_width'], MAP[name].kind) for name, e in REGS.items()
            if e['access'] == 'rw' and e['addr_width'] == 0]


@cocotb.test()
async def test_registers(dut):
    """Every single-word rw register, written with a random 32-bit value and
    read back (the readback mirror keeps the word), and its copy in its
    clock domain (the written value's low bits); strobes written with bit 0
    clear, so dsp_reset and the like stay quiet. The windows: the interlock
    thresholds (mirrored) and some entries of each modulation and
    feed-forward table (data_width bits, sign extended)."""
    rng = random.Random(1)
    tb = TB(dut)
    await tb.start()
    regs = rw_regs()
    written = {}
    for name, addr, width, kind in regs:
        v = rng.getrandbits(32) & ~(1 if kind == 'strobe' else 0)
        await tb.write(addr, v)
        written[name] = v
    for name, addr, width, kind in regs:
        got = await tb.read(addr)
        assert got == written[name], f'{name}: read 0x{got:08x}, wrote 0x{written[name]:08x}'
        if kind == 'rw':
            got = tb.domain_value(name)
            assert got == written[name] & mask(width), f'{name}: domain copy 0x{got:x}'
    for name, e in REGS.items():
        if e['access'] != 'rw' or e['addr_width'] == 0:
            continue
        offsets = rng.sample(range(1 << e['addr_width']), min(8, 1 << e['addr_width']))
        values = {k: rng.getrandbits(32) for k in offsets}
        for k, v in values.items():
            await tb.write(e['base_addr'] + k, v)
        for k, v in values.items():
            got = await tb.read(e['base_addr'] + k)
            if e['sign'] == 'signed':  # a table's RAM (modulation, feed-forward): data_width bits, sign extended
                w = e['data_width']
                v &= mask(w)
                v = (v - (1 << w) if v >> w - 1 else v) & mask(32)
            assert got == v, f'{name}[{k}]: read 0x{got:08x}, expected 0x{v:08x}'
    tb.check()


@cocotb.test()
async def test_snapshot(dut):
    """A read of the dsp bank's slot 0 (evr_live_ts_lo) prefills the bank;
    evr_live_ts_hi then reads the same snapshot, a timestamp driven between
    the AXI read's start and its end, however often the low word wraps.
    Reads of other slots do not prefill again."""
    tb = TB(dut)
    await tb.start()
    lo, hi = REGS['evr_live_ts_lo']['base_addr'], REGS['evr_live_ts_hi']['base_addr']
    assert lo == DSP_STATUS_BASE
    for n in range(40):
        t0 = cocotb.utils.get_sim_time('ns')
        p0 = tb.prefills
        ts_lo = await tb.read(lo)
        ts_hi = await tb.read(hi)
        ts_hi2 = await tb.read(hi, upper=UPPER)
        t1 = cocotb.utils.get_sim_time('ns')
        ts = ts_hi << 32 | ts_lo
        assert tb.prefills == p0 + 1, f'read {n}: {tb.prefills - p0} prefills'
        assert ts_hi2 == ts_hi, f'read {n}: slot 1 changed without a prefill: 0x{ts_hi:x}, 0x{ts_hi2:x}'
        assert tb.snapshot_ok(ts, t0, t1), f'read {n}: 0x{ts:016x} is no timestamp of the read'
        await Timer(random.Random(n).randint(1, 200), unit='ns')
    tb.check()


@cocotb.test()
async def test_back_to_back(dut):
    """Writes and reads issued together, back to back on each channel and
    with random pauses (AXI handshakes held off), reads of the mirror and of
    the snapshot among them: every write lands, every read returns."""
    rng = random.Random(2)
    tb = TB(dut)
    await tb.start()

    def pauses():
        while True:
            yield rng.random() < 0.3

    regs = [r for r in rw_regs() if r[3] == 'rw']
    for rnd in range(3):
        if rnd:
            for ch in (tb.axi.write_if.aw_channel, tb.axi.write_if.w_channel, tb.axi.write_if.b_channel,
                       tb.axi.read_if.ar_channel, tb.axi.read_if.r_channel):
                ch.set_pause_generator(pauses())
        batch = rng.sample(regs, 24)
        values = {name: rng.getrandbits(32) for name, *_ in batch}
        # the first half written, then read while the second half is written
        first, second = batch[:12], batch[12:]
        await Combine(*[cocotb.start_soon(tb.write(addr, values[name])) for name, addr, *_ in first])
        ws = [cocotb.start_soon(tb.write(addr, values[name])) for name, addr, *_ in second]
        rs = {name: cocotb.start_soon(tb.read(addr)) for name, addr, *_ in first}
        rs['evr_live_ts_lo'] = cocotb.start_soon(tb.read(DSP_STATUS_BASE))
        await Combine(*ws, *rs.values())
        for name, addr, *_ in first:
            got = rs[name].result()
            assert got == values[name], f'round {rnd}, {name}: read 0x{got:08x}, wrote 0x{values[name]:08x}'
        await ClockCycles(dut.lb_clk, 10)
        for name, addr, width, _ in batch:
            got = tb.domain_value(name)
            assert got == values[name] & mask(width), f'round {rnd}, {name}: domain copy 0x{got:x}'
    tb.check()


@cocotb.test()
async def test_responses(dut):
    """A write with partial byte strobes answers SLVERR and changes nothing;
    an address in no window reads 32'hfaceface; the bits above the segment
    are not decoded."""
    tb = TB(dut)
    await tb.start()
    name, addr, width, _ = next(r for r in rw_regs() if r[3] == 'rw' and r[2] >= 16)
    await tb.write(addr, 0x1234_5678)
    resp = await tb.axi.write(addr * 4, b'\xaa\xbb')
    assert resp.resp == AxiResp.SLVERR, f'partial write: {resp.resp}'
    assert await tb.read(addr) == 0x1234_5678
    assert tb.domain_value(name) == 0x1234_5678 & mask(width)
    await tb.write(addr, 0x0bad_cafe, upper=UPPER)
    assert await tb.read(addr) == 0x0bad_cafe
    assert await tb.read(0x0f000) == 0xfaceface
    tb.check()
