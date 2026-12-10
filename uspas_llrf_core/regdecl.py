"""Register declarations and address allocation for a localbus block, shared
by the register maps of llrf_shell (regmap.py) and marble_bsp
(platform/marble_zest/bsp/bsp_regmap.py). Each map declares its rw registers (Reg), status
words (Status), readback windows (Block) and aliases (Alias) with these
classes, allocates the rw addresses with allocate(), and writes its own
outputs; nothing here knows either block.

rw register addresses are allocated as newad did (newad.py -l -m): largest
tables first, then by name.

This module uses the standard library only: the block builds run their map
as a script, without importing the uspas_llrf_core package.
"""
import dataclasses
from dataclasses import dataclass
from enum import IntEnum
from typing import Optional

LB_HI = 17           # localbus segment address MSB (newad -w)
MIRROR_MAX_AW = 5    # registers and tables up to 2^5 entries are mirrored


@dataclass
class Reg:
    """One rw register (aw == 0) or register table (aw > 0, a dpram).

    domain: clock domain of the register; a map checks its own domains.
    kind: 'rw' holds the written value; 'strobe' is high for one cycle
    after the write (newad single-cycle).
    inst: block instance that takes the register as a member of its config
    struct <inst>_cfg_t, or as a table port; the member (port) name is the
    register name without the '<inst>_' prefix.
    index: element of an instance array: the register is member port of
    cfg_<domain>.<inst>[index] and is named <inst><index>_<port> (D21:
    loopN_<port>) or <inst>_<index>_<port> (LEMP's trig_N_<port>).
    enum: IntEnum of the register (or table entry) encoding.
    init: value the firmware writes at boot; None: not written.
    """
    name: str
    width: int = 1
    domain: str = 'lb'
    kind: str = 'rw'
    signed: bool = False
    aw: int = 0
    inst: Optional[str] = None
    index: Optional[int] = None
    enum: Optional[type[IntEnum]] = None
    init: Optional[int] = None
    description: str = ''

    def __post_init__(self):
        assert self.kind in ('rw', 'strobe'), (self.name, self.kind)
        assert not (self.aw and self.kind != 'rw'), self.name
        assert not self.inst or self.name.startswith(self.prefix), self.name
        assert self.index is None or (self.inst and not self.aw), self.name
        assert not (self.init is not None and (self.aw or self.kind != 'rw')), self.name
        if self.enum is not None:
            for e in self.enum:
                self.value(e)
        if self.init is not None:
            self.init = self.value(self.init)

    @property
    def prefix(self):
        if self.index is None:
            return f'{self.inst}_'
        p = f'{self.inst}{self.index}_'
        return p if self.name.startswith(p) else f'{self.inst}_{self.index}_'

    @property
    def port(self):
        assert self.inst is not None, self.name
        return self.name[len(self.prefix):]

    def value(self, v):
        """v as the register holds it: an int (or enum member) in range."""
        v = self.enum(v) if self.enum else int(v)
        lo, hi = (-(1 << (self.width - 1)), 1 << (self.width - 1)) if self.signed else (0, 1 << self.width)
        if not lo <= v < hi:
            raise ValueError(f"{self.name}: {v} does not fit {'signed' if self.signed else 'unsigned'}"
                             f" {self.width} bits")
        return v


@dataclass
class Status:
    """Read-only status word at addr, in a 16-word bank; domain is the clock
    domain of the value, which a map checks."""
    name: str
    width: int
    addr: int
    domain: str = 'lb'
    signed: bool = False
    description: str = ''

    def __post_init__(self):
        assert 0 < self.width <= 32, self.name


@dataclass
class Block:
    """Readback window [base, base + 2^aw) of a block (memory or flag word).
    The block drives port (port[index] for arrays) with the 32-bit word.
    write: the window is also written (lb_clk domain); the register file
    then outputs the write strobe wr_<port without rd_> ([index])."""
    name: str
    base: int
    aw: int
    width: int
    port: str
    index: Optional[int] = None
    signed: bool = False
    description: str = ''
    write: bool = False

    def __post_init__(self):
        assert self.base % (1 << self.aw) == 0, self.name
        assert self.port.startswith('rd_'), self.name

    @property
    def wr_port(self):
        return 'wr_' + self.port[len('rd_'):]


@dataclass
class Alias:
    """Register map entry over (part of) a window, with no decode of its own."""
    name: str
    base: int
    aw: int
    width: int
    signed: bool = False
    description: str = ''


@dataclass
class RegMap:
    regs: list
    status: list
    blocks: list
    aliases: list = dataclasses.field(default_factory=list)


def check(regs):
    """No duplicate names; each instance in one domain, its elements alike."""
    names = [r.name for r in regs]
    dup = sorted({n for n in names if names.count(n) > 1})
    assert not dup, f"duplicate registers {dup}"
    for inst, cfg in inst_cfgs(regs).items():
        assert len({r.domain for rs in cfg for r in rs}) == 1, f"instance {inst} spans domains"
        ports = [sorted(r.port for r in rs) for rs in cfg]
        assert all(p == ports[0] for p in ports), f"elements of instance {inst} differ"


def inst_cfgs(regs):
    """{inst: [registers of element 0, element 1, ...]} of the config
    struct members (tables excluded); one element unless indexed."""
    cfg = {}
    for r in regs:
        if r.inst and not r.aw:
            cfg.setdefault(r.inst, {}).setdefault(r.index, []).append(r)
    for inst, el in cfg.items():
        assert list(el) == [None] or sorted(el) == list(range(len(el))), f"instance {inst}: indices {list(el)}"
    return {inst: [el[k] for k in sorted(el, key=lambda k: k or 0)] for inst, el in cfg.items()}


def allocate(regs, base):
    """Addresses as newad assigns them, from base: largest tables first, then
    by name, each naturally aligned; the mirror covers the registers and
    tables of up to 2^MIRROR_MAX_AW entries. Returns ({name: addr},
    mirror_base, mirror_aw)."""
    order = sorted(sorted(regs, key=lambda r: r.name), key=lambda r: r.aw, reverse=True)
    small = [r for r in order if r.aw <= MIRROR_MAX_AW]
    mirror_aw = sum(1 << r.aw for r in small).bit_length()
    mirror_base = None
    addr = {}
    for r in order:
        size = 1 << r.aw
        if mirror_base is None and r.aw <= MIRROR_MAX_AW:
            base = -(-base >> mirror_aw) << mirror_aw
            mirror_base = base
        base = -(-base >> r.aw) << r.aw
        addr[r.name] = base
        base += size
    assert mirror_base is not None, "no register to mirror"
    return addr, mirror_base, mirror_aw


def ext32(expr, width, signed):
    """Verilog: expr (width bits) extended to 32 bits."""
    if width == 32:
        return expr
    fill = f"{{{32 - width}{{{expr}[{width - 1}]}}}}" if signed else f"{32 - width}'b0"
    return f"{{{fill}, {expr}}}"
