# USPAS LLRF System Design

[[_TOC_]]

## Architecture

### System Architecture

![architecture](./fig/architect.drawio.svg)

### Layers

The system is built in three layers, in two repositories:

| Layer | Where | What |
|---|---|---|
| The core | [uspas-llrf-core](https://github.com/BerkeleyLab/uspas_llrf_core) (`pip install uspas-llrf-core`) | Portable: the LLRF DSP (DDS, DDC, DUC, the PI loops with their pulse modulation and feed-forward tables, the waveform recorders, the interlocks), the register map (`regmap.py`, the one source of register facts), the numerical models and the IP generator. Documented in the [core's doc](https://github.com/BerkeleyLab/uspas_llrf_core/blob/main/doc/README.md). |
| The shell | [platform/marble_zest/llrf_shell.sv](../platform/marble_zest/llrf_shell.sv), [designs/](../designs/README.md) | The Marble+Zest shell around the core: the IF front end (`rx_chain`, `tx_chain`), the timing and triggers, the DAC drive mux, the design's permits and register extensions. Each design (`uspas`, `alsu`, `lemp`, `awa`, `pip-ii`) selects the base shell or its own and extends the register map in its `design.py`. |
| The platform | [platform/marble_zest/](../platform/marble_zest) | The board: the top level, the board support package, the PicoRV32 SoC and its firmware, synthesis, lint, CDC and topsim. |

The software (the Python app, the EPICS IOC) reads the same register map the RTL is generated from. The core and the shell blocks are also used on other platforms, such as the [RFSoC based LLRF system at ALS](https://arxiv.org/abs/2510.13192) and the guests that install the core. The designs find the installed core through `uspas-llrf-core config` ([dir_list.mk](../dir_list.mk)).

The tasks of any LLRF system (measure the RF signal, control with feedback and feed-forward, drive the RF signal, trigger and interlock) and the DSP architecture are described in the [core's doc](https://github.com/BerkeleyLab/uspas_llrf_core/blob/main/doc/README.md#dsp-architecture).


## Development tools

As part of the full-stack open source firmware development in Berkeley Lab, we leverage a collection of open source tools including:

* [Icarus Verilog](https://github.com/steveicarus/iverilog): tested version v12.0.
* [Verilator](https://github.com/verilator/verilator): tested version 5.052.
* [cocotb](https://github.com/cocotb/cocotb): tested version 2.1.0.
* [yosys](https://github.com/YosysHQ/yosys), with Bedrock's `cdc_snitch` for the clock domain crossing checks.
* [sv2v](https://github.com/zachjs/sv2v): tested version 0.0.12, which converts the SystemVerilog sources for Yosys.

and Jupyter notebooks for demonstration and documentation.

* For `conda` users, a python virtual environment can be created as:

  ```bash
  conda create -n uspas_llrf python=3.13
  conda activate uspas_llrf
  pip install -e .  # the app and the core (uspas-llrf-core, from PyPI)
  ```

* All tools are native to Debian [Trixie](https://www.debian.org/releases/trixie/), where we used it in the `gitlab` Continuous Integration, as defined [.gitlab-ci.yml](../.gitlab-ci.yml), including steps of:
  * Coding style sanity checking using `flake8`;
  * Verilator lint of each design's shell and of the board top level;
  * `cocotb` LLRF DSP behavioral verification: the core's unit tests in [rtl/tests](https://github.com/BerkeleyLab/uspas_llrf_core/tree/main/rtl/tests), the teaching examples in [examples](https://github.com/BerkeleyLab/uspas_llrf_core/tree/main/examples) and each design's shell testbench;
  * A Verilator simulation of the whole top level (`topsim`) that boots the firmware and checks it over LEEP;
  * Clock domain crossing validation: Yosys on the shell, the LEMP interlock and the whole top level, and Vivado's `report_cdc` against a baseline per design;
  * Bit-stream synthesize for all supported variants of applications;
  * Hardware in-the-loop testing;


## Firmware and Gateware

### Applications and settings

The following of pre-defined LLRF applications are supported, and their frequency settings are described in [README.md](../README.md).

* `USPAS`: For the USPAS LLRF course.
* `ALSU`: For LBNL ALS-U AR LLRF system.
* `LEMP`: SLAC Linac Electronics Modernization Project
* `AWA`: Argonne AWA facility
* `pip-ii`: Fermilab PIP-II (uses the `AWA` frequency set)

Detailed description of settings:

* LLRF DSP:
  All configurations are contained in [uspas_llrf_core/settings.json](https://github.com/BerkeleyLab/uspas_llrf_core/blob/main/uspas_llrf_core/settings.json) (in the core); [dsp_info.ipynb](dsp_info.ipynb) shows the calibration factors and initialization registers each application gets from it.
* Board Support:
  For each application, customized hardware settings and LLRF configurations can be found in `designs/<design>/marble/soc/` (for example [designs/uspas/marble/soc](../designs/uspas/marble/soc)), where each application's configuration files for FPGA carrier and digitizer (`init_marble.c`, `init_zest.c`) are located.

## System-On-Chip architecture

A RISC-V soft core [PicoRV32](https://github.com/YosysHQ/picorv32) is used for peripheral control, booting and diagnostics.
We leverage the cross-compiler tool and common modules described in Berkeley Lab's [Bedrock](https://github.com/BerkeleyLab/Bedrock/tree/master/soc/picorv32) repository.

The design can be found in [platform/marble_zest/soc](../platform/marble_zest/soc), where:

* Open source RTL simulation:
  See [platform/marble_zest/soc/sim](../platform/marble_zest/soc/sim), for the booting process, using purely icarus verilog.
* Full RTL simulation:
  See [platform/marble_zest/soc/top_sim](../platform/marble_zest/soc/top_sim). This simulation process requires Xilinx vivado command tools like `xvlog` and `xelab`, for building and execution respectively.
  This allows the use of UNISIM models provided by vivado's installation package, for a complete behavioral verification of Xilinx primitives including XADC, ISERDES, etc, which is needed for the development of board support package with LVDS digitizer interface.
* Hardware test: See [platform/marble_zest/soc/synth](../platform/marble_zest/soc/synth), where two functions are implemented:
  * Synthesis: A minimal structured bitstream file containing only the soft core and essential peripherals.
  * Boot-loading: The CPU program memory in the deployed production bitstream can be updated using a boot-loading process thanks to a built-in bootloader.
    This is a well known technique in embedded system designs, and provides flexible and quick iterations for development / troubleshooting.
    Details and examples can be found in [platform/marble_zest/soc/synth/README.md](../platform/marble_zest/soc/synth/README.md).

## Top level synthesize

We use LBNL Bedrock's Makefile based building system to find dependencies and synthesize the bitstream file in `designs/<design>/marble/` (for example [designs/uspas/marble](../designs/uspas/marble)), with shared rules and sources in [platform/marble_zest](../platform/marble_zest). The top level RTL `marble_zest_top.sv` assembles the soft core, board support package and LLRF DSP together; each design's `design_mid.vh` adds its own IP and its chassis I/O (trigger pins, PMODs; see [designs/README.md](../designs/README.md#chassis-io)).

## Board Support Package (BSP)

### FPGA carrier ([Marble](https://github.com/BerkeleyLab/marble))

See [platform/marble_zest/bsp/marble_bsp.sv](../platform/marble_zest/bsp/marble_bsp.sv), which features:

* LBNL local bus control interface;
* LBNL Gigabit Ethernet UDP engine ([Packet Badger](https://github.com/BerkeleyLab/Bedrock/tree/master/badger));
* LBNL 8b10b MRF timing event receiver (EVR);
* LBNL Marble micro-controller (MMC) mail-box interface;
* External trigger logic;

### Digitizer ([Zest](https://github.com/BerkeleyLab/zest))

See [bedrock/board_support/zest_soc](https://github.com/BerkeleyLab/Bedrock/tree/master/board_support/zest_soc).

### Clocking

As shown in the following diagram of the digitizer (Zest) board support,
the clock distribution chip [LMK01801](https://www.ti.com/lit/ds/symlink/lmk01801.pdf?ts=1755208007264&ref_url=https%253A%252F%252Fwww.google.com%252F) receives an external reference clock,
and the outputs of two divider groups drives ADC [AD9563](https://www.analog.com/media/en/technical-documentation/data-sheets/AD9653.pdf) and DAC [AD9781](https://www.analog.com/media/en/technical-documentation/data-sheets/ad9780_9781_9783.pdf) respectively, where the DAC sampling clock is double of the ADC sampling clock, which is the same as the DSP clock.

![zest_clk](./fig/zest_clk.drawio.svg)

$$
    f_\text{dac\_clk} = 2 f_\text{adc\_clk} = 2 f_\text{dsp\_clk}
$$


## LLRF Shell

The shell connects the core to the board. The base shell ([platform/marble_zest/llrf_shell.sv](../platform/marble_zest/llrf_shell.sv)) is used by every design but LEMP, which has its own ([designs/lemp/llrf_shell.sv](../designs/lemp/llrf_shell.sv)) on the same blocks; [designs/README.md](../designs/README.md) lists the variants and what each design adds.

* RTL implementation

  The shell puts a complete chain of digital frequency conversion, with two independent feedback control loops, flexible ADC / DAC channel mapping and independent ADC / DAC IF frequencies, around the core:

  ![llrf_shell](./fig/llrf_shell.drawio.svg)

* Simulation

  See [designs/uspas/tb/llrf_shell](../designs/uspas/tb/llrf_shell).

  A complete instantiation of the shell and its pre-processed application settings is tested under `cocotb` verification through the LBNL [Local Bus](https://github.com/BerkeleyLab/Bedrock/tree/master/localbus) control interface, which include:
  * A test signal driving an ADC channel with known frequency, amplitude and phase, for testing RX path including down-conversion;
  * A looped-back signal from one DAC channel to an ADC channel, for testing TX path including up-conversion;
  * A looped-back signal from the other DAC channel to an ADC channel, for testing feedback loop settings and closed-loop response;
  * CIC filtered waveform acquisition for multi-channel signals including 2 DACs and 10 ADCs, with configurable decimation factors;
  * Wide bandwidth IQ waveform acquisition for each DAC and ADC base-band signal with sample-to-sample resolution;
  * Fast interlock protection logic and RF permit latching;
  * Trigger logic;
  * Pulse modulation by the amplitude and phase tables and the sinusoid, against the model (`PulseModulator`);
  * The snapshot of each loop's sinusoid phase per captured buffer, and the buffer delay;

* Calibration

  The numerical DSP transfer function of each building element in the shell is modeled in the core ([uspas_llrf_core/model](https://github.com/BerkeleyLab/uspas_llrf_core/tree/main/uspas_llrf_core/model), `LLRFShell` in [llrf_shell.py](https://github.com/BerkeleyLab/uspas_llrf_core/blob/main/uspas_llrf_core/model/llrf_shell.py)).

  The DSP models are used in both `cocotb` simulation, and the Python driver in [uspas_llrf/app](../uspas_llrf/app), where the calibration factors are illustrated in the following diagram:

  ![llrf_shell_cal](./fig/llrf_shell_cal.drawio.svg)


## Software

### Python IO

An example python class for packaging the LLRF application, `LLRFApp` ([app.py](../uspas_llrf/app/app.py)), can be found in [uspas_llrf/app](../uspas_llrf/app), where a few Jupyter notebook examples are provided as reference use cases ([doc/demos](demos)). The Marble board's readout is in [bsp.py](../uspas_llrf/app/bsp.py).

### Dash GUI

A web dashboard on top of `LLRFApp` ([dash.py](../uspas_llrf/app/dash.py), "LLRF Live Monitor & Control"): live waveforms and their amplitude and phase, the controls of the two loop controllers, and status panels for the slow data, the RF monitor snapshot, the RF power and arc interlocks, the RF permit and the board support info. Start it against a board with

```bash
python -m uspas_llrf.app.dash --addr 192.168.19.42:803
```

The address is the board's LEEP address, `192.168.19.<MARBLE_SERIAL>:803`. Options: `--host` and `--port` (default 8050) for the web server, `--debug`, and `--bypass-bist` to skip the boot self-test check. The design configuration comes from the bitstream the board runs.

Several browsers can have the dashboard open at once:

- They share the board and its settings. A page shows the settings as they were when it was loaded, so reload it to see what another page has changed, in particular before opening or closing a loop: that writes the setpoints shown on the page.
- A fault record is shown on every open page.
- With triggered waveforms, each record goes to one page first. The others show it at their next refresh, unless a newer one has come.
- Run only one dashboard program per board, and not together with an EPICS IOC: both take the waveforms from the board.

### Command line tool

`ullrf_cli` ([uspas_llrf/cli](../uspas_llrf/cli/__init__.py)) shows a board's status, programs it and sets the Zest reference clock. `pip install -e .` installs it; `ullrf_cli COMMAND --help` lists the options.

| Command | Purpose |
|---|---|
| `ullrf_cli info` | Design, git ID and its commit date (if your checkout has that commit), self-test, clock and NCO frequencies; `--boot-log` adds the CPU's boot log |
| `ullrf_cli rf` | RF amplitudes and phases, CW or pulsed drive |
| `ullrf_cli inlk` | RF power and arc interlocks, thresholds in ADC counts, permits |
| `ullrf_cli loop` | Feedback loops |
| `ullrf_cli timing` | Trigger source, delays and event receiver |
| `ullrf_cli bsp` | Board supplies, clocks and temperatures |
| `ullrf_cli reg dump` | All registers with their values, raw; `reg dump loop0` only those with that text in the name. Arrays: the first 8 entries, `--full` for all |
| `ullrf_cli reg NAME`, `reg NAME=VALUE` | Read or write a register. Arrays: `NAME+OFFSET`, `NAME:COUNT`, `NAME=V0,V1,...` |
| `ullrf_cli console` | The CPU's console, over LEEP, or over the USB cable if the bitstream is older; `--via leep` or `--via uart` chooses. Type a command and Enter: `?` lists them, `exit` leaves. `--send '?'` prints one reply |
| `ullrf_cli fpga target --sn 42` | Save the default board; without options, show it and the Marbles on USB |
| `ullrf_cli fpga program --sn 42 FILE.bit` | Load a bitstream over USB, after asking, then check the board |
| `ullrf_cli fpga ci_bitfile PIPELINE` | Download a CI pipeline's bitstreams (needs a GitLab token) |
| `ullrf_cli util system_test` | Check that the board runs and passed its self-test |
| `ullrf_cli util clock_box --design uspas` | Set a [clock_box](https://betz-engineering.ch/open_hardware/clock_box/) to a design's Zest reference clock; without options, read it |
| `ullrf_cli util erasynth_micro`, `util dual_evg` | ERASynth Micro clock source, event generator |

- **Status commands only read**, so they are safe beside a running IOC or dashboard, and they also work if the self-test failed. `--json` prints JSON.
- **`reg` writes at once**, without asking. It refuses unknown names, read-only registers and values that do not fit, before it writes anything.
- **Which board:** `--sn` or `--ip`, else `$ULLRF_SN` or `$ULLRF_IP`, else the saved default. `fpga program` uses the default only if that board is the only Marble on USB; with several connected, give `--sn`.
- **Serial numbers** are text: six decimal digits, or a hex string such as `0xF104` on newer Marbles. Leading zeros and case don't matter.
- **Address:** it is set in the Marble's microcontroller, over its serial console. By convention it is `192.168.19.<serial number>` for a decimal number up to 254, which the tool assumes; for other boards give `--ip`, or save it once with `ullrf_cli fpga target --sn 0xF104 --ip <address>`.

### EPICS IOC

See LBNL [FEED](https://gitlab.lbl.gov/drivers/FEED).