"""ullrf_cli console without hardware: LEEP against a model of marble_bsp's
console registers, the choice between LEEP and USB, and the terminal. The
gateware itself: marble_bsp_tb.v and topsim_test.py."""
import os
import pty
import threading
import time

import pytest

from uspas_llrf import cli
from uspas_llrf.cli import console, fpga, reg
from uspas_llrf.cli.target import CliError, Target

OUT, OUT_N, IN, IN_N = 0x45000, 0x42009, 0x46000, 0x4200a


class Dev:
    """The console registers; the CPU answers each key with reply(key)."""

    def __init__(self, count=0, new=True, reply=lambda k: b'<%c>' % k):
        self.regmap = {n: dict(base_addr=a, addr_width=12 if a == OUT else 0)
                       for n, a in zip(console.REGS, (OUT, OUT_N, IN, IN_N))} if new else {}
        self.mem, self.out, self.in_, self.reply = bytearray(4096), count, count, reply
        self.typed, self.room, self.repeat, self.drop = b'', 1 << 30, False, 0
        self.closed = False

    def cpu(self, data):
        for b in data:
            self.mem[self.out % 4096] = b
            self.out = (self.out + 1) & 0xffffffff

    def exchange(self, addrs, values=None):
        if self.drop:
            self.drop -= 1
            raise OSError('timed out')
        for _ in range(2 if self.repeat and values else 1):  # a packet sent twice
            for a, v in zip(addrs, values or []):
                assert a == IN
                if v >> 8 == self.in_ & 0xff and self.room:
                    self.in_, self.room = (self.in_ + 1) & 0xffffffff, self.room - 1
                    self.typed += bytes([v & 0xff])
                    self.cpu(self.reply(v & 0xff))
        return [self.mem[a - OUT] if OUT <= a < OUT + 4096 else {OUT_N: self.out, IN_N: self.in_, IN: 0}[a]
                for a in addrs]

    def close(self):
        self.closed = True


@pytest.mark.parametrize('count', [0, 4090, 0xfffffffe])
def test_read_write(count):
    dev = Dev(count)
    con = console.LeepConsole(dev)
    assert con.read() == b''
    dev.repeat = True  # each byte is taken once all the same
    con.write(b'?m')
    assert dev.typed == b'?m' and con.read() == b'<?><m>' and con.read() == b''
    dev.drop = 2
    dev.cpu(b'x' * 50)
    assert con.read() == b'x' * 50
    con.write(bytes(range(200)) * 2)
    assert dev.typed[2:] == bytes(range(200)) * 2


def test_lost_and_reprogrammed():
    dev = Dev(100)
    con = console.LeepConsole(dev)
    dev.cpu(bytes(n % 251 for n in range(5000)))
    assert con.read() == b'\n[904 bytes lost]\n' + bytes(n % 251 for n in range(904, 5000))
    dev.out = 0
    dev.cpu(b'boot')
    assert b'programmed again' in con.read() and con.read() == b'boot'


def test_full(monkeypatch):
    dev = Dev()
    con = console.LeepConsole(dev)
    dev.room = 3
    threading.Timer(0.3, lambda: setattr(dev, 'room', 100)).start()
    con.write(b'0123456789')
    assert dev.typed == b'0123456789'
    t = iter(range(100))
    monkeypatch.setattr(console.time, 'monotonic', lambda: next(t))
    dev.room = 0
    with pytest.raises(CliError, match='does not take'):
        con.write(b'a')


def test_choice(monkeypatch):
    t = Target('37', '192.0.2.37', 803, 'test')
    uart = type('Uart', (), {'__init__': lambda self, port: setattr(self, 'port', port)})
    monkeypatch.setattr(console, 'UartConsole', uart)
    monkeypatch.setattr(console, 'usb_port', lambda sn: f'tty{sn}')
    dev = Dev()
    monkeypatch.setattr(reg, 'connect', lambda ip, port: dev)
    con, how = console.connect(t)
    assert isinstance(con, console.LeepConsole) and how.startswith('LEEP')
    assert console.connect(t, 'uart')[0].port == 'tty37'
    dev = Dev(new=False)  # an older bitstream
    con, how = console.connect(t)
    assert con.port == 'tty37' and 'no console over LEEP' in how and dev.closed
    with pytest.raises(CliError, match='no console over LEEP'):
        console.connect(t, 'leep')

    def no_answer(ip, port):
        raise CliError('no answer')
    monkeypatch.setattr(reg, 'connect', no_answer)
    assert 'no answer' in console.connect(t)[1]


def test_usb_port(monkeypatch):
    from serial.tools import list_ports
    port = type('Port', (), dict(vid=fpga.FTDI_ID[0], pid=fpga.FTDI_ID[1], product='Marble'))
    ports = []
    for k, (sn, n) in enumerate((sn, n) for sn in ('000037', '000042') for n in range(4)):
        p = port()
        p.serial_number, p.device, p.location = sn, f'/dev/ttyUSB{k}', f'1-{sn[-1]}:1.{n}'
        ports.append(p)
    monkeypatch.setattr(list_ports, 'comports', lambda: ports)
    assert console.usb_port('42') == '/dev/ttyUSB6'
    with pytest.raises(CliError, match='add --sn'):
        console.usb_port(None)
    with pytest.raises(CliError, match='no Marble'):
        console.usb_port('61')


def test_send(monkeypatch, capsys):
    dev = Dev(reply=lambda k: 'µ %c\n'.encode() % k)
    monkeypatch.setattr(reg, 'connect', lambda ip, port: dev)
    cli.run(['console', '--ip', '192.0.2.37', '--send', '?'])
    out = capsys.readouterr()
    assert out.out == 'µ ?\n' and 'LEEP, 192.0.2.37' in out.err and dev.closed
    with pytest.raises(CliError, match='resets the CPU'):
        cli.run(['console', '--ip', '192.0.2.37', '--send', '\x14'])


@pytest.mark.parametrize('leave', [b'exit\n', b'\x04'])
def test_terminal(monkeypatch, capsys, leave):
    """A command goes out on Enter, one at a time; words and Ctrl+T do not."""
    master, slave = pty.openpty()
    dev = Dev(reply=lambda k: b'' if k == ord('n') else b'<%c>' % k)
    monkeypatch.setattr(reg, 'connect', lambda ip, port: dev)
    send = console.send
    monkeypatch.setattr(console, 'send', lambda *a, **k: send(*a, **{**k, 'start': 0.3, 'quiet': 0.1}))
    with os.fdopen(slave) as stdin:
        monkeypatch.setattr(console.sys, 'stdin', stdin)
        run = threading.Thread(target=cli.run, args=(['console', '--ip', '192.0.2.37'],))
        run.start()
        os.write(master, b'?')
        time.sleep(0.3)
        assert dev.typed == b''
        for line in (b'\n', b'help\n', b'\x14\n', b'\n', b'n\n', b'm\n'):
            os.write(master, line)
            time.sleep(0.5)
        assert dev.typed == b'?nm'
        dev.cpu(b'news\n')
        time.sleep(0.2)
        os.write(master, leave)
        run.join(5)
        assert not run.is_alive() and dev.typed == b'?nm' and dev.closed
    os.close(master)
    out = capsys.readouterr().out
    word = "a command is one character; '?' lists them, 'exit' leaves\n> "
    assert out == f'> <?>\n> {word}{word}> (no answer)\n> <m>\n> \nnews\n> '
