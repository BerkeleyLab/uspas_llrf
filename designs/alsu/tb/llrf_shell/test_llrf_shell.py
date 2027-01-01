from uspas_llrf import WaveTrigSel
from uspas_llrf.tests.test_llrf_shell import TB_llrf_shell
from uspas_llrf_core.model.llrf_shell import DacDriveSel
from uspas_llrf_core.utils import wrap_phase
from cocotb.triggers import ClockCycles, RisingEdge
from cocotb.utils import get_sim_time
import cocotb
import numpy as np
import random


@cocotb.test(timeout_time=300, timeout_unit='us')
async def test_inlk_mode_default(dut):  # first: the state at load
    tb = TB_llrf_shell(dut, f_config='ALSU', amp_exp=15000, regmap_json_path='../../llrf_shell.json')
    await tb.test_inlk_mode_default()


@cocotb.test(timeout_time=600, timeout_unit='us')
@cocotb.parametrize(
    amp_exp=[15000, 30000],
    phs_exp=[-100, 45, 270],
)
async def test(dut, amp_exp, phs_exp, loop='loop0'):
    tb = TB_llrf_shell(
        dut,
        f_config='ALSU',
        wave_samp_per=random.randint(1, 8),
        amp_exp=amp_exp, phs_exp=phs_exp,
        regmap_json_path='../../llrf_shell.json')
    await tb.test_open_loop(loop)
    await tb.test_fast_interlock(loop)
    await tb.test_close_loop(loop)


@cocotb.test(timeout_time=600, timeout_unit='us')
@cocotb.parametrize(
    trig_sel=[WaveTrigSel.Always, WaveTrigSel.Internal]
)
async def test_cic_waves(dut, f_config='ALSU', amp_exp=15000, phs_exp=45,
                         trig_sel=WaveTrigSel.Always):
    tb = TB_llrf_shell(
        dut,
        f_config=f_config,
        wave_samp_per=random.randint(1, 8),
        amp_exp=amp_exp, phs_exp=phs_exp,
        regmap_json_path='../../llrf_shell.json')
    tb.log_banner('CIC waveform test')
    tb.llrf.init_regs.wave_trig_sel = trig_sel
    tb.llrf.init_regs.int_trigger_period = 3000
    await tb.write_init_regs()
    await tb.verify_init_regs()

    cocotb.log.warning(f'cic_wfm_gain: {tb.llrf.cic_wfm_gain:.3f}')
    # check phase reference adc only
    await tb.read_cic_waveform()  # flush buffer recorded across reconfiguration
    ch = 0 if tb.phaseref_adc < tb.loopback_adc else 1
    cic_meas = await tb.read_cic_waveform(ch)
    cic_meas = cic_meas[2:]  # XXX discard first 2 samples due to transient
    tb.check_sig(cic_meas.mean() / tb.llrf.cic_wfm_gain,
                 sig_name='phaseref_adc')


@cocotb.test(timeout_time=200, timeout_unit='us')
async def test_arc_inlk(dut):
    tb = TB_llrf_shell(dut, f_config='ALSU', regmap_json_path='../../llrf_shell.json')
    await tb.test_arc_inlk()


@cocotb.test(timeout_time=200, timeout_unit='us')
@cocotb.parametrize(loop=['loop0', 'loop1'])
async def test_pulse_modulation(dut, loop):
    tb = TB_llrf_shell(dut, f_config='ALSU', regmap_json_path='../../llrf_shell.json')
    await tb.test_pulse_modulation(loop)


@cocotb.test(timeout_time=100, timeout_unit='us')
async def test_buf_delay(dut):
    tb = TB_llrf_shell(dut, f_config='ALSU', regmap_json_path='../../llrf_shell.json')
    await tb.test_buf_delay()


@cocotb.test(timeout_time=200, timeout_unit='us')
async def test_sin_phase_snapshot(dut):
    tb = TB_llrf_shell(dut, f_config='ALSU', regmap_json_path='../../llrf_shell.json')
    await tb.test_sin_phase_snapshot()


class TB_dac1_reference(TB_llrf_shell):
    """ALSU's boot settings: DAC0 is loop 0's drive, here looped back to its
    feedback channel; DAC1 is loop 1's, the phase reference."""
    def select_drive(self, loop):
        assert self.llrf.init_regs.dac_drive_sel == DacDriveSel.I0I1

    def start_stimulus(self):
        self.feedback_dac = 0
        super().start_stimulus()

    async def dac_phasors(self, n=22):
        """DAC0 and DAC1 as phasors at the IF, over n periods of 11 clocks,
        on the time of the simulation, so that two calls compare."""
        s = []
        await RisingEdge(self.dut.dsp_clk)
        t0 = round(get_sim_time('ns') / round(self.llrf.config['DSP_CLK_CYCLE'], 1)) + 1
        for _ in range(11 * n):
            await RisingEdge(self.dut.dsp_clk)
            s.append([self.dut.dac_array_out[ch].value.to_signed() for ch in range(2)])
        lo = np.exp(-1j * self.llrf.omega * (t0 + np.arange(11 * n)))
        return 2 * (lo @ np.array(s)) / (11 * n)


@cocotb.test(timeout_time=2000, timeout_unit='us')
async def test_dac1_phase_reference(dut):
    """DAC1 as a phase reference: loop 0 closed on DAC0, loop 1 open with a
    constant amplitude, following loop 0's setpoint and phase ramp table in
    firmware. Both ramp together by 90 degrees; an interlock trip then turns
    DAC0 off and leaves DAC1 as it was; loop1_phs_setpoint is an offset."""
    tb = TB_dac1_reference(dut, f_config='ALSU', amp_exp=15000, phs_exp=45,
                           regmap_json_path='../../llrf_shell.json')
    init = tb.llrf.init_regs
    assert (init.drv0_permit_bypass, init.drv1_permit_bypass, init.loop1_phs_setpoint_sync) == (0, 1, 1)
    init.loop1_amp_setpoint, _ = tb.llrf.calc_open_loop_setp(15000, 0)
    await tb.test_close_loop('loop0')

    def angle(a, b):
        return wrap_phase(np.angle(a / b, deg=True))

    start = await tb.dac_phasors()
    # the ramp: 90 degrees over the first half of the table, then flat, 2^6 clocks per entry
    n_tab, res, turn = 64, 6, 90
    table = np.minimum(np.arange(n_tab) / (n_tab // 2 - 1), 1) * turn / 360 * (1 << 18)
    for ix, v in enumerate(table):
        await tb.lb.write_reg('loop0_phs_mod', int(v), ix)
    for name, v in (('pulse_start', 0), ('pulse_high_len', n_tab << res), ('pulse_res_shift', res),
                    ('mod_len', n_tab), ('phs_mod_enable', 0)):
        await tb.lb.write_reg(f'loop0_{name}', v)
    await tb.lb.write_reg('wave_trig_sel', int(WaveTrigSel.Software))
    await ClockCycles(dut.dsp_clk, (n_tab << res) + 100)  # a pulse from the former trigger ends
    await tb.lb.write_reg('loop0_phs_mod_enable', 1)
    await tb.lb.write_reg('soft_trigger', 1)
    between = []
    for _ in range((n_tab << res) // 2 // 44):
        d = await tb.dac_phasors(4)
        between.append(angle(*d) - angle(*start))
    await ClockCycles(dut.dsp_clk, 400)
    ramped = await tb.dac_phasors()
    cocotb.log.warning(f'ramped by {angle(ramped[0], start[0]):.3f} (closed), {angle(ramped[1], start[1]):.3f} deg (DAC1); '
                       f'DAC0 against DAC1 during the ramp: {min(between):.2f} to {max(between):.2f} deg')
    assert abs(wrap_phase(angle(ramped[1], start[1]) - turn)) < 0.1, 'DAC1 did not follow the ramp'
    assert abs(wrap_phase(angle(*ramped) - angle(*start))) < 0.2, 'DAC0 and DAC1 apart after the ramp'
    await tb.trip_fast_interlock()
    # the mask, then the latch reset: the permit drops, returns until the next
    # monitor sample (about 10 clocks), then drops for good
    await ClockCycles(dut.dsp_clk, 200)
    await tb.wait_drive_permit(0)
    await ClockCycles(dut.dsp_clk, 100)
    tripped = await tb.dac_phasors(8)
    cocotb.log.warning(f'trip: DAC0 {abs(ramped[0]):.0f} -> {abs(tripped[0]):.0f}, '
                       f'DAC1 {abs(ramped[1]):.0f} -> {abs(tripped[1]):.0f} counts, '
                       f'turned by {angle(tripped[1], ramped[1]):.3f} deg')
    assert abs(tripped[0]) < 2, 'DAC0 is on without a permit'
    assert abs(tripped[1] / ramped[1] - 1) < 1e-3, 'DAC1 changed with the permit'
    # the table over, DAC1 is back at the setpoint; its own setpoint is an offset
    await ClockCycles(dut.dsp_clk, n_tab << res)
    back = await tb.dac_phasors()
    await tb.lb.write_reg('loop1_phs_setpoint', round(20 / 360 * (1 << 18)))
    await ClockCycles(dut.dsp_clk, 100)
    offset = await tb.dac_phasors()
    cocotb.log.warning(f'after the table: {angle(back[1], start[1]):.3f} deg; with the offset '
                       f'{angle(offset[1], back[1]):.3f} deg')
    assert abs(angle(back[1], start[1])) < 0.1 and abs(angle(offset[1], back[1]) - 20) < 0.1


@cocotb.test(timeout_time=500, timeout_unit='us')
async def test_phs_setpoint_sync(dut):
    tb = TB_llrf_shell(dut, f_config='ALSU', amp_exp=15000, regmap_json_path='../../llrf_shell.json')
    await tb.test_phs_setpoint_sync()
