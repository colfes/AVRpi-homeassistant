"""Base class shared by all entities of the integration."""

from __future__ import annotations

from collections.abc import Awaitable

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity import Entity

from . import PioneerConfigEntry
from .const import DOMAIN, MANUFACTURER
from .receiver import (
    InvalidVolumeError,
    NotSupportedError,
    PioneerReceiver,
    ReceiverCommandError,
    ReceiverOffError,
    VolumeAboveCeilingError,
)

#: Errors caused by the request rather than the receiver -> translation key.
_VALIDATION_ERRORS: dict[type[ReceiverCommandError], str] = {
    VolumeAboveCeilingError: "volume_above_ceiling",
    ReceiverOffError: "receiver_off",
    InvalidVolumeError: "invalid_volume",
    NotSupportedError: "not_supported",
}


class PioneerEntity(Entity):
    """An entity of the receiver's main zone, updated by push."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: PioneerConfigEntry, key: str | None) -> None:
        """Attach the entity to the receiver device of ``entry``."""
        receiver = entry.runtime_data
        self.receiver: PioneerReceiver = receiver
        # The MAC (if reported) survives re-adding the receiver; else the entry.
        base_id = entry.unique_id or entry.entry_id
        self._attr_unique_id = base_id if key is None else f"{base_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, base_id)},
            connections={(CONNECTION_NETWORK_MAC, receiver.mac)} if receiver.mac else set(),
            manufacturer=MANUFACTURER,
            model=receiver.model,
            name=entry.title,
            sw_version=receiver.firmware,
        )

    async def async_added_to_hass(self) -> None:
        """Follow the receiver's pushed updates."""
        self.async_on_remove(self.receiver.add_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        """Available while the receiver is connected."""
        return self.receiver.available

    @staticmethod
    async def _command(command: Awaitable[None]) -> None:
        """Run a receiver command, reporting failures to the caller."""
        try:
            await command
        except ReceiverCommandError as err:
            if key := _VALIDATION_ERRORS.get(type(err)):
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
