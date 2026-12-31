"""fpga: choose a board and load a bitstream into its FPGA over USB (JTAG)."""
import re
import shutil
import subprocess
import sys
from collections import namedtuple
from pathlib import Path

from uspas_llrf.cli import target
from uspas_llrf.cli.target import CliError

FTDI_ID = (0x0403, 0x6011)
PART = '7k160tffg676'  # the Marble's FPGA
MARBLE_CFG = Path(__file__).resolve().parent.parent / 'tools' / 'marble.cfg'

BitFile = namedtuple('BitFile', 'path name part date design git_id')


def connected():
    """Serial numbers of the Marbles on USB, as USB reports them."""
    from serial.tools import list_ports
    return sorted({p.serial_number for p in list_ports.comports()
                   if (p.vid, p.pid) == FTDI_ID and p.product == 'Marble' and p.serial_number})


def find_marble(sn):
    """The connected Marble's own serial number string for sn."""
    marbles = connected()
    match = [m for m in marbles if m == sn] or [m for m in marbles if target.norm_sn(m) == target.norm_sn(sn)]
    if len(match) == 1:
        return match[0]
    seen = ', '.join(marbles) or 'none'
    if match:
        raise CliError(f'serial number {sn} fits several boards ({", ".join(match)}): give it in full')
    raise CliError(f'no Marble with serial number {sn} on USB (connected: {seen}); check its power, the USB cable '
                   'and the udev rules')


def default_marble():
    """The default board, if it is the only Marble on USB: a default left over
    from earlier work must not pick one board among several."""
    marbles = connected()
    seen = ', '.join(marbles) or 'none'
    if len(marbles) > 1:
        raise CliError(f'several Marbles on USB ({seen}): choose one with --sn')
    try:
        t = target.resolve()
    except CliError:
        t = None
    if t and not t.sn:
        sn = marbles[0] if marbles else 'NUMBER'
        raise CliError(f'the default board has only an address, {t.ip} (from {t.source}), which does not say which '
                       f"Marble on USB ({seen}) to program: use --sn, or save both with 'ullrf_cli fpga target "
                       f"--sn {sn} --ip {t.ip}'")
    if t is None:
        raise CliError(f'no default serial number: use --sn (Marbles on USB: {seen})')
    if marbles and target.norm_sn(marbles[0]) != target.norm_sn(t.sn):
        raise CliError(f'the Marble on USB is {seen}, not the default board {t.sn} (from {t.source}): '
                       'use --sn to program it')
    return t


def read_bitfile(path):
    """The header of a Xilinx .bit file; CliError if it is not for a Marble."""
    path = Path(path).expanduser().resolve()
    try:
        with open(path, 'rb') as f:
            head = f.read(1024)
    except OSError as e:
        raise CliError(f'{path}: {e.strerror}')
    fields, pos = {}, 13  # after the fixed preamble (2 + 9 bytes) and the length of the first key
    if head[:2] != b'\x00\x09':
        raise CliError(f'{path}: not a .bit file')
    for key in b'abcd':
        if head[pos:pos + 1] != bytes([key]):
            raise CliError(f'{path}: not a .bit file')
        size = int.from_bytes(head[pos + 1:pos + 3], 'big')
        fields[chr(key)] = head[pos + 3:pos + 3 + size].rstrip(b'\0').decode(errors='replace')
        pos += 3 + size
    if not fields['b'].startswith(PART):
        raise CliError(f"{path}: built for {fields['b']}, not for the Marble's {PART}")
    m = re.fullmatch(r'marble_zest_top_([\w-]+)\.([0-9a-f]{8})(?:-dirty)?\.bit', path.name)
    design, git_id = m.groups() if m else (None, None)
    return BitFile(path, fields['a'].split(';')[0], fields['b'], f"{fields['c']} {fields['d']}", design, git_id)


def openocd_command(sn, path):
    if re.search(r'[{}\\]', str(path)):
        raise CliError(f'{path}: rename it, openocd cannot take {{, }} or \\ in a path')
    return ['openocd', '-c', f'adapter serial {target.check_sn(sn)}', '-f', str(MARBLE_CFG),
            '-c', f'init; xc7_program xc7.tap; pld load 0 {{{path}}}; exit']


def program(sn, bitfile, ip=None, port=target.LEEP_PORT, yes=False, check=True):
    """Load bitfile into the FPGA of the Marble sn, then check the board.
    Without sn: the default board, if it is the only one on USB."""
    if not shutil.which('openocd'):
        raise CliError('openocd is not installed (sudo apt install openocd)')
    bit = read_bitfile(bitfile)
    if not sn:
        t = default_marble()
        sn, ip = t.sn, ip or t.ip
    marble = find_marble(sn)
    ip = target.resolve(sn=marble, ip=ip).ip
    if check and not ip:
        raise CliError(f'no address follows from serial number {marble}: add --ip, or --no-check to only program')
    print(f'board    Marble {marble}' + (f', {ip}' if check else ''))
    print(f"file     {bit.path}\ndesign   {bit.design or bit.name}, built {bit.date}")
    if not yes:
        if not sys.stdin.isatty():
            raise CliError('not a terminal: add --yes to program without asking')
        if input('Program this board? It stops what the board is doing now. [y/N] ').strip().lower() not in ('y', 'yes'):
            raise CliError('not programmed')
    r = subprocess.run(openocd_command(marble, bit.path), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode:
        print(r.stdout, end='')
        raise CliError(f'openocd failed (exit status {r.returncode})')
    print('programmed')
    if check:
        from uspas_llrf.tools import system_test
        args = [ip, '--port', str(port)] + (['--git-id', bit.git_id] if bit.git_id else [])
        system_test.main(args)


def show_target(sn, ip):
    """Save the default board if one is given; then show it."""
    if sn or ip:
        if sn:
            target.check_sn(sn)
            if not ip and not target.sn_ip(sn):
                raise CliError(f'no address follows from serial number {sn}: add --ip')
        path = target.save(sn, ip)
        print(f'saved in {path}')
    marbles = connected()
    try:
        t = target.resolve()
        print(f'default board: serial number {t.sn or "-"}, address {t.ip or "-"} (from {t.source})')
    except CliError:
        t = None
        print('no default board')
    print(f"Marbles on USB: {', '.join(marbles) or 'none'}")
    if t and not t.sn and marbles:
        sn = marbles[0] if len(marbles) == 1 else 'NUMBER'
        print(f"'fpga program' needs the serial number too: ullrf_cli fpga target --sn {sn} --ip {t.ip}")
