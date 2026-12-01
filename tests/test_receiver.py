"""PioneerReceiver against the simulator (real TCP, real aiopioneer)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from unittest.mock import patch

import pytest
from aiopioneer.params import PARAM_DEFAULTS, PARAM_ENABLED_LISTENING_MODES
from homeassistant.core import HomeAssistant

from custom_components.pioneer_avr import receiver as receiver_module
from custom_components.pioneer_avr.const import LISTENING_MODES
from custom_components.pioneer_avr.receiver import (
    CannotConnect,
    InvalidVolumeError,
    PioneerReceiver,
    ReceiverCommandError,
    ReceiverOffError,
    VolumeAboveCeilingError,
    probe,
)
from pioneer_simulator import PioneerSimulator

from .conftest import CEILING_DB, CEILING_RAW, HOST
from .helpers import front_panel, volumes_sent, wait_for


@pytest.fixture
async def receiver(simulator: PioneerSimulator) -> AsyncGenerator[PioneerReceiver]:
    """A connected receiver with the default ceiling."""
    rec = PioneerReceiver(HOST, simulator.port, max_volume_db=CEILING_DB)
    await rec.connect()
    yield rec
    await rec.shutdown()


async def test_reads_state_and_identity(receiver: PioneerReceiver) -> None:
    assert receiver.available
    assert receiver.power is True
    assert receiver.volume_raw == 101
    assert receiver.volume_db == -30.0
    assert receiver.muted is False
    assert receiver.source == "BD"
    assert "DVD" in receiver.source_list
    assert receiver.model == "VSX-921"
    assert receiver.mac == "00:E0:36:EF:37:88"
    assert receiver.firmware == "1-21-500-03"
    assert receiver.ceiling_raw == CEILING_RAW
    assert receiver.ceiling_db == CEILING_DB


async def test_listening_modes_are_the_short_list(
    hass: HomeAssistant, receiver: PioneerReceiver
) -> None:
    await wait_for(hass, lambda: receiver.sound_mode is not None)
    assert receiver.sound_mode == "Auto Surround"
    assert receiver.sound_mode_list  # multichannel source: Standard is hidden
    assert set(receiver.sound_mode_list) <= set(LISTENING_MODES.values())
    assert "Standard" not in receiver.sound_mode_list


async def test_unlisted_mode_shows_receiver_name(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    await front_panel(simulator, "0101SR")  # Action, not in the short list
    await wait_for(hass, lambda: receiver.sound_mode == "Action")
    assert "Action" not in receiver.sound_mode_list


async def test_volume_above_ceiling_is_refused_before_sending(
    receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    with pytest.raises(VolumeAboveCeilingError):
        await receiver.set_volume_raw(CEILING_RAW + 1)
    with pytest.raises(VolumeAboveCeilingError):
        await receiver.set_volume_db(0.0)
    assert volumes_sent(simulator) == []


async def test_volume_up_stops_at_ceiling(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    await receiver.set_volume_raw(CEILING_RAW - 1)
    await wait_for(hass, lambda: receiver.volume_raw == CEILING_RAW - 1)
    for _ in range(5):
        await receiver.volume_up()
        await wait_for(hass, lambda: simulator.state.volume == receiver.volume_raw)
    assert simulator.state.volume == CEILING_RAW
    assert max(volumes_sent(simulator)) == CEILING_RAW
    assert "VU" not in simulator.received  # relative steps are never used


async def test_volume_down_from_above_ceiling_goes_to_ceiling(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    await front_panel(simulator, "170VL")  # turned up on the receiver itself
    await wait_for(hass, lambda: receiver.volume_raw == 170)
    await receiver.volume_down()
    await wait_for(hass, lambda: receiver.volume_raw == CEILING_RAW)
    assert volumes_sent(simulator)[-1] == CEILING_RAW


async def test_library_rejects_above_ceiling_too(receiver: PioneerReceiver) -> None:
    """Second guard: aiopioneer itself refuses volumes above max_volume."""
    receiver._ceiling = 185  # simulate a bug bypassing our own check
    with pytest.raises(ReceiverCommandError):
        await receiver.set_volume_raw(CEILING_RAW + 10)


async def test_commands(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    await receiver.set_mute(True)
    await wait_for(hass, lambda: receiver.muted is True)
    await receiver.select_source("DVD")
    await wait_for(hass, lambda: receiver.source == "DVD")
    await receiver.select_sound_mode("Extended Stereo")
    await wait_for(hass, lambda: receiver.sound_mode == "Extended Stereo")
    await receiver.set_volume_level(0.5)
    await wait_for(hass, lambda: receiver.volume_raw == 70)
    await receiver.turn_off()
    await wait_for(hass, lambda: receiver.power is False)
    await receiver.turn_on()
    await wait_for(hass, lambda: receiver.power is True)
    assert simulator.state.input_id == "04"


async def test_unknown_source_and_mode_are_rejected(receiver: PioneerReceiver) -> None:
    with pytest.raises(ReceiverCommandError):
        await receiver.select_source("NOPE")
    with pytest.raises(ReceiverCommandError):
        await receiver.select_sound_mode("THX CINEMA")


async def test_pushed_changes_reach_listeners(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    calls = []
    remove = receiver.add_listener(lambda: calls.append(receiver.volume_raw))
    await front_panel(simulator, "120VL")
    await wait_for(hass, lambda: 120 in calls)
    remove()
    calls.clear()
    await front_panel(simulator, "110VL")
    await wait_for(hass, lambda: receiver.volume_raw == 110)
    assert calls == []


async def test_reconnects_after_connection_loss(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    await simulator.disconnect_clients()
    await wait_for(hass, lambda: not receiver.available)
    # aiopioneer re-reads the state after reconnecting
    await wait_for(hass, lambda: receiver.available and receiver.volume_raw == 101, timeout=20)


async def test_volume_unknown_raises(receiver: PioneerReceiver) -> None:
    receiver._avr.properties.volume.clear()
    with pytest.raises(ReceiverCommandError):
        await receiver.volume_up()


async def test_connect_fails_on_closed_port(socket_enabled: None, unused_tcp_port: int) -> None:
    rec = PioneerReceiver(HOST, unused_tcp_port, max_volume_db=CEILING_DB)
    with pytest.raises(CannotConnect):
        await rec.connect()


async def test_probe_explicit_port(simulator: PioneerSimulator) -> None:
    info = await probe(HOST, simulator.port)
    assert (info.port, info.model, info.mac) == (simulator.port, "VSX-921", "00:E0:36:EF:37:88")


async def test_probe_detects_port(simulator: PioneerSimulator, unused_tcp_port: int) -> None:
    with patch.object(receiver_module, "CANDIDATE_PORTS", (unused_tcp_port, simulator.port)):
        info = await probe(HOST)
    assert info.port == simulator.port


async def test_probe_fails_without_receiver(socket_enabled: None, unused_tcp_port: int) -> None:
    with pytest.raises(CannotConnect):
        await probe(HOST, unused_tcp_port)


async def test_probe_rejects_empty_host() -> None:
    with pytest.raises(CannotConnect):
        await probe("")


async def test_invalid_volumes_are_refused(
    receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    for call in (
        receiver.set_volume_db(float("nan")),
        receiver.set_volume_db(float("-inf")),
        receiver.set_volume_level(float("nan")),
        receiver.set_volume_raw(-1),
    ):
        with pytest.raises(InvalidVolumeError):
            await call
    assert volumes_sent(simulator) == []


async def test_commands_refused_in_standby(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    await receiver.turn_off()
    await wait_for(hass, lambda: receiver.power is False)
    sent_before = len(simulator.received)
    for call in (
        receiver.set_volume_raw(100),
        receiver.volume_up(),
        receiver.volume_down(),
        receiver.set_mute(True),
        receiver.select_source("DVD"),
        receiver.select_sound_mode("Stereo"),
    ):
        with pytest.raises(ReceiverOffError):
            await call
    assert simulator.received[sent_before:] == []


async def test_options_apply_without_reconnect(
    hass: HomeAssistant, receiver: PioneerReceiver, simulator: PioneerSimulator
) -> None:
    receiver.update_options(max_volume_db=-20.0, hidden_sources=["04", "25"])
    assert receiver.ceiling_raw == 121
    assert "DVD" not in receiver.source_list
    assert "BD" not in receiver.source_list
    assert receiver.source == "BD"  # the current input is still shown
    assert receiver.all_sources["04"] == "DVD"
    with pytest.raises(VolumeAboveCeilingError):
        await receiver.set_volume_raw(122)
    await receiver.select_source("DVD")  # hidden inputs stay selectable
    await wait_for(hass, lambda: receiver.source == "DVD")
    # aiopioneer's own guard follows the new ceiling too
    receiver._ceiling = 185
    with pytest.raises(ReceiverCommandError):
        await receiver.set_volume_raw(130)
    assert simulator.client_count == 1


async def test_step_only_model_never_passes_ceiling(
    hass: HomeAssistant, socket_enabled: None
) -> None:
    """VSX-S510-style receivers only step; a 1 dB step must not overshoot."""
    sim = PioneerSimulator()
    sim.state.power = True
    sim.state.model = "VSX-S510"  # aiopioneer profile: volume_step_only
    sim.state.volume_step = 2
    sim.state.volume = CEILING_RAW - 5  # odd distance: 1 dB steps would end above
    await sim.start(HOST)
    rec = PioneerReceiver(HOST, sim.port, max_volume_db=CEILING_DB)
    try:
        await rec.connect()
        assert rec.step_only
        await rec.set_volume_raw(CEILING_RAW)
        for _ in range(3):
            await rec.volume_up()
        await hass.async_block_till_done()
        assert sim.state.volume <= CEILING_RAW
        assert volumes_sent(sim) == []  # only VU/VD steps on such models
        assert "VU" in sim.received
    finally:
        await rec.shutdown()
        await sim.stop()


async def test_model_defaults_stay_with_their_receiver(
    hass: HomeAssistant, socket_enabled: None
) -> None:
    """aiopioneer merges model defaults into a shared dict; they must not leak."""
    step_only_sim, normal_sim = PioneerSimulator(), PioneerSimulator()
    step_only_sim.state.model = "VSX-S510"
    receivers = []
    try:
        for sim in (step_only_sim, normal_sim):
            await sim.start(HOST)
            receivers.append(rec := PioneerReceiver(HOST, sim.port, max_volume_db=CEILING_DB))
            await rec.connect()
        assert [rec.step_only for rec in receivers] == [True, False]
        assert PARAM_DEFAULTS == receiver_module._SHIPPED_PARAM_DEFAULTS
        receivers[0]._avr.params.set_user_param(PARAM_ENABLED_LISTENING_MODES, [1])
        assert receivers[0].step_only  # still its own model defaults after a rebuild
    finally:
        for rec in receivers:
            await rec.shutdown()
        await step_only_sim.stop()
        await normal_sim.stop()


async def test_shutdown_during_refresh_logs_no_error(
    hass: HomeAssistant, receiver: PioneerReceiver, caplog: pytest.LogCaptureFixture
) -> None:
    await receiver._avr.refresh(wait=False)  # a refresh is running...
    await receiver.shutdown()  # ...when Home Assistant stops or reloads
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
