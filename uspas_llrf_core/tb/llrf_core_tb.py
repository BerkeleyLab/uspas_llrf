"""Testbench of llrf_core (step 19d): the tests of the loops, the buffers,
the interlocks and the pulse modulation, through the register map, with a
model of the expected values.

TB_llrf_core runs them on the IP that `uspas-llrf-core gen` writes
(llrf_core_ip, AXI4-Lite and baseband I/O): the phase reference channel is
driven with a constant phasor, and the active loop's drive is looped back,
with no latency (loop_delay clocks for test_loop_settling), to the loopback
and feedback channels. Its expected values
come from model/llrf_core.py (LLRFCore). `uspas-llrf-core test` builds and
runs it from the installed package (runner.py).

The Marble shell's testbench (app/uspas_llrf/tests/test_llrf_shell.py,
TB_llrf_shell) derives from it: the same tests through the shell's RX and TX
chains at IF, with LLRFShell's gains. A subclass provides the hooks:
make_model, make_master, start_clocks, start_stimulus, select_drive, the
scopes of the core's signals (core_scopes, core_loops), raw_adc and the ARC
detector outputs (arc_test_out, arc_reset_out).
"""
import collections
import logging
import os
import random
from dataclasses import asdict
from pprint import pformat

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.handle import Immediate
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

from .. import regmap
from ..model.dsp import DDS
from ..model.llrf_core import CORE_ONLY, LLRFCore
from ..model.pulse_modulator import PulseModulator, gen_mod_tables
from ..model.slow_bridge import SLOW_DATA_OFFSET, decode_slow_data, slow_data_n_words
from ..regmap import InlkFaultMode, WaveTrigSel
from ..utils import clip_int, dsp_config, wrap_phase


class TB_llrf_core:
    raw_adc = False  # the map has the raw ADC buffers and the ADC min/max (the shell's)
    loop_delay = 0  # dsp clocks of delay in the loopback (converters, cables): test_loop_settling
    LOOP_LATENCY = 45  # the core's own loop delay, dsp clocks (doc/loop_latency.md)
    FF_LATENCY = 24    # feed-forward entry (pulse_idx) to the drive, dsp clocks (loop_ctrl)
    loop_disturb = 0j  # added to the looped-back drive: test_loop_settling
    design = CORE_ONLY  # the design file of the IP's register map (the model's boot-time registers)

    def __init__(self, dut, f_config='USPAS', wave_samp_per=1,
                 amp_exp=None, phs_exp=None,
                 regmap_json_path='llrf_shell.json', dc_adcs=()):
        dut._log.setLevel(logging.INFO)
        self.dut = dut
        self.cbuf_aw = dut.CBUF_AW.value.to_unsigned()
        self.sig_buf_aw = dut.SIG_BUF_AW.value.to_unsigned()
        self.f_config = f_config
        config = dict(dsp_config[f_config])
        # Force CW mode to allow loop tests
        config['DRV0_PULSE_MODE'] = config['DRV1_PULSE_MODE'] = 0
        self.llrf = llrf = self.make_model(config, wave_samp_per, regmap_json_path)
        self.lb = self.make_master(regmap_json_path)
        self.log_banner(f'Simulating: {f_config}')
        self.start_clocks()

        # test bench setup
        self.loopback_dac, self.feedback_dac = 0, 1
        self.feedback_adc = llrf.feedback_adc
        self.phaseref_adc = llrf.phaseref_adc
        # pick a random available ADC channel for loopback test; DC channels
        # (dc_adcs, LEMP beam voltage and current) bypass the DDC on the monitor path
        self.dc_adcs = tuple(dc_adcs)
        available_adcs = [
            ch for ch in range(regmap.N_ADC)
            if ch not in [self.phaseref_adc, self.feedback_adc, *self.dc_adcs]]
        self.loopback_adc = random.choice(available_adcs)
        cocotb.log.warning(
            f'phaseref_adc: {self.phaseref_adc}, '
            f'loopback_adc: {self.loopback_adc}')
        # flattened signal array of N_ADC receive channels and N_DRIVE drives
        self.sig_names = {
            regmap.N_ADC + self.feedback_dac: 'feedback_dac',
            regmap.N_ADC + self.loopback_dac: 'loopback_dac',
            self.loopback_adc: 'loopback_adc',
            self.feedback_adc: 'feedback_adc',
            self.phaseref_adc: 'phaseref_adc'}
        self.llrf.init_regs.chan_keep = \
            (1 << self.phaseref_adc | 1 << self.loopback_adc)
        self.cic_chans = [
            int(b) for b in f'{self.llrf.init_regs.chan_keep:010b}'][::-1]
        self.cic_n_chan = self.cic_chans.count(1)
        self.cic_names = [
            self.sig_names[idx] for idx, enabled in enumerate(self.cic_chans)
            if enabled]  # lsb_mask==1: first chan is LSB
        cocotb.log.warning(f'cic chans: {self.cic_chans}')
        cocotb.log.warning(f'cic names: {self.cic_names}')
        self.amp_exp, self.phs_exp = self.init_test(amp_exp, phs_exp)
        self.start_stimulus()

    # --- hooks: llrf_core_ip (uspas-llrf-core gen, --bus axil --io plain)

    def make_model(self, config, wave_samp_per, regmap_json_path):
        return LLRFCore(config, wave_samp_per=wave_samp_per, design=self.design)

    def make_master(self, regmap_json_path):
        from .axil_master import AxiLiteAppMaster
        return AxiLiteAppMaster(self.dut, self.dut.lb_clk, self.dut.s_axi_aresetn,
                                regmap_json_path=regmap_json_path)

    def start_clocks(self):
        dut = self.dut
        cocotb.start_soon(Clock(dut.lb_clk, 8, unit="ns").start())
        dsp_clk_period = round(self.llrf.config['DSP_CLK_CYCLE'], 1)
        cocotb.start_soon(Clock(dut.dsp_clk, dsp_clk_period, unit="ns").start())

    @property
    def core(self):
        return self.dut.flat.core

    @property
    def core_scopes(self):
        """Where core_sig() looks for a signal, in order; then core_loops."""
        return (self.core, self.core.diag)

    @property
    def core_loops(self):
        return self.core.loops

    @property
    def arc_test_out(self):
        return self.dut.arc_test

    @property
    def arc_reset_out(self):
        return self.dut.arc_reset

    def start_stimulus(self):
        """The permits granted and the drives armed; the phase reference
        channel a constant phasor (with noise); the active loop's drive
        looped back to the loopback and feedback channels."""
        dut = self.dut
        dut.s_axi_aresetn.set(Immediate(0))  # now: the bus waits for release_reset (AxiLiteAppMaster)
        for name, value in (('ext_trigger', 0), ('evr_trig', 0), ('evr_timestamp', 0),
                            ('drive_permit', 1), ('slow_permit', 1), ('arc_permit', 0b111),
                            ('drive_arm', (1 << regmap.N_DRIVE) - 1)):
            getattr(dut, name).value = value
        for ch in range(regmap.N_ADC):
            self.rx(ch, 0)
        self.drive_loop = 0
        cocotb.start_soon(self.release_reset())
        cocotb.start_soon(self.drive_phaseref(self.phaseref_adc, self.amp_exp, self.phs_exp))
        cocotb.start_soon(self.loopback((self.loopback_adc, self.feedback_adc)))

    def select_drive(self, loop):
        """The loop whose drive is looped back."""
        self.drive_loop = int(loop[-1])

    async def release_reset(self):
        await ClockCycles(self.dut.lb_clk, 10)
        self.dut.s_axi_aresetn.value = 1

    def rx(self, ch, value, immediate=False):
        """Receive channel ch (sig_i, sig_q) set to the complex value."""
        i, q = (clip_int(x, 18) for x in (value.real, value.imag)) if value else (0, 0)
        for port, v in ((getattr(self.dut, f'rx{ch}_i'), i), (getattr(self.dut, f'rx{ch}_q'), q)):
            if immediate:
                port.set(Immediate(v))
            else:
                port.value = v

    async def drive_phaseref(self, ch=0, amp=0.0, phs=0.0, noise_amp=3):
        sig = amp * np.exp(1j * np.deg2rad(phs))
        while True:
            await RisingEdge(self.dut.dsp_clk)
            self.rx(ch, sig + complex(random.randint(-noise_amp, noise_amp), random.randint(-noise_amp, noise_amp)))

    async def loopback(self, chans):
        """The active loop's drive to the receive channels chans, loop_delay
        dsp clocks later (0 for none: the same clock), plus loop_disturb."""
        dut = self.dut
        line = collections.deque()
        while True:
            await RisingEdge(dut.dsp_clk)
            n = self.drive_loop
            line.append(complex(getattr(dut, f'drive{n}_i').value.to_signed(),
                                getattr(dut, f'drive{n}_q').value.to_signed()))
            v = line.popleft() if len(line) > self.loop_delay else 0j
            for ch in chans:
                self.rx(ch, v + self.loop_disturb, immediate=True)

    # --- common

    def core_scope(self, name):
        """The scope that holds the core's signal name: core_scopes in
        order, else core_loops."""
        for scope in self.core_scopes:
            try:
                getattr(scope, name)
                return scope
            except AttributeError:
                pass
        return self.core_loops

    def core_sig(self, name):
        """Internal signal of the core, see core_scope()."""
        return getattr(self.core_scope(name), name)

    def set_dac_drive_sel(self, loop='loop0'):
        """Drive the loopback and feedback channels by the active loop."""
        self.select_drive(loop)

    def log_banner(self, str):
        cocotb.log.info('*' * 20 + f"{str:^20s}" + '*' * 20)

    def init_test(self, amp_exp=None, phs_exp=None):
        if amp_exp is None:
            amp_exp = self.llrf.max_input
        else:
            assert amp_exp < self.llrf.max_input, \
                f"amp_exp {amp_exp:.3f} too high. " \
                f"max value : {self.llrf.max_input:.3f}"
        if phs_exp is None:
            phs_exp = random.randint(-180, 180)
        return amp_exp, phs_exp

    def check_sig(self, sig_meas, sig_name='signal'):
        """Check the measured signal against expected amplitude and phase."""
        amp_meas = np.abs(sig_meas)
        phs_meas = np.angle(sig_meas, deg=True)
        cocotb.log.warning(
            f"expected {sig_name:12s} mag: {self.amp_exp:8.2f} cnt,  "
            f"phs: {self.phs_exp:6.3f} deg")
        cocotb.log.warning(
            f"measured {sig_name:12s} mag: {amp_meas:8.2f} cnt,  "
            f"phs: {phs_meas:6.3f} deg")
        amp_err = abs(amp_meas - self.amp_exp) / self.amp_exp
        assert amp_err < 0.001, "amplitude out-of-bound of 0.1%"
        phs_err = abs(wrap_phase(phs_meas - self.phs_exp))
        assert phs_err < 0.1, "phase out-of-bound of 0.1 deg"

    async def read_inlk_task(self, chan=0):
        """Read inlk amplitude and phase from the local bus. """
        amp = await self.lb.read_reg('mon_amp', chan)
        phs = await self.lb.read_reg('mon_phs', chan)
        phs = self.llrf.decode_phase(phs, width=17, deg=False)
        return amp * np.exp(1j * phs)

    async def read_cic_waveform(self, chan=0):
        """Read average of waveform data from the circle buffer. """
        await self.lb.write_reg('circle_buf_flip', 1)
        # wait for circle buffer ready, rely on timeout_time for exceptions
        await RisingEdge(self.core_sig('cbuf_transferred'))
        assert await self.lb.read_reg('llrf_circle_ready')
        wfm = []
        n_samples = (1 << self.cbuf_aw) // self.cic_n_chan // 2
        for idx in range(n_samples):
            offset = self.cic_n_chan * idx * 2  # 2 for I/Q
            i = await self.lb.read_reg('circle_data', offset + chan * 2)
            q = await self.lb.read_reg('circle_data', offset + chan * 2 + 1)
            wfm.append(i + 1j * q)
        return np.array(wfm, dtype=np.complex64)

    async def flip_sig_buf(self):
        """Flip the IQ waveform buffers and wait for the write side to hand
        over a new bank. Waits on sig_buf_iq_transferred[0] directly rather
        than slow_snap, which only follows it when slow_snap_cic=0.
        Rely on timeout_time for exceptions.
        """
        await self.lb.write_reg('sig_buf_flip', 1)
        transferred = self.core_sig('sig_buf_iq_transferred')
        while True:
            await transferred.value_change
            if transferred.value.to_unsigned() & 1:
                break
        # the raw ADC buffers' ready bits, or (no raw buffers) the I/Q buffers'
        ready = 'sig_buf_ready' if self.lb.has_reg('sig_buf_ready') else 'sig_iq_buf_ready'
        assert await self.lb.read_reg(ready)

    async def snap_slow_data(self):
        """Flip the buffer the slow block is synchronized with, then wait
        for slow_ready. slow_snap_cic selects cbuf_transferred (CW LLRF
        using cic_waves) or sig_buf transfer (pulsed LLRF using IQ wfms).
        """
        if self.llrf.init_regs.slow_snap_cic:
            await self.read_cic_waveform()
        else:
            await self.flip_sig_buf()
        await self.wait_slow_ready()

    async def read_sig_buf(self, name='adc0_buf'):
        await self.flip_sig_buf()
        wfm = []
        for idx in range(1 << self.sig_buf_aw):
            s = await self.lb.read_reg(name, idx)
            wfm.append(s)
        return np.array(wfm)

    async def read_adc_min_max(self, chan=0):
        await self.snap_slow_data()
        min = await self.lb.read_reg('dsp_slow_adc_min', chan)
        max = await self.lb.read_reg('dsp_slow_adc_max', chan)
        return min, max

    async def write_init_regs(self):
        cocotb.log.debug(f'InitRegisters:\n{pformat(self.llrf.init_regs)}')
        for name, val in asdict(self.llrf.init_regs).items():
            await self.lb.write_reg(name, val)
        # single cycle, for resetting both up/down DDS
        await self.lb.write_reg('dsp_reset', 1)

    async def verify_init_regs(self):
        for name, val in asdict(self.llrf.init_regs).items():
            r = await self.lb.read_reg(name)
            assert r == val, f"Expected {name}:{val}, got {r}"

    async def test_open_loop(self, loop='loop0'):
        """
        Drive loopback_dac by 'loop' set points, check from loopback_adc
        """
        self.log_banner(f'Open Loop Test on {loop}')
        amp_setp, phs_setp = self.llrf.calc_open_loop_setp(
            self.amp_exp, self.phs_exp)
        setattr(self.llrf.init_regs, loop + '_amp_setpoint', amp_setp)
        setattr(self.llrf.init_regs, loop + '_phs_setpoint', phs_setp)
        self.set_dac_drive_sel(loop)
        await self.write_init_regs()
        await self.verify_init_regs()

        await self.read_cic_waveform()  # flush buffer recorded across reconfiguration
        self.log_banner('CIC Waveform')
        for i, name in enumerate(self.cic_names):
            cic_meas = await self.read_cic_waveform(i)
            self.check_sig(
                cic_meas.mean() / self.llrf.cic_wfm_gain, sig_name=name)

        self.log_banner('IQ Waveform')
        i_buf = await self.read_sig_buf(f'adc{self.phaseref_adc}_i_buf')
        q_buf = await self.read_sig_buf(f'adc{self.phaseref_adc}_q_buf')
        iq_avg = np.mean(i_buf + 1j * q_buf)
        self.check_sig(iq_avg / self.llrf.iq_buf_gain, sig_name='phaseref_adc')

        if self.raw_adc:  # the slow block's min/max of the raw ADC samples
            self.log_banner('Min / Max')
            for chan in [self.phaseref_adc, self.loopback_adc]:
                min, max = await self.read_adc_min_max(chan)
                assert abs(-self.amp_exp - min) / self.amp_exp < 0.1, \
                    "ADC min out of range"
                assert abs(self.amp_exp - max) / self.amp_exp < 0.1, \
                    "ADC min out of range"
                cocotb.log.warning(
                    f"measured {self.sig_names[chan]:12s} min: {min:8.2f} cnt,  "
                    f"max: {max:6.2f} cnt")

        self.log_banner('RF Monitors for Interlock')
        for chan in [self.phaseref_adc, self.loopback_adc]:
            inlk_meas = await self.read_inlk_task(chan)
            self.check_sig(inlk_meas / self.llrf.inlk_gain,
                           sig_name=self.sig_names[chan])

        # check base band loop output, drive_i_out / drive_q_out
        # assign sig_i_data[N_ADC+ch] = drive_i_out[ch];
        # assign sig_q_data[N_ADC+ch] = drive_q_out[ch];
        if loop == 'loop0':
            chan = 8
        elif loop == 'loop1':
            chan = 9
        inlk_meas = await self.read_inlk_task(chan)
        self.check_sig(inlk_meas / self.llrf.inlk_tx_gain,
                       sig_name=self.sig_names[chan])

    async def test_close_loop(self, loop='loop0', wait=2000):
        """
        Drive feedback_dac by 'loop' set points, check from feedback_adc
        """
        self.log_banner(f'Close Loop Test on {loop}')
        amp_setp, phs_setp = self.llrf.calc_close_loop_setp(
            self.amp_exp, self.phs_exp)
        # Setup loop parameters
        regs = [
            (loop + '_amp_setpoint', amp_setp),
            (loop + '_phs_setpoint', phs_setp),
            (loop + '_Kp_amp', 2000),
            (loop + '_Kp_phs', 5000),
            (loop + '_Ki_amp', 100),
            (loop + '_Ki_phs', 500),
        ]
        for name, val in regs:
            setattr(self.llrf.init_regs, name, val)
        self.set_dac_drive_sel(loop)
        await self.write_init_regs()
        await self.verify_init_regs()
        # Close loop
        regs = [
            (loop + '_amp_reset', 1),
            (loop + '_phs_reset', 1),
            (loop + '_amp_enable', 1),
            (loop + '_phs_enable', 1),
            (loop + '_amp_reset', 0),
            (loop + '_phs_reset', 0),
        ]
        for name, val in regs:
            await self.lb.write_reg(name, val)
        await ClockCycles(self.dut.dsp_clk, wait)  # settling time of loops
        inlk_meas = await self.read_inlk_task(self.feedback_adc)
        self.check_sig(inlk_meas / self.llrf.inlk_gain,
                       sig_name='feedback_adc')

    async def record_loop(self, loop, n):
        """n dsp clocks of the feedback channel and the loop's drive (complex),
        and whether loop_disturb was on, sampled after each rising edge."""
        dut, fb, d = self.dut, self.feedback_adc, int(loop[-1])
        rx, drv, dist = np.zeros(n, complex), np.zeros(n, complex), np.zeros(n, bool)
        for k in range(n):
            await RisingEdge(dut.dsp_clk)
            await ReadOnly()
            rx[k] = complex(getattr(dut, f'rx{fb}_i').value.to_signed(), getattr(dut, f'rx{fb}_q').value.to_signed())
            drv[k] = complex(getattr(dut, f'drive{d}_i').value.to_signed(),
                             getattr(dut, f'drive{d}_q').value.to_signed())
            dist[k] = self.loop_disturb != 0
        return rx, drv, dist

    async def measure_loop_settling(self, loop='loop0', gain=1, n_rec=6000, tol=1e-3):
        """Closed-loop step and disturbance response of the loop on the
        loopback (loop_delay clocks of delay), at gain times
        test_close_loop's gains (doc/loop_latency.md). The step: the
        integrators' reset released with the loop closed. The disturbance:
        10 % of the amplitude added in quadrature to the looped-back drive.
        Returns, in dsp clocks: latency (from the disturbance at the
        feedback channel to the drive's first move of 1 %), step and
        disturbance (until the feedback channel stays within tol of its final
        value; None if it does not within n_rec - 500 clocks), and the peak
        error after the disturbance, relative to the amplitude."""
        amp_setp, phs_setp = self.llrf.calc_close_loop_setp(self.amp_exp, self.phs_exp)
        regs = dict(amp_setpoint=amp_setp, phs_setpoint=phs_setp,
                    Kp_amp=2000 * gain, Kp_phs=5000 * gain, Ki_amp=100 * gain, Ki_phs=500 * gain)
        for name, val in regs.items():
            setattr(self.llrf.init_regs, f'{loop}_{name}', val)
        self.set_dac_drive_sel(loop)
        await self.write_init_regs()
        for name in ('amp_reset', 'phs_reset', 'amp_enable', 'phs_enable'):
            await self.lb.write_reg(f'{loop}_{name}', 1)
        await ClockCycles(self.dut.dsp_clk, 50)
        rec = cocotb.start_soon(self.record_loop(loop, n_rec))
        await ClockCycles(self.dut.dsp_clk, 20)
        for name in ('amp_reset', 'phs_reset'):
            await self.lb.write_reg(f'{loop}_{name}', 0)
        step, drv, _ = await rec
        rec = cocotb.start_soon(self.record_loop(loop, n_rec))
        await ClockCycles(self.dut.dsp_clk, 100)
        self.loop_disturb = 0.1 * self.amp_exp * np.exp(1j * np.deg2rad(self.phs_exp + 90))
        dist, drv_d, on = await rec
        self.loop_disturb = 0j

        final = step[-500:].mean()
        last = n_rec - 500

        def settle(x, start):
            bad = np.nonzero(np.abs(x[start:] - final) > tol * abs(final))[0]
            n = 0 if len(bad) == 0 else int(bad[-1]) + 1
            return n if start + n < last else None

        moved = np.nonzero(np.abs(np.diff(drv)) > 0.01 * abs(final))[0]
        t_on = int(np.argmax(on))  # the clock loop_disturb was set; the feedback channel has it from:
        t_dist = t_on + int(np.argmax(np.abs(dist[t_on:] - dist[t_on - 1]) > 0.01 * self.amp_exp))
        lat = np.nonzero(np.abs(drv_d[t_dist:] - drv_d[t_dist - 1]) > 0.01 * abs(drv_d[t_dist - 1]))[0]
        res = dict(latency=int(lat[0]) if len(lat) else None,
                   step=settle(step, int(moved[0]) if len(moved) else 0), disturbance=settle(dist, t_dist),
                   peak=float(np.max(np.abs(dist[t_dist:] - final)) / self.amp_exp))
        cocotb.log.warning(f"loop settling, loop_delay {self.loop_delay}, gain x{gain}, tol {tol}: {res}")
        return res

    async def measure_pulse_feedforward(self, loop='loop0', res_shift=0, high=3600, tol=1e-3, cw=8000):
        """Closed loop in pulse mode on the loopback (loop_delay clocks of
        delay), at test_close_loop's gains (doc/loop_latency.md, D45): one
        pulse with the feed-forward tables empty, then one with the drive
        the loop holds in CW (amplitude and phase, dsp_core's drive_amp and
        drive_phs after cw clocks, before the pulses) in every entry, one
        entry per 2**res_shift clocks. The PI starts each pulse cleared (D44). The
        setpoint profile (the modulation tables) holds the setpoints at what
        is measured with no field (amplitude 0, and the phase the receive
        CORDIC gives for no field) until the feed-forward's field reaches
        the PI (FF_LATENCY + loop_delay + the receive CORDIC's 21 clocks,
        less the setpoint path's 4; rounded up to table entries), so the PI
        does not integrate the error of a field still on its way. Returns
        the clocks from the pulse's start until the feedback channel stays
        within tol of its final value, without and with the feed-forward
        (None if not within the pulse), and the entries."""
        dut, n = self.dut, int(loop[-1])
        amp_setp, phs_setp = self.llrf.calc_close_loop_setp(self.amp_exp, self.phs_exp)
        regs = dict(amp_setpoint=amp_setp, phs_setpoint=phs_setp, Kp_amp=2000, Kp_phs=5000, Ki_amp=100, Ki_phs=500)
        for name, val in regs.items():
            setattr(self.llrf.init_regs, f'{loop}_{name}', val)
        self.set_dac_drive_sel(loop)
        await self.write_init_regs()
        mask = (1 << 18) - 1
        n_ent = (high >> res_shift) + 2
        n_hold = -(-(self.FF_LATENCY + self.loop_delay + 21 - 4) >> res_shift)
        for ix in range(n_hold):
            await self.lb.write_reg(f'{loop}_amp_mod', -int(amp_setp) & mask, ix)
            await self.lb.write_reg(f'{loop}_phs_mod', -int(phs_setp) & mask, ix)
        for name, val in {f'{loop}_mod_len': n_hold, f'{loop}_amp_mod_enable': 1, f'{loop}_phs_mod_enable': 1,
                          'wave_trig_sel': int(WaveTrigSel.Software), 'trigger_delay': 0,
                          f'{loop}_pulse_start': 0, f'{loop}_pulse_high_len': high,
                          f'{loop}_pulse_res_shift': res_shift, f'drv{n}_pulse_mode': 1,
                          f'{loop}_amp_reset': 0, f'{loop}_phs_reset': 0,
                          f'{loop}_amp_enable': 1, f'{loop}_phs_enable': 1}.items():
            await self.lb.write_reg(name, val)
        await ClockCycles(dut.dsp_clk, 50)
        lc = self.core_sig('gen_loops')[n].loop_ctrl
        await self.lb.write_reg(f'drv{n}_pulse_mode', 0)
        await ClockCycles(dut.dsp_clk, cw)
        entries = (lc.feedback.drive_amp.value.to_signed(), lc.feedback.drive_phs.value.to_signed())
        for ix in range(n_ent):
            await self.lb.write_reg(f'{loop}_amp_ff', 0, ix)
            await self.lb.write_reg(f'{loop}_phs_ff', 0, ix)
        await self.lb.write_reg(f'drv{n}_pulse_mode', 1)
        while int(lc.pulse_gen.counting.value):  # a pulse from the previous trigger selection
            await RisingEdge(dut.dsp_clk)
        # The phase of no field is not 0: hold the phase setpoint at what is measured then
        await ClockCycles(dut.dsp_clk, self.loop_delay + 100)
        phs0 = lc.feedback.phs_measured.value.to_signed()
        for ix in range(n_hold):
            await self.lb.write_reg(f'{loop}_phs_mod', (phs0 - int(phs_setp)) & mask, ix)
        settles = []
        for ff in (False, True):
            rec = cocotb.start_soon(self.record_loop(loop, high + 400))
            await ClockCycles(dut.dsp_clk, 10)
            await self.lb.write_reg('soft_trigger', 1)
            rx, drv, _ = await rec
            stop = int(np.nonzero(np.abs(drv))[0][-1]) + 1
            start, end = stop - high, stop - 50
            final = rx[end - 250:end].mean()
            bad = np.nonzero(np.abs(rx[start:end] - final) > tol * abs(final))[0]
            settles.append(int(bad[-1]) + 1 if len(bad) and bad[-1] + 1 < end - start - 250 else
                           0 if not len(bad) else None)
            if not ff:
                for ix in range(n_ent):
                    await self.lb.write_reg(f'{loop}_amp_ff', entries[0] & mask, ix)
                    await self.lb.write_reg(f'{loop}_phs_ff', entries[1] & mask, ix)
                assert (await self.lb.read_reg(f'{loop}_amp_ff', 1)) & mask == entries[0] & mask
        res = dict(no_ff=settles[0], ff=settles[1], entries=entries)
        cocotb.log.info(f"pulse feed-forward, loop_delay {self.loop_delay}, tol {tol}: {res}")
        return res

    async def trip_fast_interlock(self):
        """Arm a 99% to 101% window around the reference ADC amplitude
        with LoHi mode, so the fast interlock trips, inlk_permit_out drops
        and with it sum_drive_enable (record_en of cic_waves).
        """
        inlk_gain_abs = np.abs(self.llrf.inlk_gain)
        amp_lo = self.amp_exp * inlk_gain_abs * 0.99
        amp_hi = self.amp_exp * inlk_gain_abs * 1.01
        regs = [
            ('inlk_inlk_mode', self.phaseref_adc, InlkFaultMode.LoHi),
            ('inlk_amp_lo', self.phaseref_adc, amp_lo),
            ('inlk_amp_hi', self.phaseref_adc, amp_hi),
        ]
        for name, offset, val in regs:
            await self.lb.write_reg(name, val, offset)
        await self.lb.write_reg('inlk_permit_mask', 1 << self.phaseref_adc)
        await self.lb.write_reg('inlk_reset_inlk', 1)

    async def release_fast_interlock(self):
        """Restore inlk_permit_mask from init_regs and clear the latch."""
        await self.lb.write_reg(
            'inlk_permit_mask', self.llrf.init_regs.inlk_permit_mask)
        await self.lb.write_reg('inlk_reset_inlk', 1)

    async def wait_drive_permit(self, expected, max_reads=50):
        """Poll rf_pwr_permit_sum (inlk_permit_out) until it reads expected.

        drive_permit_out would be the direct readback of sum_drive_enable,
        but it sits behind jit_rad_gateway and needs lb_prefill, which the
        test wrapper ties low. test_llrf_shell.sv ties the external and
        arc permits high, so inlk_permit_out equals sum_drive_enable, the
        record_en of cic_waves; cross-check that on the internal wire.
        """
        for _ in range(max_reads):
            if await self.lb.read_reg('rf_pwr_permit_sum') == expected:
                break
        else:
            raise AssertionError(f'rf_pwr_permit_sum did not reach {expected}')
        await RisingEdge(self.dut.dsp_clk)
        record_en = int(self.core_sig('sum_drive_enable').value)
        assert record_en == expected, \
            f'sum_drive_enable (record_en) is {record_en}, expected {expected}'

    async def wait_slow_ready(self, max_reads=50):
        """Poll llrf_circle_ready until slow_ready (bit 1) is set."""
        for _ in range(max_reads):
            if await self.lb.read_reg('llrf_circle_ready') & 0b10:
                return
        raise AssertionError('slow_ready never set')

    # dsp_slow_cbuf_stat1 = {record_type, buff_wrap, save_addr}, see circle_buf.v
    # record_type is the MSB of the 16-bit word (bit 16 counting from 1):
    # 1 = normal comfort display record, 0 = fault record (stopped by buf_stop)
    CBUF_STAT1_RECORD_TYPE = 1 << 15

    async def read_cbuf_stat1(self):
        """Flip the circle buffer, wait for the slow block and read stat1.

        Requires slow_snap_cic=1 so the slow block snapshots on
        cbuf_transferred and the status belongs to the waveform just read.
        """
        await self.snap_slow_data()
        stat1 = await self.lb.read_reg('dsp_slow_cbuf_stat1')
        stat2 = await self.lb.read_reg('dsp_slow_cbuf_stat2')
        count = await self.lb.read_reg('dsp_slow_cbuf_count')
        fault = not (stat1 & self.CBUF_STAT1_RECORD_TYPE)
        cocotb.log.warning(
            f'dsp_slow_cbuf_stat1: 0x{stat1:04x} stat2: 0x{stat2:04x} '
            f'count: {count} fault: {fault}')
        return stat1

    async def check_fault_amp(self):
        """Read the fault record amplitude latched by monitor_inlk at the
        drop of record_status_en and check it against the dsp_clk side
        latch and the LoHi window that tripped the reference ADC.
        """
        n_ch = regmap.N_ADC + regmap.N_DRIVE
        for ch in range(n_ch):
            amp = await self.lb.read_reg('fault_amp', ch)
            fault_amp_r = self.core_sig('fault_amp_r').value
            expected = fault_amp_r[16 * ch + 15:16 * ch].to_signed()
            assert amp == expected, \
                f'fault_amp[{ch}] reads {amp}, latched {expected}'
        amp = await self.lb.read_reg('fault_amp', self.phaseref_adc)
        inlk_gain_abs = np.abs(self.llrf.inlk_gain)
        amp_lo = self.amp_exp * inlk_gain_abs * 0.99
        amp_hi = self.amp_exp * inlk_gain_abs * 1.01
        cocotb.log.warning(
            f'fault_amp[{self.phaseref_adc}]: {amp}, '
            f'window: {amp_lo:.0f} to {amp_hi:.0f}')
        assert amp_lo <= amp <= amp_hi, \
            f'fault_amp {amp} outside trip window {amp_lo:.0f} to {amp_hi:.0f}'

    async def test_record_stop(self, loop='loop0', post_delay=1):
        """Test waveform freeze on loss of drive permit.

        record_en of cic_waves is sum_drive_enable. Tripping the fast
        interlock drops it; after cbuf_post_delay buffer syncs the circle
        buffer stops writing and the record is flagged as a fault in
        dsp_slow_cbuf_stat1 (record_type bit cleared). Releasing the
        interlock and reading the buffer out resumes normal recording.
        """
        self.log_banner('Record Stop Test')
        self.set_dac_drive_sel(loop)
        assert self.llrf.init_regs.slow_snap_cic, \
            'test_record_stop needs SLOW_SNAP_CIC=1 (slow block on cbuf_transferred)'
        # post_delay=0 never generates buf_stop, see cic_waves.sv
        await self.lb.write_reg('cbuf_post_delay', post_delay)
        # test_fast_interlock may have left the permit tripped
        await self.release_fast_interlock()
        await self.wait_drive_permit(1)
        await self.read_cbuf_stat1()  # discard, may be recorded while tripped
        stat1 = await self.read_cbuf_stat1()
        assert stat1 & self.CBUF_STAT1_RECORD_TYPE, \
            'buffer flagged as fault record while record_en is high'

        await self.trip_fast_interlock()
        await self.wait_drive_permit(0)  # record_en low
        cbuf_sync = self.core_sig('cbuf_sync')
        for _ in range(post_delay + 2):
            await RisingEdge(cbuf_sync)
        stat1 = await self.read_cbuf_stat1()
        assert not (stat1 & self.CBUF_STAT1_RECORD_TYPE), \
            'buffer not flagged as fault record after record_en dropped'

        await self.release_fast_interlock()
        await self.wait_drive_permit(1)
        await self.read_cbuf_stat1()  # discard, recording resumes on this flip
        stat1 = await self.read_cbuf_stat1()
        assert stat1 & self.CBUF_STAT1_RECORD_TYPE, \
            'buffer still flagged as fault record after record_en restored'

    async def test_soft_drive_enable(self, status=True):
        """soft_driveN_enable turns drive N on and off in the core, with
        drive_arm high (the Marble base shell ties it high; so does the core's
        IP TB): each drive off within a few clocks of its enable cleared, the
        other unaffected, both on again when it is set; the core's
        drive_enable output follows, and so do the drvN_enable_out status
        bits (status: dsp status needs lb_prefill, which the Marble shell's
        test wrapper ties low, see wait_drive_permit)."""
        self.log_banner('Soft Drive Enable Test')
        await self.write_init_regs()  # CW, both enables 1
        lc = [self.core_loops.gen_loops[n].loop_ctrl for n in range(regmap.N_DRIVE)]

        async def drive_on():
            await ClockCycles(self.dut.dsp_clk, 8)  # past the lb_clk -> dsp_clk crossing
            on = [int(c.drive_on.value) for c in lc]
            enable = self.core.permit_out.value.to_unsigned() >> 5 & ((1 << regmap.N_DRIVE) - 1)  # drive_enable
            assert [enable >> n & 1 for n in range(regmap.N_DRIVE)] == on, 'drive_enable'
            if status:
                await self.lb.read_reg('evr_live_ts_lo')  # snapshot the dsp status bank
                assert [await self.lb.read_reg(f'drv{n}_enable_out') for n in range(regmap.N_DRIVE)] == on
            return on

        on = [1] * regmap.N_DRIVE
        assert await drive_on() == on
        for n in range(regmap.N_DRIVE):
            await self.lb.write_reg(f'soft_drive{n}_enable', 0)
            assert await drive_on() == [int(k != n) for k in range(regmap.N_DRIVE)], f'soft_drive{n}_enable 0'
            await self.lb.write_reg(f'soft_drive{n}_enable', 1)
            assert await drive_on() == on, f'soft_drive{n}_enable 1'

    async def test_fast_interlock(self, loop='loop0'):
        """Test monitor_inlk.v
        - Set threshold window to be between 99% and 101% around the expected
        reference ADC amplitude value.
        - Set inlk_mode to trip permit if lo < V < hi
        - Set inlk_permi_mask to only include reference ADC
        - Expect inlk_permit_out to be zero at the test condition

        Args:
            loop (str, optional): loop back drive source. Defaults to 'loop0'.
        """
        self.log_banner('Fast Interlock Test')
        self.set_dac_drive_sel(loop)
        inlk_gain_abs = np.abs(self.llrf.inlk_gain)
        await self.trip_fast_interlock()

        dut = self.core_scope('inlk')
        await RisingEdge(dut.inlk.wave_valid)
        cocotb.log.info("%8s " * 9 % (
            'chan', 'mon_amp', 'amp_lo', 'amp_hi', '>=lo', '>=hi',
            'permit', 'amp', 'phs'))
        for _ in range(20):
            await RisingEdge(self.dut.dsp_clk)
            mon_addr = dut.mon_addr_out.value.to_unsigned()
            mon_amp_out = dut.mon_amp_out.value.to_signed()
            mon_phs_cnt = dut.mon_phs_out.value.to_signed()
            mon_phs_out = self.llrf.decode_phase(mon_phs_cnt, width=17)
            amp_valid = dut.inlk.wave_cnt.value.to_unsigned() % 2 == 1
            if dut.inlk.wave_valid.value == 1 and amp_valid:
                cocotb.log.info(
                    f"{mon_addr:8d} "
                    f"{mon_amp_out:8d} "
                    f"{dut.inlk.amp_lo.value.to_unsigned():8d} "
                    f"{dut.inlk.amp_hi.value.to_unsigned():8d} "
                    f"{int(dut.inlk.cmpg_lo.value):8d} "
                    f"{int(dut.inlk.cmpg_hi.value):8d} "
                    f"{int(dut.inlk_permit_out.value):8d} "
                    f"{mon_amp_out / inlk_gain_abs:8.1f} "
                    f"{mon_phs_out:8.1f} ")
        assert dut.inlk_permit_out.value == 0, \
            "Unexpected inlk_permit_out."
        if hasattr(self.lb.reg_map, 'fault_amp'):
            await self.wait_drive_permit(0)  # record_status_en low
            await self.check_fault_amp()

    async def test_arc_inlk(self):
        """ARC detector test and reset strobes (arc_inlk, D18). Each request
        drives the outputs for 2**ARC_INLK_PULSE_CW dsp_clk cycles (D39): the
        testbench builds with a short one and exports the same value;
        requests during a pulse are ignored; arc_testing reads the pulse."""
        dut = self.dut
        self.log_banner('ARC test/reset')
        cw = os.environ.get('ARC_INLK_PULSE_CW')
        assert cw, 'build with -DARC_INLK_PULSE_CW=<n> and export ARC_INLK_PULSE_CW=<n>'
        pulse_clks = 2 ** int(cw)
        widths = []

        async def wait_testing(value, max_reads=20):
            """arc_testing crosses to lb_clk on dsp_tick, so it lags the outputs."""
            for _ in range(max_reads):
                if await self.lb.read_reg('arc_testing') == value:
                    return
            assert False, f'arc_testing did not read {value}'

        async def measure(signal, value):
            """dsp_clk cycles that signal holds value, from the first one."""
            while int(signal.value) != value:
                await RisingEdge(dut.dsp_clk)
            n = 0
            while int(signal.value) == value:
                n += 1
                await RisingEdge(dut.dsp_clk)
            widths.append(n)

        assert await self.lb.read_reg('arc_testing') == 0
        # test strobe: outputs follow arc_test_mask for the whole pulse
        task = cocotb.start_soon(measure(self.arc_test_out, 0b101))
        await self.lb.write_reg('arc_test_mask', 0b101)
        await self.lb.write_reg('arc_test_stb', 1)
        while int(self.arc_test_out.value) == 0:
            await RisingEdge(dut.dsp_clk)
        await wait_testing(1)
        assert int(self.arc_reset_out.value) == 0
        # a second request during the pulse is ignored
        await self.lb.write_reg('arc_test_mask', 0b010)
        await self.lb.write_reg('arc_test_stb', 1)
        await self.lb.write_reg('arc_reset_arc_dev', 1)
        assert int(self.arc_test_out.value) == 0b101
        assert int(self.arc_reset_out.value) == 0
        await task
        assert widths[-1] == pulse_clks, f'test pulse {widths[-1]} != {pulse_clks} cycles'
        assert int(self.arc_test_out.value) == 0
        await wait_testing(0)
        # reset strobe: arc_reset_out, test outputs off, for the whole pulse
        task = cocotb.start_soon(measure(self.arc_reset_out, 1))
        await self.lb.write_reg('arc_reset_arc_dev', 1)
        while int(self.arc_reset_out.value) == 0:
            await RisingEdge(dut.dsp_clk)
        assert int(self.arc_test_out.value) == 0
        await wait_testing(1)
        await task
        assert widths[-1] == pulse_clks, f'reset pulse {widths[-1]} != {pulse_clks} cycles'
        await wait_testing(0)

    async def test_pulse_modulation(self, loop='loop0', n_tab=48, res_shift=1, start=5, seed=1):
        """loop_ctrl in the shell: modulation tables and registers written
        through the localbus, the pulse started by the shell's trigger path
        (software trigger), and the modulated setpoints, pulse_dval and
        pulse_idx checked on every dsp_clk edge against PulseModulator.
        mod_len is shorter than the pulse, so the table window ends inside it.
        The loop's sinusoid (step 13) adds to both setpoints, free-running
        through the trigger; the model takes the dds output of each clock."""
        dut = self.dut
        n = int(loop[-1])
        self.log_banner(f'Pulse modulation {loop}')
        mod_aw = getattr(self.lb.reg_map, f'{loop}_amp_mod').addr_width
        mask = (1 << 18) - 1
        amp_tab, _ = gen_mod_tables('random', n_tab, 3000, seed=seed)
        _, phs_tab = gen_mod_tables('random', n_tab, 0, 60000, seed=seed + 1)
        for ix in range(n_tab):
            await self.lb.write_reg(f'{loop}_amp_mod', amp_tab[ix] & mask, ix)
            await self.lb.write_reg(f'{loop}_phs_mod', phs_tab[ix] & mask, ix)
        for ix in (0, n_tab // 2, n_tab - 1):  # table windows read back
            assert (await self.lb.read_reg(f'{loop}_amp_mod', ix)) & mask == amp_tab[ix] & mask
            assert (await self.lb.read_reg(f'{loop}_phs_mod', ix)) & mask == phs_tab[ix] & mask

        mod_len = n_tab - 8
        cfg = dict(pulse_start=start, pulse_high_len=(mod_len << res_shift) + 24, res_shift=res_shift,
                   mod_len=mod_len, amp_mod_enable=1, phs_mod_enable=1, amp_setpoint=12000,
                   max_amp_setpoint=13000, phs_setpoint=-20000, phs_offset=0, amp_loop_enable=0)
        regs = {'wave_trig_sel': int(WaveTrigSel.Software), 'trigger_delay': 0,
                f'{loop}_pulse_start': cfg['pulse_start'], f'{loop}_pulse_high_len': cfg['pulse_high_len'],
                f'{loop}_pulse_res_shift': res_shift, f'{loop}_mod_len': mod_len,
                f'{loop}_amp_mod_enable': 1, f'{loop}_phs_mod_enable': 1,
                f'{loop}_amp_setpoint': cfg['amp_setpoint'], f'{loop}_max_amp_setpoint': cfg['max_amp_setpoint'],
                f'{loop}_phs_setpoint': cfg['phs_setpoint'] & mask, f'{loop}_amp_enable': 0}
        # the other loop gets different values, so crossed wiring between loops fails
        other = f'loop{1 - n}'
        regs.update({f'{other}_pulse_res_shift': res_shift + 2, f'{other}_mod_len': 3,
                     f'{other}_amp_mod_enable': 0, f'{other}_phs_mod_enable': 0,
                     f'{other}_pulse_start': start + 7, f'{other}_pulse_high_len': 9})
        # sinusoids: 7/33 on this loop (amplitude and phase), 2/11 on the
        # other (amplitude only)
        for lp, (num, den), amp_en, phs_en in ((loop, (7, 33), 1, 1), (other, (2, 11), 1, 0)):
            sin = DDS(num=num, den=den, dwh=32, dwl=12)
            h, lo, modulo = sin.calc_dds_config(dwh=32, dwl=12)
            regs.update({f'{lp}_sin_amplitude': int(0.02 * sin.full_scale_amp), f'{lp}_sin_modulo': modulo,
                         f'{lp}_sin_phase_step_h': h, f'{lp}_sin_phase_step_l': lo,
                         f'{lp}_amp_sin_enable': amp_en, f'{lp}_phs_sin_enable': phs_en})
        cfg.update(amp_sin_enable=1, phs_sin_enable=1)
        for name, value in regs.items():
            await self.lb.write_reg(name, value)
        await ClockCycles(dut.dsp_clk, 50)  # register crossing into dsp_clk
        lc = self.core_sig('gen_loops')[n].loop_ctrl
        # a trigger from the previous selection (Always: circle buffer sync) can
        # start a pulse before Software takes effect; the model starts idle, so
        # let that pulse end first
        while int(lc.pulse_gen.counting.value):
            await RisingEdge(dut.dsp_clk)

        model = PulseModulator(18, 32, mod_aw)
        for k, v in cfg.items():
            setattr(model, k, v)
        model.amp_mod_table[:n_tab] = [a & mask for a in amp_tab]
        model.phs_mod_table[:n_tab] = [p & mask for p in phs_tab]
        errors, seen = [], {'dval': 0, 'amp_gate': 0, 'sin': set()}

        async def monitor(n_cycles):
            trig = 0   # trig as sampled at the next edge
            sin = 0    # dds output before the next edge
            for k in range(n_cycles):
                await RisingEdge(dut.dsp_clk)
                model.step(trig, sin)
                await ReadOnly()
                trig = int(lc.trig.value)
                sin = lc.sin_mod.value.to_signed()
                seen['sin'].add(sin)
                got = (int(lc.pulse_dval.value), int(lc.pulse_idx.value),
                       lc.amp_setpoint_mod.value.to_signed(), lc.phs_setpoint_mod.value.to_signed())
                exp = (model.pulse.dval, model.pulse.idx, model.amp_sp, model.phs_sp)
                seen['dval'] += got[0]
                seen['amp_gate'] += model.amp_mod_gate[0]
                if k >= 3 and got != exp and len(errors) < 5:
                    errors.append(f"cycle {k}: (dval, idx, amp, phs) {got}, expected {exp}")

        n_cycles = start + cfg['pulse_high_len'] + 40
        task = cocotb.start_soon(monitor(n_cycles))
        await ClockCycles(dut.dsp_clk, 5)
        await self.lb.write_reg('soft_trigger', 1)
        await task
        assert not errors, "\n".join(errors)
        assert seen['dval'] == cfg['pulse_high_len'], f"pulse lasted {seen['dval']} clocks"
        assert seen['amp_gate'] == mod_len << res_shift, f"amplitude table on for {seen['amp_gate']} clocks"
        assert len(seen['sin']) >= 17, f"sinusoid took {len(seen['sin'])} values"  # cos at 7/33: 17
        cocotb.log.info(f'{loop}: {seen["dval"]} pulse clocks, table applied for {seen["amp_gate"]}')
        for lp in (loop, other):
            await self.lb.write_reg(f'{lp}_amp_sin_enable', 0)
            await self.lb.write_reg(f'{lp}_phs_sin_enable', 0)

    async def test_shorten_mid_count(self, loop='loop0', long=1 << 20, short=1000, behind=3000):
        """Plan step 14a: a shorter int_trigger_period written during a
        count, or loopN_pulse_high_len during a pulse, takes effect on the
        next clock: the internal trigger fires and the pulse ends.
        (Compared with ==, as before, the trigger would wait for its
        counter to wrap, 2**32 clocks, and the pulse for 2**33.) The new
        settings then hold: the next trigger comes short clocks later, the
        next pulse lasts short clocks."""
        dut = self.dut
        n = int(loop[-1])
        self.log_banner(f'Shortened settings mid-count, {loop}')
        lc = self.core_sig('gen_loops')[n].loop_ctrl
        int_trig, cnt = self.core_sig('int_trig'), self.core_sig('int_trig_cnt')

        async def clocks_until(cond, limit):
            k = 0
            while True:
                await RisingEdge(dut.dsp_clk)
                await ReadOnly()
                if cond():
                    return k
                k += 1
                assert k < limit, f"not within {limit} clocks"

        # internal trigger: a long period, then a shorter one behind the count
        await self.lb.write_reg('int_trigger_period', long)
        await clocks_until(lambda: int(cnt.value) >= behind, long + behind)
        await RisingEdge(dut.dsp_clk)
        await self.lb.write_reg('int_trigger_period', short)
        at_write = int(cnt.value)
        assert at_write > short
        k = await clocks_until(lambda: int(int_trig.value), 50)
        cocotb.log.info(f'int_trig {k} clocks after the write, count {at_write} > period {short}')
        k = await clocks_until(lambda: int(int_trig.value), 2 * short)
        assert k + 1 == short, f"next trigger after {k + 1} clocks, period {short}"

        # loop pulse: software trigger, a long pulse, then a shorter
        # high_len behind the count
        regs = {'wave_trig_sel': int(WaveTrigSel.Software), 'trigger_delay': 0,
                f'{loop}_pulse_start': 0, f'{loop}_pulse_high_len': short}
        for name, value in regs.items():
            await self.lb.write_reg(name, value)
        await clocks_until(lambda: not int(lc.pulse_gen.counting.value), long)  # a pulse left running
        await self.lb.write_reg(f'{loop}_pulse_high_len', long)
        await ClockCycles(dut.dsp_clk, 20)  # register crossing
        await self.lb.write_reg('soft_trigger', 1)
        await clocks_until(lambda: int(lc.pulse_gen.pc.value) >= behind, long + behind)
        await RisingEdge(dut.dsp_clk)
        await self.lb.write_reg(f'{loop}_pulse_high_len', short)
        at_write = int(lc.pulse_gen.pc.value)
        assert at_write > short and int(lc.pulse_dval.value)
        k = await clocks_until(lambda: not int(lc.pulse_dval.value), 50)
        assert not int(lc.pulse_gen.counting.value)
        cocotb.log.info(f'{loop} pulse ended {k} clocks after the write, count {at_write} > high_len {short}')
        await RisingEdge(dut.dsp_clk)
        await self.lb.write_reg('soft_trigger', 1)
        await clocks_until(lambda: int(lc.pulse_dval.value), 100)
        k = await clocks_until(lambda: not int(lc.pulse_dval.value), 2 * short)
        assert k + 1 == short, f"next pulse lasted {k + 1} clocks, high_len {short}"

        # restore the boot settings (shortening is safe now)
        for name in ('int_trigger_period', 'wave_trig_sel', 'trigger_delay',
                     f'{loop}_pulse_start', f'{loop}_pulse_high_len'):
            await self.lb.write_reg(name, int(getattr(self.llrf.init_regs, name)))

    async def test_sin_phase_snapshot(self, n_buffers=2):
        """Each loop's sinusoid phase in the slow data (plan step 13b): the
        dds phases at the buffer sync that ends the buffer handed over (the
        instant of the EVR timestamp), loop 0 first. The loops run different
        frequencies (7/33, 1/4093), so swapped loops or words fail. CW designs only
        (SLOW_SNAP_CIC: the slow data follows the circle buffer)."""
        dut = self.dut
        self.log_banner('Sinusoid phase snapshot')
        assert self.llrf.init_regs.slow_snap_cic, 'needs SLOW_SNAP_CIC=1'
        await self.write_init_regs()  # free-running circle buffer, chan_keep
        # 7/33 and 1/4093 coincide only every 135069 clocks (2/11 = 6/33 would
        # at every 33, which ALSU's buffer syncs hit)
        for n, (num, den) in enumerate(((7, 33), (1, 4093))):
            h, lo, modulo = DDS(num=num, den=den, dwh=32, dwl=12).calc_dds_config(dwh=32, dwl=12)
            for name, v in (('sin_phase_step_h', h), ('sin_phase_step_l', lo), ('sin_modulo', modulo)):
                await self.lb.write_reg(f'loop{n}_{name}', v)
        lc = [self.core_sig('gen_loops')[n].loop_ctrl for n in range(2)]
        cbuf_sync, transferred = self.core_sig('cbuf_sync'), self.core_sig('cbuf_transferred')
        syncs, xfers = [], []

        async def watch():
            k = 0
            while True:
                await FallingEdge(dut.dsp_clk)  # values the next rising edge samples
                k += 1
                if int(cbuf_sync.value):
                    syncs.append((k, [int(c.sin_phase.value) for c in lc]))
                if int(transferred.value):
                    xfers.append(k)
        task = cocotb.start_soon(watch())
        n_words = SLOW_DATA_OFFSET + slow_data_n_words(8)  # N_ADC
        for _ in range(n_buffers):
            # flip and wait for the hand-over and the slow data (the waveform
            # itself is not read)
            await self.lb.write_reg('circle_buf_flip', 1)
            await RisingEdge(transferred)
            await self.wait_slow_ready()
            words = [await self.lb.read_reg('dsp_slow_data', ix) for ix in range(n_words)]
            slow = decode_slow_data(words, n_adc=8)
            k_x = xfers[-1]
            k_s, exp = [x for x in syncs if x[0] < k_x][-1]
            cocotb.log.info(f'sin_phase {list(slow.sin_phase)}, expected {exp} '
                            f'(sync {k_x - k_s} clock(s) before the transfer)')
            assert k_x - k_s == 1, 'transfer not right after a buffer sync'
            assert list(slow.sin_phase) == exp, \
                f'sin_phase {list(slow.sin_phase)} != dds phases {exp} at the buffer sync'
            assert len(set(exp)) == 2
        task.cancel()

    async def test_buf_delay(self, delays=(0, 1, 37)):
        """buf_delay moves the signal buffer capture (sig_buf_dval) and the
        circle buffer trigger (cbuf_trig) by the same number of dsp clocks
        after wave_trig."""
        dut = self.dut
        self.log_banner('buf_delay')
        dg = self.core_scope('sig_buf_dval')
        wave_trig = self.core_sig('wave_trig')
        await self.lb.write_reg('wave_trig_sel', int(WaveTrigSel.Software))
        await self.lb.write_reg('trigger_delay', 0)
        offsets = {}
        for d in delays:
            await self.lb.write_reg('buf_delay', d)
            await ClockCycles(dut.dsp_clk, (1 << self.sig_buf_aw) + 50)  # previous capture done
            first = {}

            async def watch(n_cycles):
                for k in range(n_cycles):
                    await RisingEdge(dut.dsp_clk)
                    await ReadOnly()
                    for name, sig in (('trig', wave_trig), ('sig_buf', dg.sig_buf_dval), ('cbuf', dg.cbuf_trig)):
                        if name not in first and int(sig.value):
                            first[name] = k

            task = cocotb.start_soon(watch(max(delays) + 200))
            await self.lb.write_reg('soft_trigger', 1)
            await task
            assert set(first) == {'trig', 'sig_buf', 'cbuf'}, f"buf_delay {d}: saw only {sorted(first)}"
            offsets[d] = (first['sig_buf'] - first['trig'], first['cbuf'] - first['trig'])
        cocotb.log.info(f'buf_delay -> (sig_buf, cbuf) clocks after wave_trig: {offsets}')
        base = offsets[delays[0]]
        assert base[0] == base[1], f"sig_buf and cbuf triggers not aligned: {base}"
        for d in delays:
            assert offsets[d] == (base[0] + d - delays[0], base[1] + d - delays[0]), offsets
