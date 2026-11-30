"""Main-zone volume scale and ceiling arithmetic. Pure functions, no I/O.

Pioneer receivers use raw steps 0..185 for the main zone: 0 is "---"
(minimum), 161 is 0.0 dB and each step is 0.5 dB, so 1 = -80.0 dB and
185 = +12.0 dB.

The integration maps Home Assistant's volume slider (0.0..1.0) onto
raw 0..ceiling, so 100 % on the slider is the configured ceiling.
"""

from __future__ import annotations

from typing import Final

RAW_MIN: Final = 0
RAW_MAX: Final = 185
RAW_AT_0_DB: Final = 161
STEPS_PER_DB: Final = 2

DB_MIN: Final = -80.0  # raw 1; raw 0 ("---") is reported as -80.5
DB_MAX: Final = 12.0  # raw 185
DB_STEP: Final = 0.5

#: Change per volume up / volume down press, in raw steps (2 = 1 dB).
VOLUME_STEP_RAW: Final = 2


def raw_to_db(raw: int) -> float:
    """Convert a raw volume step to decibels (161 -> 0.0)."""
    return (raw - RAW_AT_0_DB) / STEPS_PER_DB


def db_to_raw(db: float) -> int:
    """Convert decibels to the nearest raw volume step, clamped to 0..185."""
    return max(RAW_MIN, min(RAW_MAX, round(db * STEPS_PER_DB) + RAW_AT_0_DB))


def raw_to_level(raw: int, ceiling: int) -> float:
    """Convert a raw volume to a slider level, 1.0 being the ceiling.

    A volume above the ceiling (turned up on the receiver itself) reads 1.0.
    """
    if ceiling <= 0:
        return 0.0
    return min(1.0, raw / ceiling)


def level_to_raw(level: float, ceiling: int) -> int:
    """Convert a slider level (0.0..1.0) to a raw volume within the ceiling."""
    return max(RAW_MIN, min(ceiling, round(level * ceiling)))


def step_up(current: int, ceiling: int) -> int | None:
    """Target of a volume-up press, or ``None`` if already at the ceiling."""
    target = min(current + VOLUME_STEP_RAW, ceiling)
    return target if target > current else None


def step_down(current: int, ceiling: int) -> int:
    """Target of a volume-down press.

    If the volume is above the ceiling, it drops to the ceiling (never to
    another value above it).
    """
    return max(RAW_MIN, min(current - VOLUME_STEP_RAW, ceiling))
