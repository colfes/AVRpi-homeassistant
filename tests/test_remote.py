"""Remote entity: keys of the receiver's on-screen menus."""

from __future__ import annotations

import pytest
from homeassistant.components.remote import (
    ATTR_COMMAND,
    ATTR_DELAY_SECS,
    DOMAIN as REMOTE_DOMAIN,
    SERVICE_SEND_COMMAND,
)
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_OFF, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.pioneer_avr.features import REMOTE_KEYS
from pioneer_simulator import PioneerSimulator

from .helpers import front_panel, wait_for

REMOTE = "remote.pioneer_vsx_921_remote"
DISPLAY = "sensor.pioneer_vsx_921_display"
MENU_CODES = {
    "CUP",
    "CDN",
    "CLE",
    "CRI",
    "CEN",
    "CRT",
    "HM",
    "STS",
    "KOF",
    "ATA",
    "VPA",
    "HPA",
    "CLC",
}


async def _send(hass: HomeAssistant, *keys: str, **data: object) -> None:
    await hass.services.async_call(
        REMOTE_DOMAIN,
        SERVICE_SEND_COMMAND,
        {ATTR_ENTITY_ID: REMOTE, ATTR_COMMAND: list(keys), **data},
        blocking=True,
    )


def _menu_codes(simulator: PioneerSimulator) -> list[str]:
    return [command for command in simulator.received if command in MENU_CODES]


@pytest.mark.usefixtures("setup_integration")
async def test_navigate_the_home_menu(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    state = hass.states.get(REMOTE)
    assert state.state == STATE_ON
    assert state.attributes["commands"] == list(REMOTE_KEYS)
    await _send(hass, "home_menu")
    await wait_for(hass, lambda: hass.states.get(DISPLAY).state == "1.Auto MCACC")
    await _send(hass, "down", num_repeats=3, delay_secs=0)
    await wait_for(hass, lambda: hass.states.get(DISPLAY).state == "4.System Setup")
    await _send(hass, "OK")  # any case, aliases work too
    await wait_for(hass, lambda: hass.states.get(DISPLAY).state == "> System Setup")
    await _send(hass, "return", "exit", **{ATTR_DELAY_SECS: 0})
    await wait_for(hass, lambda: hass.states.get(DISPLAY).state == "BD")
    assert _menu_codes(simulator) == ["HM", "CDN", "CDN", "CDN", "CEN", "CRT", "KOF"]


@pytest.mark.usefixtures("setup_integration")
async def test_settings_menus(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    for key, code in [
        ("audio_settings", "ATA"),
        ("video_settings", "VPA"),
        ("hdmi_settings", "HPA"),
        ("channel_levels", "CLC"),
        ("status", "STS"),
        ("left", "CLE"),
        ("right", "CRI"),
        ("up", "CUP"),
    ]:
        await _send(hass, key)
        await wait_for(hass, lambda code=code: _menu_codes(simulator)[-1:] == [code])
    await wait_for(hass, lambda: hass.states.get(DISPLAY).state == "STATUS")


@pytest.mark.usefixtures("setup_integration")
async def test_unknown_key_sends_nothing(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    with pytest.raises(ServiceValidationError) as err:
        await _send(hass, "up", "volume_max")
    assert err.value.translation_key == "unknown_remote_key"
    assert "home_menu" in err.value.translation_placeholders["error"]
    with pytest.raises(ServiceValidationError) as err:
        await _send(hass, "down", num_repeats=51)
    assert err.value.translation_key == "too_many_presses"
    await hass.async_block_till_done()
    assert _menu_codes(simulator) == []


@pytest.mark.usefixtures("setup_integration")
async def test_standby_and_power(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    await hass.services.async_call(
        REMOTE_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: REMOTE}, blocking=True
    )
    await wait_for(hass, lambda: hass.states.get(REMOTE).state == STATE_OFF)
    assert simulator.state.power is False
    with pytest.raises(ServiceValidationError) as err:
        await _send(hass, "home_menu")
    assert err.value.translation_key == "receiver_off"
    await front_panel(simulator, "PO")
    await wait_for(hass, lambda: hass.states.get(REMOTE).state == STATE_ON)
