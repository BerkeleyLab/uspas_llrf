"""Register map checks (plan §2.4) on the core's own maps, the base map and
the core-only map: the boot-time registers of the model, the allocator, the
SoC address-map header script, the block config structs and the map's
selection (platform blocks, raw ADC buffers). The checks a design's
repository runs on its maps too are in uspas_llrf_core/checks.py; the
Marble designs' maps are checked in that repository
(app/uspas_llrf/tests/test_design_maps.py), with their baselines."""
import dataclasses
import re
import shutil
import subprocess

import pytest

from uspas_llrf_core import c_header, checks, paths, regmap
from uspas_llrf_core.utils import dsp_config

CORE_ONLY = paths.PKG_DIR / 'designs' / 'core_only.py'
MAPS = {'base': None, 'core_only': CORE_ONLY}


@pytest.mark.parametrize('fset', sorted(dsp_config))
def test_init_registers(fset):
    """The boot-time registers come from the base map, and every value the
    model derives from each frequency set fits its register (the
    LLRFInitRegisters assignments check it)."""
    from uspas_llrf_core.model.llrf_shell import LLRFShell
    model = LLRFShell(dsp_config[fset])
    boot = [r.name for r in model.regs if r.init is not None]
    assert list(dataclasses.asdict(model.init_regs)) == boot


def test_cic_base_period():
    """CIC_BASE_PERIOD must be a multiple of DEN_DDS behind the Zest chain's
    non-IQ down-converter (LLRFShell), not in the core's model, whose input
    is baseband I/Q: a guest such as pynq_llrf sets 40 with DEN_DDS 23."""
    from uspas_llrf_core.model.llrf_core import LLRFCore
    from uspas_llrf_core.model.llrf_shell import LLRFShell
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


@pytest.mark.parametrize('name', MAPS)
def test_map_checks(name):
    """checks.map_errors: the allocation, the readback windows, the config
    structs and the dsp status bank."""
    errors = checks.map_errors(regmap.load_map(MAPS[name]))
    assert not errors, "\n".join(errors)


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
    core_pkg, shell_pkg = checks.pkg_files()
    files = {'localbus_pkg.sv': (paths.rtl_root() / 'localbus' / 'localbus_pkg.sv').read_text(),
             'llrf_core_cfg_pkg.sv': regmap.core_pkg_sv(m, 'test'),
             'llrf_core_pkg.sv': core_pkg.read_text(),
             'llrf_shell_pkg.sv': shell_pkg.read_text().replace("endpackage", typedef + "endpackage"),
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
    rtl = {names[m[1]]: int(m[2]) for m in re.finditer(r"WAVE_TRIG_(\w+)\s*=\s*3'd(\d+)", checks.pkg_files()[0].read_text())}
    assert rtl == {e.name: e.value for e in regmap.WaveTrigSel}


# --- the map's selection (plan step 19b): platform blocks, raw ADC buffers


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


def test_raw_adc_buf():
    """The base map has the raw ADC buffers; the register file's ports are
    the same with or without them."""
    m = regmap.load_map()
    assert m.raw_adc_buf and 'adc7_buf' in map_names(m)
    no_raw = dataclasses.replace(m, blocks=regmap.base_blocks(m.sig_buf_aw, False), raw_adc_buf=False)
    ports = re.compile(r"^    (?:input|output) .*?(\w+)(?: \[\d+\])?,?(?:  //.*)?$", re.M)
    assert ports.findall(regmap.regs_sv(m, 'test')) == ports.findall(regmap.regs_sv(no_raw, 'test'))


def test_cbuf_aw(tmp_path):
    """The circle buffer's window: 2^16 by default; a design's CBUF_AW,
    or load_map's cbuf_aw over it, shortens it (MAP_CBUF_AW follows), from
    CBUF_BASE, the other windows unchanged; at most CBUF_MAX_AW."""
    def window(m):
        return next((b.base, b.aw) for b in m.blocks if b.name == 'circle_data')
    for f in MAPS.values():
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


def test_checks_catch_errors():
    """checks reports a register whose width differs from its config
    struct member, and a dsp status word moved out of its bank."""
    m = regmap.load_map()
    regs = [dataclasses.replace(r, width=r.width + 1) if r.name == 'loop0_amp_setpoint' else r for r in m.regs]
    assert any('amp_setpoint' in e for e in checks.cfg_struct_errors(regs))
    status = [dataclasses.replace(s, addr=s.addr + 0x100) if s.name == 'evr_live_ts_lo' else s for s in m.status]
    assert checks.dsp_status_errors(dataclasses.replace(m, status=status))
