"""Select entities: input, listening mode, MCACC memory, sound settings, and more.

Input and listening mode repeat what the media player offers, as entities of
their own: dashboards (tile card) and automation triggers can use them
directly.

Each entity is described by a ``PioneerSelectDescription`` holding three
functions: the options to offer, the current option, and how to select one.
Settings from ``features.SETTINGS`` with fixed values use ``_setting_select``,
which maps translated option keys to aiopioneer's values.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PioneerConfigEntry
from .entity import PioneerEntity
from .features import (
    DIALOG_ENHANCEMENT,
    DIMMER,
    DYNAMIC_RANGE,
    MCACC_MEMORY,
    SLEEP_TIMER,
    SPEAKERS,
    Setting,
    sleep_timer_option,
)
from .options import mcacc_names, tuner_preset_names
from .receiver import PioneerReceiver

PARALLEL_UPDATES = 0  # commands are queued and paced by aiopioneer

type Options = Mapping[str, Any]


@dataclass(frozen=True, kw_only=True)
class PioneerSelectDescription(SelectEntityDescription):
    """How one select entity reads and changes the receiver."""

    options_fn: Callable[[PioneerReceiver, Options], list[str]]
    current_fn: Callable[[PioneerReceiver, Options], str | None]
    select_fn: Callable[[PioneerReceiver, Options, str], Awaitable[None]]
    setting: str | None = None  #: ``features`` key; unavailable if unsupported


def _setting_select(
    setting: Setting,
    choices: dict[str, Any],
    *,
    current: Callable[[Any], Any] = lambda value: value,
    **kwargs: Any,
) -> PioneerSelectDescription:
    """Describe a select for a setting with fixed values.

    ``choices`` maps option keys (translated in strings.json) to aiopioneer
    values; ``current`` converts the reported value before matching.
    """

    def current_fn(receiver: PioneerReceiver, _options: Options) -> str | None:
        value = current(receiver.setting(setting.key))
        return next((key for key, choice in choices.items() if choice == value), None)

    return PioneerSelectDescription(
        key=setting.key,
        translation_key=setting.key,
        options_fn=lambda _receiver, _options: list(choices),
        current_fn=current_fn,
        select_fn=lambda receiver, _options, option: receiver.set_setting(
            setting.key, choices[option]
        ),
        setting=setting.key,
        **kwargs,
    )


def _mcacc_current(receiver: PioneerReceiver, options: Options) -> str | None:
    return mcacc_names(options).get(receiver.setting(MCACC_MEMORY.key))


async def _mcacc_select(receiver: PioneerReceiver, options: Options, option: str) -> None:
    memory = next(number for number, name in mcacc_names(options).items() if name == option)
    await receiver.set_setting(MCACC_MEMORY.key, memory)


def _preset_current(receiver: PioneerReceiver, options: Options) -> str | None:
    preset = receiver.tuner_preset
    return None if preset is None else tuner_preset_names(options).get(preset)


async def _preset_select(receiver: PioneerReceiver, options: Options, option: str) -> None:
    preset = next(code for code, name in tuner_preset_names(options).items() if name == option)
    await receiver.select_tuner_preset(preset)


SELECTS: tuple[PioneerSelectDescription, ...] = (
    PioneerSelectDescription(
        key="input",
        translation_key="input",
        options_fn=lambda receiver, _options: receiver.source_list,
        current_fn=lambda receiver, _options: receiver.source,
        select_fn=lambda receiver, _options, option: receiver.select_source(option),
    ),
    PioneerSelectDescription(
        key="listening_mode",
        translation_key="listening_mode",
        options_fn=lambda receiver, _options: receiver.sound_mode_list,
        current_fn=lambda receiver, _options: receiver.sound_mode,
        select_fn=lambda receiver, _options, option: receiver.select_sound_mode(option),
    ),
    PioneerSelectDescription(
        key=MCACC_MEMORY.key,
        translation_key=MCACC_MEMORY.key,
        options_fn=lambda _receiver, options: list(mcacc_names(options).values()),
        current_fn=_mcacc_current,
        select_fn=_mcacc_select,
        setting=MCACC_MEMORY.key,
    ),
    _setting_select(
        DYNAMIC_RANGE,
        {"off": "off", "auto": "auto", "mid": "mid", "max": "max"},
    ),
    _setting_select(
        DIALOG_ENHANCEMENT,
        {
            "off": "off",
            "flat": "flat",
            "up_1": "+1",
            "up_2": "+2",
            "up_3": "+3",
            "up_4": "+4",
        },
    ),
    _setting_select(
        SPEAKERS,
        {"off": "off", "a": "A", "b": "B", "a_b": "A+B"},
        # Only for a second pair of speakers (speaker B); "off" silences all.
        entity_registry_enabled_default=False,
    ),
    _setting_select(
        SLEEP_TIMER,
        {"off": 0, "30_min": 30, "60_min": 60, "90_min": 90},
        current=sleep_timer_option,
    ),
    _setting_select(
        DIMMER,
        {"brightest": "brightest", "bright": "bright", "dark": "dark", "off": "off"},
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
    ),
    PioneerSelectDescription(
        key="tuner_preset",
        translation_key="tuner_preset",
        options_fn=lambda _receiver, options: list(tuner_preset_names(options).values()),
        current_fn=_preset_current,
        select_fn=_preset_select,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PioneerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the select entities."""
    async_add_entities(PioneerSelect(entry, description) for description in SELECTS)


class PioneerSelect(PioneerEntity, SelectEntity):
    """A choice on the receiver; unknown (no option) while in standby."""

    entity_description: PioneerSelectDescription

    def __init__(self, entry: PioneerConfigEntry, description: PioneerSelectDescription) -> None:
        """Create the entity."""
        super().__init__(entry, key=description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Unavailable while disconnected or if the model lacks the setting."""
        setting = self.entity_description.setting
        return super().available and (setting is None or self.receiver.supports(setting))

    @property
    def options(self) -> list[str]:
        """The choices offered."""
        return self.entity_description.options_fn(self.receiver, self._entry.options)

    @property
    def current_option(self) -> str | None:
        """The current choice; None in standby or if not one of the options."""
        if not self.receiver.power:
            return None
        return self.entity_description.current_fn(self.receiver, self._entry.options)

    async def async_select_option(self, option: str) -> None:
        """Make a choice."""
        await self._command(
            self.entity_description.select_fn(self.receiver, self._entry.options, option)
        )
