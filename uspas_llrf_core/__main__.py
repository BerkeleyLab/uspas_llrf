"""uspas-llrf-core: the core's command line.

    uspas-llrf-core gen ...    an IP directory for a guest (gen.py)
    uspas-llrf-core test ...   the core's testbench on that IP (tb/runner.py;
                               needs the [test] extra and Verilator)
    uspas-llrf-core config ... where the installed core's files are, for a
                               build that compiles it (config.py)
"""
import sys


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__.strip())
        return 0 if argv else 2
    cmd, rest = argv[0], argv[1:]
    if cmd == 'gen':
        from . import gen
        gen.main(rest)
        return 0
    if cmd == 'config':
        from . import config
        return config.main(rest)
    if cmd == 'test':
        from .tb import runner
        return runner.main(rest)
    print(f"unknown command {cmd!r}\n\n{__doc__.strip()}", file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main())
