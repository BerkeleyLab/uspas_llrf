import numpy as np
from ..utils import wrap_phase, to_signed


class LLRFModule:
    # cordicg_b22 as every llrf_dsp instance uses it (nstg 20; the generated
    # module's default is 21): inputs registered, stage 0, then rotations by
    # 2**-n for n = 0 .. nstg-2, the output taken after stage nstg-1
    CORDIC_NSTG = 20
    CORDIC_LATENCY = CORDIC_NSTG + 1  # dsp clocks, input to output
    CORDIC_GAIN = np.prod([np.sqrt(1 + 4**-n) for n in range(CORDIC_NSTG - 1)])  # 1.646760258

    def __init__(self, num: int = 4, den: int = 11) -> None:
        """Base class for LLRF DSP module

        Args:
            num (int, optional): numerator of IF / Fs. Defaults to 4.
            den (int, optional): denominator of IF / Fs. Defaults to 11.
        """
        self.num, self.den = num, den
        self.omega = 2 * np.pi * self.num / self.den  # non_iq angle
        self.z = np.exp(1j * self.omega)
        self._gain = 1 + 0j
        self._submodules = []

    @property
    def gain(self) -> complex:
        return self._gain

    @gain.setter
    def gain(self, val) -> None:
        self._gain = val

    @property
    def submodules(self) -> list:
        return self._submodules

    @submodules.setter
    def submodules(self, val) -> None:
        self._submodules = val
        self._gain = 1 + 0j
        for m in val:
            self._gain *= m.gain

    def __repr__(self):
        str = (f"< {self.__class__.__name__:12s}:   "
               f"Amp gain={np.abs(self.gain):6.3f},   "
               f"Phs gain={np.angle(self.gain, deg=True):8.2f} deg >\n")
        for m in self.submodules:
            str += (f"{m.__class__.__name__:14s}:   "
                    f"Amp gain={np.abs(m.gain):6.3f},   "
                    f"Phs gain={np.angle(m.gain, deg=True):8.2f} deg;\n")
        return str


class DDS(LLRFModule):
    def __init__(
            self, amp: int = 74840, phase_shift_deg: float = 0,
            width: int = 18, num: int = 4, den: int = 11,
            dwh: int = 20, dwl: int = 12) -> None:
        """ Direct Digital Synthesizer using a phase accumulator and a CORDIC,
        which is in Polar -> Rect mode.
        Gateware: ph_acc.v and cordicg_b22.v.

        Args:
            amp (int): 18-bit integer of x_in port to CORDIC.
                Defaults to 74840, which is 94% full range of 17-bit value.
            width (int): data width of CORDIC and the sinusoidal output ports.
            num (int): numerator of IF / Fs. Defaults to 4.
            den (int): denominator of IF / Fs. Defaults to 11.
            dwh (int): width of the binary (high) part of the phase step,
                dds.v's DWH. Defaults to 20 (rx/tx DDS); the network
                analyzer's dds uses 32.
            dwl (int): width of the non-binary (low) part, dds.v's DWL.
        """
        super().__init__(num, den)
        self.width = width
        self.phs_shift_width = width + 1
        self._amp = amp
        self._phase_shift_deg = phase_shift_deg
        self.update_gain()
        self.dwh = dwh  # high part of phase step
        self.dwl = dwl  # low part of phase step
        self.phase_step_h, self.phase_step_l, self.modulo = \
            self.calc_dds_config(dwh, dwl)
        self.phase_step = (self.phase_step_h << dwl) | self.phase_step_l

    @property
    def full_scale_amp(self) -> float:
        return (1 << self.width - 1) / self.CORDIC_GAIN

    @property
    def amp(self) -> int:
        return self._amp

    @amp.setter
    def amp(self, val: int) -> None:
        self._amp = int(val)
        self.update_gain()

    @property
    def phase_shift_deg(self) -> float:
        return self._phase_shift_deg

    @phase_shift_deg.setter
    def phase_shift_deg(self, val: float) -> None:
        self._phase_shift_deg = val
        self.update_gain()

    def update_gain(self):
        self.gain = self._amp / self.full_scale_amp * \
            np.exp(1j * np.deg2rad(self._phase_shift_deg))
        assert self.gain < 1.0, f"NCO saturates: gain={self.gain}."

    def calc_dds_config(self, dwh: int = 20, dwl: int = 12) -> tuple:
        """calculate phase accumulator register values.
        """
        m = int((1 << dwl) / self.den)
        modulo = (1 << dwl) % self.den
        r = (1 << dwh) * self.num
        phase_step_h = int(r / self.den) & (2**dwh - 1)
        phase_step_l = int((r % self.den) * m) & (2**dwl - 1)
        return phase_step_h, phase_step_l, modulo

    def encode_phase(self, phs, deg=True):
        scale = 360 if deg else (2 * np.pi)
        p = wrap_phase(phs, deg) / scale * 2**(self.phs_shift_width)
        return to_signed(p, width=self.phs_shift_width)


def dds_config_for_freq(freq: float, f_s: float, dwh: int = 32, dwl: int = 12) -> tuple:
    """dds.v registers (phase_step_h, phase_step_l, modulo) for any frequency
    freq at sample rate f_s, with modulo 0: the phase step is binary over
    dwh + dwl bits (resolution f_s / 2**(dwh + dwl), about 7 uHz for the
    network analyzer's dds at DWH 32). For an exact num/den of f_s, use
    DDS.calc_dds_config instead.
    """
    step = round(freq / f_s * 2**(dwh + dwl)) % 2**(dwh + dwl)
    return step >> dwl, step & (2**dwl - 1), 0


class DDC(LLRFModule):
    def __init__(self, num: int = 4, den: int = 11) -> None:
        """Non-IQ Digital Down-Conversion.
            Gateware: noniq_ddc.v: gain=sin(2 * pi * theta),
                     fiq_interp.v: gain=2.

        Args:
            num (int): numerator of IF / Fs. Defaults to 4.
            den (int): denominator of IF / Fs. Defaults to 11.
        """
        super().__init__(num, den)
        self.gain = np.sin(self.omega) * 2 * self.z**(-self.den + 1)

    def gen_ddc_data(self, adc_data):
        """Generate I,Q values from 2 consecutive ADC samples using
            non-IQ down conversion.

        Args:
            adc_data (np.array): time series data samples for down conversion

        Returns:
            generator: yields complex value after down conversion.
        """
        def calc_coefficient_mat(n=0, omega=self.omega):
            return np.array([
                [np.sin(omega * (n + 1)), -np.sin(omega * n)],
                [np.cos(omega * (n + 1)), -np.cos(omega * n)]
            ])
        s_pre = adc_data[0]
        for n, s in enumerate(adc_data[1:]):
            i, q = calc_coefficient_mat(n) @ np.array([s_pre, s])
            s_pre = s
            yield i + 1j * q

    def calc_ddc_raw(self, adc_data):
        """
        Digital Down Conversion from raw ADC data, using non-IQ matrix over
        adjacent samples. This will result in one less sample. Pad the result
        with trailing element to match input data shape.

        Args:
            adc_data (np.array): time series data samples for down conversion

        Returns:
            ddc_data (np.array): complex array after down conversion.
        """
        return np.pad(list(self.gen_ddc_data(adc_data)), (0, 1), 'edge')


class PIController:
    """dsp_core's amplitude or phase PI controller (pi_scalar.v), bit-accurate
    (step()) and as a small-signal transfer function (response()).

    pi_scalar registers err = setpoint - measured (wrapped to +-2**(KW-1) for
    the phase loop), clips it to EW bits (err_clip), multiplies (prop, intg)
    and accumulates: drive = (prop + intg_out) >> EW, an error reaching
    the drive LATENCY clocks later:
        C(z) = z**-LATENCY (Kp + Ki / (1 - z**-1)) / 2**EW
    When the loop is disabled, drive = setpoint and the state is cleared.
    The feed-forward ff is added to either, one clock after it enters (it
    shares the proportional term's output register, prop_ff).
    The amplitude drive (wrap False) is clamped to +-max_out in both cases;
    while the clamp held it on the last clock, an integrator step that
    would push it further out is skipped (anti-windup), and the integrator
    saturates. The phase (wrap True) wraps modulo 2 pi.
    """
    KW = 18
    EW = 15        # loops.sv: loop_ctrl #(.EW(15)), dsp_core #(.KW(18), .EW(EW))
    LATENCY = 4    # err, err_clip, prop/intg, prop_ff/intg_out

    def __init__(self, kp: int = 0, ki: int = 0, wrap: bool = False, kw: int = KW, ew: int = EW,
                 max_out: int | None = None):
        self.kp, self.ki, self.wrap, self.kw, self.ew = kp, ki, wrap, kw, ew
        self.max_out = (1 << kw - 1) - 1 if max_out is None else max_out
        self.err = self.err_clip = self.prop = self.prop_ff = self.intg = self.intg_out = 0
        self.held_hi = self.held_lo = False

    def _signed(self, v, bits):
        v &= (1 << bits) - 1
        return v - (1 << bits) if v >> (bits - 1) else v

    def _base(self, setpoint: int, enable: int) -> int:
        """The drive before the clamp (KW + 2 bits): the PI sum or the
        setpoint, with the feed-forward."""
        if not enable:
            return setpoint + self.prop_ff
        return self._signed(self.intg_out >> self.ew, self.kw) + self.prop_ff

    def drive(self, setpoint: int, enable: int = 1) -> int:
        """The drive output before the next clock edge."""
        base = self._base(setpoint, enable)
        if self.wrap:
            return self._signed(base, self.kw)
        return max(-self.max_out, min(self.max_out, base))

    def step(self, setpoint: int, measured: int, enable: int = 1, reset: int = 0, ff: int = 0) -> int:
        """One clock edge with these inputs; returns the drive after it."""
        kw, ew = self.kw, self.ew
        if reset or not enable:
            self.err = self.err_clip = self.prop = self.intg = self.intg_out = 0
            self.prop_ff = ff
            self.held_hi = self.held_lo = False
            return self.drive(setpoint, enable)
        base = self._base(setpoint, enable)
        clamp_hi = not self.wrap and base > self.max_out
        clamp_lo = not self.wrap and base < -self.max_out
        err_raw = setpoint - measured  # KW + 1 bits
        err = ((err_raw + (1 << kw - 1)) % (1 << kw)) - (1 << kw - 1) if self.wrap else err_raw
        lim = (1 << ew - 1) - 1
        err_clip = max(-lim - 1, min(lim, self.err))
        prop, intg = self.err_clip * self.kp, self.err_clip * self.ki
        iw = kw + ew
        if self.wrap:
            intg_out = self._signed(self.intg + self.intg_out, iw)
        elif (self.held_hi and self.intg > 0) or (self.held_lo and self.intg < 0):
            intg_out = self.intg_out
        else:
            imax = (1 << iw - 1) - 1
            intg_out = max(-imax - 1, min(imax, self.intg + self.intg_out))
        prop_ff = self._signed(self.prop >> ew, kw) + ff
        self.err, self.err_clip, self.prop, self.prop_ff = err, err_clip, prop, prop_ff
        self.intg, self.intg_out = intg, intg_out
        self.held_hi, self.held_lo = clamp_hi, clamp_lo
        return self.drive(setpoint, enable)

    def response(self, f, f_dsp: float):
        """Small-signal transfer function from the error to the drive at
        frequencies f (Hz); infinite at f = 0 (the integrator)."""
        zi = np.exp(-2j * np.pi * np.asarray(f, dtype=float) / f_dsp)
        with np.errstate(divide='ignore', invalid='ignore'):
            return zi**self.LATENCY * (self.kp + self.ki / (1 - zi)) / (1 << self.ew)


class WashoutFilter(LLRFModule):
    def __init__(self, num: int = 4, den: int = 11) -> None:
        """DC blocking 'washout` filter.
            Gateware: fwashout.v

        Args:
            num (int): numerator of IF / Fs. Defaults to 4.
            den (int): denominator of IF / Fs. Defaults to 11.
        """
        super().__init__(num, den)
        self.gain = (self.z - 1) / (self.z * (self.z - 15 / 16))


class CORDIC(LLRFModule):
    def __init__(self, num: int = 4, den: int = 11,
                 phase_shift_deg: float = 0) -> None:
        """Receiver or Transceiver CORDIC.
            Gateware: cordicg_b22.v (rx_cordic or tx_cordic).

        Args:
            num (int): numerator of IF / Fs. Defaults to 4.
            den (int): denominator of IF / Fs. Defaults to 11.
            phase_shift_deg (float): Phase offset in degrees.
        """
        super().__init__(num, den)
        self._phase_shift_deg = phase_shift_deg
        self.update_gain()

    @property
    def phase_shift_deg(self) -> float:
        return self._phase_shift_deg

    @phase_shift_deg.setter
    def phase_shift_deg(self, val: float) -> None:
        self._phase_shift_deg = val
        self.update_gain()

    def update_gain(self):
        self.gain = self.CORDIC_GAIN * \
            np.exp(1j * np.deg2rad(self._phase_shift_deg))


class CICWaveRecorder(LLRFModule):
    def __init__(self, num: int = 4, den: int = 11,
                 cic_base_period: int = 22,
                 shift_base: int = 7,
                 shift_add: int = 0,
                 wave_samp_per: int = 1) -> None:
        """Waveform recorder with Cascaded Integrator-Comb Filter.
            Decimation factor = cic_period * wave_samp_per.
            Contains separate DDS LO for waveform down conversion.
            Gateware: cic_wave_recorder.v, cic_timing.v, etc.

        Args:
            num (int): numerator of IF / Fs. Defaults to 4.
            den (int): denominator of IF / Fs. Defaults to 11.
            lo_amp (int): amp parameter of LO DDS.
                Defaults to 74840, which is 94% full range.
            cic_base_period (int): base period for cic_timing, in DSP
              clocks. Defaults to 22. Behind a non-IQ down-converter it must
              be a multiple of den (LLRFShell checks it); a core fed baseband
              I/Q may take any value.
            shift_base (int): scaling factor as cc_shift_base parameter.
                number of bits to discard to avoid saturation.
            shift_add (int): additional shift to be added on register
                wave_shift. This is to allow headroom for various FSETS.
            wave_samp_per (int): wave sample period.
        """
        super().__init__(num, den)
        self.shift_base = shift_base
        self.shift_add = shift_add
        self.cic_base_period = cic_base_period
        self.wave_samp_per = wave_samp_per

    def calc_cic_gain(self, wave_samp_per):
        """calculate CIC filter gain in waveforms
            wave_shift register is calculated based on wave_sample_per.
            It is the number of bits needs to be shifted to avoid saturation.

        Returns:
            gain (float): total gain after CIC after shifting.
        """
        cic_R = wave_samp_per * self.cic_base_period
        cic_bit_growth = 2 * np.log2(cic_R)
        cic_snr_bit_growth = np.log2(cic_R / 2) / 2
        full_shift = np.floor(cic_bit_growth - cic_snr_bit_growth)
        self._wave_shift = (
            int(max((full_shift - self.shift_base), 0)) + self.shift_add
        )
        self._gain = 2**(cic_bit_growth - self.shift_base - self._wave_shift)

    @property
    def gain(self):
        return self._gain

    @property
    def wave_shift(self):
        return self._wave_shift

    @property
    def wave_samp_per(self):
        return self._wave_samp_per

    @wave_samp_per.setter
    def wave_samp_per(self, val):
        self._wave_samp_per = val
        self.calc_cic_gain(val)


class RX(LLRFModule):
    def __init__(self, num: int = 4, den: int = 11,
                 dds_amp=74840) -> None:
        """ Receiver DSP chain.
            Gateware: ddc.v, dds.v

        Args:
            num (int): numerator of IF / Fs. Defaults to 4.
            den (int): denominator of IF / Fs. Defaults to 11.
            dds (DDS): external dds.
        """
        super().__init__(num, den)
        self.dds = DDS(amp=dds_amp, num=num, den=den)
        self.submodules += [
            WashoutFilter(num=num, den=den),
            self.dds,
            DDC(num=num, den=den)]

    def add_rx_cordic(self, phase_shift_deg: float = 0):
        """ Include rx_cordic in dsp_core.v,
            with compensation for phase gain of upstream modules
        """
        self.cordic = CORDIC(
            num=self.num, den=self.den, phase_shift_deg=phase_shift_deg)
        self.submodules += [self.cordic]


class CICFilter:
    def __init__(self, R: int = 22, M: int = 1, N: int = 2,
                 add_gain: float = 1.0) -> None:
        """Cascaded Integrator-Comb (CIC) filter.
        Args:
            R (int): decimation factor. Defaults to 22.
            M (int): differential delay. Defaults to 1.
            N (int): number of stages. Defaults to 2.
            add_gain (float): additional gain factor. Defaults to 1.0.
        """
        self.R = R
        self.M = M
        self.N = N
        self.add_gain = add_gain

    def cic_complex_gain_iir(self, f_norm):
        """ Calculate complex gain at normalized frequency f_norm,
        using the IIR form of the CIC filter transfer function.
        H(z) = (1 - z^(-RM))^N / (1 - z^(-M))^N, where z = e^(j*2*pi*f_norm)
        Note: doesn't work for DC due to 0/0, use cic_complex_gain() instead.
        """
        R, M, N = self.R, self.M, self.N
        z = np.exp(1j * 2 * np.pi * f_norm)
        gain = ((1 - z**(-R * M)) / (1 - z**(-1))) ** N
        gain *= self.add_gain
        return gain

    def cic_complex_gain(self, f_norm):
        """Calculate complex gain at normalized frequency f_norm,
        equivalent to the IIR form of the CIC filter transfer function,
        but handles the DC case (f_norm=0) safely.

        From H(z) = (1 - z^(-RM))^N / (1 - z^(-M))^N, using Euler identity
            1-e^(-j\theta) = e^(-j\theta/2) * 2j * sin(\theta/2)
        H(f) = ( sin(pi*f*R*M) / sin(pi*f) )^N * e^(-j * pi * f * (RM - 1) * N)
        """
        R, M, N = self.R, self.M, self.N
        # Convert input to numpy array to support both scalars and arrays
        f = np.asarray(f_norm, dtype=float)

        # Initialize output array
        gain = np.zeros_like(f, dtype=complex)

        # Handle the DC case (z = 0) safely
        dc_mask = (f == 0)
        gain[dc_mask] = (R * M) ** N

        # Calculate gain for all non-zero frequencies
        non_dc = ~dc_mask
        f = f[non_dc]

        mag_ratio = (np.sin(np.pi * f * R * M) / np.sin(np.pi * f)) ** N
        phase_comp = np.exp(-1j * np.pi * f * (R * M - 1) * N)
        gain[non_dc] = mag_ratio * phase_comp

        # apply additional gain factor (e.g. scaling in gateware)
        gain *= self.add_gain
        # Return a scalar if the input was a scalar, otherwise return the array
        if gain.ndim == 0:
            return complex(gain)
        return gain

    def calc_freqz(self, num_points=1024):
        """Calculate frequency response of the CIC filter.
        Returns:
            f (np.array): normalized frequency array (0 to 0.5).
            h (np.array): complex gain at each frequency.
        """
        f = np.linspace(0, 0.5, num_points)
        h = self.cic_complex_gain(f)
        return f, h

    @property
    def gain(self):
        """DC gain of the CIC filter (scalar complex/float)."""
        return self.cic_complex_gain(0)


class CICSimple(CICFilter):
    def __init__(self, ex: int = 5) -> None:
        """Simple first-order CIC filter and decimator.
            Gateware: cic_simple_s.v
        Mathmatically identical to a simple moving average (boxcar window)
        of length RM.
        Args:
            ex (int): decimation factor exponent (decimation = 2^ex).
        """
        R = 1 << ex
        add_gain = 1.0 / R  # right shifted by ex bits
        super().__init__(R=R, M=1, N=1, add_gain=add_gain)


class CICSimple2(CICFilter):
    def __init__(self, ex: int = 4) -> None:
        """Simple second-order CIC filter and decimator (N=2, M=1).
            Gateware: cic_filter.v
        Mathematically identical to a moving average by
        convolution of two boxcar windows of length RM,
        resulting in a triangular window.

        Args:
            ex (int): decimation factor exponent (decimation R = 2^ex).
        """
        R = 1 << ex
        add_gain = 1.0 / (R * R)  # right shifted by 2*ex bits
        super().__init__(R=R, M=1, N=2, add_gain=add_gain)


class BPM(LLRFModule):
    def __init__(self, num: int = 4, den: int = 11,
                 dds_amp: int = 74840,
                 ex0: int = 5, ex1: int = 8, ex2: int = 10) -> None:
        """Beam Position Monitor (BPM) DSP chain.
            Gateware: cic_bpm.v, cic_mag3.v, positionCalc.v, ddc.v, dds.v

        Args:
            num (int): numerator of IF / Fs. Defaults to 4.
            den (int): denominator of IF / Fs. Defaults to 11.
            dds_amp (int): amplitude parameter of shared LO DDS.
            ex0 (int): decimation exponent for Turn-by-Turn (TbT, rate 0).
            ex1 (int): decimation exponent for Fast Acquisition (FA, rate 1).
            ex2 (int): decimation exponent for Slow Acquisition (SA, rate 2).
        """
        super().__init__(num, den)
        self.ex0 = ex0
        self.ex1 = ex1
        self.ex2 = ex2
        self.dds = DDS(amp=dds_amp, num=num, den=den)
        self.washout = WashoutFilter(num=num, den=den)
        self.ddc = DDC(num=num, den=den)
        self.cordic = CORDIC(num=num, den=den)
        self.cic_tbt = CICSimple2(ex=ex0)
        self.cic_fa = CICSimple2(ex=ex1)
        self.cic_sa = CICSimple2(ex=ex2)
        self.submodules += [
            self.washout,
            self.dds,
            self.ddc,
            self.cordic,
            self.cic_tbt,
            self.cic_fa,
            self.cic_sa,
        ]

    @property
    def decimation_rates(self) -> dict:
        return {
            'tbt': 1 << self.ex0,
            'fa': 1 << self.ex1,
            'sa': 1 << self.ex2,
        }

    @staticmethod
    def calc_position(mag0, mag1, mag2, mag3, kx=1.0, ky=1.0, kq=1.0):
        """Calculate beam position (X, Y), quadrupole (Q), and sum (S)
        from 4 button pickup signal magnitudes (A=0, B=1, C=2, D=3).
        """
        mag_sum = mag0 + mag1 + mag2 + mag3
        denom = np.where(mag_sum == 0, 1.0, mag_sum)
        x = kx * ((mag0 + mag3) - (mag1 + mag2)) / denom
        y = ky * ((mag0 + mag1) - (mag2 + mag3)) / denom
        q = kq * ((mag0 + mag2) - (mag1 + mag3)) / denom
        return {'x': x, 'y': y, 'q': q, 'sum': mag_sum}


class DUC(LLRFModule):
    def __init__(self, num: int = 4, den: int = 11, upsample: bool = True):
        """Non-IQ Digital Up-Conversion.
            Gateware:
            upsample = False:
                cpxmul_fullspeed.v with pipeline=3
            upsample = True:
                dac_duc.v with pipeline=8 + 3

        Args:
            num (int): numerator of IF / Fs. Defaults to 4.
            den (int): denominator of IF / Fs. Defaults to 11.
        """
        super().__init__(num, den)
        self.pipeline = 11 if upsample else 3
        self.gain = self.z**(-self.pipeline)


class TX(LLRFModule):
    def __init__(self, num: int = 4, den: int = 11,
                 dds_amp=74840,
                 upsample: bool = True) -> None:
        """Transmitter DSP chain.
            Gateware: tx_cordic.v, cpxmul_fullspeed.v or dac_duc.v

        Args:
            num (int): numerator of IF / Fs. Defaults to 4.
            den (int): denominator of IF / Fs. Defaults to 11.
            dds (DDS): external DDS.
        """
        super().__init__(num, den)
        self.dds = DDS(amp=dds_amp, num=num, den=den)
        self.duc = DUC(num=num, den=den, upsample=upsample)
        self.submodules += [self.dds, self.duc]

    def add_tx_cordic(self, phase_shift_deg: float = 0):
        """ Include tx_cordic in dsp_core.v,
            with compensation for phase gain of downstream modules
        """
        self.cordic = CORDIC(
            num=self.num, den=self.den, phase_shift_deg=phase_shift_deg)
        self.submodules += [self.cordic]
