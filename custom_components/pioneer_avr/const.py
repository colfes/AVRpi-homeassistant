"""Constants for the Pioneer AVR (AVRpi) integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "pioneer_avr"
MANUFACTURER: Final = "Pioneer"

#: Control ports tried in this order when the user leaves the port empty.
#: Port 23 accepts several clients at once; 8102 only one (so it may be taken
#: by a phone app such as AVRpi or iControlAV).
CANDIDATE_PORTS: Final = (23, 8102)

CONF_MAX_VOLUME_DB: Final = "max_volume_db"
#: Default volume ceiling. Nothing louder is ever sent to the receiver.
DEFAULT_MAX_VOLUME_DB: Final = -10.0

CONF_HIDDEN_SOURCES: Final = "hidden_sources"
"""Option: input ids (two-digit strings) left out of the input list."""

CONF_MCACC_NAMES: Final = "mcacc_names"
"""Option: names of the MCACC memories to offer (see ``options.py``)."""

CONF_TUNER_PRESETS: Final = "tuner_presets"
"""Option: names of the tuner presets to offer (see ``options.py``)."""

#: Listening modes offered for selection: aiopioneer mode id -> the name shown
#: in Home Assistant. A short list of modes that exist on practically every
#: model of the VSX-921 generation; aiopioneer hides those not valid for the
#: current input signal (stereo vs. multichannel). Other modes are still
#: *shown* (with the receiver's own name) when selected on the receiver.
#: These names appear in automations: change them only with a breaking-change
#: note in the release.
LISTENING_MODES: Final[dict[int, str]] = {
    6: "Auto Surround",
    151: "Auto Level Control",
    5: "Auto Surround / Stream Direct",
    7: "Direct",
    8: "Pure Direct",
    1: "Stereo",
    10: "Standard",  # 2-channel sources only
    112: "Extended Stereo",
}
