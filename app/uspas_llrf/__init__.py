"""uspas_llrf: the LLRF app (Dash, LEEP, Modbus tools), the Marble shell's
testbench and the notebooks' helpers, on top of uspas_llrf_core.

The core's names (LLRFShell, RX, DDS, ...) are re-exported, and with LLRFApp
and the Dash app they load on first use: importing the package does not
start Dash or LEEP.
"""
from importlib import import_module

import uspas_llrf_core

_EXPORTS = {
    'LLRFApp': '.app.app',
    'create_dash_app': '.app.dash', 'run_dash': '.app.dash',
}
__all__ = sorted(set(uspas_llrf_core.__all__) | set(_EXPORTS))


def __getattr__(name):
    if name in _EXPORTS:
        value = getattr(import_module(_EXPORTS[name], __name__), name)
    elif name in uspas_llrf_core.__all__:
        value = getattr(uspas_llrf_core, name)
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))
