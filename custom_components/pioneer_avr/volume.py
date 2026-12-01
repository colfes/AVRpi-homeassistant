"""Volume scales and ceiling arithmetic. Pure functions, no I/O.

Pioneer receivers report volume in raw steps:

* main zone: 0..185. 0 is "---" (minimum), 161 is 0.0 dB and each step is
  0.5 dB, so 1 = -80.0 dB and 185 = +12.0 dB (``MAIN``);
* zone 2 (and 3): 0..81. 0 is "---", 81 is 0.0 dB and each step is 1 dB,
  so 1 = -80 dB (``ZONE``).

The integration maps Home Assistant's volume slider (0.0..1.0) onto
raw 0..ceiling, so 100 % on the slider is the configured ceiling.

The module-level ``raw_to_db``/``db_to_raw`` and ``DB_*`` constants describe
the main zone.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

RAW_MIN: Final = 0


@dataclass(frozen=True, slots=True)
class VolumeScale:
    """How raw volume steps of one zone map to decibels."""

    raw_max: int
    raw_at_0_db: int
    steps_per_db: int

    @property
    def db_min(self) -> float:
        """Lowest volume in dB above "---" (raw 1)."""
        return self.raw_to_db(1)

    @property
    def db_max(self) -> float:
        """Highest volume in dB."""
        return self.raw_to_db(self.raw_max)

    @property
    def db_step(self) -> float:
        """Smallest volume change in dB."""
        return 1 / self.steps_per_db

    def raw_to_db(self, raw: int) -> float:
        """Convert a raw volume step to decibels."""
        return (raw - self.raw_at_0_db) / self.steps_per_db

    def db_to_raw(self, db: float) -> int:
        """Convert decibels to the nearest raw volume step, clamped to the scale."""
        return max(RAW_MIN, min(self.raw_max, round(db * self.steps_per_db) + self.raw_at_0_db))

    def step_raw(self, step_db: float) -> int:
        """Raw steps for one volume-up/-down press of ``step_db`` (at least 1)."""
        return max(1, round(step_db * self.steps_per_db))


MAIN: Final = VolumeScale(raw_max=185, raw_at_0_db=161, steps_per_db=2)
ZONE: Final = VolumeScale(raw_max=81, raw_at_0_db=81, steps_per_db=1)

RAW_MAX: Final = MAIN.raw_max
RAW_AT_0_DB: Final = MAIN.raw_at_0_db
STEPS_PER_DB: Final = MAIN.steps_per_db

DB_MIN: Final = -80.0  # raw 1; raw 0 ("---") is reported as -80.5
DB_MAX: Final = 12.0  # raw 185
DB_STEP: Final = 0.5

#: Default change per volume up / volume down press, in dB.
DEFAULT_STEP_DB: Final = 1.0
#: Change per volume up / volume down press on the main zone, in raw steps.
VOLUME_STEP_RAW: Final = MAIN.step_raw(DEFAULT_STEP_DB)


def raw_to_db(raw: int) -> float:
    """Convert a main-zone raw volume step to decibels (161 -> 0.0)."""
    return MAIN.raw_to_db(raw)


def db_to_raw(db: float) -> int:
    """Convert decibels to the nearest main-zone raw step, clamped to 0..185."""
    return MAIN.db_to_raw(db)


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


def step_up(current: int, ceiling: int, step: int = VOLUME_STEP_RAW) -> int | None:
    """Target of a volume-up press, or ``None`` if already at the ceiling."""
    target = min(current + step, ceiling)
    return target if target > current else None


def step_down(current: int, ceiling: int, step: int = VOLUME_STEP_RAW) -> int:
    """Target of a volume-down press.

    If the volume is above the ceiling, it drops to the ceiling (never to
    another value above it).
    """
    return max(RAW_MIN, min(current - step, ceiling))
