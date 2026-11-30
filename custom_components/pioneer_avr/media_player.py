"""Media player entity for the receiver's main zone."""

from __future__ import annotations

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PioneerConfigEntry
from .entity import PioneerEntity
from .volume import raw_to_level

PARALLEL_UPDATES = 0  # commands are queued and paced by aiopioneer


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PioneerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the main-zone media player."""
    async_add_entities([PioneerMediaPlayer(entry)])


class PioneerMediaPlayer(PioneerEntity, MediaPlayerEntity):
    """Power, volume, mute, input and listening mode of the main zone.

    The volume slider spans 0 .. the configured ceiling (100 % = ceiling).
    """

    _attr_name = None  # the device name, e.g. "Pioneer VSX-921"
    _attr_device_class = MediaPlayerDeviceClass.RECEIVER
    _attr_supported_features = (
        MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.SELECT_SOURCE
        | MediaPlayerEntityFeature.SELECT_SOUND_MODE
    )

    def __init__(self, entry: PioneerConfigEntry) -> None:
        """Create the entity; its unique ID is the device's."""
        super().__init__(entry, key=None)

    @property
    def state(self) -> MediaPlayerState | None:
        """On or off (standby); None while unknown."""
        if (power := self.receiver.power) is None:
            return None
        return MediaPlayerState.ON if power else MediaPlayerState.OFF

    @property
    def volume_level(self) -> float | None:
        """Volume as a fraction of the ceiling (capped at 1.0)."""
        raw = self.receiver.volume_raw
        if raw is None or not self.receiver.power:
            return None
        return raw_to_level(raw, self.receiver.ceiling_raw)

    @property
    def is_volume_muted(self) -> bool | None:
        """True if muted."""
        return self.receiver.muted if self.receiver.power else None

    @property
    def source(self) -> str | None:
        """Current input."""
        return self.receiver.source if self.receiver.power else None

    @property
    def source_list(self) -> list[str]:
        """Inputs reported by the receiver."""
        return self.receiver.source_list

    @property
    def sound_mode(self) -> str | None:
        """Current listening mode."""
        return self.receiver.sound_mode if self.receiver.power else None

    @property
    def sound_mode_list(self) -> list[str]:
        """Listening modes selectable for the current input signal."""
        return self.receiver.sound_mode_list

    async def async_turn_on(self) -> None:
        """Switch on."""
        await self._command(self.receiver.turn_on())

    async def async_turn_off(self) -> None:
        """Switch to standby."""
        await self._command(self.receiver.turn_off())

    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume; 1.0 is the ceiling."""
        await self._command(self.receiver.set_volume_level(volume))

    async def async_volume_up(self) -> None:
        """Volume up by 1 dB, never past the ceiling."""
        await self._command(self.receiver.volume_up())

    async def async_volume_down(self) -> None:
        """Volume down by 1 dB."""
        await self._command(self.receiver.volume_down())

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute."""
        await self._command(self.receiver.set_mute(mute))

    async def async_select_source(self, source: str) -> None:
        """Select an input by name."""
        await self._command(self.receiver.select_source(source))

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        """Select a listening mode by name."""
        await self._command(self.receiver.select_sound_mode(sound_mode))
