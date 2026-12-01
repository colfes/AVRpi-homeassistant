"""Volume up / volume down buttons (main zone and zone 2).

Easier to hit on a phone than the volume slider, and they show up as large
buttons on the device page. Each press changes the volume by the volume step
from the options, never past the ceiling.
"""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PioneerConfigEntry
from .entity import PioneerEntity

PARALLEL_UPDATES = 0  # commands are queued and paced by aiopioneer

KEYS = ("volume_up", "volume_down")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PioneerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the volume buttons."""
    zones = [False, True] if entry.runtime_data.zone2 else [False]
    async_add_entities(
        PioneerVolumeButton(entry, key, zone2=zone2) for zone2 in zones for key in KEYS
    )


class PioneerVolumeButton(PioneerEntity, ButtonEntity):
    """One volume step up or down."""

    def __init__(self, entry: PioneerConfigEntry, key: str, *, zone2: bool = False) -> None:
        """Create the ``volume_up`` or ``volume_down`` button."""
        super().__init__(entry, key=key, zone2=zone2)
        self._attr_translation_key = key
        self._up = key == "volume_up"

    async def async_press(self) -> None:
        """Change the volume by one step."""
        zone = self.zone
        await self._command(zone.volume_up() if self._up else zone.volume_down())
