"""Where the installed core's files are (plan step 21b): its RTL, its package
directory and the bedrock files it ships, for `uspas-llrf-core gen` and for
a build that compiles the core from its installation (`uspas-llrf-core
config`, which this repository's dir_list.mk asks). A wheel carries them in
the package; an editable install reads this repository's rtl/ and
submodules/bedrock in place. Imports nothing heavy: make runs it once per
build."""
from pathlib import Path

from . import sources

PKG_DIR = Path(__file__).resolve().parent


def rtl_root():
    """The core's RTL: packaged (wheel) or this repository's rtl/."""
    for d in (PKG_DIR / 'rtl', PKG_DIR.parent / 'rtl'):
        if (d / sources.IP_SV[0]).exists():
            return d
    raise FileNotFoundError("no RTL: neither a wheel's uspas_llrf_core/rtl nor a checkout's rtl/")


def shipped_bedrock():
    """The bedrock files shipped with the core: packaged (wheel) or this
    repository's submodule; None if neither is there."""
    for d in (PKG_DIR / 'bedrock', PKG_DIR.parent / 'submodules' / 'bedrock'):
        if (d / sources.BEDROCK_V[0]).exists():
            return d
    return None


def differs(a, b):
    return not b.exists() or a.read_bytes() != b.read_bytes()


def bedrock_diff(bedrock):
    """The manifest's bedrock files (sources.BEDROCK_V) that differ between
    the shipped copies and the bedrock checkout given, or that it lacks."""
    shipped, other = shipped_bedrock(), Path(bedrock)
    if shipped is None:
        raise FileNotFoundError("no bedrock shipped with this installation")
    return [f for f in sources.BEDROCK_V if differs(shipped / f, other / f)]
