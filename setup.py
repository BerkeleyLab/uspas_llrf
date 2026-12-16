"""Wheel build hook (plan step 19d): copies the core's RTL and bedrock's
files, as uspas_llrf_core/sources.py names them, into the package
(uspas_llrf_core/rtl/, uspas_llrf_core/bedrock/), so `uspas-llrf-core gen`
works from a wheel without this repository, and the Marble designs compile
the core and the IF front ends from it (step 21b). An editable install (pip
install -e .) reads rtl/ and submodules/bedrock in place. Build the wheel
only (python -m build --wheel): an sdist would not carry the files."""
import runpy
import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

HERE = Path(__file__).resolve().parent


class BuildPy(build_py):
    def run(self):
        super().run()
        if getattr(self, 'editable_mode', False):
            return
        s = runpy.run_path(str(HERE / 'uspas_llrf_core' / 'sources.py'))
        pkg = Path(self.build_lib) / 'uspas_llrf_core'
        rtl = [f for f in s['CORE_SV'] + s['FRONTEND_SV'] + s['IP_SV'] + s['IF_SV'] + s['RTL_V'] + s['IF_V']
               if not f.startswith('gen:')]
        bedrock = s['BEDROCK_V'] + [s['BEDROCK_LICENSE'], s['CORDIC_GEN']]
        for root, sub, files in ((HERE / 'rtl', 'rtl', rtl + [s['LINT_WAIVERS']]),
                                 (HERE / 'submodules' / 'bedrock', 'bedrock', bedrock)):
            for f in files:
                dst = pkg / sub / f
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / f, dst)


setup(cmdclass={'build_py': BuildPy})
