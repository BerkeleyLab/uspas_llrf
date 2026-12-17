"""`uspas-llrf-core test`: the core's testbench (test_llrf_core.py) on
llrf_core_ip, from the installed package. It generates the IP (AXI4-Lite,
baseband I/O) into the build directory, or takes one that `gen` wrote,
builds it with Verilator through cocotb's runner and runs the tests. The
exit status is non-zero if a test fails."""
import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import gen, sources

TOP = gen.TOP
# small buffers, and a short ARC detector pulse (2**10 dsp_clk cycles; 2**27
# in hardware), whose width test_arc_inlk reads from the environment
PARAMETERS = dict(CBUF_AW=6, SIG_BUF_AW=6)
ARC_INLK_PULSE_CW = 10
BUILD_ARGS = ['--timing', '-Wno-width', '-Wno-pinmissing']


def read_file_list(ip):
    """The IP's .f: (include directories, sources), absolute."""
    incs, srcs = [], []
    for line in (ip / f'{TOP}.f').read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('+incdir+'):
            incs.append(ip / line[len('+incdir+'):])
        else:
            srcs.append(ip / line)
    return incs, srcs


def check_ip(ip):
    """An IP the testbench drives: AXI4-Lite and baseband I/O, all channels."""
    meta = json.loads((ip / gen.GEN_DIR / sources.GEN_JSON).read_text())['__metadata__']
    cfg = meta['config']
    if (cfg['bus'], cfg['io']) != ('axil', 'plain'):
        raise SystemExit(f"{ip}: the testbench needs --bus axil --io plain, not {cfg['bus']}/{cfg['io']}")
    return meta


def run(design='core_only', ip=None, build_dir='llrf_core_tb', sim='verilator', testcase=None,
        waves=False, seed=None):
    """Build and run; returns the number of failed tests."""
    from cocotb_tools.check_results import get_results
    from cocotb_tools.runner import VerilatorControlFile, get_runner

    build_dir = Path(build_dir).resolve()
    dfile, label = gen.resolve_design(design)
    if dfile is None:
        raise SystemExit("the testbench needs a design file (not 'base')")
    if ip is None:
        ip = build_dir / 'ip'
        gen.generate(design, bus='axil', io='plain', outdir=ip, force=True)
    ip = Path(ip).resolve()
    meta = check_ip(ip)
    if meta['design_sha256'] != hashlib.sha256(dfile.read_bytes()).hexdigest():
        raise SystemExit(f"{ip}: its map is from design {meta['design']!r}, not {label!r}: give its --design")
    incs, srcs = read_file_list(ip)
    runner = get_runner(sim)
    runner.build(
        sources=[VerilatorControlFile(ip / 'rtl' / sources.LINT_WAIVERS), *srcs],
        includes=incs, hdl_toplevel=TOP, parameters=PARAMETERS, build_args=BUILD_ARGS,
        defines={'ARC_INLK_PULSE_CW': ARC_INLK_PULSE_CW},
        build_dir=build_dir / 'sim_build', timescale=('1ns', '1ps'), waves=waves)
    results = runner.test(
        test_module='uspas_llrf_core.tb.test_llrf_core', hdl_toplevel=TOP, testcase=testcase,
        test_dir=build_dir, results_xml=str(build_dir / 'results.xml'), waves=waves, seed=seed,
        extra_env={'LLRF_CORE_IP': str(ip), 'LLRF_CORE_DESIGN': str(dfile),
                   'ARC_INLK_PULSE_CW': str(ARC_INLK_PULSE_CW)})
    _, failed = get_results(results)
    cases = ET.parse(results).getroot().iter('testcase')
    ran = [c for c in cases if c.find('skipped') is None]
    print(f"uspas-llrf-core test: {len(ran) - failed}/{len(ran)} passed ({meta['design']}, {ip})")
    return failed


def main(argv=None):
    p = argparse.ArgumentParser(prog='uspas-llrf-core test', description=(__doc__ or '').split('\n\n')[0])
    p.add_argument('--design', default='core_only',
                   help=f"design file or sample design ({', '.join(gen.sample_designs())}) "
                        "of the IP's register map (default: core_only)")
    p.add_argument('--ip', help='an IP directory gen wrote (--bus axil --io plain); default: generate one')
    p.add_argument('-o', '--build-dir', default='llrf_core_tb', help='build directory (default: llrf_core_tb)')
    p.add_argument('--sim', choices=['verilator'], default='verilator', help='simulator (default: verilator)')
    p.add_argument('--testcase', help='run only these tests (comma-separated names)')
    p.add_argument('--seed', type=int, help='random seed')
    p.add_argument('--waves', action='store_true', help='record waveforms')
    a = p.parse_args(argv)
    return 1 if run(a.design, a.ip, a.build_dir, a.sim, a.testcase, a.waves, a.seed) else 0


if __name__ == '__main__':
    sys.exit(main())
