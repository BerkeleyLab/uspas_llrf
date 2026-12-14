"""The Marble shell's testbench (designs/<design>/tb/llrf_shell): the core's
tests (uspas_llrf_core/tb/llrf_core_tb.py, TB_llrf_core) through the shell's
RX and TX chains at IF, on the shell's localbus, with LLRFShell's gains."""
import itertools
import random
from pathlib import Path

import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.handle import Immediate
from cocotb.triggers import RisingEdge
from pprint import pformat

from uspas_llrf_core.model.llrf_shell import DacDriveSel, LLRFShell
from uspas_llrf_core.model.local_bus import LocalbusAppMaster
from uspas_llrf_core.tb.llrf_core_tb import TB_llrf_core
from uspas_llrf_core.utils import clip_int


class TB_llrf_shell(TB_llrf_core):
    raw_adc = True

    def make_model(self, config, wave_samp_per, regmap_json_path):
        # Override tx dds setting for loopback test at IF_adc
        config['TX_NUM_DDS'] = config['NUM_DDS']
        config['TX_DEN_DDS'] = config['DEN_DDS'] * 2
        config['TX_SECOND_NYQUIST'] = False
        config['TX_AFE_SPECTRAL_FLIP'] = False
        # boot-time registers of the design whose map the TB reads
        # (designs/<design>/llrf_shell.json), e.g. LEMP has no evcode
        json_dir = Path(regmap_json_path).resolve().parent
        design = json_dir.name if json_dir.parent.name == 'designs' else None
        llrf = LLRFShell(config, wave_samp_per=wave_samp_per, design=design)
        cocotb.log.info(f'LLRF RX:\n{llrf.rx}')
        cocotb.log.info(f'LLRF TX:\n{llrf.tx}')
        cocotb.log.debug(f'Calibrations:\n{pformat(llrf.cal_factors)}')
        return llrf

    def make_master(self, regmap_json_path):
        return LocalbusAppMaster(self.dut, self.dut.lb_clk, regmap_json_path=regmap_json_path)

    def start_clocks(self):
        super().start_clocks()
        dut = self.dut
        cocotb.start_soon(Clock(dut.gt_rxclk, 8, unit="ns").start())
        dsp_clk_period = round(self.llrf.config['DSP_CLK_CYCLE'], 1)
        cocotb.start_soon(Clock(dut.dac_clk, dsp_clk_period / 2, unit="ns").start())

    @property
    def core(self):
        return self.dut.llrf_shell.core

    @property
    def core_scopes(self):
        """The shell, its core (llrf_core), the core's diag; then loops."""
        return (self.dut.llrf_shell, self.core, self.core.diag)

    @property
    def arc_test_out(self):
        return self.dut.arc_test_out

    @property
    def arc_reset_out(self):
        return self.dut.arc_reset_out

    # the former names
    def shell_scope(self, name):
        return self.core_scope(name)

    def shell_sig(self, name):
        return self.core_sig(name)

    def start_stimulus(self):
        cocotb.start_soon(
            self.drive_phaseref_adc(
                self.phaseref_adc, self.amp_exp, self.phs_exp))
        cocotb.start_soon(
            self.loopback(self.loopback_dac, self.loopback_adc))
        cocotb.start_soon(
            self.loopback(self.feedback_dac, self.feedback_adc))

    def select_drive(self, loop):
        """Drive loopback_dac and feedback_dac by the active loop."""
        if loop == 'loop0':
            self.llrf.init_regs.dac_drive_sel = DacDriveSel.I0Q0
        elif loop == 'loop1':
            self.llrf.init_regs.dac_drive_sel = DacDriveSel.I1Q1

    async def drive_phaseref_adc(self, ch=0, amp=0.0, phs=0.0, noise_amp=3):
        # wait for dsp_reset
        dsp_reset = self.core_sig('dsp_reset')
        while True:
            await dsp_reset.value_change
            if dsp_reset.value == 0:  # falling edge
                break
        cocotb.log.warning("dsp_reset done. drive_phaseref_adc started.")
        # truly important but empirical to synchronize with DDS
        t_start = self.llrf.config['CIC_BASE_PERIOD'] % 22
        for t in itertools.count(t_start):
            await RisingEdge(self.dut.dsp_clk)
            sig = amp * np.exp(1j * (self.llrf.omega * t + np.deg2rad(phs)))
            noise = random.randint(-noise_amp, noise_amp)
            self.dut.adc_array_in[ch].value = clip_int(sig.real + noise)

    async def loopback(self, dac_chan=0, adc_chan=0):
        """ loopback dac_chan -> adc_chan with 0 cycle of latency """
        while True:
            await RisingEdge(self.dut.dsp_clk)
            self.dut.adc_array_in[adc_chan].set(Immediate(
                self.dut.dac_array_out[dac_chan].value.to_signed()))
