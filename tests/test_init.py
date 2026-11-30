"""Setup, unload, retry and diagnostics."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.pioneer_avr.const import DOMAIN
from pioneer_simulator import PioneerSimulator

from .helpers import wait_for


async def test_setup_and_unload(
    hass: HomeAssistant, simulator: PioneerSimulator, setup_integration: MockConfigEntry
) -> None:
    entry = setup_integration
    assert entry.state is ConfigEntryState.LOADED
    assert simulator.client_count == 1
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    await wait_for(hass, lambda: simulator.client_count == 0)


async def test_not_ready_when_unreachable(
    hass: HomeAssistant, socket_enabled: None, unused_tcp_port: int
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, data={CONF_HOST: "127.0.0.1", CONF_PORT: unused_tcp_port}
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_disconnects_when_home_assistant_stops(
    hass: HomeAssistant, simulator: PioneerSimulator, setup_integration: MockConfigEntry
) -> None:
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await wait_for(hass, lambda: simulator.client_count == 0)


async def test_diagnostics(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    setup_integration: MockConfigEntry,
) -> None:
    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, setup_integration)
    assert diagnostics["entry"]["data"][CONF_HOST] == "**REDACTED**"
    assert diagnostics["entry"]["unique_id"] == "**REDACTED**"
    assert diagnostics["receiver"]["amp"]["mac_addr"] == "**REDACTED**"
    assert diagnostics["receiver"]["amp"]["model"] == "VSX-921"
    assert diagnostics["receiver"]["available"] is True
