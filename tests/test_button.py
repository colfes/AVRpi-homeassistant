"""Volume up / volume down buttons."""

from __future__ import annotations

import pytest
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pioneer_avr.const import CONF_MAX_VOLUME_DB, CONF_VOLUME_STEP_DB
from pioneer_simulator import PioneerSimulator

from .conftest import CEILING_DB, CEILING_RAW
from .helpers import front_panel, volumes_sent, wait_for

LOUDER = "button.pioneer_vsx_921_volume_up"
QUIETER = "button.pioneer_vsx_921_volume_down"


async def _press(hass: HomeAssistant, entity_id: str) -> None:
    await hass.services.async_call(
        BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: entity_id}, blocking=True
    )


@pytest.mark.usefixtures("setup_integration")
async def test_louder_and_quieter_stop_at_the_ceiling(
    hass: HomeAssistant, simulator: PioneerSimulator
) -> None:
    receiver = hass.config_entries.async_entries("pioneer_avr")[0].runtime_data
    await _press(hass, LOUDER)
    await wait_for(hass, lambda: simulator.state.volume == 103)  # 101 + 1 dB
    await _press(hass, QUIETER)
    await _press(hass, QUIETER)
    await wait_for(hass, lambda: simulator.state.volume == 99)
    await front_panel(simulator, f"{CEILING_RAW - 1:03d}VL")
    await wait_for(hass, lambda: receiver.volume_raw == CEILING_RAW - 1)
    for _ in range(3):
        await _press(hass, LOUDER)
    await wait_for(hass, lambda: simulator.state.volume == CEILING_RAW)
    assert max(volumes_sent(simulator)) == CEILING_RAW


async def test_volume_step_option(
    hass: HomeAssistant, config_entry: MockConfigEntry, simulator: PioneerSimulator
) -> None:
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_MAX_VOLUME_DB: CEILING_DB, CONF_VOLUME_STEP_DB: 2.5}
    )
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    await _press(hass, LOUDER)
    await wait_for(hass, lambda: simulator.state.volume == 106)  # 101 + 5 raw
    await hass.config_entries.async_unload(config_entry.entry_id)


@pytest.mark.usefixtures("setup_integration")
async def test_pressed_in_standby(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    receiver = hass.config_entries.async_entries("pioneer_avr")[0].runtime_data
    await front_panel(simulator, "PF")
    await wait_for(hass, lambda: receiver.power is False)
    with pytest.raises(ServiceValidationError) as err:
        await _press(hass, LOUDER)
    assert err.value.translation_key == "receiver_off"
    assert volumes_sent(simulator) == []
