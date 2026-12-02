"""Remote card and sidebar page: the script is served, the page follows the option."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from unittest.mock import patch

import pytest
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.pioneer_avr.const import CONF_SIDEBAR_REMOTE, DOMAIN
from custom_components.pioneer_avr.panel import PANEL_ELEMENT, panel_path, script_url

from .conftest import MAC

PATH = "pioneer-vsx-921"


@pytest.fixture
async def frontend(hass: HomeAssistant) -> AsyncGenerator[list[str]]:
    """HTTP for real, the frontend faked (its files are not installed in tests).

    Yields the URLs added to every page.
    """
    assert await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")
    added: list[str] = []
    with patch(
        "custom_components.pioneer_avr.panel.add_extra_js_url", lambda _, url: added.append(url)
    ):
        yield added


async def _set_sidebar(hass: HomeAssistant, entry: MockConfigEntry, show: bool) -> None:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remote"}
    )
    assert result["step_id"] == "remote"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SIDEBAR_REMOTE: show}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_without_frontend_nothing_is_registered(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    await _set_sidebar(hass, setup_integration, True)
    assert script_url(hass) is None
    assert panel_path(hass, setup_integration) is None
    assert setup_integration.options[CONF_SIDEBAR_REMOTE] is True


async def test_card_script_is_served(
    hass: HomeAssistant,
    frontend: list[str],
    setup_integration: MockConfigEntry,
    hass_client_no_auth: ClientSessionGenerator,
) -> None:
    url = script_url(hass)
    assert frontend == [url]
    assert "?v=" in url
    client = await hass_client_no_auth()
    response = await client.get(url)
    assert response.status == 200
    script = await response.text()
    assert 'customElements.define("pioneer-remote-card"' in script
    assert f'customElements.define("{PANEL_ELEMENT}"' in script
    assert panel_path(hass, setup_integration) is None  # the sidebar page is opt-in
    assert PATH not in hass.data.get(DATA_PANELS, {})


async def test_sidebar_page_follows_the_option(
    hass: HomeAssistant,
    frontend: list[str],
    setup_integration: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, MAC), setup_integration.entry_id
    )
    await _set_sidebar(hass, setup_integration, True)
    panel = hass.data[DATA_PANELS][PATH]
    assert panel_path(hass, setup_integration) == PATH
    assert panel.sidebar_title == "Pioneer VSX-921"
    assert panel.sidebar_icon == "mdi:remote-tv"
    assert not panel.require_admin
    assert panel.config["device_id"] == device.id
    assert panel.config["_panel_custom"]["name"] == PANEL_ELEMENT
    assert panel.config["_panel_custom"]["module_url"] == script_url(hass)

    await _set_sidebar(hass, setup_integration, True)  # unchanged: still one page
    assert panel_path(hass, setup_integration) == PATH
    await _set_sidebar(hass, setup_integration, False)
    assert PATH not in hass.data[DATA_PANELS]
    assert panel_path(hass, setup_integration) is None


async def test_page_added_on_start_and_removed_on_unload(
    hass: HomeAssistant, frontend: list[str], config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        config_entry, options={**config_entry.options, CONF_SIDEBAR_REMOTE: True}
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert PATH in hass.data[DATA_PANELS]
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert PATH not in hass.data[DATA_PANELS]
    assert len(frontend) == 1  # the script is added once per run
