"""Shared fixtures: a simulated receiver on localhost and a config entry for it.

Tests talk real TCP to ``tools/pioneer_simulator.py`` through the real
aiopioneer library, so the whole stack below Home Assistant is exercised.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pioneer_avr.const import CONF_MAX_VOLUME_DB, DOMAIN
from pioneer_simulator import PioneerSimulator

HOST = "127.0.0.1"
MAC = "00:e0:36:ef:37:88"  # what the simulator reports, formatted
CEILING_DB = -10.0
CEILING_RAW = 141  # -10.0 dB


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load integrations from custom_components/."""


@pytest.fixture
async def simulator(socket_enabled: None) -> AsyncGenerator[PioneerSimulator]:
    """A switched-on simulated VSX-921 listening on a free localhost port.

    ``socket_enabled`` lifts Home Assistant's test socket block; connections
    are still limited to localhost.
    """
    sim = PioneerSimulator()
    sim.state.power = True
    await sim.start(HOST)
    yield sim
    await sim.stop()


@pytest.fixture
def config_entry(simulator: PioneerSimulator) -> MockConfigEntry:
    """A config entry pointing at the simulator, with the default ceiling."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Pioneer VSX-921",
        unique_id=MAC,
        data={CONF_HOST: HOST, CONF_PORT: simulator.port},
        options={CONF_MAX_VOLUME_DB: CEILING_DB},
    )


@pytest.fixture
async def setup_integration(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> AsyncGenerator[MockConfigEntry]:
    """Set up the integration against the simulator; unload afterwards."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    yield config_entry
    if config_entry.state.recoverable:
        await hass.config_entries.async_unload(config_entry.entry_id)
        await hass.async_block_till_done()
