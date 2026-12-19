"""The core's manifest (sources.py): every file the wheel ships is in the
source tree. That the manifest is enough to build the core is checked by
compiling from it: the core lint and axil_lb_bridge's test
(rtl/tests/llrf_core_lint, from the IP `uspas-llrf-core gen` writes) and the
generated IPs (rtl/tests/llrf_core_ip). That it covers what the Marble
designs take from the core is checked in that repository
(app/uspas_llrf/tests/test_design_sources.py)."""
from pathlib import Path

from uspas_llrf_core import sources

TOP = Path(__file__).resolve().parents[2]


def test_files_exist():
    rtl, bedrock = TOP / 'rtl', TOP / 'submodules' / 'bedrock'
    files = [rtl / f for f in sources.SHIPPED_RTL] + [bedrock / f for f in sources.SHIPPED_BEDROCK]
    assert not [str(f) for f in files if not f.is_file()]
