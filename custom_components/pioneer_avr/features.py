"""Main-zone settings beyond the basics, described as data.

Each ``Setting`` names the aiopioneer property that holds the value and the
aiopioneer commands that query and set it. ``PioneerReceiver`` reads and
writes settings only through this table, so adding one is a new entry here
plus an entity description.

Values are aiopioneer's own (e.g. ``"A+B"`` for both speaker sets); the
entities map them to translated options.

No Home Assistant imports.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Final


@dataclass(frozen=True, slots=True)
class Setting:
    """One receiver setting and how aiopioneer handles it."""

    key: str  #: our name; also the entity key
    container: str  #: attribute of aiopioneer's ``properties`` holding the value
    name: str  #: key inside that container
    set_command: str
    query_command: str | None  #: None if the protocol cannot read it back
    values: tuple[Any, ...]  #: accepted values, in display order
    per_zone: bool = False  #: container is keyed by zone first (tone)


MCACC_MEMORY: Final = Setting(
    "mcacc_memory",
    "dsp",
    "mcacc_memory_set",
    "set_dsp_mcacc_memory_set",
    "query_dsp_mcacc_memory_set",
    (1, 2, 3, 4, 5, 6),
)
SPEAKERS: Final = Setting(
    "speakers",
    "amp",
    "speaker_mode",
    "set_amp_speaker_mode",
    "query_amp_speaker_mode",
    ("off", "A", "B", "A+B"),
)
DIMMER: Final = Setting(
    "dimmer",
    "amp",
    "dimmer",
    "set_amp_dimmer",
    None,  # no dimmer query in the protocol: the value is the last one set
    ("brightest", "bright", "dark", "off"),
)
SLEEP_TIMER: Final = Setting(
    "sleep_timer",
    "amp",
    "sleep_time",  # minutes left; counts down
    "set_amp_sleep_time",
    "query_amp_sleep_time",
    (0, 30, 60, 90),
)
DYNAMIC_RANGE: Final = Setting(
    "dynamic_range",
    "dsp",
    "dynamic_range",
    "set_dsp_dynamic_range",
    "query_dsp_dynamic_range",
    ("off", "auto", "mid", "max"),
)
DIALOG_ENHANCEMENT: Final = Setting(
    "dialog_enhancement",
    "dsp",
    "dialog_enhancement",
    "set_dsp_dialog_enhancement",
    "query_dsp_dialog_enhancement",
    ("off", "flat", "+1", "+2", "+3", "+4"),
)
TONE: Final = Setting(
    "tone",
    "tone",
    "status",
    "set_tone_mode",
    "query_tone_status",
    ("bypass", "on"),
    per_zone=True,
)

SETTINGS: Final[dict[str, Setting]] = {
    setting.key: setting
    for setting in (
        MCACC_MEMORY,
        SPEAKERS,
        DIMMER,
        SLEEP_TIMER,
        DYNAMIC_RANGE,
        DIALOG_ENHANCEMENT,
        TONE,
    )
}

#: Receiver replies meaning "this model does not have that command".
UNSUPPORTED_RESPONSES: Final = frozenset({"E03", "E04"})

#: Tuner input id (aiopioneer ``SOURCE_TUNER``).
TUNER_SOURCE_ID: Final = 2

#: Keys of the receiver's remote control for its on-screen menus (shown on
#: the TV and, in part, on the front display): our name -> aiopioneer command.
#: Sent as is; the receiver does not answer them.
REMOTE_KEYS: Final[dict[str, str]] = {
    "up": "amp_cursor_up",
    "down": "amp_cursor_down",
    "left": "amp_cursor_left",
    "right": "amp_cursor_right",
    "ok": "amp_cursor_enter",
    "back": "amp_cursor_return",
    "home_menu": "amp_home_menu",  # setup menu: MCACC, speaker setup, inputs, network
    "status": "amp_status_display",  # shows input, mode and signal on the front display
    "exit": "amp_key_off",  # leave the menus
    "audio_settings": "amp_audio_parameter",  # quick menu: MCACC, EQ, dialog, DRC, ...
    "video_settings": "amp_video_parameter",
    "hdmi_settings": "amp_output_parameter",
    "channel_levels": "amp_channel_select",  # adjust single speaker levels
}
#: Other names accepted for the same keys.
REMOTE_KEY_ALIASES: Final[dict[str, str]] = {
    "enter": "ok",
    "select": "ok",
    "return": "back",
    "menu": "home_menu",
    "home": "home_menu",
    "info": "status",
}


def remote_key(key: str) -> str | None:
    """Return the ``REMOTE_KEYS`` name for ``key`` (any case, aliases too), else None."""
    name = REMOTE_KEY_ALIASES.get(key.lower(), key.lower())
    return name if name in REMOTE_KEYS else None


def is_remote_key(key: str) -> bool:
    """Tell whether ``key`` names a remote key."""
    return remote_key(key) is not None


#: Media controls offered, in aiopioneer's names; which ones work depends on
#: the input (network, USB/iPod, Bluetooth adapter: all; tuner: next and
#: previous preset).
MEDIA_ACTIONS: Final = ("play", "pause", "stop", "next", "previous")

#: Tuner presets as the receiver numbers them: classes A-G, 1-9 each.
TUNER_PRESETS: Final[tuple[str, ...]] = tuple(
    f"{tuner_class}{number}" for tuner_class in "ABCDEFG" for number in range(1, 10)
)
_TUNER_PRESET_RE: Final = re.compile(r"[A-G][1-9]")


def is_tuner_preset(preset: str) -> bool:
    """Tell whether ``preset`` is a preset code such as ``A1`` or ``G9``."""
    return bool(_TUNER_PRESET_RE.fullmatch(preset))


def sleep_timer_option(minutes_left: int | None) -> int | None:
    """Return the timer setting (0, 30, 60 or 90) a running timer belongs to.

    The receiver reports the minutes left, which count down; 45 minutes left
    belong to the 60-minute setting.
    """
    if minutes_left is None:
        return None
    return next(
        (value for value in SLEEP_TIMER.values if value >= minutes_left), SLEEP_TIMER.values[-1]
    )
