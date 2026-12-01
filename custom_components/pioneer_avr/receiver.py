"""Adapter between the aiopioneer library and this integration's entities.

aiopioneer (https://github.com/crowbarz/aiopioneer) does the protocol work:
the TCP session, reconnects, command pacing, retries while the receiver is
busy, and decoding. This module adds what the entities need on top of it:

* the connect sequence (connect, discover zones and inputs, first refresh)
  and a light ``probe()`` for the config flow;
* ``PioneerZone``: power, volume, mute and input of one zone as plain typed
  properties instead of per-zone dicts, with user-hidden inputs left out.
  ``PioneerReceiver`` is the main zone and adds everything else; zone 2,
  if present and chosen in the options, is ``PioneerReceiver.zone2``;
* any number of update listeners (aiopioneer allows one callback per zone);
* commands refused up front while a zone is in standby, with a clear error,
  instead of being sent and rejected by the receiver;
* listening modes with friendly names, limited to the ones chosen in the
  options;
* further main-zone settings (MCACC memory, speakers, dimmer, sleep timer,
  dynamic range, dialog enhancement, tone; see ``features.py``) and tuner
  presets. They are read with a few targeted queries after connecting and
  after each power-on rather than by enabling whole aiopioneer function
  groups; a setting the receiver answers with "unknown command" is reported
  as unsupported;
* media controls (play, pause, next, ...) for network, USB and Bluetooth
  inputs and the tuner, and the front-panel text (``display.py``);
* the remote-control keys of the receiver's on-screen menus (cursor, OK,
  home menu, settings menus; ``features.REMOTE_KEYS``);
* the **volume ceiling**, per zone. Every volume write goes through
  ``PioneerZone.set_volume_raw``, which refuses values above the ceiling.
  Volume up/down are computed here as absolute values (the receiver's own
  ``VU``/``ZU`` commands are never used, so repeated presses cannot
  overshoot). The ceilings are also passed to aiopioneer as its
  ``max_volume`` parameters, which reject anything above them a second time.

No Home Assistant imports, so this can be tested and used on its own.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import math
from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import Any

from aiopioneer import PioneerAVR
from aiopioneer.const import MEDIA_CONTROL_COMMANDS, Zone
from aiopioneer.exceptions import AVRCommandResponseError, AVRError
from aiopioneer.params import (
    PARAM_DEFAULTS,
    PARAM_ENABLED_FUNCTIONS,
    PARAM_ENABLED_LISTENING_MODES,
    PARAM_MAX_VOLUME,
    PARAM_MAX_VOLUME_ZONEX,
    PARAM_VOLUME_STEP_ONLY,
)

from . import volume
from .const import (
    CANDIDATE_PORTS,
    DEFAULT_MAX_VOLUME_DB,
    LISTENING_MODE_NAMES,
    LISTENING_MODES,
)
from .display import DisplayText
from .features import (
    MEDIA_ACTIONS,
    REMOTE_KEYS,
    SETTINGS,
    TUNER_SOURCE_ID,
    UNSUPPORTED_RESPONSES,
    is_tuner_preset,
    remote_key,
)
from .volume import DEFAULT_STEP_DB, VolumeScale

_LOGGER = logging.getLogger(__name__)

#: Only the "basic" function group: power, volume, mute, input, listening
#: mode and device information. Keeps start-up fast and the connection quiet,
#: and avoids decoding errors some models raise for advanced DSP settings
#: (e.g. aiopioneer issue #95 on the VSX-1021, a sibling of the VSX-921).
ENABLED_FUNCTIONS = ["basic"]

#: Models without absolute volume (aiopioneer's ``volume_step_only``, e.g.
#: VSX-S510) reach a volume by repeated "volume up" commands, and the last one
#: may overshoot the target by up to one step minus one raw unit. Raising
#: targets stop this many raw units below the ceiling, so even a 1 dB step
#: (2 raw units) cannot end above it.
STEP_ONLY_MARGIN = 1

#: How long ``shutdown()`` lets a running refresh finish before disconnecting
#: (disconnecting mid-refresh makes aiopioneer log a harmless KeyError).
SHUTDOWN_GRACE = 5.0

#: Seconds to wait after power-on before reading the settings; receivers
#: answer "not available now" (E02) for a moment while they start up.
POWER_ON_SETTLE = 3.0

#: aiopioneer command reading the front display.
QUERY_DISPLAY = "query_display_information"

Listener = Callable[[], None]

#: aiopioneer's parameter defaults as shipped. aiopioneer 0.11 merges a
#: model's own defaults into the shared ``PARAM_DEFAULTS`` dict, so they would
#: leak into every receiver connected later in the same process (a VSX-921
#: would become "step only" after a VSX-S510 had connected). ``_new_avr``
#: keeps each receiver's model defaults to itself and restores the shared dict.
_SHIPPED_PARAM_DEFAULTS = copy.deepcopy(PARAM_DEFAULTS)


def _new_avr(host: str, port: int, params: dict[str, Any]) -> PioneerAVR:
    """Create a ``PioneerAVR`` whose model defaults stay its own."""
    avr = PioneerAVR(host, port, params=params)
    avr_params = avr.params
    apply_model_defaults = avr_params.set_default_params_model

    def set_default_params_model(model: str) -> None:
        try:
            apply_model_defaults(model)  # merges into the shared dict ...
        finally:  # ... so keep a copy for this receiver and restore that dict
            avr_params._default_params = copy.deepcopy(avr_params._default_params)
            PARAM_DEFAULTS.clear()
            PARAM_DEFAULTS.update(copy.deepcopy(_SHIPPED_PARAM_DEFAULTS))

    avr_params.set_default_params_model = set_default_params_model
    return avr


class CannotConnect(Exception):
    """The receiver cannot be reached or does not speak the Pioneer protocol."""


class ReceiverCommandError(Exception):
    """The receiver could not carry out a command."""


class ReceiverOffError(ReceiverCommandError):
    """The command needs the zone switched on."""


class InvalidVolumeError(ReceiverCommandError):
    """A volume that is not a number (NaN, infinity) was requested."""


class VolumeAboveCeilingError(ReceiverCommandError):
    """A volume above the configured ceiling was requested."""


class NotSupportedError(ReceiverCommandError):
    """The receiver model lacks the requested setting."""


class UnknownRemoteKeyError(ReceiverCommandError):
    """A remote key that is not in ``features.REMOTE_KEYS``."""

    def __init__(self, key: str) -> None:
        """Remember the key for the error message."""
        super().__init__(f"Unknown remote key {key!r}; known keys: {', '.join(REMOTE_KEYS)}")
        self.key = key


class MediaControlUnavailableError(ReceiverCommandError):
    """The current input cannot be controlled this way (e.g. pause on HDMI)."""


@dataclass(frozen=True, slots=True)
class ReceiverInfo:
    """Identity of a receiver, as found by ``probe()``."""

    host: str
    port: int
    model: str | None
    mac: str | None
    firmware: str | None


async def probe(host: str, port: int | None = None) -> ReceiverInfo:
    """Find the control port of a receiver and read its identity.

    Tries ``port``, or else each of ``CANDIDATE_PORTS``. Raises
    ``CannotConnect`` if none answers like a Pioneer receiver.
    """
    if not host:
        raise CannotConnect("No host given")
    errors = []
    for candidate in [port] if port else CANDIDATE_PORTS:
        avr = _new_avr(host, candidate, {PARAM_ENABLED_FUNCTIONS: ENABLED_FUNCTIONS})
        try:
            await avr.connect(reconnect=False)
            await avr.query_device_info()
            amp = avr.properties.amp
            return ReceiverInfo(
                host=host,
                port=candidate,
                model=amp.get("model"),
                mac=amp.get("mac_addr"),
                firmware=amp.get("software_version"),
            )
        except (AVRError, OSError) as err:
            _LOGGER.debug("No Pioneer receiver on %s:%s: %r", host, candidate, err)
            errors.append(f"port {candidate}: {err}")
        finally:
            await avr.shutdown()
    raise CannotConnect(f"{host}: " + "; ".join(errors))


class PioneerZone:
    """Power, volume (with a hard ceiling), mute and input of one zone."""

    def __init__(
        self,
        avr: PioneerAVR,
        zone: Zone,
        scale: VolumeScale,
        *,
        max_volume_db: float,
        hidden_sources: Collection[str] = (),
        volume_step_db: float = DEFAULT_STEP_DB,
    ) -> None:
        """Control ``zone`` of the receiver behind ``avr``."""
        self._avr = avr
        self.zone = zone
        self.scale = scale
        self._ceiling = scale.db_to_raw(max_volume_db)
        self._hidden_sources = {int(source_id) for source_id in hidden_sources}
        self._step = scale.step_raw(volume_step_db)

    def configure(
        self,
        *,
        max_volume_db: float,
        hidden_sources: Collection[str] = (),
        volume_step_db: float = DEFAULT_STEP_DB,
    ) -> None:
        """Apply a new ceiling, hidden inputs and volume step."""
        self._ceiling = self.scale.db_to_raw(max_volume_db)
        self._hidden_sources = {int(source_id) for source_id in hidden_sources}
        self._step = self.scale.step_raw(volume_step_db)
        self.apply_ceiling()

    def apply_ceiling(self) -> None:
        """Hand the ceiling to aiopioneer, its second guard."""
        param = PARAM_MAX_VOLUME if self.zone is Zone.Z1 else PARAM_MAX_VOLUME_ZONEX
        self._avr.params.set_user_param(param, self._ceiling)
        # aiopioneer copies the parameter into this property at zone discovery.
        if self.zone in self._avr.properties.zones:
            self._avr.properties.max_volume[self.zone] = self._ceiling

    # -- state -------------------------------------------------------------

    @property
    def available(self) -> bool:
        """True while connected and the power state is known."""
        return self._avr.available and self.power is not None

    @property
    def power(self) -> bool | None:
        """True if the zone is on, False in standby, None if unknown."""
        return self._avr.properties.power.get(self.zone)

    @property
    def volume_raw(self) -> int | None:
        """Volume in raw steps (see ``volume.py``), or None if unknown."""
        return self._avr.properties.volume.get(self.zone)

    @property
    def volume_db(self) -> float | None:
        """Volume in dB, or None if unknown."""
        raw = self.volume_raw
        return None if raw is None else self.scale.raw_to_db(raw)

    @property
    def ceiling_raw(self) -> int:
        """Highest raw volume this integration will ever send to the zone."""
        return self._ceiling

    @property
    def ceiling_db(self) -> float:
        """The ceiling in dB."""
        return self.scale.raw_to_db(self._ceiling)

    @property
    def step_only(self) -> bool:
        """True if this model only accepts relative volume steps."""
        return bool(self._avr.params.get_param(PARAM_VOLUME_STEP_ONLY))

    @property
    def muted(self) -> bool | None:
        """True if muted, None if unknown."""
        return self._avr.properties.mute.get(self.zone)

    @property
    def all_sources(self) -> dict[str, str]:
        """Every input of the zone: two-digit id -> name."""
        sources = self._avr.properties.get_source_dict(self.zone)
        return {f"{source_id:02d}": name for source_id, name in sources.items()}

    @property
    def source(self) -> str | None:
        """Name of the current input (even if hidden), None if unknown."""
        properties = self._avr.properties
        source_id = properties.source_id.get(self.zone)
        return None if source_id is None else properties.get_source_name(source_id)

    @property
    def source_list(self) -> list[str]:
        """Names of the inputs to offer, in receiver order, minus hidden ones."""
        sources = self._avr.properties.get_source_dict(self.zone)
        return [
            name for source_id, name in sources.items() if source_id not in self._hidden_sources
        ]

    # -- commands ----------------------------------------------------------

    async def turn_on(self) -> None:
        """Switch the zone on (needs network standby on the receiver)."""
        await self._run(self._avr.power_on(self.zone))

    async def turn_off(self) -> None:
        """Switch the zone to standby."""
        await self._run(self._avr.power_off(self.zone))

    async def set_volume_raw(self, raw: int) -> None:
        """Set the volume in raw steps. The single gate for volume writes."""
        self._require_on()
        if raw < volume.RAW_MIN:
            raise InvalidVolumeError(f"Raw volume {raw} is below the minimum {volume.RAW_MIN}")
        if raw > self._ceiling:
            raise VolumeAboveCeilingError(
                f"{self.scale.raw_to_db(raw):+.1f} dB is above the volume ceiling "
                f"of {self.ceiling_db:+.1f} dB"
            )
        if self.step_only and raw > (self.volume_raw or 0):
            raw = min(raw, max(volume.RAW_MIN, self._ceiling - STEP_ONLY_MARGIN))
        await self._run(self._avr.set_volume_level(raw, self.zone))

    async def set_volume_db(self, db: float) -> None:
        """Set the volume in dB (at most the ceiling)."""
        if not math.isfinite(db):
            raise InvalidVolumeError(f"{db} is not a volume")
        await self.set_volume_raw(self.scale.db_to_raw(db))

    async def set_volume_level(self, level: float) -> None:
        """Set the volume from a 0.0..1.0 slider level (1.0 = the ceiling)."""
        if not math.isfinite(level):
            raise InvalidVolumeError(f"{level} is not a volume level")
        await self.set_volume_raw(volume.level_to_raw(level, self._ceiling))

    async def volume_up(self) -> None:
        """Raise the volume by one step, stopping at the ceiling."""
        target = volume.step_up(self._current_volume(), self._ceiling, self._step)
        if target is not None:
            await self.set_volume_raw(target)

    async def volume_down(self) -> None:
        """Lower the volume by one step (to the ceiling if above it)."""
        await self.set_volume_raw(
            volume.step_down(self._current_volume(), self._ceiling, self._step)
        )

    async def set_mute(self, mute: bool) -> None:
        """Mute or unmute the zone."""
        self._require_on()
        method = self._avr.mute_on if mute else self._avr.mute_off
        await self._run(method(self.zone))

    async def select_source(self, source: str) -> None:
        """Select an input by name; hidden inputs can still be selected."""
        self._require_on()
        if source not in self.all_sources.values():
            raise ReceiverCommandError(f"Unknown input {source!r}")
        await self._run(self._avr.select_source(source, self.zone))

    def _require_on(self) -> None:
        if self.power is not True:
            name = "The receiver" if self.zone is Zone.Z1 else self.zone.full_name
            raise ReceiverOffError(f"{name} is in standby")

    def _current_volume(self) -> int:
        self._require_on()
        if (raw := self.volume_raw) is None:
            raise ReceiverCommandError("The current volume is not known")
        return raw

    def diagnostics(self) -> dict[str, Any]:
        """Describe this zone for a diagnostics download."""
        return {
            "ceiling_raw": self._ceiling,
            "step_raw": self._step,
            "hidden_sources": sorted(self._hidden_sources),
            "sources": self._avr.properties.get_source_dict(self.zone),
        }

    @staticmethod
    async def _run(command: Any) -> None:
        """Await an aiopioneer command, turning its errors into ours."""
        try:
            await command
        except AVRError as err:
            raise ReceiverCommandError(str(err)) from err


class PioneerReceiver(PioneerZone):
    """One receiver: its main zone, settings, media controls and zone 2."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        max_volume_db: float,
        hidden_sources: Collection[str] = (),
        volume_step_db: float = DEFAULT_STEP_DB,
        listening_modes: Collection[int] = tuple(LISTENING_MODES),
        zone2: bool = False,
        zone2_max_volume_db: float = DEFAULT_MAX_VOLUME_DB,
    ) -> None:
        """Prepare the connection; call ``connect()`` to open it.

        ``zone2``: also control zone 2 (``self.zone2``), if the receiver
        has one.
        """
        self.host = host
        self.port = port
        self._listeners: list[Listener] = []
        self._unsupported: set[str] = set()  # setting keys answered with E03/E04
        self._was_on = False
        self._settings_task: asyncio.Task[None] | None = None
        self._listening_modes = list(listening_modes)
        self._zone2_wanted = zone2
        self._zone2_settings = {
            "max_volume_db": zone2_max_volume_db,
            "volume_step_db": volume_step_db,
        }
        self.zone2: PioneerZone | None = None
        self._display = DisplayText()
        self._paused = False
        self._last_source_id: int | None = None
        avr = _new_avr(
            host,
            port,
            {
                PARAM_ENABLED_FUNCTIONS: ENABLED_FUNCTIONS,
                PARAM_ENABLED_LISTENING_MODES: self._listening_modes,
                # Second guards, see module doc.
                PARAM_MAX_VOLUME: volume.MAIN.db_to_raw(max_volume_db),
                PARAM_MAX_VOLUME_ZONEX: volume.ZONE.db_to_raw(zone2_max_volume_db),
            },
        )
        super().__init__(
            avr,
            Zone.Z1,
            volume.MAIN,
            max_volume_db=max_volume_db,
            hidden_sources=hidden_sources,
            volume_step_db=volume_step_db,
        )

    # -- lifecycle ----------------------------------------------------------

    async def connect(self) -> None:
        """Connect, discover zones and inputs and read the current state.

        Afterwards aiopioneer keeps the connection open and reconnects on its
        own. Raises ``CannotConnect`` on failure.
        """
        avr = self._avr
        try:
            await avr.connect()
            await avr.query_zones()
            if Zone.Z1 not in avr.properties.zones:
                raise CannotConnect(f"{self.host}: main zone not found")
            await avr.build_source_dict()
            await avr.refresh()
        except (AVRError, OSError) as err:
            await avr.shutdown()
            raise CannotConnect(f"{self.host}:{self.port}: {err}") from err
        except CannotConnect:
            await avr.shutdown()
            raise
        if self._zone2_wanted and self.has_zone2:
            self.zone2 = PioneerZone(avr, Zone.Z2, volume.ZONE, **self._zone2_settings)
            self.zone2.apply_ceiling()
        if self.power:
            await self._query_settings()
        self._was_on = self.power is True
        self._last_source_id = avr.properties.source_id.get(Zone.Z1)
        self._display.feed(self._display_frame())
        # Zone callbacks can only be registered once the zones are known.
        avr.set_zone_callback(Zone.Z1, self._on_update)
        avr.set_zone_callback(Zone.ALL, self._on_update)  # listening mode, display
        if self.zone2:
            avr.set_zone_callback(Zone.Z2, self._on_update)

    async def shutdown(self) -> None:
        """Disconnect for good, after letting a running refresh finish."""
        self._avr.clear_zone_callbacks()
        if self._settings_task:
            self._settings_task.cancel()
        if self._avr.available:
            try:
                async with asyncio.timeout(SHUTDOWN_GRACE):
                    await self._avr.properties.command_queue.wait()
            except TimeoutError:
                _LOGGER.debug("Disconnecting %s with commands still queued", self.host)
        await self._avr.shutdown()

    def add_listener(self, listener: Listener) -> Callable[[], None]:
        """Call ``listener()`` on every state change; returns a remover."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    def _on_update(self) -> None:
        """Pass on an aiopioneer update; re-read the settings after a power-on."""
        is_on = self.power is True
        if is_on and not self._was_on and not self._settings_task:
            self._settings_task = asyncio.get_running_loop().create_task(
                self._query_settings_after_power_on(), name="pioneer_avr settings"
            )
        self._was_on = is_on
        source_id = self._avr.properties.source_id.get(Zone.Z1)
        if source_id != self._last_source_id:
            self._last_source_id = source_id
            self._paused = False  # a new input starts out playing
            self._display.clear()  # its text has nothing to do with the last one
        self._display.feed(self._display_frame())
        self._notify()

    async def _query_settings_after_power_on(self) -> None:
        try:
            await asyncio.sleep(POWER_ON_SETTLE)
            await self._query_settings()
            self._notify()
        finally:
            self._settings_task = None

    async def _query_settings(self) -> None:
        """Read the settings that can be queried and the display; note unsupported ones."""
        for setting in SETTINGS.values():
            if setting.query_command is None or not self._avr.available:
                continue
            try:
                await self._avr.send_command(setting.query_command, retry_on_fail=True)
            except AVRCommandResponseError as err:
                if err.response in UNSUPPORTED_RESPONSES:
                    _LOGGER.debug("%s does not support %s", self.host, setting.key)
                    self._unsupported.add(setting.key)
                else:
                    _LOGGER.debug("Could not read %s: %s", setting.key, err)
            except AVRError as err:
                _LOGGER.debug("Could not read %s: %s", setting.key, err)
            else:
                self._unsupported.discard(setting.key)
        if self._avr.available:
            try:
                await self._avr.send_command(QUERY_DISPLAY, retry_on_fail=True)
            except AVRError as err:
                _LOGGER.debug("Could not read the display: %s", err)
            self._display.feed(self._display_frame())

    def update_options(
        self,
        *,
        max_volume_db: float,
        hidden_sources: Collection[str] = (),
        volume_step_db: float = DEFAULT_STEP_DB,
        listening_modes: Collection[int] = tuple(LISTENING_MODES),
        zone2_max_volume_db: float = DEFAULT_MAX_VOLUME_DB,
    ) -> None:
        """Apply new options without reconnecting (zone 2 on/off needs a reload)."""
        self.configure(
            max_volume_db=max_volume_db,
            hidden_sources=hidden_sources,
            volume_step_db=volume_step_db,
        )
        self._zone2_settings = {
            "max_volume_db": zone2_max_volume_db,
            "volume_step_db": volume_step_db,
        }
        if self.zone2:
            self.zone2.configure(**self._zone2_settings)
        else:  # keep aiopioneer's guard in step even while zone 2 is unused
            self._avr.params.set_user_param(
                PARAM_MAX_VOLUME_ZONEX, volume.ZONE.db_to_raw(zone2_max_volume_db)
            )
        self._listening_modes = list(listening_modes)
        self._avr.params.set_user_param(PARAM_ENABLED_LISTENING_MODES, self._listening_modes)
        self._avr.properties.update_listening_modes()
        self._notify()

    # -- state -------------------------------------------------------------

    @property
    def has_zone2(self) -> bool:
        """True if the receiver reported a zone 2 (controlled or not)."""
        return Zone.Z2 in self._avr.properties.zones

    @property
    def zone2_enabled(self) -> bool:
        """True if zone 2 was chosen in the options (whether present or not)."""
        return self._zone2_wanted

    @property
    def sound_mode(self) -> str | None:
        """Name of the current listening mode, None if unknown."""
        properties = self._avr.properties
        mode_id = properties.listening_mode_id
        return LISTENING_MODE_NAMES.get(mode_id, properties.listening_mode)

    @property
    def sound_mode_list(self) -> list[str]:
        """Chosen listening modes that are selectable for the current input signal."""
        available = self._avr.properties.available_listening_modes
        return [self._mode_name(mode) for mode in self._listening_modes if mode in available]

    @property
    def all_listening_modes(self) -> dict[int, str]:
        """Every listening mode aiopioneer knows for this model: id -> name."""
        modes = self._avr.properties.listening_modes_all
        return {mode: self._mode_name(mode) for mode in sorted(modes)}

    def _mode_name(self, mode_id: int) -> str:
        if name := LISTENING_MODE_NAMES.get(mode_id):
            return name
        details = self._avr.properties.listening_modes_all.get(mode_id)
        return details[0] if details else str(mode_id)

    @property
    def model(self) -> str | None:
        """Model name, e.g. ``VSX-921``, if the receiver reports it."""
        return self._avr.properties.amp.get("model")

    @property
    def mac(self) -> str | None:
        """MAC address, if the receiver reports it."""
        return self._avr.properties.amp.get("mac_addr")

    @property
    def firmware(self) -> str | None:
        """Firmware version, if the receiver reports it."""
        return self._avr.properties.amp.get("software_version")

    def setting(self, key: str) -> Any:
        """Return a setting from ``features.SETTINGS``; None if unknown."""
        setting = SETTINGS[key]
        values = getattr(self._avr.properties, setting.container)
        if setting.per_zone:
            values = values.get(Zone.Z1) or {}
        return values.get(setting.name)

    def supports(self, key: str) -> bool:
        """Tell whether the setting exists (False after an "unknown command" answer)."""
        return key not in self._unsupported

    @property
    def tuner_active(self) -> bool:
        """True if the main zone is on and listening to the tuner."""
        return bool(self.power) and self._avr.properties.source_id.get(Zone.Z1) == TUNER_SOURCE_ID

    @property
    def tuner_preset(self) -> str | None:
        """Current tuner preset (e.g. ``A1``); None if not on the tuner or tuned freely."""
        tuner = self._avr.properties.tuner
        tuner_class, number = tuner.get("class"), tuner.get("preset")
        if not self.tuner_active or not tuner_class or not number:
            return None
        return f"{tuner_class}{number}"

    @property
    def display(self) -> str | None:
        """Front-panel text (scrolling text in full); None in standby."""
        return self._display.text if self.power else None

    def _display_frame(self) -> str | None:
        return self._avr.properties.amp.get("display") if self.power else None

    @property
    def media_controls(self) -> list[str]:
        """Media controls (``features.MEDIA_ACTIONS``) the current input accepts."""
        if not self.power:
            return []
        supported = self._avr.properties.get_supported_media_controls(Zone.Z1) or []
        return [action for action in MEDIA_ACTIONS if action in supported]

    @property
    def playback(self) -> str | None:
        """``playing`` or ``paused`` on a playable input (network, USB, tuner, ...).

        The receiver does not report this; it is assumed from the last command
        sent from here. None in standby and on other inputs (e.g. HDMI).
        """
        if not self.power or self._avr.properties.media_control_mode.get(Zone.Z1) is None:
            return None
        return "paused" if self._paused else "playing"

    def diagnostics(self) -> dict[str, Any]:
        """Snapshot of the library state for a diagnostics download."""
        properties = self._avr.properties
        return {
            "available": self.available,
            "main_zone": super().diagnostics(),
            "zone2": self.zone2.diagnostics() if self.zone2 else None,
            "zone2_enabled": self._zone2_wanted,
            "zones": sorted(properties.zones),
            "power": properties.power,
            "volume": properties.volume,
            "max_volume": properties.max_volume,
            "mute": properties.mute,
            "source_id": properties.source_id,
            "listening_mode": [properties.listening_mode, properties.listening_mode_id],
            "listening_modes_offered": self._listening_modes,
            "available_listening_modes": properties.available_listening_modes,
            "media_control_mode": properties.media_control_mode,
            "display": {"text": self._display.text, "recent": list(self._display.recent)},
            "amp": properties.amp,
            "dsp": properties.dsp,
            "tone": properties.tone,
            "tuner": properties.tuner,
            "unsupported_settings": sorted(self._unsupported),
            "params": self._avr.params.params_all,
        }

    # -- commands ----------------------------------------------------------

    async def select_sound_mode(self, sound_mode: str) -> None:
        """Select a listening mode by name (one of ``sound_mode_list``)."""
        self._require_on()
        available = self._avr.properties.available_listening_modes
        mode_id = next(
            (
                mode
                for mode in self._listening_modes
                if mode in available and self._mode_name(mode) == sound_mode
            ),
            None,
        )
        if mode_id is None:
            raise ReceiverCommandError(f"Listening mode {sound_mode!r} is not available now")
        # aiopioneer selects by its own name for the mode (e.g. "EXTENDED STEREO").
        await self._run(self._avr.select_listening_mode(available[mode_id]))

    async def set_setting(self, key: str, value: Any) -> None:
        """Change a setting from ``features.SETTINGS`` to one of its values."""
        self._require_on()
        setting = SETTINGS[key]
        if value not in setting.values:
            raise ReceiverCommandError(f"{value!r} is not a valid {key} value")
        try:
            await self._avr.send_command(setting.set_command, value)
        except AVRCommandResponseError as err:
            if err.response in UNSUPPORTED_RESPONSES:
                self._unsupported.add(key)
                self._notify()
                raise NotSupportedError(f"This receiver does not support {key}") from err
            raise ReceiverCommandError(str(err)) from err
        except AVRError as err:
            raise ReceiverCommandError(str(err)) from err

    async def select_tuner_preset(self, preset: str) -> None:
        """Tune to a preset (e.g. ``A1``), switching to the tuner input first."""
        self._require_on()
        if not is_tuner_preset(preset):
            raise ReceiverCommandError(f"Unknown tuner preset {preset!r}")
        if not self.tuner_active:
            await self._run(self._avr.select_source(TUNER_SOURCE_ID, Zone.Z1))
        await self._run(self._avr.select_tuner_preset(preset[0], int(preset[1])))

    async def media_control(self, action: str) -> None:
        """Play, pause, stop, next or previous on the current input."""
        self._require_on()
        if action not in self.media_controls:
            raise MediaControlUnavailableError(f"{action} is not available for {self.source}")
        mode = self._avr.properties.media_control_mode[Zone.Z1]
        # Sent without waiting for a reply: what (if anything) the receiver
        # answers differs by input and model, and waiting would end in a
        # timeout error although the command worked.
        command = MEDIA_CONTROL_COMMANDS[mode][action]
        await self._run(self._avr.send_command(command, wait_for_response=False))
        if action in ("pause", "stop"):
            self._paused = True
        elif action in ("play", "next", "previous"):
            self._paused = False
        self._notify()

    async def send_key(self, key: str) -> None:
        """Press a key of the receiver's remote (``features.REMOTE_KEYS`` or an alias)."""
        if (name := remote_key(key)) is None:
            raise UnknownRemoteKeyError(key)
        self._require_on()
        await self._run(self._avr.send_command(REMOTE_KEYS[name], wait_for_response=False))
