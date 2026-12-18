"""Register map checks (plan §2.4): the generated llrf_shell.json against the
step-1 baselines, the ALSU Modbus map, the boot-time registers of the model,
the allocator, the SoC address-map header script, the block config
structs and the map's selection (platform blocks, raw ADC buffers)."""
import dataclasses
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from uspas_llrf_core import c_header, regmap

try:
    import tomllib
except ImportError:  # Python < 3.11
    import tomli as tomllib

TOP = Path(__file__).resolve().parents[2]
DESIGNS = ['uspas', 'awa', 'pip-ii', 'alsu', 'lemp']


def build_json(design):
    d = TOP / 'designs' / design
    subprocess.run(['make', '-s', '-C', str(d), f'PYTHON={sys.executable}', 'llrf_shell.json'],
                   check=True, stdout=subprocess.DEVNULL)
    return json.loads((d / 'llrf_shell.json').read_text())


def compat_errors(base, gen, scope=None):
    """Differences in name, data_width, sign and access, apart from
    regmap.RENAMES, regmap.ADDITIONS, regmap.REMOVALS and regmap.WIDTH_CHANGES,
    and the design's COMPAT_REMOVALS, COMPAT_ADDITIONS and COMPAT_CHANGES
    ({name: (data_width, sign)}) from design.py (scope). Addresses and
    addr_width may change (D1, D5)."""
    scope = scope or {}
    removals = set(regmap.REMOVALS) | set(scope.get('COMPAT_REMOVALS', []))
    changes = scope.get('COMPAT_CHANGES', {})
    errors = []
    for k, b in base.items():
        if k in gen:
            if k in changes and (gen[k].get('data_width'), gen[k].get('sign')) == changes[k]:
                continue
            errors += [f"{k}: {f} {b.get(f)} -> {gen[k].get(f)}"
                       for f in ('data_width', 'sign', 'access') if b.get(f) != gen[k].get(f)
                       and not (f == 'data_width' and regmap.WIDTH_CHANGES.get(k) == gen[k].get(f))]
        elif k not in removals and not all(n in gen for n in regmap.RENAMES.get(k, [None])):
            errors.append(f"{k}: missing")
    allowed = set(regmap.ADDITIONS) | set(scope.get('COMPAT_ADDITIONS', []))
    allowed |= {n for new in regmap.RENAMES.values() for n in new}
    errors += [f"{k}: not in the baseline" for k in gen if k not in base and k not in allowed]
    return errors


@pytest.mark.parametrize('design', DESIGNS)
def test_regmap_compat(design):
    """The design's map against its step-1 baseline; LEMP's baseline is the
    LEMP-branch map (2e25cd9), its intended differences are in design.py."""
    base = json.loads((TOP / 'designs' / design / '_baseline' / 'llrf_shell.json').read_text())
    scope = regmap.design_scope(regmap.design_file(design))
    errors = compat_errors(base, build_json(design), scope)
    assert not errors, "\n".join(errors)


def test_modbus_names():
    """Every leep_name in the ALSU Modbus map exists in ALSU's JSON."""
    gen = build_json('alsu')
    with open(TOP / 'designs' / 'alsu' / 'marble' / 'soc' / 'mb_addr_map.toml', 'rb') as f:
        mb = tomllib.load(f)
    missing = [f"{mb_name} = {entry}" for section in mb.values() for mb_name, entry in section.items()
               if entry[0] != 0 and (entry[0] not in gen or entry[1] >= 1 << gen[entry[0]]['addr_width'])]
    assert not missing, "\n".join(missing)


def design_fset(design):
    """FSET of a design, from settings.mk (FSET_<design> = <FSET>)."""
    for line in (TOP / 'settings.mk').read_text().splitlines():
        m = re.match(rf"FSET_{re.escape(design)}\s*=\s*(\w+)", line)
        if m:
            return m.group(1)
    raise KeyError(design)


@pytest.mark.parametrize('design', DESIGNS)
def test_init_registers(design):
    """The boot-time registers come from the design's register map, and every
    value the model derives from the design's FSET fits its register (the
    LLRFInitRegisters assignments check it)."""
    from uspas_llrf_core.model.llrf_shell import LLRFShell
    from uspas_llrf_core.utils import dsp_config
    model = LLRFShell(dsp_config[design_fset(design)], design=design)
    boot = [r.name for r in model.regs if r.init is not None]
    assert list(dataclasses.asdict(model.init_regs)) == boot


def test_cic_base_period():
    """CIC_BASE_PERIOD must be a multiple of DEN_DDS behind the Zest chain's
    non-IQ down-converter (LLRFShell), not in the core's model, whose input
    is baseband I/Q: a guest such as pynq_llrf sets 40 with DEN_DDS 23."""
    from uspas_llrf_core.model.llrf_core import LLRFCore
    from uspas_llrf_core.model.llrf_shell import LLRFShell
    from uspas_llrf_core.utils import dsp_config
    config = dict(dsp_config['USPAS'], CIC_BASE_PERIOD=40)
    assert LLRFCore(config).init_regs.cic_base_period == 40
    with pytest.raises(ValueError, match="not a multiple of DEN_DDS 23"):
        LLRFShell(config)


def test_init_register_checks():
    regs = regmap.base_regs()
    init = regmap.init_registers(regs)()
    init.chan_keep = 0x3ff
    with pytest.raises(ValueError, match='chan_keep'):
        init.chan_keep = 0x400
    with pytest.raises(ValueError, match='loop0_amp_setpoint'):
        init.loop0_amp_setpoint = -(1 << 17) - 1
    with pytest.raises(ValueError):
        init.wave_trig_sel = 7
    with pytest.raises(AttributeError, match='dsp_reset'):
        init.dsp_reset = 1
    assert init.wave_trig_sel is regmap.WaveTrigSel.Always and init.soft_drive0_enable == init.soft_drive1_enable == 1


@pytest.mark.parametrize('design', DESIGNS)
def test_allocation(design):
    """rw registers are naturally aligned, do not overlap and sit in the mirror."""
    design_py = TOP / 'designs' / design / 'design.py'
    regs = regmap.load_design(design_py if design_py.exists() else None)
    addr, mirror_base, mirror_aw = regmap.allocate(regs)
    assert mirror_base == regmap.RW_BASE
    used = set()
    for r in regs:
        a, size = addr[r.name], 1 << r.aw
        assert a % size == 0, r.name
        assert mirror_base <= a and a + size <= mirror_base + (1 << mirror_aw), r.name
        span = set(range(a, a + size))
        assert not used & span, r.name
        used |= span


def test_address_header():
    """c_header.py (platform/marble_zest/soc/llrf/localbus_address_map.py's
    command line, and uspas-llrf-core gen)."""
    lam = c_header
    regmap_ = {'mon_phs': {'base_addr': '0x10a10', 'addr_width': 4, 'access': 'r', 'data_width': 17},
               'big_buf': {'base_addr': 0x12000, 'addr_width': 12, 'access': 'r', 'data_width': 16},
               'dsp_tag': {'base_addr': 0x11035, 'addr_width': 0, 'access': 'rw', 'data_width': 8},
               '__metadata__': {'version': '0'}}
    names = {name: addr for name, addr, _ in lam.address_defines(regmap_)}
    assert names['MON_PHS'] == names['MON_PHS_0'] == 0x10a10 and names['MON_PHS_15'] == 0x10a1f
    assert names['BIG_BUF'] == 0x12000 and 'BIG_BUF_0' not in names
    assert names['DSP_TAG'] == 0x11035 and len(names) == 19  # no __metadata__
    with pytest.raises(ValueError, match='duplicate'):
        lam.address_defines({**regmap_, 'mon_phs_0': regmap_['dsp_tag']})
    with pytest.raises(ValueError, match='outside'):
        lam.address_defines({'x': {'base_addr': lam.LB_LIMIT, 'addr_width': 0}})


@pytest.mark.parametrize('design', DESIGNS)
def test_readback_windows(design):
    """Every llrf_shell.json entry of the SV shell is inside a readback window
    of the generated mux (windows() also rejects overlapping windows). An
    alias such as LEMP's iq_buf may also cover unmapped space, but of the
    decoded windows only signal buffers, whole (§2.4)."""
    m = regmap.load_map(regmap.design_file(design))
    wins = [(name, base, base + (1 << aw)) for name, base, aw, _ in regmap.windows(m)]
    aliases = {a.name for a in m.aliases}
    for name, e in regmap.shell_json(m).items():
        lo, hi = e['base_addr'], e['base_addr'] + (1 << e['addr_width'])
        hits = [(w, a, b) for w, a, b in wins if a < hi and lo < b]
        if name in aliases and e['addr_width'] > 0 and name.endswith('_buf'):
            for w, a, b in hits:
                assert w.endswith('_buf') and lo <= a and b <= hi, f"{name} covers part of {w}"
            continue
        covered = sum(min(hi, b) - max(lo, a) for _, a, b in hits)
        assert covered == hi - lo, f"{name}: [{lo:#x}, {hi:#x}) not fully decoded"


# --- block config structs: <inst>_cfg_t in llrf_core_pkg.sv, llrf_shell_pkg.sv

CORE_PKG = TOP / 'rtl' / 'core' / 'llrf_core_pkg.sv'
SHELL_PKG = TOP / 'rtl' / 'core' / 'llrf_shell_pkg.sv'


def pkg_text():
    """The generated configuration package (base map), then both packages,
    the core's first (the shell's uses its parameters)."""
    cfg = regmap.core_pkg_sv(regmap.load_map(), 'test')
    return cfg + CORE_PKG.read_text() + SHELL_PKG.read_text()


CFG_STRUCT = re.compile(r"typedef struct packed \{([^{}]*)\}\s*(\w+)_cfg_t;")
CFG_MEMBER = re.compile(r"^\s*logic\s+(signed\s+)?(?:\[([\w+\- ]+):(\d+)\])?\s*(\w+);[ \t]*(//\s*strobe)?", re.M)


def pkg_params(text):
    """{name: value} of the integer localparams in text; a value is a number
    or a sum or difference of numbers and earlier localparams (N_ADC + N_DRIVE),
    package-qualified or not (llrf_core_cfg_pkg::N_ADC)."""
    params = {}
    for m in re.finditer(r"localparam int (\w+) = ([\w+\-: ]+);", re.sub(r"\b\w+::", "", text)):
        terms = re.findall(r"([+-]?)\s*(\w+)", m[2])
        if all(t.isdigit() or t in params for _, t in terms):
            params[m[1]] = sum((-1 if sign == '-' else 1) * (int(t) if t.isdigit() else params[t])
                               for sign, t in terms)
    return params


def cfg_structs(text):
    """{inst: {member: (width, signed, strobe)}} of the <inst>_cfg_t types in
    text; a member's MSB may use the package's localparams (PULSE_AW-1)."""
    params = pkg_params(text)

    def msb(expr):  # N, NAME or NAME+-N
        m = re.fullmatch(r"\s*(\w+)\s*(?:([+-])\s*(\d+))?\s*", expr)
        assert m, expr
        base = int(m[1]) if m[1].isdigit() else params[m[1]]
        return base + (int(m[3]) if m[2] == '+' else -int(m[3]) if m[2] else 0)
    return {m[2]: {f[4]: (msb(f[2]) - int(f[3]) + 1 if f[2] else 1, bool(f[1]), bool(f[5]))
                   for f in CFG_MEMBER.finditer(m[1])}
            for m in CFG_STRUCT.finditer(text)}


@pytest.mark.parametrize('design', DESIGNS)
def test_cfg_structs(design):
    """The registers of each block instance are the members of its
    <inst>_cfg_t: same names (a mismatch also fails to compile), widths,
    signedness and kind (`// strobe` members are strobe registers). The monitor_inlk tables
    have INLK_AW address bits."""
    regs = regmap.load_design(regmap.design_file(design))
    text = pkg_text()
    structs = cfg_structs(text)
    errors = []
    for inst, elements in regmap.inst_cfgs(regs).items():
        members = structs.get(inst)
        if members is None:
            errors.append(f"instance {inst}: no {inst}_cfg_t in {CORE_PKG.name} or {SHELL_PKG.name}")
            continue
        for rs in elements:
            got = {r.port: (r.width, r.signed, r.kind == 'strobe') for r in rs}
            errors += [f"{inst}_cfg_t.{p}: (width, signed, strobe) {members.get(p)}, register {rs[0].prefix}{p} {v}"
                       for p, v in got.items() if members.get(p) != v]
            errors += [f"{inst}_cfg_t.{p}: no register" for p in members if p not in got]
    inlk_aw = pkg_params(text)['INLK_AW']
    errors += [f"{r.name}: aw {r.aw}, INLK_AW {inlk_aw}" for r in regs if r.inst == 'inlk' and r.aw and r.aw != inlk_aw]
    assert not errors, "\n".join(errors)


def test_inst_array(tmp_path):
    """Indexed registers make an array of the instance's config struct,
    cfg_<domain>.<inst>[k], each element assigned as a named pattern; sv2v
    accepts the generated package and register file. Elements must have
    the same members."""
    m = regmap.load_map()
    m.regs += [regmap.Reg(f'trg_{k}_{p}', 32, inst='trg', index=k) for k in range(2) for p in ('width', 'delay')]
    regmap.check(m.regs)
    pkg, regs = regmap.pkg_sv(m, 'test'), regmap.regs_sv(m, 'test')
    assert "        trg_cfg_t [1:0] trg;\n" in pkg
    assert "assign cfg_dsp.trg[1] = '{width: trg_1_width, delay: trg_1_delay};\n" in regs
    with pytest.raises(AssertionError, match="elements of instance trg differ"):
        regmap.check(m.regs[:-1])
    sv2v = shutil.which('sv2v')
    if sv2v is None:
        pytest.skip("sv2v not found")
    typedef = "    typedef struct packed { logic [31:0] width; logic [31:0] delay; } trg_cfg_t;\n"
    files = {'localbus_pkg.sv': (TOP / 'rtl' / 'localbus' / 'localbus_pkg.sv').read_text(),
             'llrf_core_cfg_pkg.sv': regmap.core_pkg_sv(m, 'test'),
             'llrf_core_pkg.sv': CORE_PKG.read_text(),
             'llrf_shell_pkg.sv': SHELL_PKG.read_text().replace("endpackage", typedef + "endpackage"),
             'llrf_shell_regmap_pkg.sv': pkg, 'llrf_shell_regs.sv': regs}
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    r = subprocess.run([sv2v, *(str(tmp_path / f) for f in files)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_wave_trig_encoding():
    """WaveTrigSel (Python) and the WAVE_TRIG_* constants of llrf_core_pkg.sv
    are the same encoding (plan L4)."""
    names = {'INT': 'Internal', 'EXT': 'External', 'SOFT': 'Software', 'EVR': 'EVR',
             'ALWAYS': 'Always', 'MIXED': 'Mixed'}
    rtl = {names[m[1]]: int(m[2]) for m in re.finditer(r"WAVE_TRIG_(\w+)\s*=\s*3'd(\d+)", CORE_PKG.read_text())}
    assert rtl == {e.name: e.value for e in regmap.WaveTrigSel}


# --- the map's selection (plan step 19b): platform blocks, raw ADC buffers

CORE_ONLY = TOP / 'uspas_llrf_core' / 'designs' / 'core_only.py'


def map_names(m):
    return {x.name for x in m.regs + m.status + m.blocks + m.aliases}


def test_platform_blocks():
    """Every name of PLATFORM_BLOCKS is a base register or status word, in
    one block only; the base shell has every block; an unknown block is
    refused."""
    base = {x.name for x in regmap.base_regs() + regmap.base_status()}
    names = [n for ns in regmap.PLATFORM_BLOCKS.values() for n in ns]
    assert set(names) <= base, sorted(set(names) - base)
    assert sorted(regmap.BASE_PLATFORM) == sorted(regmap.PLATFORM_BLOCKS)
    assert len(names) == len(set(names))
    with pytest.raises(AssertionError, match="unknown blocks"):
        regmap.platform_drop(['rx_chain', 'evr_core'])


def test_core_only_map():
    """The core-only map (designs/core_only.py, which rtl/tests/llrf_core_lint
    checks with llrf_core): no platform register or status word, no raw
    ADC buffer and their ready bits, the I/Q buffers from SIG_BUF_BASE, the
    base map's other names unchanged. The register file keeps the raw
    buffers' ports, unused, and the dac and evr configs are placeholders."""
    m, base = regmap.load_map(CORE_ONLY), regmap.load_map()
    platform = {n for ns in regmap.PLATFORM_BLOCKS.values() for n in ns}
    raw = {'sig_buf_ready', *(f'adc{c}_buf' for c in range(regmap.N_ADC))}
    assert map_names(m) == map_names(base) - platform - raw
    blocks = {b.name: b for b in m.blocks}
    assert blocks['adc0_i_buf'].base == regmap.SIG_BUF_BASE
    assert not m.raw_adc_buf and "RAW_ADC_BUF = 1'b0;" in regmap.core_pkg_sv(m, 'test')
    regs = regmap.regs_sv(m, 'test')
    assert "    input wire [31:0] rd_adc_buf [8],  // no window in this map\n" in regs
    assert "assign cfg_dac = '0;" in regs and "assign cfg_evr = '0;" in regs
    assert "        logic [0:0] unused;\n    } cfg_evr_t;" in regmap.pkg_sv(m, 'test')


@pytest.mark.parametrize('design', DESIGNS)
def test_raw_adc_buf(design):
    """The designs keep the raw ADC buffers: the register file's ports are
    the same with or without them."""
    m = regmap.load_map(regmap.design_file(design))
    assert m.raw_adc_buf and 'adc7_buf' in map_names(m)
    no_raw = dataclasses.replace(m, blocks=regmap.base_blocks(m.sig_buf_aw, False), raw_adc_buf=False)
    ports = re.compile(r"^    (?:input|output) .*?(\w+)(?: \[\d+\])?,?(?:  //.*)?$", re.M)
    assert ports.findall(regmap.regs_sv(m, 'test')) == ports.findall(regmap.regs_sv(no_raw, 'test'))


def test_cbuf_aw(tmp_path):
    """The circle buffer's window: 2^16 in the designs; a design's CBUF_AW,
    or load_map's cbuf_aw over it, shortens it (MAP_CBUF_AW follows), from
    CBUF_BASE, the other windows unchanged; at most CBUF_MAX_AW."""
    def window(m):
        return next((b.base, b.aw) for b in m.blocks if b.name == 'circle_data')
    for design in DESIGNS + [CORE_ONLY]:
        f = design if design == CORE_ONLY else regmap.design_file(design)
        assert window(regmap.load_map(f)) == (regmap.CBUF_BASE, 16)
    f = tmp_path / 'design.py'
    f.write_text('CBUF_AW = 12\n')
    m, base = regmap.load_map(f), regmap.load_map()
    assert m.cbuf_aw == 12 and window(m) == (regmap.CBUF_BASE, 12)
    assert window(regmap.load_map(f, cbuf_aw=13)) == (regmap.CBUF_BASE, 13)
    assert [b for b in m.blocks if b.name != 'circle_data'] == [b for b in base.blocks if b.name != 'circle_data']
    assert 'localparam int MAP_CBUF_AW = 12;' in regmap.pkg_sv(m, 'test')
    with pytest.raises(AssertionError, match='CBUF_AW 17'):
        regmap.load_map(cbuf_aw=regmap.CBUF_MAX_AW + 1)


@pytest.mark.parametrize('design', DESIGNS + [CORE_ONLY])
def test_dsp_status_addr(design):
    """MAP_DSP_STATUS_ADDR, axil_lb_bridge's prefill address, is slot 0 of
    the dsp status bank (evr_live_ts_lo) in every map, and the bank's other
    status words are its 16 slots."""
    m = regmap.load_map(design if design == CORE_ONLY else regmap.design_file(design))
    dsp = {s.name: s.addr for s in m.status if s.domain == 'dsp'}
    assert dsp['evr_live_ts_lo'] == regmap.DSP_STATUS_BASE
    assert all(a >> 4 == regmap.DSP_STATUS_BASE >> 4 for a in dsp.values())
    assert f"MAP_DSP_STATUS_ADDR = 18'h{regmap.DSP_STATUS_BASE:05x};" in regmap.pkg_sv(m, 'test')
