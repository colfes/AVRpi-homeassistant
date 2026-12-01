"""Pioneer AVR (AVRpi): control Pioneer VSX/SC network receivers.

Setup flow: the config entry holds host and port, the options hold the volume
ceiling, the hidden inputs, the volume step, the listening modes to offer,
zone 2 and the names of MCACC memories and tuner presets (see
``options.py``). ``async_setup_entry`` connects a ``PioneerReceiver`` (see
``receiver.py``) and stores it as ``entry.runtime_data``; entities subscribe
to its updates. Changed options are applied to the running receiver without
reconnecting, except switching zone 2 on or off, which reloads the entry.

Zone 2 is a child device of the receiver (``<title> Zone 2``), so it can be
placed in another area.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo

from .const import DOMAIN, MANUFACTURER
from .options import receiver_settings, zone2_enabled
from .receiver import CannotConnect, PioneerReceiver

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.REMOTE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

type PioneerConfigEntry = ConfigEntry[PioneerReceiver]


def device_id(entry: ConfigEntry, zone2: bool = False) -> str:
    """Return the identifier of the receiver's device, or of its zone 2 device.

    The MAC (if reported) survives re-adding the receiver; else the entry id.
    """
    base_id = entry.unique_id or entry.entry_id
    return f"{base_id}_zone2" if zone2 else base_id


def receiver_device_info(entry: ConfigEntry, receiver: PioneerReceiver) -> DeviceInfo:
    """Describe the receiver's device (the main zone's entities belong to it)."""
    return DeviceInfo(
        identifiers={(DOMAIN, device_id(entry))},
        connections={(CONNECTION_NETWORK_MAC, receiver.mac)} if receiver.mac else set(),
        manufacturer=MANUFACTURER,
        model=receiver.model,
        name=entry.title,
        sw_version=receiver.firmware,
    )


async def async_setup_entry(hass: HomeAssistant, entry: PioneerConfigEntry) -> bool:
    """Connect to the receiver and set up its entities."""
    receiver = PioneerReceiver(
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        zone2=zone2_enabled(entry.options),
        **receiver_settings(entry.options),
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
    # Registered up front: the zone 2 device needs it as its parent.
    registry = dr.async_get(hass)
    registry.async_get_or_create(
        config_entry_id=entry.entry_id, **receiver_device_info(entry, receiver)
    )
    if receiver.zone2 is None:
        _remove_zone2_device(hass, entry)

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
    """Apply changed options immediately (no reconnect unless zone 2 changes).

    Entities read the MCACC and preset names from ``entry.options`` directly;
    ``update_options`` notifies them.
    """
    receiver = entry.runtime_data
    if zone2_enabled(entry.options) != receiver.zone2_enabled:
        hass.config_entries.async_schedule_reload(entry.entry_id)
        return
    receiver.update_options(**receiver_settings(entry.options))


def _remove_zone2_device(hass: HomeAssistant, entry: PioneerConfigEntry) -> None:
    """Remove the zone 2 device (and its entities) after zone 2 was switched off."""
    registry = dr.async_get(hass)
    identifier = (DOMAIN, device_id(entry, zone2=True))
    if device := registry.async_get_child_device_by_identifier(identifier, entry.entry_id):
        registry.async_remove_device(device.id)
