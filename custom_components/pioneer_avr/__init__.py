"""Pioneer AVR (AVRpi): control Pioneer VSX/SC network receivers.

Setup flow: the config entry holds host and port, the options hold the volume
ceiling and the hidden inputs. ``async_setup_entry`` connects a
``PioneerReceiver`` (see ``receiver.py``) and stores it as
``entry.runtime_data``; entities subscribe to its updates. Changed options are
applied to the running receiver without reconnecting.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_HIDDEN_SOURCES, CONF_MAX_VOLUME_DB, DEFAULT_MAX_VOLUME_DB, DOMAIN
from .receiver import CannotConnect, PioneerReceiver

PLATFORMS: list[Platform] = [Platform.MEDIA_PLAYER, Platform.NUMBER]

type PioneerConfigEntry = ConfigEntry[PioneerReceiver]


async def async_setup_entry(hass: HomeAssistant, entry: PioneerConfigEntry) -> bool:
    """Connect to the receiver and set up its entities."""
    receiver = PioneerReceiver(
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        max_volume_db=entry.options.get(CONF_MAX_VOLUME_DB, DEFAULT_MAX_VOLUME_DB),
        hidden_sources=entry.options.get(CONF_HIDDEN_SOURCES, []),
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
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PioneerConfigEntry) -> bool:
    """Remove the entities and disconnect."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.shutdown()
    return unloaded


async def _async_options_updated(hass: HomeAssistant, entry: PioneerConfigEntry) -> None:
    """Apply a new ceiling or hidden-input list immediately (no reconnect)."""
    entry.runtime_data.update_options(
        max_volume_db=entry.options.get(CONF_MAX_VOLUME_DB, DEFAULT_MAX_VOLUME_DB),
        hidden_sources=entry.options.get(CONF_HIDDEN_SOURCES, []),
    )
