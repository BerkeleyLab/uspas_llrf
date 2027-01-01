"""ullrf_cli console: the SoC's console, over LEEP or the Marble's USB cable.

LEEP needs a bitstream with console_out_buf (marble_bsp.sv): the board keeps
the last bytes the CPU sent to its UART and counts them, and sends the bytes
written to console_in to the CPU's UART. Both counts are never reset, so
several hosts can watch, and a packet that the network repeats is not typed
twice. The USB port works with every bitstream.

The console's commands are single characters; '?' lists them. The firmware
runs one as soon as it arrives, so the terminal here sends it only on Enter.
Neither way resets the CPU, also not on leaving.
"""
import codecs
import os
import select
import sys
import time

from uspas_llrf.cli import target
from uspas_llrf.cli.target import CliError

REBOOT = 0x14  # Ctrl+T: the firmware resets the CPU, which switches the drive off
POLL = 0.05    # seconds between two reads
MASK = 0xffffffff
REGS = ('console_out_buf', 'console_out_count', 'console_in', 'console_in_count')


class LeepConsole:
    """The console through a LEEP device with REGS in its map."""

    def __init__(self, dev):
        self.dev = dev
        self.addr = {n: int(dev.regmap[n]['base_addr']) for n in REGS}
        self.size = 1 << int(dev.regmap['console_out_buf']['addr_width'])
        self.seen = self._count('console_out_count')  # only new output

    def _exchange(self, addrs, values=None):
        for left in (3, 2, 1, 0):  # leep itself also tries again
            try:
                return [int(x) & MASK for x in self.dev.exchange(addrs, values)]
            except (OSError, RuntimeError) as e:
                if not left:
                    raise CliError(f'the board stopped answering ({type(e).__name__})')
                time.sleep(0.2)

    def _count(self, name):
        return self._exchange([self.addr[name]])[0]

    def read(self):
        """New output since the last read."""
        new = (self._count('console_out_count') - self.seen) & MASK
        if not new:
            return b''
        if new > 1 << 31:  # the count went back: the FPGA was loaded again
            self.seen = 0
            return b'\n[the FPGA was programmed again]\n'
        kept = min(new, self.size)
        first = self.seen + new - kept
        base = self.addr['console_out_buf']
        data = bytes(x & 0xff for x in self._exchange([base + (first + n) % self.size for n in range(kept)]))
        # bytes that the CPU wrote over while they were read
        over = ((self._count('console_out_count') - first) & MASK) - self.size
        data = data[max(0, over):]
        self.seen = (self.seen + new) & MASK
        lost = new - len(data)
        return (f'\n[{lost} bytes lost]\n'.encode() if lost else b'') + data

    def write(self, data):
        """Queue data for the CPU. The board takes a byte only with the next
        number, and while it has room, so its count says which it took."""
        t_end = time.monotonic() + 5
        count = self._count('console_in_count')
        while data:
            part = data[:64]
            self._exchange([self.addr['console_in']] * len(part),
                           [((count + n) & 0xff) << 8 | b for n, b in enumerate(part)])
            now = self._count('console_in_count')
            taken = (now - count) & MASK
            if taken > len(part):
                raise CliError('another host is typing on this console')
            data, count = data[taken:], now
            if taken:
                t_end = time.monotonic() + 5
            elif time.monotonic() > t_end:
                raise CliError('the board does not take console input; is its CPU held in reset?')

    def close(self):
        self.dev.close()


class UartConsole:
    """The console on the Marble's USB serial port."""

    def __init__(self, port):
        import serial

        from uspas_llrf.tools.marble_console import open_console
        try:
            self.ser = open_console(port)
        except (OSError, serial.SerialException) as e:
            raise CliError(f'{port}: {e}')
        self.ser.timeout = 0

    def _try(self, f, *args):
        try:
            return f(*args)
        except OSError as e:  # SerialException is one
            raise CliError(f'the USB serial port stopped working ({e})')

    def read(self):
        return self._try(self.ser.read, 4096)

    def write(self, data):
        self._try(self.ser.write, data)

    def close(self):
        self.ser.close()


def usb_port(sn):
    """The console's serial port of the Marble sn: the third of its four."""
    from serial.tools import list_ports

    from uspas_llrf.cli import fpga
    if not sn:
        raise CliError('the USB console needs the serial number: add --sn')
    marble = fpga.find_marble(sn)
    ports = [p.device for p in list_ports.comports()
             if p.serial_number == marble and (p.vid, p.pid) == fpga.FTDI_ID and (p.location or '').endswith('.2')]
    if len(ports) != 1:
        raise CliError(f'no console port of Marble {marble} on USB')
    return ports[0]


def connect(t, via=None):
    """(console, how it is connected). via: 'leep', 'uart', or None for LEEP
    if the board has it, else USB."""
    why = None
    if via != 'uart':
        from uspas_llrf.cli import reg
        try:
            if not t.ip:
                raise CliError(f'no address follows from serial number {t.sn}: add --ip')
            dev = reg.connect(t.ip, t.port)
            if all(n in dev.regmap for n in REGS):
                return LeepConsole(dev), f'LEEP, {t.ip}'
            dev.close()
            raise CliError("the board's bitstream has no console over LEEP")
        except CliError as e:
            if via == 'leep':
                raise
            why = e
    try:
        port = usb_port(t.sn)
    except CliError as e:
        raise CliError(f'{why}; over USB: {e}' if why else str(e))
    return UartConsole(port), f'USB, {port}' + (f' ({why})' if why else '')


class Screen:
    """Prints the console's bytes; a character may come in two pieces."""

    def __init__(self):
        self.decode = codecs.getincrementaldecoder('utf-8')('replace').decode
        self.newline = True  # the cursor is at the start of a line

    def __call__(self, data):
        if text := self.decode(data).replace('\r\n', '\n'):
            sys.stdout.write(text)
            sys.stdout.flush()
            self.newline = text.endswith('\n')


def send(con, keys, show, start=3.0, quiet=1.5, timeout=15.0):
    """Send the keys one by one, and print until each reply has gone quiet.
    start: seconds to wait for its first byte, as the firmware looks at the
    keys between its status updates, of up to a second. False: no reply to
    the last key."""
    got = False
    for key in keys.encode():
        con.write(bytes([key]))
        got = False
        t_end = time.monotonic() + timeout
        t_quiet = time.monotonic() + start
        while time.monotonic() < min(t_end, t_quiet):
            data = con.read()
            if data:
                show(data)
                got = True
                t_quiet = time.monotonic() + quiet
            time.sleep(POLL)
    return got


def interact(con):
    """A prompt for one command at a time, until 'exit', Ctrl+D or Ctrl+C.
    Output that comes without a command is printed too."""
    fd, show = sys.stdin.fileno(), Screen()

    def prompt():
        show(b'> ' if show.newline else b'\n> ')

    try:
        prompt()
        while True:
            if data := con.read():
                show(b'\n' + data)
                prompt()
            if not select.select([fd], [], [], POLL)[0]:
                continue
            line = os.read(fd, 256)  # the terminal hands over whole lines
            cmd = line.decode(errors='replace').strip()
            if not line or cmd in ('exit', 'quit'):
                return
            show.newline = line.endswith(b'\n')  # the terminal echoed it
            if len(cmd) > 1 or not cmd.isascii() or not cmd.isprintable():
                show(b"a command is one character; '?' lists them, 'exit' leaves\n")
            elif cmd and not send(con, cmd, show, quiet=0.5):
                show(b'(no answer)\n')
            prompt()
    except KeyboardInterrupt:
        return


def run(sn, ip, port, via=None, keys=None):
    t = target.resolve(sn, ip, port)
    if keys is None and not sys.stdin.isatty():
        raise CliError("the console needs a terminal; --send '?' sends keys and prints the reply")
    if keys is not None and REBOOT in keys.encode():
        raise CliError('Ctrl+T resets the CPU, and is not sent')
    con, how = connect(t, via)
    try:
        print(f'console over {how}' + ('' if keys is not None else "; '?' lists the commands, 'exit' or Ctrl+D leaves"),
              file=sys.stderr)
        if keys is not None:
            send(con, keys, Screen())
        else:
            interact(con)
            print(file=sys.stderr)
    finally:
        con.close()
