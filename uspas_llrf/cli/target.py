"""Which board a command talks to: serial number and IP address.

The serial number is text, as USB reports it: six decimal digits ('000042')
or, on newer boards, a hex string ('0xF104'). Case and leading zeros don't
matter, nor does 0x if there is a letter in the number.

The address is set in the Marble's microcontroller, over its serial console,
which passes it to the FPGA at boot. By convention it is 192.168.19.<number>
for a decimal number up to 254; other boards need --ip.
"""
import json
import os
import re
import tomllib
from collections import namedtuple
from pathlib import Path

NETWORK = '192.168.19'
LEEP_PORT = 803


class CliError(Exception):
    """Shown to the user without a traceback."""


# source: where the choice came from, for the first line of the output
Target = namedtuple('Target', 'sn ip port source')


def check_sn(sn):
    if not re.fullmatch(r'[0-9A-Za-z]+', sn):
        raise CliError(f'serial number {sn!r}: letters and digits only')
    return sn


def norm_sn(sn):
    """For comparing: without case, leading zeros and 0x. A hex number of
    digits only keeps its 0x: 0x42 is not board 42."""
    s = check_sn(sn).upper()
    digits = s.removeprefix('0X').lstrip('0')
    return '0X' + digits if s.startswith('0X') and digits.isdecimal() else digits


def sn_ip(sn):
    """The address that belongs to a decimal serial number, or None."""
    if sn and re.fullmatch(r'\d{1,6}', sn) and 1 <= int(sn) <= 254:
        return f'{NETWORK}.{int(sn)}'
    return None


def config_path():
    base = os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config'
    return Path(base) / 'ullrf' / 'config.toml'


def load_saved():
    path = config_path()
    if not path.exists():
        return {}
    try:
        saved = tomllib.loads(path.read_text()).get('target', {})
    except tomllib.TOMLDecodeError as e:
        raise CliError(f'{path}: {e}')
    return {k: str(v) for k, v in saved.items() if k in ('sn', 'ip')}


def save(sn=None, ip=None):
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # JSON strings are valid TOML strings
    lines = [f'{k} = {json.dumps(v)}' for k, v in (('sn', sn), ('ip', ip)) if v]
    path.write_text('\n'.join(['[target]', *lines]) + '\n')
    return path


def resolve(sn=None, ip=None, port=LEEP_PORT):
    """The board to read: the options, else $ULLRF_SN / $ULLRF_IP, else the
    saved default. The three are not mixed, except that a saved address is
    used for its own serial number."""
    saved = load_saved()
    env = {'sn': os.environ.get('ULLRF_SN'), 'ip': os.environ.get('ULLRF_IP')}
    for source, c in (('command line', {'sn': sn, 'ip': ip}), ('environment', env),
                      (f'{config_path()}', saved)):
        c_sn, c_ip = c.get('sn'), c.get('ip')
        if not c_sn and not c_ip:
            continue
        if c_sn and not c_ip:
            check_sn(c_sn)
            if saved.get('ip') and saved.get('sn') and norm_sn(saved['sn']) == norm_sn(c_sn):
                c_ip = saved['ip']
            else:
                c_ip = sn_ip(c_sn)
        return Target(c_sn, c_ip, port, source)
    raise CliError("no board given: use --sn or --ip, or save a default with 'ullrf_cli fpga target'")


def resolve_ip(sn=None, ip=None, port=LEEP_PORT):
    """resolve(), for commands that need the network."""
    t = resolve(sn, ip, port)
    if not t.ip:
        raise CliError(f'no address follows from serial number {t.sn}: add --ip')
    return t
