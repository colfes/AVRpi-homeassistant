"""Volume (dB) number entity."""

from __future__ import annotations

import pytest
from homeassistant.components.number import (
    ATTR_MAX,
    ATTR_MIN,
    ATTR_STEP,
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from pioneer_simulator import PioneerSimulator

from .conftest import CEILING_DB, CEILING_RAW, MAC
from .helpers import front_panel, volumes_sent, wait_for

ENTITY_ID = "number.pioneer_vsx_921_volume"


async def _set(hass: HomeAssistant, value: float) -> None:
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_VALUE: value},
        blocking=True,
    )


@pytest.mark.usefixtures("setup_integration")
async def test_shows_volume_in_db(hass: HomeAssistant) -> None:
    state = hass.states.get(ENTITY_ID)
    assert float(state.state) == -30.0
    assert state.attributes[ATTR_MIN] == -80.0
    assert state.attributes[ATTR_MAX] == CEILING_DB
    assert state.attributes[ATTR_STEP] == 0.5
    assert state.attributes[ATTR_UNIT_OF_MEASUREMENT] == "dB"
    assert er.async_get(hass).async_get(ENTITY_ID).unique_id == f"{MAC}_volume_db"


@pytest.mark.usefixtures("setup_integration")
async def test_set_volume_db(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    await _set(hass, -20.5)
    await wait_for(hass, lambda: simulator.state.volume == 120)
    await wait_for(hass, lambda: float(hass.states.get(ENTITY_ID).state) == -20.5)
    await _set(hass, CEILING_DB)
    await wait_for(hass, lambda: simulator.state.volume == CEILING_RAW)


@pytest.mark.usefixtures("setup_integration")
async def test_above_ceiling_is_refused(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    with pytest.raises(ServiceValidationError):
        await _set(hass, CEILING_DB + 0.5)
    assert volumes_sent(simulator) == []


@pytest.mark.usefixtures("setup_integration")
async def test_unavailable_in_standby(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    await front_panel(simulator, "PF")
    await wait_for(hass, lambda: hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE)
    await front_panel(simulator, "PO")
    await wait_for(hass, lambda: hass.states.get(ENTITY_ID).state != STATE_UNAVAILABLE)
