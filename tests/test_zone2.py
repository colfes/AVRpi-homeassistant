"""Zone 2: off by default, a device of its own once switched on in the options."""

from __future__ import annotations

import pytest
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.components.media_player import (
    ATTR_INPUT_SOURCE,
    ATTR_INPUT_SOURCE_LIST,
    ATTR_MEDIA_VOLUME_LEVEL,
    ATTR_SOUND_MODE_LIST,
    DOMAIN as MP_DOMAIN,
    SERVICE_SELECT_SOURCE,
)
from homeassistant.components.number import (
    ATTR_MAX,
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_ON,
    SERVICE_VOLUME_SET,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pioneer_avr.const import (
    CONF_MAX_VOLUME_DB,
    CONF_ZONE2,
    CONF_ZONE2_MAX_VOLUME_DB,
    DOMAIN,
)
from custom_components.pioneer_avr.receiver import VolumeAboveCeilingError
from pioneer_simulator import PioneerSimulator

from .conftest import CEILING_DB, MAC
from .helpers import wait_for

PLAYER = "media_player.pioneer_vsx_921_zone_2"
VOLUME = "number.pioneer_vsx_921_zone_2_volume"
LOUDER = "button.pioneer_vsx_921_zone_2_volume_up"
ZONE2_CEILING_RAW = 61  # -20 dB on the zone 2 scale


@pytest.fixture
async def zone2_entry(hass: HomeAssistant, config_entry: MockConfigEntry) -> MockConfigEntry:
    """The integration with zone 2 switched on (ceiling -20 dB)."""
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        config_entry,
        options={
            CONF_MAX_VOLUME_DB: CEILING_DB,
            CONF_ZONE2: True,
            CONF_ZONE2_MAX_VOLUME_DB: -20.0,
        },
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    yield config_entry
    await hass.config_entries.async_unload(config_entry.entry_id)


async def _call(hass: HomeAssistant, domain: str, service: str, entity_id: str, **data: object):
    await hass.services.async_call(
        domain, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True
    )


def _zone2_device(
    registry: dr.DeviceRegistry, entry: MockConfigEntry
) -> dr.ChildDeviceEntry | None:
    return registry.async_get_child_device_by_identifier((DOMAIN, f"{MAC}_zone2"), entry.entry_id)


async def test_off_by_default(
    hass: HomeAssistant, setup_integration: MockConfigEntry, device_registry: dr.DeviceRegistry
) -> None:
    assert hass.states.get(PLAYER) is None
    assert _zone2_device(device_registry, setup_integration) is None


async def test_zone2_device_and_entities(
    hass: HomeAssistant,
    zone2_entry: MockConfigEntry,
    simulator: PioneerSimulator,
    device_registry: dr.DeviceRegistry,
) -> None:
    main = device_registry.async_get_device_by_identifier((DOMAIN, MAC), zone2_entry.entry_id)
    zone2 = _zone2_device(device_registry, zone2_entry)
    assert zone2.name == "Zone 2"
    assert zone2.parent_device_id == main.id
    state = hass.states.get(PLAYER)
    assert state.state == STATE_OFF
    assert ATTR_SOUND_MODE_LIST not in state.attributes
    assert "DVD" in state.attributes[ATTR_INPUT_SOURCE_LIST]
    assert "BD" not in state.attributes[ATTR_INPUT_SOURCE_LIST]  # not a zone 2 input
    assert hass.states.get(VOLUME).attributes[ATTR_MAX] == -20.0

    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, MP_DOMAIN, SERVICE_VOLUME_SET, PLAYER, volume_level=0.5)
    assert err.value.translation_key == "zone2_off"

    await _call(hass, MP_DOMAIN, SERVICE_TURN_ON, PLAYER)
    await wait_for(hass, lambda: hass.states.get(PLAYER).state == STATE_ON)

    await _call(hass, MP_DOMAIN, SERVICE_VOLUME_SET, PLAYER, volume_level=1.0)
    await wait_for(hass, lambda: simulator.state.zone2_volume == ZONE2_CEILING_RAW)
    assert hass.states.get(PLAYER).attributes[ATTR_MEDIA_VOLUME_LEVEL] == 1.0
    await _call(hass, BUTTON_DOMAIN, SERVICE_PRESS, LOUDER)  # at the ceiling: no change
    with pytest.raises(ServiceValidationError):  # above the maximum (the ceiling)
        await _call(hass, NUMBER_DOMAIN, SERVICE_SET_VALUE, VOLUME, **{ATTR_VALUE: -10.0})
    with pytest.raises(VolumeAboveCeilingError):  # the zone's own gate
        await zone2_entry.runtime_data.zone2.set_volume_db(-10.0)
    await _call(hass, NUMBER_DOMAIN, SERVICE_SET_VALUE, VOLUME, **{ATTR_VALUE: -45.0})
    await wait_for(hass, lambda: simulator.state.zone2_volume == 36)

    hass.config_entries.async_update_entry(  # applied live, like the main ceiling
        zone2_entry, options={**zone2_entry.options, CONF_ZONE2_MAX_VOLUME_DB: -50.0}
    )
    await hass.async_block_till_done()
    assert hass.states.get(VOLUME).attributes[ATTR_MAX] == -50.0
    await _call(hass, MP_DOMAIN, SERVICE_VOLUME_SET, PLAYER, volume_level=1.0)
    await wait_for(hass, lambda: simulator.state.zone2_volume == 31)

    await _call(hass, MP_DOMAIN, SERVICE_SELECT_SOURCE, PLAYER, source="CD")
    await wait_for(hass, lambda: hass.states.get(PLAYER).attributes[ATTR_INPUT_SOURCE] == "CD")
    assert simulator.state.zone2_input == "01"
    assert all(int(c[:2]) <= ZONE2_CEILING_RAW for c in simulator.received if c.endswith("ZV"))
    assert "ZU" not in simulator.received


async def test_switching_zone2_off_removes_the_device(
    hass: HomeAssistant,
    zone2_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    result = await hass.config_entries.options.async_init(zone2_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone2"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_ZONE2: False, CONF_ZONE2_MAX_VOLUME_DB: -20.0}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    await wait_for(hass, lambda: zone2_entry.state is ConfigEntryState.LOADED)
    assert zone2_entry.runtime_data.zone2 is None
    assert _zone2_device(device_registry, zone2_entry) is None
    assert entity_registry.async_get(PLAYER) is None
    assert hass.states.get("media_player.pioneer_vsx_921") is not None
