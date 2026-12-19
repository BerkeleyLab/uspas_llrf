"""llrf_core_ip, the top `uspas-llrf-core gen` writes (step 19d), with the
core-only map, AXI4-Lite and AXI-Stream (ip_axis/): a smoke test at the
generated ports. The register map comes from the IP's own JSON. Every
single-word rw register written and read back through the bridge; the dsp
status bank's 64-bit timestamp snapshot; the streams' handshakes. The bridge
itself is tested in rtl/tests/axil_lb_bridge, the core behind it in 19d2."""
import json
import random
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, ReadOnly, RisingEdge
from cocotbext.axi import AxiLiteBus, AxiLiteMaster, AxiResp

IP_DIR = Path(__file__).resolve().parents[3] / 'build_ip' / 'ip_axis'  # rtl/ip_rules.mk
REGS = json.loads((IP_DIR / 'gen' / 'llrf_shell.json').read_text())
META = REGS.pop('__metadata__')
TS_STEP = (1 << 26) + 1  # the timestamp's low word wraps every 64 dsp clocks


def mask(width):
    return (1 << width) - 1


def stream_ports(dut, prefix):
    return sorted(n[:-len('_tdata')] for n in dir(dut) if n.startswith(prefix) and n.endswith('_tdata'))


class TB:
    def __init__(self, dut):
        self.dut = dut
        self.ts_history = []
        self.rx = stream_ports(dut, 's_axis_rx')
        self.drive = stream_ports(dut, 'm_axis_drive')
        dut.s_axi_aresetn.value = 0
        dut.evr_timestamp.value = 0
        for name, value in (('ext_trigger', 0), ('evr_trig', 0), ('drive_permit', 1), ('slow_permit', 1),
                            ('arc_permit', 0b111), ('drive_arm', 0)):
            getattr(dut, name).value = value
        for s in self.rx:
            getattr(dut, f'{s}_tdata').value = 0
            getattr(dut, f'{s}_tvalid').value = 1
        for s in self.drive:
            getattr(dut, f'{s}_tready').value = 1
        cocotb.start_soon(Clock(dut.lb_clk, 10, unit='ns').start())
        cocotb.start_soon(Clock(dut.dsp_clk, 8, unit='ns').start())
        self.axi = AxiLiteMaster(AxiLiteBus.from_prefix(dut, 's_axi'), dut.lb_clk, dut.s_axi_aresetn,
                                 reset_active_level=False)

    async def start(self):
        cocotb.start_soon(self.timestamp())
        await ClockCycles(self.dut.lb_clk, 5)
        self.dut.s_axi_aresetn.value = 1
        await ClockCycles(self.dut.lb_clk, 30)

    async def timestamp(self):
        dut, ts = self.dut, 0x0000_0007_ffff_ff00
        while True:
            await RisingEdge(dut.dsp_clk)
            ts = (ts + TS_STEP) & mask(64)
            dut.evr_timestamp.value = ts
            self.ts_history.append((cocotb.utils.get_sim_time('ns'), ts))

    async def write(self, addr, value):
        resp = await self.axi.write(addr * 4, (value & mask(32)).to_bytes(4, 'little'))
        assert resp.resp == AxiResp.OKAY, f'write 0x{addr:05x}: {resp.resp}'

    async def read(self, addr):
        resp = await self.axi.read(addr * 4, 4)
        assert resp.resp == AxiResp.OKAY, f'read 0x{addr:05x}: {resp.resp}'
        return int.from_bytes(resp.data, 'little')


@cocotb.test()
async def test_registers(dut):
    """Every single-word rw register: a random word written (bit 0 clear, so
    the strobes stay quiet) and read back from the mirror."""
    assert META['config']['bus'] == 'axil' and META['config']['io'] == 'axis', META
    rng = random.Random(1)
    tb = TB(dut)
    await tb.start()
    regs = [(n, e['base_addr']) for n, e in REGS.items() if e['access'] == 'rw' and e['addr_width'] == 0]
    assert len(regs) > 20
    written = {}
    for name, addr in regs:
        written[name] = rng.getrandbits(32) & ~1
        await tb.write(addr, written[name])
    for name, addr in regs:
        got = await tb.read(addr)
        assert got == written[name], f'{name}: read 0x{got:08x}, wrote 0x{written[name]:08x}'


@cocotb.test()
async def test_snapshot(dut):
    """evr_live_ts_lo then evr_live_ts_hi: one timestamp driven during the
    reads (the bridge prefills the dsp bank on slot 0)."""
    tb = TB(dut)
    await tb.start()
    lo, hi = REGS['evr_live_ts_lo']['base_addr'], REGS['evr_live_ts_hi']['base_addr']
    for n in range(10):
        t0 = cocotb.utils.get_sim_time('ns')
        ts_lo = await tb.read(lo)
        ts = await tb.read(hi) << 32 | ts_lo
        t1 = cocotb.utils.get_sim_time('ns')
        assert any(t0 <= t <= t1 and v == ts for t, v in tb.ts_history), f'read {n}: 0x{ts:016x}'


@cocotb.test()
async def test_streams(dut):
    """Per receive channel an I and a Q stream, always ready; per drive one
    stream, valid out of reset; as many as the IP was generated with."""
    tb = TB(dut)
    cfg = META['config']
    assert len(tb.rx) == 2 * cfg['n_in'], tb.rx
    assert len(tb.drive) == 2, tb.drive
    await tb.start()
    await RisingEdge(dut.dsp_clk)
    await ReadOnly()
    for s in tb.rx:
        assert int(getattr(dut, f'{s}_tready').value) == 1, s
    for s in tb.drive:
        assert int(getattr(dut, f'{s}_tvalid').value) == 1, s
        assert len(getattr(dut, f'{s}_tdata')) == cfg['samp_out'] * 16, s
