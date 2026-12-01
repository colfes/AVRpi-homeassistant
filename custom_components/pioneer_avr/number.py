"""Volume in dB as a number entity (main zone and zone 2), for automations."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PioneerConfigEntry
from .entity import PioneerEntity

PARALLEL_UPDATES = 0  # commands are queued and paced by aiopioneer


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PioneerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the volume (dB) entities."""
    entities = [PioneerVolumeNumber(entry)]
    if entry.runtime_data.zone2:
        entities.append(PioneerVolumeNumber(entry, zone2=True))
    async_add_entities(entities)


class PioneerVolumeNumber(PioneerEntity, NumberEntity):
    """Volume of a zone in dB; its maximum is the configured ceiling.

    Stays available in standby (showing the last volume); setting it then
    fails with a clear "receiver is in standby" error.
    """

    _attr_translation_key = "volume_db"
    _attr_native_unit_of_measurement = "dB"
    _attr_mode = NumberMode.SLIDER

    def __init__(self, entry: PioneerConfigEntry, *, zone2: bool = False) -> None:
        """Create the entity."""
        super().__init__(entry, key="volume_db", zone2=zone2)
        self._attr_native_min_value = self.zone.scale.db_min
        self._attr_native_step = self.zone.scale.db_step

    @property
    def native_max_value(self) -> float:
        """The volume ceiling (follows option changes)."""
        return self.zone.ceiling_db

    @property
    def native_value(self) -> float | None:
        """Current volume in dB (may exceed the maximum if set on the receiver)."""
        return self.zone.volume_db

    async def async_set_native_value(self, value: float) -> None:
        """Set the volume in dB."""
        await self._command(self.zone.set_volume_db(value))
