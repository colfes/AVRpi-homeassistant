"""Adapter between the aiopioneer library and this integration's entities.

aiopioneer (https://github.com/crowbarz/aiopioneer) does the protocol work:
the TCP session, reconnects, command pacing, retries while the receiver is
busy, and decoding. This module adds what the entities need on top of it:

* the connect sequence (connect, discover zones and inputs, first refresh)
  and a light ``probe()`` for the config flow;
* the main zone as plain typed properties instead of per-zone dicts, with
  friendly listening-mode names and user-hidden inputs left out;
* any number of update listeners (aiopioneer allows one callback per zone);
* commands refused up front while the receiver is in standby, with a clear
  error, instead of being sent and rejected by the receiver;
* further main-zone settings (MCACC memory, speakers, dimmer, sleep timer,
  dynamic range, tone; see ``features.py``) and tuner presets. They are
  read with a few targeted queries after connecting and after each power-on
  rather than by enabling whole aiopioneer function groups; a setting the
  receiver answers with "unknown command" is reported as unsupported;
* the **volume ceiling**. Every volume write goes through
  ``set_volume_raw``, which refuses values above the ceiling. Volume up/down
  are computed here as absolute values (the receiver's own ``VU`` command
  is never used, so repeated presses cannot overshoot). The ceiling is also
  passed to aiopioneer as its ``max_volume`` parameter, which rejects
  anything above it a second time.

No Home Assistant imports, so this can be tested and used on its own.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import Any

from aiopioneer import PioneerAVR
from aiopioneer.const import Zone
from aiopioneer.exceptions import AVRCommandResponseError, AVRError
from aiopioneer.params import (
    PARAM_ENABLED_FUNCTIONS,
    PARAM_ENABLED_LISTENING_MODES,
    PARAM_MAX_VOLUME,
    PARAM_VOLUME_STEP_ONLY,
)

from . import volume
from .const import CANDIDATE_PORTS, LISTENING_MODES
from .features import (
    SETTINGS,
    TUNER_SOURCE_ID,
    UNSUPPORTED_RESPONSES,
    is_tuner_preset,
)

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

Listener = Callable[[], None]


class CannotConnect(Exception):
    """The receiver cannot be reached or does not speak the Pioneer protocol."""


class ReceiverCommandError(Exception):
    """The receiver could not carry out a command."""


class ReceiverOffError(ReceiverCommandError):
    """The command needs the main zone switched on."""


class InvalidVolumeError(ReceiverCommandError):
    """A volume that is not a number (NaN, infinity) was requested."""


class VolumeAboveCeilingError(ReceiverCommandError):
    """A volume above the configured ceiling was requested."""


class NotSupportedError(ReceiverCommandError):
    """The receiver model lacks the requested setting."""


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
        avr = PioneerAVR(host, candidate, params={PARAM_ENABLED_FUNCTIONS: ENABLED_FUNCTIONS})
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


class PioneerReceiver:
    """Main zone of one receiver, with a hard volume ceiling."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        max_volume_db: float,
        hidden_sources: Collection[str] = (),
    ) -> None:
        """Prepare the connection; call ``connect()`` to open it."""
        self.host = host
        self.port = port
        self._ceiling = volume.db_to_raw(max_volume_db)
        self._hidden_sources = {int(source_id) for source_id in hidden_sources}
        self._listeners: list[Listener] = []
        self._unsupported: set[str] = set()  # setting keys answered with E03/E04
        self._was_on = False
        self._settings_task: asyncio.Task[None] | None = None
        self._avr = PioneerAVR(
            host,
            port,
            params={
                PARAM_ENABLED_FUNCTIONS: ENABLED_FUNCTIONS,
                PARAM_ENABLED_LISTENING_MODES: list(LISTENING_MODES),
                PARAM_MAX_VOLUME: self._ceiling,  # second guard, see module doc
            },
        )

    # -- lifecycle ----------------------------------------------------------

    async def connect(self) -> None:
        """Connect, discover inputs and read the current state.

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
        if self.power:
            await self._query_settings()
        self._was_on = self.power is True
        # Zone callbacks can only be registered once the zones are known.
        avr.set_zone_callback(Zone.Z1, self._on_update)
        avr.set_zone_callback(Zone.ALL, self._on_update)  # e.g. listening mode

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
        self._notify()

    async def _query_settings_after_power_on(self) -> None:
        try:
            await asyncio.sleep(POWER_ON_SETTLE)
            await self._query_settings()
            self._notify()
        finally:
            self._settings_task = None

    async def _query_settings(self) -> None:
        """Read the settings that can be queried; note unsupported ones."""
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

    def update_options(self, *, max_volume_db: float, hidden_sources: Collection[str]) -> None:
        """Apply new options without reconnecting."""
        self._ceiling = volume.db_to_raw(max_volume_db)
        self._avr.params.set_user_param(PARAM_MAX_VOLUME, self._ceiling)
        # aiopioneer copies the parameter into this property at zone discovery.
        self._avr.properties.max_volume[Zone.Z1] = self._ceiling
        self._hidden_sources = {int(source_id) for source_id in hidden_sources}
        self._notify()

    # -- state -------------------------------------------------------------

    @property
    def available(self) -> bool:
        """True while connected and the power state is known."""
        return self._avr.available and self.power is not None

    @property
    def power(self) -> bool | None:
        """True if the main zone is on, False in standby, None if unknown."""
        return self._avr.properties.power.get(Zone.Z1)

    @property
    def volume_raw(self) -> int | None:
        """Main-zone volume in raw steps (0..185), or None if unknown."""
        return self._avr.properties.volume.get(Zone.Z1)

    @property
    def volume_db(self) -> float | None:
        """Main-zone volume in dB, or None if unknown."""
        raw = self.volume_raw
        return None if raw is None else volume.raw_to_db(raw)

    @property
    def ceiling_raw(self) -> int:
        """Highest raw volume this integration will ever send."""
        return self._ceiling

    @property
    def ceiling_db(self) -> float:
        """The ceiling in dB."""
        return volume.raw_to_db(self._ceiling)

    @property
    def step_only(self) -> bool:
        """True if this model only accepts relative volume steps."""
        return bool(self._avr.params.get_param(PARAM_VOLUME_STEP_ONLY))

    @property
    def muted(self) -> bool | None:
        """True if muted, None if unknown."""
        return self._avr.properties.mute.get(Zone.Z1)

    @property
    def all_sources(self) -> dict[str, str]:
        """Every input the receiver reported: two-digit id -> name."""
        sources = self._avr.properties.get_source_dict(Zone.Z1)
        return {f"{source_id:02d}": name for source_id, name in sources.items()}

    @property
    def source(self) -> str | None:
        """Name of the current input (even if hidden), None if unknown."""
        properties = self._avr.properties
        source_id = properties.source_id.get(Zone.Z1)
        return None if source_id is None else properties.get_source_name(source_id)

    @property
    def source_list(self) -> list[str]:
        """Names of the inputs to offer, in receiver order, minus hidden ones."""
        sources = self._avr.properties.get_source_dict(Zone.Z1)
        return [
            name for source_id, name in sources.items() if source_id not in self._hidden_sources
        ]

    @property
    def sound_mode(self) -> str | None:
        """Name of the current listening mode, None if unknown."""
        properties = self._avr.properties
        return LISTENING_MODES.get(properties.listening_mode_id, properties.listening_mode)

    @property
    def sound_mode_list(self) -> list[str]:
        """Listening modes selectable for the current input signal."""
        available = self._avr.properties.available_listening_modes
        return [name for mode_id, name in LISTENING_MODES.items() if mode_id in available]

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

    def diagnostics(self) -> dict[str, Any]:
        """Snapshot of the library state for a diagnostics download."""
        properties = self._avr.properties
        return {
            "available": self.available,
            "ceiling_raw": self._ceiling,
            "hidden_sources": sorted(self._hidden_sources),
            "zones": sorted(properties.zones),
            "power": properties.power,
            "volume": properties.volume,
            "max_volume": properties.max_volume,
            "mute": properties.mute,
            "source_id": properties.source_id,
            "sources": properties.get_source_dict(),
            "listening_mode": [properties.listening_mode, properties.listening_mode_id],
            "available_listening_modes": properties.available_listening_modes,
            "amp": properties.amp,
            "dsp": properties.dsp,
            "tone": properties.tone,
            "tuner": properties.tuner,
            "unsupported_settings": sorted(self._unsupported),
            "params": self._avr.params.params_all,
        }

    # -- commands ----------------------------------------------------------

    async def turn_on(self) -> None:
        """Switch the main zone on (needs network standby on the receiver)."""
        await self._run(self._avr.power_on(Zone.Z1))

    async def turn_off(self) -> None:
        """Switch the main zone to standby."""
        await self._run(self._avr.power_off(Zone.Z1))

    async def set_volume_raw(self, raw: int) -> None:
        """Set the volume in raw steps. The single gate for volume writes."""
        self._require_on()
        if raw < volume.RAW_MIN:
            raise InvalidVolumeError(f"Raw volume {raw} is below the minimum {volume.RAW_MIN}")
        if raw > self._ceiling:
            raise VolumeAboveCeilingError(
                f"{volume.raw_to_db(raw):+.1f} dB is above the volume ceiling "
                f"of {self.ceiling_db:+.1f} dB"
            )
        if self.step_only and raw > (self.volume_raw or 0):
            raw = min(raw, max(volume.RAW_MIN, self._ceiling - STEP_ONLY_MARGIN))
        await self._run(self._avr.set_volume_level(raw, Zone.Z1))

    async def set_volume_db(self, db: float) -> None:
        """Set the volume in dB (at most the ceiling)."""
        if not math.isfinite(db):
            raise InvalidVolumeError(f"{db} is not a volume")
        await self.set_volume_raw(volume.db_to_raw(db))

    async def set_volume_level(self, level: float) -> None:
        """Set the volume from a 0.0..1.0 slider level (1.0 = the ceiling)."""
        if not math.isfinite(level):
            raise InvalidVolumeError(f"{level} is not a volume level")
        await self.set_volume_raw(volume.level_to_raw(level, self._ceiling))

    async def volume_up(self) -> None:
        """Raise the volume by 1 dB, stopping at the ceiling."""
        target = volume.step_up(self._current_volume(), self._ceiling)
        if target is not None:
            await self.set_volume_raw(target)

    async def volume_down(self) -> None:
        """Lower the volume by 1 dB (to the ceiling if above it)."""
        await self.set_volume_raw(volume.step_down(self._current_volume(), self._ceiling))

    async def set_mute(self, mute: bool) -> None:
        """Mute or unmute the main zone."""
        self._require_on()
        method = self._avr.mute_on if mute else self._avr.mute_off
        await self._run(method(Zone.Z1))

    async def select_source(self, source: str) -> None:
        """Select an input by name; hidden inputs can still be selected."""
        self._require_on()
        if source not in self.all_sources.values():
            raise ReceiverCommandError(f"Unknown input {source!r}")
        await self._run(self._avr.select_source(source, Zone.Z1))

    async def select_sound_mode(self, sound_mode: str) -> None:
        """Select a listening mode by name (one of ``sound_mode_list``)."""
        self._require_on()
        if sound_mode not in self.sound_mode_list:
            raise ReceiverCommandError(f"Listening mode {sound_mode!r} is not available now")
        mode_id = next(i for i, name in LISTENING_MODES.items() if name == sound_mode)
        # aiopioneer selects by its own name for the mode (e.g. "EXTENDED STEREO").
        library_name = self._avr.properties.available_listening_modes[mode_id]
        await self._run(self._avr.select_listening_mode(library_name))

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

    def _require_on(self) -> None:
        if self.power is not True:
            raise ReceiverOffError("The receiver is in standby")

    def _current_volume(self) -> int:
        self._require_on()
        if (raw := self.volume_raw) is None:
            raise ReceiverCommandError("The current volume is not known")
        return raw

    @staticmethod
    async def _run(command: Any) -> None:
        """Await an aiopioneer command, turning its errors into ours."""
        try:
            await command
        except AVRError as err:
            raise ReceiverCommandError(str(err)) from err
