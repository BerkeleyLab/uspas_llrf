"""`uspas-llrf-core gen`: an IP directory for a guest (plan §2.10, step 19d).

From a register-map configuration (a design file, see designs/) it writes:

- rtl/: the core's sources (sources.py), copied from the package (a wheel)
  or from this repository's rtl/ (an editable install);
- bedrock/: bedrock's files the core uses and its LICENSE.md, from the
  package, from a repository checkout's submodule, or from --bedrock (the
  guest's own bedrock; the files that differ from the shipped ones are
  listed);
- cordicg_b22.v, generated with that bedrock's cordicgx.py;
- gen/: the register map's outputs (regmap.py): the configuration and
  register-map packages, the register file and llrf_shell.json, with a
  __metadata__ entry (generator, version, arguments, the design's sha256);
- llrf_core_ip.v: a Verilog-2001 top over rtl/core/llrf_core_flat.sv with
  literal widths and one port per channel (a block design takes it as a
  module reference); the bus (AXI4-Lite or localbus) and the signal I/O
  (baseband or AXI-Stream) are chosen here; its CBUF_AW and SIG_BUF_AW
  default to the map's windows;
- llrf_core_ip.f (paths relative to the directory), llrf_core_ip.core
  (FuseSoC CAPI2) and llrf_regs_addr.h (C header, c_header.py).

With --prefix, every module, package and interface the directory defines,
the top and the copied files included, is renamed with the prefix, so the
IP cannot collide with a guest's own modules of the same names (its
bedrock, say) in one project, and two IPs of different configurations can
sit side by side.

--cbuf-aw sets the circle buffer's depth (2^N words a bank) instead of the
design's (CBUF_AW, default 16): the IP's CBUF_AW and the map's circle_data
window together, so a guest that needs a shorter buffer (fewer block RAMs,
or timing at a faster clock) reads exactly the words it records.

Every generated file starts with a stamp naming the generator, its version
and its arguments.
"""
import argparse
import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from . import c_header, regmap, sources
from .paths import PKG_DIR, bedrock_diff, rtl_root, shipped_bedrock

TOP = 'llrf_core_ip'
GEN_DIR = 'gen'


def version():
    from . import __version__
    return __version__


def resolve_design(design):
    """(path or None, label): a design file, a sample design's name
    (designs/<name>.py), a design's directory or a repository design's name
    (designs/<name>/), or 'base' (the base map)."""
    if design in (None, 'base'):
        return None, 'base'
    p = Path(design)
    if p.is_file():
        return p.resolve(), p.name
    sample = PKG_DIR / 'designs' / f'{design}.py'
    if sample.is_file():
        return sample, design
    if p.is_dir() or (regmap.DESIGNS_DIR / design).is_dir():
        return regmap.design_file(design), p.name
    raise SystemExit(f"unknown design {design!r}: not a file, a sample design "
                     f"({', '.join(sample_designs())}) or a repository design")


def sample_designs():
    return sorted(p.stem for p in (PKG_DIR / 'designs').glob('*.py') if p.stem != '__init__')


def sv_params(text, names):
    """Integer localparams of an SV package, by name."""
    out = {}
    for n in names:
        m = re.search(rf'localparam\s+int\s+{n}\s*=\s*(\d+)\s*;', text)
        if not m:
            raise ValueError(f"localparam {n} not found")
        out[n] = int(m.group(1))
    return out


def widths(rtl):
    """The widths the top needs, from the packages (and regmap.py)."""
    w = sv_params((rtl / 'localbus/localbus_pkg.sv').read_text(), ['LB_DW', 'LB_ADW'])
    w.update(sv_params((rtl / 'core/llrf_core_pkg.sv').read_text(), ['DW', 'DWBB']))
    w.update(N_ADC=regmap.N_ADC, N_DRIVE=regmap.N_DRIVE)
    return w


def file_list():
    """[(path in the IP directory, (root key, path under it))] in compile
    order: the SV packages and modules, the top, the Verilog library."""
    out = []
    for f in sources.CORE_SV + sources.FRONTEND_SV + sources.IP_SV:
        if f.startswith('gen:'):
            out.append((f'{GEN_DIR}/{f[4:]}', ('gen', None)))
        else:
            out.append((f'rtl/{f}', ('rtl', f)))
    out.append((f'{TOP}.v', ('top', None)))
    out += [(f'rtl/{f}', ('rtl', f)) for f in sources.RTL_V]
    out += [(f'bedrock/{f}', ('bedrock', f)) for f in sources.BEDROCK_V]
    out.append((sources.CORDIC, ('cordic', None)))
    return out


def top_v(cfg, w, stamp):
    """llrf_core_ip.v: Verilog-2001, literal widths, one port per channel,
    Vivado interface attributes (clock and reset association)."""
    axil, axis, n_in = cfg['bus'] == 'axil', cfg['io'] == 'axis', cfg['n_in']
    nd, dw, dwbb, raw = w['N_DRIVE'], w['DW'], w['DWBB'], cfg['raw_adc_buf']
    ports, conn = [], []

    def port(d, name, width=1, attrs=()):
        rng = f'[{width - 1}:0] ' if width > 1 else ''
        ports.append(''.join(f'    (* {a} *)\n' for a in attrs) + f'    {d} wire {rng}{name}')

    busif = []
    if axis:
        busif = [f's_axis_rx{k}_{c}' for k in range(n_in) for c in 'iq'] + [f'm_axis_drive{n}' for n in range(nd)]
    lb_attrs = ['X_INTERFACE_INFO = "xilinx.com:signal:clock:1.0 lb_clk CLK"']
    if axil:
        lb_attrs.append('X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF s_axi, ASSOCIATED_RESET s_axi_aresetn"')
    port('input', 'lb_clk', attrs=lb_attrs)
    aw = cfg['axi_aw']
    if axil:
        port('input', 's_axi_aresetn', attrs=['X_INTERFACE_INFO = "xilinx.com:signal:reset:1.0 s_axi_aresetn RST"',
                                              'X_INTERFACE_PARAMETER = "POLARITY ACTIVE_LOW"'])
        for d, n, wd in (('input', 'awaddr', aw), ('input', 'awvalid', 1), ('output', 'awready', 1),
                         ('input', 'wdata', w['LB_DW']), ('input', 'wstrb', w['LB_DW'] // 8),
                         ('input', 'wvalid', 1), ('output', 'wready', 1), ('output', 'bresp', 2),
                         ('output', 'bvalid', 1), ('input', 'bready', 1), ('input', 'araddr', aw),
                         ('input', 'arvalid', 1), ('output', 'arready', 1), ('output', 'rdata', w['LB_DW']),
                         ('output', 'rresp', 2), ('output', 'rvalid', 1), ('input', 'rready', 1)):
            port(d, f's_axi_{n}', wd)
            conn.append(f'.s_axi_{n}(s_axi_{n})')
        conn.append('.s_axi_aresetn(s_axi_aresetn)')
        conn += [f'.lb_{n}(1\'b0)' for n in ('write', 'read', 'rvalid', 'prefill')]
        conn += ['.lb_addr({%d{1\'b0}})' % w['LB_ADW'], '.lb_wdata({%d{1\'b0}})' % w['LB_DW'], '.lb_rdata()']
    else:
        for n in ('write', 'read', 'rvalid', 'prefill'):
            port('input', f'lb_{n}')
            conn.append(f'.lb_{n}(lb_{n})')
        port('input', 'lb_addr', w['LB_ADW'])
        port('input', 'lb_wdata', w['LB_DW'])
        port('output', 'lb_rdata', w['LB_DW'])
        conn += ['.lb_addr(lb_addr)', '.lb_wdata(lb_wdata)', '.lb_rdata(lb_rdata)', ".s_axi_aresetn(1'b0)"]
        for n, wd in (('awaddr', aw), ('awvalid', 1), ('wdata', w['LB_DW']), ('wstrb', w['LB_DW'] // 8),
                      ('wvalid', 1), ('bready', 1), ('araddr', aw), ('arvalid', 1), ('rready', 1)):
            conn.append(f".s_axi_{n}({{{wd}{{1'b0}}}})")
        conn += [f'.s_axi_{n}()' for n in ('awready', 'wready', 'bresp', 'bvalid', 'arready', 'rdata', 'rresp',
                                           'rvalid')]

    dsp_attrs = ['X_INTERFACE_INFO = "xilinx.com:signal:clock:1.0 dsp_clk CLK"']
    if busif:
        dsp_attrs.append(f'X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF {":".join(busif)}"')
    port('input', 'dsp_clk', attrs=dsp_attrs)

    def cat(names):  # channel 0 in the low bits
        return '{' + ', '.join(reversed(names)) + '}'

    zero_in = "{%d{1'b0}}"
    if axis:
        for k in range(n_in):
            for c in 'iq':
                port('input', f's_axis_rx{k}_{c}_tdata', cfg['samp_in'] * dw)
                port('input', f's_axis_rx{k}_{c}_tvalid')
                port('output', f's_axis_rx{k}_{c}_tready')
        for n in range(nd):
            port('output', f'm_axis_drive{n}_tdata', cfg['samp_out'] * dw)
            port('output', f'm_axis_drive{n}_tvalid')
            port('input', f'm_axis_drive{n}_tready')
        for c in 'iq':
            for s in ('tdata', 'tvalid', 'tready'):
                conn.append(f'.s_axis_{c}_{s}({cat([f"s_axis_rx{k}_{c}_{s}" for k in range(n_in)])})')
        for s in ('tdata', 'tvalid', 'tready'):
            conn.append(f'.m_axis_{s}({cat([f"m_axis_drive{n}_{s}" for n in range(nd)])})')
        conn += ['.bb_i(' + zero_in % (n_in * dwbb) + ')', '.bb_q(' + zero_in % (n_in * dwbb) + ')',
                 '.drive_i()', '.drive_q()']
    else:
        for k in range(n_in):
            port('input', f'rx{k}_i', dwbb)
            port('input', f'rx{k}_q', dwbb)
        for n in range(nd):
            port('output', f'drive{n}_i', dwbb)
            port('output', f'drive{n}_q', dwbb)
        for c in 'iq':
            conn.append(f'.bb_{c}({cat([f"rx{k}_{c}" for k in range(n_in)])})')
            conn.append(f'.drive_{c}({cat([f"drive{n}_{c}" for n in range(nd)])})')
            conn += [f'.s_axis_{c}_tdata(' + zero_in % (n_in * cfg['samp_in'] * dw) + ')',
                     f'.s_axis_{c}_tvalid(' + zero_in % n_in + ')', f'.s_axis_{c}_tready()']
        conn += ['.m_axis_tdata()', '.m_axis_tvalid()', '.m_axis_tready(' + zero_in % nd + ')']
    if raw:
        for k in range(n_in):
            port('input', f'adc{k}', dw)
        conn.append(f'.adc({cat([f"adc{k}" for k in range(n_in)])})')
    else:
        conn.append('.adc(' + zero_in % (n_in * dw) + ')')

    for d, n, wd in (('input', 'ext_trigger', 1), ('input', 'evr_trig', 1), ('input', 'evr_timestamp', 64),
                     ('output', 'wave_trig', 1), ('input', 'drive_permit', 1), ('input', 'slow_permit', 1),
                     ('input', 'arc_permit', 3), ('output', 'fast_permit', 1), ('output', 'drive_enable', nd),
                     ('output', 'hpa_permit', 1), ('output', 'arc_test', 3), ('output', 'arc_reset', 1),
                     ('input', 'drive_arm', nd), ('output', 'pulse_dval', nd)):
        port(d, n, wd)
        conn.append(f'.{n}({n})')
    conn += ['.lb_clk(lb_clk)', '.dsp_clk(dsp_clk)']

    params = ['.CBUF_AW(CBUF_AW)', '.SIG_BUF_AW(SIG_BUF_AW)', '.LB_RD_PIPE(LB_RD_PIPE)',
              f'.BUS_AXIL({int(axil)})', f'.AXI_AW({aw})', f'.N_IN({n_in})', f'.AXIS({int(axis)})',
              f".SAMP_IN({cfg['samp_in']})", f".SAMP_OUT({cfg['samp_out']})"]
    plist = ',\n'.join(ports)
    return (f"{stamp}`default_nettype none\n\n"
            f"// llrf_core for a guest: {'AXI4-Lite' if axil else 'localbus'} register bus on lb_clk; "
            f"{n_in} receive channel(s) and {nd} drive(s) on dsp_clk, "
            f"{'AXI-Stream' if axis else 'baseband'}. See rtl/core/llrf_core_flat.sv.\n"
            f"module {TOP} #(\n"
            f"    parameter integer CBUF_AW = {cfg['cbuf_aw']},\n"
            f"    parameter integer SIG_BUF_AW = {cfg['sig_buf_aw']},\n"
            f"    parameter integer LB_RD_PIPE = 1  // read cycles the readback adds (D46): "
            f"{'internal' if axil else 'the localbus master holds lb_read 3 + LB_RD_PIPE cycles'}\n"
            f") (\n{plist}\n);\n\n"
            f"llrf_core_flat #(\n    " + ',\n    '.join(params) + "\n) flat (\n    "
            + ',\n    '.join(sorted(conn)) + "\n);\n\nendmodule\n\n`default_nettype wire\n")


DEF_RE = re.compile(r'^[ \t]*(?:module|package|interface)\s+(?:(?:automatic|static)\s+)?([A-Za-z_]\w*)', re.M)


def prefix_names(texts, prefix):
    """{path: text} with every module, package and interface the texts define
    renamed to prefix + name: the definitions and their end labels, the
    pkg:: references and the instantiations (a name at the start of a
    statement followed by #( or an instance name and its port list).
    Comments and signals that share a name are left alone."""
    names = sorted({n for t in texts.values() for n in DEF_RE.findall(t)}, key=len, reverse=True)
    if not names:
        return dict(texts)
    alt = '|'.join(names)
    subs = [
        (rf'\b((?:module|package|interface)\s+(?:(?:automatic|static)\s+)?)({alt})\b', rf'\g<1>{prefix}\g<2>'),
        (rf'\b(end(?:module|package|interface)\s*:\s*)({alt})\b', rf'\g<1>{prefix}\g<2>'),
        (rf'(?<![\w$.])({alt})(?=\s*::)', rf'{prefix}\g<1>'),
        (rf'^([ \t]*)({alt})(?=\s*(?:#|[A-Za-z_]\w*\s*(?:\[[^\]]*\]\s*)?\())', rf'\g<1>{prefix}\g<2>'),
    ]
    out = {}
    for path, t in texts.items():
        for pat, rep in subs:
            t = re.sub(pat, rep, t, flags=re.M)
        out[path] = t
    return out


def core_file(files, stamp_text, ver, top=TOP):
    """llrf_core_ip.core: FuseSoC CAPI2, the files relative to it."""
    sv = [p for p, _ in files if p.endswith('.sv')]
    v = [p for p, _ in files if p.endswith('.v')]
    lines = ['CAPI=2:', stamp_text.replace('//', '#'), f'name: lbl:uspas_llrf:{TOP}:{ver}',
             'description: llrf_core for a guest (uspas-llrf-core gen)', 'filesets:',
             '  rtl:', '    files:', *(f'      - {p}' for p in sv), '    file_type: systemVerilogSource',
             '  lib:', '    files:', *(f'      - {p}' for p in v), '    file_type: verilogSource',
             '  waivers:', '    files:', f'      - rtl/{sources.LINT_WAIVERS}', '    file_type: vlt',
             'targets:', '  default:', '    filesets: [rtl, lib]', f'    toplevel: {top}',
             '  lint:', '    default_tool: verilator', '    filesets: [waivers, rtl, lib]', f'    toplevel: {top}',
             '    tools:', '      verilator:', '        mode: lint-only',
             '        verilator_options: [-Wno-TIMESCALEMOD, -Wno-PINCONNECTEMPTY, -Wno-fatal]', '']
    return '\n'.join(lines)


def generate(design=None, bus='axil', io='plain', n_in=None, samp_in=2, samp_out=4,
             bedrock=None, outdir='llrf_core_ip', force=False, argv=None, prefix='', cbuf_aw=None):
    """Write the IP directory; returns its __metadata__."""
    out = Path(outdir)
    if out.exists() and any(out.iterdir()) and not force:
        raise SystemExit(f"{out} is not empty (--force to overwrite)")
    rtl = rtl_root()
    shipped = shipped_bedrock()
    src_bedrock = Path(bedrock).resolve() if bedrock else shipped
    if src_bedrock is None:
        raise SystemExit("no bedrock shipped with this installation: give --bedrock")
    missing = [f for f in sources.BEDROCK_V + [sources.CORDIC_GEN] if not (src_bedrock / f).exists()]
    if missing:
        raise SystemExit(f"{src_bedrock} lacks {missing}")
    w = widths(rtl)
    n_in = w['N_ADC'] if n_in is None else n_in
    if not 1 <= n_in <= w['N_ADC']:
        raise SystemExit(f"--n-in must be 1 to {w['N_ADC']}")
    if samp_in < 1 or samp_in & (samp_in - 1):
        raise SystemExit("--samp-in must be a power of 2")
    if samp_out < 2 or (samp_out // 2) & (samp_out // 2 - 1) or samp_out % 2:
        raise SystemExit("--samp-out must be twice a power of 2")
    if prefix and not re.fullmatch(r'[A-Za-z_]\w*', prefix):
        raise SystemExit("--prefix must start an identifier: a letter or _, then letters, digits or _")
    if cbuf_aw is not None and not 1 <= cbuf_aw <= regmap.CBUF_MAX_AW:
        raise SystemExit(f"--cbuf-aw must be 1 to {regmap.CBUF_MAX_AW}")
    dfile, label = resolve_design(design)
    m = regmap.load_map(str(dfile) if dfile else None, cbuf_aw)
    cfg = dict(bus=bus, io=io, n_in=n_in, samp_in=samp_in, samp_out=samp_out,
               axi_aw=w['LB_ADW'] + 2, raw_adc_buf=m.raw_adc_buf, sig_buf_aw=m.sig_buf_aw, cbuf_aw=m.cbuf_aw)
    ver = version()
    cmd = 'uspas-llrf-core gen ' + shlex.join(argv if argv is not None else
                                              ['--design', label, '--bus', bus, '--io', io])
    stamp = f"// Generated by uspas-llrf-core {ver}: {cmd}\n// Do not edit.\n"
    diff = []
    if bedrock and shipped:
        diff = bedrock_diff(src_bedrock)
    meta = {'generator': 'uspas-llrf-core gen', 'version': ver, 'command': cmd, 'design': label,
            'design_sha256': hashlib.sha256(dfile.read_bytes()).hexdigest() if dfile else None,
            'config': cfg, 'prefix': prefix,
            'bedrock': {'source': str(src_bedrock) if bedrock else 'shipped', 'differs_from_shipped': diff}}

    for d in ('rtl', 'bedrock', GEN_DIR):
        shutil.rmtree(out / d, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    files = file_list()
    for path, (root, rel) in files:
        if root in ('rtl', 'bedrock'):
            (out / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile((rtl if root == 'rtl' else src_bedrock) / rel, out / path)
    shutil.copyfile(rtl / sources.LINT_WAIVERS, out / 'rtl' / sources.LINT_WAIVERS)
    shutil.copyfile(src_bedrock / sources.BEDROCK_LICENSE, out / 'bedrock' / sources.BEDROCK_LICENSE)
    subprocess.run([sys.executable, str(src_bedrock / sources.CORDIC_GEN), str(sources.CORDIC_STAGES),
                    str(out / sources.CORDIC)], check=True, stdout=subprocess.DEVNULL)
    regmap.write_outputs(m, label, out / GEN_DIR, stamp=stamp, metadata=meta)
    (out / f'{TOP}.v').write_text(top_v(cfg, w, stamp))
    if prefix:
        hdl = [p for p, _ in files if p.endswith(('.v', '.sv'))]
        for p, t in prefix_names({p: (out / p).read_text() for p in hdl}, prefix).items():
            (out / p).write_text(t)
    (out / f'{TOP}.f').write_text(stamp.replace('//', '#') + f'+incdir+{GEN_DIR}\n'
                                  + ''.join(f'{p}\n' for p, _ in files))
    (out / f'{TOP}.core').write_text(core_file(files, stamp, ver, prefix + TOP))
    regs = json.loads((out / GEN_DIR / sources.GEN_JSON).read_text())
    (out / 'llrf_regs_addr.h').write_text(
        c_header.generate_header(sources.GEN_JSON, 'llrf_regs_addr.h', regs, tool='uspas-llrf-core gen',
                                 stamp=stamp))
    return meta


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    p = argparse.ArgumentParser(prog='uspas-llrf-core gen', description=(__doc__ or '').split('\n\n')[0])
    p.add_argument('--design', default='core_only',
                   help=f"design file, sample design ({', '.join(sample_designs())}), repository design, "
                        "or base (default: core_only)")
    p.add_argument('--bus', choices=['axil', 'lb'], default='axil', help='register bus (default: axil)')
    p.add_argument('--io', choices=['plain', 'axis'], default='plain',
                   help='signal I/O: baseband, or AXI-Stream through the adapters (default: plain)')
    p.add_argument('--n-in', type=int, help='receive channels (default: all)')
    p.add_argument('--samp-in', type=int, default=2, help='AXI-Stream samples per beat in (default: 2)')
    p.add_argument('--samp-out', type=int, default=4,
                   help='AXI-Stream samples per beat out, I/Q interleaved (default: 4)')
    p.add_argument('--cbuf-aw', type=int,
                   help="circle buffer depth, 2^N words a bank: the IP's CBUF_AW and the map's circle_data window "
                        "(default: the design's, 16)")
    p.add_argument('--bedrock', help="the guest's bedrock checkout (default: the shipped files)")
    p.add_argument('--prefix', default='',
                   help='prefix for every module and package name in the IP, the top included (default: none)')
    p.add_argument('-o', '--outdir', default=TOP, help=f'output directory (default: {TOP})')
    p.add_argument('-f', '--force', action='store_true', help='write into a non-empty directory')
    a = p.parse_args(argv)
    # the stamp: the arguments that shape the IP (not where it is written)
    stamp_argv, skip = [], False
    for x in argv:
        if skip or x in ('-f', '--force'):
            skip = False
            continue
        if x in ('-o', '--outdir'):
            skip = True
            continue
        if not x.startswith(('-o', '--outdir=')):
            stamp_argv.append(x)
    meta = generate(a.design, a.bus, a.io, a.n_in, a.samp_in, a.samp_out, a.bedrock, a.outdir,
                    a.force, stamp_argv, a.prefix, a.cbuf_aw)
    print(f"{a.outdir}: {a.prefix}{TOP} ({meta['design']}, {a.bus}, {a.io})")
    for f in meta['bedrock']['differs_from_shipped']:
        print(f"  bedrock/{f} differs from the shipped file")
