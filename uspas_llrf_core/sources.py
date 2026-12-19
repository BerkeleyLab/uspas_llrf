"""The core's source files (plan §2.10, step 19d): what `uspas-llrf-core gen`
copies into an IP directory and the wheel ships, in compile order.

The lists are the modules that llrf_core and the front-ends elaborate (the
base map and the core-only map elaborate the same ones), and the IF front
ends of the Zest shells with the DSP they use (IF_SV, IF_V: shipped, not
copied into an IP). The Marble shells compile these from the installed core
(designs/rules.mk's list, with RTL_DIR from `uspas-llrf-core config`), and
the EVR receiver and 9 more bedrock files from their own bedrock; that
repository's tests check that the lists cover what its shells take from the
core (app/uspas_llrf/tests/test_design_sources.py). Paths are relative to the repository's rtl/ (RTL), to bedrock's root
(BEDROCK), or name a file the register-map generator writes (GEN).
"""

# generated per configuration by regmap.py, into the IP's gen/
GEN_PKG = ['llrf_core_cfg_pkg.sv', 'llrf_shell_regmap_pkg.sv']
GEN_REGS = 'llrf_shell_regs.sv'
GEN_JSON = 'llrf_shell.json'

# SystemVerilog, in compile order; the generated files take their places
CORE_SV = [
    'localbus/localbus_pkg.sv',
    'gen:llrf_core_cfg_pkg.sv',
    'core/llrf_core_pkg.sv',
    'core/llrf_shell_pkg.sv',
    'gen:llrf_shell_regmap_pkg.sv',
    'core/monitor_inlk.sv',
    'core/arc_inlk.sv',
    'core/loop_ctrl.sv',
    'localbus/lb_xdomain.sv',
    'localbus/lb_rd_mux.sv',
    'core/cic_waves.sv',
    'core/diag.sv',
    'core/loops.sv',
    'gen:llrf_shell_regs.sv',
    'core/llrf_core.sv',
]

# the front-ends for a guest (step 19c): AXI4-Lite and AXI-Stream
FRONTEND_SV = [
    'localbus/axil_lb_bridge.sv',
    'dsp/axis_averager.sv',
    'dsp/axis_interpolator.sv',
]

# llrf_core with flat ports over the front-ends, under the generated IP top
IP_SV = ['core/llrf_core_flat.sv']

# Verilator waivers for the Verilog library (not in the .f: Verilator only)
LINT_WAIVERS = 'core/lint_waivers.vlt'

# the IF front ends of the Zest shells (plan step 21b): the receive and
# transmit chains and the DSP they use, beside the core in the wheel
IF_SV = ['frontend/rx_chain.sv', 'frontend/tx_chain.sv']
IF_V = [f'dsp/{m}.v' for m in ('noniq_ddc', 'interp_xdomain', 'interpolator', 'ddc', 'dac_duc')]

# this repository's Verilog library
RTL_V = [f'dsp/{m}.v' for m in (
    'slow_bridge_shell', 'sig_buf', 'pulse_gen', 'pi_scalar', 'ph_acc_general', 'dsp_core', 'dds', 'cic_timing')]

# bedrock's (BSD 3-clause, its LICENSE.md ships with them)
BEDROCK_V = [f'dsp/{m}.v' for m in (
    'timestamp', 'serialize', 'serializer_multichannel', 'reg_tech_cdc', 'reg_delay', 'minmax', 'flag_xdomain',
    'fchan_subset', 'dpram', 'double_inte_smp', 'doublediff', 'demand_gpt', 'data_xdomain', 'circle_buf',
    'circle_buf_serial', 'cic_wave_recorder', 'cic_multichannel', 'ccfilt')]
BEDROCK_V += ['cordic/cstageg.v', 'cordic/addsubg.v', 'localbus/jit_rad_gateway.v']
BEDROCK_LICENSE = 'LICENSE.md'

# generated from bedrock's cordic/cordicgx.py (22 stages), for dsp_core
CORDIC = 'cordicg_b22.v'
CORDIC_STAGES = 22
CORDIC_GEN = 'cordic/cordicgx.py'

# what the wheel ships (setup.py): of rtl/, and of bedrock
SHIPPED_RTL = [f for f in CORE_SV + FRONTEND_SV + IP_SV + IF_SV + RTL_V + IF_V
               if not f.startswith('gen:')] + [LINT_WAIVERS]
SHIPPED_BEDROCK = BEDROCK_V + [BEDROCK_LICENSE, CORDIC_GEN]
