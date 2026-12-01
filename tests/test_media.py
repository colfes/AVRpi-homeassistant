"""Now playing: display sensor, media controls and media title."""

from __future__ import annotations

import pytest
from homeassistant.components.media_player import (
    ATTR_MEDIA_TITLE,
    DOMAIN as MP_DOMAIN,
    SERVICE_SELECT_SOURCE,
    MediaPlayerEntityFeature,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    SERVICE_MEDIA_NEXT_TRACK,
    SERVICE_MEDIA_PAUSE,
    SERVICE_MEDIA_PLAY,
    SERVICE_MEDIA_PLAY_PAUSE,
    STATE_ON,
    STATE_PAUSED,
    STATE_PLAYING,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.pioneer_avr.receiver import MediaControlUnavailableError
from pioneer_simulator import PioneerSimulator

from .helpers import front_panel, wait_for

PLAYER = "media_player.pioneer_vsx_921"
DISPLAY = "sensor.pioneer_vsx_921_display"


async def _call(hass: HomeAssistant, service: str, **data: object) -> None:
    await hass.services.async_call(
        MP_DOMAIN, service, {ATTR_ENTITY_ID: PLAYER, **data}, blocking=True
    )


def _state(hass: HomeAssistant, entity_id: str = PLAYER) -> str:
    return hass.states.get(entity_id).state


def _features(hass: HomeAssistant) -> MediaPlayerEntityFeature:
    return MediaPlayerEntityFeature(hass.states.get(PLAYER).attributes[ATTR_SUPPORTED_FEATURES])


@pytest.mark.usefixtures("setup_integration")
async def test_display_sensor(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    await wait_for(hass, lambda: _state(hass, DISPLAY) == "BD")
    await simulator.show("ROCK ANTENNE")
    await wait_for(hass, lambda: _state(hass, DISPLAY) == "ROCK ANTENNE")
    await front_panel(simulator, "PF")
    await wait_for(hass, lambda: _state(hass, DISPLAY) == STATE_UNKNOWN)


@pytest.mark.usefixtures("setup_integration")
async def test_media_controls_on_internet_radio(
    hass: HomeAssistant, simulator: PioneerSimulator
) -> None:
    await wait_for(hass, lambda: _state(hass) == STATE_ON)  # BD: nothing to control
    assert not _features(hass) & MediaPlayerEntityFeature.PAUSE
    assert hass.states.get(PLAYER).attributes.get(ATTR_MEDIA_TITLE) is None

    await _call(hass, SERVICE_SELECT_SOURCE, source="INTERNET RADIO")
    await wait_for(hass, lambda: _state(hass) == STATE_PLAYING)
    features = _features(hass)
    assert features & MediaPlayerEntityFeature.PAUSE
    assert features & MediaPlayerEntityFeature.NEXT_TRACK
    await simulator.show("Radio Paradise")
    await wait_for(
        hass, lambda: hass.states.get(PLAYER).attributes.get(ATTR_MEDIA_TITLE) == "Radio Paradise"
    )

    await _call(hass, SERVICE_MEDIA_PAUSE)
    assert _state(hass) == STATE_PAUSED
    await _call(hass, SERVICE_MEDIA_PLAY_PAUSE)  # paused -> play
    assert _state(hass) == STATE_PLAYING
    await _call(hass, SERVICE_MEDIA_NEXT_TRACK)
    await wait_for(hass, lambda: "13NW" in simulator.received)
    assert [c for c in simulator.received if c.endswith("NW")] == ["11NW", "10NW", "13NW"]


@pytest.mark.usefixtures("setup_integration")
async def test_next_preset_on_the_tuner(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    await _call(hass, SERVICE_SELECT_SOURCE, source="TUNER")
    await wait_for(hass, lambda: _state(hass) == STATE_PLAYING)
    assert not _features(hass) & MediaPlayerEntityFeature.PAUSE
    await _call(hass, SERVICE_MEDIA_NEXT_TRACK)
    await wait_for(hass, lambda: simulator.state.tuner_preset == "A02")


@pytest.mark.usefixtures("setup_integration")
async def test_media_control_on_an_hdmi_input(hass: HomeAssistant) -> None:
    await wait_for(hass, lambda: _state(hass) == STATE_ON)
    with pytest.raises(HomeAssistantError):  # Home Assistant: feature not supported
        await _call(hass, SERVICE_MEDIA_PLAY)
    receiver = hass.config_entries.async_entries("pioneer_avr")[0].runtime_data
    with pytest.raises(MediaControlUnavailableError):  # the receiver's own check
        await receiver.media_control("play")
