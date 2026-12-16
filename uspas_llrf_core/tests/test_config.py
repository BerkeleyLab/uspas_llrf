"""uspas-llrf-core config (step 21b): the installed core's RTL and package
directories, and the bedrock check (exit status 1 on a difference)."""
import shutil
from pathlib import Path

from uspas_llrf_core import paths, sources
from uspas_llrf_core.__main__ import main


def test_dirs(capsys):
    assert main(['config', '--rtl-dir']) == 0
    rtl = Path(capsys.readouterr().out.strip())
    assert (rtl / sources.IP_SV[0]).is_file() and all((rtl / f).is_file() for f in sources.IF_SV + sources.IF_V)
    assert main(['config', '--pkg-dir']) == 0
    assert (Path(capsys.readouterr().out.strip()) / 'regmap.py').is_file()


def test_bedrock_check(tmp_path, capsys):
    shipped = paths.shipped_bedrock()
    assert main(['config', '--bedrock-check', str(shipped)]) == 0
    assert capsys.readouterr().out == ''
    other = tmp_path / 'bedrock'
    for f in sources.BEDROCK_V:
        (other / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(shipped / f, other / f)
    f = sources.BEDROCK_V[0]
    (other / f).write_text((other / f).read_text() + '\n// changed\n')
    (other / sources.BEDROCK_V[1]).unlink()
    assert main(['config', '--bedrock-check', str(other)]) == 1
    out = capsys.readouterr().out
    assert f in out and sources.BEDROCK_V[1] in out
