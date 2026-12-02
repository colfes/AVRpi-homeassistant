"""Config flow: manual setup, SSDP discovery, reconfigure, options.

The control port is detected automatically (23, then 8102) unless entered.
Setup asks only for the address and the volume ceiling. Everything else has
a default and is in the options: the ceiling, inputs to hide and volume step;
the listening modes to offer; names of MCACC memories and tuner presets; and
zone 2 (shown only if the receiver has one). All are stored in
``entry.options`` and applied by ``__init__._async_options_updated``.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol
from aiopioneer.const import LISTENING_MODES as LIBRARY_LISTENING_MODES
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)
from homeassistant.helpers.service_info.ssdp import SsdpServiceInfo

from .const import (
    CONF_HIDDEN_SOURCES,
    CONF_LISTENING_MODES,
    CONF_MAX_VOLUME_DB,
    CONF_MCACC_NAMES,
    CONF_SIDEBAR_REMOTE,
    CONF_TUNER_PRESETS,
    CONF_VOLUME_STEP_DB,
    CONF_ZONE2,
    CONF_ZONE2_MAX_VOLUME_DB,
    DEFAULT_MAX_VOLUME_DB,
    DOMAIN,
    LISTENING_MODE_NAMES,
)
from .features import MCACC_MEMORY
from .options import (
    InvalidPresetLine,
    format_tuner_presets,
    listening_modes,
    mcacc_names,
    parse_tuner_presets,
    sidebar_remote,
    zone2_enabled,
)
from .receiver import CannotConnect, PioneerReceiver, ReceiverInfo, probe
from .volume import DB_MAX, DB_MIN, DB_STEP, DEFAULT_STEP_DB, ZONE

_LOGGER = logging.getLogger(__name__)

CEILING_SELECTOR = NumberSelector(
    NumberSelectorConfig(
        min=DB_MIN,
        max=DB_MAX,
        step=DB_STEP,
        unit_of_measurement="dB",
        mode=NumberSelectorMode.BOX,
    )
)
ZONE2_CEILING_SELECTOR = NumberSelector(
    NumberSelectorConfig(
        min=ZONE.db_min,
        max=ZONE.db_max,
        step=ZONE.db_step,
        unit_of_measurement="dB",
        mode=NumberSelectorMode.BOX,
    )
)
STEP_SELECTOR = NumberSelector(
    NumberSelectorConfig(
        min=0.5, max=5, step=0.5, unit_of_measurement="dB", mode=NumberSelectorMode.SLIDER
    )
)
PORT_SELECTOR = NumberSelector(
    NumberSelectorConfig(min=1, max=65535, step=1, mode=NumberSelectorMode.BOX)
)


def _connection_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Host and optional port (empty = detect)."""
    port = defaults.get(CONF_PORT)
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, vol.UNDEFINED)): TextSelector(),
            vol.Optional(
                CONF_PORT, description={"suggested_value": port} if port else None
            ): PORT_SELECTOR,
        }
    )


def _ceiling_schema(default: float) -> vol.Schema:
    return vol.Schema({vol.Required(CONF_MAX_VOLUME_DB, default=default): CEILING_SELECTOR})


def _title(info: ReceiverInfo) -> str:
    return f"Pioneer {info.model}" if info.model else "Pioneer AVR"


async def _probe(user_input: dict[str, Any]) -> ReceiverInfo:
    port = user_input.get(CONF_PORT)
    return await probe(user_input[CONF_HOST].strip(), int(port) if port else None)


class PioneerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a Pioneer receiver."""

    VERSION = 1

    def __init__(self) -> None:
        """Start with no receiver found yet."""
        self._discovered: ReceiverInfo | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PioneerOptionsFlow:
        """Options: ceiling, hidden inputs, MCACC and preset names."""
        return PioneerOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manual setup: host, optional port, volume ceiling."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                info = await _probe(user_input)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                await self._async_set_unique_id(info)
                return self._create_entry(info, user_input[CONF_MAX_VOLUME_DB])
        schema = _connection_schema(user_input or {}).extend(
            _ceiling_schema(DEFAULT_MAX_VOLUME_DB).schema
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_ssdp(self, discovery_info: SsdpServiceInfo) -> ConfigFlowResult:
        """Check that a Pioneer device found by SSDP speaks this protocol."""
        host = urlparse(discovery_info.ssdp_location or "").hostname
        if not host:
            return self.async_abort(reason="cannot_connect")
        self._async_abort_entries_match({CONF_HOST: host})
        try:
            # Newer (2016+) Pioneers use the Onkyo protocol and fail here.
            info = await probe(host)
        except CannotConnect:
            return self.async_abort(reason="not_supported")
        await self._async_set_unique_id(info)
        self._discovered = info
        self.context["title_placeholders"] = {"name": _title(info)}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm a discovered receiver and choose the volume ceiling."""
        assert self._discovered is not None
        if user_input is not None:
            return self._create_entry(self._discovered, user_input[CONF_MAX_VOLUME_DB])
        return self.async_show_form(
            step_id="discovery_confirm",
            data_schema=_ceiling_schema(DEFAULT_MAX_VOLUME_DB),
            description_placeholders={
                "name": _title(self._discovered),
                "host": self._discovered.host,
            },
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change host or port, e.g. after the receiver got a new IP address."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                info = await _probe(user_input)
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                if info.mac and entry.unique_id:
                    await self.async_set_unique_id(format_mac(info.mac))
                    self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_HOST: info.host, CONF_PORT: info.port}
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_connection_schema(user_input or dict(entry.data)),
            errors=errors,
        )

    async def _async_set_unique_id(self, info: ReceiverInfo) -> None:
        """Identify the receiver by MAC; without one, by host."""
        if info.mac:
            await self.async_set_unique_id(format_mac(info.mac))
            self._abort_if_unique_id_configured(
                updates={CONF_HOST: info.host, CONF_PORT: info.port}
            )
        else:
            self._async_abort_entries_match({CONF_HOST: info.host})

    def _create_entry(self, info: ReceiverInfo, max_volume_db: float) -> ConfigFlowResult:
        return self.async_create_entry(
            title=_title(info),
            data={CONF_HOST: info.host, CONF_PORT: info.port},
            options={CONF_MAX_VOLUME_DB: float(max_volume_db)},
        )


class PioneerOptionsFlow(OptionsFlow):
    """Options, as a menu of forms.

    * general: the volume ceiling, the volume step and the inputs to hide.
      The input list comes from the connected receiver; while it is not
      connected the inputs cannot be changed (hidden inputs are kept).
    * remote: show the remote page in the sidebar.
    * listening_modes: which listening modes to offer.
    * mcacc: names of the MCACC memories (empty = not offered).
    * tuner: names of the tuner presets, one ``A1 = Name`` per line.
    * zone2: control zone 2 and its ceiling. Only offered if the receiver
      has a zone 2 (or it is switched on already), so single-zone setups
      never see it.
    """

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose what to change."""
        menu = ["general", "remote", "listening_modes", "mcacc", "tuner"]
        if self._has_zone2() or zone2_enabled(self.config_entry.options):
            menu.append("zone2")
        return self.async_show_menu(step_id="init", menu_options=menu)

    def _receiver(self) -> PioneerReceiver | None:
        """Return the connected receiver, or None."""
        if self.config_entry.state is ConfigEntryState.LOADED:
            return self.config_entry.runtime_data
        return None

    def _has_zone2(self) -> bool:
        receiver = self._receiver()
        return bool(receiver and receiver.has_zone2)

    async def async_step_general(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the ceiling, the volume step and, if connected, the inputs to hide."""
        options = self.config_entry.options
        hidden = list(options.get(CONF_HIDDEN_SOURCES, []))
        if user_input is not None:
            return self._save(
                {
                    CONF_MAX_VOLUME_DB: float(user_input[CONF_MAX_VOLUME_DB]),
                    CONF_VOLUME_STEP_DB: float(
                        user_input.get(CONF_VOLUME_STEP_DB, DEFAULT_STEP_DB)
                    ),
                    CONF_HIDDEN_SOURCES: user_input.get(CONF_HIDDEN_SOURCES, hidden),
                }
            )
        schema = _ceiling_schema(options.get(CONF_MAX_VOLUME_DB, DEFAULT_MAX_VOLUME_DB)).extend(
            {
                vol.Required(
                    CONF_VOLUME_STEP_DB,
                    default=options.get(CONF_VOLUME_STEP_DB, DEFAULT_STEP_DB),
                ): STEP_SELECTOR
            }
        )
        if receiver := self._receiver():
            sources = receiver.all_sources
            schema = schema.extend(
                {
                    vol.Optional(
                        CONF_HIDDEN_SOURCES, default=[i for i in hidden if i in sources]
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(value=source_id, label=name)
                                for source_id, name in sources.items()
                            ],
                            multiple=True,
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            )
        return self.async_show_form(step_id="general", data_schema=schema)

    async def async_step_listening_modes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the listening modes to offer."""
        errors: dict[str, str] = {}
        chosen = [str(mode) for mode in listening_modes(self.config_entry.options)]
        if user_input is not None:
            chosen = list(user_input.get(CONF_LISTENING_MODES, []))
            if chosen:
                return self._save({CONF_LISTENING_MODES: chosen})
            errors["base"] = "no_listening_modes"
        receiver = self._receiver()
        if receiver and receiver.all_listening_modes:
            names = receiver.all_listening_modes
        else:
            names = {
                mode: LISTENING_MODE_NAMES.get(mode, details[0])
                for mode, details in sorted(LIBRARY_LISTENING_MODES.items())
            }
        # The chosen modes first (in the order offered), then the rest by name.
        order = [int(mode) for mode in chosen if int(mode) in names] + sorted(
            (mode for mode in names if str(mode) not in chosen), key=lambda mode: names[mode]
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_LISTENING_MODES, default=chosen): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value=str(mode), label=names[mode]) for mode in order
                        ],
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="listening_modes", data_schema=schema, errors=errors)

    async def async_step_remote(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show or hide the remote page in the sidebar."""
        if user_input is not None:
            return self._save(
                {CONF_SIDEBAR_REMOTE: bool(user_input.get(CONF_SIDEBAR_REMOTE, False))}
            )
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SIDEBAR_REMOTE, default=sidebar_remote(self.config_entry.options)
                ): BooleanSelector()
            }
        )
        return self.async_show_form(step_id="remote", data_schema=schema)

    async def async_step_zone2(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Switch zone 2 on or off and set its ceiling."""
        options = self.config_entry.options
        if user_input is not None:
            return self._save(
                {
                    CONF_ZONE2: bool(user_input.get(CONF_ZONE2, False)),
                    CONF_ZONE2_MAX_VOLUME_DB: float(user_input[CONF_ZONE2_MAX_VOLUME_DB]),
                }
            )
        schema = vol.Schema(
            {
                vol.Required(CONF_ZONE2, default=zone2_enabled(options)): BooleanSelector(),
                vol.Required(
                    CONF_ZONE2_MAX_VOLUME_DB,
                    default=options.get(CONF_ZONE2_MAX_VOLUME_DB, DEFAULT_MAX_VOLUME_DB),
                ): ZONE2_CEILING_SELECTOR,
            }
        )
        return self.async_show_form(step_id="zone2", data_schema=schema)

    async def async_step_mcacc(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Names of the MCACC memories."""
        errors: dict[str, str] = {}
        if user_input is not None:
            names = {
                str(memory): name
                for memory in MCACC_MEMORY.values
                if (name := str(user_input.get(f"memory_{memory}") or "").strip())
            }
            if not names:
                errors["base"] = "no_mcacc_names"
            elif len(set(names.values())) < len(names):
                errors["base"] = "duplicate_names"
            else:
                return self._save({CONF_MCACC_NAMES: names})
            current = {int(memory): name for memory, name in names.items()}
        else:
            current = mcacc_names(self.config_entry.options)
        schema = vol.Schema(
            {
                vol.Optional(
                    f"memory_{memory}", description={"suggested_value": current.get(memory)}
                ): TextSelector()
                for memory in MCACC_MEMORY.values
            }
        )
        return self.async_show_form(step_id="mcacc", data_schema=schema, errors=errors)

    async def async_step_tuner(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Names of the tuner presets."""
        errors: dict[str, str] = {}
        placeholders = {"line": ""}
        text = format_tuner_presets(self.config_entry.options.get(CONF_TUNER_PRESETS, {}))
        if user_input is not None:
            text = user_input.get(CONF_TUNER_PRESETS, "")
            try:
                presets = parse_tuner_presets(text)
            except InvalidPresetLine as err:
                errors["base"] = "invalid_preset_line"
                placeholders["line"] = err.line
            else:
                if len(set(presets.values())) < len(presets):
                    errors["base"] = "duplicate_names"
                else:
                    return self._save({CONF_TUNER_PRESETS: presets})
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_TUNER_PRESETS, description={"suggested_value": text}
                ): TextSelector(TextSelectorConfig(multiline=True))
            }
        )
        return self.async_show_form(
            step_id="tuner",
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )

    def _save(self, changes: dict[str, Any]) -> ConfigFlowResult:
        """Store ``changes`` on top of the other options."""
        return self.async_create_entry(data={**self.config_entry.options, **changes})
