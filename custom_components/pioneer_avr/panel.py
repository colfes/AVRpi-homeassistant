"""The remote page in the sidebar and the remote card for dashboards.

Both are one web component file, ``frontend/pioneer-remote.js``. This module
serves it and loads it on every page of the frontend (so the card is in the
card picker without installing anything), once per Home Assistant run. The
URL carries a hash of the file, so browsers fetch it again after an update.

The sidebar page is optional (``CONF_SIDEBAR_REMOTE``, off by default) and
belongs to one receiver: its config tells the page the receiver's device, and
the page finds the entities from there. Without the frontend (e.g. in tests
or minimal setups) nothing is registered.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from homeassistant.components.frontend import add_extra_js_url, async_remove_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import slugify

from .const import DOMAIN

STATIC_URL = f"/{DOMAIN}_frontend"
SCRIPT = "pioneer-remote.js"
PANEL_ELEMENT = "pioneer-remote-panel"
PANEL_ICON = "mdi:remote-tv"
_SCRIPT_PATH = Path(__file__).parent / "frontend" / SCRIPT
_DATA = f"{DOMAIN}_frontend"


async def async_setup_frontend(hass: HomeAssistant) -> bool:
    """Serve the remote's script and load it on every page. False without a frontend."""
    if "frontend" not in hass.config.components or hass.http is None:
        return False
    if _DATA not in hass.data:
        content = await hass.async_add_executor_job(_SCRIPT_PATH.read_bytes)
        version = hashlib.sha256(content).hexdigest()[:12]
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(_SCRIPT_PATH.parent), cache_headers=True)]
        )
        url = f"{STATIC_URL}/{SCRIPT}?v={version}"
        add_extra_js_url(hass, url)
        hass.data[_DATA] = {"url": url, "panels": {}}
    return True


def script_url(hass: HomeAssistant) -> str | None:
    """Return the URL of the remote's script, or None before it is served."""
    data = hass.data.get(_DATA)
    return data["url"] if data else None


def panel_path(hass: HomeAssistant, entry: ConfigEntry) -> str | None:
    """Return the URL path of the entry's sidebar page, or None if it has none."""
    data = hass.data.get(_DATA)
    return data["panels"].get(entry.entry_id) if data else None


async def async_add_remote_panel(hass: HomeAssistant, entry: ConfigEntry, device_id: str) -> None:
    """Add the receiver's remote page to the sidebar (named like the receiver)."""
    data: dict[str, Any] | None = hass.data.get(_DATA)
    if data is None or entry.entry_id in data["panels"]:
        return
    path = slugify(entry.title, separator="-") or DOMAIN
    if not path.startswith("pioneer"):
        path = f"pioneer-{path}"
    if path in data["panels"].values():  # a second receiver of the same name
        path = f"{path}-{slugify(entry.entry_id, separator='-')}"
    await async_register_panel(
        hass,
        frontend_url_path=path,
        webcomponent_name=PANEL_ELEMENT,
        sidebar_title=entry.title,
        sidebar_icon=PANEL_ICON,
        module_url=data["url"],
        config={"device_id": device_id, "title": entry.title},
    )
    data["panels"][entry.entry_id] = path


def async_remove_remote_panel(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove the receiver's remote page from the sidebar, if it has one."""
    data = hass.data.get(_DATA)
    if data and (path := data["panels"].pop(entry.entry_id, None)):
        async_remove_panel(hass, path, warn_if_unknown=False)
