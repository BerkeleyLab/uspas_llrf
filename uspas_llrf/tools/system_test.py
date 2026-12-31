"""Post-programming check of a Marble running an LLRF design (make system_test).

The board answers on the network, it runs the expected commit (its git ID,
from the config ROM), and the firmware's boot self-test passed
(system_bist_pass). With --console, also the SoC console check of
marble_console.py (the main loop answers on the USB UART). If the self-test
fails, the CPU's boot log (boot_log.py, read over LEEP) is printed.

The board is checked from the moment it is programmed: each check retries
until --timeout, so no fixed wait is needed after programming, and the first
check that does not pass in time is reported with what it read. The self-test
runs once, at boot: a step that failed in the boot log ends the wait.

    python -m uspas_llrf.tools.system_test IP --git-id HASH [--console PORT]
"""
import argparse
import re
import subprocess
import sys
import time

import leep

from uspas_llrf.tools.boot_log import read_boot_log


# the firmware's result line of a boot step (platform/marble_zest/soc/system.c);
# after a step that failed, the later ones read FAIL too
FAILED_STEP = re.compile(r'==== (.+?) +==== : FAIL\.')
HINTS = {'EVR Init': 'no link to the event generator? Check it and its fiber, then program the board again'}


class Failed(Exception):
    pass


def retry(what, timeout, fn):
    """fn() until it returns a value that is not None, or raise Failed with
    the last reason fn gave (its exception) after timeout seconds. A Failed
    from fn is final."""
    t_end = time.monotonic() + timeout
    last = None
    while True:
        try:
            val = fn()
            if val is not None:
                return val
        except Failed:
            raise
        except Exception as e:  # the board may still be booting
            last = e
        if time.monotonic() >= t_end:
            raise Failed(f'{what}: not within {timeout:g} s' + (f' ({last})' if last else ''))
        time.sleep(1.0)


def ping(ip):
    r = subprocess.run(['ping', '-c', '1', '-W', '1', ip], capture_output=True)
    return True if r.returncode == 0 else None


def failed_step(dev):
    """The first boot step that failed, from the boot log, or None (also if
    the log cannot be read, as in a bitstream without one)."""
    try:
        m = FAILED_STEP.search(read_boot_log(dev).text)
    except Exception:
        return None
    return m and m.group(1)


def print_boot_log(dev):
    """The CPU's boot log, from marble_bsp over LEEP."""
    try:
        log = read_boot_log(dev)
    except Exception as e:
        print(f'boot log: not read ({e})')
        return
    print(f'---- boot log ({log.count} bytes) ----')
    print(log.text, end='' if log.text.endswith('\n') else '\n')
    if log.count > log.kept:
        print(f'[{log.count - log.kept} later bytes dropped, buffer {log.size} bytes]')
    print('---- end of boot log ----')


def check_board(ip, port, git_id, timeout):
    """The network checks; returns the device's git ID."""
    retry(f'ping {ip}', timeout, lambda: ping(ip))
    print(f'ping {ip} OK')
    dev = retry(f'leep://{ip}:{port}', timeout, lambda: leep.open(f'leep://{ip}:{port}'))
    gid = (dev.codehash or '').lower()
    if git_id is not None and not gid.startswith(git_id.lower()):
        raise Failed(f'gitid {gid}, expected {git_id}')
    print(f'gitid {gid} OK')

    def bist():
        val, = dev.reg_read(['system_bist_pass'])
        if int(val) != 1:
            step = failed_step(dev)
            if step:
                hint = f' ({HINTS[step]})' if step in HINTS else ''
                raise Failed(f'the boot self-test failed at {step}{hint}. '
                             'The design runs, but the firmware has switched the drive off')
            raise ValueError(f'system_bist_pass is {int(val)}')
        return True
    print(f'waiting for the boot self-test (at most {timeout:g} s)', flush=True)
    try:
        retry('system_bist_pass', timeout, bist)
    except Failed:
        print_boot_log(dev)
        raise
    print('system_bist_pass OK')
    return gid


def check_console(port, git_id, tries):
    from uspas_llrf.tools.marble_console import git_rev_id, open_console, query_help
    rev = None
    with open_console(port) as ser:
        for _ in range(tries):
            rev = git_rev_id(query_help(ser))
            if rev is not None:
                break
    if rev is None:
        raise Failed(f'console {port}: no answer in {tries} tries')
    if git_id is not None and rev != int(git_id[:8], 16):
        raise Failed(f'console GIT_REV_ID {rev:08x}, expected {git_id[:8]}')
    print(f'console GIT_REV_ID {rev:08x} OK')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('ip', help="the board's IP address, e.g. 192.168.19.42")
    ap.add_argument('--port', type=int, default=803, help='LEEP UDP port')
    ap.add_argument('--git-id', help='expected git ID: the commit hash, or a prefix of it')
    ap.add_argument('--timeout', type=float, default=60.0, help='seconds each network check retries')
    ap.add_argument('--console', metavar='PORT', help='also check the SoC console on this tty')
    ap.add_argument('--tries', type=int, default=3, help='console queries')
    a = ap.parse_args(argv)
    try:
        check_board(a.ip, a.port, a.git_id, a.timeout)
        if a.console:
            check_console(a.console, a.git_id, a.tries)
    except Failed as e:
        print(f'FAIL: {e}')
        sys.exit(1)
    print('system test passed')


if __name__ == '__main__':
    main()
