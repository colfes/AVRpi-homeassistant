"""Config flow: manual setup, SSDP discovery, reconfigure, options.

The control port is detected automatically (23, then 8102) unless entered.
The volume ceiling is asked for during setup and can be changed later in the
options, together with the inputs to hide and the names of MCACC memories and
tuner presets. All are stored in ``entry.options`` and applied by
``__init__._async_options_updated`` without reconnecting.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol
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
    CONF_MAX_VOLUME_DB,
    CONF_MCACC_NAMES,
    CONF_TUNER_PRESETS,
    DEFAULT_MAX_VOLUME_DB,
    DOMAIN,
)
from .features import MCACC_MEMORY
from .options import InvalidPresetLine, format_tuner_presets, mcacc_names, parse_tuner_presets
from .receiver import CannotConnect, ReceiverInfo, probe
from .volume import DB_MAX, DB_MIN, DB_STEP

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
    """Options, as a menu of three forms.

    * general: the volume ceiling and the inputs to hide. The input list comes
      from the connected receiver; while it is not connected only the ceiling
      can be changed (hidden inputs are kept).
    * mcacc: names of the MCACC memories (empty = not offered).
    * tuner: names of the tuner presets, one ``A1 = Name`` per line.
    """

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose what to change."""
        return self.async_show_menu(step_id="init", menu_options=["general", "mcacc", "tuner"])

    async def async_step_general(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the ceiling and, if connected, the inputs to hide."""
        options = self.config_entry.options
        hidden = list(options.get(CONF_HIDDEN_SOURCES, []))
        if user_input is not None:
            return self._save(
                {
                    CONF_MAX_VOLUME_DB: float(user_input[CONF_MAX_VOLUME_DB]),
                    CONF_HIDDEN_SOURCES: user_input.get(CONF_HIDDEN_SOURCES, hidden),
                }
            )
        schema = _ceiling_schema(options.get(CONF_MAX_VOLUME_DB, DEFAULT_MAX_VOLUME_DB))
        if self.config_entry.state is ConfigEntryState.LOADED:
            sources = self.config_entry.runtime_data.all_sources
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
