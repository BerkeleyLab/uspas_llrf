# ALSU Facility DSP Configuration

This directory contains the DSP configuration and static register mapping for the **LBNL ALS-U Accumulator Ring LLRF** application.

## Design Architecture & Shell Flavor

- **Frequency Configuration (`FSET`)**: `ALSU`
- **`llrf_shell` Flavor**: **Baseline** (`platform/marble_zest/llrf_shell.sv`, the default `SHELL_SRC`)
- **Register map**: the base map in `uspas_llrf_core/regmap.py`
- **Testbench**: Uses unified cocotb runner `tb/llrf_shell/` based on `uspas_llrf.tests.test_llrf_shell.TB_llrf_shell`.
- **Board build**: `marble/` (`make -C designs/alsu/marble`), firmware in `marble/soc/`; chassis I/O in `marble/design_mid.vh`: the external permits (FO board, PMOD2) and the ARC detectors (PMOD1) as its design I/O (`design_pkg.sv`), the Modbus UART on Zest PMOD1; no external trigger pin.

---

## Frequency and Clocking Summary

| Signal | Ratio | Frequency | Unit |
| :---: | :---: | :---: | :---: |
| Master Oscillator (MO) | - | 500.394 | MHz |
| Local Oscillator (LO) | MO / 12 * 11 | 458.695 | MHz |
| DSP Clock (`dsp_clk`) | LO / 4 | 114.674 | MHz |
| DAC Clock (`dac_clk`) | LO / 2 | 229.347 | MHz |
| ADC IF (`IF_adc`) | MO / 12 | 41.699 | MHz |
| DAC IF (`IF_dac`) | MO / 12 | 41.699 | MHz |
| ADC IF / `dsp_clk` | 4 / 11 | - | - |
| DAC IF / `dac_clk` | 2 / 11 | - | - |
| GT ref_clk | MO / 4 | 125.099 | MHz |

- **Zest Reference Clock**: LO (458.695 MHz)

---

## Simplified DSP Architecture

```mermaid
flowchart LR
    subgraph RX_Path["Receiver Path (ADC x8)"]
        ADC["ADC Raw Inputs<br/>(8 Channels)"] --> WASH["DC Washout Filter"]
        WASH --> DDC["Non-IQ DDC"]
        RX_DDS["RX DDS NCO<br/>(4/11 @ dsp_clk)"] --> DDC
        DDC --> IQ_BB["I, Q Baseband"]
        IQ_BB --> RX_CORDIC["RX CORDIC<br/>(Cartesian -> Polar)"]
        RX_CORDIC --> AMP_PHS["Amp, Phase"]
    end

    subgraph Control_Loops["Dual PI Feedback Loops"]
        AMP_PHS --> PI0["PI Loop 0<br/>(Amp & Phase PI, ADC Ch 6)"]
        AMP_PHS --> PI1["PI Loop 1<br/>(Amp & Phase PI, ADC Ch 6)"]
        PI0 --> DRIVE["Baseband Drive (I/Q)"]
        PI1 --> DRIVE
    end

    subgraph TX_Path["Transmitter Path (DAC x2)"]
        DRIVE --> TX_CORDIC["TX CORDIC<br/>(Phase Offset Compensate)"]
        TX_CORDIC --> DUC["2x Interpolation & DUC"]
        TX_DDS["TX DDS NCO<br/>(2/11 @ dac_clk)"] --> DUC
        DUC --> DAC["DAC Outputs<br/>(2 Channels)"]
    end

    subgraph Diagnostics["Diagnostics & Interlocks"]
        IQ_BB --> RAW_BUF["Raw & IQ Buffers<br/>(2k samples / ch)"]
        DRIVE --> RAW_BUF
        IQ_BB --> CIC["CIC Decimation<br/>Recorder (Base Period 22)"]
        DRIVE --> CIC
        CIC --> CBUF["Circular Buffer<br/>(64k x 24-bit)"]
        IQ_BB --> INLK["Fast Interlock Monitor<br/>& RF Permit Latch"]
    end
```

---

## DAC1: analog phase reference

DAC0 drives the high power amplifier with loop 0. DAC1 gives other devices an analog phase reference at the same frequency, from loop 1: a constant amplitude that follows the phase setpoint and the phase ramp, and stays on when an interlock trips (`drv1_permit_bypass`, 1 at boot).

- **Setup:** leave loop 1 open (`loop1_amp_enable` = `loop1_phs_enable` = 0) and set `loop1_amp_setpoint` to the amplitude wanted. It is 0 at boot, so DAC1 is silent until then.
- **Phase:** the firmware adds loop 0's phase setpoint and phase ramp table to loop 1 (`loop1_phs_setpoint_sync`, 1 at boot). Write the setpoint and the table to loop 0 only, and leave `loop1_phs_mod_enable` at 0.
- **Offset:** `loop1_phs_setpoint` is a constant phase added to DAC1, 0 at boot.
- **Difference from DAC0:** loop 0 is closed, so DAC0 also moves with the feedback's corrections. DAC1 does not, nor with loop 0's sinusoid or feed-forward.
- **Valid while loop 0's phase loop is closed:** opening or closing it usually comes with another `loop0_phs_setpoint` (drive phase instead of field phase), and DAC1 moves by the difference.
- **Trip during a ramp:** DAC0 goes off, DAC1 finishes the ramp.
- **Off:** `soft_drive1_enable` = 0. A failed boot self-test also clears it.

> **Do not select `I1Q1`** (`dac_drive_sel` = 1): it puts loop 1, which ignores the interlocks, on DAC0 and so on the amplifier.

---

## DSP Configuration & Calibration Factors

### `dsp_config['ALSU']`
```python
{
    'DSP_CLK_CYCLE': 8.7,           # ns (~114.674 MHz)
    'LO_AMP': 74840,                # DDS LO Amplitude
    'NUM_DDS': 4,                   # RX DDS Numerator
    'DEN_DDS': 11,                  # RX DDS Denominator (IF/Fs = 4/11)
    'TX_NUM_DDS': 2,                # TX DDS Numerator
    'TX_DEN_DDS': 11,               # TX DDS Denominator (IF/Fs = 2/11)
    'TX_SECOND_NYQUIST': False,     # 1st Nyquist zone
    'TX_AFE_SPECTRAL_FLIP': False,    # analog TX mixer spectral flip (XORed with the DUC's)
    'CIC_BASE_PERIOD': 22,          # CIC base decimation period
    'CIC_SHIFT_BASE': 7,
    'INLK_SHIFT_BASE': 11,
    'INLK_SHIFT_ADD': 0,
    'PRL_ADC_CHAN': 7,              # Phase reference ADC channel
    'LOOP0_ADC_CHAN': 6,            # Feedback ADC channel for Loop 0
    'LOOP1_ADC_CHAN': 6,            # Feedback ADC channel for Loop 1
    'DAC_DRIVE_SEL': 2,             # 2: I0I1 mode: DAC0 is loop 0, DAC1 loop 1
    'DRV0_PULSE_MODE': 0,            # CW mode
    'DRV1_PULSE_MODE': 0,
    'DRV1_PERMIT_BYPASS': 1,        # DAC1 is a phase reference, not interlocked
    'LOOP1_PHS_SETPOINT_SYNC': 1,   # and follows loop 0's phase setpoint and ramp
    'SLOW_SNAP_CIC': True,          # Slow data snapshot with cic_waves (CW)
    'EVCODE': 5
}
```

### Calibration Factors
- **`rx_gain`**: `2.415648`
- **`tx_gain`**: `1.548405`
- **`rx_phase_off_deg`**: `0.8440 degree`
- **`tx_phase_off_deg`**: `0.0 degree`
- **`rx_dds_omega_deg`**: `130.9091 degree`
- **`tx_dds_omega_deg`**: `65.4545 degree`
- **`cic_wfm_gain`**: `5.546751`
- **`inlk_gain`**: `0.570886`
- **`inlk_tx_gain`**: `0.171939 + 0.376493j`
- **`rx_iq_gain`**: `1.466909`
- **`tx_iq_gain`**: `0.390604 - 0.855303j`
- **`max_amp_setpoint`**: `20104`

---

## Memory Map & Static Registers

### Static Buffers (11-bit depth = 2048 samples, 18-bit signed I/Q)
| Buffer Name | Base Address (Hex) | Word Width | Access | Description |
| :--- | :---: | :---: | :---: | :--- |
| `adc0_buf` .. `adc7_buf` | `0x12000` - `0x15800` | 16-bit signed | R | Raw ADC waveform buffers (2k each) |
| `adc0_i_buf` .. `adc7_i_buf` | `0x16000` - `0x19800` | 18-bit signed | R | ADC demodulated In-phase buffers |
| `drv0_i_buf`, `drv1_i_buf` | `0x1a000`, `0x1a800` | 18-bit signed | R | DAC drive In-phase buffers |
| `adc0_q_buf` .. `adc7_q_buf` | `0x1b000` - `0x1e800` | 18-bit signed | R | ADC demodulated Quadrature buffers |
| `drv0_q_buf`, `drv1_q_buf` | `0x1f000`, `0x1f800` | 18-bit signed | R | DAC drive Quadrature buffers |
| `circle_data` | `0x30000` | 24-bit signed | R | Circular buffer waveform recorder (64k depth) |

### Status & Diagnostic Registers
| Register Name | Base Address (Hex) | Width / Sign | Access | Description |
| :--- | :---: | :---: | :---: | :--- |
| `llrf_circle_ready` | `0x10800` | 2-bit unsigned | R | Circular buffer status |
| `sig_buf_ready` | `0x10801` | 8-bit unsigned | R | Raw ADC buffers ready mask |
| `sig_iq_buf_ready` | `0x10802` | 20-bit unsigned | R | IQ buffers ready mask |
| `dsp_slow_data` | `0x10900` | 16-bit unsigned | R | Slow bridge streaming data |
| `mon_amp` | `0x10a00` | 16-bit signed (x16) | R | Channel amplitude monitor array |
| `mon_phs` | `0x10a10` | 17-bit signed (x16) | R | Channel phase monitor array |
| `fault_amp` | `0x10a20` | 16-bit signed (x16) | R | Channel amplitude latched at the first fault (fault record) |
| `rf_pwr_status` / `latch` | `0x00003` / `0x00005`| 10-bit unsigned | R | RF power interlock status and latched bits |
| `arc_permit_sum` | `0x00009` | 1-bit unsigned | R | ARC interlock overall permit |
| `loop0_amp_err`, `phs_err` | `0x0000a`, `0x0000b` | 15-bit signed | R | Loop 0 amplitude and phase error monitors |
| `loop1_amp_err`, `phs_err` | `0x0000c`, `0x0000d` | 15-bit signed | R | Loop 1 amplitude and phase error monitors |
| `evr_live_ts_lo` / `hi` | `0x00020` / `0x00021` | 32-bit unsigned | R | EVR live 64-bit timestamp |

### Control & Configuration Registers (Mapped to `0x11000`+)
| Register Name | Width / Sign | Access | Description |
| :--- | :---: | :---: | :--- |
| `rx_dds_phase_step` | 32-bit unsigned | RW | RX DDS NCO phase increment (`1561806288`) |
| `rx_dds_phase_shift` | 19-bit signed | RW | RX DDS CORDIC phase offset (`1229`) |
| `rx_dds_modulo` | 12-bit unsigned | RW | RX DDS phase accumulator modulo (`4`) |
| `rx_dds_amplitude` | 18-bit unsigned | RW | RX DDS LO amplitude (`74840`) |
| `tx_dds_phase_step` | 32-bit unsigned | RW | TX DDS NCO phase increment (`780903144`) |
| `tx_dds_phase_shift` | 19-bit signed | RW | TX DDS CORDIC phase offset (`0`) |
| `tx_dds_modulo` | 12-bit unsigned | RW | TX DDS phase accumulator modulo (`4`) |
| `tx_dds_amplitude` | 18-bit unsigned | RW | TX DDS LO amplitude (`74840`) |
| `tx_phase_offset` | 19-bit signed | RW | TX baseband phase compensation (`95325`) |
| `loop0_amp_setpoint` | 18-bit signed | RW | Loop 0 Amplitude setpoint |
| `loop0_phs_setpoint` | 18-bit signed | RW | Loop 0 Phase setpoint |
| `loop0_Kp_amp`, `Ki_amp` | 18-bit signed | RW | Loop 0 Amplitude PI gains |
| `loop0_Kp_phs`, `Ki_phs` | 18-bit signed | RW | Loop 0 Phase PI gains |
| `loop0_amp_enable`, `phs_enable` | 1-bit unsigned | RW | Loop 0 PI loop enable flags |
| `wave_samp_per` | 7-bit unsigned | RW | CIC decimation multiplier (default `1`) |
| `chan_keep` | 10-bit unsigned | RW | Bitmask of captured channels in circular buffer |
| `dac_drive_sel` | 2-bit unsigned | RW | DAC multiplexer selection (`2`: I0I1) |
| `drv0_permit_bypass`, `drv1_permit_bypass` | 1-bit unsigned | RW | Drive ignores all permits (`0`, `1`) |
| `loop1_phs_setpoint_sync` | 1-bit unsigned | RW | Loop 1 adds loop 0's phase setpoint and ramp to its own setpoint (`1`) |
| `inlk_inlk_mode` | 2-bit unsigned [16] | RW | RF power interlock mode per channel (`3`: HiHi, trips at or above the threshold). Set the thresholds before the permit mask |
| `prl_adc_chan` | 3-bit unsigned | RW | Phase reference channel (`7`) |
| `loop0_adc_chan`, `loop1_adc_chan` | 3-bit unsigned | RW | Loop 0/1 feedback channel (`6`) |
