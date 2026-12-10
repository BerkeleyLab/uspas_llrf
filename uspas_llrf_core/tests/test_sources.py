"""The core's manifest (sources.py) against the designs' build: every file
of the manifest is in the core's source list that designs/rules.mk writes
(llrf_core.f, built in rtl/tests/llrf_core_lint), so the Marble designs and a
guest's IP compile the same core files. That the manifest is enough is
checked by linting the generated IP (rtl/tests/llrf_core_ip)."""
import subprocess
from pathlib import Path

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


def test_files_exist():
    rtl, bedrock = TOP / 'rtl', TOP / 'submodules' / 'bedrock'
    files = [rtl / f for f in sources.CORE_SV + sources.FRONTEND_SV + sources.IP_SV + sources.RTL_V
             + [sources.LINT_WAIVERS] if not f.startswith('gen:')]
    files += [bedrock / f for f in sources.BEDROCK_V + [sources.BEDROCK_LICENSE, sources.CORDIC_GEN]]
    assert not [str(f) for f in files if not f.is_file()]
