#!/usr/bin/env python
"""C header with the localbus addresses of a leep JSON register map
(llrf_shell.json, marble_bsp.json): the command line over
uspas_llrf_core/c_header.py."""
import argparse
import json
import sys
from pathlib import Path

try:
    from uspas_llrf_core.c_header import generate_header
except ImportError:  # the core package not installed: this checkout's
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
    from uspas_llrf_core.c_header import generate_header

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument('-i', '--input', required=True, type=Path, help='JSON file')
    parser.add_argument('-o', '--output', required=True, type=Path, help='C header file')
    args = parser.parse_args()
    with open(args.input) as s:
        regmap = json.load(s)
    args.output.write_text(generate_header(args.input, args.output, regmap))
