from uspas_llrf.tests.test_llrf_shell import TB_llrf_shell
import cocotb
import random


@cocotb.test(timeout_time=600, timeout_unit='us')
@cocotb.parametrize(
    amp_exp=[15000, 30000],
    phs_exp=[-100, 45, 270],
    loop=['loop0', 'loop1']
)
async def test(dut, amp_exp, phs_exp, loop):
    tb = TB_llrf_shell(
        dut,
        f_config='USPAS',
        wave_samp_per=random.randint(1, 8),
        amp_exp=amp_exp, phs_exp=phs_exp,
        regmap_json_path='../../llrf_shell.json')
    await tb.test_open_loop(loop)
    await tb.test_fast_interlock(loop)
    await tb.test_record_stop(loop)
    await tb.test_close_loop(loop)


@cocotb.test(timeout_time=200, timeout_unit='us')
@cocotb.parametrize(loop=['loop0', 'loop1'])
async def test_pulse_modulation(dut, loop):
    tb = TB_llrf_shell(dut, f_config='USPAS', regmap_json_path='../../llrf_shell.json')
    await tb.test_pulse_modulation(loop)


@cocotb.test(timeout_time=300, timeout_unit='us')
@cocotb.parametrize(loop=['loop0', 'loop1'])
async def test_shorten_mid_count(dut, loop):
    tb = TB_llrf_shell(dut, f_config='USPAS', regmap_json_path='../../llrf_shell.json')
    await tb.test_shorten_mid_count(loop)


@cocotb.test(timeout_time=100, timeout_unit='us')
async def test_buf_delay(dut):
    tb = TB_llrf_shell(dut, f_config='USPAS', regmap_json_path='../../llrf_shell.json')
    await tb.test_buf_delay()


@cocotb.test(timeout_time=200, timeout_unit='us')
async def test_sin_phase_snapshot(dut):
    tb = TB_llrf_shell(dut, f_config='USPAS', regmap_json_path='../../llrf_shell.json')
    await tb.test_sin_phase_snapshot()


@cocotb.test(timeout_time=100, timeout_unit='us')
async def test_soft_drive_enable(dut):
    tb = TB_llrf_shell(dut, f_config='USPAS', regmap_json_path='../../llrf_shell.json')
    await tb.test_soft_drive_enable(status=False)  # no lb_prefill in test_llrf_shell.sv
