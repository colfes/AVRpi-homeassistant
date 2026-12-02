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

CONF_VOLUME_STEP_DB: Final = "volume_step_db"
"""Option: change per volume up/down press (buttons, media player), in dB."""

CONF_LISTENING_MODES: Final = "listening_modes"
"""Option: ids (strings) of the listening modes to offer. Default: ``LISTENING_MODES``."""

CONF_ZONE2: Final = "zone2"
"""Option: control zone 2 (a second device). Off by default."""

CONF_ZONE2_MAX_VOLUME_DB: Final = "zone2_max_volume_db"
"""Option: volume ceiling of zone 2, which has a scale of its own."""

CONF_SIDEBAR_REMOTE: Final = "sidebar_remote"
"""Option: show the remote page in the sidebar (see ``panel.py``). Off by default."""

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

#: Names for further listening modes; modes not listed here keep aiopioneer's
#: name (e.g. "THX CINEMA"). Shown in the options and, once offered, in the
#: listening-mode lists. Names must stay unique, also against aiopioneer's.
LISTENING_MODE_NAMES: Final[dict[int, str]] = LISTENING_MODES | {
    3: "Front Stage Surround Advance",
    4: "Front Stage Surround Advance Wide",
    9: "Stereo (Direct)",
    12: "Dolby Pro Logic",
    13: "Dolby Pro Logic II Movie",
    14: "Dolby Pro Logic II Music",
    15: "Dolby Pro Logic II Game",
    16: "DTS Neo:6 Cinema",
    17: "DTS Neo:6 Music",
    18: "Dolby Pro Logic IIx Movie",
    19: "Dolby Pro Logic IIx Music",
    20: "Dolby Pro Logic IIx Game",
    21: "Multichannel",
    22: "Dolby EX",
    23: "Dolby Pro Logic IIx Movie (multichannel)",
    24: "Dolby Pro Logic IIx Music (multichannel)",
    31: "Dolby Pro Logic IIz Height",
    34: "Dolby Pro Logic IIz Height (multichannel)",
    101: "Action",
    102: "Sci-Fi",
    103: "Drama",
    104: "Entertainment Show",
    105: "Mono Film",
    106: "Expanded Theater",
    107: "Classical",
    109: "Unplugged",
    110: "Rock/Pop",
    113: "Phones Surround",
    116: "TV Surround",
    117: "Sports",
    118: "Advanced Game",
    152: "Optimum Surround",
    153: "Sound Retriever Air",
    200: "ECO Mode",
    212: "ECO Mode 1",
    213: "ECO Mode 2",
}
