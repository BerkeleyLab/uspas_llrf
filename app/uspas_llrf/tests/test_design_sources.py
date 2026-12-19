"""The core's manifest (uspas_llrf_core/sources.py) against this repository's
designs: every file of the manifest is in the core's source list that
designs/rules.mk writes (llrf_core.f), so the Marble designs and a guest's
IP compile the same core files; and every file a design's shell compiles
from the core's RTL is in the wheel (step 21b), so the designs build from an
installed core. The core's RTL is where `uspas-llrf-core config` finds it,
as the designs' build takes it: this checkout's rtl/ with an editable
install, the installed core's otherwise."""
import subprocess
from pathlib import Path

import pytest

from uspas_llrf_core import paths, sources

TOP = Path(__file__).resolve().parents[3]


def listed_files(d, target):
    subprocess.run(['make', '-s', '-C', str(d), target], check=True)
    return [Path(ln).resolve() for ln in (d / target).read_text().split() if not ln.startswith('+')]


def test_manifest_in_core_list():
    d = TOP / 'designs' / 'uspas'
    listed = set(listed_files(d, 'llrf_core.f'))
    rtl, bedrock, gen = paths.rtl_root(), TOP / 'submodules' / 'bedrock', d / '_gen'
    want = [gen / f[4:] if f.startswith('gen:') else rtl / f for f in sources.CORE_SV]
    want += [rtl / f for f in sources.RTL_V] + [bedrock / f for f in sources.BEDROCK_V]
    want.append(d / sources.CORDIC)
    missing = [str(f) for f in want if f.resolve() not in listed]
    assert not missing, missing


@pytest.mark.parametrize('design', ['uspas', 'lemp'])
def test_shell_list_shipped(design):
    rtl = paths.rtl_root().resolve()
    listed = listed_files(TOP / 'designs' / design, 'llrf_shell.f')
    from_core = {str(f.relative_to(rtl)) for f in listed if f.is_relative_to(rtl)}
    assert from_core, f'the shell compiles nothing from the core\'s RTL ({rtl})'
    assert not from_core - set(sources.SHIPPED_RTL), sorted(from_core - set(sources.SHIPPED_RTL))
