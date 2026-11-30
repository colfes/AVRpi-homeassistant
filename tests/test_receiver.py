"""PioneerReceiver against the simulator (real TCP, real aiopioneer)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.pioneer_avr import receiver as receiver_module
from custom_components.pioneer_avr.receiver import (
    CannotConnect,
    PioneerReceiver,
    ReceiverCommandError,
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
    assert receiver.sound_mode == "AUTO SURROUND"
    assert set(receiver.sound_mode_list) <= {
        "AUTO SURROUND", "Auto Level Control", "AUTO SURR/STREAM DIRECT",
        "DIRECT", "PURE DIRECT", "STEREO", "STANDARD", "EXTENDED STEREO",
    }  # fmt: skip
    assert "THX CINEMA" not in receiver.sound_mode_list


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
    await receiver.select_sound_mode("EXTENDED STEREO")
    await wait_for(hass, lambda: receiver.sound_mode == "EXTENDED STEREO")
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
