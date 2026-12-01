"""Settings beyond the basics: receiver adapter, helpers and option names."""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from homeassistant.core import HomeAssistant

from custom_components.pioneer_avr import receiver as receiver_module
from custom_components.pioneer_avr.features import (
    TUNER_PRESETS,
    is_tuner_preset,
    sleep_timer_option,
)
from custom_components.pioneer_avr.options import (
    InvalidPresetLine,
    format_tuner_presets,
    listening_modes,
    mcacc_names,
    parse_tuner_presets,
    receiver_settings,
    tuner_preset_names,
)
from custom_components.pioneer_avr.receiver import (
    NotSupportedError,
    PioneerReceiver,
    ReceiverCommandError,
    ReceiverOffError,
)
from pioneer_simulator import PioneerSimulator

from .conftest import CEILING_DB, HOST
from .helpers import front_panel, wait_for


@pytest.fixture
async def receiver(simulator: PioneerSimulator) -> AsyncGenerator[PioneerReceiver]:
    """A connected receiver (simulator: no dynamic range control)."""
    simulator.state.unsupported = {"ATL"}
    simulator.state.mcacc_memory = 2
    rec = PioneerReceiver(HOST, simulator.port, max_volume_db=CEILING_DB)
    await rec.connect()
    yield rec
    await rec.shutdown()


# -- pure helpers -------------------------------------------------------------


@pytest.mark.parametrize(
    ("minutes_left", "option"),
    [(None, None), (0, 0), (1, 30), (30, 30), (45, 60), (90, 90), (120, 90)],
)
def test_sleep_timer_option(minutes_left: int | None, option: int | None) -> None:
    assert sleep_timer_option(minutes_left) == option


def test_receiver_settings_defaults() -> None:
    assert receiver_settings({}) == {
        "max_volume_db": -10.0,
        "hidden_sources": [],
        "volume_step_db": 1.0,
        "listening_modes": [6, 151, 5, 7, 8, 1, 10, 112],
        "zone2_max_volume_db": -10.0,
    }


def test_listening_modes_order() -> None:
    assert listening_modes({"listening_modes": ["213", "101", "7", "6"]}) == [6, 7, 101, 213]
    assert listening_modes({"listening_modes": []}) == listening_modes({})


def test_tuner_preset_codes() -> None:
    assert len(TUNER_PRESETS) == 63
    assert TUNER_PRESETS[0] == "A1"
    assert TUNER_PRESETS[-1] == "G9"
    assert is_tuner_preset("C5")
    assert not is_tuner_preset("H1")
    assert not is_tuner_preset("A0")
    assert not is_tuner_preset("A10")


def test_mcacc_names() -> None:
    assert mcacc_names({}) == {1: "M1", 2: "M2", 3: "M3", 4: "M4", 5: "M5", 6: "M6"}
    assert mcacc_names({"mcacc_names": {"3": "Night", "1": "Movie"}}) == {
        1: "Movie",
        3: "Night",
    }


def test_tuner_preset_names() -> None:
    assert list(tuner_preset_names({})) == list(TUNER_PRESETS)
    assert tuner_preset_names({"tuner_presets": {}})["A1"] == "A1"
    named = {"tuner_presets": {"B3": "Jazz", "A1": "Radio 1"}}
    assert tuner_preset_names(named) == {"A1": "Radio 1", "B3": "Jazz"}


def test_parse_and_format_tuner_presets() -> None:
    text = "a1 = Radio 1\n\n  B3: Jazz Radio \nc 9 Classic"
    presets = parse_tuner_presets(text)
    assert presets == {"A1": "Radio 1", "B3": "Jazz Radio", "C9": "Classic"}
    assert format_tuner_presets(presets) == "A1 = Radio 1\nB3 = Jazz Radio\nC9 = Classic"
    assert parse_tuner_presets(format_tuner_presets(presets)) == presets
    assert parse_tuner_presets("") == {}
    for bad in ("Radio 1", "H1 = x", "A1 =", "A0 = x"):
        with pytest.raises(InvalidPresetLine) as err:
            parse_tuner_presets(f"A1 = ok\n{bad}")
        assert err.value.line == bad


# -- receiver -------------------------------------------------------------------


async def test_settings_are_read_on_connect(receiver: PioneerReceiver) -> None:
    assert receiver.setting("mcacc_memory") == 2
    assert receiver.setting("speakers") == "A"
    assert receiver.setting("sleep_timer") == 0
    assert receiver.setting("tone") == "bypass"
    assert receiver.setting("dimmer") is None  # cannot be queried
    assert receiver.setting("dynamic_range") is None
    assert not receiver.supports("dynamic_range")
    assert receiver.supports("mcacc_memory")
    assert receiver.diagnostics()["unsupported_settings"] == ["dynamic_range"]


async def test_set_settings(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    await receiver.set_setting("mcacc_memory", 5)
    await receiver.set_setting("speakers", "A+B")
    await receiver.set_setting("dimmer", "dark")
    await receiver.set_setting("sleep_timer", 60)
    await receiver.set_setting("tone", "on")
    state = simulator.state
    assert (state.mcacc_memory, state.speaker_mode, state.dimmer) == (5, 3, 2)
    assert (state.sleep_minutes, state.tone_on) == (60, True)
    assert receiver.setting("mcacc_memory") == 5
    assert receiver.setting("dimmer") == "dark"
    assert receiver.setting("tone") == "on"


async def test_invalid_and_unsupported_settings(
    receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    with pytest.raises(ReceiverCommandError, match="not a valid"):
        await receiver.set_setting("mcacc_memory", 7)
    with pytest.raises(NotSupportedError):
        await receiver.set_setting("dynamic_range", "max")
    simulator.state.unsupported = {"SAA"}
    with pytest.raises(NotSupportedError):
        await receiver.set_setting("dimmer", "off")
    assert not receiver.supports("dimmer")


async def test_settings_pushed_from_the_remote(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    await front_panel(simulator, "4MC")
    await wait_for(hass, lambda: receiver.setting("mcacc_memory") == 4)


async def test_settings_refused_in_standby(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    await receiver.turn_off()
    await wait_for(hass, lambda: receiver.power is False)
    sent_before = len(simulator.received)
    for call in (receiver.set_setting("mcacc_memory", 1), receiver.select_tuner_preset("A1")):
        with pytest.raises(ReceiverOffError):
            await call
    assert simulator.received[sent_before:] == []


async def test_settings_are_read_after_power_on(
    hass: HomeAssistant, simulator: PioneerSimulator, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(receiver_module, "POWER_ON_SETTLE", 0)
    simulator.state.power = False
    rec = PioneerReceiver(HOST, simulator.port, max_volume_db=CEILING_DB)
    await rec.connect()
    try:
        assert "?MC" not in simulator.received  # not read in standby
        simulator.state.mcacc_memory = 3
        await rec.turn_on()
        await wait_for(hass, lambda: rec.setting("mcacc_memory") == 3)
    finally:
        await rec.shutdown()


async def test_tuner_preset_switches_to_tuner(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    assert not receiver.tuner_active
    assert receiver.tuner_preset is None
    with pytest.raises(ReceiverCommandError, match="Unknown tuner preset"):
        await receiver.select_tuner_preset("H1")
    await receiver.select_tuner_preset("B3")
    await wait_for(hass, lambda: receiver.tuner_preset == "B3")
    assert simulator.state.input_id == "02"
    assert simulator.state.tuner_preset == "B03"
    sent_before = len(simulator.received)
    await receiver.select_tuner_preset("A2")  # already on the tuner: no input change
    await wait_for(hass, lambda: receiver.tuner_preset == "A2")
    assert "02FN" not in simulator.received[sent_before:]
