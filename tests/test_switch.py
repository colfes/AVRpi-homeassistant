"""Tone control switch (disabled by default)."""

from __future__ import annotations

from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from pioneer_simulator import PioneerSimulator

from .helpers import front_panel, wait_for

ENTITY_ID = "switch.pioneer_vsx_921_tone_control"


async def test_tone_switch(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    simulator: PioneerSimulator,
    entity_registry: er.EntityRegistry,
) -> None:
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    entry = entity_registry.async_get(ENTITY_ID)
    assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    entity_registry.async_update_entity(ENTITY_ID, disabled_by=None)
    await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(ENTITY_ID).state == STATE_OFF  # bypass
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: ENTITY_ID}, blocking=True
    )
    await wait_for(hass, lambda: hass.states.get(ENTITY_ID).state == STATE_ON)
    assert simulator.state.tone_on
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: ENTITY_ID}, blocking=True
    )
    await wait_for(hass, lambda: hass.states.get(ENTITY_ID).state == STATE_OFF)
    await front_panel(simulator, "PF")
    await wait_for(hass, lambda: hass.states.get(ENTITY_ID).state == STATE_UNKNOWN)
    await hass.config_entries.async_unload(config_entry.entry_id)
