# Developer's Guide

This file provides guidance to developers when working with code in this repository.

## Environment & Python Virtual Environment

Always use the local virtual environment at `.venv/` (Python 3.13):
```bash
# Run python commands / pytest using .venv
.venv/bin/python <script>
.venv/bin/pytest
```

Required system & FPGA tools:
- **Verilator** (v5.052 tested; the lints, topsim and the cocotb testbenches) or **Icarus Verilog** (v12.0 tested; some unit tests, the SoC and BSP testbenches)
- **cocotb** (v2.0.1)
- **Yosys** (the CDC checks)
- **sv2v** (v0.0.12-19-g7808819 in CI; v0.0.12 and v0.0.13 give identical output): converts the SystemVerilog shells (`platform/marble_zest/llrf_shell.sv`, `designs/lemp/llrf_shell.sv`, `rtl/{core,frontend,localbus}/*.sv`) into `llrf_shell_expand.v` for the Yosys CDC check (`platform/marble_zest/tests/llrf_shell_cdc`). Vivado, the top-level lint, topsim and the shell testbenches read the SystemVerilog directly, from the source lists (`designs/<design>/llrf_shell.f`, merged into `designs/<design>/marble/marble_zest_top.f`)
- **Xilinx Vivado 2022.1+** (for bitstream synthesis and `top_sim`)
- Submodules: LBNL `submodules/bedrock` (must be initialized: `git submodule update --init --recursive`)

---

## Common Development Commands

### 1. Python & Linting
```bash
# Install the two packages in editable mode: uspas_llrf_core (the repository
# root: register map, model, RTL, IP generator) and uspas_llrf (app/: the app,
# hardware tools, the Marble shell testbench)
.venv/bin/python -m pip install -e . -e app

# The designs compile the core from where it is installed: dir_list.mk asks
# `uspas-llrf-core config` for its RTL (--rtl-dir) and its package directory
# (--pkg-dir, the register-map generator); an editable install names this
# checkout's rtl/ and uspas_llrf_core/, a wheel its own copies (step 21b)
.venv/bin/uspas-llrf-core config --rtl-dir

# Run pytest
.venv/bin/pytest

# Code style checking (per CI)
flake8 uspas_llrf_core app rtl/tests platform/marble_zest/tests examples platform/marble_zest/bsp/bsp_regmap.py \
    platform/marble_zest/soc/llrf/localbus_address_map.py setup.py
```

### 1a. The Core for a Guest (`uspas-llrf-core gen`)
A guest (another platform, such as pynq_llrf) installs only the core and
generates an IP directory from a register-map configuration. Without
`--bedrock` the command uses the bedrock files shipped in the wheel (from an
editable install: `submodules/bedrock`).
```bash
# The wheel (a wheel only: the RTL and bedrock's files go in by setup.py's
# build hook, which an sdist would not carry); a guest pip-installs it
python -m build --wheel -o dist .

# An IP: llrf_core with the core-only map, an AXI4-Lite register bus,
# AXI-Stream I/O (2 samples per beat in, 4 out), 2 receive channels
uspas-llrf-core gen --design core_only --bus axil --io axis --n-in 2 -o llrf_core_ip
# Other choices: --design <design.py | base | a repository design>, --bus lb
# (the localbus segment), --io plain (baseband I/Q), --bedrock <the guest's
# checkout> (its files are copied; those that differ from the shipped ones are listed),
# --prefix <p> (every module and package in the directory, the copies and the
# top included, renamed <p><name>: no clash with the guest's own modules of
# the same names, such as its bedrock, in one project; the top is then
# <p>llrf_core_ip)

# The directory: rtl/ and bedrock/ (copies), cordicg_b22.v, gen/ (the register
# map's packages, register file and llrf_shell.json with a __metadata__ entry),
# llrf_core_ip.v (Verilog-2001 top over rtl/core/llrf_core_flat.sv, for a block
# design's module reference), llrf_core_ip.f, llrf_core_ip.core (FuseSoC) and
# llrf_regs_addr.h. Lint it from its own list (-F: paths relative to the list):
verilator --lint-only -Wno-TIMESCALEMOD -Wno-PINCONNECTEMPTY --top-module llrf_core_ip \
    llrf_core_ip/rtl/core/lint_waivers.vlt -F llrf_core_ip/llrf_core_ip.f

# The core's testbench (uspas_llrf_core/tb, needs the [test] extra and
# Verilator): an IP with the core-only map, AXI4-Lite and baseband I/O,
# generated into the build directory, built with cocotb's runner and run: the
# Marble shell TB's loop, capture, interlock, pulse modulation, buffer delay
# and ARC tests at baseband, against model/llrf_core.py (LLRFCore). The exit
# status is non-zero if a test fails.
uspas-llrf-core test -o llrf_core_tb
# Or one test, or an IP gen wrote (--bus axil --io plain) with its design:
uspas-llrf-core test --testcase test_arc_inlk
uspas-llrf-core test --ip llrf_core_ip --design my_design.py

# In this repository: the generated IP linted (both bus and I/O choices) and
# simulated at its ports (CI job rtl_test); the wheel built, installed in a new
# venv, its IPs linted and the core's testbench run outside the checkout (CI
# job core_wheel)
make -C rtl/tests/llrf_core_ip
```

The Marble shell's testbench (`app/uspas_llrf/tests/test_llrf_shell.py`,
`TB_llrf_shell`) derives from the core's (`uspas_llrf_core/tb/llrf_core_tb.py`,
`TB_llrf_core`): the same tests through the shell's RX and TX chains at IF,
on the localbus, with `LLRFShell`'s gains. A test belongs in `TB_llrf_core`;
the subclasses provide the stimulus, the bus and the model.

#### Releases and installing from the package registry
A tag `core-v<version>` (the version in `pyproject.toml`) runs CI job
`core_release` after `core_wheel` passes: it builds the wheel and uploads it to
this project's package registry. To release, raise the version in
`pyproject.toml` on `main`, then tag that commit:
```bash
git tag core-v0.1.0 && git push origin core-v0.1.0
```
A guest installs from the registry (the project is private: a personal or
deploy token with `read_api`, or `read_package_registry`, scope), pinning the
version, as the registry is an extra index next to PyPI:
```bash
pip install "uspas_llrf_core[test]==0.1.0" \
    --extra-index-url https://__token__:<token>@gitlab.lbl.gov/api/v4/projects/361/packages/pypi/simple
uspas-llrf-core gen --design core_only --bus axil --io axis --n-in 2 -o llrf_core_ip
uspas-llrf-core test
```

### 2. LLRF DSP Verification & Cocotb Simulation
The DSP testbenches use cocotb with Verilator (default) or Icarus Verilog.

```bash
# Run the RTL unit tests (ddc, dds, sin_dds, duc, pi_scalar, pulse_gen, loop_ctrl, rx_chain, cic_waves,
# axis_averager, axis_interpolator, axil_lb_bridge, llrf_core_ip)
make -C rtl/tests

# Run one suite (rtl/tests/<suite>)
make -C rtl/tests/dds
make -C rtl/tests/cic_waves

# Run the teaching examples (llrf_loop: one IF channel through the loop; bpm)
make -C examples
make -C examples/llrf_loop

# Lint the shell's SystemVerilog sources with Verilator (per CI job sv_lint): any
# warning fails, width warnings included. The Verilog library is waived in
# rtl/core/lint_waivers.vlt; the cocotb TBs build with -Wno-width for its sake.
make -C designs/uspas lint
# llrf_core alone with a core-only register map (uspas_llrf_core/designs/core_only.py),
# from the manifest (the IP `uspas-llrf-core gen --design core_only` writes), and the
# front-ends (AXI4-Lite bridge, AXI-Stream adapters) alone
make -C rtl/tests/llrf_core_lint
# The AXI4-Lite bridge on llrf_core's register file (that map), with cocotbext-axi
make -C rtl/tests/axil_lb_bridge

# A design's shell: its source list (llrf_shell.f) and register map (llrf_shell.json),
# generated from uspas_llrf_core/regmap.py and the design's design.py
make -C designs/uspas
# Or every design at once
make -C designs

# Run the unified llrf_shell cocotb testbench of a design (uspas, alsu, lemp, awa, pip-ii)
make -C designs/uspas/tb/llrf_shell
make -C designs/lemp/tb/llrf_shell

# Enable waveform tracing (generates FST/VCD)
make WAVES=1

# Run with Icarus Verilog instead of Verilator
make SIM=icarus

# Run the shell's Clock Domain Crossing (CDC) check via Yosys for a design
make -C platform/marble_zest/tests/llrf_shell_cdc DESIGN=uspas
```

### 3. Board Support Package (BSP) Test
```bash
make -C platform/marble_zest/bsp
```

### 4. RISC-V SoC Simulation
```bash
# Open-source RTL simulation (Icarus Verilog)
cd platform/marble_zest/soc/sim
make

# Full simulation with Vivado UNISIM primitives (requires Vivado in PATH)
cd platform/marble_zest/soc/top_sim
make
```

### 5. FPGA Bitstream Synthesis
```bash
# One board directory per design: designs/{uspas, alsu, lemp, awa, pip-ii}/marble, each with its own _xilinx/
# (FSET is automatically mapped from DESIGN in settings.mk: USPAS, ALSU, LEMP, AWA)
# Shared rules: platform/marble_zest/top_rules.mk; SoC firmware is built in designs/<design>/marble/soc_build/
make -C designs/uspas/marble
make -C designs/awa/marble
# Building marble_zest.json (part of every build) checks its base addresses
# against the localbus decode in platform/marble_zest/marble_zest_mid.vh (lint/check_lb_map.py)
```

### 5a. Top-Level Checks (no Vivado)
```bash
# Lint marble_zest_top with every block's source list (CI job top_lint): widths,
# missing ports and multiple drivers in the top files (marble_zest_top.sv,
# marble_zest_mid.vh, the design's design_mid.vh); the blocks are linted on their own.
# Xilinx primitives come from Yosys's cell library. A constant second driver
# (assign x = 0) is folded away by Verilator and not reported.
make -C designs/uspas/marble lint

# Verilator simulation of the top (marble_zest_frame.sv: no Zest, no Xilinx I/O),
# then its CI test (topsim_test): boots the firmware's SIMULATION build and checks
# the config ROM, every block's registers, the self-test and system_bist_pass
# over LEEP, through a localhost UDP bridge (platform/marble_zest/topsim/udp_tap.c; no tap device)
make -C designs/uspas/marble topsim
make -C designs/uspas/marble topsim_test
# By hand: ./Vmarble_zest_frame in designs/uspas/marble, then leep://127.0.0.1:8030.
# TOPSIM_FW=full runs the bitstream's firmware (its Marble and Zest init wait for
# devices topsim does not model); TOPSIM_TRACE=1 builds with FST tracing (+trace),
# which needs a lot of memory; TOPSIM_NET=tap uses a tap device instead.

# Yosys CDC check of the whole top, crossings between blocks included (about
# 2.5 min; CI job topsim_cdc_test): fails on a BAD crossing not waived in
# platform/marble_zest/topsim/topsim_cdc_waivers.txt (empty: none is waived)
make -C designs/uspas/marble topsim_cdc_check
```

### 5b. CDC Checks
Four checks, each in CI:

| Check | Command | Scope |
|---|---|---|
| Shell | `make -C platform/marble_zest/tests/llrf_shell_cdc DESIGN=uspas` | `llrf_shell` alone (Yosys, `cdc_snitch`), BAD 0 |
| LEMP interlock | `make -C designs/lemp/interlock interlock_wrapper_cdc.txt` | `interlock_wrapper` alone, BAD 0 |
| Top (Yosys) | `make -C designs/<design>/marble topsim_cdc_check` | the topsim frame: shell, BSP, SoC and glue, BAD 0 |
| Vivado | `make -C designs/<design>/marble cdc_check` (after the build) | `report_cdc` of the routed design, with the waivers of `platform/marble_zest/synth/cdc_waivers.tcl`, against `designs/<design>/marble/cdc_baseline.json`: fails on a Critical count above it; `make cdc_baseline` records a new one |


### 6. Hardware Deployment & Testing (LEEP)
```bash
cd designs/uspas/marble

# Program FPGA over OpenOCD (set MARBLE_SERIAL to the board's serial number)
make system_config MARBLE_SERIAL=61

# Test Ethernet, the git ID and the system self-test via LEEP (IP 192.168.19.<SERIAL>);
# each check retries up to SYSTEM_TEST_TIMEOUT s (60), so no wait after system_config.
# Without make: python -m uspas_llrf.tools.system_test <IP> --git-id <hash> [--console <tty>]
make system_test MARBLE_SERIAL=61

# Post-boot firmware check over the USB UART console (answers '?' with this commit's GIT_REV_ID)
make system_console_test MARBLE_SERIAL=61

# Direct LEEP CLI access
.venv/bin/leep leep://192.168.19.61:803 list
.venv/bin/leep leep://192.168.19.61:803 reg <reg_name>
.venv/bin/leep leep://192.168.19.61:803 reg <reg_name>=<val>

# SoC console on the Marble's USB UART (115200 baud, exit with Ctrl+])
make console MARBLE_SERIAL=61
```

**SoC console and reset.** The Marble's USB UART RTS line drives the SoC reset: the top level resets the SoC on its release (`UART_CTS` edge, `platform/marble_zest/marble_zest_mid.vh`). By default Linux releases RTS when a program closes the port ("hang up on close"), so quitting a terminal such as `pyserial-miniterm` reboots the SoC. `make console` turns this off with `stty -F <port> -hupcl` before starting miniterm. To make it the default for any terminal program, install the udev rules once per host. They also let members of the `plugdev` group use the Marble's FTDI device (JTAG for `make system_config`, and the console) without root:

```bash
sudo cp doc/udev/99-marble-console.rules /etc/udev/rules.d/
sudo udevadm control --reload   # applies when the Marble's USB port next appears
```

Add yourself to the group with `sudo usermod -aG plugdev $USER` (log in again to apply). Without the rules, run `stty -F /dev/serial/by-id/usb-LBNL_Marble_<6-digit serial>-if02-port0 -hupcl` once after each power cycle or USB re-plug.

---

## High-Level Architecture & Codebase Structure

This repository contains the digital Low-Level RF (LLRF) firmware/gateware suite targeting the LBNL **Marble** FPGA carrier (Kintex-7) and **Zest** digitizer (FMC board).

```
uspas_llrf/
├── submodules/bedrock/        # LBNL Bedrock gateware library (localbus, CORDIC, badger Ethernet, RISC-V PicoRV32)
├── pyproject.toml             # Python distribution uspas_llrf_core (step 19d): numpy and scipy; extras [test], [dev]
├── setup.py                   # Wheel build hook: copies the manifest's RTL and bedrock files into the package
├── uspas_llrf_core/           # The portable core's Python package (lazy imports: no cost until used)
│   ├── regmap.py, regdecl.py  # The shell's register map (the one source of register facts) and the declaration machinery
│   ├── model/                 # DSP, core and shell models (dsp.py, llrf_dsp.py: LLRFLoop, llrf_core.py: LLRFCore, llrf_shell.py, plant.py, pulse_modulator.py, slow_bridge.py, axis.py), used in cocotb and the app
│   ├── utils.py               # dsp_config, cav_config and numeric helpers (wrap_phase, clip_int, to_signed)
│   ├── sources.py             # The core's file manifest: what the wheel ships and `gen` copies, in compile order
│   ├── gen.py, __main__.py    # `uspas-llrf-core gen`: an IP directory for a guest (llrf_core_ip.v, .f, .core, gen/, C header)
│   ├── config.py, paths.py    # `uspas-llrf-core config`: where the installed core's RTL and package are (the designs' build asks it)
│   ├── tb/                    # The core's testbench (TB_llrf_core, AXI4-Lite master), its tests on llrf_core_ip and `uspas-llrf-core test` (runner.py); shipped
│   ├── c_header.py            # C header of a register map's addresses (also the SoC build's localbus_address_map.py)
│   ├── designs/               # Sample register-map configurations for gen (core_only.py: the core-only map)
│   ├── checks.py              # Register-map checks (allocation, readback windows, cfg structs against the RTL packages), for the core's tests and the designs'
│   ├── tests/                 # The core's tests, on its own paths: register maps (base, core-only), generator, manifest, config (test_regmap, test_gen, test_sources, test_config)
│   └── settings.json          # Pre-defined facility LLRF DSP configuration parameters
├── app/                       # Python distribution uspas_llrf (not published), on uspas_llrf_core
│   └── uspas_llrf/            # The app package; re-exports the core's names (from uspas_llrf import LLRFShell)
│       ├── app/               # LLRFApp (app.py), the Dash GUI (dash.py), BSP readout (bsp.py)
│       ├── tools/             # Hardware utilities: system_test.py, marble_console.py, ci_bitfiles.py (CI bitstreams), RF synth and EVG control
│       ├── tests/             # The Marble shell's testbench (test_llrf_shell.py: TB_llrf_shell, on the core's TB_llrf_core); the designs' maps against _baseline/ (test_design_maps.py) and the core's manifest against their source lists (test_design_sources.py)
│       └── utils.py           # Analysis and plotting helpers for the notebooks (calc_ps, plot_*, fit_sine)
├── designs/                   # Facility designs: shell selection (SHELL_SRC), register map extensions, testbenches
│   ├── rules.mk               # Make rules shared by the designs (register file generation, source list, shell lint)
│   ├── README.md              # Detailed overview of design variants, frequency configuration matrix, chassis I/O
│   ├── <design>/              # design.py, README, tb/ (platform-independent: the core's configuration)
│   │   └── marble/            # Its Marble+Zest build: Makefile, design_mid.vh (chassis I/O), design.xdc, cdc_baseline.json
│   │       └── soc/           # Its firmware: design.mk, settings_design.h, init_zest.c, init_marble.c
│   └── lemp/, alsu/           # LEMP: its own shell (llrf_shell.sv), design_pkg.sv, interlock/; ALSU: design_pkg.sv (permits, ARC detectors)
├── rtl/                       # Portable RTL (plan 14d; what uspas_llrf_core ships, step 19; the designs compile it from the installed core, step 21b)
│   ├── localbus/              # Localbus RTL shared by the shell, the BSP and the SoC: request types (localbus_pkg.sv), clock-domain copies (lb_xdomain.sv), readback mux (lb_rd_mux.sv), AXI4-Lite bridge for a guest without a localbus master (axil_lb_bridge.sv)
│   ├── dsp/                   # Verilog DSP primitives: dds, ddc/noniq_ddc, dac_duc, interpolator, pi_scalar, dsp_core (baseband PI feedback), pulse_gen, cic_timing, sig_buf, slow_bridge_shell; the AXI-Stream adapters for several samples per beat (RFSoC): axis_averager, axis_interpolator
│   ├── core/                  # llrf_core, its packages and blocks: loops/loop_ctrl, diag/cic_waves, monitor_inlk, arc_inlk
│   ├── frontend/              # Baseband in and out of the core: rx_chain, tx_chain (Zest IF)
│   ├── dir_list.mk            # The core's paths (its bedrock, rtl/, uspas_llrf_core/), for its unit tests and the examples
│   └── tests/                 # Cocotb unit tests, one directory per unit, and their cocotb rules (cocotb_inc.mk, core_cfg.mk)
├── examples/                  # Teaching examples (USPAS): llrf_loop/ (one IF channel through the loop), bpm/
├── platform/marble_zest/      # The Marble+Zest platform (plan 14g): marble_zest_top.sv, marble_zest_mid.vh, top_rules.mk; the base shell llrf_shell.sv and its design_pkg.sv
│   ├── tests/                 # The design testbenches' cocotb rules (cocotb_inc.mk, core_cfg.mk), llrf_shell/ (the base shell's TB wrapper), llrf_shell_cdc/ (CDC skin)
│   ├── synth/, lint/, topsim/, hw/   # The board-level tasks: Vivado and its CDC waivers, lint, topsim, programming
│   ├── bsp/                   # Marble board support package (Local Bus, Packet Badger UDP/Ethernet, EVR timing, MMC)
│   └── soc/                   # PicoRV32 RISC-V soft-core SoC (system.sv, firmware, llrf/ boot registers, sim/, top_sim/, synth/)
└── doc/                       # System documentation and Jupyter demonstration notebooks
```

### Key Architectural Concepts:
1. **IQ Convention**: Signals use positive carrier frequency: $y(t) = \Re((I + jQ) e^{j\omega t}) = I\cos(\omega t) - Q\sin(\omega t)$.
2. **Clocking Structure**:
   - $f_{\text{dac\_clk}} = 2 f_{\text{adc\_clk}} = 2 f_{\text{dsp\_clk}}$
   - The reference clock feeds a clock distributor (LMK01801) driving ADCs (AD9653) and DACs (AD9781).
3. **Control Interface**: Registers and circular buffers are memory-mapped through LBNL Local Bus and exposed over Ethernet UDP using LBNL Packet Badger and the `leep` Python library/CLI.
4. **Facility Configurations & Entry Key**:
   - The top-level entry key for synthesis and build configuration is `DESIGN` (`uspas`, `alsu`, `lemp`, `awa`, `pip-ii`).
   - `DESIGN` automatically maps to `FSET` (`USPAS`, `ALSU`, `LEMP`, `AWA`) in `settings.mk` and `uspas_llrf_core/settings.json`.
5. **LLRF Shell**:
   - Every design but LEMP uses the base SystemVerilog shell `platform/marble_zest/llrf_shell.sv` (the default `SHELL_SRC` in `designs/rules.mk`; LEMP sets its own in its Makefile): shared blocks in `rtl/core/` and `rtl/frontend/` (`rx_chain`, `diag`, `loops` with the amplitude and phase modulation tables and the sinusoid, `tx_chain`) and the register file generated from `uspas_llrf_core/regmap.py` (a design's `design.py` may extend it, and selects the platform blocks its shell has, `PLATFORM`, and the raw ADC buffers, `RAW_ADC_BUF`; LEMP sets 1k signal buffers and has no `timing_core`). The build also generates the core's configuration package, `_gen/llrf_core_cfg_pkg.sv` (channel counts, raw ADC buffers), which `llrf_core_pkg.sv` imports; the unit tests generate it from the base map (`rtl/tests/core_cfg.mk`).
   - The shell's ports are typed (`localbus_pkg`, `llrf_core_pkg`, `llrf_shell_pkg`); a design's own I/O goes through `design_in`/`design_out`, typed by its `design_pkg` (ALSU: the external permits and ARC detectors; LEMP: interlock, SSSB, PMOD triggers, EVR events).
   - A design's chassis I/O (the external trigger pin, PMOD outputs) is in `designs/<design>/marble/design_mid.vh`; see `designs/README.md`, Chassis I/O.
   - Unified cocotb testbench `uspas_llrf.tests.test_llrf_shell.TB_llrf_shell` verifies all designs in `designs/<design>/tb/llrf_shell/`, including the shell-level pulse modulation test.
   - Roadmap (`doc/llrf_shell_unification_plan.md`): step 19, the portable LLRF core (`rtl/` and the register map as a package other platforms, such as RFSoC, install).
   - Front-ends for such a guest (step 19c): `rtl/localbus/axil_lb_bridge.sv` puts the core's localbus segment behind AXI4-Lite. It holds each read for the read delay of 3, spaces writes 8 `lb_clk` cycles apart for the clock-domain copies, and before a read of the dsp status bank's slot 0 (`evr_live_ts_lo`, `MAP_DSP_STATUS_ADDR`) it prefills the bank, so software reads slot 0 first to take a consistent snapshot of the bank. `rtl/dsp/axis_averager.sv` and `axis_interpolator.sv` turn several samples per AXI-Stream beat into the core's one per clock and back (I/Q interleaved); `uspas_llrf_core/model/axis.py` models them bit for bit.
6. **Analog Frontend TX Spectral Flip**: Supports `tx_afe_spectral_flip` XORed with `duc_spectral_flip` for hardware RF mixing polarity compensation.
