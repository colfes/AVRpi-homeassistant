"""Reading the options: receiver settings and user-chosen names.

``receiver_settings`` turns ``entry.options`` into the keyword arguments of
``PioneerReceiver`` (missing options get their defaults).

The names of MCACC memories and tuner presets also live in ``entry.options``:

* ``mcacc_names``: ``{"1": "Movie", "3": "Night"}``. Only named memories
  are offered. Missing option: all six, as ``M1`` .. ``M6``.
* ``tuner_presets``: ``{"A1": "Radio 1"}``. Only named presets are
  offered. Missing or empty: every preset (``A1`` .. ``G9``) by its code.

The select entities offer these names; the options flow edits them. The
tuner presets are edited as text, one ``A1 = Name`` per line.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Final

from .const import (
    CONF_HIDDEN_SOURCES,
    CONF_LISTENING_MODES,
    CONF_MAX_VOLUME_DB,
    CONF_MCACC_NAMES,
    CONF_SIDEBAR_REMOTE,
    CONF_TUNER_PRESETS,
    CONF_VOLUME_STEP_DB,
    CONF_ZONE2,
    CONF_ZONE2_MAX_VOLUME_DB,
    DEFAULT_MAX_VOLUME_DB,
    LISTENING_MODES,
)
from .features import MCACC_MEMORY, TUNER_PRESETS
from .volume import DEFAULT_STEP_DB

DEFAULT_MCACC_NAMES: Final[dict[str, str]] = {
    str(memory): f"M{memory}" for memory in MCACC_MEMORY.values
}

_PRESET_LINE_RE: Final = re.compile(r"([A-Ga-g])\s*([1-9])\s*[=:.\-]?\s*(.*?)")


class InvalidPresetLine(ValueError):
    """A line of the tuner preset text is not ``A1 = Name``."""

    def __init__(self, line: str) -> None:
        """Remember the offending line for the error message."""
        super().__init__(line)
        self.line = line


def receiver_settings(options: Mapping[str, Any]) -> dict[str, Any]:
    """Keyword arguments for ``PioneerReceiver`` and its ``update_options``."""
    return {
        "max_volume_db": float(options.get(CONF_MAX_VOLUME_DB, DEFAULT_MAX_VOLUME_DB)),
        "hidden_sources": list(options.get(CONF_HIDDEN_SOURCES, [])),
        "volume_step_db": float(options.get(CONF_VOLUME_STEP_DB, DEFAULT_STEP_DB)),
        "listening_modes": listening_modes(options),
        "zone2_max_volume_db": float(options.get(CONF_ZONE2_MAX_VOLUME_DB, DEFAULT_MAX_VOLUME_DB)),
    }


def zone2_enabled(options: Mapping[str, Any]) -> bool:
    """Tell whether zone 2 is to be controlled (off unless chosen)."""
    return bool(options.get(CONF_ZONE2, False))


def sidebar_remote(options: Mapping[str, Any]) -> bool:
    """Tell whether the remote page is to be shown in the sidebar (off unless chosen)."""
    return bool(options.get(CONF_SIDEBAR_REMOTE, False))


def listening_modes(options: Mapping[str, Any]) -> list[int]:
    """Ids of the listening modes to offer, in display order.

    The default modes come first in their usual order, then the others by id.
    """
    chosen = {int(mode) for mode in options.get(CONF_LISTENING_MODES) or LISTENING_MODES}
    return [mode for mode in LISTENING_MODES if mode in chosen] + sorted(
        chosen - LISTENING_MODES.keys()
    )


def mcacc_names(options: Mapping[str, Any]) -> dict[int, str]:
    """Memory number -> name, for the memories to offer."""
    names = options.get(CONF_MCACC_NAMES, DEFAULT_MCACC_NAMES)
    return {int(memory): name for memory, name in sorted(names.items())}


def tuner_preset_names(options: Mapping[str, Any]) -> dict[str, str]:
    """Preset code -> name, for the presets to offer, in receiver order."""
    names = options.get(CONF_TUNER_PRESETS) or {preset: preset for preset in TUNER_PRESETS}
    return {preset: names[preset] for preset in TUNER_PRESETS if preset in names}


def parse_tuner_presets(text: str) -> dict[str, str]:
    """Parse ``A1 = Name`` lines (blank lines ignored) into code -> name.

    Raises ``InvalidPresetLine`` for a line in another format.
    """
    presets: dict[str, str] = {}
    for raw_line in text.splitlines():
        if not (line := raw_line.strip()):
            continue
        match = _PRESET_LINE_RE.fullmatch(line)
        if not match or not match[3]:
            raise InvalidPresetLine(line)
        presets[f"{match[1].upper()}{match[2]}"] = match[3]
    return presets


def format_tuner_presets(presets: Mapping[str, str]) -> str:
    """Write presets as ``A1 = Name`` lines, in receiver order (inverse of parsing)."""
    return "\n".join(
        f"{preset} = {presets[preset]}" for preset in TUNER_PRESETS if preset in presets
    )
