"""`uspas-llrf-core config`: where the installed core's files are, for a build
that compiles the core from its installation (as cocotb-config names
cocotb's makefiles). This repository's dir_list.mk takes RTL_DIR from
--rtl-dir and the register-map generator from --pkg-dir (plan step 21b)."""
import argparse
import sys

from . import paths


def main(argv=None):
    p = argparse.ArgumentParser(prog='uspas-llrf-core config', description=(__doc__ or '').split('\n\n')[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--rtl-dir', action='store_true',
                   help="the core's RTL: the wheel's, or this repository's rtl/ for an editable install")
    g.add_argument('--pkg-dir', action='store_true', help='the package directory (regmap.py, regdecl.py, model/)')
    g.add_argument('--bedrock-check', metavar='PATH',
                   help="list the bedrock files the core uses that differ in this bedrock checkout from the "
                        "shipped ones; exit status 1 if any do")
    a = p.parse_args(argv)
    if a.rtl_dir:
        print(paths.rtl_root())
        return 0
    if a.pkg_dir:
        print(paths.PKG_DIR)
        return 0
    diff = paths.bedrock_diff(a.bedrock_check)
    for f in diff:
        print(f"{a.bedrock_check}/{f} differs from the shipped file")
    return 1 if diff else 0


if __name__ == '__main__':
    sys.exit(main())
