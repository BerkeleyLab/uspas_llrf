"""Which design a board runs, without loading Dash."""
import logging

from leep.raw import LEEPDevice

from uspas_llrf import dsp_config

logger = logging.getLogger(__name__)


def design_conf(dev):
    """The configuration name (a key of dsp_config, e.g. 'ALSU') of a LEEP
    device's bitstream, from its descript. ValueError if there is none."""
    # leep.build_rom pads a name with an odd number of letters with '.'
    design = str(dev.descript).strip().rstrip('.').upper()
    if design not in dsp_config:
        raise ValueError(f"Board design {design!r} has no configuration "
                         f"(known: {', '.join(dsp_config)})")
    return design


def board_conf(addr):
    """The configuration of the board at addr, once it is ready (its boot
    self-test passed). The model's gains, and with them the setpoints and
    monitors in ADC counts, must be the board's, so there is no override."""
    from uspas_llrf.app.app import LLRFApp
    try:
        LLRFApp.wait_ready(addr)
        design = design_conf(LEEPDevice(addr, timeout=0.5))
    except ValueError as e:
        raise SystemExit(str(e))
    except Exception as e:
        raise SystemExit(f"Could not read the board's design (descript) at {addr}: {e}")
    logger.info(f"Configuration {design} from the board's bitstream")
    return design
