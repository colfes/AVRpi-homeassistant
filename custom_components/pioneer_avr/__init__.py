"""Pioneer AVR (AVRpi): control Pioneer VSX/SC network receivers.

Setup flow: the config entry holds host and port, the options hold the volume
ceiling. ``async_setup_entry`` connects a ``PioneerReceiver`` (see
``receiver.py``) and stores it as ``entry.runtime_data``; entities subscribe
to its updates. Changing the options reloads the entry (OptionsFlowWithReload).
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_MAX_VOLUME_DB, DEFAULT_MAX_VOLUME_DB, DOMAIN
from .receiver import CannotConnect, PioneerReceiver

PLATFORMS: list[Platform] = [Platform.MEDIA_PLAYER, Platform.NUMBER]

type PioneerConfigEntry = ConfigEntry[PioneerReceiver]


async def async_setup_entry(hass: HomeAssistant, entry: PioneerConfigEntry) -> bool:
    """Connect to the receiver and set up its entities."""
    receiver = PioneerReceiver(
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        max_volume_db=entry.options.get(CONF_MAX_VOLUME_DB, DEFAULT_MAX_VOLUME_DB),
    )
    try:
        await receiver.connect()
    except CannotConnect as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"host": entry.data[CONF_HOST], "error": str(err)},
        ) from err

    entry.runtime_data = receiver

    async def _disconnect_on_stop(_event: Event) -> None:
        await receiver.shutdown()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _disconnect_on_stop))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PioneerConfigEntry) -> bool:
    """Remove the entities and disconnect."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.shutdown()
    return unloaded
