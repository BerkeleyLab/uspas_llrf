"""The core's manifest (sources.py) against the designs' build: every file
of the manifest is in the core's source list that designs/rules.mk writes
(llrf_core.f, built in rtl/tests/llrf_core_lint), so the Marble designs and a
guest's IP compile the same core files; and every file a design's shell
compiles from the core's RTL is in the wheel (step 21b), so the designs
build from an installed core. That the manifest is enough for an IP is
checked by linting the generated IP (rtl/tests/llrf_core_ip)."""
import subprocess
from pathlib import Path

import pytest

from uspas_llrf_core import sources

TOP = Path(__file__).resolve().parents[2]
LINT_DIR = TOP / 'rtl' / 'tests' / 'llrf_core_lint'


def test_manifest_in_core_list():
    subprocess.run(['make', '-s', '-C', str(LINT_DIR), 'llrf_core.f'], check=True)
    listed = {Path(ln).resolve() for ln in (LINT_DIR / 'llrf_core.f').read_text().split() if not ln.startswith('+')}
    rtl, bedrock, gen = TOP / 'rtl', TOP / 'submodules' / 'bedrock', LINT_DIR / '_gen'
    want = [gen / f[4:] if f.startswith('gen:') else rtl / f for f in sources.CORE_SV]
    want += [rtl / f for f in sources.RTL_V] + [bedrock / f for f in sources.BEDROCK_V]
    want.append(LINT_DIR / sources.CORDIC)
    missing = [str(f) for f in want if f.resolve() not in listed]
    assert not missing, missing


# what the wheel ships of rtl/ (setup.py)
SHIPPED_RTL = [f for f in sources.CORE_SV + sources.FRONTEND_SV + sources.IP_SV + sources.IF_SV + sources.RTL_V
               + sources.IF_V + [sources.LINT_WAIVERS] if not f.startswith('gen:')]


@pytest.mark.parametrize('design', ['uspas', 'lemp'])
def test_shell_list_shipped(design):
    d = TOP / 'designs' / design
    subprocess.run(['make', '-s', '-C', str(d), 'llrf_shell.f'], check=True)
    rtl = (TOP / 'rtl').resolve()
    listed = [Path(ln).resolve() for ln in (d / 'llrf_shell.f').read_text().split() if not ln.startswith('+')]
    from_core = {str(f.relative_to(rtl)) for f in listed if f.is_relative_to(rtl)}
    assert from_core, 'the shell compiles nothing from rtl/: is the core installed editable?'
    assert not from_core - set(SHIPPED_RTL), sorted(from_core - set(SHIPPED_RTL))


def test_files_exist():
    rtl, bedrock = TOP / 'rtl', TOP / 'submodules' / 'bedrock'
    files = [rtl / f for f in SHIPPED_RTL]
    files += [bedrock / f for f in sources.BEDROCK_V + [sources.BEDROCK_LICENSE, sources.CORDIC_GEN]]
    assert not [str(f) for f in files if not f.is_file()]
