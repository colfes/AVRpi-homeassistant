"""Volume scale and ceiling arithmetic."""

import pytest

from custom_components.pioneer_avr import volume


@pytest.mark.parametrize(
    ("raw", "db"), [(0, -80.5), (1, -80.0), (141, -10.0), (161, 0.0), (185, 12.0)]
)
def test_raw_db_round_trip(raw: int, db: float) -> None:
    assert volume.raw_to_db(raw) == db
    assert volume.db_to_raw(db) == raw


def test_db_to_raw_clamps_and_rounds() -> None:
    assert volume.db_to_raw(-100) == 0
    assert volume.db_to_raw(50) == 185
    assert volume.db_to_raw(-10.2) == 141  # nearest 0.5 dB step


def test_slider_maps_full_range_onto_ceiling() -> None:
    assert volume.level_to_raw(1.0, 141) == 141
    assert volume.level_to_raw(0.0, 141) == 0
    assert volume.level_to_raw(0.5, 141) == 70
    assert volume.level_to_raw(1.7, 141) == 141  # never above the ceiling
    assert volume.raw_to_level(141, 141) == 1.0
    assert volume.raw_to_level(160, 141) == 1.0  # above ceiling reads as 100 %
    assert volume.raw_to_level(5, 0) == 0.0


def test_step_up_stops_at_ceiling() -> None:
    assert volume.step_up(100, 141) == 102
    assert volume.step_up(140, 141) == 141
    assert volume.step_up(141, 141) is None
    assert volume.step_up(150, 141) is None  # already above: no change


def test_step_down_never_lands_above_ceiling() -> None:
    assert volume.step_down(100, 141) == 98
    assert volume.step_down(160, 141) == 141
    assert volume.step_down(1, 141) == 0
