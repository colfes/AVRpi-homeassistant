"""Switch entity: tone control (on) or tone bypass (off)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PioneerConfigEntry
from .entity import PioneerEntity
from .features import TONE

PARALLEL_UPDATES = 0  # commands are queued and paced by aiopioneer


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PioneerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the tone switch."""
    async_add_entities([PioneerToneSwitch(entry)])


class PioneerToneSwitch(PioneerEntity, SwitchEntity):
    """On: bass and treble as set on the receiver apply. Off: tone bypass."""

    _attr_translation_key = TONE.key
    _attr_entity_registry_enabled_default = False

    def __init__(self, entry: PioneerConfigEntry) -> None:
        """Create the entity."""
        super().__init__(entry, key=TONE.key)

    @property
    def available(self) -> bool:
        """Unavailable while disconnected or if the model has no tone control."""
        return super().available and self.receiver.supports(TONE.key)

    @property
    def is_on(self) -> bool | None:
        """True if tone control is on; None in standby or while unknown."""
        if not self.receiver.power or (value := self.receiver.setting(TONE.key)) is None:
            return None
        return value == "on"

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Use the receiver's bass and treble settings."""
        await self._command(self.receiver.set_setting(TONE.key, "on"))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Bypass bass and treble."""
        await self._command(self.receiver.set_setting(TONE.key, "bypass"))
