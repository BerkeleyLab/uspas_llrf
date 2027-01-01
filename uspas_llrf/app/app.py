from leep.raw import LEEPDevice
from uspas_llrf import dsp_config, LLRFShell, DacDriveSel
from uspas_llrf.app.bsp import MarbleDevInfo
from uspas_llrf_core.model.slow_bridge import decode_slow_data, SlowData
import numpy as np
from scipy import signal
import pandas as pd
import time
import logging
logger = logging.getLogger(__name__)


class LLRFApp(LEEPDevice):
    @staticmethod
    def wait_ready(addr='192.168.19.42:803', timeout=30.0, poll=0.5, bist=True):
        """Wait until a freshly configured board serves LEEP, has passed its
        boot self-test and has filled bsp_info_buf (the firmware refreshes it
        at 1 Hz from its main loop). Use after `make system_config`, before
        LLRFApp(): the board answers Ethernet only seconds after the FPGA is
        configured, the first packets wait for ARP, and a ROM read that times
        out leaves LEEPDevice without a register map. LLRFApp() calls it
        (wait=10 s). Returns the seconds waited; raises TimeoutError.
        bist=False accepts a board that did not pass its self-test, e.g. an
        ALSU or LEMP board without a timing link.
        """
        t0 = time.monotonic()
        state = 'no LEEP reply'
        while True:
            try:
                dev = LEEPDevice(addr, timeout=0.5)
                if dev.regmap is None:
                    state = 'no config ROM'
                elif bist and not dev.reg_read(['system_bist_pass'])[0]:
                    state = 'boot self-test not passed'
                elif not np.any(dev.reg_read(['bsp_info_buf'])[0]):
                    state = 'bsp_info_buf not filled yet'
                else:
                    return time.monotonic() - t0
            except (OSError, RuntimeError, ValueError, KeyError) as e:
                state = f'no LEEP reply ({type(e).__name__})'
            if time.monotonic() - t0 > timeout:
                raise TimeoutError(f'{addr} not ready after {timeout} s: {state}')
            time.sleep(poll)

    def __init__(self, addr='192.168.19.42:803', conf='LEMP',
                 chan_keep=0x3ff,
                 wave_samp_per=1,
                 loopback_test=False,
                 assert_system_bist=True,
                 timeout=0.1, wait=10.0, read_only=False, **kwargs):
        # read_only: never write to the board (exchange() refuses), so it is
        # safe beside a running IOC or dashboard. wave_samp_per and chan_keep
        # are then the board's, not the arguments.
        self.read_only = read_only
        if read_only and loopback_test:
            raise ValueError('loopback_test writes to the board')
        # The first exchange after `make system_config` has to resolve the
        # board's MAC (ARP) and outlasts LEEP's single 0.1 s try; wait_ready
        # retries until the board answers. wait=0 skips it.
        if wait:
            self.wait_ready(addr, timeout=wait, bist=assert_system_bist)
        self.init_rom_addr = 0x04000
        super().__init__(addr, timeout, **kwargs)

        config = dsp_config[conf]
        self.loopback_test = loopback_test
        if loopback_test:
            # set tx dds for dac_if to match adc_if for loopback test
            config['TX_NUM_DDS'] = config['NUM_DDS']
            config['TX_DEN_DDS'] = config['DEN_DDS'] * 2
        self.config = config
        self.app_name = f'{conf}_LLRF'
        self.n_dac, self.n_adc = 2, 8

        if read_only:
            # 0 on a board whose firmware has not initialized the shell
            wave_samp_per = max(1, int(self.wave_samp_per))
        else:
            self.wave_samp_per = wave_samp_per
            self.chan_keep = chan_keep

        self.model = LLRFShell(self.config, wave_samp_per=wave_samp_per)
        self.cic_base_period = self.config['CIC_BASE_PERIOD']
        self.dsp_clk_ns = self.config['DSP_CLK_CYCLE']
        self.fs = 1e9 / self.dsp_clk_ns
        self.signals = [f'adc{n}' for n in range(self.n_adc)] + \
            [f'drv{n}' for n in range(self.n_dac)]

        self.marble_info = MarbleDevInfo()
        if assert_system_bist:
            assert self.read_reg('system_bist_pass'), \
                "System Boot Self-Test Failed!"
        if loopback_test:
            init_regs = self.model.init_regs
            self.reg_write([
                ('tx_dds_phase_step', init_regs.tx_dds_phase_step),
                ('tx_dds_phase_shift', init_regs.tx_dds_phase_shift),
                ('tx_dds_modulo', init_regs.tx_dds_modulo),
                ('tx_phase_offset', init_regs.tx_phase_offset)
            ])
            logger.warning('IF loop back testing: IF_dac equals IF_adc.')

    def exchange(self, addrs, values=None):
        """All LEEP reads and writes pass here."""
        if self.read_only and values is not None:
            values = list(values)
            if any(v is not None for v in values):
                raise PermissionError('LLRFApp(read_only=True) does not write to the board')
        return super().exchange(addrs, values)

    @property
    def wave_samp_per(self):
        self._wave_samp_per = self.read_reg('wave_samp_per')
        return self._wave_samp_per

    @wave_samp_per.setter
    def wave_samp_per(self, value):
        assert value <= 127, "Max wave_samp_per is 127"
        self.model = LLRFShell(self.config, wave_samp_per=value)
        self.reg_write([
            ('wave_samp_per', self.model.cic_mon.wave_samp_per),
            ('cic_wave_shift', self.model.cic_mon.wave_shift)
        ])

    @property
    def chan_keep(self):
        self._chan_keep = self.read_reg('chan_keep')
        return self._chan_keep

    @chan_keep.setter
    def chan_keep(self, value):
        self.write_reg('chan_keep', value)
        self._chan_keep = value

    @property
    def wfm_len(self):
        """Signal buffer depth, 2**SIG_BUF_AW (2048; LEMP 1024), from the ROM regmap"""
        return 1 << self.regmap['adc0_i_buf']['addr_width']

    @property
    def cbuf_len(self):
        """Circle buffer depth, one bank: 2**CBUF_AW words, from the ROM regmap"""
        return 1 << self.regmap['circle_data']['addr_width']

    @property
    def cic_n_chan(self):
        return bin(self.chan_keep).count('1')

    @property
    def cic_ts_ns(self):
        """CIC waveform time period in ns"""
        return self.dsp_clk_ns * self.cic_base_period * self.wave_samp_per

    @property
    def cic_names(self):
        cic_chans = [int(b) for b in f'{self.chan_keep:010b}'][::-1]
        return [self.signals[i] for i, en in enumerate(cic_chans) if en]

    @property
    def dac_drive_sel(self):
        self._dac_drive_sel = self.read_reg('dac_drive_sel')
        return DacDriveSel(self._dac_drive_sel).name

    @dac_drive_sel.setter
    def dac_drive_sel(self, value):
        assert value in [0, 1, 2, 3], f"Invalid value: {value}"
        self.write_reg('dac_drive_sel', value)
        self._dac_drive_sel = value

    def __repr__(self):
        str = (f"< {self.__class__.__name__:8s}:   {self.app_name} >\n"
               f"dsp_clk:       {self.fs / 1e6:8.3f} MHz, \n"
               f"dac_clk:       {2 * self.fs / 1e6:8.3f} MHz, \n"
               f"wave_samp_per: {self.wave_samp_per}, \n"
               f"cic_sigs:      {self.cic_names}, \n"
               f"dac_drive_sel: {self.dac_drive_sel}\n")
        if self.loopback_test:
            str += "--== IF LOOP BACK TESTING MODE! ==--\n"
        return str

    def init_cw_demo(self):
        """ Setup demo in CW mode, bypass interlocks"""
        self.reg_write([
            ('inlk_permit_mask', 0),  # bypass interlocks
            ('arc_permit_mask', 0),  # bypass interlocks
            ('ext_permit_bypass', 1),  # bypass external permits
            ('drv0_pulse_mode', 0),
            ('drv1_pulse_mode', 0),
            ('soft_drive0_enable', 1),
            ('soft_drive1_enable', 1),
            ('wave_samp_per', self.wave_samp_per),
            ('chan_keep', self.chan_keep)
        ])
        logger.debug(f'chan_keep: {self.chan_keep:#018b}')
        if self.regmap and 'intlk_intlk_byp' in self.regmap:
            # LEMP interlock_wrapper (localbus segment 2): its sources boot
            # faulted (test bits and thresholds 0, watchdogs expired), and a
            # latched interlock holds both drives off until the next wave_trig
            # after the latch clears. Bypass all eight and reset the latches.
            self.reg_write([('intlk_intlk_byp', 0xff)])
            self.reg_write([('intlk_intlk_reset', 0xff)])
        # A drive permit drop before this (e.g. at boot, before the bypass)
        # froze the circle buffer as a fault record; take it, so the next
        # circle buffer read is current.
        try:
            self.take_cbuf()
        except TimeoutError:
            logger.debug('no circle buffer handed over (triggered mode?)')

    def init_loop(self, loop='loop0', close_loop=False,
                  amp_setp_adc=2e4, phs_setp_deg=0,
                  kp_amp=1000, ki_amp=100,
                  kp_phs=1000, ki_phs=100):
        """Write a loop's setpoints and gains; amp_setp_adc in counts at the
        ADC with close_loop, else at the DAC. close_loop=True prepares an open
        loop for closing: its PI is enabled and held in reset, so the drive is
        zero (plus feed-forward) until close_loop() releases it; the
        closed-loop setpoint must not act in open loop. A loop that is closed
        already stays closed, without interruption."""
        prepare = []
        if close_loop:
            enables = self.reg_read([f'{loop}_amp_enable', f'{loop}_phs_enable'])
            if not all(enables):
                prepare = [(f'{loop}_{x}', True) for x in ('amp_reset', 'phs_reset', 'amp_enable', 'phs_enable')]
            amp_setp, phs_setp = self.model.calc_close_loop_setp(
                amp_setp_adc, phs_setp_deg)
        else:
            amp_setp, phs_setp = self.model.calc_open_loop_setp(
                amp_setp_adc, phs_setp_deg)
        self.reg_write(prepare + [
            (f'{loop}_amp_setpoint', amp_setp),
            (f'{loop}_phs_setpoint', phs_setp),
            (f'{loop}_Kp_amp', kp_amp),
            (f'{loop}_Ki_amp', ki_amp),
            (f'{loop}_Kp_phs', kp_phs),
            (f'{loop}_Ki_phs', ki_phs),
        ])

    def close_loop(self, loop='loop0', amp_setp_adc=None, phs_setp_deg=None):
        """Close the loop. With amp_setp_adc (and phs_setp_deg), the setpoints
        are written in closed-loop units (counts at the ADC).
        They change while the PI is enabled and held in reset, when the drive
        is zero plus feed-forward: written with the loop still open, the
        closed-loop value would drive the DAC (USPAS: 4.4 times too high).
        The loop always closes from zero drive."""
        self.reg_write([
            (f'{loop}_amp_reset', True),
            (f'{loop}_phs_reset', True),
            (f'{loop}_amp_enable', True),
            (f'{loop}_phs_enable', True),
        ] + self._setpoint_writes(loop, amp_setp_adc, phs_setp_deg, True) + [
            (f'{loop}_amp_reset', False),
            (f'{loop}_phs_reset', False),
        ])

    def open_loop(self, loop='loop0', amp_setp_adc=None, phs_setp_deg=None):
        """Open the loop. With amp_setp_adc (and phs_setp_deg), the setpoints are
        written in open-loop units (counts at the DAC), while the
        PI is held in reset as in close_loop(). The amplitude modulation
        (table and sinusoid) is switched off: it adds to the setpoint
        register, so what was set for the closed loop is too large in open
        loop. The phase loop opens first, so the drive returns at the
        setpoint's phase."""
        self.reg_write([
            (f'{loop}_amp_reset', True),
            (f'{loop}_phs_reset', True),
        ] + self._setpoint_writes(loop, amp_setp_adc, phs_setp_deg, False) + [
            (f'{loop}_amp_mod_enable', False),
            (f'{loop}_amp_sin_enable', False),
            (f'{loop}_phs_enable', False),
            (f'{loop}_amp_enable', False),
            (f'{loop}_amp_reset', False),
            (f'{loop}_phs_reset', False),
        ])

    def _setpoint_writes(self, loop, amp_setp_adc, phs_setp_deg, closed):
        """Register writes of a loop's setpoints, as init_loop(): the
        amplitude in counts at the ADC (closed loop: measured amplitude,
        x |rx gain|) or at the DAC (open loop: drive amplitude, / |tx gain|),
        the phase in degrees."""
        calc = self.model.calc_close_loop_setp if closed else self.model.calc_open_loop_setp
        amp, phs = calc(amp_setp_adc or 0, phs_setp_deg or 0)
        writes = []
        if amp_setp_adc is not None:
            writes.append((f'{loop}_amp_setpoint', amp))
        if phs_setp_deg is not None:
            writes.append((f'{loop}_phs_setpoint', phs))
        return writes

    def loop_closed(self, loop='loop0'):
        """True if the loop's amplitude loop is enabled (its setpoint is then
        in closed-loop units)."""
        return bool(self.read_reg(f'{loop}_amp_enable'))

    def set_loop_setpoint(self, loop='loop0', amp_setp_adc=None, phs_setp_deg=None):
        """Write a loop's setpoints, converted for its current state: the
        amplitude in counts at the ADC if the amplitude loop is closed, at the
        DAC if it is open; the phase in degrees. Returns whether it is closed."""
        closed = self.loop_closed(loop)
        self.reg_write(self._setpoint_writes(loop, amp_setp_adc, phs_setp_deg, closed))
        return closed

    def get_loop_setpoint(self, loop='loop0'):
        """A loop's setpoints (the amplitude in counts at the ADC if closed, at
        the DAC if open; the phase in degrees), and whether its amplitude loop
        is closed."""
        closed = self.loop_closed(loop)
        amp, phs = self.reg_read([f'{loop}_amp_setpoint', f'{loop}_phs_setpoint'])
        gain = abs(self.model.rx.gain) if closed else 1 / abs(self.model.tx.gain)
        return float(amp) / gain, float(phs) / (1 << 18) * 360, closed

    def read_reg(self, name):
        """ read a single register by given name """
        return self.reg_read([name])[0]

    def write_reg(self, name, val):
        """ write a single register by given name """
        return self.reg_write([(name, val)])

    def get_bsp_info(self):
        self.marble_info.decode_data(self.read_reg('bsp_info_buf'))
        return self.marble_info

    def get_rfmon(self):
        """ Read a snapshot of RF amp/phs measurements """
        cols = ['mon_amp', 'mon_phs']
        df = pd.DataFrame(
            data=np.array(self.reg_read(cols)).T[:len(self.signals)],
            index=self.signals, columns=cols)
        inlk_gains = [self.model.inlk_gain] * self.n_adc
        inlk_gains += [self.model.inlk_tx_gain] * self.n_dac
        phs = self.model.decode_phase(df['mon_phs'].to_numpy(), width=17, deg=False)
        rfmon = df['mon_amp'] * np.exp(1j * phs) / inlk_gains
        df['Amp [cnt]'] = np.abs(rfmon)
        df['Phs [deg]'] = np.angle(rfmon, deg=True)
        return df

    def get_inlk_status(self):
        """ Read rf_pwr interlock status bits, amplitude thresholds and the
        fault record amplitude

        Thresholds and fault_amp are also given in ADC counts, divided by
        the interlock path gain.

        Bit n of each rf_pwr mask belongs to channel n of self.signals;
        1 is OK, 0 is tripped (see monitor_inlk.v).

        Returns:
            (DataFrame indexed by channel, rf_pwr_permit_sum bit)
        """
        masks = ['rf_pwr_status', 'rf_pwr_first_fault_status',
                 'rf_pwr_latch', 'inlk_permit_mask']
        amps = ['fault_amp', 'inlk_amp_lo', 'inlk_amp_hi']
        vals = self.reg_read(amps + masks + ['rf_pwr_permit_sum'])
        n_ch = len(self.signals)
        df = pd.DataFrame(index=self.signals)
        inlk_gains = [abs(self.model.inlk_gain)] * self.n_adc
        inlk_gains += [abs(self.model.inlk_tx_gain)] * self.n_dac
        for name, val in zip(amps, vals):
            df[name] = np.array(val)[:n_ch]
        df['Fault Amp [cnt]'] = df['fault_amp'] / inlk_gains
        df['Amp Lo [cnt]'] = df['inlk_amp_lo'] / inlk_gains
        df['Amp Hi [cnt]'] = df['inlk_amp_hi'] / inlk_gains
        for name, val in zip(masks, vals[len(amps):]):
            df[name] = [(int(val) >> ch) & 1 for ch in range(n_ch)]
        return df, int(vals[-1]) & 1

    def get_arc_status(self):
        """ Read arc detector interlock bits of the 3 arc channels

        1 is OK, 0 is tripped (see arc_inlk.v).

        Returns:
            (DataFrame indexed by arc channel, arc_permit_sum bit)
        """
        masks = ['arc_permit_raw', 'arc_permit_latch', 'arc_permit_mask']
        vals = self.reg_read(masks + ['arc_permit_sum'])
        n_arc = 3
        df = pd.DataFrame(index=[f'arc{n}' for n in range(n_arc)])
        for name, val in zip(masks, vals):
            df[name] = [(int(val) >> ch) & 1 for ch in range(n_arc)]
        return df, int(vals[-1]) & 1

    def get_permit_status(self):
        """ Read the RF permit chain bits (1 = permit, 0 = trip)

        drive_permit_out = (ext_permit_bypass | drive_permit_in &
        slow_permit_in) & rf_pwr_permit_sum & arc_permit_sum &
        hpa_permit_out; drive n is on with soft_driveN_enable &
        (drive_permit_out | drvN_permit_bypass), see llrf_core.sv. A
        bitstream before core 0.2.2 has no drvN_permit_bypass: 0.

        Returns:
            dict of register name to int
        """
        names = ['drive_permit_in', 'slow_permit_in', 'ext_permit_bypass',
                 'rf_pwr_permit_sum', 'arc_permit_sum', 'hpa_permit_out',
                 'drive_permit_out', 'soft_drive0_enable', 'soft_drive1_enable']
        bypass = [f'drv{n}_permit_bypass' for n in range(self.n_dac)]
        names += [n for n in bypass if n in self.regmap]
        return dict.fromkeys(bypass, 0) | {n: int(v) for n, v in zip(names, self.reg_read(names))}

    def flip_sig_buf(self, ready_reg, mask, timeout=1.0):
        """Flip the signal buffers and wait until every buffer in mask is
        ready. In triggered modes a buffer only fills after a trigger;
        raises TimeoutError if they are not ready within timeout."""
        self.write_reg('sig_buf_flip', 1)
        t0 = time.monotonic()
        while (self.read_reg(ready_reg) & mask) != mask:
            if time.monotonic() - t0 > timeout:
                raise TimeoutError(f'{ready_reg} mask {mask:#x} not set in {timeout} s')
            time.sleep(0.001)

    def read_raw_bufs(self):
        self.flip_sig_buf('sig_buf_ready', 0xff)
        return np.array(self.reg_read(
            [f'{ch}_buf' for ch in self.signals[:self.n_adc]]), dtype=np.int16)

    def get_raw_bufs_df(self):
        """Returns a DataFrame of raw waveforms for 8 adc channels"""
        sig_wfms = self.read_raw_bufs()
        df = pd.DataFrame(sig_wfms.T, columns=self.signals[:self.n_adc])
        df['Time [ns]'] = np.arange(sig_wfms.shape[-1]) * self.dsp_clk_ns
        df.set_index('Time [ns]', inplace=True)
        return df

    def read_iq_wfms(self):
        """ Read I, Q waveforms of all waveforms in ADC count unit.
            Returns a 2D array of shape (n_chan, 2**SIG_BUF_AW) (2048; LEMP 1024)
        """
        self.flip_sig_buf('sig_iq_buf_ready', 0xfffff)
        iq_wfms = np.array(self.reg_read(
            [f'{ch}_i_buf' for ch in self.signals]
            + [f'{ch}_q_buf' for ch in self.signals]))
        wfms = iq_wfms[:len(self.signals)] + 1j * iq_wfms[len(self.signals):]
        wfms[:self.n_adc] /= self.model.rx_iq_gain
        wfms[-self.n_dac:] *= self.model.tx_iq_gain
        logger.debug(f"Read {wfms.shape[0]} IQ waveforms, length {wfms.shape[1]}")
        return wfms

    def read_iq_buf(self):
        """ Read iq_buf in ADC count unit.
            Returns a 2D array of shape (n_chan, wfm_len)
        """
        self.flip_sig_buf('sig_iq_buf_ready', 0xfffff)
        iq_buf_raw = np.array(self.reg_read(['iq_buf']))[0]
        total_len = self.wfm_len * 2 * len(self.signals)
        iq_buf = self.decode_iq_buf(iq_buf_raw[:total_len])
        iq_buf[:self.n_adc] /= self.model.rx_iq_gain
        iq_buf[-self.n_dac:] *= self.model.tx_iq_gain
        return iq_buf

    def decode_iq_buf(self, iq_buf):
        n_chan = len(self.signals)
        darray = iq_buf.reshape(2 * n_chan, -1)
        iq_arrays = np.array([
            (darray[ix] + 1j * darray[ix + n_chan])
            for ix in range(n_chan)])
        return iq_arrays

    def get_iq_wfms_df(self, single_buffer=False):
        """returns a DataFrame of all IQ waveforms, in ADC count unit"""
        if single_buffer:
            iq_wfms = self.read_iq_buf()
        else:
            iq_wfms = self.read_iq_wfms()
        df = pd.DataFrame(iq_wfms.T, columns=self.signals)
        df['Time [ns]'] = np.arange(iq_wfms.shape[-1]) * self.dsp_clk_ns
        df.set_index('Time [ns]', inplace=True)
        for ch in self.signals:
            df[f'{ch}_amp'] = np.abs(df[ch])
            df[f'{ch}_phs'] = np.angle(df[ch], deg=True)
        return df

    def wait_circle_ready(self, mask=0b11, timeout=1.0):
        """Wait for llrf_circle_ready bits {slow_ready, cbuf_ready}."""
        t0 = time.monotonic()
        while (self.read_reg('llrf_circle_ready') & mask) != mask:
            if time.monotonic() - t0 > timeout:
                raise TimeoutError(
                    f'llrf_circle_ready mask {mask:#04b} not set in {timeout} s')
            time.sleep(0.01)

    def read_slow_data(self, flip=False):
        """Read and decode the slow_bridge diagnostics block.

        The block is snapshot on the buffer transfer selected by
        slow_snap_cic: cic_waves (CW LLRF) or IQ waveforms (pulsed LLRF).
        With flip=False it returns the data of the last transferred buffer,
        so call it right after read_cbuf_data() / read_iq_wfms() to get the
        status belonging to that waveform. With flip=True a circle buffer
        flip is issued first (only meaningful when slow_snap_cic=1).

        Returns:
            SlowData with cbuf status, tags, adc min/max, EVR timestamp,
            cycle counter and a `fault` flag (record stopped by record_en).
        """
        if flip:
            self.write_reg('circle_buf_flip', 1)
        self.wait_circle_ready(mask=0b10)
        words = np.asarray(self.read_reg('dsp_slow_data'))
        slow = decode_slow_data(words, n_adc=self.n_adc)
        logger.debug(f'slow data: {slow}')
        return slow

    def get_slow_data(self, flip=False) -> SlowData:
        return self.read_slow_data(flip=flip)

    def get_slow_df(self, flip=False):
        """Returns a DataFrame of ADC min/max from the slow block, with the
        decoded status words attached in df.attrs['slow']."""
        slow = self.read_slow_data(flip=flip)
        df = pd.DataFrame(
            {'adc_min': slow.adc_min, 'adc_max': slow.adc_max},
            index=self.signals[:self.n_adc])
        df['adc_pp'] = df['adc_max'] - df['adc_min']
        df.attrs['slow'] = {
            'fault': slow.fault, 'buf_wrap': slow.buf_wrap,
            'last_addr': slow.last_addr, 'cbuf_count': slow.cbuf_count,
            'tag': slow.tag, 'tag_old': slow.tag_old,
            'tag_changed': slow.tag_changed,
            'evr_seconds': slow.evr_seconds, 'evr_ticks': slow.evr_ticks,
            'cycles': slow.cycles}
        return df

    def take_cbuf(self, timeout=1.0):
        """Flip and wait until the next completed circle buffer is handed
        to the reader, without reading it (see read_cbuf_data). A buffer
        frozen as a fault record (record_en drop) restarts recording only
        once it is handed over, so taking it discards the fault record.
        """
        if not getattr(self, '_cbuf_armed', False):
            self.write_reg('circle_buf_flip', 1)
            self._cbuf_armed = True
        self.wait_circle_ready(mask=0b11, timeout=timeout)
        self._cbuf_armed = False

    def read_cbuf_data(self, timeout=1.0):
        """Read the circle buffer, flipping first to request a new one.

        A flip returns the bank read last and arms the hand-over of the
        next completed buffer. In triggered modes (wave_trig_sel other than
        Always) a buffer only completes after a trigger, so the wait can
        time out. The request then stays armed and the next call waits
        without flipping again, since a second flip would discard a buffer
        that arrived in between.
        Raises TimeoutError if no buffer is handed over within timeout.
        """
        self.take_cbuf(timeout=timeout)
        d = np.array(self.read_reg('circle_data'))
        # cbuf_len words of interleaved I/Q: whole samples of every kept channel, for decoding
        max_samples = self.cbuf_len // self.cic_n_chan // 2
        logger.debug(f"Truncating circle buffer data to {max_samples} samples per channel")
        return d[:max_samples * 2 * self.cic_n_chan]

    def get_cic_iq_wfms(self, timeout=1.0):
        darray = self.read_cbuf_data(timeout=timeout)
        return self.decode_interleaved_iq_wfm(darray)

    def decode_interleaved_iq_wfm(self, varray):
        darray = varray.reshape(-1, 2 * self.cic_n_chan).T
        iq_arrays = np.array([
            (darray[ix * 2] + 1j * darray[ix * 2 + 1])
            for ix in range(self.cic_n_chan)]) / self.model.cic_wfm_gain
        return iq_arrays

    def calc_mp_traces(self, iq_arrays):
        mag_trace = np.abs(iq_arrays)
        phs_trace = np.angle(iq_arrays, deg=True)
        return np.vstack((mag_trace, phs_trace))

    def get_cic_wfm_df(self, timeout=1.0):
        """Returns a DataFrame of circle buffer data"""
        cic_iq_wfms = self.get_cic_iq_wfms(timeout=timeout)
        df = pd.DataFrame(cic_iq_wfms.T, columns=self.cic_names)
        df['Time [ns]'] = np.arange(cic_iq_wfms.shape[-1]) * self.cic_ts_ns
        df.set_index('Time [ns]', inplace=True)
        for ch in self.cic_names:
            df[f'{ch}_amp'] = np.abs(df[ch])
            df[f'{ch}_phs'] = np.angle(df[ch], deg=True)
        return df

    def calc_psd_df(self, df_sig, fullscale=32767):
        fs = 1e9 / df_sig.index.diff()[1]
        fsdb = 20 * np.log10(fullscale / np.sqrt(2))
        f, pxx = signal.periodogram(
            df_sig.T, fs, 'flattop',
            scaling='spectrum', nfft=8192)
        # the floor only avoids log10(0): a closed loop's phase noise is
        # well below the former 1e-12 (it clipped at -207 dBFS)
        psd_dbfs = 10 * np.log10(np.maximum(pxx, 1e-30)) - fsdb
        df_psd = pd.DataFrame(psd_dbfs.T, columns=df_sig.columns)
        df_psd['Freq [Hz]'] = f
        df_psd.set_index('Freq [Hz]', inplace=True)
        return df_psd
