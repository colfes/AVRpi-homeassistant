"""Remote entity: the keys of the receiver's remote for its on-screen menus.

One entity instead of a dozen buttons, so the device page stays tidy. Keys
are sent with ``remote.send_command``, e.g. ``command: [home_menu]`` or
``command: down`` with ``num_repeats: 3``. Key names are in
``features.REMOTE_KEYS`` (aliases in ``REMOTE_KEY_ALIASES``). The README has
a dashboard sub-page with a key pad built from them.

On/off switches the main zone, like the media player.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import (
    ATTR_DELAY_SECS,
    ATTR_NUM_REPEATS,
    DEFAULT_DELAY_SECS,
    RemoteEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PioneerConfigEntry
from .const import DOMAIN
from .entity import PioneerEntity
from .features import REMOTE_KEYS, is_remote_key
from .receiver import UnknownRemoteKeyError

PARALLEL_UPDATES = 0  # commands are queued and paced by aiopioneer

#: Most presses one service call may send (e.g. ``num_repeats``).
MAX_PRESSES = 50


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PioneerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the remote."""
    async_add_entities([PioneerRemote(entry)])


class PioneerRemote(PioneerEntity, RemoteEntity):
    """Keys for the receiver's menus; on/off is the main zone's power."""

    _attr_translation_key = "remote"

    def __init__(self, entry: PioneerConfigEntry) -> None:
        """Create the entity."""
        super().__init__(entry, key="remote")

    @property
    def is_on(self) -> bool | None:
        """True while the main zone is on."""
        return self.receiver.power

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The key names ``remote.send_command`` accepts."""
        return {"commands": list(REMOTE_KEYS)}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch the receiver on."""
        await self._command(self.receiver.turn_on())

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch the receiver to standby."""
        await self._command(self.receiver.turn_off())

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Press each key in ``command``, ``num_repeats`` times, ``delay_secs`` apart."""
        keys = list(command)
        repeats = int(kwargs.get(ATTR_NUM_REPEATS, 1))
        delay = float(kwargs.get(ATTR_DELAY_SECS, DEFAULT_DELAY_SECS))
        if len(keys) * repeats > MAX_PRESSES:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="too_many_presses",
                translation_placeholders={"max": str(MAX_PRESSES)},
            )
        for key in keys:  # all known before the first press
            await self._command(self._check_key(key))
        for press, key in enumerate(keys * repeats):
            if press:
                await asyncio.sleep(delay)
            await self._command(self.receiver.send_key(key))

    @staticmethod
    async def _check_key(key: str) -> None:
        if not is_remote_key(key):
            raise UnknownRemoteKeyError(key)
