"""Base class shared by all entities of the integration."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import cast

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import ChildDeviceInfo, DeviceInfo
from homeassistant.helpers.entity import Entity

from . import PioneerConfigEntry, device_id, receiver_device_info
from .const import DOMAIN
from .receiver import (
    InvalidVolumeError,
    MediaControlUnavailableError,
    NotSupportedError,
    PioneerReceiver,
    PioneerZone,
    ReceiverCommandError,
    ReceiverOffError,
    UnknownRemoteKeyError,
    VolumeAboveCeilingError,
)

#: Errors caused by the request rather than the receiver -> translation key.
_VALIDATION_ERRORS: dict[type[ReceiverCommandError], str] = {
    VolumeAboveCeilingError: "volume_above_ceiling",
    ReceiverOffError: "receiver_off",
    InvalidVolumeError: "invalid_volume",
    NotSupportedError: "not_supported",
    MediaControlUnavailableError: "media_control_unavailable",
    UnknownRemoteKeyError: "unknown_remote_key",
}


class PioneerEntity(Entity):
    """An entity of the receiver (main zone) or of zone 2, updated by push.

    ``self.zone`` is the zone the entity controls: the receiver itself (main
    zone) or ``receiver.zone2``, whose entities belong to a child device of
    the receiver.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: PioneerConfigEntry, key: str | None, *, zone2: bool = False) -> None:
        """Attach the entity to the receiver (or zone 2) device of ``entry``."""
        receiver = entry.runtime_data
        self.receiver: PioneerReceiver = receiver
        zone = receiver.zone2 if zone2 else receiver
        assert zone is not None
        self.zone: PioneerZone = zone
        self._entry = entry
        self._zone2 = zone2
        own_id = device_id(entry, zone2=zone2)
        self._attr_unique_id = own_id if key is None else f"{own_id}_{key}"
        if not zone2:
            self._attr_device_info = receiver_device_info(entry, receiver)

    @property
    def device_info(self) -> DeviceInfo | None:
        """The receiver's device, or the zone 2 child device of it."""
        if not self._zone2:
            return self._attr_device_info
        registry = dr.async_get(self.hass)
        parent = registry.async_get_device_by_identifier(
            (DOMAIN, device_id(self._entry)), self._entry.entry_id
        )
        assert parent is not None  # registered in async_setup_entry
        return cast(
            DeviceInfo,
            ChildDeviceInfo(
                identifiers={(DOMAIN, device_id(self._entry, zone2=True))},
                name="Zone 2",  # shown with the receiver's name in front
                parent_device_id=parent.id,
            ),
        )

    async def async_added_to_hass(self) -> None:
        """Follow the receiver's pushed updates."""
        self.async_on_remove(self.receiver.add_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        """Available while the receiver is connected."""
        return self.zone.available

    async def _command(self, command: Awaitable[None]) -> None:
        """Run a receiver command, reporting failures to the caller."""
        try:
            await command
        except ReceiverCommandError as err:
            if key := _VALIDATION_ERRORS.get(type(err)):
                if key == "receiver_off" and self.zone is not self.receiver:
                    key = "zone2_off"
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key=key,
                    translation_placeholders={"error": str(err)},
                ) from err
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err
