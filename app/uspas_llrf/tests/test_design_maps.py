"""The Marble designs' register maps (plan §2.4): the generated
llrf_shell.json against the step-1 baselines (designs/<d>/_baseline), the
ALSU Modbus map, the boot-time registers of the model with each design's
FSET (settings.mk), and the core's map checks (uspas_llrf_core/checks.py)
on each design. The core checks its own maps in its tests."""
import dataclasses
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from uspas_llrf_core import checks, regmap

try:
    import tomllib
except ImportError:  # Python < 3.11
    import tomli as tomllib

TOP = Path(__file__).resolve().parents[3]
DESIGNS_DIR = TOP / 'designs'
DESIGNS = ['uspas', 'awa', 'pip-ii', 'alsu', 'lemp']


def design_py(design):
    """designs/<design>/design.py, or None for the base map."""
    return regmap.design_file(DESIGNS_DIR / design)


def build_json(design):
    d = DESIGNS_DIR / design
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
    base = json.loads((DESIGNS_DIR / design / '_baseline' / 'llrf_shell.json').read_text())
    scope = regmap.design_scope(design_py(design))
    errors = compat_errors(base, build_json(design), scope)
    assert not errors, "\n".join(errors)


def test_modbus_names():
    """Every leep_name in the ALSU Modbus map exists in ALSU's JSON."""
    gen = build_json('alsu')
    with open(DESIGNS_DIR / 'alsu' / 'marble' / 'soc' / 'mb_addr_map.toml', 'rb') as f:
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
    model = LLRFShell(dsp_config[design_fset(design)], design=DESIGNS_DIR / design)
    boot = [r.name for r in model.regs if r.init is not None]
    assert list(dataclasses.asdict(model.init_regs)) == boot


@pytest.mark.parametrize('design', DESIGNS)
def test_map_checks(design):
    """checks.map_errors: the allocation, the readback windows, the config
    structs and the dsp status bank."""
    errors = checks.map_errors(regmap.load_map(design_py(design)))
    assert not errors, "\n".join(errors)


@pytest.mark.parametrize('design', DESIGNS)
def test_map_selection(design):
    """The designs keep the raw ADC buffers and the 2^16 circle buffer."""
    m = regmap.load_map(design_py(design))
    assert m.raw_adc_buf and any(b.name == 'adc7_buf' for b in m.blocks)
    assert m.cbuf_aw == 16
