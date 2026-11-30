"""Volume in dB as a number entity, convenient for automations."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PioneerConfigEntry
from .entity import PioneerEntity
from .volume import DB_MIN, DB_STEP

PARALLEL_UPDATES = 0  # commands are queued and paced by aiopioneer


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PioneerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the volume (dB) entity."""
    async_add_entities([PioneerVolumeNumber(entry)])


class PioneerVolumeNumber(PioneerEntity, NumberEntity):
    """Main-zone volume in dB; its maximum is the configured ceiling.

    Stays available in standby (showing the last volume); setting it then
    fails with a clear "receiver is in standby" error.
    """

    _attr_translation_key = "volume_db"
    _attr_native_unit_of_measurement = "dB"
    _attr_native_min_value = DB_MIN
    _attr_native_step = DB_STEP
    _attr_mode = NumberMode.SLIDER

    def __init__(self, entry: PioneerConfigEntry) -> None:
        """Create the entity."""
        super().__init__(entry, key="volume_db")

    @property
    def native_max_value(self) -> float:
        """The volume ceiling (follows option changes)."""
        return self.receiver.ceiling_db

    @property
    def native_value(self) -> float | None:
        """Current volume in dB (may exceed the maximum if set on the receiver)."""
        return self.receiver.volume_db

    async def async_set_native_value(self, value: float) -> None:
        """Set the volume in dB."""
        await self._command(self.receiver.set_volume_db(value))
