"""Checks of a register map, for any repository that defines designs on the
core (plan step 21c): the core's tests run them on the base and core-only
maps, the Marble repository's on its designs, a guest on its own design.
Each returns a list of errors, empty when the map passes."""
import re

from . import paths, regmap


def allocation_errors(regs):
    """rw registers are naturally aligned, do not overlap and sit in the
    mirror (regmap.allocate)."""
    addr, mirror_base, mirror_aw = regmap.allocate(regs)
    errors = [] if mirror_base == regmap.RW_BASE else [f"mirror at {mirror_base:#x}, not {regmap.RW_BASE:#x}"]
    used = set()
    for r in regs:
        a, size = addr[r.name], 1 << r.aw
        if a % size:
            errors.append(f"{r.name}: {a:#x} not aligned to {size}")
        if not (mirror_base <= a and a + size <= mirror_base + (1 << mirror_aw)):
            errors.append(f"{r.name}: {a:#x} outside the mirror")
        span = set(range(a, a + size))
        if used & span:
            errors.append(f"{r.name}: overlaps")
        used |= span
    return errors


def readback_window_errors(m):
    """Every llrf_shell.json entry of the map is inside a readback window of
    the generated mux (regmap.windows() also rejects overlapping windows).
    An alias such as LEMP's iq_buf may also cover unmapped space, but of the
    decoded windows only signal buffers, whole (§2.4)."""
    wins = [(name, base, base + (1 << aw)) for name, base, aw, _ in regmap.windows(m)]
    aliases = {a.name for a in m.aliases}
    errors = []
    for name, e in regmap.shell_json(m).items():
        lo, hi = e['base_addr'], e['base_addr'] + (1 << e['addr_width'])
        hits = [(w, a, b) for w, a, b in wins if a < hi and lo < b]
        if name in aliases and e['addr_width'] > 0 and name.endswith('_buf'):
            errors += [f"{name} covers part of {w}" for w, a, b in hits
                       if not (w.endswith('_buf') and lo <= a and b <= hi)]
            continue
        covered = sum(min(hi, b) - max(lo, a) for _, a, b in hits)
        if covered != hi - lo:
            errors.append(f"{name}: [{lo:#x}, {hi:#x}) not fully decoded")
    return errors


# --- block config structs: <inst>_cfg_t in llrf_core_pkg.sv, llrf_shell_pkg.sv

def pkg_files():
    """The core's two packages, in the source tree or the installed core."""
    core = paths.rtl_root() / 'core'
    return core / 'llrf_core_pkg.sv', core / 'llrf_shell_pkg.sv'


def pkg_text():
    """The generated configuration package (base map), then both packages,
    the core's first (the shell's uses its parameters)."""
    cfg = regmap.core_pkg_sv(regmap.load_map(), 'check')
    return cfg + ''.join(f.read_text() for f in pkg_files())


CFG_STRUCT = re.compile(r"typedef struct packed \{([^{}]*)\}\s*(\w+)_cfg_t;")
CFG_MEMBER = re.compile(r"^\s*logic\s+(signed\s+)?(?:\[([\w+\- ]+):(\d+)\])?\s*(\w+);[ \t]*(//\s*strobe)?", re.M)


def pkg_params(text):
    """{name: value} of the integer localparams in text; a value is a number
    or a sum or difference of numbers and earlier localparams (N_ADC + N_DRIVE),
    package-qualified or not (llrf_core_cfg_pkg::N_ADC)."""
    params = {}
    for m in re.finditer(r"localparam int (\w+) = ([\w+\-: ]+);", re.sub(r"\b\w+::", "", text)):
        terms = re.findall(r"([+-]?)\s*(\w+)", m[2])
        if all(t.isdigit() or t in params for _, t in terms):
            params[m[1]] = sum((-1 if sign == '-' else 1) * (int(t) if t.isdigit() else params[t])
                               for sign, t in terms)
    return params


def cfg_structs(text):
    """{inst: {member: (width, signed, strobe)}} of the <inst>_cfg_t types in
    text; a member's MSB may use the package's localparams (PULSE_AW-1)."""
    params = pkg_params(text)

    def msb(expr):  # N, NAME or NAME+-N
        m = re.fullmatch(r"\s*(\w+)\s*(?:([+-])\s*(\d+))?\s*", expr)
        assert m, expr
        base = int(m[1]) if m[1].isdigit() else params[m[1]]
        return base + (int(m[3]) if m[2] == '+' else -int(m[3]) if m[2] else 0)
    return {m[2]: {f[4]: (msb(f[2]) - int(f[3]) + 1 if f[2] else 1, bool(f[1]), bool(f[5]))
                   for f in CFG_MEMBER.finditer(m[1])}
            for m in CFG_STRUCT.finditer(text)}


def cfg_struct_errors(regs):
    """The registers of each block instance are the members of its
    <inst>_cfg_t: same names (a mismatch also fails to compile), widths,
    signedness and kind (`// strobe` members are strobe registers). The
    monitor_inlk tables have INLK_AW address bits."""
    text = pkg_text()
    structs = cfg_structs(text)
    errors = []
    for inst, elements in regmap.inst_cfgs(regs).items():
        members = structs.get(inst)
        if members is None:
            errors.append(f"instance {inst}: no {inst}_cfg_t in the core's packages")
            continue
        for rs in elements:
            got = {r.port: (r.width, r.signed, r.kind == 'strobe') for r in rs}
            errors += [f"{inst}_cfg_t.{p}: (width, signed, strobe) {members.get(p)}, register {rs[0].prefix}{p} {v}"
                       for p, v in got.items() if members.get(p) != v]
            errors += [f"{inst}_cfg_t.{p}: no register" for p in members if p not in got]
    inlk_aw = pkg_params(text)['INLK_AW']
    errors += [f"{r.name}: aw {r.aw}, INLK_AW {inlk_aw}" for r in regs if r.inst == 'inlk' and r.aw and r.aw != inlk_aw]
    return errors


def dsp_status_errors(m):
    """MAP_DSP_STATUS_ADDR, axil_lb_bridge's prefill address, is slot 0 of
    the dsp status bank (evr_live_ts_lo), and the bank's other status words
    are its 16 slots."""
    dsp = {s.name: s.addr for s in m.status if s.domain == 'dsp'}
    errors = []
    if dsp.get('evr_live_ts_lo') != regmap.DSP_STATUS_BASE:
        errors.append(f"evr_live_ts_lo at {dsp.get('evr_live_ts_lo')}, not {regmap.DSP_STATUS_BASE:#x}")
    errors += [f"{n}: {a:#x} outside the dsp status bank" for n, a in dsp.items()
               if a >> 4 != regmap.DSP_STATUS_BASE >> 4]
    if f"MAP_DSP_STATUS_ADDR = 18'h{regmap.DSP_STATUS_BASE:05x};" not in regmap.pkg_sv(m, 'check'):
        errors.append("MAP_DSP_STATUS_ADDR is not the bank's slot 0")
    return errors


def map_errors(m):
    """All of the above for a loaded map (regmap.load_map)."""
    return (allocation_errors(m.regs) + readback_window_errors(m) + cfg_struct_errors(m.regs)
            + dsp_status_errors(m))
