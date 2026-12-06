"""Summary of Vivado's CDC report (report_cdc, marble_zest_top.tcl), and its
check against a design's recorded baseline (plan step 14e).

The summary is the report's first table, count per ID and severity, and the
waived endpoints per ID (cdc_waivers.tcl). The check fails when a Critical
count is above the baseline's or a Critical ID is new: a new crossing that
is neither synchronized nor waived. Other changes are listed, and pass.

    python3 cdc_summary.py REPORT                     print the summary
    python3 cdc_summary.py REPORT --write BASELINE    record it
    python3 cdc_summary.py REPORT --check BASELINE    check it
"""
import argparse
import json
import re
import sys


def summary(text):
    """{'Critical': {id: count}, 'Warning': ..., 'Info': ..., 'Waived': ...}"""
    out = {'Critical': {}, 'Warning': {}, 'Info': {}, 'Waived': {}}
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if re.match(r'ID\s+Severity\s+Count\s+Description', line):
            for row in lines[i + 2:]:
                m = re.match(r'(CDC-\d+)\s+(Critical|Warning|Info)\s+(\d+)\s', row)
                if not m:
                    break
                out[m.group(2)][m.group(1)] = int(m.group(3))
            break
    for i, line in enumerate(lines):
        if re.match(r'ID\s+Waived Endpoints\s*$', line):
            for row in lines[i + 2:]:
                m = re.match(r'(CDC-\d+)\s+(\d+)\s*$', row)
                if not m:
                    break
                out['Waived'][m.group(1)] = int(m.group(2))
    return out


def check(now, base):
    """(failures, changes): Critical above the baseline, and every difference."""
    failures, changes = [], []
    for sev in ('Critical', 'Warning', 'Info', 'Waived'):
        for cid in sorted(set(now[sev]) | set(base.get(sev, {})),
                          key=lambda c: int(c.split('-')[1])):
            n, b = now[sev].get(cid, 0), base.get(sev, {}).get(cid, 0)
            if n != b:
                changes.append(f'{sev} {cid}: {b} -> {n}')
                if sev == 'Critical' and n > b:
                    failures.append(f'{sev} {cid}: {b} -> {n}')
    return failures, changes


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('report')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--write', metavar='BASELINE')
    g.add_argument('--check', metavar='BASELINE')
    a = ap.parse_args()
    now = summary(open(a.report).read())
    if not any(now.values()):
        sys.exit(f'{a.report}: no CDC summary table found')
    if a.write:
        with open(a.write, 'w') as f:
            json.dump(now, f, indent=2)
            f.write('\n')
        print(f'wrote {a.write}')
    elif a.check:
        failures, changes = check(now, json.load(open(a.check)))
        for c in changes:
            print(c)
        if failures:
            sys.exit('CDC check failed: Critical above the baseline (fix the crossing, '
                     'or waive it in platform/marble_zest/synth/cdc_waivers.tcl with its reason): '
                     + '; '.join(failures))
        print('CDC check passed' + (' (changes above)' if changes else ''))
    else:
        print(json.dumps(now, indent=2))


if __name__ == '__main__':
    main()
