# llrf_shell Unification & SystemVerilog Architecture Plan

Status: draft v15. All review questions resolved (D1–D22); v8 and v9 revise D1 after LEMP review (LEMP keeps 1K signal buffers and its one-call `iq_buf` readout); v10 adds step 6b and splits step 7 into 7a–7e; 7e (ALSU thin shell, `phase_ramp`) is deferred; v11 splits step 9 into 9a–9e after the LEMP survey (D23–D26); D27–D29 record the LEMP review of 9c; D30 the interlock CDC fix (9d); v12 makes step 10 a hardware check of `main`'s LEMP bitstream instead of a merge (D31); v13 keeps the network analyzer's 32-bit phase step (D32) and adds step 14, source lists instead of `*_expand.v` and top-level checks (D33); v14 folds step 15 into step 13: the sinusoidal modulation in each `loop_ctrl` (D34), adds to step 14 the localbus-copy rename and SystemVerilog style, step 13b (the sinusoid's phase per captured buffer), step 13c (Bode measurement in software, chirps in the tables, D35) and step 18, re-baselining the register maps once the deployed designs run `main`; v15 adds step 19, the portable LLRF core that a guest repository installs with pip (D36, §2.10). newad retired for llrf_shell (D14); sv2v in the flow (D15); per-design `top/` and `soc/` (D16, D20); ALSU merge-back (D17–D19, D21–D22).
Scope: `designs/*/llrf_shell.v`, `static_regmap.json`, `llrf_dsp/`, `uspas_llrf/model/llrf_shell.py`, `uspas_llrf/tests/test_llrf_shell.py`, and LEMP branch `llrf_dsp/llrf_shell.v`.

## D. Decisions (from review)

| # | Decision |
|---|---|
| D1 | `SIG_BUF_AW = 11` (2048 samples) for every design **except LEMP, which keeps `SIG_BUF_AW = 10`** (1024 samples, as on the LEMP branch; revised in v8 after LEMP review). uspas/alsu go from 4K to 2K; awa/pip-ii stay at 2K. `designs/lemp` on main is a uspas symlink until step 9 and follows uspas until then. Signal buffers are packed at their natural size (`2^SIG_BUF_AW`), so the 20 I/Q buffers always form one contiguous region; LEMP keeps its `iq_buf` window over it (`addr_width` 15, v9). The 2K designs keep the §1.1 map; only LEMP's buffer addresses differ. |
| D2 | Pulse-modulation LUTs are in **every** design. No `PULSE_LUT_EN`. |
| D3 | Modulation is indexed from the **pulse start**, is **additive**, and applies to **both amplitude and phase** per loop. The modulation tables use bedrock `dsp/dpram.v`. |
| D4 | A Python allocator is the source of truth for the address map. |
| D5 | No clients use hard-coded addresses; leep resolves names. Address moves are free. |
| D6 | Assembly is split into the blocks `rx_chain`, `loop_ctrl` (including modulation), `tx_chain`, `diag` and `lb_rd_mux`. |
| D7 | `designs/<d>/` stays as the place for per-design customization. LEMP's shell, which today lives only on the LEMP branch, is merged back as `designs/lemp`. |
| D8 | Phase modulation table entries are 18-bit, in raw `phs_setpoint` units (full ±180°). |
| D9 | LEMP's `loopN_phs_shift`/`loopN_phs_shift_delay` are **kept**, with names unchanged. They coexist with the phase modulation table. |
| D10 | 16K entries per modulation table (stretched by `2^res`) is enough. |
| D11 | **LEMP register naming** is adopted for all designs: `drvN_pulse_mode` and `soft_driveN_enable` replace `pulse_modes` and `soft_drive_enable`; loop-scoped regs use the `loopN_` prefix. |
| D12 | `timing_core_local`, `fiducial_int_gen` and `triggers` stay **LEMP-only**, under `designs/lemp/`. |
| D13 | `LEMP_bypass` (and the other `LEMP_*` branches) is deferred. |
| D14 | **newad is retired for `llrf_shell`.** A Python generator produces the register file, the SV package and `llrf_shell.json` (§2.4). `marble_bsp` kept newad until step 12, which generates its register file from `regmap.py` too. |
| D15 | **sv2v (v0.0.12, as in the CI image) is installed.** `llrf_shell_expand.v` becomes the sv2v output, consumed by Vivado, Yosys CDC and (optionally) Icarus. |
| D16 | **`top/<design>/`** per design, on a shared `top/common/` base, for top-level IO mapping, extra IP, constraints and synthesis settings (§2.8). |
| D17 | **ALSU (`alsu_fork`) is merged back early** (step 3). ALSU keeps the uspas base shell; its differences go to `top/alsu/` and `soc/alsu/` (§3.2). |
| D18 | The **upgraded `arc_inlk`** (ARC detector test/reset strobes, 0.5 s pulse) is adopted in the shared `diag` block for **all** designs. |
| D19 | **`phase_ramp` stays ALSU-specific and unchanged** in `designs/alsu/`: loop 0 only, started by an **EVR** event, cleared when the loop opens (same as today). The ALSU shell wires it into `loop_ctrl` through the generic `phs_offset` hook. A ramp source inside a generic loop modulator is **future work** (§1.2.1). |
| D20 | **Per-design SoC:** `soc/common/` + `soc/<design>/`, with a `system.v` expansion port for design peripherals (ALSU Modbus UART1) (§2.9). |
| D21 | **Register naming convention** (§2.4.1): loop-scoped registers use `loopN_<func>_<field>`, extending D11. ALSU's `phase_ramp_*` becomes `loop0_phs_ramp_*`, and `designs/alsu/scripts/phase_ramp.py` is updated. |
| D22 | `BLOCK_RAM_SIZE=65536` is **ALSU-only** (`soc/alsu/design.mk`). Other designs keep 32768. |
| D23 | LEMP's **`interlock_wrapper` moves as-is** to `designs/lemp/interlock/` (step 9d): it stays newad on localbus segment 2, and its JSON is still merged into the config ROM. A port to `regmap.py` is not scheduled during the unification; after it, step 15 moves the LEMP interlock onto the common `monitor_inlk`. |
| D24 | **LEMP-only status words and registers are placed by the `regmap.py` allocator**, like the 1K buffers (D1). The LEMP-branch addresses are not kept (its `sssb_alarm`/`sssb_rf_status` at 0x11/0x12 collide with main's EVR words); LEMP software finds them by name in the JSON. The moves are recorded for `test_regmap_compat`. |
| D25 | The LEMP branch's **fiber/GTP files and `flash.sh` are dropped** (`fiber_top.v`, `fiber_rules.mk`, `gtp_setup.tcl`, `gtp_config/`, `flash.sh`): nothing references them, and its EVR uses the same `evr_gt_wrapper` as main. |
| D26 | **LEMP boots with main's drive pulse mode** (`DRV0/1_PULSE_MODE` = 1), not the LEMP branch's CW (0); operators set the mode at run time. |
| D27 | **LEMP has one master trigger** (LEMP review of 9c, 2026-11): `fiducial_sel` is removed and `wave_trig_sel` alone selects `wave_trig`'s source, in the shared encoding (the 9b `Fiducial` value is withdrawn). `fiducial_int_gen` is folded into `timing_core_local`, which gives one EVR trigger (accelerate or standby per `event_sel`, after each fiducial) with its mode delay `trig_acc_delay`/`trig_stb_delay`; `wave_trig_sel` = EVR (3) selects it; `wave_trig` follows it by its mode delay plus `trigger_delay`, which delays every source as in the other designs (user decision; the LEMP answer on dropping `trigger_delay` only confirmed no LEMP software uses it). `wave_trig` restarts the PMOD triggers (`trig_N_delay` after it) and re-arms the DAC permit latch. LEMP operation: `wave_trig_sel` = 3, `event_sel`, `trig_acc_delay`, `trig_stb_delay` from software. The LEMP branch's mixed modes (PMOD triggers on timing while the LLRF runs on a local trigger) are not used; the PMOD triggers shift by a few dsp clocks against the fiducial (accepted). |
| D28 | **LEMP phase shift at clock resolution**: `pulse_gen` registers `pulse_clk` (count − start, aligned with `pulse_dval`), exported by `loop_ctrl` and `loops`; the LEMP shell compares it with `loopN_phs_shift_delay`, so modulation tables (`pulse_res_shift` > 0) can be used with the phase step (LEMP review). |
| D29 | LEMP review also settled: `dds_reset_out` = `dsp_reset`; `evcode`, `trig_rsts_p` and `evr_sync_status` are dropped (`trigger_delay` stays, D27); `ext_trigger` as in the base shell; the event-clocked rate counters are fixed with the timing rewrite (counted on `dsp_clk`, gated by the strobes); the `triggers` quirks are LEMP's to fix, done in their MR into 9c (one-shot triggers; see step 9c). |
| D30 | **The interlock's watchdog crossings are fixed in 9d**, the one change to D23's as-is move: the EPICS and admin watchdog faults (`ttlive`, `lb_clk`) are synchronized to `clk` (`reg_tech_cdc`) before they are ORed with the `clk`-domain `test_*_wdog_ok` bits, so interlock bits 1 and 6 no longer mix two clock domains into one flop (the CDC check's two BAD crossings, also on the LEMP branch); the timeouts reach `interlock_mon` two `clk` cycles later. |
| D31 | **Step 10 is a hardware check instead of a merge** (2026-11-11): `main` is not merged into the LEMP branch. LEMP tests the `top/lemp` bitstream built on `main` (CI job `llrf_synthesis: [lemp]`) on its hardware, with the LEMP test notebook ported to `main` (step 10), and moves to `main`. The LEMP branch keeps its app and analysis scripts until LEMP moves them. |
| D32 | **The network analyzer keeps its 32 + 12-bit phase step** (2026-11-13, step 13): `ntw_analyzer` becomes `dds #(.DWH(32))`, not the 20 + 12 layout of `rx_dds_*`/`tx_dds_*`, so its registers keep their widths (named `ntw_dds_*` in the refactor; D34 then makes them each loop's `loopN_sin_*`). With `modulo` 0 the step is binary over 44 bits (resolution F_S / 2^44, 6.5 µHz) instead of 32 (0.027 Hz); the old `ntw_analyzer.py` set only the high part, at F_S / 2^32 with DWH 32 and would have had about 110 Hz with DWH 20. |
| D33 | **Per-block source lists replace `*_expand.v` for synthesis** (2026-11-14, step 14): each block exports its source list and the shared groups it depends on, merged without duplicates at the top; `*_expand.v` stays for the tools that need one Verilog file (Yosys CDC, iverilog). Top-level lint, an address-map check and `topsim` in CI give the hand-written top the checks a block design would. |
| D34 | **Sinusoidal modulation in each `loop_ctrl`** (2026-11-14, step 13, folding in the former step 15): the network analyzer's sinusoid is a CW modulation source of each loop, next to the pulse-gated tables. Its use, in the CW designs (USPAS, ALSU) with the internal or always trigger, is a Bode plot of each loop (amplitude and phase) for its stability margins. One `dds #(.DWH(32))` per loop; added to the amplitude setpoint (saturated, then the open-loop clamp) and/or the phase setpoint (wrapped) by `loopN_amp_sin_enable`/`loopN_phs_sin_enable`, not gated by the pulse, and free-running (reset only by `dsp_reset`): a Bode point is the loop's steady-state response, and a restart on every trigger (each circle buffer in the always mode) would jump the excitation phase and excite the loop's transient, unless the trigger period is a multiple of the excitation period (a `loopN_sin_restart` option was dropped for that reason). No phase reference from the firmware is needed: from one capture of the drive (`drvN_{i,q}_buf`) and the field, the plant P = field / drive at the excitation frequency (the excitation phase cancels, and so does the CIC recorder's response), the loop gain L = C·P with the PI controller C from `Kp`/`Ki`, the closed-loop response T = L / (1 + L) and S = 1 / (1 + L); |T| also follows from the known excitation amplitude. A snapshot of each loop's dds phase per captured buffer (step 13b) lets T = field / setpoint be measured directly as well, and so C in situ (scaling, pipeline delay): a check against the controller model. The shared `ntw_*` registers and the shell instance go; the four ntw status words' slots hold each loop's modulated setpoints (`loopN_amp_setpoint_mod`, `loopN_phs_setpoint_mod`), so no status word moves. |
| D35 | **Chirps use the modulation tables** (2026-11-14, step 13c): a chirp for the whole loop response in one capture is a table played from the loop trigger, not a second phase accumulator in RTL. The tables cover a capture: 2^14 entries × 2^`res` clocks (`res` 11: 292 ms against the 208 ms of a 4-channel capture at `wave_samp_per` 127, updating at 56 kHz against the recorder's 39.4 kHz); in the always mode the chirp can last exactly one buffer (USPAS: `mod_len` 11684 at `res` 11), a periodic excitation without transient or leakage; and starting on the trigger that frames the buffer, its phase is known, so T = field / setpoint is measured directly. An RTL chirp only pays for a pulsed design whose tables are in use, or for excitation above the table's Nyquist frequency. |
| D36 | **Portable LLRF core** (2026-11-27, step 19): the hardware-independent part of the shell becomes a core that a guest repository installs from PyPI (`pip install uspas_llrf_core`) and generates as an IP directory (RTL, register file and register map); decisions on the package in §2.10. Its boundary: the loops (`loop_ctrl`: `dsp_core`, pulse, table and sinusoidal modulation), `diag` (signal and circle buffers, `cic_waves`), the interlocks (`monitor_inlk`, `arc_inlk`), the trigger selection, the permits and the generated register file. Board-specific, outside it: the RX and TX chains (Zest IF sampling: `rx_chain`'s non-IQ DDC, `tx_chain`'s DUC and DAC select), the EVR receiver, `marble_bsp`, the SoC and `top/`. The Marble designs build from the same core sources. The first guest is `pynq_llrf` (RFSoC), which today instantiates `dsp_core` directly (`designs/ip/rtl/llrf_dsp.v`). |

---

## 0. Inventory of variants

### 0.1 Main branch: uspas / awa / pip-ii

| Aspect | uspas (alsu, lemp symlink to it) | awa | pip-ii |
|---|---|---|---|
| `SIG_BUF_AW` | 12 | 11 | 11 |
| ADC raw bufs | `0x12000`–`0x19fff` | `0x12000`–`0x15fff` | `0x12000`–`0x15fff` |
| `dac0/1_raw_out` | — | `0x16000`–`0x16fff`, hard-wired 0 | — |
| IQ bufs (I then Q, 10 each) | `0x1c000`–`0x2ffff` | `0x17000`–`0x20fff` | `0x16000`–`0x1ffff` |
| Pulse LUTs | — | — | `pulse0_lut` `0x20000`, `pulse1_lut` `0x28000`, each 32K×16 |
| Extra newad regs | — | — | `lut0_len`, `lut1_len`, `pulse_res_shift`, `pulse_modulation_enable` |

Apart from these, the files are identical except for cosmetics: `&` vs `&&` on 1-bit `inlk_arc_permit`, and `sig_buf_transferred` declared `[N_CH-1:0]` where `[N_ADC-1:0]` is correct.

### 0.2 LEMP branch (`origin/LEMP`, 449 ahead / 42 behind main)

Changes to `llrf_dsp/llrf_shell.v` relative to the merge-base:

| Area | LEMP change | Category |
|---|---|---|
| RX | ADC ch 6, 7 are **DC-coupled**: raw ADC `<< (DWBB-DW)` goes to the sig/cic buffers, bypassing the DDC; the loop field select still uses DDC data | rx_chain variant |
| Buffers | `SIG_BUF_AW=10`. `buf_delay` reg delays the sig_buf and cic capture after the trigger | diag (generic) |
| Loop | Per-loop `loopN_phs_shift` and `loopN_phs_shift_delay`: a phase step added to `phs_setpoint` from `pulse_start + delay` to the pulse end | kept in LEMP shell (D9) |
| Pulse | `loopN_pulse_start` is 32-bit, `pulse_gen` AW=32. `pulse_modes`/`soft_drive_enable` split into `drvN_pulse_mode`/`soft_driveN_enable` | naming adopted everywhere (D11) |
| Interlock | New ports `intlk_latch_in[7:0]` and `intlk_trig_in`. `dac_permit_int` is cleared by any latch and re-armed on a fiducial edge, and drives `drive_on` in place of `soft_drive_enable` | design-specific |
| Timing | `timing_core_local` (4 hard-coded DSP events 151/152/1/10) replaces `timing_core`; HB/PPS/OC status is dropped. `fiducial_int_gen` adds `fiducial_sel`, `event_sel` and acc/stb delays | LEMP-only, `designs/lemp/` (D12) |
| Triggers | `pmod_trigs[3:0]` from `triggers.v` × 4 using newad `// auto(ix_t,4)` per-instance registers. Gated by the interlock latch | LEMP-only, `designs/lemp/` (D12) |
| Trig select | `WAVE_TRIG_*` encoding **renumbered** (ALWAYS=0, INT=4, EVR=7, versus main's INT=0, ALWAYS=4, EVR=3). `cic_waves` gets `wave_trig_sel`/`buf_trig` ports | conflict |
| I/O | Adds `dds_reset_out`, `dds_cos/sin`, `sssb_*`, `fiducial_ext`, `evr_events`, plus `` `AUTOMATIC_map `` | design-specific |
| Readback | `reg_bank_1` is reassigned (dsp clk freq, sssb, EVR event freqs, acc/stb cycles) | design-specific |

Issues seen in the LEMP delta, to fix while porting:

| # | Issue |
|---|---|
| L1 | DC channels: `sig_iq_flat` puts the ADC sample in the **Q** slot (I=0), but `sig_i/q_buf` put it in **I**. The CIC and sig buffers therefore disagree. Pick I=ADC, Q=0. |
| L2 | `wave_trig_sel` is an lb1 (dsp-domain) newad reg, but it is passed through `data_xdomain` as if it came from lb_clk. The crossing is redundant, and its `clk_in` is wrong. |
| L3 | Blocking assignments (`trig_rsts_n = 0`) inside `always @(posedge dsp_clk)`. |
| L4 | `WAVE_TRIG_*` renumbering breaks the shared Python `WaveTrigSel` enum. Use one encoding and add `Fiducial` as a new value rather than renumbering. |
| L5 | `pulse_high_len - phs_loop_shift_delay` underflows when the delay exceeds the pulse length. Fix: compute the step in the LEMP shell from `loop_ctrl`'s `pulse_idx` (`pulse_dval && idx >= delay`), instead of running a second `pulse_gen` on `high_len - delay`. |

### 0.3 ALSU branch (`alsu_fork`, 2 ahead / 0 behind main)

`alsu_fork` is the current state of the deployed ALSU LLRF. It is a merge-back from the separate `alsu-llrf-marble` fork. It does **not** change any `designs/*/llrf_shell.v`: ALSU still uses the uspas base shell.

| Area | ALSU change | Category |
|---|---|---|
| `llrf_dsp/arc_inlk.v` | ARC detector **test and reset**: `test_arc_dev` level becomes `test_mask` plus a `test_stb` strobe; `reset_arc_dev` becomes a strobe; both drive `dev_test_out`/`dev_reset_out` for a fixed **0.5 s** (`F_CLK` param). Has `arc_inlk_tb.v` | shared block, all designs (D18) |
| `llrf_dsp/phase_ramp.v` | **Phase ramp function generator** (not yet instantiated in any shell): on a `ramp_start` edge, steps the phase setpoint by `rate`, `steps` times. Each step waits until \|`err_phs`\| < `error_threshold` for 8 clocks, then dwells `ttime` clocks. 10 s timeout. Has `phase_ramp_tb.v` and `test_scripts/phase_ramp.py` (expects `phase_ramp_*` regs) | ALSU-only, `designs/alsu/`, as-is (D19) |
| `llrf_shell_skin.v` | Adds `fast_rf_permit_out` and `evg_permit_out` (already shell ports) to the CDC skin | shared fix |
| top | `marble_zest_mid.vh`: **PMOD1 → ARC detectors** (`permit_in`=[6:4], `test`=[2:0], `reset`=[3]); **PMOD2 → FO board** (`drive_permit_in`=[7], `slow_permit_in`=[6], `fast_permit_out`=[3], `fast_rf_permit_out`=[2], `evg_permit_out`=[1], `hpa_permit_out`=[0]); PMOD1/2 disconnected from `system` | `top/alsu/` (D16) |
| SoC HW | `system.v`: **UART1 Modbus-RTU** (`rs485_uart` from `submodules/modbus_mockup`) at `BASE_UART1=0x06000000`, IRQ 4, hard-wired to system `PMOD2[3:0]` (= board `ZEST_PMOD1`) | `soc/alsu/` + expansion port (D20) |
| SoC FW | Modbus client (`init_modbus.c`, `mb_client.c`); register map generated from `mb_addr_map.toml` by `modbusAddrMap.py`; `BLOCK_RAM_SIZE` 32K → 64K; `ZEST_BYPASS_AD7794_READS`; main loop timing changed | `soc/alsu/` (D20) |
| SoC tools | `localBusAddressMap.py` replaces `localbus_address_map.py` (array regs unrolled to `name_<i>`; `llrf.c` uses `MON_PHS_0`, `DSP_SLOW_ADC_MIN_0`); `gen_init_reg.py` `sizeof` fix | shared, all designs |
| Repo | `.gitmodules` + `modbus_mockup`; `dir_list.mk` `MB_MOCKUP_DIR`; `pyproject.toml` (`leep>=1.0.0`, `pymodbus`, `tomli`); bedrock bump; `test_scripts/` (Modbus, AD board, phase ramp); demo notebooks | shared / `designs/alsu/scripts/` |
| CI | `.gitlab-ci.yml` matrix reduced to `[alsu]`; other `*_run` jobs disabled | **do not merge**; replaced by a per-design matrix |

**Coupling to the register map:** `mb_addr_map.toml` refers to registers by leep name. Two kinds of names need care:
- names newad derives from instance names: `arc_reset_latch`, `arc_reset_arc_dev`, `arc_test_mask`, `arc_test_stb`, `inlk_amp_hi`, `inlk_inlk_mode`, `inlk_reset_inlk`
- reg-bank aliases: `rf_pwr_*`, `drive_permit_in`, `fast_permit_out`
The generator (D14) must reproduce all of them. `soft_drive_enable` is renamed by D11 (R5).

Issues seen in the ALSU delta, to fix while merging:

| # | Issue |
|---|---|
| A1 | `arc_inlk`: `reset_test_mask_r` is a hard-coded 4 bits and `{dev_reset_out, dev_test_out}` assumes `N_CH=3`. Size it as `N_CH+1`. |
| A2 | `arc_inlk`: `F_CLK` defaults to 125 MHz, and the shell does not pass it. ALSU's 114.7 MHz DSP clock gives a 0.545 s pulse. Derive it from `DSP_FREQ_MHZ` (already in `settings.mk`/`SYNTH_OPT`). |
| A3 | `arc_inlk`: test/reset requests that arrive during an active 0.5 s pulse are silently dropped. Add an `arc_testing` status bit so software can tell. |
`phase_ramp` stays as-is (D19). Only PR1 (needed by the toolchain) and PR2 (no behavior change at ALSU's clock) are applied now. PR3–PR5 are recorded for the future generic modulator (§1.2.1).

| PR1 | `phase_ramp` (**apply**): `dwell` uses `in_range` and `dwell_timeout` before they are declared. Verilator and sv2v are stricter about this; reorder the declarations. |
| PR2 | `phase_ramp` (**apply**): `timeout_counter` hard-codes `CLOCK_PERIOD = 8.7206e-9` (ALSU). Parameterize it from `DSP_FREQ_MHZ`; the ALSU value is unchanged. Keep the 10 s timeout. Done in step 3 as a `phase_ramp` `CLOCK_PERIOD` parameter with that default; ALSU's `DSP_FREQ_MHZ` was 114.58 (8.7276e-9); corrected to 114.67 in step 9b (`settings.mk`), so `1/F_DSP_HZ` now matches the default. |
| PR3 | `phase_ramp` (*future*): `steps = 0` makes `steps-1` underflow, so the ramp never finishes and always times out. `step_cnt` and `timeout_en` are not cleared by `reset_all`. |
| PR4 | `phase_ramp` (*future*): it outputs an **absolute** setpoint latched from `setpoint_start`, so `phs_setpoint` writes are ignored while it holds, and opening the loop snaps back. ALSU keeps this behavior (D19). A generic modulator would use an offset accumulator. |
| PR5 | `phase_ramp` (*future*): the comment says the in-range filter is 3 cycles, but the code uses 8. Make it a parameter. Move `timeout_counter`/`programmable_timeout` into their own file. |
| S1 | SoC: `rs485_uart` and its pins are hard-wired in the shared `system.v`, and the Modbus sources and 64K BRAM are unconditional in `common.mk`. Every design would inherit them. |
| S2 | Naming trap: `system`'s port `PMOD2` is board `ZEST_PMOD1`, not board `PMOD2`. Name the expansion port by function (`rs485_*`), not by PMOD. |
| A4 | Main loop (kept as is in step 3): `update_in_progress` is set and never cleared, so after the first second the BSP status is refreshed on every loop iteration instead of at 1 Hz. **Fixed** (MR `alsu_main_loop`): the flag is removed, so `DESIGN_FAST_MAIN_LOOP` (ALSU) refreshes the Marble/Zest status at 1 Hz like the other designs, and `design_poll()` (Modbus) no longer waits behind a full I2C status read on every iteration. |
| X1 | bedrock `xadc_pack.v` started a second DRP read after every XADC read; its DRDY OR-ed data into the next bus transaction (a corrupted instruction fetch in `soc/common/sim`). Fixed in bedrock 11af4fd (step 3). |
| Z1 | LEMP startup (pre-existing, seen in the step-3 `lemp_run`; not caused by step 3): after a bitstream load, BUFR `CLR` retries in bedrock `zest.c` `align_adc_clk_phase()` could cycle through only two `clk_div` phases and never reach the `phs_center` state, so the ADC clock phase check failed after 128 retries. Cause: the retry loop takes a fixed number of CPU cycles and the CPU/ADC clock ratio is stable, so each `CLR` release advanced the DCO phase by a constant step; whether that step reached the wanted phase depended on the firmware layout (the same board passed with a differently built image). Fixed in bedrock 7e0d061 (step 3): each release is delayed by a pseudo-random 0–1023 CPU cycles; confirmed on the LEMP board. Note: the `clk_div`→`dsp_clk` crossing is a single `reg_tech_cdc` flop in an asynchronous clock group, so `phs_center` remains its only margin control. |

### 0.4 Current status (step-1 baseline, 2026-10-06)

Reference results that later steps must reproduce (step 1, R2, R6). The reports themselves are kept outside the repository.

- Vivado: 2022.1, `xc7k160tffg676-2`, CI job `llrf_synthesis` (`top/marble_zest`, `make DESIGN=<d>`) on `main` 20c4c1c (bedrock b4ea165), on `alsu_fork` bb162b7 (bedrock e1313d5), and on the `LEMP` branch 2e25cd9 (bedrock 235f3e3; the later commits up to `origin/LEMP` 7e56f3b change only Python plotting scripts).
- CDC and tb: run locally on `main` 20c4c1c with bedrock e1313d5, on `alsu_fork` bb162b7, and on `LEMP` 2e25cd9 (`llrf_dsp/`, `llrf_dsp/tests/llrf_shell`). bedrock e1313d5 changes only `cic_wave_recorder`; with it, every newad `llrf_shell.json` and config-ROM JSON is byte-identical.
- `lemp` on `main` is a symlink to the uspas shell, not the LEMP-branch shell. The **LEMP-branch** row is the reference for step 9 (R1, R6), and `designs/lemp/_baseline/llrf_shell.json` is the LEMP-branch register map (2e25cd9).
- pip-ii is not in the CI synthesis matrix, so it has no Vivado result.

**Utilization and timing** (device totals: 101400 LUT, 202800 FF, 325 BRAM tiles, 600 DSP, 400 IOB)

| Design | Source | Slice LUT | Slice FF | BRAM tile | DSP | Bonded IOB | WNS / TNS (ns) | WHS / THS (ns) | WPWS (ns) |
|---|---|---|---|---|---|---|---|---|---|
| uspas | `main` | 23295 (22.97%) | 27219 (13.42%) | 232 (71.4%) | 32 (5.3%) | 148 | 0.554 / 0 | 0.047 / 0 | 0.264 |
| alsu | `main` | 23299 (22.98%) | 27223 (13.42%) | 232 (71.4%) | 32 (5.3%) | 148 | 0.200 / 0 | 0.041 / 0 | 0.264 |
| alsu | `alsu_fork` | 23661 (23.33%) | 27588 (13.60%) | 240.5 (74.0%) | 32 (5.3%) | 145 | 0.516 / 0 | 0.028 / 0 | 0.264 |
| lemp | `main` | 23298 (22.98%) | 27219 (13.42%) | 232 (71.4%) | 32 (5.3%) | 148 | 0.361 / 0 | 0.056 / 0 | 0.264 |
| lemp | `LEMP` branch | 25910 (25.55%) | 29990 (14.79%) | 136.5 (42.0%) | 34 (5.7%) | 144 | 0.375 / 0 | 0.041 / 0 | 0.264 |
| awa | `main` | 23455 (23.13%) | 27208 (13.42%) | 166 (51.1%) | 32 (5.3%) | 148 | 0.646 / 0 | 0.048 / 0 | 0.264 |
| pip-ii | `main` | — | — | — | — | — | — | — | — |

**Checks**

| Design | Source | Routing errors | DRC (all warnings) | CDC: CDC / OKX / BAD | tb `llrf_shell` (Verilator) |
|---|---|---|---|---|---|
| uspas | `main` | 0 | 23: LVDS-1 ×1, RPBF-3 ×22 | 278 / 646 / **0** | 12/12 |
| alsu | `main` | 0 | 23: LVDS-1 ×1, RPBF-3 ×22 | 278 / 646 / **0** | 8/8 |
| alsu | `alsu_fork` | 0 | 28: LVDS-1 ×1, RPBF-3 ×27 | 278 / 646 / **0** | 8/8 |
| lemp | `main` | 0 | 23: LVDS-1 ×1, RPBF-3 ×22 | 278 / 646 / **0** | 6/6 |
| lemp | `LEMP` branch | 0 | 28: PDRC-153 ×4, PLHOLDVIO-2 ×4, RPBF-3 ×20 | 300 / 451 / **0** | 60/60 (USPAS, ALSU, LEMP, AWA configs × 15) |
| awa | `main` | 0 | 23: LVDS-1 ×1, RPBF-3 ×22 | 278 / 646 / **0** | 12/12 |
| pip-ii | `main` | — | — | 278 / 646 / **0** | 12/12 |

Notes:
- Every build meets timing. ALSU on `main` has the smallest setup margin (WNS 0.200 ns); on `alsu_fork` it is 0.516 ns.
- `alsu_fork` costs +362 LUT, +365 FF and +8.5 BRAM tiles (+8 RAMB36, +1 RAMB18) over ALSU on `main`. The +8 RAMB36 is consistent with the SoC block RAM going from 32K to 64K (D22). The LUT/FF split between `phase_ramp`, the upgraded `arc_inlk` and the Modbus UART was not measured.
- Pin assignments (site, signal, IO standard, drive, slew) are identical on `main` and `alsu_fork`. `alsu_fork` drives the PMOD lines in a fixed direction (ARC detectors, FO board; IBUF 57→43, OBUF 27→38, OBUFT 15→7), so bonded IOBs drop from 148 to 145 and RPBF-3 (incomplete inout buffering) rises from 22 to 27.
- LVDS-1 is the bidirectional `ZEST_HDMI_D1/D2` LVDS pairs, present in every `main` and `alsu_fork` build. The LEMP branch drives HDMI through `OBUFDS` (19 vs 15), so LVDS-1 does not appear.
- LEMP branch vs ALSU/uspas on `main`: +2.6K LUT and +2.8K FF (interlock, triggers, local timing, fiber), 95.5 fewer BRAM tiles (`SIG_BUF_AW=10` vs 12), +2 DSP. Clocking and GT use are the same (1 GTX channel, 2 MMCM, 7 BUFG).
- LEMP-branch PDRC-153/PLHOLDVIO-2: the four event outputs of `timing_evr` (`i_ev1..4/flagtoggle_cdc`, also driven to `PMOD2[7:4]`) are LUT outputs that clock the four `freq_gcount` gray counters. Gated clocks; revisit when `timing_core_local` moves into `designs/lemp/` (step 9).
- The LEMP-branch tb must import the branch's own `uspas_llrf` (`PYTHONPATH=<LEMP checkout>`). With the `main` package it fails on `LLRFShell.DSP_CLK_CYCLE`.

---

## Part 1: Unify the variants

### 1.1 Address map

Shown for `SIG_BUF_AW=11` (all designs except LEMP):

```
0x00000-0x0ffff  status regs / config ROM compat         (window unchanged)
0x10800-0x10a2f  ready flags, slow bridge, mon/fault amp  (unchanged)
0x11000-0x11fff  rw scalar regs + mirror readback         (window unchanged, generated)
0x12000-0x15fff  adc0..7_buf                    8 x 2K
0x16000-0x1afff  adc0..7_i_buf, drv0..1_i_buf   10 x 2K
0x1b000-0x1ffff  adc0..7_q_buf, drv0..1_q_buf   10 x 2K
0x20000-0x23fff  loop0_amp_mod                  16K x 18b
0x24000-0x27fff  loop0_phs_mod                  16K x 18b
0x28000-0x2bfff  loop1_amp_mod                  16K x 18b
0x2c000-0x2ffff  loop1_phs_mod                  16K x 18b
0x30000-0x3ffff  circle buffer                            (unchanged)
```

- The amplitude modulation table bases match pip-ii's `pulse0/1_lut`. Depth goes from 32K to 16K, and `pulse_res_shift` stretches the table to longer pulses.
- BRAM cost is 36 RAMB36 (4 × 16K×18; Vivado builds each table from 9 RAMB36 in 16K×2 mode, measured in step 7d), about pip-ii's 2 × 32K×16 before.
- 18-bit entries give full `DWBB` resolution for both amplitude and phase.
- `SIG_BUF_AW=11` halves signal-buffer BRAM for uspas and alsu.
- Signal buffers are packed at their natural size, `2^SIG_BUF_AW`, in a fixed order: raw ADC, then I (adc0..7, drv0..1), then Q. The 20 I/Q buffers are therefore one contiguous region in every design. The modulation table and circle-buffer bases are fixed for all designs; the buffer bases depend on `SIG_BUF_AW` (D5).
- LEMP (`SIG_BUF_AW=10`, D1) packs to:

  ```
  0x12000-0x13fff  adc0..7_buf                    8 x 1K
  0x14000-0x167ff  adc0..7_i_buf, drv0..1_i_buf   10 x 1K
  0x16800-0x18fff  adc0..7_q_buf, drv0..1_q_buf   10 x 1K
  0x14000-0x1bfff  iq_buf (alias)                 addr_width 15: all 20 I/Q buffers in one read
  0x19000-0x1ffff  unused
  0x20000-...      modulation tables and circle buffer, as above
  ```

  `iq_buf` keeps LEMP's one-call waveform readout with `addr_width` 15, as on the LEMP branch (base `0x1c000` there). With 2K slots it would need 16 and read twice the data. The alias is only a JSON entry over the per-buffer decodes; its unused tail (`0x19000`–`0x1bfff`) reads as an unmapped address.

### 1.2 Pulse modulation (amplitude + phase modulation tables) in `loop_ctrl`

Per loop:

```
pulse_gen (single counter, extended)  -> pulse_dval, idx = (pc - start) >> res   (P3, P5)
dpram #(.aw(14), .dw(18)) amp_mod_ram     port A: lb_clk r/w, port B: dsp_clk read
dpram #(.aw(14), .dw(18)) phs_mod_ram
amp_sp = sat(amp_setpoint + (amp_mod_enable & dval_d2 ? amp_mod : 0))  -> existing open-loop max clamp
phs_sp =     phs_setpoint + (phs_mod_enable & dval_d2 ? phs_mod : 0) + phs_offset
             (phase wraps, no sat; phs_offset is a design hook, tied to 0 in the base shell)
```

The `phs_offset` hook is used by two design shells:
- **LEMP:** phase step from `pulse_idx`.
- **ALSU:** `phase_ramp` on loop 0, with `phs_offset = setpoint_finish - loop0_phs_setpoint`. The effective setpoint is then exactly `phase_ramp`'s absolute output, so today's behavior is reproduced bit for bit (D19).

Registers per loop:
- `loopN_mod_len`, 15 bits, saturated to 2^14
- `loopN_amp_mod_enable`, `loopN_phs_mod_enable` (amplitude and phase table, like `loopN_amp/phs_loop_enable`)
- `loopN_pulse_res_shift`

These replace pip-ii's `lut0_len`, `lut1_len`, `pulse_modulation_enable` and the shared `pulse_res_shift`. LEMP's `loopN_phs_shift` and `loopN_phs_shift_delay` are kept (D9). `loop_ctrl` exports `pulse_idx`/`pulse_dval` and takes an additive `phs_offset` input; the LEMP shell computes the phase step from them (fixes L5).

Fixes for the review findings on [pip-ii/llrf_shell.v](../designs/pip-ii/llrf_shell.v):

| # | Fix |
|---|---|
| P1 | Remove the dead `drive_i_mod`/`drive_q_mod` code ([:839](../designs/pip-ii/llrf_shell.v#L839)). `res` means time resolution only. |
| P2 | Saturate the table length (`mod_len`) to `1<<MOD_AW` ([:1217](../designs/pip-ii/llrf_shell.v#L1217) truncates). |
| P3 | Index from the pulse start, `(pc - start) >> res` ([:1191](../designs/pip-ii/llrf_shell.v#L1191) indexes from the trigger). |
| P4 | Align the gate with the table data. `dpram` adds 1 clock and the index register adds 1, so the `dval` gate is delayed by 2 clocks (`dval_d2`) ([:745](../designs/pip-ii/llrf_shell.v#L745)). |
| P5 | Extend `llrf_dsp/pulse_gen.v` with an index output. Delete `mod_pulse_gen` and `pulse_lut_ram`. |
| P6 | Widen `end_val` to AW+1 bits in `pulse_gen.v`, so `start + high_len` cannot wrap. Use AW=32 everywhere (LEMP needs it). |
| P7 | Make `res` per loop. Leave modulation independent of `drvN_pulse_mode` and document it. |
| P8 | Add `test_pulse_modulation` and a bit-accurate model (§2.5). |
| P9 | `phase_ramp`: apply PR1–PR2 only (D19); add ALSU `test_phase_ramp`, ported from `phase_ramp_tb.v`. |

#### 1.2.1 Future: generic loop modulator (not scheduled)

Once `loop_ctrl` is stable, consider adding a **function-generator source** next to the modulation table AWG: an error-gated staircase or ramp, the same idea as `phase_ramp`. It would generalize ALSU's ramp to any loop and to amplitude or phase.

| Source | Shape | Timing | Gating | Today |
|---|---|---|---|---|
| Modulation table (AWG) | arbitrary, amp + phase | from pulse start, `2^res` clocks per entry | `pulse_dval` | in `loop_ctrl` (all designs) |
| Sinusoid (`dds`, step 13) | sine, amp and/or phase | free-running | per-loop enables, not gated by the pulse (CW) | in `loop_ctrl` (all designs), D34 |
| Function generator | staircase `steps` × `rate` | `ramp_start` edge (EVR/soft/`wave_trig`), dwell `ttime` | \|err\| < threshold, timeout | ALSU-only `phase_ramp` via `phs_offset` |

A generic version would address PR3–PR5: an offset accumulator, a strobe-based clear, `steps=0` handling, a parameterized filter, and per-loop instances using the `loopN_<func>_*` names. ALSU would move to it only after an explicit decision and a hardware comparison against its `phase_ramp`.

### 1.3 Behavioral impact accepted

- **uspas, alsu:** 2K buffers; all buffer addresses move.
- **awa:** zero-valued `dac_raw_out` dropped; IQ buffers move.
- **pip-ii:** IQ buffers unchanged. The LUTs become amplitude modulation tables, 16K deep, and each loop gains a phase modulation table.
- **LEMP:** keeps 1K buffers and the `iq_buf` window (`addr_width` 15) (D1); buffer addresses move to the packed layout in §1.1. Phase-step registers are unchanged, and the LUTs are added.
- **ALSU:** stays on the base shell; its own thin shell for `phase_ramp` is deferred with step 7e (`phase_ramp` was never in the deployed ALSU). Gains the LUTs; the arc test/reset strobes are already on `alsu_fork`. `phase_ramp_*` registers are renamed `loop0_phs_ramp_*` (D21). Modbus map names are preserved.
- **All designs (D18):** `arc_test_arc_dev` (level) → `arc_test_mask` + `arc_test_stb`, and `arc_reset_arc_dev` becomes a strobe with a 0.5 s output pulse.
- **All non-LEMP designs:** `pulse_modes` → `drv0/1_pulse_mode` and `soft_drive_enable` → `soft_drive0/1_enable` (D11). leep names, init JSON and model fields change with them.

---

## Part 2: SystemVerilog architecture: shared blocks, per-design shells

### 2.1 Layering

```
llrf_dsp/                         shared, tested blocks (one copy)
  llrf_shell_pkg.sv               types, constants, addr helpers
  llrf_shell.sv                   base shell: the blocks assembled with the generated register file (default SHELL_SRC)
  rx_chain.sv  loop_ctrl.sv  tx_chain.sv  diag.sv
  pulse_gen.v  dsp_core.v  cic_waves.sv  ...
localbus/                         localbus RTL shared by the shell, the BSP and the SoC (step 14c)
  localbus_pkg.sv                 request types: lb_req_t (a segment), lb_bus_req_t (the whole bus)
  lb_rd_mux.sv  lb_xdomain.sv (lb_dsp/lb_dac/lb_evr)
designs/<d>/                      per-design customization
  llrf_shell.sv                   (a design with its own shell) thin assembly: ports, regs instance, permits, timing, extras
  design.py                       register/block/feature declaration (extends base)
  _gen/                           generated: llrf_shell_regs.sv, regmap pkg, llrf_shell.json
  tb/llrf_shell/                  TB_llrf_shell subclass for design-specific tests
designs/lemp/                    + timing_core_local.v  fiducial_int_gen.v  triggers.v  interlock/
designs/alsu/                    + llrf_shell.sv (thin: base blocks + phase_ramp on loop0)  phase_ramp.v  scripts/
  tb/fiducial_int_gen/           unit test moved from LEMP's llrf_dsp/tests/ (D12)
```

The top level and the SoC follow the same base-plus-override pattern: `top/common/` + `top/<design>/` (§2.8) and `soc/common/` + `soc/<design>/` (§2.9).

`designs/rules.mk` gains a `DESIGN_SRC` list, so a design can add its own modules to the expansion and CDC sources.

- **Base shell:** `llrf_dsp/llrf_shell.sv` (step 12; `designs/uspas/llrf_shell.sv` before) is the reference assembly and the default `SHELL_SRC` in `designs/rules.mk`. uspas, awa and pip-ii **reuse it unchanged** (alsu too; its thin shell is deferred with step 7e): their Makefiles set nothing, and differ only by `FSET`/parameters. A design with its own shell (lemp) sets `SHELL_SRC = llrf_shell.sv`.
- **Custom shells:**
  - `designs/lemp/llrf_shell.sv` instantiates the same blocks with LEMP parameters, then adds its own ports, interlock, timing and triggers.
  - `designs/alsu/llrf_shell.sv` is the base assembly plus `phase_ramp`: `ramp_start` = EVR event, `error` = `loop_ctrl[0].err_phs`, output into `phs_offset[0]`.
- **Customization rules:** only through
  1. block parameters
  2. what the design shell wires around the blocks: permits, triggers, I/O and extra readback
  3. extra regmap windows declared in `design.py`

  Design shells never fork a block. A feature two designs need is promoted into a block parameter.

### 2.2 Block contracts

| Block | Ports (SV) | Parameters for variation |
|---|---|---|
| `rx_chain` | `adc_t adc[N_ADC]`, LO, `i_sel` → `iq_t sig_iq[N_ADC]` (to loops), `iq_t sig_iq_mon[N_ADC]` (to diag) | `DC_CH_MASK` (LEMP `8'b1100_0000`): those channels bypass the DDC on the monitor path (I=ADC≪guard, Q=0, fixes L1), while the loop path stays DDC |
| `loop_ctrl` | `loop_cfg_t cfg`, `iq_t field`, `trig`, `drive_permit`, `phs_offset`, `lb_if.slave` (2 modulation table windows) → `iq_t drive`, `pulse_dval`, `pulse_idx`, `err` (amp/phs, for design hooks such as ALSU `phase_ramp`), the modulated setpoints (status); a `dds` (DWH 32) for the sinusoidal modulation (D34) | `MOD_AW` (14), `PULSE_AW` (32); generate × `N_DRIVE` |
| `tx_chain` | `iq_t drive[N_DRIVE]`, `dac_drive_sel`, flip → `dac_a/b` | — |
| `diag` | `iq_t sig[N_CH]`, raw `adc[N_ADC]`, `buf_trig`, `cbuf_trig` → sig_buf array, cic_waves, monitor_inlk, arc_inlk (D18: test/reset strobes, 0.5 s pulse), `lb_if.slave` windows, `inlk_permit`; ARC detector IO passed to the shell | `SIG_BUF_AW` (11; LEMP 10, D1), `CBUF_AW`, `F_CLK` (from `DSP_FREQ_MHZ`, A2) |
| `lb_rd_mux` | `{hit[i], rdata[i]}` × N_WIN → `lb_rdata` | registered, READ_DELAY=3 preserved |
| design shell | flat Verilog-compatible ports, `llrf_shell_regs` instance (cfg/status structs), permits, trigger source, timing, design status wiring | — |

The permit logic stays in the design shell. uspas/alsu use `drive_permit_in`/`slow_permit_in`/arc; LEMP uses `intlk_latch_in` plus fiducial re-arm. Each shell hands `loop_ctrl` one `drive_permit[N_DRIVE]` vector.

Trigger selection is also design-owned, but uses one shared `WAVE_TRIG_*` encoding from the package, with `FIDUCIAL` added (L4). `buf_delay` becomes a generic `diag` input; uspas ties it to 0 or a register.

### 2.3 Package and types: `llrf_dsp/llrf_shell_pkg.sv`

```systemverilog
package llrf_shell_pkg;
  localparam int N_ADC = 8, N_DRIVE = 2, N_CH = N_ADC + N_DRIVE;
  localparam int DW = 16, DWLO = 18, DWBB = 18, LB_ADW = 18;
  typedef logic        [LB_ADW-1:0] addr_t;
  typedef logic signed [DW-1:0]     adc_t;
  typedef logic signed [DWBB-1:0]   bb_t;
  typedef struct packed { bb_t i; bb_t q; } iq_t;
  typedef struct packed {
    bb_t amp_setpoint, max_amp_setpoint, phs_setpoint, kp_amp, ki_amp, kp_phs, ki_phs;
    logic amp_enable, phs_enable, amp_reset, phs_reset, pulse_mode;
    logic [31:0] pulse_start, pulse_high_len;
    logic [14:0] mod_len;  logic [3:0] res_shift;  logic amp_mod_enable, phs_mod_enable;
  } loop_cfg_t;
  typedef enum logic [2:0] { WT_INT=0, WT_EXT=1, WT_SOFT=2, WT_EVR=3,
                             WT_ALWAYS=4, WT_MIXED=5, WT_FIDUCIAL=6 } wave_trig_sel_t;
  function automatic logic addr_in_array(addr_t a, addr_t base, int aw);
    return (a >= base) && (a < base + (addr_t'(1) << aw));
  endfunction
endpackage
```

### 2.4 Register map and register-file generation (D4, D14: replaces newad)

newad is retired for `llrf_shell`, and in step 12 for `marble_bsp` (`regmap.py --bsp`; since step 14c, `marble_bsp/bsp_regmap.py` on the declaration classes of `uspas_llrf/regdecl.py`). One Python declaration produces everything newad and the hand-written `static_regmap.json` produce today.

**What newad does for the shell today, and what replaces it:**

| newad function | Replacement |
|---|---|
| `// reg ... top-level` comments → register storage and `` `AUTOMATIC_decode `` | Generated `llrf_shell_regs.sv`: one decode per clock domain. Outputs are packed structs `cfg_lb_t`, `cfg_dsp_t`, `cfg_dac_t`, `cfg_evr_t` |
| `newad-force lb1/lb2/lb3 domain` (bus copied by `data_xdomain` into dsp/dac/gt clocks) | `domain=` attribute on each register. The generator emits the same `data_xdomain` bus copies (moved from the shell into `lb_xdomain.sv`), so CDC structure is unchanged |
| `single-cycle` strobes | `kind='strobe'` → 1-cycle pulse in the target domain |
| `-m` mirror readback window (`0x11000`, `mirror_out_0`) | Generated lb-domain shadow and readback mux for all rw registers |
| `regmap_*.json` + `scalar_*_regmap.json` + `merge_json.py` | Generator writes `llrf_shell.json` directly, in the **same leep schema** (`base_addr`, `addr_width`, `access`, `data_width`, `sign`, `description`) |
| `// auto(ix,N)` per-instance regs (LEMP `triggers`) | Array registers, `Reg('trigN_delay', count=4)` → `cfg.trig_delay[4]` |
| `` `AUTOMATIC_map ``, `_auto.vh`, `addr_map_*.vh` | Not needed. The shell instantiates `llrf_shell_regs` and reads struct fields |

**Declaration** (`uspas_llrf/regmap.py` holds the base; `designs/<d>/design.py` extends or overrides it):

```python
REGS = [
  Reg('rx_dds_phase_step', 32, domain='dsp'),
  Reg('wave_trig_sel', 3, domain='dsp', enum=WaveTrigSel),
  Reg('dac_drive_sel', 2, domain='dac', enum=DacDriveSel),
  Reg('evcode', 8, domain='evr'),
  Reg('circle_buf_flip', 1, kind='strobe', domain='lb'),
  *loop_regs(N_DRIVE),          # loopN_amp_setpoint ... loopN_mod_len, drvN_pulse_mode, soft_driveN_enable
]
STATUS = [                       # read-only, wired by the design shell into status_t
  Status('rf_pwr_hi', 10, domain='lb'),
  Status('loop0_amp_err', 15, domain='dsp'),   # dsp-domain status -> jit_rad_gateway bank
]
BLOCKS = [*sig_bufs(SIG_BUF_AW), *mod_tables(MOD_AW), Block('circle_data', aw=CBUF_AW, dw=24)]
# designs/lemp/design.py adds: Alias('iq_buf', base='adc0_i_buf', aw=15)
```

**Outputs** (into `designs/<d>/_gen/`):
1. `llrf_shell_regs.sv`: storage, per-domain decode and crossings, strobes, mirror, status readback (lb and jit_rad banks)
2. `llrf_shell_regmap_pkg.sv`: `cfg_*_t`/`status_t` structs, `ADDR_*`/`AW_*`, and index-ordered arrays (`ADDR_SIG_I_BUF[N_CH]`, `ADDR_AMP_MOD[N_DRIVE]`) for generate loops
3. `llrf_shell.json`, consumed unchanged by `leep.build_rom` (config ROM), the SoC C-header generator, `gen_init_reg.py` and `LocalbusAppMaster`

**SoC address-map headers (step 6).** Today two scripts make them: bedrock `localBusAddressMap.py` for `llrf_regs_addr.h` (unrolls arrays with `addr_width` 1–6 to `NAME_0..n`, drops arrays wider than that, timestamped output) and the repo's `soc/common/llrf/localbus_address_map.py` for `marble_regs_addr.h` (base names only, integer `base_addr` only). The firmware needs the unrolled llrf names (`MON_PHS_0`, `DSP_SLOW_ADC_MIN_0`) and the large marble arrays (`BSP_INFO_BUF`, `MARBLE_MBOX_BUF`). Replace both with one repo script that emits a base name for every entry plus `NAME_0..n` for arrays up to `addr_width` 6, accepts string or integer `base_addr`, checks duplicates and range, and has no timestamp. Both current headers agree on every common name, so this is a superset and needs no firmware change.
4. a README address table

**Allocation:**
- Address windows stay where they are today: status `0x00000`–, rw scalars `0x11000`– (mirror), blocks `0x12000`–`0x3ffff`.
- Inside each window the allocator assigns addresses with natural alignment and an overlap check. Scalar addresses may move (D5).
- Signal buffers are packed at their natural size (`2^SIG_BUF_AW`) in the fixed order raw ADC, I, Q, so the I/Q buffers are contiguous (§1.1). LUTs and the circle buffer keep fixed bases.
- `Alias(name, base=<block>, aw=N)` adds a read window over a contiguous run of blocks (LEMP `iq_buf`). It goes into the JSON only, adds no decode, and is exempt from the overlap check as long as it covers only signal buffers and unused space.
- `design.py` blocks go into a reserved design window.

**Naming:** registers keep flat names (`loopN_*`, `drvN_pulse_mode`, `soft_driveN_enable`; D9, D11). A generated pack fills `loop_cfg_t cfg[N_DRIVE]`, replacing the ~30 hand-written `assign`s.

**Checks:**
- `test_regmap_consistency` (cic_waves pattern): `P_ADDR_*` exported by the shell must equal the JSON.
- `test_regmap_compat` compares each design's generated JSON with the **baseline newad JSON captured in step 1** (for LEMP, `designs/lemp/_baseline/llrf_shell.json` is the LEMP-branch JSON, see step 1). Names, `data_width`, `sign` and `access` must match, except the intentional renames (D11) and additions (modulation tables) listed in `RENAMES`/`ADDITIONS` in `uspas_llrf/regmap.py`.
- Every `LLRFInitRegisters` field must exist in the regmap with a matching width.
- Every `leep_name` in `soc/alsu/mb_addr_map.toml` must exist in ALSU's generated JSON, including the instance-derived `arc_*`/`inlk_*` names and the `rf_pwr_*` aliases.

**Staging.** Step 6 swaps the generator in for newad with a Verilog backend that reproduces newad's decode and addresses on the monolithic shells. The SV outputs below and sv2v arrive with the block refactor in step 7a, the allocator rules with the address map in step 7b.

**Build** (`designs/rules.mk`, newad include removed):

```
regmap.py + design.py --> _gen/{llrf_shell_regs.sv, llrf_shell_regmap_pkg.sv, llrf_shell.json}
*.sv + *.v (blocks, design shell, _gen) --sv2v--> llrf_shell_expand.v   (single file, Verilog-2005)
```

`llrf_shell_expand.v` and `llrf_shell.json` remain the **only** artifacts that `top/marble_zest` and `soc/` consume, so the top-level integration contract is unchanged (see §2.8 for the per-design top).

#### 2.4.1 Register naming convention (D11, D21)

Every register is declared in `regmap.py`/`design.py`, so these rules are enforced in one place. The generator rejects names that break them.

| Scope | Pattern | Examples |
|---|---|---|
| Per loop (N = 0..N_DRIVE-1) | `loopN_<func>_<field>`, or `loopN_<field>` for core loop regs | `loop0_amp_setpoint`, `loop1_mod_len`, `loop0_phs_shift_delay`, `loop0_phs_ramp_rate` |
| Per drive output | `drvN_<field>`, `soft_driveN_<field>` | `drv0_pulse_mode`, `soft_drive1_enable` |
| Per block instance (was newad `// auto`) | `<inst>_<field>`, keeping today's names | `arc_test_mask`, `arc_reset_arc_dev`, `inlk_inlk_mode` |
| Arrays | base name; tools unroll to `<name>_<i>` (`localBusAddressMap.py`) | `mon_phs` → `MON_PHS_0` |
| Status aliases | kept as today | `rf_pwr_status`, `drive_permit_in` |

Renames (all in the step that introduces them; consumers updated in the same MR, R5):

| Old | New | Where |
|---|---|---|
| `pulse_modes[1:0]` | `drv0_pulse_mode`, `drv1_pulse_mode` | all designs (D11) |
| `soft_drive_enable[1:0]` | `soft_drive0_enable`, `soft_drive1_enable` | all designs, ALSU `mb_addr_map.toml` (D11) |
| `lut0_len`, `lut1_len`, `pulse_res_shift`, `pulse_modulation_enable` | `loopN_mod_len`, `loopN_pulse_res_shift`, `loopN_amp_mod_enable` + `loopN_phs_mod_enable` | pip-ii (§1.2) |
| `pulse0_lut`, `pulse1_lut` | `loopN_amp_mod` (+ new `loopN_phs_mod`) | pip-ii (§1.1) |
| `arc_test_arc_dev` | `arc_test_mask` + `arc_test_stb` | all designs (D18) |
| `phase_ramp_enable` | `loop0_phs_ramp_enable` | ALSU (D21) |
| `phase_ramp_steps` | `loop0_phs_ramp_steps` | ALSU |
| `phase_ramp_rate` | `loop0_phs_ramp_rate` | ALSU |
| `phase_ramp_ttime` | `loop0_phs_ramp_ttime` | ALSU |
| `phase_ramp_error_threshold` | `loop0_phs_ramp_error_threshold` | ALSU |
| status `ramp_finish`, `ramping_i`, `timeout_i` | `loop0_phs_ramp_finish`, `loop0_phs_ramp_ramping`, `loop0_phs_ramp_timeout` | ALSU |

`test_regmap_compat` takes its allow-list from `RENAMES`/`ADDITIONS` in `uspas_llrf/regmap.py`; each rename is added there in the step that makes it.

### 2.5 Model integration (`uspas_llrf/model/llrf_shell.py`)

1. **Design-aware model.** `LLRFShell(dsp_config, design='lemp')` loads features from `designs/<d>/design.py` or `uspas_llrf.regmap`: `sig_buf_aw`, `dc_ch_mask`, extra blocks. No hard-coded geometry.
2. **Init registers.** They come from the register map since step 6b (`Reg(..., init=)`, `regmap.init_registers()`). Add `loopN_mod_len`, `loopN_amp_mod_enable`, `loopN_phs_mod_enable` and `loopN_pulse_res_shift` (default 0, so CW behavior is unchanged). Add `buf_delay`. Rename `pulse_modes` → `drv0/1_pulse_mode` and `soft_drive_enable` → `soft_drive0/1_enable` (D11), and update `settings.json` `PULSE_MODES` consumers. A LEMP subclass adds `loopN_phs_shift`, `loopN_phs_shift_delay`, `fiducial_sel`, `event_sel` and the trigger regs. Regenerate `llrf_shell_init_regs.json` per design.
3. **Bit-accurate `PulseModulator`.** Mirrors the extended `pulse_gen` index, the 2-clock latency, additive saturated amplitude, wrapped phase plus optional `phs_offset` step (LEMP), and the open-loop clamp. It is the cocotb scoreboard.
4. **Modulation table helpers.** `gen_mod_tables(kind, n, ...)` (step 7d, `uspas_llrf/model/pulse_modulator.py`) returns `(amp_mod, phs_mod)` as int18 arrays in setpoint units, clipped against `cal_factors.max_amp_setpoint`.
5. **DC channels.** `RX` gains a `dc_coupled` flag (gain = `2**(DWBB-DW)`, no LO), so `cic_wfm_gain`/`rx_iq_gain` are right for LEMP ch 6–7.
6. **`PhaseRamp` model (ALSU).** Bit-accurate copy of today's `phase_ramp`: in-range filter, dwell, step count, timeout, absolute setpoint. It lives with the ALSU model extension and is the scoreboard for ALSU's `test_phase_ramp`.
7. **One trigger enum.** `WaveTrigSel` is declared in `regmap.py` (step 6b) and the model imports it; the generated package takes the RTL encoding from the same declaration, so Python and RTL share it (L4).

### 2.6 Testbench structure

- `TB_llrf_shell` (base) gets feature-driven tests. Run in **every** design:
  - `test_pulse_modulation`: amp and phase; corner cases `mod_len ∈ {0, 1, 2^14}`, `res > 0`, saturation, phase wrap, `start > 0`
  - `test_regmap_consistency`
- `designs/lemp/tb/llrf_shell/test_llrf_shell.py` subclasses it and adds:
  - DC-channel capture
  - interlock-latch / fiducial re-arm
  - `fiducial_int_gen` trigger
  - pmod triggers
- `designs/alsu/tb/llrf_shell/test_llrf_shell.py` runs `test_arc_inlk` (ALSU only, from step 5: test/reset strobes, 0.5 s pulse with `F_DSP_HZ` scaled down in sim, requests dropped while busy, `arc_testing` status), subclasses the base TB; `test_phase_ramp` comes with the deferred step 7e. It runs closed loop with the EVR event as start; the ramp advances only while the error is in range; covers timeout and loop-open snap-back. Modbus is tested on hardware (`designs/alsu/scripts/modbus_test.py`, `alsu_run` CI).
- Unit tests for each block in `llrf_dsp/tests/{rx_chain,loop_ctrl,tx_chain,diag}`, following the cic_waves SV-wrapper pattern.

### 2.7 Toolchain impact

| Tool | Status | Action |
|---|---|---|
| Verilator 5.051 | OK | Primary simulator for SV blocks and shells |
| Vivado 2022.1+ | OK | none |
| Icarus 12 | no interfaces | Optional: can run on the sv2v output |
| sv2v v0.0.12 (installed; CI v0.0.12-19-g7808819) | — | Produces `llrf_shell_expand.v`. Pin the version in `doc/developer_guide.md` and CI |
| Yosys 0.52 CDC check | limited `-sv` | Reads the sv2v output (`llrf_shell_skin.v` + `llrf_shell_expand.v`), unchanged rule |
| newad | — | Retired for `llrf_shell` (D14). Remove `newad_top_rules.mk` from `designs/rules.mk` |
| `top/marble_zest` | one dir for all designs, shared `_xilinx/` | Split into `top/common/` + `top/<design>/` (§2.8) |

### 2.8 Per-design top level: `top/<design>/` (D16)

**Why.** `top/marble_zest/` builds every design from one directory with `make DESIGN=x`. The design-specific top-level changes LEMP needs, and that today exist only on its branch, are:
- a separate **`interlock_wrapper` IP** on localbus segment 2 (`lb_addr[21:18]==2`), with its own `interlock_wrapper.json` merged into the config ROM
- **HDMI pins** changed from `inout` to `output`, driven by `OBUFDS` (modulator/SSSB/scope triggers gated by `mod_permit_out`)
- **PMODs** taken from `marble_bsp` and given to `pmod_trigs`, with different pull settings
- new `llrf_shell` ports (`intlk_latch`, `dds_*`, `sssb_*`, `evr_events`, `fiducial_ext`)
- a **fiber/GTP link** (`fiber_top.v`, `gtp_config/*.tcl`, `fiber_rules.mk`), extra XDC (QSFP2 pins, false paths) and `flash.sh`

On top of that, all designs share one `_xilinx/` project directory, so they cannot be built in parallel; the Makefile has a TODO for this.

**Layout** (mirrors `designs/`: a shared base, thin per-design directories, overrides only where needed):

```
top/common/                       board-level base for Marble + Zest (moved from top/marble_zest/)
  top_rules.mk                    IP_EXPAND/IP_JSON assembly, config_romx, gitid, bitstream, system_config/test
  marble_zest_top.v               base top: every board port
  marble_zest_mid.vh              system + config ROM + llrf_shell + marble_bsp, lb segments 0/1,
                                  + `include "design_mid.vh" for segments >= 2
  marble_zest_frame.v, topsim.*   simulation frame (Verilator top sim)
  pin_map.csv, timing.xdc         base constraints
  design_mid.vh, design_shell_*.vh  empty defaults
top/<design>/                     one per design: uspas, alsu, lemp, awa, pip-ii
  Makefile                        DESIGN=<d>; include ../common/top_rules.mk; optional overrides
  design_mid.vh  (optional)       extra IP instances + lb segments, IO buffers and pin logic
                                  (LEMP: interlock_wrapper @ seg 2, HDMI OBUFDS, PMOD, SSSB)
  design_shell_ports.vh, design_shell_wires.vh (optional)  extra llrf_shell ports and their signals
  design.xdc     (optional)       extra or overriding constraints (LEMP: QSFP2 pins, PMOD pulls, false paths)
  *.v / *.tcl    (optional)       design-only sources (LEMP: fiber_top.v, gtp_config/)
  _xilinx/                        per-design Vivado project (enables parallel builds)
```

ALSU's top differences, already on `alsu_fork` (§0.3), go into `top/alsu/design_mid.vh`:
- PMOD1 → ARC detectors (`arc_permit_in`, `arc_test_out`, `arc_reset_out`)
- PMOD2 → FO board permits
- `rs485_uart` on the SoC expansion port, with pins on `ZEST_PMOD1[3:0]` (§2.9)

The base `marble_zest_mid.vh` wires PMOD1/PMOD2 to `system` only when the design does not claim them (`` `ifndef DESIGN_OWNS_PMOD1 ``, added with ALSU in step 3).

**Override hooks** in `top/common/top_rules.mk` (defaults keep today's behavior):

| Variable | Default | LEMP example |
|---|---|---|
| `IP_EXPAND +=` | system, marble_bsp, `designs/<d>/llrf_shell_expand.v` | `+= designs/lemp/interlock/interlock_wrapper_expand.v` |
| `IP_JSON +=` | llrf_shell, marble_bsp, top | `+= .../interlock_wrapper.json` (with segment-2 base) |
| `TOP_SRC +=` | — | `fiber_top.v` + bedrock `mgt/qgtp_*` |
| `XDC_FILES +=` | `top.xdc`, `timing.xdc` | `design.xdc` |
| `TCL_HOOKS +=` | evr GT TCL | `gtp_setup.tcl` |
| `SOC_DESIGN` | `<d>` | builds `soc/<d>/` firmware and features (§2.9) |
| `PIN_MAP` | `../common/pin_map.csv` | own copy only if a base pin changes; prefer `design.xdc` overrides |

**Rules:**
- Board ports are fixed in the base top, which declares every board port. A design uses the ports the base leaves unused (HDMI, PMOD) from `design_mid.vh`; ports the SoC drives by default are released with a `DESIGN_OWNS_<port>` define. A port stays as the base declares it: LEMP's HDMI pairs are `inout` ports driven by `OBUFDS`, which makes them fixed LVDS outputs (an `output` declaration in the base would leave them undriven in the other designs, which fails DRC for their `LVDS_25` standard; checked in 9e). The `design_io.vh` hook for extra top ports was removed in 9e, since no design needs one.
- Localbus segments 0 (`llrf_shell`) and 1 (`marble_bsp`) are fixed. Segments 2 and up belong to the design. The `lb_rdata` mux gets a design extension with the first design that needs one (LEMP, step 9); `design_mid.vh` is included after the mux, so a plain macro there would be too late.
- Design-only IP lives under the design. LEMP's `interlock/` moves to `designs/lemp/interlock/`. It may keep newad, since D14 covers only `llrf_shell`. Its duplicate `ddc.v`, `noniq_ddc.v` and `triggers.v` are de-duplicated against `llrf_dsp/` and `designs/lemp/`.
- Entry points become `make -C top/<design>`, `make -C top/<design> system_config MARBLE_SERIAL=61`, and `make -C top/<design> system_test`. `top/marble_zest/Makefile` stays for one release as a forwarder, `make DESIGN=x` → `make -C ../x`. The SoC build (`soc/marble_zest/synth`) keeps taking `DESIGN`.

**Verification:**
- For each existing design, the per-design build must reproduce the step-1 baseline: same Vivado utilization and timing, same config ROM JSON, and `topsim` passing.
- Step 2 result: every Vivado input is byte-identical to the old layout for all five designs (`config_romx.v`, `llrf_shell_expand.v`, `system_expand.v`, `system_top.xdc`, `system32.dat`, tclargs), and the preprocessed `marble_zest_top.v` is identical; the only differences are the empty `design_io.vh`/`design_mid.vh` includes and absolute paths in comments of `marble_bsp_expand.v`. `soc/common/sim` passes.
- `topsim` was already broken before step 2 (it predates the `designs/` split: `llrf_shell`, `xadc_pack` and the GT primitives are not found). Fixing it is a separate item.
- For LEMP, compare `top/lemp` against the LEMP branch's `top/marble_zest` build: same utilization ballpark, identical pin and IO-standard report (`report_io`), and identical localbus segment map. ⚠ R1, R6

### 2.9 Per-design SoC: `soc/common/` + `soc/<design>/` (D20)

**Why.** `soc/marble_zest/` is shared by every design. Per-design differences are already handled by file-name suffixes (`init_zest_$(FSET).c`, `init_marble_$(FSET).c`). ALSU now needs extra hardware (Modbus UART1), extra firmware, a different `BLOCK_RAM_SIZE` and settings (`ZEST_BYPASS_AD7794_READS`), none of which other designs should inherit (S1).

**Layout** (parallel to `designs/` and `top/`):

```
soc/common/                       shared PicoRV32 SoC (moved from soc/marble_zest/common/)
  common.mk                       base SRC_V/SRCS, BLOCK_RAM_SIZE ?= 32768, includes soc/<design>/design.mk
  system.v                        base SoC + expansion port (below)
  system.c, console.c, settings.h shared firmware; settings.h includes "settings_design.h"
  llrf/                           llrf.c, gen_init_reg.py, localBusAddressMap.py (shared fixes from ALSU)
  sim/, top_sim/                  simulation, parameterized by DESIGN
  synth/                          standalone SoC bitstream (system_top.v)
soc/<design>/                     one per design: uspas, alsu, lemp, awa, pip-ii
  design.mk                       SOC feature flags, extra SRCS/SRC_V, BLOCK_RAM_SIZE override
  settings_design.h               design #defines (empty by default)
  init_zest.c, init_marble.c      moved from common/init_*_<FSET>.c (pip-ii reuses soc/awa/ ones)
  (alsu) init_modbus.c/.h, mb_addr_map.toml, modbusAddrMap.py
```

**Hardware hook: SoC expansion port** (added in step 3 with ALSU, its first user, so step 2 stays a pure re-layout). `system.v` keeps the core peripherals and exports one generic port:
- `ext_mem_packed_fwd` (CPU → peripheral) and `ext_mem_packed_ret` (OR-ed into the return bus)
- `ext_irq[3:0]`, mapped to `irqFlags[7:4]`

Design peripherals are instantiated **outside** `system.v`, in `top/<design>/design_mid.vh` (§2.8), which also owns their pins. ALSU puts `rs485_uart #(.BASE_ADDR(8'h06))` there, with `ext_irq[0]` = UART1 RX and pins on `ZEST_PMOD1[3:0]`. That fixes S1 and S2, and `system.v` has no ALSU-specific code.

**Firmware hook** (`design.mk` and `settings_design.h` exist from step 2; the hooks below come with ALSU in step 3).
- `design.mk` is included at the end of `common.mk`, so it can extend `SRC_V`, `SRCS` and `CFLAGS` and set `BLOCK_RAM_SIZE`. ALSU adds `rs485_uart`, the Modbus client and its generated register map, and `BLOCK_RAM_SIZE=65536` (ALSU-only, D22; others keep the 32768 default).
- `system.c` calls `design_init()`, `design_irq(irqs)` and `design_poll()`, and `console.c` calls `design_console(c)`. Weak no-op defaults are in `soc/common/design_hooks.c`; ALSU defines them in `soc/alsu/alsu_hooks.c` (Modbus init, RX IRQ, poll, console `s`), so the common code has no `#ifdef` tangle.
- ALSU's main-loop timing change is the `DESIGN_FAST_MAIN_LOOP` define in `settings_design.h`. The other designs keep the 20 Hz loop.

**Build wiring.**
- `top/common/top_rules.mk` builds the firmware, `system_expand.v` and `zest_fmc_dp.xdc` with `make -C soc/<design>/build -f soc/common/synth/Makefile DESIGN=<d>`, so per-design images do not collide. Before step 2 they shared `soc/marble_zest/synth/` and were only rebuilt when missing, so a local build of a second design reused the first design's firmware.
- `designs/<d>/llrf_shell_init_regs.json` (input to `init_llrf.c`) has a rule with no prerequisites, so a stale copy is never regenerated after model changes. Add the model as a prerequisite (separate fix).
- `mb_addr_map.toml` is validated against the generated `llrf_shell.json`: every `leep_name` must exist (§2.4 checks).

**Verification:**
- Each non-ALSU design's `system32.dat` stays functionally unchanged (same `system.map` symbols, same BRAM size), and `soc/common/sim` passes.
- ALSU must match the `alsu_fork` build: Modbus registers respond (`designs/alsu/scripts/modbus_test.py` on hardware), and `report_io` shows RS485 on the same pins. ⚠ R7

### 2.10 Portable LLRF core (D36, step 19)

**Why.** `pynq_llrf` (RFSoC) instantiates `dsp_core` in its own `llrf_dsp.v`. The RFSoC data converters mix and decimate, so the design takes baseband I/Q over AXI-Stream (several samples per beat, averaged to one) and its registers are separate ports behind AXI4-Lite. Around `dsp_core` it rebuilds pulse gating (its own `pulse_gen`), the RF permit and the setpoint plumbing, and it has none of the modulation tables, the open-loop clamp, the sinusoidal excitation for the Bode measurement, the waveform capture or the interlocks. Those are hardware-independent here already: `loop_ctrl` takes a `loop_cfg_t`, baseband I/Q, and a plain memory port for its tables. The goal of step 14 (`llrf_shell` as a self-contained core with its own source list) is the first half; this section is the second: the core as an installable, generated IP.

**Layers.**

| Layer | Contents | Where it lives |
|---|---|---|
| Core | `llrf_core`: `loops` (N_DRIVE `loop_ctrl`), `diag` (signal buffers, circle buffer, `cic_waves`, `monitor_inlk`, `arc_inlk`), trigger selection and delay, permits, the generated register file | this repo; shipped in the package |
| Front-ends | the register file's localbus segment (native); an AXI4-Lite bridge for guests that have no localbus; AXI-Stream adapters for several samples per clock (an averager into the core's one sample per clock, an interpolator out of it), as RFSoC's converters deliver | `localbus/` and `llrf_dsp/`; shipped |
| Signal chains | Zest: `rx_chain` (non-IQ DDC of the IF samples), `tx_chain` (DUC, DAC select). RFSoC: the converters' DDC/DUC | the platform: Marble here, `pynq_llrf` there |
| Platform | EVR receiver, `marble_bsp`, the SoC, `top/` | the platform |

`llrf_shell` becomes `llrf_core` plus the Zest chains, the EVR receiver and the design hooks, so the Marble designs exercise the same core a guest gets.

**Core interface.** Clocks: `dsp_clk`, and `lb_clk` for the register bus. The register file copies the bus only into the domains the core uses (today `dsp`, plus `dac` for the TX chain's registers and `evr` for the receiver's, which move to the platform side with their blocks). Inputs: baseband I/Q per receive channel (`bb_t`), raw ADC samples where the platform has them (Zest: yes; RFSoC: optional), the external trigger, an EVR trigger and timestamp as plain inputs, the permits. Outputs: drive I/Q and `drive_on` per loop, the permits and trigger outputs. Register bus: an `lb_req_t` segment and its read data.

**Configuration.** Channel counts and widths (`N_ADC`, `N_DRIVE`, `DW`, `SIG_BUF_AW`, `MOD_AW`, `F_DSP_HZ`) and the optional parts (raw ADC buffers, EVR registers) come from the design declaration, as the register map does. The config structs and widths are package types, which SystemVerilog cannot parameterize, so the generator writes them into a core package next to the register package (decided 2026-11-27; module parameters could not size the package's types).

**Register map.** The blocks declare their registers as today (`regmap.py`, `regdecl.py`); a configuration selects the blocks and instances, and the allocator places only those. The five Marble designs keep byte-identical maps.

**Bus.** The register file stays localbus-native: 18-bit segment, fixed read delay of 3 (the readback mux registers the address, then the data). The dsp status bank is read through `jit_rad_gateway`, which needs a prefill cycle before the read (badger's `mem_gateway` makes it today). An AXI4-Lite bridge in `localbus/` (or bedrock's, if one fits) turns each AXI read into prefill plus read with the fixed latency, so the generator does not change. Vivado infers the AXI interface from `s_axi_*` port names.

**Package and generator.** The distribution is `uspas_llrf_core` on PyPI (decided 2026-11-27): the model, the register-map generator (`regdecl.py`, `regmap.py`) and the RTL, with the command `uspas-llrf-core gen --design <design.py> --bus axil -o <dir>`, which writes an IP directory:
- the core RTL, the AXI-Stream adapters, and the library files it needs (the source lists of step 14a name them; the generated `cordicg_b22.v` included). Bedrock's files ship in the wheel with bedrock's licence (BSD 3-clause: the copyright notice, conditions and disclaimer go with them); `--bedrock <path>` uses the guest's own bedrock instead (`pynq_llrf` has it as a submodule), so one design does not compile two copies of `dpram` and the like, and the command lists any of the guest's files that differ from the shipped ones;
- the generated register file, register and core packages, and the register map JSON;
- a source list (`.f`) and a FuseSoC `.core` file;
- a flat Verilog wrapper at the IP boundary (AXI4-Lite, AXI-Stream and plain ports): `pynq_llrf` drops RTL into its block design as a Verilog module reference, which takes neither a SystemVerilog top nor packed-struct ports. No IP-XACT packaging: a source list is enough (decided 2026-11-27);
- a C header (`soc/common/llrf/localbus_address_map.py` writes one today) and the Python register map for the guest's driver;
- the package version and the generator's inputs, stamped in the generated files and the JSON.

The core distribution needs a light base: today `uspas_llrf/__init__.py` imports the app (dash, leep, pymodbus) and the dependencies include cocotb, pytest and flake8. `uspas_llrf_core` depends on numpy and scipy only, with extras `[test]` (cocotb, pytest) and `[dev]`; the app (`uspas_llrf`: Dash, LEEP, Modbus tools) depends on it. How the code splits between the two (the model and the generator moving under `uspas_llrf_core`, with `uspas_llrf` importing from it) is part of 19d.

**Decided (2026-11-27):** distribution on PyPI as `uspas_llrf_core`; a generated core package; the AXI-Stream averager and interpolator in the package (for several samples per clock, as on RFSoC); no IP-XACT, a source list and a drop-in Verilog wrapper; bedrock shipped with its licence, or the guest's through `--bedrock`.

---

## 3. Branch merge-back

### 3.1 LEMP (`origin/LEMP`)

LEMP diverged before the `designs/` split and carries about 2800 lines of app and analysis scripts, so a direct `git merge` of `llrf_dsp/llrf_shell.v` would conflict everywhere. Instead:

1. **Bring LEMP pieces to main, with tests.**
   - LEMP-only, into `designs/lemp/` (D12): `fiducial_int_gen.v` with its test, `timing_core_local.v`, `triggers.v`.
   - Generic, into shared blocks: `buf_delay` and 32-bit pulse fields, LEMP register naming (D11), and the `cic_waves` `buf_trig` change reconciled with main's `cbuf_free_run`.
2. **Build `designs/lemp/llrf_shell.sv` on main** from the shared blocks (`SIG_BUF_AW=10` and the `iq_buf` alias, D1), plus LEMP's ports, interlock, timing, triggers and readback. Fix L1–L5. Replace the current `designs/lemp` symlinks.
   Build **`top/lemp/`** (§2.8): `design_mid.vh` (`interlock_wrapper` @ segment 2, HDMI `OBUFDS`, PMOD, SSSB), `design.xdc`. Move `interlock/` to `designs/lemp/interlock/` as-is (D23). The fiber/GTP files and `flash.sh` are dropped (D25).
3. **Port LEMP's `test_llrf_shell.py` deltas** into the LEMP TB subclass. Use the LEMP-branch RTL as the reference for the trigger and interlock behavior (lockstep simulation, R1).
4. **Merge main into the LEMP branch** (skipped, D31: LEMP moves to `main` instead). For `llrf_dsp/llrf_shell.v`, `static_regmap.json` and `top/marble_zest/*`, take main's side; they are replaced by `designs/lemp` and `top/lemp`. Keep LEMP's Python scripts, and move the plotting ones under `uspas_llrf/app/` or `tools/`.
5. **Hardware check** on the LEMP Marble with `main`'s `top/lemp` bitstream (step 10, D31: `make -C top/lemp system_config MARBLE_SERIAL=<n>`, or the CI artifact). Then retire the shell copy on the LEMP branch: LEMP builds from `main`'s `top/lemp`, and the LEMP branch's `llrf_dsp/llrf_shell.v` is no longer maintained.

Deferred (D13): `LEMP_bypass` (klystron reverse interlock bypass), `LEMP_LCLSI_upgrade` and `LEMP_dac_sweep`. Once `designs/lemp` exists, `bypass` will most likely become a LEMP shell feature.

### 3.2 ALSU (`alsu_fork`)

`alsu_fork` sits directly on top of current main (2 commits), so it is merged **early** (step 3), before the shell refactor. Its features then flow into the new blocks like everything else.

1. **Merge `alsu_fork` into `cleanup_llrf_shell`**, then immediately re-home the ALSU-specific pieces:
   - top IO mapping (PMOD1 ARC, PMOD2 FO board) → `top/alsu/design_mid.vh`; the base `marble_zest_mid.vh` returns to main's wiring
   - Modbus UART1 → SoC expansion port, with `rs485_uart` instantiated in `top/alsu/design_mid.vh` (§2.9)
   - Modbus firmware, `mb_addr_map.toml`, `BLOCK_RAM_SIZE=65536`, `ZEST_BYPASS_AD7794_READS` → `soc/alsu/`
   - `test_scripts/` → `designs/alsu/scripts/`; the Modbus tests stay runnable against hardware
   - `.gitlab-ci.yml`: drop the fork-only matrix. Use a per-design matrix (`top/<design>`); `alsu_run` stays and the other `*_run` jobs are re-enabled.
2. **Shared upgrades for all designs:**
   - the new `arc_inlk` (fix A1–A3) and the `llrf_shell_skin.v` permit ports
   - `localBusAddressMap.py` (array unroll), the `gen_init_reg.py` fix and the `llrf.c` `_0` names
   - the `pyproject.toml` dependencies and the bedrock bump, after checking every design still builds
3. **`phase_ramp`** moves to `designs/alsu/phase_ramp.v` **as-is**, with only PR1–PR2 applied (D19), and `phase_ramp_tb.v` is kept. Wiring it into an ALSU thin shell (step 7e) is deferred: it was never instantiated in the deployed ALSU. Until then ALSU runs the base shell without it, exactly like `alsu_fork` today.
4. **Verify:**
   - non-ALSU designs reproduce their step-1 baselines, except for the new `arc_*` registers
   - ALSU matches an `alsu_fork` build in utilization, `report_io` and `llrf_shell.json`, plus the Modbus register map
   - hardware check through the `alsu_run` CI job ⚠ R7

---

## 4. Sequencing (one MR each, CI green)

1. **Baseline:** results for all design tbs, CDC, and Vivado utilization/timing, plus `report_io` and the config ROM JSON per design. **Archive each design's newad `llrf_shell.json`** under `designs/<d>/_baseline/`. For ALSU, take the baseline from an **`alsu_fork` build** (it is the deployed state), including the generated Modbus header. For LEMP, take it from the **LEMP branch** (`llrf_dsp/llrf_shell.json` at 2e25cd9, bedrock 235f3e3; 187 registers including `iq_buf`), not from `designs/lemp` on main, which is a uspas copy (replaced 2026-10-09). ⚠ R2, R6
2. **Per-design top and SoC** (§2.8, §2.9):
   - `top/common/` plus thin `top/{uspas,alsu,lemp,awa,pip-ii}/` with the override hooks and per-design `_xilinx/`
   - `soc/common/` plus `soc/<design>/` with `design.mk` and `settings_design.h`; move the `init_*_<FSET>.c` files (the SoC expansion port and firmware hooks move to step 3)
   - forwarders left in `top/marble_zest/` and `soc/marble_zest/`

   No RTL change. Each design must reproduce its step-1 baseline. ⚠ R6
3. **ALSU merge-back** (§3.2): add the SoC expansion port and the `design_init()`/`design_irq()`/`design_poll()`/`design_console()` firmware hooks (§2.9), merge `alsu_fork`, then re-home its top IO into `top/alsu/` and Modbus into `soc/alsu/` plus the expansion port. Adopt the upgraded `arc_inlk` (A1–A3) for all designs and the shared SoC tool fixes. Move `phase_ramp` to `designs/alsu/` as-is (PR1–PR2 only). Restore the per-design CI matrix. ⚠ R7
4. **`pulse_gen` extension** (index output, AW+1 `end_val`) with unit tests. Done as: `res` input and registered `pulse_idx = (pc - start) >> res`, aligned with `pulse_dval` (P3, P5); AW+1 `end_val` (P6); existing instances tie `res` to 0. The per-loop AW=32 instances and the removal of pip-ii's `mod_pulse_gen` move to step 5, where `loop_ctrl` replaces them; P4 (2-clock table latency) is in `loop_ctrl`.
5. **`loop_ctrl`** with amp and phase LUTs on `dpram` and the `phs_offset`/`err` hooks, plus `PulseModulator`, `test_pulse_modulation`, `test_arc_inlk` and unit tests. Done as a standalone block, no hardware change: `llrf_dsp/loop_ctrl.v` (one loop per instance, Verilog-2005 flat ports so the current iverilog/Yosys flow can read it; struct ports come with the package in step 7a), the bit-accurate `PulseGen`/`PulseModulator` models (`uspas_llrf/model/pulse_modulator.py`), `llrf_dsp/tests/loop_ctrl` (the modulation tests, scoreboarded by `PulseModulator`), and `test_arc_inlk` in the ALSU shell TB (the TB wrapper passes `F_DSP_HZ`). Shell integration moves to step 7d (below).
6. **Register generator** (§2.4): `regmap.py`, `llrf_shell_regs.sv`, pkg, JSON, sv2v expand rule, and one SoC address-map header generator for both `llrf_regs_addr.h` and `marble_regs_addr.h`. Swap it in for newad on the current (still monolithic) shell. It must pass `test_regmap_compat` against the step-1 JSON and the Modbus-name check before any block refactor. ⚠ R2. Done as a drop-in for newad: `uspas_llrf/regmap.py` (standard library only, run as a script by `designs/rules.mk`) declares the base registers in newad's order, and `designs/pip-ii/design.py` adds pip-ii's four. It writes `_gen/llrf_shell_regs.vh` (`LLRF_SHELL_REGS` decode and mirror, `LLRF_SHELL_PORTS_<inst>` for `inlk`/`arc`/`ntw`, the `ADDR_HIT_*` defines) and `_gen/regmap_llrf_shell.json`, with newad's allocation, so addresses do not move. For all five designs `llrf_shell.json` is byte-identical to the newad build and `llrf_shell_expand.v` is identical apart from comments. The shells keep their Verilog; only the `// reg … top-level` comments, the `newad-force` lines and the macro names changed. Status entries still come from `reverse_json.py` and blocks from `static_regmap.json`, because the readback mux is still hand-written. `soc/common/llrf/localbus_address_map.py` now makes both SoC headers, a superset of the old ones (every old define with the same value). Checks: `uspas_llrf/tests/test_regmap.py` (CI job `regmap_test`): `test_regmap_compat` per design (LEMP xfail until steps 9–10, its baseline is the LEMP-branch JSON), Modbus names, `LLRFInitRegisters`, allocation, header script. The SV backend and sv2v move to step 7a, the new allocator to step 7b.
6b. **Boot-time registers from the register map.** `regmap.py` is the single source for register names, widths, signs, enums (`WaveTrigSel`, `DacDriveSel`, `InlkFaultMode`) and the fixed boot defaults (`Reg(..., init=)`; `None` = firmware does not write it). `LLRFShell(dsp_config, design=...)` builds `LLRFInitRegisters` from the design's map with `regmap.init_registers()`; every assignment, including the values `gen_init_regs()` derives from the FSET, is range-checked. The `llrf_shell_init_regs.json` rule takes the FSET and register map from the design directory (not `DESIGN` from the environment), depends on the model, `settings.json` and `design.py`, and is cleaned. For every FSET the init JSON is unchanged. `test_init_registers` builds each design's model; renames in steps 7c–7e then change `regmap.py` only.
7. **Unified shell.** Split into five MRs so that the behavior-neutral refactor is verified on its own, before addresses move and registers are renamed:
   - **7a. SV backend and block refactor, no behavior change.** The register generator gets its SV backend: `llrf_shell_regs.sv` (`cfg_*_t` structs, the same `data_xdomain` copies, strobes, mirror) and `llrf_shell_regmap_pkg.sv`, still with step 6's allocation, so no address moves. `STATUS` and `BLOCKS` are declared in `regmap.py`/`design.py`; the generator writes the whole `llrf_shell.json` and the readback mux, retiring `reverse_json.py`, `merge_json.py` and `static_regmap.json` for these designs. Add `llrf_shell_pkg.sv`, `lb_if`, `lb_rd_mux`, `rx_chain`, `tx_chain` and `diag`, convert `designs/uspas/llrf_shell.sv` to blocks (alsu and lemp keep using it), and switch to the sv2v expand rule. awa and pip-ii keep their Verilog shells and the step-6 Verilog backend until 7b and 7d. Checks: `llrf_shell.json` byte-identical to step 6 for uspas, alsu and lemp; all shell TBs; `test_regmap_consistency`; no new CDC findings; per-design Vivado utilization and timing from CI comparable to step 6. ⚠ R3, R6
     Done as: `regmap.py --sv` writes `llrf_shell_regmap_pkg.sv` (`cfg_{lb,dsp,dac,evr}_t`, `status_{lb,dsp}_t`, `ADDR_*`), `llrf_shell_regs.sv` (the step-6 decode and mirror, the lb status banks, the `jit_rad_gateway` dsp bank and an `lb_rd_mux` over every window) and the whole `llrf_shell.json`; `Status`, `Block` and `Alias` declarations (`base_status()`, `base_blocks()`, `base_aliases()`) replace `reverse_json.py`, `merge_json.py` and `static_regmap.json` for these designs. Status words keep today's addresses; struct fields stay unsigned (newad declared them so). The readback mux decodes each window exactly (user decision): unmapped addresses read `0xfaceface` instead of aliasing onto the status banks or repeating the mirror. Blocks `lb_xdomain`, `lb_rd_mux`, `rx_chain`, `tx_chain` and `diag` hold the shell logic unchanged (except the DAC select: it was `always @(dac_clk)`, triggered on both clock edges in simulation while Vivado built it as combinational logic in front of the zest ODDRs, which register it; it is now `always_comb`, so simulation matches the hardware and the bitstream logic is unchanged; registering it on `posedge dac_clk` was not chosen, as it would add a 4 ns DAC cycle to the drive path and shift the TX phase); loops, permits, triggers, the network analyzer and EVR timing stay in the shell until 7d. `SHELL_SRC` selects the shell (alsu, lemp: `../uspas/llrf_shell.sv`; awa and pip-ii keep `llrf_shell.v` and the step-6 flow). sv2v converts only the SV sources, since it drops comments and with them the Verilog library's `verilator lint_off` pragmas; the library is preprocessed by Icarus as before. Verification: `llrf_shell.json` is the same map as step 6 (base addresses normalized to integers, user decision); a lockstep simulation runs the step-6 shell and the 7a shell on identical random stimulus (register writes, reads of every mapped address with prefill for the dsp bank, ADC and EVR data, permits, triggers, sweeps of `dac_drive_sel` and `wave_trig_sel`) and compares every output and `lb_rdata` on every lb, dsp and dac edge: 0 mismatches over about 1M edge checks in 4 seeds, while deliberate faults (a status counter, a DAC select) are caught; the CDC report has the same 278 flagged crossings with the same clock pairs; `test_readback_windows` checks that every JSON entry is decoded. `test_regmap_consistency` (`P_ADDR_*`) is not needed: the shell has no hand-written addresses. The TB reaches block internals through `shell_scope()`. R3: sv2v in `doc/developer_guide.md` and printed in CI (CI image v0.0.12-19-g7808819; v0.0.12 and v0.0.13 produce byte-identical `llrf_shell_expand.v`). R6: CI Vivado runs of uspas, alsu and lemp against step 3 (the last synthesized main, before step 4's `pulse_gen` bit): BRAM, DSP, IOB and BUFG identical, about 100 fewer LUTs and 22 fewer FFs per design, timing met with similar margins (worst path on the 250 MHz DAC clock, through the combinational DAC select into the ODDRs, 0.6 ns slack), same DRC counts; methodology SYNTH-6 rises from 56 to 108 (readback BRAMs without a merged output register), a timing hint only.
   - **7b. Address map (D1, D5, §1.1).** `SIG_BUF_AW` 11 (LEMP 10) with the packed buffer layout, the natural-alignment allocator for rw scalars, the LEMP `iq_buf` alias, and the modulation table window reserved. awa moves onto the shared shell (compact map and zero-valued `dac_raw_out` retired, §1.3). Names do not change, so leep, the app, EPICS and the Modbus map follow through the JSON and the generated headers; check for consumers that hard-code addresses. Expect the signal-buffer BRAM to halve for uspas and alsu; `*_run` CI on hardware. pip-ii keeps its shell until 7d. ⚠ R6
     Done as: `regmap.base_blocks(sig_buf_aw)` packs the signal buffers from 0x12000 (raw ADC, then I, then Q, natural size) and asserts they end below the modulation-table window, which `windows()` reserves (0x20000–0x2ffff, no decode until 7d) along with the fixed circle buffer. `SIG_BUF_AW` is 11 by default; `designs/lemp/design.py` sets 10 and adds the `iq_buf` alias (`aliases(rm, m)`, 0x14000, `addr_width` 15). The generated package exports `MAP_SIG_BUF_AW`, the shell's `SIG_BUF_AW` default, so the synthesized depth follows the map (simulation may use less). Only LEMP keeps `iq_buf`: in the 2K layout a window over all 20 I/Q buffers would need `addr_width` 16 and overlap the modulation tables, and no client uses it. awa uses the shared shell (`SHELL_SRC`); its `llrf_shell.v`, `static_regmap.json` and the zero-valued `dac0/1_raw_out` are gone, its raw buffers keep their addresses and its I/Q buffers move down 0x1000. The rw scalar addresses do not move: the step-6 allocator is already natural alignment with an overlap check, and moving them would only churn the generated headers. `REMOVALS` in `regmap.py` lists `iq_buf` and `dac0/1_raw_out` for `test_regmap_compat`; `test_external_ports` checks each register-owning instance's `// external` ports (name, width, single-cycle vs level, `address for` tables) against `regmap.py` in both directions; `test_readback_windows` runs per design and lets an alias cover unmapped space and whole signal buffers only. Clients read buffers by name, so only READMEs and an `app.py` docstring changed. Verification: the JSON diffs against 7a are exactly the moved `*_buf` windows and the listed removals; a lockstep simulation of the 7a and 7b uspas shells reads each register at its own map's address and shows no difference in outputs or read data, while a planted swap of two buffer windows is caught; shell TBs pass for uspas, alsu, lemp and awa. R6 (CI Vivado of 4c4e180 against 7a): BRAM tiles uspas 232 → 166, alsu 240.5 → 174.5, lemp 232 → 138, awa 166 unchanged; LUT/FF within noise; timing met everywhere (alsu's worst path is the DAC select into the zest ODDRs, 0.385 ns slack); same DRC counts. All `*_run` hardware jobs pass.
   - **7c. Renames (D11).** `pulse_modes` → `drv0/1_pulse_mode`, `soft_drive_enable` → `soft_drive0/1_enable` in `regmap.py` (`RENAMES`) and the shell; the model follows `regmap.py` (6b); `settings.json` `PULSE_MODES` consumers, `uspas_llrf/app`, EPICS `.bob` and ALSU `mb_addr_map.toml` change in the same MR. ⚠ R5
     Done as: `regmap.py` declares `drv{0,1}_pulse_mode` and `soft_drive{0,1}_enable` (1 bit each, boot values 0 and 1) and lists both renames in `RENAMES`; the shells (`designs/uspas/llrf_shell.sv`, pip-ii's `llrf_shell.v`) gather them into per-drive vectors. The model follows `regmap.py` (6b); `settings.json` splits `PULSE_MODES` into `DRV0_PULSE_MODE`/`DRV1_PULSE_MODE` (user decision). The firmware's `set_llrf_soft_drive_enable()` writes both enables; the app and dashboard write `drvN_pulse_mode` directly instead of a read-modify-write of the bitmask. ALSU Modbus (user decision): `SOFT_DRIVE_ENABLE` keeps its address and maps to `soft_drive0_enable` (a client writing 3 still enables loop 0), and `SOFT_DRIVE1_ENABLE` is added in a new `[rw_ext]` section of `mb_addr_map.toml`, which `modbusAddrMap.py` numbers after `[special]`, so registers 0–103 keep their addresses and the new one is 104. No EPICS `.bob` screens are in this repository. Because the allocator orders rw scalars by name, the new names move 63 rw addresses (67 in pip-ii); clients use names (D5).
   - **7d. `loop_ctrl` integration.** Two `loop_ctrl` instances (step 5) replace the per-loop setpoint, `pulse_gen` and drive-gate logic of the shared shell. The modulation tables go in at 0x20000–0x2ffff; registers `loopN_mod_len`, `loopN_amp_mod_enable`, `loopN_phs_mod_enable` and `loopN_pulse_res_shift` default to 0, so CW behavior is unchanged; per-loop `pulse_gen` at AW=32 (`loopN_pulse_start`/`_high_len` widen to 32 bits, as on LEMP). pip-ii moves onto the shared shell: `mod_pulse_gen` and `pulse_lut_ram` are removed and its `lut*`/`pulse_*` registers become `loopN_*` (`RENAMES`). Shell-level `test_pulse_modulation` in the base TB, `gen_mod_tables` (§2.5). With pip-ii on the SV shell no design uses the Verilog backend any more: remove `regs_vh()`, the `LLRF_SHELL_PORTS_<inst>` macros, the `.vh`/`reverse_json.py`/`merge_json.py` branch of `designs/rules.mk`, and pip-ii's `llrf_shell.v` and `static_regmap.json`. ⚠ R6
     Done as: the base shell instantiates two `loop_ctrl` (step 5) in place of the hand-written setpoint clamp, `dsp_core`, `pulse_gen` and drive gate; `regmap.py` adds per loop `loopN_pulse_res_shift`, `loopN_mod_len` (15 bits), `loopN_amp_mod_enable` and `loopN_phs_mod_enable` (boot value 0, so CW behavior is unchanged), widens `loopN_pulse_start`/`_high_len` to 32 bits (`WIDTH_CHANGES`), and declares the tables as writable windows (`Block(..., write=True)`: the generated register file outputs their `lb_clk` write strobes, access `rw` in the JSON) at the §1.1 addresses, `loopN_amp_mod` 0x20000/0x28000 and `loopN_phs_mod` 0x24000/0x2c000. The package exports `MAP_MOD_AW`. pip-ii uses the shared shell: its `llrf_shell.v`, `static_regmap.json` and `design.py` are gone, `lutN_len`, `pulse_res_shift`, `pulse_modulation_enable` and `pulseN_lut` map to the `loopN_*` names (`RENAMES`), and its buffers already had the packed addresses. With every design on the SV shell, `regs_vh()`, the `LLRF_SHELL_PORTS_*` macros, the `--sv` switch and the `.vh`/`reverse_json.py`/`merge_json.py` branch of `designs/rules.mk` are removed. `loop_ctrl` registers the setpoints into `dsp_core`, one dsp clock that the old shell did not have (it aligns the table data, P4). Verification: a lockstep simulation of main's uspas shell, with that one register added, against the 7d shell (modulation off, each register written and read at its own map's address, read data compared where the bus samples it) shows no difference, and catches a missing setpoint register and swapped status banks; the base TB's `test_pulse_modulation` writes both tables of a loop through the localbus, reads them back, sets the other loop to different values, triggers by software and checks `pulse_dval`, `pulse_idx` and both modulated setpoints of `loop_ctrl` on every dsp edge against `PulseModulator` (it catches swapped table strobes and a crossed `res_shift`); `gen_mod_tables()` (§2.5 item 4) makes its tables. R6 (CI Vivado of 32de037 against 7b): +36 BRAM tiles in every design (uspas 166 → 202, alsu 174.5 → 210.5, lemp 138 → 174, awa 166 → 202), about +420 LUT and +245 FF, DSP/IOB/BUFG unchanged, same DRC counts; timing met everywhere (worst: awa 0.238 ns on an existing high-fanout `cic_waves` net, `cic_sample_r` into the serializer, 95% routing; uspas on the DAC select into the zest ODDRs).
   - **7e. ALSU thin shell.** `designs/alsu/llrf_shell.sv`: the base blocks plus `phase_ramp` on loop 0 (EVR start) through `phs_offset` (D19), with its clock period from `F_DSP_HZ`. D21 renames `phase_ramp_*` → `loop0_phs_ramp_*` together with `mb_addr_map.toml` and `designs/alsu/scripts/phase_ramp.py`; the ALSU TB subclass with `test_phase_ramp` and the `PhaseRamp` model. The ramp registers become `Reg(..., inst=...)` for the `phase_ramp` instance, with their config type in `llrf_shell_pkg` (9a); `phase_ramp.v` stays as-is (D19), so the ALSU shell connects its flat ports from the struct members, and `test_cfg_structs` checks the registers against the type. ⚠ R5, R7
     **Deferred (2026-10-25, user decision).** Finding: the deployed ALSU (`alsu_fork` bb162b7) carries `phase_ramp.v` but instantiates it in no shell, and neither its register map nor its Modbus map has ramp registers; the original integration was removed in 85c2ddc (2023), so D19's "reproduce today's behavior" has nothing to reproduce. A newer, unmerged integration exists on `origin/phase-ramp` (935a3cd, 2026-08-09: per-loop ramp, `loopN_phase_ramp_enable`, a cocotb unit test, a `phase_ramp.v` that differs from `designs/alsu/phase_ramp.v`). ALSU stays on the base shell. The phase ramp is revisited together with that branch and the generic function-generator source (§1.2.1, R8); `designs/alsu/phase_ramp.v`, `phase_ramp_tb.v` and `scripts/phase_ramp.py` (which uses register names no build has) stay as they are until then.
8. **Bring LEMP pieces to main** (§3.1 step 1): generic ones into blocks, LEMP-only ones into `designs/lemp/`.
   Done as: `fiducial_int_gen.v`, `triggers.v` and `timing_core_local.v` copied unchanged from the LEMP branch (2e25cd9) into `designs/lemp/` (not instantiated until step 9); `fiducial_int_gen`'s cocotb test moved to `designs/lemp/tb/fiducial_int_gen/` and a new test for `triggers` added, both run by `make -C designs/lemp/tb` (CI job `lemp_unit_test`); `timing_core_local` lints with its bedrock dependencies and gets its test with the LEMP shell. Generic: `buf_delay` (32 bits, boot value 0) starts the signal buffer capture and delays the circle buffer trigger through a one-clock `pulse_gen` in `diag`, as on LEMP. Main's `cic_waves` (`cbuf_free_run`, stream gating, the `cbuf_post_delay` freeze fix) is kept unchanged and fed that trigger; LEMP's `buf_trig`/`wave_trig_sel` logic is not taken (it duplicates main's and its `~wave_trig_sel` test is true for almost every selection). The circle buffer trigger passes through `pulse_gen` even at `buf_delay` 0, two clocks later than before, so it stays aligned with the signal buffer capture. The 32-bit pulse fields and the LEMP register names were done in steps 7d and 7c. Verification: lockstep of main's uspas shell, with that `pulse_gen` on its circle buffer trigger, against step 8 (now also writing the modulation tables and registers, common to both maps): no difference; the base TB's `test_buf_delay` (every design) checks that both captures start 2, 3 and 39 clocks after `wave_trig` for `buf_delay` 0, 1 and 37, and fails when the circle buffer trigger ignores `buf_delay`.
9. **`designs/lemp/llrf_shell.sv`, `top/lemp/` and `soc/lemp/`** (`design_mid.vh`, `design.xdc`, fiber/GTP, `interlock/` moved into `designs/lemp/`), plus the LEMP TB subclass. Port the `// auto` trigger regs to array `Reg`s. Block-owned config structs: `llrf_shell_pkg` defines `inlk_cfg_t`, `arc_cfg_t`, `ntw_cfg_t` and LEMP's trigger config; `monitor_inlk`, `arc_inlk`, `ntw_analyzer` and `triggers` take `input <blk>_cfg_t cfg` (and the inlk tables as table ports); the generator puts each instance's registers into a field of that type (`cfg_dsp.arc`, `cfg_dsp.trig[4]`), and the shells connect `.cfg(cfg_dsp.arc)`. The struct type then is the contract, checked at compile time, so those modules drop their `// external` comments and `test_external_ports` drops them; it keeps checking only modules with flat ports (ALSU's `phase_ramp.v`, D19) and goes when none are left. ⚠ R1, R6
   Split after the LEMP survey (v11), one MR each, stacked:
   - **9a. Block config structs** (all designs): the `cfg_t` types above and array `Reg`s (for `cfg_dsp.trig[4]`); `// external` retired. No behavior change: lockstep against main, 0 mismatches.
     Done as: `llrf_shell_pkg` defines `inlk_cfg_t` (`reset_inlk`, `permit_mask`), `arc_cfg_t` (`reset_latch`, `reset_arc_dev`, `permit_mask`, `test_mask`, `test_stb`), `ntw_cfg_t` (`lo_amp`, `modulo`, `phase_step_h`, `phase_step_l`) and `INLK_AW`; `monitor_inlk`, `arc_inlk` and `ntw_analyzer` become `.sv` (sv2v-converted with the shell) and take `input <inst>_cfg_t cfg`, with the inlk tables still table ports; `diag` takes `inlk_cfg`/`arc_cfg`. `inlk_permit_mask` and `arc_permit_mask` join their instances (`inst=`); `ntw_amp_enable`/`ntw_phs_enable` stay shell registers (they gate the analyzer trigger in the shell; `ntw_analyzer`'s `ext_*_enable` inputs are unused). The generator puts each instance's registers into `cfg_<domain>.<inst>` at the place of its first register, assigned as a named pattern (`assign cfg_dsp.arc = '{test_mask: arc_test_mask, ...}`), so a member missing or unknown on either side fails in sv2v and Verilator (checked). Indexed registers (`Reg(..., inst='trig', index=k)`, named `trig_<k>_<port>`) make an array `trig_cfg_t [N-1:0] trig`; the LEMP trigger type and `triggers.sv` come with their user in 9c. Register names, the JSON, the init JSON and the init order are unchanged. `test_external_ports` is replaced by `test_cfg_structs` (names, widths and `// strobe` kinds of each instance's registers against `<inst>_cfg_t`, inlk table depth against `INLK_AW`; the TBs build with `-Wno-width`, so widths are checked here) and `test_inst_array`; with `phase_ramp` not wired (7e), no module with `// external` ports is left. `arc_inlk_tb` and `ntw_analyzer_tb` (iverilog, not in any Makefile) are `.sv` with the struct; `ntw_analyzer_tb`'s missing `settings.vams` is replaced by a `DSP_CLK_CYCLE` default, and it fails its check as on main (to be retired in step 13). Verification: `llrf_shell.json` and the init JSON byte-identical to main for all designs; lockstep of main's uspas netlist against 9a: 0 mismatches over about 3M edge checks in 4 seeds, and planted faults (swapped arc strobes, swapped arc masks, swapped ntw fields, inlk reset tied off) caught, also when rerun with the harness fixed in 9b; shell TBs, `soc/common/sim` and `top_sim` pass; CDC report unchanged (same 278 flagged crossings, by name).
   - **9b. Shared-block hooks for LEMP:** `rx_chain` `DC_CH_MASK` on the monitor path (L1) and exported DDS cos/sin; `WaveTrigSel.Fiducial` (L4); the trigger and permit inputs the LEMP shell needs. Off by default: lockstep against main, 0 mismatches.
     Done as (user chose to also move the two-loop section out of the base shell, so the LEMP shell instantiates it instead of copying it): `llrf_dsp/loops.sv` holds the two `loop_ctrl` instances, their error words to `lb_clk` and the modulation table readback; its registers are `cfg_dsp.loop[N_DRIVE]` of type `loop_cfg_t` (9a mechanism: `loopN_*` are indexed `Reg(inst='loop', index=n)`, names unchanged; indexed names may be `<inst><n>_` or `<inst>_<n>_`; struct members are signed where the register is, and `test_cfg_structs` checks signedness too). The shell supplies per loop `drive_permit`, `pulse_mode` and `phs_offset` (base: 0) and may use `pulse_dval`/`pulse_idx` (LEMP `phs_shift`, L5). `loop_ctrl` becomes `loop_ctrl.sv` and takes `input loop_cfg_t cfg` too (user decision), so the struct is its register contract; `PULSE_AW`, `PULSE_RW` and `MOD_AW` move from module parameters into `llrf_shell_pkg`, where `loop_cfg_t` takes its widths from them (`test_cfg_structs` evaluates those widths); its unit test runs through `test_loop_ctrl.sv`, which keeps the flat port names, so `test_loop_ctrl.py` is unchanged (33 tests). `rx_chain` takes `DC_CH_MASK` (default 0): those channels' monitor outputs `mon_i`/`mon_q` (to `diag`) are `adc << 2` and 0, unregistered as on LEMP, while `sig_i`/`sig_q` (to the loops) stay the DDC; it exports the RX LO (`lo_cos`, `lo_sin`) for LEMP's interlock. `WaveTrigSel.Fiducial = 6` and `WAVE_TRIG_FIDUCIAL` (the base shell's default case); `test_wave_trig_encoding` checks the Python enum against the package. New block test `llrf_dsp/tests/rx_chain` (DC channels 6 and 7: monitor I = ADC << 2, Q = 0, loop outputs still DDC, others unchanged; fails with the ADC in the Q slot). Verification: JSON and init JSON byte-identical to main for all designs; lockstep of main's uspas netlist against 9b: 0 mismatches over about 3M edge checks in 4 seeds, and six planted faults in the loop wiring caught (crossed configs, permits and pulse modes, a wrong field channel, a crossed modulation gate, swapped error words); shell TBs, block tests, `soc/common/sim` and `top_sim` pass; CDC unchanged apart from the loop error crossings' hierarchy. The lockstep stimulus was fixed on the way: `trigger_delay`/`buf_delay` were random 24/32-bit values, so `wave_trig` almost never fired and pulses, modulation and triggered captures were barely exercised in the 7a–9a lockstep runs, and the drive enables and pulse modes were pinned equal between loops; the harness now sweeps small delays, short pulses and per-loop enables and modes. Also: `CFG_ALSU_DSP_FREQ_MHZ` corrected from 114.58 to 114.67 (user), and the Chassis I/O table moved to `designs/README.md`.
   - **9c. LEMP shell:** `designs/lemp/llrf_shell.sv` and `design.py`: fiducial selection, four `triggers`, `phs_shift` from `pulse_idx` (L5), the `dac_permit` latch and fiducial re-arm, SSSB, `timing_core_local`, the LEMP status words (D24); the LEMP TB subclass (`test_dc`, fiducial, triggers, `phs_shift`, permit) and a `timing_core_local` test. LEMP-branch bugs fixed rather than ported: undriven `dds_reset_out` and `evr_sync_status`, the dead `trig_rsts_p` counter (L3), unused `trigger_delay`/`evcode`/`fiducial_ext`, `always @(dac_clk)`. ⚠ R1: lockstep against the LEMP-branch `llrf_shell.v`.
     Plan (2026-10-27, open questions for the LEMP reviewers in the 9c MR):
     - **Check A (generic part):** lockstep of the LEMP shell against the base shell (`cfg_structs`, LEMP register map) with the LEMP features held off (`fiducial_sel` 0, triggers disabled, phase shift 0, no interlock latch); the reference gets only `DC_CH_MASK = 8'b1100_0000`. All outputs and reads compared.
     - **Check B (R1, LEMP behavior):** lockstep against the LEMP-branch `llrf_shell.v` (2e25cd9), comparing on every edge `pmod_trigs[3:0]`, `sssb_rf_switch_out`, `sssb_rst_out`, `evr_events[3:0]`, each loop's drive gate (`drive_on`, probed in both shells) and the LEMP-only status words (`acc_cycles`, `stb_cycles`, `evr_frequency_event1..4`, `sssb_*`, `dsp_clk_frequency`). Stimulus: an EVR stream with event codes 151, 152, 1 and 10, `intlk_latch_in` pulses, LEMP registers in realistic ranges. The intended differences (L1–L5, B1–B5) are modeled in the reference; planted faults show the check can fail. Generic outputs are check A's.
     - **Fixed rather than ported, besides L1–L5:** B1 `dds_reset_out` undriven; B2 `evr_sync_status` undriven (dropped); B3 unused `trigger_delay`, `evcode`, `fiducial_ext`, `intlk_trig_in` (dropped); B4 `stb_cycles` 28 bits (JSON said 32); B5 DAC select `always_comb` (7a). LEMP register names are kept (`trig_N_width`/`trig_N_delay` as `trig_cfg_t` array `cfg_dsp.trig[4]`, `trig_enables`, `trig_acc_delay`, `trig_stb_delay`, `event_sel`, `fiducial_sel`, `sssb_rf_switch`, `sssb_rst`, `loopN_phs_shift`, `loopN_phs_shift_delay`); addresses from the allocator (D24).
     - **Open questions (answered by the LEMP review, D27–D29):** (1) trigger selection: on the LEMP branch `fiducial_sel` = 1 takes the fiducial from `fiducial_int_gen` and its `global_delay` also delays `wave_trig` for every selection, while `fiducial_sel` = 0 makes the fiducial `wave_trig` itself, so `wave_trig_sel` = 7 then feeds `wave_trig` back to itself: it never fires, or, if a trigger is in flight when the selection changes, repeats every 4 dsp clocks until the selection changes (seen in check B, identical in both shells); proposal: keep `fiducial_sel` as is, `Fiducial` = 6 for LEMP's 7; what `EVR` = 3 selects on the LEMP shell (raw event 1, or the default), and which combinations are used in operation. (2) `loopN_phs_shift_delay` units with `pulse_res_shift` > 0: proposal clocks, compared with `pulse_idx << res_shift`. (3) `dds_reset_out`: 0 as deployed, or `dsp_reset` (proposal). (4) Dropping `trigger_delay`, `evcode`, `trig_rsts_p`, `evr_sync_status`: used by LEMP software? (5) `ext_trigger` is dead on the LEMP branch (SoC PMOD routing commented out); the port stays, the pin is 9e's. (6) `triggers` (kept as on the LEMP branch): with `trig_N_width` = 0 (boot value) a trigger stays high once fired, until disabled; its counter runs whenever enabled, so enabling fires it once without a fiducial, and a fiducial resets the counter but not the output. (7) `timing_core_local` and `fiducial_int_gen` clock `freq_gcount` with the event strobes (gated clocks, the LEMP-branch PDRC-153 warnings; 22 more flagged CDC crossings than uspas): `dsp_clk` with the strobe as `g_in` counts the same without them; fix now or in 9e?
     Done as: `designs/lemp/llrf_shell.sv` (the base blocks, `rx_chain` with `DC_CH_MASK = 8'b1100_0000`, plus fiducial selection with `global_delay`, four `triggers` on `cfg_dsp.trig[4]`, `phs_offset` from `pulse_dval`/`pulse_idx << res_shift`, the DAC permit latch, SSSB, `timing_core_local`; `FIDUCIAL_WINDOW` parameter, 23800 by default); `triggers.sv` with `trig_cfg_t`; `designs/lemp/design.py` with the LEMP registers (LEMP names), status words placed at 0x16–0x1e (`status(rm)` hook and `place_status()` in `regmap.py`), `trigger_delay`/`evcode`/`evr_oc_delay` and the EVR hb/pps/oc words dropped, `loopN_phs_shift` 18-bit signed, the LEMP slow-buffer aliases, and `COMPAT_*` lists so `test_regmap_compat` checks LEMP (no longer xfail); the generator skips empty register domains. The LEMP TB subclass adds `test_dc`, `test_sssb`, `test_dac_permit`, `test_phs_shift`, `test_pmod_triggers` (per-clock model of `triggers`) and `test_fiducial` (EVR messages); planted faults each fail their test. `designs/lemp/tb/timing_core_local` tests the event routing. `top/common/marble_zest_mid.vh` includes `design_shell_ports.vh` in the shell instance (empty by default; `top/lemp/` ties the LEMP inputs inactive until 9e). Check A: 0 mismatches over about 11M edge checks in 4 seeds, 3 planted faults caught; check B: 0 mismatches over about 1.6M edge checks in 4 seeds (125–135 fiducials, 27–63 pulses per PMOD trigger per seed), 5 planted faults caught. The lockstep harness now spaces its register writes: the `lb_clk` → `dsp_clk` crossing takes one write every few clocks, so the back-to-back writes of the harness used since 7a were dropped in both shells alike (no hidden difference, weaker stimulus). CDC of the LEMP shell: 300 flagged crossings, the 22 beyond uspas from the event-clocked rate counters (question 7). Vivado (lemp) and `lemp_run` from CI; R6 with 9e. After the LEMP review (D27–D29): one master trigger (`fiducial_sel` removed, `fiducial_int_gen` inside `timing_core_local`, EVR trigger with registered mode delay, `trigger_delay` for every source, PMOD triggers and DAC permit on `wave_trig`), `pulse_clk` for the phase shift, rate counters on `dsp_clk`. Rechecked: check A 0 mismatches over about 11.2M edge checks, 3 planted faults caught; check B against the LEMP branch with EVR mapped to its `fiducial_sel` 1 + EVR mode and the other sources to `fiducial_sel` 0, the reference patched to restart the PMOD triggers and re-arm the permit on `wave_trig`: 0 mismatches over about 2.15M edge checks (80–120 EVR triggers per seed), 6 planted faults caught; LEMP TB 16/16. LEMP's `triggers` fix (61ee4f4): one-shot PMOD triggers (enabling fires nothing, a `wave_trig` during a pulse ends it and starts a new one, width 0 gives no pulse), and the trigger registers boot at 0. Check B rerun with the reference's `triggers` patched the same way: 0 mismatches over about 2.15M edge checks (26–140 pulses per PMOD trigger per seed), 7 planted faults caught, including a restart that keeps the output high.
   - **9d. Interlock:** `interlock/` to `designs/lemp/interlock/` as-is (D23), its testbenches and a CI interlock and CDC job.
     Done as: `designs/lemp/interlock/` from the LEMP branch (2e25cd9), newad on segment 2, `interlock_wrapper.json` byte-identical. The stale `ddc.v`/`noniq_ddc.v` copies are dropped for `llrf_dsp/`'s (which the LEMP hardware build already used; the copies, with the old Q sign and one clock less, ran only in simulation), and `triggers.v` with the TB's PMOD trigger glue. The CDC rule reads a full netlist (`interlock_wrapper_cdc_expand.v`; the LEMP-branch rule read the expand, which lacks `jit_rad_gateway`, and failed), and D30 fixes its two BAD crossings: BAD 0, 143 planned crossings. Build fixes: main's paths, `DESIGN = lemp`, `jit_rad_gateway` excluded again (main has no `LOCALBUS_DIR`), `cordicg_b22.v` generated before the dependency scan. CI jobs `lemp_interlock_test` (`interlock_wrapper_tb`, self-checking) and `lemp_interlock_cdc_test`. `interlock_mon_tb.v` is kept but not built (waveform-only, does not compile against `interlock_mon`, as on the LEMP branch). Checks: the TB passes with every printed value identical to the LEMP branch; the synthesis netlist (all modules, no `SIMULATE`) equals the LEMP branch's hardware build module for module except the two synchronizers; every module the expand leaves out is in the LEMP `llrf_shell_expand.v`. LEMP software for the interlock (`uspas_llrf/interlocks/interlocks.py` on the LEMP branch) is not moved here.
   - **9e. LEMP top and SoC:** `top/lemp/` (`design_mid.vh` owning PMOD1/PMOD2 and the HDMI LVDS outputs, the `lb_rdata` segment 2 extension, `design.xdc`), `soc/lemp/` (LMK and AMC7823 init from `init_zest_LEMP.c`), `top_sim`. ⚠ R6: `report_io`, utilization and timing against the LEMP-branch `top/marble_zest` build.
     Done as: `top/lemp/` on the `top/common/` base: `design_mid.vh` (`interlock_wrapper` on segment 2, `lb_prefill` tied to 0 as it was unconnected on the LEMP branch; the PMOD1/PMOD2/ZEST_PMOD1/HDMI logic and OBUFDS of the LEMP-branch `marble_zest_top.v`, the OBUFDS under `` `ifndef SIMULATE ``; they drive the base's HDMI `inout` ports, so those stay as they are and the pins are fixed LVDS outputs, with the same buffers as on the LEMP branch), `design_shell_ports.vh` and a new hook `design_shell_wires.vh` (declarations before the shell instance, which comes before `design_mid.vh`), `design.xdc` (PMOD pulls), and Makefile defines. The base gets `DESIGN_OWNS_ZEST_PMOD1/2` and `DESIGN_LB_SEG2` (segment 2 in the `lb_rdata` mux); other designs are unchanged. Dropped: the PMOD1[0] test fiducial (the shell has no fiducial input, B3), `TEST_EVG`, the QSFP2 pins and the second `clk_out1_int` false path with the fiber link (D25). `soc/lemp/init_zest.c` takes the LEMP branch's LMK01801 (CLKout13 LVDS at 357/14 = 25.5 MHz) and AMC7823 (precision current source on, PTS; the comments on the power-down register in every design's `init_zest.c` are corrected per the datasheet, values unchanged) settings. R6 with local Vivado 2022.1 against the LEMP branch's `top/marble_zest` (2e25cd9, `FSET=LEMP`): `report_io` identical on all 676 pins except the declared direction of the eight HDMI pins (BIDIR for OUTPUT: the ports stay `inout`; the same 19 OBUFDS and no tristate buffers in both builds); localbus segments 1 (`marble_bsp`, 11 registers) and 2 (`interlock_wrapper`, 35) identical in the config ROM JSON; DSP 34, IOB 144, BUFG 7, MMCM 2 identical; LUT 25910 → 26204, FF 29990 → 31030, BRAM 136.5 → 174.5 (main's shell: before 9e main's `top/lemp` had 23974 LUT, 27989 FF, 174 BRAM, so 9e adds 2230 LUT, 3041 FF, 2 DSP, 0.5 BRAM); timing met (WNS 0.375 → 0.285 ns, from the final build with the HDMI ports `inout`); the same two critical warnings (DRIVE on LVDS_25 HDMI pins from the pin map). SoC `top_sim` passes for lemp and uspas. LEMP review answers: the fiber modulator trigger (HDMI D1, `~pmod_trigs[0] & mod_permit_out`, held low while `mod_permit` is off; the receiver is level-triggered) is kept as is; it is not used in production yet, so checking it, including whether a latched interlock should also hold it low, is step 16. CLKout13 (25.5 MHz) is mixed with 2856 MHz to make the 2830.5 MHz LO for downconversion. The AMC7823 precision current source drives an external thermistor for the chassis temperature.
10. **Hardware check of `main`'s `top/lemp` bitstream** on the LEMP chassis at SLAC (D31, 2026-11-11; replaces "merge main into the LEMP branch"). ⚠ R1, R4
    The LEMP reviewers load the `top/lemp` bitstream built on `main` (CI job `llrf_synthesis: [lemp]`, artifact `top/lemp/*.bit`, or `make -C top/lemp system_config MARBLE_SERIAL=<n>`) on the LEMP hardware. That test covers what the lockstep simulation (R1) doesn't: the pins and constraints, the EVR/GTP link, the interlock and the HDMI/PMOD outputs on the rear I/O board. CI's `lemp_run` already boots it on the test Marble.
    Tools, on branch `lemp_hw_check` (one MR into `main`): the LEMP-branch notebook `doc/demos/test_lemp_extended.ipynb`, updated for `main` (the `WaveTrigSel` enum: EVR is 3, `fiducial_sel` is gone; `llrf.dsp_clk_ns`; `uspas_llrf/settings.json` `dsp_config` with `CIC_SHIFT_BASE`); in `LLRFApp`, the one-call `iq_buf` readout (`read_iq_buf()`, `get_iq_wfms_df(single_buffer=True)`, D1) and `wfm_len` read from the ROM regmap (`2**SIG_BUF_AW`, 1024 on LEMP); and, ported from the LEMP branch, `uspas_llrf/rx_gain.py` (RX gain chain), `uspas_llrf/wave_collect.py` (waveform capture CLI) and the plotting and sine-fit helpers in `uspas_llrf/utils.py`. No RTL, regmap or build changes.
    Checks (MR !106 checklist): boot and regmap (`wfm_len` 1024, `iq_buf` present); raw ADC buffers and I/Q waveforms (the per-channel and `iq_buf` readouts agree); RX gain, measured against theory (`rx_gain.py`); CW/internal trigger acquisition; EVR trigger (`wave_trig_sel` = 3, `event_sel`) and the EVR fiber link (GTX); interlock (`interlock_wrapper`, segment 2): klystron reverse, beam voltage, beam current and modulator status trip (the other sources are not functional on the chassis and are bypassed); the modulator and SSSB triggers on the rear I/O board; DAC outputs and loop operation; `wave_collect.py` captures. Not covered: the fiber modulator trigger and the scope and spare triggers (step 16).
    Done (2026-11-12) by the LEMP reviewers on the SLAC chassis, with `top/lemp/marble_zest_top_lemp.4efd8574.bit` (CI pipeline 19638 on `lemp_hw_check` at 4efd857; RTL, firmware and build files identical to `main` at f8de6be). `test_lemp_extended.ipynb` was rerun end to end on the chassis; results in MR !106.
    Follow-up: LEMP builds from `main`'s `top/lemp`, and the LEMP branch's shell copy is retired (§3.1 step 5). The plotting helpers stay in `uspas_llrf/utils.py` (§3.1 step 4).
11. **Model/docs cleanup:**
    - READMEs and `doc/developer_guide.md` §2/§5/§6: build entry is now `make -C top/<design>`; describe shared blocks plus per-design shells, tops and SoCs
    - remove the `top/marble_zest` and `soc/marble_zest` forwarders
    - retire `alsu_fork`
    - record §1.2.1 (generic loop modulator) as a follow-up item
    Done as: the README, `doc/README.md` and `doc/developer_guide.md` already describe `make -C top/<design>` and the shared blocks with per-design shells, tops and SoCs (updated with steps 2–9). Removed the `top/marble_zest/Makefile` and `soc/marble_zest/{sim,synth,top_sim}/Makefile` forwarders; the demo notebooks program the board through `top/<design>/`. `designs/README.md`'s chassis I/O table shows main's LEMP pins (`top/lemp`). `alsu_fork` (bb162b7) is fully merged into `main` (step 3); the branch is deleted and tag `alsu_fork_deployed` marks bb162b7, the deployed ALSU version. §1.2.1 stays recorded as future work (its heading, R8, and step 13 for the sinusoidal modulation source).

After step 11 (requested 2026-10-20, 2026-11-03 and 2026-11-10, not yet scheduled):

12. **Base shell into `llrf_dsp/`.** Move `designs/uspas/llrf_shell.sv` to `llrf_dsp/llrf_shell.sv`, next to the blocks it assembles, and make it the default `SHELL_SRC` in `designs/rules.mk`; the designs that use it (uspas, awa, pip-ii) drop their `SHELL_SRC` line, and the custom shells (`designs/alsu/`, `designs/lemp/`) keep theirs. Update §2.1, the READMEs and the paths in `uspas_llrf/tests/test_regmap.py`. No RTL change: `llrf_shell_expand.v` and `llrf_shell.json` identical for every design.
    Done as: `git mv designs/uspas/llrf_shell.sv llrf_dsp/llrf_shell.sv`; `designs/rules.mk` defaults `SHELL_SRC` to `$(APP_DSP_DIR)/llrf_shell.sv`, so the uspas, alsu, awa and pip-ii Makefiles drop their `SHELL_SRC` line (alsu still uses the base shell: its thin shell is deferred, 7e) and lemp keeps `SHELL_SRC = llrf_shell.sv`. CI: `designs/uspas/llrf_shell.sv` leaves the `designs_shared` path group; `llrf_dsp_rtl` already covers the new path. `test_regmap.py` reads only `llrf_shell_pkg.sv`, so it needed no change. README, `designs/*/README.md`, developer guide and §2.1 updated. Also in step 12: `marble_bsp/Makefile` and `build.mk` list the sources explicitly, as `designs/rules.mk` does, instead of finding them with `-y` library searches and an `iverilog -M` dependency scan (the `_dep/*.d` files): `BADGER_V` (the packet engine, its clients and what they instantiate, including `tests/spi_gate.v`), `GEN_V` (`rtefi_blob.v` and `construct_tx_table.v`, generated by badger's `rules.mk`), `BOARD_V` (EVR GT wrapper, MMC mailbox and its memory), `DSP_V` (shared with the shell: left out of `marble_bsp_expand.v`, which replaces the old `EXCLUDE` filter, but compiled by the testbench) and `SIM_V` (`spi_engine.v`); only `-I` directories stay in `VFLAGS_DEP`. A module missing from the lists now fails the testbench at elaboration (checked by dropping `dpram.v`). Verified: `marble_bsp.json` byte-identical; `marble_bsp_expand.v` has the same 33 modules with identical bodies (alphabetical by group instead of the scan's reverse order); `marble_bsp_tb` PASS as before; `make -C top/uspas marble_zest_top.d` builds through it. Also in step 12, `marble_bsp` drops newad: `regmap.py --bsp` declares its registers like the shell's (two rw registers in a 4-word mirror, the status bank at 0x2000, the mailbox and `bsp_info_buf` windows) and writes `marble_bsp_regs.v` (plain Verilog, no sv2v) and `marble_bsp.json` into `marble_bsp/_gen`, with the testbench's `regmap_marble_bsp.vh`; `static_marble_bsp.json` and the `_autogen` files go. `marble_bsp.json` is byte-identical. One intended difference: reads of 0x0004–0x0FFF no longer alias the mirror (`18'\h00???`) and return `0xfaceface`, as the shell decodes exactly (7a). Lockstep of the newad build against the new one (4000 random localbus ops over the whole space, reads held as `lb_read_task` holds them, every output compared each clock) differs only there. Verified: `llrf_shell_expand.v`, `llrf_shell.json` and the init JSON are byte-identical to before the move for all five designs; `make lint` clean; `test_regmap.py` 30 passed.
13. **`ntw_analyzer` → `dds`, sinusoidal modulation in `loop_ctrl`** (D32, D34; step 15 folded in, 2026-11-14). `ntw_analyzer.sv` is a `ph_acc_general` plus `cordicg_b22`, which is what `dds.v` is; instantiate `dds #(.DWH(32))` instead and retire `ntw_analyzer.sv` and `ntw_analyzer_tb.sv` (and `llrf_dsp/scripts/ntw_analyzer.py` if the model's DDS settings calculation covers it). The registers keep their 32 + 12-bit phase step (`dds` with `DWH` 32, D32) and are renamed `ntw_dds_*` (`ntw_lo_amp`, `ntw_modulo`, `ntw_phase_step_h`, `ntw_phase_step_l`): a leep rename (`RENAMES`), with the model (its DDS gets a `dwh` parameter), app, EPICS screens and settings updated in the same MR (as R5). Add a cocotb test of the sinusoid: frequency from the phase step and modulo, amplitude, phase reset on the trigger, against a Python model. Today the ntw outputs only reach status words (`amp_setpoint_ntw`, `phs_setpoint_ntw`, `ntw_cos_debug`, `ntw_phase_debug`); the setpoint path is bypassed in the shell.
    Done as: both shells (`llrf_dsp/llrf_shell.sv`, `designs/lemp/llrf_shell.sv`) instantiate `dds #(.DWLO(18), .DWH(32)) ntw_dds` with `phase_shift` 0, reset by the same trigger (`cbuf_sync` while `ntw_amp_enable` or `ntw_phs_enable`); the two `+ loop0` setpoint adds move into the shell. `dds.v` gains a `phase_out` port (the phase into the CORDIC) for `ntw_phase_debug`; `rx_chain` and `tx_chain` leave it open. `llrf_shell_pkg`'s `ntw_cfg_t` becomes `ntw_dds_cfg_t` (`amplitude`, `modulo`, `phase_step_h`, `phase_step_l`). Registers: `ntw_lo_amp`, `ntw_modulo`, `ntw_phase_step_h` and `ntw_phase_step_l` are renamed `ntw_dds_amplitude`, `ntw_dds_modulo`, `ntw_dds_phase_step_h` and `ntw_dds_phase_step_l` (`RENAMES`); they keep their addresses, widths and access, and no other register moves (all five designs); the init JSON is unchanged (the model sets no ntw register). No app, EPICS or settings file in the repo used them. `ntw_analyzer.sv`, `ntw_analyzer_tb.sv` and `llrf_dsp/scripts/ntw_analyzer.py` are retired: the model's `DDS` takes `dwh`/`dwl` (defaults 20/12, unchanged for rx/tx), `DDS.calc_dds_config` covers an exact num/den and the new `dds_config_for_freq` any frequency (binary 44-bit step, `modulo` 0). New cocotb suite `llrf_dsp/tests/ntw_dds` (`dds` at `DWH` 32): the phase bit-exact every clock against a model of `ph_acc_general`, for 7/33, 1/4093 and 150 kHz + 0.01 Hz (binary); the CORDIC output within 0.1% of the amplitude at 21 clocks' latency; the restart on the reset input wherever it falls. Dropping the low-part carry in `ph_acc_general` fails two of its three tests. Lockstep of the uspas netlist before this step (`ntw_analyzer`) against this one, with the step-9a harness (each shell at its own map's addresses, the renamed registers aliased): 0 mismatches over about 3.05M edge checks and 36.6k read-data checks in 4 seeds, the four ntw status words read every 100 operations; planted faults (`modulo` and `phase_step_l` swapped, the ntw trigger tied off) caught.
    Then (second commit, D34) the dds moves into `loop_ctrl`, one per loop, as a CW modulation source: `loop_cfg_t` gains `amp_sin_enable`, `phs_sin_enable`, `sin_amplitude`, `sin_modulo`, `sin_phase_step_h`, `sin_phase_step_l` (registers `loopN_*`, init 0); `amp_sp = sat(amp_setpoint + table + sin)` (the sum two bits wider for the three terms), then the open-loop clamp; `phs_sp = phs_setpoint + table + sin + phs_offset` (wraps); the dds resets only on `dsp_reset` (free-running, D34). The shell's ntw instance, `ntw_amp_enable`/`ntw_phs_enable` and the `ntw_dds_*` registers go (`RENAMES`: the old ntw names to both loops' `sin_*`). `loops` exports the modulated setpoints; status words `loopN_amp_setpoint_mod`/`loopN_phs_setpoint_mod` take the ntw words' slots (0x22, 0x23, 0x25, 0x26; the ntw words in `REMOVALS`), so no status word moves. The new loop registers shift the rw allocation by name: 48 rw registers move (65 on LEMP), which name-based software does not see. `PulseModulator.step(trigger, sin)` adds the sinusoid (the dds output is an input; `llrf_dsp/tests/sin_dds`, renamed from `ntw_dds`, checks the dds). `llrf_dsp/tests/loop_ctrl` adds `test_sin_modulation` (each enable, with and without a pulse, on top of the tables), `test_sin_saturation` (three-term saturation, open and closed loop) and `test_sin_free_running` (triggers and pulses do not disturb its phase): 44 tests pass, and the phase sum wired to `amp_sin_enable` fails 4 of 8 `test_sin_modulation` cases. The shell-level `test_pulse_modulation` runs both loops' sinusoids (7/33 on this loop, amplitude and phase; 2/11 on the other, amplitude only) against the model. The status words are not read in the shell TB, whose wrapper ties `lb_prefill` low.
    Also (2026-11-16): the DSP model's CORDIC constants match the instances (`cordicg_b22` with `nstg` 20 everywhere; the model had the generated module's default, 21): `CORDIC_NSTG` 20, `CORDIC_LATENCY` 21 clocks (input to output, as `sin_dds` measures), `CORDIC_GAIN` over the 19 rotations used (a 2⁻³⁹ change); `LLRFShell`'s TX phase pre-compensation, which used `CORDIC_NSTG` as the TX CORDIC's delay, uses `CORDIC_LATENCY` (the same 21, init JSON of all designs byte-identical); the `dds` test waits 1 + `CORDIC_LATENCY` after reset; `dsp_core.v`'s latency comments say 21.
13b. **Per-buffer phase of each loop's sinusoid** (requested 2026-11-14, D34; after step 13). A validation aid for the Bode measurement: with the excitation's phase at each captured buffer, T = field / setpoint can be measured directly and compared with L / (1 + L) from the controller model. `slow_bridge_shell` already snapshots the EVR timestamp at `buf_sync` (start of the circle buffer), double-buffered so the snapshot stays with its buffer whatever the trigger does afterwards (a plain status word would not, in the always mode); each loop's dds `phase_out` (19 bits) is snapshotted the same way and shifted out with the buffer's slow data (2 words per loop; AW 7 has room). `cic_waves` and `slow_bridge_shell` gain the phase inputs (`loop_ctrl` and `loops` export the dds phase); `SlowData` decodes `loopN_sin_phase`; the slow-data words after the EVR timestamp move, in every design (`uspas_llrf/model/slow_bridge.py`, its tests and LLRFApp follow). The excitation phase at the buffer's first sample is the snapshot plus the CIC recorder's group delay, a constant to derive and test. Tests: the snapshot against the dds phase at `buf_sync` (shell TB, the slow data read through the localbus), the double buffering across several buffers, and the decode.
    Done as: `slow_bridge_shell` gains `N_AUX` 16-bit words (`aux_data`), snapshot at `buf_sync` into the same two banks as the EVR timestamp; a word counter from `slow_snap` feeds them into the shift chain after the 8 cycle-counter words, so the 33 existing words (0x11–0x31 of `dsp_slow_data`) are unchanged by construction, and the 4 new words follow at 0x32–0x35 (before: zeros or don't-care, read by no software). `cic_waves` passes them (`N_SLOW_AUX`, `slow_aux`); `loop_ctrl` exports its dds phase (`sin_phase`), `loops` and the shells carry both loops' phases to `diag`, which packs per loop `{13'b0, phase[18:16]}`, `phase[15:0]`, loop 0 first. `decode_slow_data` reads them (`SlowData.sin_phase`, `sin_phase_deg`; `slow_data_n_words` 37 for 8 ADCs and 2 loops). No register map change (`llrf_shell.json` as before; no alias added). Finding: the snapshot, like the EVR timestamp's, is the value at the `buf_sync` that **ends** the buffer handed over (the transfer follows it by one clock), not the one that started it; the tests and comments say so. Tests: `llrf_dsp/tests/cic_waves` `test_cic_waves_slow_aux` (a clock counter on `slow_aux`: after each of three transfers the words equal the counter at the sync ending that buffer; the words before them unchanged; crossing the banks fails it); shell `test_sin_phase_snapshot` (uspas, alsu: the decoded phases of both loops, at 7/33 and 1/4093, equal their dds phases at that sync; the loop order reversed in `diag` fails it). The offset from that sync to the buffer's samples (CIC pipeline and group delay) is for step 13c.
13c. **Bode measurement in software** (requested 2026-11-14, D35). The firmware is in place after step 13 (`doc/README.md`, "Loop transfer function (Bode plot)", has the timing and the method). In `uspas_llrf`: a periodic chirp kind in `gen_mod_tables` that picks `res` and `mod_len` from the capture settings (`cic_base_period`, `wave_samp_per`, channels kept: 1, 2, 4 or 8, so the buffer holds whole samples) and checks that the table covers the buffer; helpers that compute P = field / drive, L = C·P (the PI controller, from `Kp`/`Ki`), T = L / (1 + L), S = 1 / (1 + L) and the margins from one capture (chirp) or a series (sinusoid frequencies from `dds_config_for_freq`); and an `LLRFApp` method running either. For the sinusoid, the excitation phase at each buffer sample from `SlowData.sin_phase` (step 13b: the phase at the sync that ends the buffer) and the exactly known frequency, with the offset from that sync to the samples (CIC pipeline and group delay) derived and checked in simulation. Check in simulation that a pulse of `mod_len` × 2^`res` clocks ends before the next buffer sync in the always mode, so the table restarts with every buffer (`pulse_gen` ignores a trigger while counting), and the fixed offset from the buffer sync to the first table entry. `doc/demos/test_loops.ipynb` gains a Bode section, rerun on hardware. (Its `dac_drive_sel` fix is on `main` already, 6ad073b: `I0I1`, as USPAS boots with `I0Q0`, loop 0 on both DACs, so loop 1 never closed before; rerun on Marble 42 with both loops closed.)
14. **Source lists instead of `*_expand.v`; top-level checks** (D33, requested 2026-11-14). Today each block (`marble_bsp`, the SoC, `llrf_shell`) is preprocessed into one `*_expand.v` and Vivado reads the three files and `marble_zest_top.v`. The bedrock modules used by all three (`dpram`, `flag_xdomain`, `data_xdomain`, `reg_tech_cdc`, `freq_count`, ...) are kept out of the SoC and BSP files (`EXCLUDE` in `soc/common/synth/Makefile`, `DSP_V` in `marble_bsp`) and come only from `llrf_shell_expand.v`, so neither of those files synthesizes without the shell. SystemVerilog packages do not change this (modules share one namespace whatever the packages); a dependency structure does. In three MRs:
    - **14a, source lists.** Each block's make exports its source list (`llrf_shell`: `SV_SRC` + `LIB_SRC`; `marble_bsp`: `BSP_SRC`; SoC: `SRC_V` from `soc/common/common.mk`) and names the shared groups it uses; the bedrock modules shared by the blocks become one group, merged without duplicates at the top, so `EXCLUDE` and `DSP_V` go. Vivado reads the merged list (SystemVerilog directly) through the `.d` file `marble_zest_top.tcl` already reads. `*_expand.v` stays only where a tool needs one plain-Verilog file: the Yosys CDC check (sv2v) and iverilog testbenches. Audit the macros that become global in the Vivado fileset (`SYNTH_OPT`, `DSP_FREQ_MHZ`; the RTL uses only `SIMULATE`, `DSP_CLK_CYCLE` and `MEMORY_PACK_FAST`) and the include directories (only the `top/` hooks include across blocks). Check: every design's bitstream builds, with the same utilization and timing as before (the netlist may differ in names only), and the hardware runs pass. Done as (2026-11-25, branch `vivado_lists`, stacked on `sv_style`): the source lists came with 14b; here Vivado reads them. `marble_zest_top.d` is the merged `marble_zest_top.f` (its `+incdir+` lines included) plus `system_top.xdc` and `system32.dat`; `marble_zest_top.tcl` takes the `+incdir+` lines as the include directories, in order (the design directory, `top/common`, then the blocks'), and `add_files` reads the `.sv` files as SystemVerilog. `marble_bsp_expand.v`, `system_expand.v` and LEMP's `interlock_wrapper_expand.v` go with their exclusion lists (`DSP_V` joins `BSP_SRC`; `EXCLUDE` in the SoC and interlock makefiles), and so does `IP_EXPAND`; `llrf_shell_expand.v` and `interlock_wrapper_cdc_expand.v` stay for the CDC checks and the shell testbenches. Macro audit over the 156 files the five designs' lists bring in (with their includes): the macros that become global (`GIT_32BIT_ID`, `REVC_1W`, the `DESIGN_*`, `BLOCK_RAM_SIZE`, previously seen only by the top or the SoC) are tested only in `marble_zest_top.v` and `marble_zest_mid.vh`; `BLOCK_RAM_SIZE` is the SoC's own value (ALSU 65536); `SAT` is defined in five files, identically, as it already was within the shell's expansion; no included name resolves to different files in two include directories. Vivado reading the SystemVerilog found two problems in `sv_style` (!120), fixed there: under `default_nettype none` Vivado rejects untyped ports, `input logic` and typedef'd input arrays (all ports now `input wire`/`output logic`), and the BSP's plain-Verilog register file had picked up `always_ff`/`logic`. uspas built locally from the lists: registers, BRAM, DSPs and F7/F8 muxes identical to `main`'s CI build (b2fc068), LUTs 25281 against 25273, WNS 0.396 ns against 0.379, WHS 0.032 against 0.015, no critical warnings.
    - **14b, top-level checks** (the role of a block design's validation for the hand-written top). A CI job lints `marble_zest_top` with all source lists (`verilator --lint-only`: widths, missing ports, multiple drivers). A script checks the merged JSON's base addresses against the localbus decode in `top/common/marble_zest_mid.vh` (`merge_json.py` checks names only). `make topsim` (Verilator, `marble_zest_frame.v` and an Ethernet model) works again: today its dependency scan fails because it does not define `DSP_FREQ_MHZ`, its `-y` searches do not find the SV shell, and it names the retired `_autogen` include paths; it reads the same source lists as Vivado, and a headless CI test (no Ethernet tap in CI) boots the SoC, checks `system_bist_pass` and reads registers of each block. Its `cdc_snitch` option covers crossings between blocks.
    Done as (2026-11-17, on branch `trig_ge`, MR !117, after the `>=` fix):
      - **Source lists**, the part of 14a the checks need: each block's make writes `<block>.f` (`+incdir+` lines, then absolute paths; `designs/rules.mk`, `marble_bsp/build.mk`, `system.f` in `soc/common/synth/Makefile`, the LEMP interlock), and `top/common/merge_src_lists.py` merges them, dropping a repeated path or a file with the same name and content (the generated `cordicg_b22.v`), and failing on the same name with different content. Vivado still reads the expanded files (14a).
      - **`make lint`** in `top/<design>` (CI `top_lint`, all five designs): Verilator `--lint-only` of `marble_zest_top` with the block files waived (each is linted on its own), so only `marble_zest_top.v`, `marble_zest_mid.vh` and the design hooks report. The Xilinx primitives come from Yosys's `cells_xtra.v` (rewritten with explicit ports by `xilinx_lint_cells.py`) and `cells_sim.v`; Vivado's unisims do not elaborate in Verilator. A port stub stands in for the generated GT IP (`evr_gt`, GTX and GTY ports), and `zest.v` is read by its ports (a construct Verilator does not support). Fixed what it found, with no netlist change: 16 unconnected pins made explicit (`IBUFDS_GTE2`, `xilinx7_clocks`, `STARTUPE2`, `gmii_to_rgmii`) and the config ROM's 16-bit read zero-extended. Planted faults caught: a missing port, a narrowed address, a second driver. Not caught: a constant second driver (`assign x = 0`), which Verilator folds away.
      - **`top/common/check_lb_map.py`**, run whenever `marble_zest.json` is built (every bitstream, lint and topsim). Each block JSON's module is instantiated once, with the write strobe, read strobe and read data of one segment, and that segment is read back in the `lb_addr_mux` case (under the build's defines). Every register lies in its block's segment; `git_rev_id` and `llrf_rom` sit exactly on the decoded overlays, with no block register under one; no two blocks overlap. Seven planted faults caught.
      - **`make topsim`** builds `Vmarble_zest_frame` from the merged lists (`topsim.f`), with:
        - the frame declaring the top's board nets;
        - the localparams `BSP_GT_TYPE` (gt_wrapper's GT_SIM model) and `SOC_IMAGE` (`topsim32.dat`, named apart from the bitstream's `system32.dat`, which Vivado finds by name), set in each file that includes `marble_zest_mid.vh`;
        - an XADC model (`topsim_models.v`);
        - `udp_tap.c`, which bridges localhost UDP to badger (`leep://127.0.0.1:8030`, no tap device).

        Tracing is optional (`TOPSIM_TRACE=1`): with `--trace-fst`, Verilator 5.052 passed 75 GB on this design. The bitstream's firmware spends over half an hour in the Marble and Zest init without devices. So topsim runs the firmware's SIMULATION build (`TOPSIM=1`, in `soc/<design>/build_topsim`; `TOPSIM_FW=full` for the bitstream's), which now also writes `system_bist_pass`.
      - **`make topsim_test`** (CI `topsim_test`, all five designs; firmware PASS 4 to 5 s after start). `topsim_test.py` checks:
        - the config ROM against the merged JSON, and `git_rev_id`;
        - a read of every register of each block (one word per array);
        - the firmware's PASS, and `system_bist_pass` reading 1;
        - the BSP's GT reference counter at 2^16;
        - the shell's init registers, read over Ethernet, against `llrf_shell_init_regs.json` (79 on uspas, 90 on LEMP), which the firmware wrote through `llrf_regs_addr.h`;
        - distinct values written to every rw register of 8 bits or more, in all blocks, reading back (48; 70 on LEMP with the interlock).

        A planted fault (the shell's `lb_wdata` XOR 1) fails the self-test, the init values and the patterns. A SoC `LB_READ_DELAY` off by one either way passes: the bridge and the merge change together, and the read data holds while the address does. Found by the test, an older firmware build bug: `llrf.o` (and `marble.o`, `zest.o`) were built next to their shared sources, not in `soc/<design>/build*`, so after building another design the firmware linked that design's object, with its register addresses. uspas then wrote `system_bist_pass` to LEMP's address, uspas's `tx_dds_phase_shift`. CI builds each design in a fresh checkout and was not affected. The fix (built by name and `vpath`, in each build directory) is its own MR (!118, branch `fw_objs`).
      - **`make topsim_cdc.txt`**: cdc_snitch over the frame (sv2v, then Yosys `read_verilog -defer` with the frame as top, without `SIMULATE`; about 2.5 min, uspas; on LEMP Yosys stops at the hook's `OBUFDS`, which `top/lemp/design_mid.vh` instantiates when `SIMULATE` is not defined). First result: OK1 43195, CDC 247, OKX 466, BAD 2:
        - the SoC's trigger select (`trig_to_dsp = pmods[trig_inp_sel]` in `soc/common/system.v`, the select a GPIO register in the localbus domain) in front of the shell's synchronizer `trigx_0`;
        - the GT_SIM model's rx data, gated by a `sys_clk` signal (the model only).

        **Trigger fixed** (requested 2026-11-24): the synchronizer moves from the shells (`trigx_0` in `llrf_dsp/llrf_shell.sv` and `designs/lemp/llrf_shell.sv`) to the SoC's trigger-select mux. `system` gains a `dsp_clk` input. Each of the 32 PMOD pins, and each bit of the select, crosses on its own `reg_tech_cdc`; the select is first registered in the SoC clock, since `gpio_z` combines the GPIO's enable and value registers. The mux then selects among the synchronized pins, in `dsp_clk`. One synchronizer after the mux would still be BAD: its input would mix 32 pins, each its own domain to cdc_snitch. `trig_to_dsp` (`ext_trigger`) is in `dsp_clk`; the shells keep only the edge detector, so the trigger's latency is unchanged (the same two flip-flops). While the select changes, its bits may arrive a clock apart, which can show another pin for a clock, as before. The frame's four PMODs are ports (pads), as on the board. Result: OK1 43233, CDC 284, OKX 466, BAD 4. The trigger crossings are all CDC. The remaining BAD entries:
        - the GT_SIM model, as before;
        - three bits of bedrock's GPIO read-back (`gpioz_pack`, `sfr_pack` `mem_rdata`), which reads the pins with no synchronizer. Seen now for bits 3 and 4 (`PMOD2[7:6]`) because the PMODs are pads in the frame. On hardware it applies to every GPIO pin on a pad, the bit-banged I2C included. Pre-existing and in bedrock, so not fixed here.

        Not in CI while these remain.
    - **14a also: localbus copies renamed** (requested 2026-11-15). `lb1`/`lb2`/`lb3` (the localbus write port copied into the dsp, dac and gt_rxclk domains) become `lb_dsp`/`lb_dac`/`lb_evr`: `llrf_dsp/lb_xdomain.sv` (ports, instance names) and `regmap.py` (`DOMAINS`, the wires and the `lb_xdomain` instance it emits into `llrf_shell_regs.sv`). Nothing else names them (shells, tests, model, app); the JSON does not change. `designs/lemp/interlock/interlock_wrapper.v` keeps its own `lb1_*`: a separate crossing from segment 2 for newad's `AUTOMATIC_decode` (D23), retired in step 16. Check: every design's `llrf_shell_expand.v` equals the old one after substituting the names; JSON and init JSON byte-identical. Done as (2026-11-24, branch `lb_rename`, stacked on `trig_ge`): `lb_xdomain.sv` ports and `regmap.py` (`DOMAINS`, the wires and the instance) use `lb_dsp_*`, `lb_dac_*` and `lb_evr_*`. Checked on all five designs: `llrf_shell_expand.v` and the generated `llrf_shell_regs.sv` equal the old ones after `lb1_`/`lb2_`/`lb3_` are substituted, and `llrf_shell.json` and `llrf_shell_init_regs.json` are byte-identical; lint, `test_regmap.py` (30) and the uspas shell CDC (BAD 0) unchanged.
    - **14a also: SystemVerilog style in the SV sources** (requested 2026-11-15). The `.sv` RTL still uses Verilog constructs carried over from the original code (about 24 `always @`, 40 `reg`, 150 `wire` in the shells, `diag`, `loop_ctrl`, `monitor_inlk`, `arc_inlk`, `rx_chain`, `tx_chain`, `triggers`, `lb_rd_mux`; `regmap.py` emits `reg`/`always @` for every register). In this order: `` `default_nettype none `` at the top of each `.sv` file and `` `default_nettype wire `` at its end, so a mistyped port connection is an error rather than an implicit 1-bit net (the library `.v` files are unaffected); `always_ff` for sequential and `always_comb` for combinational blocks (a variable assigned in one may not be driven elsewhere; an inferred latch is flagged); `logic` for variables (assigned in `always_*`). Continuous `wire x = expr;` declarations stay: `logic x = expr;` would be a one-time initialization, not an assignment, so a search-and-replace would freeze them at 0. The checks run in Verilator lint now and in Vivado once it reads the SystemVerilog (14a); sv2v turns the constructs back into Verilog for Yosys and iverilog. **`cic_waves.v` becomes `cic_waves.sv`** (requested 2026-11-24), the one block whose ports are still flattened: `iq_data` (`[2*N_CH*DWIQ-1:0]`, channel 0 in the LSBs) becomes an array port of `N_CH` I/Q pairs, as `diag.sv` already holds them (`bb_t sig_i [N_CH]`, `sig_q [N_CH]`), so `diag` stops flattening; the same for `slow_bridge_data_in` (an array of `N_ADC` words of `DW` bits, from `diag`'s `adc_data_in`, which becomes an array too) and `slow_aux` (an array of `N_SLOW_AUX` 16-bit words; `diag` fills it per loop from `sin_phase` instead of by bit-slice arithmetic), both to simplify `diag` (decided 2026-11-24). The two shells and their `adc_data_in` source follow. The control ports `cic_wave_samp_per`, `cic_chan_keep`, `cic_base_period`, `cic_wave_shift`, `inlk_wave_shift`, `cbuf_post_delay` and `dsp_tag` become one struct from `llrf_shell_pkg` (a `cic_cfg_t`, next to `inlk_cfg_t` and `arc_cfg_t`); `diag.sv` takes that struct in place of its seven separate configuration ports, and both shells build it from the registers, which keep their names (the JSON does not change). The module name, parameters and behavior are unchanged. Check: the shell TBs, `llrf_dsp/tests/cic_waves` (its Verilog wrapper adapts to the new ports) and `cic_waves.sv` lint pass; the sv2v output has the same netlist (Yosys equivalence of the shell before and after); no register address, JSON or init JSON changes.
    Check (all of the above): the sv2v output before and after equal up to `reg`/`wire` keywords (a Yosys equivalence check), lint clean with the new checks, shell TBs and CDC unchanged. Done as (2026-11-24 and 25, branch `sv_style`, stacked on `lb_rename`), one commit per step:
      - **`default_nettype`**: `none` first and `wire` last in the 13 shell `.sv` files and in the two files `regmap.py` generates. It is not scoped to a file: left on, it would reach the Verilog library compiled after these files, some of which rely on implicit nets. No implicit net was in use; sv2v output unchanged apart from the directive lines.
      - **`always_ff`**: every `always @(posedge ...)` in the sources and the generator. It found one variable driven twice: `monitor_inlk`'s `fault_*` outputs were set in an `initial` block and the clocked block; their zero is now the declaration's initial value (Yosys proves the module equivalent, and a planted change to the update or the initial value is caught). The two existing `always_comb` blocks stay.
      - **`logic`**: `reg` becomes `logic` in the sources and generator; `wire x = expr;` stays. sv2v output identical.
      - **`cic_waves.sv`**: array ports for `iq_data` (`[2*N_CH]`, I of channel n at 2n, Q at 2n+1, as the test wrapper already had it), `slow_bridge_data_in` (`[N_ADC]`) and `slow_aux` (`[N_SLOW_AUX]`, first word first), flattened inside for the Verilog blocks. The seven control ports are `llrf_shell_pkg::cic_cfg_t` (`wave_samp_per`, `chan_keep`, `base_period`, `wave_shift`, `inlk_wave_shift`, `post_delay`, `dsp_tag`), which both shells build from `cfg_dsp`. `chan_keep` has the package's `N_CH` bits, so `cic_waves` stops with `$error` if its `N_CH` differs. `diag` drops its `adc_data_in` port and the seven configuration ports, takes `cic_cfg` and passes `adc` (the same bits as `adc_data_in`, unpacked by `rx_chain`) to `cic_waves`; its `sig_iq` is an array and `slow_aux` is filled per loop (`[2n]` = `{13'b0, phase[18:16]}`, `[2n+1]` = `phase[15:0]`). `cic_waves.sv` moves from `APP_DSP_SRC` to `SV_SRC` in `designs/rules.mk`; the `cic_waves` test wrapper passes its arrays straight through and unpacks its flat `slow_aux`. A Yosys equivalence of the whole shell does not finish (over 25 minutes, and the flattened cell statistics time out too), so the structural check is the uspas shell CDC's register classes (OK1 39829, CDC 278, OKX 647, BAD 0, the same as before this part), with `llrf_dsp/tests/cic_waves` (7), `llrf_dsp` (24) and the shell TBs passing and no JSON or init JSON change; the `monitor_inlk` change above has its own equivalence proof.
    - **14a also: `pulse_gen` and the internal trigger compare with `>=`** (requested 2026-11-16, found by the Bode measurement's testbench). `pulse_gen.v`'s `is_last = (pc == end_val)` and both shells' `int_trig = (int_trig_cnt == int_trigger_period - 1)` miss a new end that is already behind the running count: shortening `loopN_pulse_high_len` (or `pulse_start`) during a pulse, or `int_trigger_period` during a count, stalls the pulse (`pulse_dval` held, triggers ignored) for about 2^33 clocks (75 s), or the trigger for 2^32 (37 s). Restoring the boot `pulse_high_len` after a long pulse does it. Compare with `>=` in both; the `PulseGen` model follows; `llrf_dsp/tests/pulse_gen` and the shell TB add the shortening cases (the pulse ends, the trigger fires, on the next clock). No change when settings are not shortened mid-count. Done as its own MR (branch `trig_ge`, before the other 14a parts): `pulse_gen.v` `is_last = (pc >= end_val)` and `PulseGen` with it; `int_trig_cnt >= int_trigger_period - 1` in `llrf_dsp/llrf_shell.sv` and `designs/lemp/llrf_shell.sv` (`test_cic_waves.sv`'s copy has a constant period and stays). `test_pulse_gen.test_shorten`: `high_len` or `start` shortened behind the count (the pulse ends on the next clock) and ahead of it (it ends there), then a full pulse of the new settings; the base TB's `test_shorten_mid_count` (uspas, LEMP; both loops): `int_trigger_period` and `loopN_pulse_high_len` shortened behind the count through the localbus fire and end 2 and 4 clocks after the write, and the next trigger and pulse take the new length. Both tests fail with `==` (checked). `bode.measure_chirp()` on the `bode` branch keeps waiting for the pulse to end before restoring, for older bitstreams.
    - **14c, typed block boundaries.** The `llrf_shell` ports first: localbus and ADC/DAC buses as types from `llrf_shell_pkg` (or an interface), so the top-level lint catches a partly connected bus; then the BSP and SoC. The design hooks spliced into the shell's port list (`design_shell_ports.vh`, `design_shell_wires.vh`) are the least checkable part of the top; whether to replace them with a typed design-I/O port is decided at this step. Decided (2026-11-25): packed structs and packed arrays, not interfaces; the design hooks become a typed design port. Why not interfaces: Vivado 2022.1 supports interfaces with plain modports (UG901 lists only clocking blocks in modports, nested and virtual interfaces as unsupported), but sv2v drops every module that has an interface port, so `llrf_shell_expand.v`, sv2v's output that the shell CDC check (Yosys, `llrf_shell` as top) and the shell cocotb TBs still read (synthesis reads source lists, D33), would have no `llrf_shell` unless a wrapper is converted with it; Verilator 5.052 lints a top module with an interface port but sees the interface's signals as internal (undriven inputs, unused outputs), not as ports. Structs give the same check without that: a port's direction comes from its declaration, so a request struct driven by the master and a separate `rdata` driven by the slave are what a master/slave modport pair would be (`system`'s two localbus ports are one of each), and the shell's config already uses packed structs, which Vivado, Verilator, sv2v, Yosys and (field by field) iverilog handle. Done as, first part (branch `typed_ports`):
      - **Types** in `llrf_shell_pkg`: `lb_req_t` (`write`, `read`, `rvalid`, `prefill`, `addr`, `wdata`: what the master drives; `lb_clk` and `lb_rdata` stay separate ports) and `dac_t`; the ADC bus is `adc_t [N_ADC-1:0]`. Packed, so the bit layout is the old flat one (ADC 0 in the LSBs) and the Verilog that sees the shell through sv2v (the expansion, the CDC skin, the testbenches) still connects; the lint still checks the widths.
      - **Shell ports** (both shells): `input wire lb_req_t lb_req` and `output logic [LB_DW-1:0] lb_rdata` in place of the eight localbus ports; `input wire adc_t [N_ADC-1:0] adc_in` and `output dac_t [1:0] dac_out` (A in `[0]`); and `design_in`/`design_out` of `design_pkg::design_in_t`/`design_out_t`. Inside, the shells give the fields their old names, so the bodies are unchanged.
      - **Design port**: one `design_pkg` per shell (`llrf_dsp/design_pkg.sv`, one unused bit each way; `designs/lemp/design_pkg.sv`, LEMP's ten signals and `NI`, which leaves the shell's parameter list). `design_shell_ports.vh` and `design_shell_wires.vh` go: `marble_zest_mid.vh` declares `design_in`/`design_out` and connects them, and each `design_mid.vh` drives `design_in` (`'0` but for LEMP's) and uses `design_out`.
      - **Top**: `marble_zest_top.v` and `marble_zest_frame.v` become `.sv` (`marble_zest_mid.vh` now uses package types and an assignment pattern); the top builds `lb_req_0` from segment 0's strobes, and `adc_out_data` is `adc_t [N_ADC-1:0]` (LEMP's hook selects `adc_out_data[2]` where it sliced bits). `check_lb_map.py` follows `.lb_req(x)` to `x`'s assignment pattern for the strobes (a planted wrong strobe in it is caught). Lint, planted: 7 of 8 ADC words to the shell, and a 16-bit address in `lb_req_0`'s pattern, are both caught.
      Second part (branch `typed_bsp`; decided 2026-11-25: BSP and SoC in one MR, the types in their own package):
      - **`localbus/`** (a new top-level directory, decided in review 2026-11-27): the localbus RTL the blocks share, `localbus_pkg.sv` (new, below) and the generic helpers `lb_xdomain.sv` and `lb_rd_mux.sv` (moved from `llrf_dsp/`; only the shell's generated register file instantiates them so far). `dir_list.mk` names it `LOCALBUS_DIR`; CI has a `localbus` path group for every job that compiles these files.
      - **`localbus/localbus_pkg.sv`**: `lb_req_t` (a segment, 18 address bits) moves here from `llrf_shell_pkg`, which keeps it as an alias (`typedef localbus_pkg::lb_req_t lb_req_t`, and `LB_ADW`, `LB_DW` from the package), so the shells are unchanged; `lb_bus_req_t` is the whole bus (22 address bits, the same fields). The package is first in the shell's `SV_SRC` and in every testbench that compiles `llrf_shell_pkg.sv`. A package type takes no width parameter, so `system`'s `LB_ADW` parameter goes: the standalone SoC (`soc/common/synth`, 20 bits) and the SoC testbench (18) use the 22 bits of the Marble top; the SoC's synthesized cells are identical to before.
      - **`marble_bsp.sv`** (was `.v`): `output lb_bus_req_t m_lb_req` and `m_lb_rdata` for badger's master (its 24-bit address: the bus decodes bits 21:0, as the top did), `input wire lb_req_t lb_req` and `lb_rdata` for its segment. **`system.sv`** (was `.v`): `lb_req`/`lb_rdata` from the network master and `lb_merge_req`/`lb_merge_rdata` to the segments; `prefill` passes through, as the top passed badger's to the shell. The top builds `lb_req_1` for the BSP as it builds `lb_req_0`, so `check_lb_map.py` reads the BSP's strobes the same way. `soc/common/synth/system_top.v` becomes `.sv`.
      - **iverilog** (12, the BSP and SoC testbenches) has no struct assignment patterns and needs a package before its users: inside `marble_bsp.sv`, `system.sv` and those testbenches the requests are assigned per field, and both testbench rules have their own recipe with `localbus_pkg.sv` first (`soc/common/sim` also gets `-g2012`). The top files keep the patterns `check_lb_map.py` reads. `top_sim` (xsim) compiles the `.sv` sources with `xvlog -sv` first.
      - Planted: the SoC's slave port given `lb_req_1` (lint: 54 bits for 58), a 16-bit address in `lb_req_1`'s pattern (lint), the BSP's segment port given `lb_merge_req` and `lb_req_1` with segment 0's write strobe (`check_lb_map.py`) are all caught. CI: the `marble_bsp` path group matches `.sv`.
      - **`regmap.py` split** (review 2026-11-27): it held the shell's map, the BSP's map and the declaration machinery both use. `uspas_llrf/regdecl.py` has the machinery (`Reg`, `Status`, `Block`, `Alias`, `RegMap`, `check`, `inst_cfgs`, `allocate`, `ext32`, `LB_HI`, `MIRROR_MAX_AW`), with no fact of either block. `regmap.py` keeps the shell's map, outputs and command line under the same name (the model, the tests, `design.py` and `designs/rules.mk` use it); its `Reg` (domain `dsp` unless given, one of `DOMAINS`), `Status` (`lb` or `dsp` banks) and `RegMap` (`sig_buf_aw`) extend the generic classes, and it re-exports the rest, so `design.py` files are unchanged. The BSP's map and its plain-Verilog backend move to `marble_bsp/bsp_regmap.py` (run with `PYTHONPATH=uspas_llrf`, like `regmap.py` without importing the package); `--bsp` goes. Check: every design's `llrf_shell_regmap_pkg.sv`, `llrf_shell_regs.sv`, `llrf_shell.json` and boot-time registers, and `marble_bsp.json`, are byte-identical; `marble_bsp_regs.v` differs only in the generator named in its first line.
      - Review (2026-11-27): `lb_rdata` stays a separate port, as a port has one direction (a struct carrying both would be an interface with modports, which 14c does not use); a response type waits until the response has more than the 32-bit data. The two request types stay distinct rather than one type parameterized by its address width: a parameterized class typedef (`lb#(18)::req_t`) is accepted by Vivado 2022.1 but not by iverilog 12, Verilator or sv2v; a module type parameter still needs both typedefs; and a single 22-bit type would lose the lint check that a segment port is not given the whole bus.
    Goal: `llrf_shell` as a self-contained core with its own source list, usable on other boards and in other projects (a FuseSoC `.core` file can follow if needed).
15. *(Folded into step 13, 2026-11-14, D34.)* ~~**Sinusoidal modulation source in `loop_ctrl`.** Add the `dds` sinusoid as a second modulation source next to the modulation tables: per loop, added to the amplitude setpoint (saturated, then the open-loop clamp) and/or the phase setpoint (wrapped), with `loopN_amp_sin_enable`/`loopN_phs_sin_enable` and the `dds` settings as `loopN_sin_*` registers (§2.4.1). It replaces the shell-level network-analyzer instance, whose excitation then reaches the loops instead of being bypassed; review the ntw status words then. Extend `PulseModulator` and `llrf_dsp/tests/loop_ctrl`, and the shell-level `test_pulse_modulation`. Decide at that step whether the DDS runs free or restarts on the trigger/pulse start, and whether it is gated by `pulse_dval` like the tables.~~

16. **LEMP interlock on the common `monitor_inlk`** (requested 2026-11-03). After the unification, LEMP's amplitude interlocks use the shared `monitor_inlk` in `diag` (`llrf_dsp/monitor_inlk.sv`, `inlk_cfg_t`, per-channel `amp_lo`/`amp_hi`/`inlk_mode` tables), with its tests, in place of `interlock_wrapper`'s own detectors (`adc_to_amp_phs`, `kr_amp_thr`/`beam_vol_thr`/`beam_cur_thr` and their max-hold words). The LEMP shell already carries the three signals on the monitor path: klystron reflected (ADC 2) and beam voltage and current (ADC 6 and 7, DC channels, L1), so they become `monitor_inlk` channels with thresholds and modes from software. The other interlock sources (PLL lock, EPICS and admin watchdogs, the LO-fault and watchdog test bits, the debounced modulator status, the bypass mask, the latch, first fault and the `mod_permit` output) stay LEMP-specific: a small block in `designs/lemp/` with a config struct and `Reg`s in `design.py`, so `interlock_wrapper`, its newad register page on localbus segment 2 and its separate JSON retire (D23 ends). Tests: the base TB's `test_fast_interlock` covers `monitor_inlk`; the LEMP TB adds the klystron-reflected and beam voltage/current trips through `monitor_inlk` (each channel, both thresholds, the DAC permit latch and trigger 0 gating) and the LEMP-specific sources (watchdog timeout and refresh, modulator status, bypass, latch reset). To settle with LEMP first: `monitor_inlk` works on the decimated CIC monitor stream, so a trip comes later than from `interlock_wrapper`'s full-rate detector (by about a CIC period); the register names change for LEMP software (`interlocks.py`, EPICS screens, as R5). Also in this step: the watchdog tick. `interlock_wrapper` divides `lb_clk` by 2^21 (`&prescale[DIVIDE_WIDTH-6:0]`, `DIVIDE_WIDTH` = 26), commented as 24 Hz, which holds for LCLS-II's 50 MHz `lb_clk`; on Marble `lb_clk` is the 125 MHz Ethernet clock (badger `lb_gateway` on `gmii_tx_clk`), so the tick is 59.6 Hz and a timeout of N ticks lasts N / 59.6 s (LEMP review of 9d; the EPICS and admin timeouts are not used in production yet). Derive the prescaler from the `lb_clk` frequency (a parameter, like `F_DSP_HZ`), so the tick is the same on any board, and fix the comments.

17. **LEMP fiber modulator, scope and spare triggers** (requested by the LEMP reviews of 9e and step 10, 2026-11). HDMI D1 (`top/lemp/design_mid.vh`, `obufds_inst_d1`) drives the modulator trigger over fiber as `~pmod_trigs[0] & mod_permit_out`, as on the LEMP branch: light on when permitted and idle, a low pulse for a trigger, held low (no light, no firing; the receiver is level-triggered) while the software permit `mod_permit` is off. It has not been used in production. Check the code against the modulator's receiver and on hardware: trigger polarity and pulse width at the receiver, behavior with `mod_permit` off, and whether a latched interlock should also hold the fiber low (today it blocks trigger 0 and opens the LLRF permit relay, but the fiber keeps idling high, meaning "permitted"). Then add a LEMP TB check of the D1 drive logic (the `OBUFDS` input) for each case. Also check on hardware the scope trigger (PMOD trigger 2: PMOD1[6] and HDMI D2, inverted) and the spare trigger (PMOD trigger 3: PMOD1[7]), which step 10 did not cover.

18. **Re-baseline the register maps** (requested 2026-11-14; after the deployed designs run `main`). `test_regmap_compat` compares each design's generated JSON with the newad JSON archived in step 1 (`designs/<d>/_baseline/llrf_shell.json`; for LEMP the LEMP-branch map), apart from `regmap.py`'s `RENAMES`, `ADDITIONS`, `REMOVALS` and `WIDTH_CHANGES` and a design's `COMPAT_REMOVALS`/`COMPAT_ADDITIONS`/`COMPAT_CHANGES` (`designs/lemp/design.py`). Those lists are the changes deployed software must follow to run on `main`, so they stay until it does. Trigger: LEMP runs `main`'s bitstream and software (D31, steps 16–17) and ALSU's software uses `main`'s register names (and Modbus map). Then, in one MR: write the accumulated lists into a register-map migration table in `doc/developer_guide.md` (old name → new name, removed, added, width changes, per design), so software on an older map still finds its path; replace each `_baseline/llrf_shell.json` with the generated JSON of that `main` commit (tagged); empty the lists in `regmap.py` and the `COMPAT_*` lists in `design.py`; re-baseline or drop the ALSU Modbus files in `designs/alsu/_baseline/` (no test reads them). `test_regmap_compat` then guards against unintended changes since that release, and later renames start new lists. Check: `test_regmap.py` passes with empty lists; the JSON and init JSON of every design are unchanged by the MR.

19. **Portable LLRF core** (D36, §2.10; requested 2026-11-27, after step 14). One MR each:
    - **19a, core assembly.** `llrf_dsp/llrf_core.sv` assembles `loops`, `diag` (with the interlocks), the trigger selection and delay, the permits and the register file; `llrf_dsp/llrf_shell.sv` becomes `llrf_core` plus `rx_chain`, `tx_chain`, the EVR receiver and the design hooks, and LEMP's shell follows. `llrf_shell_pkg` splits into the core's package (config structs, widths, channel counts) and the shell's (the Zest types, design I/O); the core's configuration is generated from the design declaration (or module parameters; §2.10). Check: no behavior change: every design's JSON and init JSON byte-identical, the shell TBs, the shell CDC register classes, lint and topsim; Vivado utilization and timing comparable (CI).
    - **19b, selectable register map.** A configuration selects blocks and instances (loops, raw ADC buffers, EVR registers); the allocator places only those. Check: the five Marble maps byte-identical; `test_regmap.py` cases for a core-only map without raw ADC buffers or EVR, generated and linted with `llrf_core`.
    - **19c, front-ends.** The AXI4-Lite bridge in `localbus/` (or bedrock's): writes, reads with the fixed delay, and prefill before reads of the dsp status bank (`jit_rad_gateway`). The AXI-Stream adapters in `llrf_dsp/`: an averager of `SAMP_NUM` samples per beat into one per clock, and an interpolator back to `SAMP_NUM` per beat with I/Q interleaving (from `pynq_llrf`'s `averager` and `interpolator`, next to the existing `llrf_dsp/interpolator.v`). Check: a cocotb test of the bridge with the core's register file (every register written and read back, the dsp bank's multi-word snapshot consistent, back-to-back AXI transactions); unit tests of the adapters against the model (gain, latency, sample order, `tvalid`/`tready`).
    - **19d, package and generator.** `pyproject.toml` extras and a lazy `__init__`; the `uspas_llrf_core` distribution (PyPI) and its split from the app; RTL and library files as package data, bedrock's with its licence; the `uspas-llrf-core gen` command and its outputs (§2.10), with `--bedrock`; a core-level cocotb testbench (the loop, capture and interlock tests of the shell TB, at the core's ports) that runs from the installed package. Check: a CI job builds the wheel, installs it in a clean virtual environment, generates an IP for a sample configuration (with the shipped bedrock files, and with `--bedrock`) and lints and simulates it with no path into the repo checkout; the Marble designs build unchanged; a release job publishes to PyPI on a tag.
    - **19e, pilot in `pynq_llrf`.** On a branch there: `pip install uspas_llrf_core`; the generated core, with the package's AXI-Stream adapters, replaces `dsp_core`, `pulse_gen`, the averager, the interpolator and the permit logic in `designs/ip/rtl/llrf_dsp.v`, behind AXI4-Lite, as a drop-in Verilog module in the block design (`--bedrock` pointing at its submodule). The guest's tests use the package's model. ⚠ R9

## 5. Reminders for future steps

Steps marked ⚠ in §4 depend on these.

| # | Reminder | Applies to |
|---|---|---|
| R1 | **Reference for the LEMP shell is the LEMP-branch RTL** (2e25cd9, the deployed version; revised 2026-10-25, replacing "collect LEMP hardware logs"): a lockstep simulation runs the LEMP-branch `llrf_shell` against `designs/lemp/llrf_shell.sv` on identical stimulus, each register at its own map's address, comparing the outputs (DACs, permits, PMOD triggers, interlock and timing outputs); the planned L1–L5 fixes are allowed or modeled in the reference. What simulation does not cover (fiber, EVR/GTP links, pins and constraints) is checked on hardware in step 10 (D31: `main`'s bitstream on the LEMP chassis). | steps 9–10 |
| R2 | **Archive the baseline newad `llrf_shell.json`** for every design *before* changing any RTL. Without it, `test_regmap_compat` has nothing to compare against. | step 1 → step 6 |
| R3 | **Pin the sv2v version** (CI image v0.0.12-19-g7808819; local v0.0.12, and v0.0.13 gives the same output). Done in 7a. Add it to `doc/developer_guide.md` required tools and to the CI image. | step 7a (the sv2v rule moved there from step 6) |
| R4 | **`LEMP_bypass`, `LEMP_LCLSI_upgrade` and `LEMP_dac_sweep` are deferred** (D13). Revisit once `designs/lemp` lands. | after step 10 |
| R5 | **Register renames (D11) change leep names.** Update `uspas_llrf/app`, EPICS `.bob` screens, `settings.json` consumers, ALSU `mb_addr_map.toml` (`soft_drive_enable`) and `designs/alsu/scripts/` (`phase_ramp_*` → `loop0_phs_ramp_*`) in the same MR, per §2.4.1. | steps 7c (D11), 7d (pip-ii); D21 with the deferred 7e |
| R6 | **Top-level equivalence needs Vivado on your machine.** Step 2 requires a before/after `report_utilization`, `report_timing_summary` and `report_io` per design. Step 9 needs the same reports from a LEMP-branch build of `top/marble_zest` (DESIGN=lemp) as the reference. | steps 1, 2, 7a, 7b, 7d, 9 |
| R7 | **ALSU hardware check** through the `alsu_run` CI job (`MARBLE_SERIAL`). Modbus (`modbus_test.py`, `app_modbus_test.py`), ARC detector test/reset on PMOD1, and FO-board permits on PMOD2 must behave like `alsu_fork`. | steps 3, 7e (deferred) |
| R8 | **Generic loop modulator (§1.2.1) is future work.** Do not move ALSU off its `phase_ramp` without a decision and a hardware comparison. | after step 11 |
| R9 | **The RFSoC pilot needs `pynq_llrf`'s build and its board.** Before/after on the same bitstream flow: utilization and timing, and the closed-loop behavior of the current `dsp_core` design (setpoint steps, pulse gating, permit) against the core's, on hardware. | step 19e |

## 6. Resolved questions (v7, v8)

| Q | Answer | Recorded as |
|---|---|---|
| Phase-ramp register names | `loop0_phs_ramp_*`, consistent with D11 | D21, §2.4.1 |
| Phase-ramp behavior when the loop opens | same as `alsu_fork` today (snap back to `phs_setpoint`) | D19 |
| Phase-ramp trigger / loops | EVR event, loop 0 only; `phase_ramp` stays as-is in `designs/alsu/` until a generic loop modulator exists | D19, §1.2.1, R8 |
| SoC BRAM | 64K for ALSU only | D22 |
| LEMP signal-buffer size (v8, LEMP review) | LEMP keeps `SIG_BUF_AW=10` (1K); the others use 11 (2K) | D1 |
| LEMP one-call I/Q readout (v9, LEMP review) | buffers packed at natural size (no 2K slots), so the I/Q buffers are contiguous; LEMP keeps `iq_buf` with `addr_width` 15 | D1, §1.1, §2.4 |

No open questions remain. Items to confirm during implementation are tracked as reminders R1–R9 (§5); step 19's open choices are listed in §2.10.
