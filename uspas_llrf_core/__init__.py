"""uspas_llrf_core: the portable LLRF core (plan §2.10): the register-map
generator (regmap, regdecl), the bit-accurate model of the gateware (model),
the RTL (rtl/) and the IP generator (gen, the uspas-llrf-core command).

Importing the package costs nothing: the names below load their module on
first use, so a guest that only generates an IP needs no numpy or scipy.
"""
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version('uspas_llrf_core')
except PackageNotFoundError:  # a source tree that is not installed
    __version__ = '0+unknown'

# name -> module (relative to this package) that defines it
_EXPORTS = {
    **dict.fromkeys(('wrap_phase', 'clip_int', 'to_signed', 'dsp_config', 'cav_config'), '.utils'),
    **dict.fromkeys(('RX', 'TX', 'DUC', 'DDC', 'DDS', 'dds_config_for_freq', 'PIController', 'BPM', 'CICFilter',
                     'CICSimple', 'CICSimple2', 'CICWaveRecorder', 'LLRFModule'), '.model.dsp'),
    **dict.fromkeys(('LLRFLoop', 'LLRF_DSP'), '.model.llrf_dsp'),
    **dict.fromkeys(('LLRFShell', 'DacDriveSel', 'WaveTrigSel', 'InlkFaultMode'), '.model.llrf_shell'),
    **dict.fromkeys(('PulseGen', 'PulseModulator', 'gen_mod_tables'), '.model.pulse_modulator'),
    **dict.fromkeys(('SlowData', 'decode_slow_data'), '.model.slow_bridge'),
    **dict.fromkeys(('AxisAverager', 'AxisInterpolator'), '.model.axis'),
    # cocotb (the [test] extra)
    **dict.fromkeys(('LocalbusAppMaster', 'LocalBusMaster'), '.model.local_bus'),
    'Plant': '.model.plant',
}
__all__ = sorted(_EXPORTS)


def __getattr__(name):
    if name in _EXPORTS:
        value = getattr(import_module(_EXPORTS[name], __name__), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_EXPORTS))
