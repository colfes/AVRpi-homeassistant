"""Small helpers shared by the tests."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable

from homeassistant.core import HomeAssistant

from pioneer_simulator import PioneerSimulator


async def wait_for(hass: HomeAssistant, condition: Callable[[], bool], timeout: float = 5) -> None:
    """Wait until ``condition()`` holds (state is pushed asynchronously)."""
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.02)
            await hass.async_block_till_done()


def volumes_sent(simulator: PioneerSimulator) -> list[int]:
    """Every absolute main-zone volume the simulator was asked to set."""
    return [int(m[1]) for c in simulator.received if (m := re.fullmatch(r"(\d{3})VL", c))]


async def front_panel(simulator: PioneerSimulator, command: str) -> None:
    """Send a command from a second client, like the remote control would."""
    reader, writer = await asyncio.open_connection("127.0.0.1", simulator.port)
    writer.write(command.encode() + b"\r")
    await writer.drain()
    await reader.readline()
    writer.close()
    await writer.wait_closed()
