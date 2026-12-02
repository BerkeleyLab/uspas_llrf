"""Check a cdc_snitch report (topsim_cdc.txt: the top-level Yosys CDC check)
against its waivers: every BAD crossing must match a waiver, or the check
fails. cdc_snitch itself has no waivers and exits non-zero on any BAD.

The waiver file has one waiver per line, `<regex> # <reason>`, matched
against the BAD line's net name (`<cell>:<pin>`); blank lines and lines
starting with # are skipped. A waiver that matches nothing is listed (it may
be stale) without failing.

    python3 yosys_cdc_check.py REPORT WAIVERS
"""
import argparse
import re
import sys


def waivers(path):
    out = []
    for line in open(path):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        pat, _, reason = line.partition(' # ')
        out.append((re.compile(pat.strip()), reason.strip()))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('report')
    ap.add_argument('waivers')
    a = ap.parse_args()
    ws = waivers(a.waivers)
    used = [0] * len(ws)
    bad, counts = [], {'OK1': 0, 'CDC': 0, 'OKX': 0, 'BAD': 0}
    for line in open(a.report):
        f = line.split()
        if f and f[0] in counts:
            counts[f[0]] += 1
        if not f or f[0] != 'BAD':
            continue
        name = next(x for x in f[1:] if ':' in x)  # after the optional "magic"
        hits = [i for i, (p, _) in enumerate(ws) if p.search(name)]
        for i in hits:
            used[i] += 1
        if not hits:
            bad.append(line.strip())
    if not sum(counts.values()):
        sys.exit(f'{a.report}: no crossings listed, the check did not finish')
    print('  '.join(f'{k}: {v}' for k, v in counts.items()))
    for (p, r), n in zip(ws, used):
        print(f'waived {n:3d}  {p.pattern}  ({r})' if n else f'unused      {p.pattern}')
    if bad:
        print('\n'.join(bad))
        sys.exit(f'Yosys CDC check failed: {len(bad)} BAD crossing(s) not waived '
                 '(fix them, or add a waiver with its reason)')
    print('Yosys CDC check passed')


if __name__ == '__main__':
    main()
