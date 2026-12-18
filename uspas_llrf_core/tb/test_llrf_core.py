"""The core's cocotb tests on llrf_core_ip (AXI4-Lite, baseband I/O), as
`uspas-llrf-core test` runs them (runner.py): the Marble shell's tests at
baseband, with the USPAS DSP configuration. The runner names the IP
directory (LLRF_CORE_IP) and the design file of its register map
(LLRF_CORE_DESIGN)."""
import os
import random
from pathlib import Path

import cocotb

from .llrf_core_tb import TB_llrf_core

IP_DIR = Path(os.environ.get('LLRF_CORE_IP', 'llrf_core_ip'))
REGMAP_JSON = str(IP_DIR / 'gen' / 'llrf_shell.json')


class TB(TB_llrf_core):
    design = os.environ.get('LLRF_CORE_DESIGN') or TB_llrf_core.design


def make_tb(dut, **kw):
    return TB(dut, f_config='USPAS', regmap_json_path=REGMAP_JSON, **kw)


@cocotb.test(timeout_time=600, timeout_unit='us')
@cocotb.parametrize(
    amp_exp=[25000, 50000],
    phs_exp=[-100, 45, 270],
    loop=['loop0', 'loop1']
)
async def test(dut, amp_exp, phs_exp, loop):
    tb = make_tb(dut, wave_samp_per=random.randint(1, 8), amp_exp=amp_exp, phs_exp=phs_exp)
    await tb.test_open_loop(loop)
    await tb.test_fast_interlock(loop)
    await tb.test_record_stop(loop)
    await tb.test_close_loop(loop)


@cocotb.test(timeout_time=200, timeout_unit='us')
@cocotb.parametrize(loop=['loop0', 'loop1'])
async def test_pulse_modulation(dut, loop):
    await make_tb(dut).test_pulse_modulation(loop)


@cocotb.test(timeout_time=300, timeout_unit='us')
@cocotb.parametrize(loop=['loop0', 'loop1'])
async def test_shorten_mid_count(dut, loop):
    await make_tb(dut).test_shorten_mid_count(loop)


@cocotb.test(timeout_time=100, timeout_unit='us')
async def test_buf_delay(dut):
    await make_tb(dut).test_buf_delay()


@cocotb.test(timeout_time=200, timeout_unit='us')
async def test_sin_phase_snapshot(dut):
    await make_tb(dut).test_sin_phase_snapshot()


@cocotb.test(timeout_time=100, timeout_unit='us')
async def test_soft_drive_enable(dut):
    await make_tb(dut).test_soft_drive_enable()


@cocotb.test(timeout_time=100, timeout_unit='us')
async def test_arc_inlk(dut):
    await make_tb(dut).test_arc_inlk()


# The loop's delay limit (doc/loop_latency.md): the core's own delay (the two
# CORDICs of dsp_core, 21 clocks each, and the PI) and its step and
# disturbance settling on the loopback, at test_close_loop's gains, with and
# without loop_delay clocks more. At 4 times those gains, or 90 clocks more,
# the loop oscillates: measured and logged, not asserted.
LOOP_LATENCY = 45
SETTLING = {(0, 1): (1100, 350), (45, 1): (3600, 2500)}  # (step, disturbance) bounds, dsp clocks to 0.1 %


@cocotb.test(timeout_time=400, timeout_unit='us')
@cocotb.parametrize(loop_delay=[0, 45, 90], gain=[1, 4])
async def test_loop_settling(dut, loop_delay, gain):
    tb = make_tb(dut, amp_exp=50000, phs_exp=45)
    tb.loop_delay = loop_delay
    res = await tb.measure_loop_settling('loop0', gain=gain)
    if (loop_delay, gain) in SETTLING:
        assert res['latency'] == LOOP_LATENCY, res
        step, dist = SETTLING[loop_delay, gain]
        assert res['step'] is not None and res['step'] <= step, res
        assert res['disturbance'] is not None and res['disturbance'] <= dist, res


# The feed-forward tables (D45): with the tables holding the drive the loop
# needs, a closed-loop pulse is settled as soon as its field arrives
# (FF_LATENCY + loop_delay clocks after the pulse starts), leaving the PI only
# the residual. Without them the PI builds the drive: 1041 clocks at
# loop_delay 0, past the pulse's end at 45 (these gains).
@cocotb.test(timeout_time=5000, timeout_unit='us')
@cocotb.parametrize(loop_delay=[0, 45])
async def test_loop_feedforward(dut, loop_delay):
    tb = make_tb(dut, amp_exp=50000, phs_exp=45)
    tb.loop_delay = loop_delay
    res = await tb.measure_pulse_feedforward('loop0')
    assert res['ff'] is not None and res['ff'] <= tb.FF_LATENCY + loop_delay + 4, res
    assert res['no_ff'] is None or res['no_ff'] >= 10 * res['ff'], res
