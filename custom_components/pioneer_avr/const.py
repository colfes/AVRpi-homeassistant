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

#: Listening modes offered for selection (aiopioneer mode ids). A short list of
#: modes that exist on practically every model of the VSX-921 generation;
#: aiopioneer further hides those not valid for the current input signal
#: (stereo vs. multichannel). Other modes are still *shown* when active.
LISTENING_MODE_IDS: Final = (
    6,  # AUTO SURROUND
    151,  # Auto Level Control
    5,  # AUTO SURR/STREAM DIRECT
    7,  # DIRECT
    8,  # PURE DIRECT
    1,  # STEREO
    10,  # STANDARD (2-channel sources only)
    112,  # EXTENDED STEREO
)
