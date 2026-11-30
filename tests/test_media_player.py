"""Media player entity of the main zone."""

from __future__ import annotations

import pytest
from homeassistant.components.media_player import (
    ATTR_INPUT_SOURCE,
    ATTR_INPUT_SOURCE_LIST,
    ATTR_MEDIA_VOLUME_LEVEL,
    ATTR_MEDIA_VOLUME_MUTED,
    ATTR_SOUND_MODE,
    ATTR_SOUND_MODE_LIST,
    DOMAIN as MP_DOMAIN,
    SERVICE_SELECT_SOUND_MODE,
    SERVICE_SELECT_SOURCE,
    MediaPlayerDeviceClass,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    SERVICE_VOLUME_DOWN,
    SERVICE_VOLUME_MUTE,
    SERVICE_VOLUME_SET,
    SERVICE_VOLUME_UP,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pioneer_avr.const import DOMAIN
from pioneer_simulator import PioneerSimulator

from .conftest import CEILING_RAW, MAC
from .helpers import front_panel, volumes_sent, wait_for

ENTITY_ID = "media_player.pioneer_vsx_921"


async def _call(hass: HomeAssistant, service: str, **data: object) -> None:
    await hass.services.async_call(
        MP_DOMAIN, service, {ATTR_ENTITY_ID: ENTITY_ID, **data}, blocking=True
    )


def _attr(hass: HomeAssistant, name: str) -> object:
    return hass.states.get(ENTITY_ID).attributes.get(name)


@pytest.mark.usefixtures("setup_integration")
async def test_state_and_device(hass: HomeAssistant) -> None:
    await wait_for(hass, lambda: _attr(hass, ATTR_SOUND_MODE) is not None)
    state = hass.states.get(ENTITY_ID)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_DEVICE_CLASS] == MediaPlayerDeviceClass.RECEIVER
    assert state.attributes[ATTR_MEDIA_VOLUME_LEVEL] == pytest.approx(101 / CEILING_RAW)
    assert state.attributes[ATTR_MEDIA_VOLUME_MUTED] is False
    assert state.attributes[ATTR_INPUT_SOURCE] == "BD"
    assert "DVD" in state.attributes[ATTR_INPUT_SOURCE_LIST]
    assert state.attributes[ATTR_SOUND_MODE] == "Auto Surround"
    assert "THX CINEMA" not in state.attributes[ATTR_SOUND_MODE_LIST]

    entity = er.async_get(hass).async_get(ENTITY_ID)
    assert entity.unique_id == MAC
    device = dr.async_get(hass).async_get(entity.device_id)
    assert device.identifiers == {(DOMAIN, MAC)}
    assert device.manufacturer == "Pioneer"
    assert device.model == "VSX-921"
    assert device.sw_version == "1-21-500-03"
    assert (dr.CONNECTION_NETWORK_MAC, MAC) in device.connections
    assert device.configuration_url is None


@pytest.mark.usefixtures("setup_integration")
async def test_power(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    await _call(hass, SERVICE_TURN_OFF)
    await wait_for(hass, lambda: hass.states.get(ENTITY_ID).state == STATE_OFF)
    assert _attr(hass, ATTR_MEDIA_VOLUME_LEVEL) is None  # hidden in standby
    assert not simulator.state.power
    await _call(hass, SERVICE_TURN_ON)
    await wait_for(hass, lambda: hass.states.get(ENTITY_ID).state == STATE_ON)


@pytest.mark.usefixtures("setup_integration")
async def test_volume_slider_full_is_ceiling(
    hass: HomeAssistant, simulator: PioneerSimulator
) -> None:
    await _call(hass, SERVICE_VOLUME_SET, **{ATTR_MEDIA_VOLUME_LEVEL: 1.0})
    await wait_for(hass, lambda: simulator.state.volume == CEILING_RAW)
    await wait_for(hass, lambda: _attr(hass, ATTR_MEDIA_VOLUME_LEVEL) == 1.0)
    await _call(hass, SERVICE_VOLUME_SET, **{ATTR_MEDIA_VOLUME_LEVEL: 0.5})
    await wait_for(hass, lambda: simulator.state.volume == 70)


@pytest.mark.usefixtures("setup_integration")
async def test_volume_up_never_exceeds_ceiling(
    hass: HomeAssistant, simulator: PioneerSimulator
) -> None:
    await _call(hass, SERVICE_VOLUME_SET, **{ATTR_MEDIA_VOLUME_LEVEL: 0.99})
    await wait_for(hass, lambda: simulator.state.volume == 140)
    for _ in range(4):
        await _call(hass, SERVICE_VOLUME_UP)
        await hass.async_block_till_done()
    await wait_for(hass, lambda: simulator.state.volume == CEILING_RAW)
    assert max(volumes_sent(simulator)) == CEILING_RAW
    await _call(hass, SERVICE_VOLUME_DOWN)
    await wait_for(hass, lambda: simulator.state.volume == CEILING_RAW - 2)


@pytest.mark.usefixtures("setup_integration")
async def test_volume_set_on_receiver_above_ceiling_shows_full(
    hass: HomeAssistant, simulator: PioneerSimulator
) -> None:
    await front_panel(simulator, "170VL")
    await wait_for(hass, lambda: _attr(hass, ATTR_MEDIA_VOLUME_LEVEL) == 1.0)
    await _call(hass, SERVICE_VOLUME_DOWN)
    await wait_for(hass, lambda: simulator.state.volume == CEILING_RAW)


@pytest.mark.usefixtures("setup_integration")
async def test_mute_source_and_sound_mode(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    await _call(hass, SERVICE_VOLUME_MUTE, **{ATTR_MEDIA_VOLUME_MUTED: True})
    await wait_for(hass, lambda: _attr(hass, ATTR_MEDIA_VOLUME_MUTED) is True)
    await _call(hass, SERVICE_SELECT_SOURCE, **{ATTR_INPUT_SOURCE: "DVD"})
    await wait_for(hass, lambda: _attr(hass, ATTR_INPUT_SOURCE) == "DVD")
    await _call(hass, SERVICE_SELECT_SOUND_MODE, **{ATTR_SOUND_MODE: "Extended Stereo"})
    await wait_for(hass, lambda: _attr(hass, ATTR_SOUND_MODE) == "Extended Stereo")
    assert simulator.state.input_id == "04"
    assert simulator.state.listening_mode == "0112"


@pytest.mark.usefixtures("setup_integration")
async def test_invalid_source_raises(hass: HomeAssistant) -> None:
    with pytest.raises(HomeAssistantError, match="NOPE"):
        await _call(hass, SERVICE_SELECT_SOURCE, **{ATTR_INPUT_SOURCE: "NOPE"})


@pytest.mark.usefixtures("setup_integration")
async def test_front_panel_changes_are_pushed(
    hass: HomeAssistant, simulator: PioneerSimulator
) -> None:
    await front_panel(simulator, "04FN")
    await wait_for(hass, lambda: _attr(hass, ATTR_INPUT_SOURCE) == "DVD")


async def test_unavailable_while_disconnected(
    hass: HomeAssistant, simulator: PioneerSimulator, setup_integration: MockConfigEntry
) -> None:
    await simulator.stop()
    await simulator.disconnect_clients()
    await wait_for(hass, lambda: hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE)
    await simulator.start("127.0.0.1", simulator.port)
    await wait_for(hass, lambda: hass.states.get(ENTITY_ID).state == STATE_ON, timeout=30)


@pytest.mark.usefixtures("setup_integration")
async def test_commands_in_standby_give_clear_error(
    hass: HomeAssistant, simulator: PioneerSimulator
) -> None:
    await _call(hass, SERVICE_TURN_OFF)
    await wait_for(hass, lambda: hass.states.get(ENTITY_ID).state == STATE_OFF)
    for service, data in (
        (SERVICE_VOLUME_UP, {}),
        (SERVICE_VOLUME_SET, {ATTR_MEDIA_VOLUME_LEVEL: 0.5}),
        (SERVICE_VOLUME_MUTE, {ATTR_MEDIA_VOLUME_MUTED: True}),
        (SERVICE_SELECT_SOURCE, {ATTR_INPUT_SOURCE: "DVD"}),
    ):
        with pytest.raises(ServiceValidationError) as err:
            await _call(hass, service, **data)
        assert err.value.translation_key == "receiver_off"
    assert simulator.received[-1] == "PF"  # nothing was sent after standby


async def test_hidden_inputs_option(
    hass: HomeAssistant, simulator: PioneerSimulator, setup_integration: MockConfigEntry
) -> None:
    hass.config_entries.async_update_entry(
        setup_integration, options={**setup_integration.options, "hidden_sources": ["04"]}
    )
    await wait_for(hass, lambda: "DVD" not in _attr(hass, ATTR_INPUT_SOURCE_LIST))
    assert "BD" in _attr(hass, ATTR_INPUT_SOURCE_LIST)
