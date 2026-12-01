"""Select entities: input, listening mode, MCACC memory, settings, radio presets."""

from __future__ import annotations

import pytest
from homeassistant.components.select import (
    ATTR_OPTION,
    ATTR_OPTIONS,
    DOMAIN as SELECT_DOMAIN,
    SERVICE_SELECT_OPTION,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pioneer_avr.const import CONF_MCACC_NAMES, CONF_TUNER_PRESETS
from pioneer_simulator import PioneerSimulator

from .helpers import front_panel, wait_for

PREFIX = "select.pioneer_vsx_921_"


def _state(hass: HomeAssistant, key: str) -> str:
    return hass.states.get(PREFIX + key).state


def _options(hass: HomeAssistant, key: str) -> list[str]:
    return hass.states.get(PREFIX + key).attributes[ATTR_OPTIONS]


async def _select(hass: HomeAssistant, key: str, option: str) -> None:
    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: PREFIX + key, ATTR_OPTION: option},
        blocking=True,
    )


@pytest.mark.usefixtures("setup_integration")
async def test_states(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    await wait_for(hass, lambda: _state(hass, "listening_mode") != STATE_UNKNOWN)
    assert _state(hass, "input") == "BD"
    assert "DVD" in _options(hass, "input")
    assert _state(hass, "listening_mode") == "Auto Surround"
    assert _state(hass, "mcacc_memory") == "M1"
    assert _options(hass, "mcacc_memory") == ["M1", "M2", "M3", "M4", "M5", "M6"]
    assert _state(hass, "dialog_enhancement") == "off"
    assert _options(hass, "dialog_enhancement") == ["off", "flat", "up_1", "up_2", "up_3", "up_4"]
    assert _state(hass, "sleep_timer") == "off"
    assert _state(hass, "dynamic_range_compression") == "off"
    assert _state(hass, "radio_preset") == STATE_UNKNOWN  # not on the tuner
    assert len(_options(hass, "radio_preset")) == 63
    dimmer = entity_registry.async_get(PREFIX + "display_brightness")
    assert dimmer.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert dimmer.entity_category == "config"
    # Only for a second pair of speakers: hidden in a one-zone setup.
    speakers = entity_registry.async_get(PREFIX + "speakers")
    assert speakers.disabled_by is er.RegistryEntryDisabler.INTEGRATION


@pytest.mark.usefixtures("setup_integration")
async def test_select_options(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    await _select(hass, "input", "DVD")
    await _select(hass, "listening_mode", "Stereo")
    await _select(hass, "mcacc_memory", "M3")
    await _select(hass, "dialog_enhancement", "up_2")
    await _select(hass, "sleep_timer", "90_min")
    await _select(hass, "dynamic_range_compression", "max")
    await wait_for(hass, lambda: _state(hass, "dynamic_range_compression") == "max")
    state = simulator.state
    assert (state.input_id, state.listening_mode) == ("04", "0001")
    assert (state.mcacc_memory, state.dialog_enhancement, state.sleep_minutes) == (3, 3, 90)
    assert state.dynamic_range == 3
    assert _state(hass, "mcacc_memory") == "M3"
    assert _state(hass, "dialog_enhancement") == "up_2"
    assert _state(hass, "sleep_timer") == "90_min"


async def test_named_mcacc_memories_and_presets(
    hass: HomeAssistant, config_entry: MockConfigEntry, simulator: PioneerSimulator
) -> None:
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        config_entry,
        options={
            **config_entry.options,
            CONF_MCACC_NAMES: {"1": "Movie", "3": "Night"},
            CONF_TUNER_PRESETS: {"A1": "Radio 1", "B3": "Jazz"},
        },
    )
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _options(hass, "mcacc_memory") == ["Movie", "Night"]
    assert _state(hass, "mcacc_memory") == "Movie"
    await _select(hass, "mcacc_memory", "Night")
    await wait_for(hass, lambda: _state(hass, "mcacc_memory") == "Night")
    assert simulator.state.mcacc_memory == 3
    await front_panel(simulator, "2MC")  # an unnamed memory, chosen on the remote
    await wait_for(hass, lambda: _state(hass, "mcacc_memory") == STATE_UNKNOWN)

    assert _options(hass, "radio_preset") == ["Radio 1", "Jazz"]
    await _select(hass, "radio_preset", "Jazz")  # switches to the tuner first
    await wait_for(hass, lambda: _state(hass, "radio_preset") == "Jazz")
    assert simulator.state.input_id == "02"
    assert _state(hass, "input") == "TUNER"
    await hass.config_entries.async_unload(config_entry.entry_id)


@pytest.mark.usefixtures("setup_integration")
async def test_standby(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    await front_panel(simulator, "PF")
    await wait_for(hass, lambda: _state(hass, "mcacc_memory") == STATE_UNKNOWN)
    assert _state(hass, "input") == STATE_UNKNOWN
    assert _state(hass, "dialog_enhancement") == STATE_UNKNOWN
    with pytest.raises(ServiceValidationError) as err:
        await _select(hass, "mcacc_memory", "M2")
    assert err.value.translation_key == "receiver_off"


async def test_unsupported_setting_is_unavailable(
    hass: HomeAssistant, config_entry: MockConfigEntry, simulator: PioneerSimulator
) -> None:
    simulator.state.unsupported = {"ATL"}
    simulator.state.sleep_minutes = 45  # a running 60-minute timer
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, "dynamic_range_compression") == STATE_UNAVAILABLE
    assert _state(hass, "sleep_timer") == "60_min"
    await hass.config_entries.async_unload(config_entry.entry_id)


async def test_set_rejected_as_unsupported(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    simulator: PioneerSimulator,
) -> None:
    simulator.state.unsupported = {"ATH"}
    with pytest.raises(ServiceValidationError) as err:
        await _select(hass, "dialog_enhancement", "up_1")
    assert err.value.translation_key == "not_supported"
    await hass.async_block_till_done()
    assert _state(hass, "dialog_enhancement") == STATE_UNAVAILABLE
