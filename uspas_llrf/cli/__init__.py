"""ullrf_cli: the LLRF command line tool.

    ullrf_cli fpga target --sn 42                 save the default board
    ullrf_cli fpga program --sn 42 FILE.bit       load a bitstream over USB, then check the board
    ullrf_cli info | rf | inlk | bsp | loop | timing     read a board's status
    ullrf_cli util clock_box --design uspas       set the Zest reference clock

The status commands only read. Heavy imports are inside the commands.
"""
import argparse
import json
import sys

from uspas_llrf.cli import target
from uspas_llrf.cli.target import CliError

STATUS = {
    'info': 'design, git ID, self-test, clock and NCO frequencies',
    'rf': 'RF amplitudes and phases, CW or pulsed drive',
    'inlk': 'interlocks: thresholds, trips and permits',
    'bsp': 'board supplies, clocks and temperatures',
    'loop': 'feedback loops',
    'timing': 'trigger source, delays and event receiver',
}
# commands of the existing tools, which parse their own options
TOOLS = {
    ('fpga', 'ci_bitfile'): ('ci_bitfiles', "download a CI pipeline's bitstreams (needs a GitLab token)"),
    ('util', 'clock_box'): ('clock_box', 'read or set the clock_box, the Zest reference clock'),
    ('util', 'erasynth_micro'): ('erasynth_micro', 'read or set an ERASynth Micro'),
    ('util', 'dual_evg'): ('dual_evg', 'software events and reboot of the event generator'),
}


def add_target(p):
    p.add_argument('--sn', help="the board's serial number, e.g. 42")
    p.add_argument('--ip', help="the board's address (default: 192.168.19.<serial number>)")
    p.add_argument('--port', type=int, default=target.LEEP_PORT, help='LEEP UDP port (%(default)s)')


def make_parser():
    ap = argparse.ArgumentParser(prog='ullrf_cli', description='LLRF command line tool for Marble+Zest boards.')
    top = ap.add_subparsers(dest='cmd', required=True, metavar='COMMAND')
    for name, text in STATUS.items():
        p = top.add_parser(name, help=text, description=f'Show {text}. Only reads.')
        add_target(p)
        p.add_argument('--json', action='store_true', help='print JSON')
        if name == 'info':
            p.add_argument('--boot-log', action='store_true', help="also print the CPU's boot log")

    fpga = top.add_parser('fpga', help='choose and program a board').add_subparsers(
        dest='sub', required=True, metavar='COMMAND')
    p = fpga.add_parser('target', help='show or save the default board')
    p.add_argument('--sn', help='serial number to save')
    p.add_argument('--ip', help='address to save with the serial number, if it is not 192.168.19.<serial number>')
    p = fpga.add_parser('program', help='load a bitstream over USB, then check the board',
                        description="Load a bitstream into the FPGA over USB (until the next power cycle), then run "
                                    'the system test. The reference clock must be on.')
    p.add_argument('file', help='the .bit file')
    p.add_argument('--sn', help='serial number of the board to program (default: the default board, if it is '
                                'the only Marble on USB)')
    p.add_argument('--ip', help='address for the check (default: 192.168.19.<serial number>)')
    p.add_argument('--port', type=int, default=target.LEEP_PORT, help='LEEP UDP port (%(default)s)')
    p.add_argument('--yes', action='store_true', help='do not ask')
    p.add_argument('--no-check', action='store_true', help='only program')

    util = top.add_parser('util', help='board check, clocks and event generator').add_subparsers(
        dest='sub', required=True, metavar='COMMAND')
    p = util.add_parser('system_test', help='check that a board runs and passed its self-test')
    add_target(p)
    p.add_argument('--git-id', help='expected git ID, or a prefix of it')
    p.add_argument('--timeout', type=float, default=60.0, help='seconds each check retries (%(default)s)')
    p.add_argument('--console', metavar='TTY', help='also check the serial console on this port')
    for (group, name), (_, text) in TOOLS.items():
        {'fpga': fpga, 'util': util}[group].add_parser(name, help=text, add_help=False)
    return ap


def run(argv):
    if tuple(argv[:2]) in TOOLS:
        from importlib import import_module
        module = TOOLS[tuple(argv[:2])][0]
        return import_module(f'uspas_llrf.tools.{module}').main(argv[2:], prog=' '.join(['ullrf_cli', *argv[:2]]))
    a = make_parser().parse_args(argv)
    if a.cmd == 'fpga':
        from uspas_llrf.cli import fpga
        if a.sub == 'target':
            return fpga.show_target(a.sn, a.ip)
        return fpga.program(a.sn, a.file, ip=a.ip, port=a.port, yes=a.yes, check=not a.no_check)
    t = target.resolve_ip(a.sn, a.ip, a.port)
    print(f'board {t.ip}' + (f' (serial number {t.sn})' if t.sn else '') + f', from {t.source}', file=sys.stderr)
    if a.cmd == 'util':
        from uspas_llrf.tools import system_test
        args = [t.ip, '--port', str(t.port), '--timeout', str(a.timeout)]
        args += ['--git-id', a.git_id] if a.git_id else []
        return system_test.main(args + (['--console', a.console] if a.console else []))
    from uspas_llrf.cli import status
    board = status.Board(t.ip, t.port)
    tables = status.info(board, a.boot_log) if a.cmd == 'info' else getattr(status, a.cmd)(board)
    print(json.dumps(status.to_dict(tables), indent=2) if a.json else status.to_text(tables))


def main(argv=None):
    try:
        run(sys.argv[1:] if argv is None else list(argv))
    except CliError as e:
        sys.exit(f'FAIL: {e}')
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == '__main__':
    main()
