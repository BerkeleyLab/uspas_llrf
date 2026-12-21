"""The CPU's boot log, read over LEEP (work item #41).

marble_bsp keeps the first bytes the SoC's CPU sends to its UART since the
CPU's reset (boot_log_buf, one byte per word; its size is in the register
map), and counts every byte (boot_log_count, saturating): what the USB serial
console would have shown, without a serial cable. Later bytes (console
replies) are dropped once the buffer is full.

    python -m uspas_llrf.tools.boot_log IP [--port 803]
"""
import argparse
import sys
from collections import namedtuple

# text: the bytes kept, decoded as UTF-8 (the firmware prints µ), others
# replaced; kept: how many bytes; count: how many the CPU sent (count - kept
# were dropped); size: the buffer's size in bytes
BootLog = namedtuple('BootLog', 'text kept count size')


def read_boot_log(dev):
    """The BootLog of a LEEP device."""
    size = 1 << int(dev.regmap['boot_log_buf']['addr_width'])
    count, = dev.reg_read(['boot_log_count'])
    count = int(count) & 0xffffffff
    kept = min(count, size)
    data = b''
    if kept:
        words, = dev.reg_read_size([('boot_log_buf', kept)])
        data = bytes(int(x) & 0xff for x in words)
    return BootLog(data.decode('utf-8', errors='replace'), kept, count, size)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('ip', help="the board's IP address, e.g. 192.168.19.42")
    ap.add_argument('--port', type=int, default=803, help='LEEP UDP port')
    a = ap.parse_args()
    import leep
    log = read_boot_log(leep.open(f'leep://{a.ip}:{a.port}'))
    sys.stdout.write(log.text)
    if log.count > log.kept:
        print(f'\n[boot log: {log.count - log.kept} later bytes dropped, buffer {log.size} bytes]',
              file=sys.stderr)


if __name__ == '__main__':
    main()
