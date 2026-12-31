"""ullrf_cli reg: read and write registers by name, as the leep tool does.

leep does the network part. The output is made here: leep 1.0.3's own dump
stops at a signed array (numpy 2: "Python integer 4294967295 out of bounds
for int32"). It works on any board with a register map in its ROM, also
without this repository's design settings.

All arguments are checked against the board's map before the first write.
"""
import difflib
import re
import time

import numpy as np

from uspas_llrf.cli.target import CliError

LINE = 8      # array entries per line
SHORT = 8     # array entries that dump shows without --full
SYNTAX = 'NAME, NAME=VALUE, NAME=V0,V1,..., with +OFFSET or :COUNT after the name of an array'


def connect(ip, port, timeout=5.0):
    from leep import RomError
    from leep.raw import LEEPDevice
    t_end = time.monotonic() + timeout
    while True:  # the first packets may wait for ARP
        try:
            return LEEPDevice(f'{ip}:{port}', timeout=0.5)
        except (OSError, RuntimeError, RomError) as e:
            if time.monotonic() >= t_end:
                raise CliError(f'no answer from {ip}:{port} within {timeout:g} s ({type(e).__name__}); is the board '
                               'programmed, and is this computer on its network?')
        time.sleep(0.3)


def number(text):
    try:
        return int(text, 0)
    except ValueError:
        raise CliError(f'{text!r} is not a whole number (decimal, 0x... or 0b...)')


def names(regmap):
    return sorted(n for n in regmap if not n.startswith('__'))


def value(name, info, text):
    """A value to write, checked against the register's width. A signed
    register takes a signed number, or its bits as 0x... or 0b..."""
    v, w = number(text), info['data_width']
    signed = info.get('sign') == 'signed'
    bits = text.lower().startswith(('0x', '0b'))
    lo = -(1 << (w - 1)) if signed else 0
    hi = (1 << (w - 1) if signed and not bits else 1 << w) - 1
    if not lo <= v <= hi:
        raise CliError(f'{name}={text}: outside {lo} to {hi} ({w} bits, {"signed" if signed else "unsigned"})')
    return v - (1 << w) if signed and v >> (w - 1) == 1 else v


def parse(regmap, text):
    """(name, offset, count, values or None to read)"""
    m = re.fullmatch(r'\s*(\w+)\s*(?:\+\s*(\w+))?\s*(?::\s*(\w+))?\s*(?:=(.*))?', text)
    if not m:
        raise CliError(f'{text!r}: expected {SYNTAX}')
    name, offset, count, vals = m.groups()
    if name.startswith('__') or name not in regmap:
        near = [n for n in names(regmap) if name.lower() in n.lower()][:8] or difflib.get_close_matches(name, regmap)
        raise CliError(f'the board has no register {name!r}' + (f'; similar: {", ".join(near)}' if near else ''))
    info = regmap[name]
    size, access = 1 << info.get('addr_width', 0), info.get('access', 'rw')
    offset = number(offset) if offset else 0
    if vals is None:
        if 'r' not in access:
            raise CliError(f'{name} can only be written, not read back')
        count = number(count) if count else size - offset
    else:
        if count:
            raise CliError(f'{text!r}: :COUNT is only for reading')
        if 'w' not in access:
            raise CliError(f'{name} is read only')
        vals = [value(name, info, v.strip()) for v in vals.split(',')]
        count = len(vals)
    if count < 1 or offset + count > size:
        raise CliError(f'{text!r}: outside the register, which has ' + (f'{size} entries' if size > 1 else 'one entry'))
    return name, offset, count, vals


def read(dev, items):
    """Lists of int for [(name, count, offset)]."""
    try:
        vals = dev.reg_read_size(items, instance=None)
    except (OSError, RuntimeError) as e:
        raise CliError(f'no answer while reading {items[0][0]}' + (' and others' if len(items) > 1 else '')
                       + f' ({type(e).__name__})')
    return [[int(v) for v in np.atleast_1d(x)] for x in vals]


def write(dev, name, vals, offset):
    try:
        dev.reg_write_offset([(name, [v & 0xffffffff for v in vals], offset)], instance=None)
    except (OSError, RuntimeError) as e:
        raise CliError(f'no answer while writing {name} ({type(e).__name__}): it may or may not be written; '
                       'later arguments were not')


def show(info, v):
    """Decimal, and the register's bits in hex."""
    w = info.get('data_width', 32)
    return f'{v} (0x{v & ((1 << w) - 1) if v < 0 else v:x})'


def lines(name, info, vals, offset=0, width=0):
    size = 1 << info.get('addr_width', 0)
    if size == 1:
        return [f'{name:{width}}  {show(info, vals[0])}']
    if len(vals) == 1:
        return [f'{f"{name}+{offset}":{width}}  {show(info, vals[0])}']
    out = [f'{name:{width}}  {len(vals)} of {size} entries' if len(vals) < size else f'{name:{width}}  {size} entries']
    for k in range(0, len(vals), LINE):
        out.append(f'  {f"+{offset + k}":>7}: ' + ' '.join(str(v) for v in vals[k:k + LINE]))
    return out


def dump(dev, text='', full=False):
    """{name: values} of the registers whose name contains text; None for one
    that can only be written. Arrays: the first SHORT entries, or all."""
    found = [n for n in names(dev.regmap) if text.lower() in n.lower()]
    if not found:
        raise CliError(f'the board has no register with {text!r} in its name')
    readable = [n for n in found if 'r' in dev.regmap[n].get('access', 'rw')]
    size = {n: 1 << dev.regmap[n].get('addr_width', 0) for n in readable}
    vals = dict(zip(readable, read(dev, [(n, size[n] if full else min(size[n], SHORT), 0) for n in readable])))
    return {n: vals.get(n) for n in found}


def dump_text(regmap, data):
    width = max(map(len, data))
    out = []
    for name, vals in data.items():
        size = 1 << regmap[name].get('addr_width', 0)
        if vals is None:
            out.append(f'{name:{width}}  - (write only)')
        elif 1 < len(vals) <= SHORT:  # an array on one line
            more = f' ... ({size} entries)' if len(vals) < size else ''
            out.append(f'{name:{width}}  ' + ' '.join(map(str, vals)) + more)
        else:
            out += lines(name, regmap[name], vals, width=width)
    return '\n'.join(out)


def run(ip, port, args, full=False, as_json=False):
    """Prints the registers; returns nothing. args: ['dump', TEXT] or a list
    of reads and writes, done in order."""
    import json
    if args[0] == 'dump':
        if len(args) > 2:
            raise CliError("'reg dump' takes at most one text to look for")
        dev = connect(ip, port)
        data = dump(dev, *args[1:], full=full)
        print(json.dumps(data) if as_json else dump_text(dev.regmap, data))
        return
    dev = connect(ip, port)
    todo = [parse(dev.regmap, a) for a in args]  # all, before the first write
    data = {}
    for name, offset, count, vals in todo:
        info = dev.regmap[name]
        if vals is not None:
            write(dev, name, vals, offset)
        if 'r' in info.get('access', 'rw'):
            got, = read(dev, [(name, count, offset)])
            data[name if not offset else f'{name}+{offset}'] = got
            if not as_json:
                print('\n'.join(lines(name, info, got, offset)))
        elif not as_json:
            print(f'{name}  written, cannot be read back')
    if as_json:
        print(json.dumps(data))
