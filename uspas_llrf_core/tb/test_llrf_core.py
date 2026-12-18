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
