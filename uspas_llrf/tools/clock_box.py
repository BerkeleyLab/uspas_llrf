"""The clock_box clock generator, over its USB serial port.

https://betz-engineering.ch/open_hardware/clock_box/

Without options it reads the frequency and the power level. The power level
is the synthesizer's setting, 0 to 63, not dBm.

    python -m uspas_llrf.tools.clock_box [--port PORT] [--freq HZ | --design DESIGN] [--power 0-63]
"""
import argparse
import re
import sys

import serial
from serial.tools import list_ports

USB_ID = (0x16c0, 0x05e1)
# Zest reference clock of each design [Hz] (README.md, Global DSP Frequency
# Settings; alsu from its rounded MO, 500.4 MHz)
ZEST_CLOCK = {'uspas': 460_000_000, 'alsu': 458_700_000, 'lemp': 2_856_000_000, 'awa': 1_320_000_000}
F_RANGE = (12_500_000, 6_400_000_000)


class ClockBoxError(Exception):
    pass


def find_port():
    """The port of the only clock_box connected."""
    ports = [p.device for p in list_ports.comports() if (p.vid, p.pid) == USB_ID]
    if len(ports) != 1:
        found = f"{len(ports)} found: {', '.join(ports)}" if ports else 'none found'
        raise ClockBoxError(f'clock_box: {found}; give --port')
    return ports[0]


class ClockBox:
    def __init__(self, port=None, timeout=1.0):
        self.port = port or find_port()
        self.ser = serial.Serial(self.port, 115200, timeout=timeout)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.ser.close()

    def command(self, cmd):
        """Send a line, return the line it answers."""
        self.ser.reset_input_buffer()
        self.ser.write((cmd + '\n').encode())
        reply = self.ser.readline().decode(errors='replace').strip()
        if not reply:
            raise ClockBoxError(f'{self.port}: no answer to {cmd!r}')
        return reply

    def _query(self, cmd):
        reply = self.command(cmd)
        m = re.search(r'(\d+)\s*(?:Hz)?$', reply)
        if not m:
            raise ClockBoxError(f'{self.port}: unexpected answer to {cmd!r}: {reply!r}')
        return int(m.group(1))

    def _set(self, name, value):
        reply = self.command(f'{name} {value}')
        if reply != 'OK':
            raise ClockBoxError(f'{self.port}: {name} {value}: {reply}')
        got = self._query(f'{name}?')
        if got != value:
            raise ClockBoxError(f'{self.port}: {name} reads back {got}, not {value}')

    @property
    def frequency(self):
        """[Hz]"""
        return self._query('f?')

    @frequency.setter
    def frequency(self, hz):
        hz = int(hz)
        if not F_RANGE[0] <= hz <= F_RANGE[1]:
            raise ClockBoxError(f'frequency {hz} Hz: outside {F_RANGE[0]} to {F_RANGE[1]}')
        self._set('f', hz)

    @property
    def power(self):
        """The synthesizer's level, 0 to 63"""
        return self._query('p?')

    @power.setter
    def power(self, level):
        if not 0 <= level <= 63:
            raise ClockBoxError(f'power {level}: outside 0 to 63')
        self._set('p', int(level))


def main(argv=None, prog='clock_box'):
    ap = argparse.ArgumentParser(prog=prog, description='Read or set a clock_box, the Zest reference clock.',
                                 epilog='After changing the clock, program the board again.')
    ap.add_argument('--port', help='serial port (default: the only clock_box connected)')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--freq', type=float, metavar='HZ', help='set the frequency, e.g. 460e6')
    g.add_argument('--design', choices=sorted(ZEST_CLOCK), help="set this design's frequency")
    ap.add_argument('--power', type=int, metavar='0-63', help='set the power level')
    a = ap.parse_args(argv)
    freq = ZEST_CLOCK[a.design] if a.design else a.freq
    try:
        with ClockBox(a.port) as box:
            if freq is not None:
                box.frequency = round(freq)
            if a.power is not None:
                box.power = a.power
            print(f'clock_box {box.port}: {box.frequency / 1e6:.6f} MHz, power level {box.power} (0 to 63)')
    except (ClockBoxError, serial.SerialException) as e:
        sys.exit(f'FAIL: {e}')


if __name__ == '__main__':
    main()
