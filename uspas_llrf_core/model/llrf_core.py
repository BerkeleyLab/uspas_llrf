"""Baseband model of llrf_core (step 19d): the gains from the core's receive
inputs (sig_i/sig_q, the baseband a guest's front end delivers) to its
readbacks and drive outputs, and the boot-time registers of a register map.
The shell's model (llrf_shell.py, LLRFShell) adds the Zest RX and TX chains
in front and behind; with them, a shell gain is the core's times the
chain's (rx_iq_gain, tx_iq_gain)."""
from pathlib import Path

from .. import regmap
from ..utils import dsp_config
from .dsp import CICWaveRecorder, LLRFModule
from .llrf_dsp import LLRFLoop

CORE_ONLY = Path(__file__).resolve().parent.parent / 'designs' / 'core_only.py'


class LLRFCore(LLRFModule):
    DWBB = 18                                       # baseband width (bb_t)
    MAX_DRIVE = (1 << DWBB - 1) * 0.95              # drive_i/drive_q headroom

    def __init__(self, config=dsp_config['USPAS'], wave_samp_per=1, design=CORE_ONLY):
        """
        Args:
            config (dict): DSP configuration (settings.json, an FSET's)
            wave_samp_per (int): CIC waveform decimation factor
            design (path): the design file of the register map whose
              boot-time registers the model sets (default: core_only.py)
        """
        self.config = config
        self.wave_samp_per = wave_samp_per
        self.regs = regmap.load_design(str(design))
        self.LLRFInitRegisters = regmap.init_registers(self.regs)
        super().__init__(config['NUM_DDS'], config['DEN_DDS'])
        self.cic_inlk = CICWaveRecorder(
            num=self.num, den=self.den, cic_base_period=config['CIC_BASE_PERIOD'],
            shift_base=config['INLK_SHIFT_BASE'], shift_add=config['INLK_SHIFT_ADD'])
        self.cic_mon = CICWaveRecorder(
            num=self.num, den=self.den, cic_base_period=config['CIC_BASE_PERIOD'],
            shift_base=config['CIC_SHIFT_BASE'], wave_samp_per=wave_samp_per)
        self.feedback_adc = config['LOOP0_ADC_CHAN']  # receive channels, as LLRFShell names them
        self.phaseref_adc = config['PRL_ADC_CHAN']
        self.gen_init_regs()

    encode_phase = LLRFLoop.encode_phase
    decode_phase = LLRFLoop.decode_phase

    def gen_init_regs(self, int_trig_rate_hz=20):
        """The boot-time registers the map has: the core's part of
        LLRFShell.gen_init_regs(), with no phase offsets (no chain to
        compensate)."""
        c = self.config
        int_trig_period = c['DEN_DDS'] * round(1e9 / c['DSP_CLK_CYCLE'] / c['DEN_DDS'] / int_trig_rate_hz)
        regs = dict(
            rx_phase_offset=0, tx_phase_offset=0,
            prl_adc_chan=c['PRL_ADC_CHAN'], loop0_adc_chan=c['LOOP0_ADC_CHAN'], loop1_adc_chan=c['LOOP1_ADC_CHAN'],
            wave_samp_per=self.wave_samp_per, cic_base_period=c['CIC_BASE_PERIOD'],
            cic_wave_shift=self.cic_mon.wave_shift, inlk_wave_shift=self.cic_inlk.wave_shift,
            chan_keep=0b11,
            loop0_Kp_amp=20, loop0_Ki_amp=50, loop0_Kp_phs=50, loop0_Ki_phs=200,
            loop0_max_amp_setpoint=int(self.max_amp_setpoint),
            loop1_Kp_amp=20, loop1_Ki_amp=50, loop1_Kp_phs=50, loop1_Ki_phs=200,
            loop1_max_amp_setpoint=int(self.max_amp_setpoint),
            loop0_pulse_start=0, loop0_pulse_high_len=10, loop1_pulse_start=0, loop1_pulse_high_len=10,
            drv0_pulse_mode=c['DRV0_PULSE_MODE'], drv1_pulse_mode=c['DRV1_PULSE_MODE'],
            slow_snap_cic=c['SLOW_SNAP_CIC'], int_trigger_period=int_trig_period)
        fields = set(self.LLRFInitRegisters.__dataclass_fields__)
        self.init_regs = self.LLRFInitRegisters(**{k: v for k, v in regs.items() if k in fields})

    @property
    def max_amp_setpoint(self):
        """The open-loop amplitude setpoint of a MAX_DRIVE drive."""
        return self.MAX_DRIVE / self.CORDIC_GAIN

    @property
    def max_input(self):
        """The largest sig amplitude the tests use: the closed loop's
        setpoint (CORDIC_GAIN times it) and the interlock monitors (16 bits)
        in range."""
        return 0.9 * min((1 << self.DWBB - 1) / self.CORDIC_GAIN, (1 << 15) / self.inlk_gain)

    @property
    def iq_buf_gain(self):
        """sig to the I/Q buffers (adcN_i_buf, adcN_q_buf)."""
        return 1.0

    @property
    def cic_wfm_gain(self):
        """sig to the CIC waveforms (circle_data)."""
        return self.cic_mon.gain

    @property
    def inlk_gain(self):
        """sig (or a drive, channels N_ADC and up) to the interlock
        monitors (mon_amp, mon_phs): the CIC filter and monitor_inlk's
        CORDIC."""
        g = self.cic_inlk.gain * self.CORDIC_GAIN
        assert g <= 1, f"inlk_gain {g} > 1"
        return g

    @property
    def inlk_tx_gain(self):
        """A drive to its interlock monitor (channels N_ADC and up)."""
        return self.inlk_gain

    def calc_open_loop_setp(self, amp_drive, phs_deg):
        """Setpoint registers for a drive of amp_drive at phs_deg (open
        loop: the loop's output CORDIC scales by CORDIC_GAIN)."""
        amp = int(amp_drive / self.CORDIC_GAIN)
        assert amp < self.max_amp_setpoint, f"amp_setpoint {amp} > {self.max_amp_setpoint}"
        return amp, self.encode_phase(phs_deg, width=18)

    def calc_close_loop_setp(self, amp_sig, phs_deg):
        """Setpoint registers for a feedback signal of amp_sig at phs_deg
        (closed loop: the loop measures through a CORDIC)."""
        amp = int(amp_sig * self.CORDIC_GAIN)
        assert amp < 1 << self.DWBB - 1, f"amp_setpoint {amp} out of range"
        return amp, self.encode_phase(phs_deg, width=18)
