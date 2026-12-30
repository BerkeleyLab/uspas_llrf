"""The LLRF application. Names load on first use: LLRFApp does not start Dash."""
from importlib import import_module

_EXPORTS = {'LLRFApp': '.app', 'create_dash_app': '.dash', 'run_dash': '.dash'}
__all__ = sorted(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(_EXPORTS[name], __name__), name)
    globals()[name] = value
    return value
