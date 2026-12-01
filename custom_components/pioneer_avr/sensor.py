"""Sensor entity: the receiver's front-panel text.

Shows what the receiver's display shows: the input name, the station on the
tuner and internet radio, the track on network and USB sources. Text that
scrolls on the display is shown in full (see ``display.py``). Unknown in
standby.
"""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PioneerConfigEntry
from .entity import PioneerEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PioneerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the display sensor."""
    async_add_entities([PioneerDisplaySensor(entry)])


class PioneerDisplaySensor(PioneerEntity, SensorEntity):
    """The front-panel text."""

    _attr_translation_key = "display"

    def __init__(self, entry: PioneerConfigEntry) -> None:
        """Create the entity."""
        super().__init__(entry, key="display")

    @property
    def native_value(self) -> str | None:
        """The text; None in standby or before the receiver reported any."""
        return self.receiver.display
