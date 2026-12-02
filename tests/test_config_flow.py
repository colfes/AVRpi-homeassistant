"""Config flow: manual setup, discovery, reconfigure and options."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.config_entries import SOURCE_SSDP, SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.ssdp import SsdpServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pioneer_avr import receiver as receiver_module
from custom_components.pioneer_avr.const import (
    CONF_HIDDEN_SOURCES,
    CONF_LISTENING_MODES,
    CONF_MAX_VOLUME_DB,
    CONF_MCACC_NAMES,
    CONF_TUNER_PRESETS,
    CONF_VOLUME_STEP_DB,
    DOMAIN,
)
from pioneer_simulator import PioneerSimulator

from .conftest import HOST, MAC

MENU = ["general", "remote", "listening_modes", "mcacc", "tuner"]


async def _open_options(hass: HomeAssistant, entry: MockConfigEntry, step: str) -> dict:
    """Open the options menu and pick ``step``.

    The simulator has a zone 2, so a connected entry also offers "zone2".
    """
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    loaded = entry.state is ConfigEntryState.LOADED
    assert result["menu_options"] == [*MENU, "zone2"] if loaded else MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": step}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == step
    return result


def _ssdp(location: str | None) -> SsdpServiceInfo:
    return SsdpServiceInfo(
        ssdp_usn="uuid:abc::upnp:rootdevice",
        ssdp_st="upnp:rootdevice",
        ssdp_location=location,
        upnp={"manufacturer": "PIONEER CORPORATION", "modelName": "VSX-921"},
    )


async def test_user_flow_creates_entry(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    with patch("custom_components.pioneer_avr.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: f" {HOST} ", CONF_PORT: simulator.port, CONF_MAX_VOLUME_DB: -20.0},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Pioneer VSX-921"
    assert result["data"] == {CONF_HOST: HOST, CONF_PORT: simulator.port}
    assert result["options"] == {CONF_MAX_VOLUME_DB: -20.0}
    assert result["result"].unique_id == MAC


async def test_user_flow_detects_port(
    hass: HomeAssistant, simulator: PioneerSimulator, unused_tcp_port: int
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    with (
        patch.object(receiver_module, "CANDIDATE_PORTS", (unused_tcp_port, simulator.port)),
        patch("custom_components.pioneer_avr.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: HOST, CONF_MAX_VOLUME_DB: -10.0}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PORT] == simulator.port


async def test_user_flow_cannot_connect_then_recovers(
    hass: HomeAssistant, simulator: PioneerSimulator, unused_tcp_port: int
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: unused_tcp_port, CONF_MAX_VOLUME_DB: -10}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    with patch("custom_components.pioneer_avr.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: HOST, CONF_PORT: simulator.port, CONF_MAX_VOLUME_DB: -10},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_already_configured_updates_address(
    hass: HomeAssistant, simulator: PioneerSimulator, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(config_entry, data={CONF_HOST: HOST, CONF_PORT: 1})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: simulator.port, CONF_MAX_VOLUME_DB: -10}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert config_entry.data[CONF_PORT] == simulator.port


async def test_user_flow_without_mac_dedupes_by_host(
    hass: HomeAssistant, simulator: PioneerSimulator
) -> None:
    simulator.state.mac = ""  # receiver without ?SVB support
    MockConfigEntry(domain=DOMAIN, data={CONF_HOST: HOST, CONF_PORT: 1}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: simulator.port, CONF_MAX_VOLUME_DB: -10}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_ssdp_flow(hass: HomeAssistant, simulator: PioneerSimulator) -> None:
    with patch.object(receiver_module, "CANDIDATE_PORTS", (simulator.port,)):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_SSDP}, data=_ssdp(f"http://{HOST}:8080/desc.xml")
        )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    assert result["description_placeholders"] == {"name": "Pioneer VSX-921", "host": HOST}

    with patch("custom_components.pioneer_avr.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_MAX_VOLUME_DB: -15.5}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_HOST: HOST, CONF_PORT: simulator.port}
    assert result["options"] == {CONF_MAX_VOLUME_DB: -15.5}


async def test_ssdp_flow_newer_model_not_supported(
    hass: HomeAssistant, socket_enabled: None, unused_tcp_port: int
) -> None:
    with patch.object(receiver_module, "CANDIDATE_PORTS", (unused_tcp_port,)):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_SSDP}, data=_ssdp(f"http://{HOST}/desc.xml")
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_supported"


async def test_ssdp_flow_without_location(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=_ssdp(None)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"


async def test_ssdp_flow_already_configured_host(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=_ssdp(f"http://{HOST}/desc.xml")
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure(
    hass: HomeAssistant, simulator: PioneerSimulator, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        config_entry, data={CONF_HOST: "10.0.0.9", CONF_PORT: 23}
    )
    result = await config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM

    with patch("custom_components.pioneer_avr.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: HOST, CONF_PORT: simulator.port}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data == {CONF_HOST: HOST, CONF_PORT: simulator.port}


async def test_reconfigure_errors(
    hass: HomeAssistant,
    simulator: PioneerSimulator,
    config_entry: MockConfigEntry,
    unused_tcp_port: int,
) -> None:
    config_entry.add_to_hass(hass)
    result = await config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: unused_tcp_port}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    simulator.state.mac = "001122334455"  # another receiver answers there
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST, CONF_PORT: simulator.port}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"


async def test_options_flow_applies_without_reload(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    entry = setup_integration
    receiver = entry.runtime_data
    result = await _open_options(hass, entry, "general")
    assert CONF_HIDDEN_SOURCES in result["data_schema"].schema
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_MAX_VOLUME_DB: -25.0, CONF_HIDDEN_SOURCES: ["01", "02"]}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        CONF_MAX_VOLUME_DB: -25.0,
        CONF_VOLUME_STEP_DB: 1.0,
        CONF_HIDDEN_SOURCES: ["01", "02"],
    }
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is receiver  # applied live, no reconnect
    assert receiver.ceiling_db == -25.0
    assert "CD" not in receiver.source_list


async def test_options_flow_while_not_connected_keeps_hidden_inputs(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        config_entry, options={CONF_MAX_VOLUME_DB: -10.0, CONF_HIDDEN_SOURCES: ["04"]}
    )
    result = await _open_options(hass, config_entry, "general")
    assert CONF_HIDDEN_SOURCES not in result["data_schema"].schema
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_MAX_VOLUME_DB: -12.0}
    )
    assert config_entry.options == {
        CONF_MAX_VOLUME_DB: -12.0,
        CONF_VOLUME_STEP_DB: 1.0,
        CONF_HIDDEN_SOURCES: ["04"],
    }


async def test_options_flow_mcacc_names(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    entry = setup_integration
    result = await _open_options(hass, entry, "mcacc")
    flow_id = result["flow_id"]
    result = await hass.config_entries.options.async_configure(flow_id, {})
    assert result["errors"] == {"base": "no_mcacc_names"}
    result = await hass.config_entries.options.async_configure(
        flow_id, {"memory_1": "Movie", "memory_2": "Movie"}
    )
    assert result["errors"] == {"base": "duplicate_names"}
    result = await hass.config_entries.options.async_configure(
        flow_id, {"memory_1": " Movie ", "memory_3": "Night", "memory_4": "  "}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_MCACC_NAMES] == {"1": "Movie", "3": "Night"}
    assert entry.options[CONF_MAX_VOLUME_DB] == -10.0  # other options kept
    state = hass.states.get("select.pioneer_vsx_921_mcacc_memory")
    assert state.attributes["options"] == ["Movie", "Night"]  # applied live


async def test_options_flow_tuner_presets(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    entry = setup_integration
    result = await _open_options(hass, entry, "tuner")
    flow_id = result["flow_id"]
    result = await hass.config_entries.options.async_configure(
        flow_id, {CONF_TUNER_PRESETS: "A1 = Radio 1\nnonsense"}
    )
    assert result["errors"] == {"base": "invalid_preset_line"}
    assert result["description_placeholders"] == {"line": "nonsense"}
    result = await hass.config_entries.options.async_configure(
        flow_id, {CONF_TUNER_PRESETS: "A1 = Jazz\nA2 = Jazz"}
    )
    assert result["errors"] == {"base": "duplicate_names"}
    result = await hass.config_entries.options.async_configure(
        flow_id, {CONF_TUNER_PRESETS: "b3 = Jazz\nA1 = Radio 1"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_TUNER_PRESETS] == {"B3": "Jazz", "A1": "Radio 1"}

    result = await _open_options(hass, entry, "tuner")  # shown in receiver order
    schema_key = next(iter(result["data_schema"].schema))
    assert schema_key.description == {"suggested_value": "A1 = Radio 1\nB3 = Jazz"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert entry.options[CONF_TUNER_PRESETS] == {}  # empty: offer all presets


async def test_options_flow_listening_modes(
    hass: HomeAssistant, setup_integration: MockConfigEntry, simulator: PioneerSimulator
) -> None:
    entry = setup_integration
    result = await _open_options(hass, entry, "listening_modes")
    selector = result["data_schema"].schema[CONF_LISTENING_MODES]
    labels = {option["value"]: option["label"] for option in selector.config["options"]}
    assert labels["101"] == "Action"
    assert labels["56"] == "THX CINEMA"  # aiopioneer's name
    assert len(set(labels.values())) == len(labels)  # names are unique
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_LISTENING_MODES: []}
    )
    assert result["errors"] == {"base": "no_listening_modes"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_LISTENING_MODES: ["101", "1", "6"]}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    player = "media_player.pioneer_vsx_921"
    # Default modes first, in their usual order; applied live.
    assert hass.states.get(player).attributes["sound_mode_list"] == [
        "Auto Surround",
        "Stereo",
        "Action",
    ]
    await hass.services.async_call(
        "media_player",
        "select_sound_mode",
        {"entity_id": player, "sound_mode": "Action"},
        blocking=True,
    )
    assert simulator.state.listening_mode == "0101"
