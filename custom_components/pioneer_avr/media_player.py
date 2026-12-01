"""Media player entities: the main zone and, if chosen, zone 2.

The main zone also offers the listening mode, media controls for inputs
that have them (network, USB, Bluetooth adapter: play, pause, stop, next,
previous; tuner: next/previous preset) and the front-panel text as the
media title on those inputs.
"""

from __future__ import annotations

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PioneerConfigEntry
from .entity import PioneerEntity
from .volume import raw_to_level

PARALLEL_UPDATES = 0  # commands are queued and paced by aiopioneer

#: Features of every zone.
ZONE_FEATURES = (
    MediaPlayerEntityFeature.TURN_ON
    | MediaPlayerEntityFeature.TURN_OFF
    | MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_STEP
    | MediaPlayerEntityFeature.VOLUME_MUTE
    | MediaPlayerEntityFeature.SELECT_SOURCE
)

#: Media control (``features.MEDIA_ACTIONS``) -> feature.
MEDIA_FEATURES = {
    "play": MediaPlayerEntityFeature.PLAY,
    "pause": MediaPlayerEntityFeature.PAUSE,
    "stop": MediaPlayerEntityFeature.STOP,
    "next": MediaPlayerEntityFeature.NEXT_TRACK,
    "previous": MediaPlayerEntityFeature.PREVIOUS_TRACK,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PioneerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the main-zone media player and, if chosen, the zone 2 one."""
    entities: list[PioneerZonePlayer] = [PioneerMediaPlayer(entry)]
    if entry.runtime_data.zone2:
        entities.append(PioneerZonePlayer(entry, zone2=True))
    async_add_entities(entities)


class PioneerZonePlayer(PioneerEntity, MediaPlayerEntity):
    """Power, volume, mute and input of a zone.

    The volume slider spans 0 .. the configured ceiling (100 % = ceiling).
    """

    _attr_name = None  # the device name, e.g. "Pioneer VSX-921 Zone 2"
    _attr_device_class = MediaPlayerDeviceClass.RECEIVER
    _attr_supported_features = ZONE_FEATURES

    def __init__(self, entry: PioneerConfigEntry, *, zone2: bool = False) -> None:
        """Create the entity; its unique ID is the device's."""
        super().__init__(entry, key=None, zone2=zone2)

    @property
    def state(self) -> MediaPlayerState | None:
        """On or off (standby); None while unknown."""
        if (power := self.zone.power) is None:
            return None
        return MediaPlayerState.ON if power else MediaPlayerState.OFF

    @property
    def volume_level(self) -> float | None:
        """Volume as a fraction of the ceiling (capped at 1.0)."""
        raw = self.zone.volume_raw
        if raw is None or not self.zone.power:
            return None
        return raw_to_level(raw, self.zone.ceiling_raw)

    @property
    def is_volume_muted(self) -> bool | None:
        """True if muted."""
        return self.zone.muted if self.zone.power else None

    @property
    def source(self) -> str | None:
        """Current input."""
        return self.zone.source if self.zone.power else None

    @property
    def source_list(self) -> list[str]:
        """Inputs reported by the receiver."""
        return self.zone.source_list

    async def async_turn_on(self) -> None:
        """Switch on."""
        await self._command(self.zone.turn_on())

    async def async_turn_off(self) -> None:
        """Switch to standby."""
        await self._command(self.zone.turn_off())

    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume; 1.0 is the ceiling."""
        await self._command(self.zone.set_volume_level(volume))

    async def async_volume_up(self) -> None:
        """Volume up by one step, never past the ceiling."""
        await self._command(self.zone.volume_up())

    async def async_volume_down(self) -> None:
        """Volume down by one step."""
        await self._command(self.zone.volume_down())

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute."""
        await self._command(self.zone.set_mute(mute))

    async def async_select_source(self, source: str) -> None:
        """Select an input by name."""
        await self._command(self.zone.select_source(source))


class PioneerMediaPlayer(PioneerZonePlayer):
    """The main zone: adds listening mode, media controls and now playing."""

    _attr_name = None  # the device name, e.g. "Pioneer VSX-921"

    def __init__(self, entry: PioneerConfigEntry) -> None:
        """Create the entity; its unique ID is the device's."""
        super().__init__(entry)

    @property
    def supported_features(self) -> MediaPlayerEntityFeature:
        """Zone features, listening mode and the media controls of the current input."""
        features = ZONE_FEATURES | MediaPlayerEntityFeature.SELECT_SOUND_MODE
        for action in self.receiver.media_controls:
            features |= MEDIA_FEATURES[action]
        return features

    @property
    def state(self) -> MediaPlayerState | None:
        """Playing or paused on playable inputs, else on; off in standby."""
        playback = self.receiver.playback
        if playback == "playing":
            return MediaPlayerState.PLAYING
        if playback == "paused":
            return MediaPlayerState.PAUSED
        return super().state

    @property
    def media_content_type(self) -> MediaType | None:
        """Music while a playable input is selected."""
        return MediaType.MUSIC if self.receiver.playback else None

    @property
    def media_title(self) -> str | None:
        """The front-panel text on playable inputs (station, track, ...)."""
        return self.receiver.display if self.receiver.playback else None

    @property
    def sound_mode(self) -> str | None:
        """Current listening mode."""
        return self.receiver.sound_mode if self.receiver.power else None

    @property
    def sound_mode_list(self) -> list[str]:
        """Listening modes selectable for the current input signal."""
        return self.receiver.sound_mode_list

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        """Select a listening mode by name."""
        await self._command(self.receiver.select_sound_mode(sound_mode))

    async def async_media_play(self) -> None:
        """Play (network, USB, Bluetooth)."""
        await self._command(self.receiver.media_control("play"))

    async def async_media_pause(self) -> None:
        """Pause (network, USB, Bluetooth)."""
        await self._command(self.receiver.media_control("pause"))

    async def async_media_stop(self) -> None:
        """Stop (network, USB, Bluetooth)."""
        await self._command(self.receiver.media_control("stop"))

    async def async_media_next_track(self) -> None:
        """Next track, or next preset on the tuner."""
        await self._command(self.receiver.media_control("next"))

    async def async_media_previous_track(self) -> None:
        """Previous track, or previous preset on the tuner."""
        await self._command(self.receiver.media_control("previous"))
