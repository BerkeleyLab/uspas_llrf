# Accelerator Designs & LLRF Shell Variants

This directory contains the accelerator facility designs: which `llrf_shell` each uses (`SHELL_SRC`), extensions of the register map (`design.py`), design-specific RTL (ALSU `phase_ramp.v`, not yet in the build (plan step 7e), and `design_pkg.sv`; LEMP `llrf_shell.sv`, `design_pkg.sv`, `fiducial_int_gen.v`, `triggers.sv`, `timing_core_local.v`, `interlock/`, with their unit tests in `designs/lemp/tb/`), and the simulation testbenches. Each design's Marble+Zest build is in `designs/<design>/marble/` (`make -C designs/<design>/marble`), its SoC firmware in `designs/<design>/marble/soc/`; the shared board level is `platform/marble_zest/`.

---

## Key Concepts

1. **Frequency Configurations (`FSET`)**:
   Every design operates using one of four fundamental frequency configurations:
   - **`USPAS`**: 115 MHz DSP clock, 20 MHz IF (IF/Fs = 4/23)
   - **`ALSU`**: 114.674 MHz DSP clock, 41.699 MHz IF (IF/Fs = 4/11)
   - **`LEMP`**: 119 MHz DSP clock, 25.5 MHz IF (IF/Fs = 3/14)
   - **`AWA`**: 94.286 MHz DSP clock, 20 MHz IF (IF/Fs = 7/33), 2nd Nyquist TX (145 MHz IF)

   The mapping from `DESIGN` to `FSET` is configured in `settings.mk` and parameter sets in `uspas_llrf_core/settings.json`.

2. **Design shells and the register map**:
   Each design has a top-level `llrf_shell`: the base shell by default (`SHELL_SRC` in `designs/rules.mk`), or its own, set by `SHELL_SRC` in its Makefile:
   - **SV shell** (`platform/marble_zest/llrf_shell.sv`, used by every design but LEMP, whose `designs/lemp/llrf_shell.sv` adds its features to the same blocks): the portable core `llrf_core` (`rtl/core/llrf_core.sv`: the register file, `diag`, `loops` (two `loop_ctrl`: feedback loops with amplitude and phase pulse modulation tables and a sinusoidal modulation, the former network analyzer), the permits and the trigger selection) with the Zest platform's `rx_chain` and `tx_chain` (`rtl/frontend/`) and the EVR receiver (types in `rtl/core/llrf_core_pkg.sv` and, for the shell's own, `rtl/core/llrf_shell_pkg.sv`; the localbus request types, which the BSP and the SoC share, in `rtl/localbus/localbus_pkg.sv`). Its ports are typed; a design's own I/O is `design_in`/`design_out`, typed by its `design_pkg.sv` (`rtl/core/design_pkg.sv` for designs without any; ALSU: its external permits and ARC detectors; LEMP: interlock, SSSB, PMOD triggers, EVR events). The register map, `uspas_llrf_core/regmap.py`, declares the rw registers, status words and readback windows; the build generates `_gen/llrf_shell_regs.sv` (registers, mirror, status banks and the readback mux), its package and the whole `llrf_shell.json`. The registers of a block instance (`Reg(..., inst='arc')`) reach the block as one config struct, `cfg_dsp.arc` of type `arc_cfg_t` from `llrf_core_pkg.sv`; `monitor_inlk` and `arc_inlk` take it as `input <inst>_cfg_t cfg`, and `loops` takes the per-loop registers `loopN_*` as `cfg_dsp.loop[N]` (`loop_cfg_t`). The build writes the shell's source list, `llrf_shell.f` (include directories, then the SV sources and the Verilog library), which the top merges with the other blocks' lists for Vivado, the top-level lint and topsim. The shell testbenches compile the same list; for the CDC check, which needs one plain-Verilog file for Yosys, `platform/marble_zest/tests/llrf_shell_cdc` converts the list's SV sources with sv2v and concatenates them with the preprocessed Verilog library into `llrf_shell_expand.v`.
   A design extends the base register map in `designs/<design>/design.py` (LEMP: 1k signal buffers, `iq_buf`, its own registers and status words; `status(rm)` and `rm.place_status()` add status words). It also selects what the map has: `PLATFORM`, the platform blocks outside `llrf_core` its shell has (`regmap.PLATFORM_BLOCKS`: `rx_chain`, `tx_chain`, `evr`, `timing_core`; by default `regmap.BASE_PLATFORM`, the base shell's four; LEMP has no `timing_core`), `RAW_ADC_BUF` (default `True`), the raw ADC buffers, and `CBUF_AW` (default 16), the circle buffer's depth (one bank) and its `circle_data` window, which the shell's `CBUF_AW` takes from the map (`MAP_CBUF_AW`). The build writes the core's configuration (`N_ADC`, `N_DRIVE`, `RAW_ADC_BUF`) to `_gen/llrf_core_cfg_pkg.sv`, which `llrf_core_pkg.sv` imports. `app/uspas_llrf/tests/test_design_maps.py` checks the result against the step-1 baselines in `_baseline/`.

3. **Unified Cocotb Verification**:
   A common testbench class, `uspas_llrf.tests.test_llrf_shell.TB_llrf_shell`, is used across designs. Each design has its own test runner in `designs/<design>/tb/llrf_shell/` parametrized for its specific frequency set, clock rates, and loopback/feedback channel configurations.

4. **`llrf_shell` Flavors**:
   uspas, alsu, awa and pip-ii use the base shell, by default; LEMP has its own:

| `llrf_shell` Flavor | Base Location | Used By Designs | Key Features |
| :--- | :--- | :--- | :--- |
| **Baseline** | `platform/marble_zest/llrf_shell.sv` | `uspas`, `alsu`, `awa`, `pip-ii` | Dual-loop PI feedback with amplitude and phase pulse modulation tables (`loopN_amp_mod`, `loopN_phs_mod`, 16k x 18-bit, `2^loopN_pulse_res_shift` clocks per entry), raw/IQ sample buffers packed at `2^SIG_BUF_AW` (2k; LEMP 1k, `designs/lemp/design.py`), standard pulse gating via `pulse_gen`, circular buffer, fast interlocks. |
| **LEMP** | `designs/lemp/llrf_shell.sv` | `lemp` | The base blocks (ADC 6/7 as DC channels) plus the LEMP features: the EVR trigger of `timing_core_local` (accelerate/standby with mode delays, `wave_trig_sel` EVR), four PMOD triggers and the DAC permit latch on `wave_trig`, per-loop phase shift, SSSB (plan step 9c, D27–D29). See `designs/lemp/README.md`. |

> **Roadmap**: the LEMP interlock on the common `monitor_inlk` (step 16, with the LEMP clock-domain-crossing fixes), `phase_ramp` for ALSU (step 7e, deferred), and the portable LLRF core (step 19). See `doc/llrf_shell_unification_plan.md`.

---

## Design Matrix Summary

| Design (`DESIGN`) | Frequency Set (`FSET`) | `llrf_shell` Source | Readback windows | Pulse modulation | Special Features / Operating Mode |
| :--- | :---: | :--- | :--- | :---: | :--- |
| **`uspas`** | `USPAS` | `platform/marble_zest/llrf_shell.sv` (default) | `regmap.py` | Yes | USPAS 2023 educational setup, CW/Gated |
| **`alsu`** | `ALSU` | `platform/marble_zest/llrf_shell.sv` (default) | `regmap.py` | Yes | ALS-U Accumulator Ring LLRF (500 MHz MO) |
| **`lemp`** | `LEMP` | `designs/lemp/llrf_shell.sv` | `regmap.py` + `design.py` | Yes | SLAC LEMP modernization (2856 MHz MO) |
| **`pip-ii`** | `AWA` | `platform/marble_zest/llrf_shell.sv` (default) | `regmap.py` | Yes | Fermilab PIP-II Linac pulse modulation |
| **`awa`** | `AWA` | `platform/marble_zest/llrf_shell.sv` (default) | `regmap.py` | Yes | AWA pulsed setup |

---

## Chassis I/O

The connections of miscellaneous signals to the Marble / Zest IO ports, fixed per design in `designs/<design>/marble/design_mid.vh`: the shell's external trigger (`ext_trigger`, from a pin through `reg_tech_cdc`, or 0) and trigger output (`trig_out`), and every PMOD pin a design uses. Pins a design does not assign stay undriven; the SoC has no PMOD pins.

| | **USPAS** | **ALSU** | **LEMP** | **AWA** | **pip-ii** |
|----------------------:|:-----------------------------:|:---------------------------:|:-----------------------------:|:------------------------------:|:------------------:|
| Marble MMC PMOD (J16) | Front panel OLED | Front panel OLED | Front panel OLED | | |
| Marble PMOD1 (J12) | Trigger input [0], output [1] | ARC detectors | Rear I/O board: triggers, permit relay, modulator status | | |
| Marble PMOD2 (J13) | | Interlock I/O (FO board) | Trigger and EVR event diagnostics | Front panel LED | |
| Marble QSFP2 Ch.1 | | Timing EVR | Timing EVR | | |
| Zest PMOD1 (J17) | | Modbus RTU [3:0] | SSSB controls | Up converter enable [7:6], on from configuration | |
| Zest PMOD2 (J18) | | | | Trigger input [1] | Trigger input [1] |
| Zest SMA (J20) | | | | Up converter LO helper (LMK output) | |
| Zest HDMI (J19) | | | Rear I/O board: LVDS triggers, permit relay, modulator status | | |

Sources: `designs/<design>/marble/design_mid.vh`; the AWA J20 clock in `designs/awa/marble/soc/init_zest.c`. ALSU and LEMP have no external trigger pin (`ext_trigger` is 0); they trigger from the EVR. The EVR receiver on QSFP2 Ch.1 is in every design's top level; only ALSU and LEMP use it.

`designs/lemp/README.md` has LEMP's full pin table.
