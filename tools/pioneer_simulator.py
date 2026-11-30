r"""Simulated Pioneer receiver speaking the ASCII control protocol over TCP.

Used by the test suite and by the Docker test instance (``dev/``) so the
integration can be exercised without hardware. Standard library only.

Behaviour modelled after a VSX-921 (main zone + zone 2), following the
fake receiver of the AVRpi project (https://github.com/domblb/avrpi,
``lib/fake-device.js``):

* Commands end with CR; replies end with CRLF.
* Every state change is pushed to *all* connected clients, like the real
  receiver does when someone uses the remote or the front panel.
* Unknown commands are answered ``E04``; unknown input ids ``E06``.
* Optionally answers ``E02`` for a moment after power-on (``busy_after_power_on``),
  as real receivers do while they start up.
* Main-zone settings: MCACC memory (``MC``), speakers (``SPK``), dimmer
  (``SAA``, set only), sleep timer (``SAB``), tone (``TO``), dynamic range
  (``ATL``) and tuner presets (``PR``/``FR``, only while the input is TUNER).
  Codes listed in ``SimulatedState.unsupported`` answer ``E04``, like models
  without that feature.

Run standalone::

    python tools/pioneer_simulator.py --port 8102 --port 23

Any telnet/netcat client can then act as the "front panel", e.g.
``printf '150VL\\r' | nc localhost 23`` turns the volume up behind
Home Assistant's back.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import re
import time
from dataclasses import dataclass, field

_LOGGER = logging.getLogger("pioneer_simulator")

#: Inputs of the simulated VSX-921 (id -> default name).
VSX921_INPUTS: dict[str, str] = {
    "25": "BD",
    "04": "DVD",
    "06": "SAT/CBL",
    "15": "DVR/BDR",
    "05": "TV/SAT",
    "10": "VIDEO 1",
    "14": "VIDEO 2",
    "19": "HDMI 1",
    "01": "CD",
    "03": "CD-R/TAPE",
    "02": "TUNER",
    "17": "iPod/USB",
    "26": "NETWORK",
    "38": "INTERNET RADIO",
    "44": "MEDIA SERVER",
    "45": "FAVORITES",
    "33": "ADAPTER PORT",
}

#: Listening modes the simulator accepts via ``SR``.
VSX921_LISTENING_MODES = {
    "0001", "0005", "0006", "0007", "0008", "0009", "0010", "0011", "0012",
    "0013", "0014", "0015", "0016", "0017", "0100", "0101", "0103", "0107",
    "0110", "0112", "0116", "0117", "0151", "0153",
}  # fmt: skip


def _hex_display(text: str) -> str:
    """Encode front-panel text the way ``?FL`` reports it."""
    return "FL02" + "".join(f"{ord(c):02X}" for c in text[:14].ljust(14))


@dataclass
class SimulatedState:
    """Mutable receiver state; tests may change it directly."""

    model: str = "VSX-921"
    firmware: str = "1-21-500-03"
    mac: str = "00E036EF3788"
    power: bool = False
    volume: int = 101  # -30.0 dB
    mute: bool = False
    input_id: str = "25"
    listening_mode: str = "0006"
    inputs: dict[str, str] = field(default_factory=lambda: dict(VSX921_INPUTS))
    volume_step: int = 1  # raw units per VU/VD (2 = 1 dB on some models)
    zone2_power: bool = False
    zone2_volume: int = 40
    zone2_mute: bool = False
    zone2_input: str = "04"
    mcacc_memory: int = 1
    speaker_mode: int = 1  # 0 off, 1 A, 2 B, 3 A+B
    dimmer: int = 0  # 0 brightest .. 3 off; the protocol has no query
    sleep_minutes: int = 0
    tone_on: bool = False  # False = tone bypass
    dynamic_range: int = 0  # 0 off, 1 auto, 2 mid, 3 max
    tuner_preset: str = "A01"
    unsupported: set[str] = field(default_factory=set)  # e.g. {"ATL"} -> E04

    @property
    def tuner_frequency(self) -> str:
        """``FR`` answer for the current preset: FM, a fixed frequency per preset."""
        index = (ord(self.tuner_preset[0]) - ord("A")) * 9 + int(self.tuner_preset[1:]) - 1
        return f"F{8750 + index * 50:05d}"  # 87.50 MHz + 0.5 MHz per preset


class PioneerSimulator:
    """Asyncio TCP server pretending to be a Pioneer receiver."""

    def __init__(
        self,
        state: SimulatedState | None = None,
        *,
        busy_after_power_on: float = 0.0,
    ) -> None:
        """Create the simulator; call ``start()`` to listen."""
        self.state = state or SimulatedState()
        self.busy_after_power_on = busy_after_power_on
        self.received: list[str] = []  # every command, for test assertions
        self.port: int | None = None  # first port listened on
        self._clients: set[asyncio.StreamWriter] = set()
        self._servers: list[asyncio.Server] = []
        self._powered_on_at = 0.0

    # -- server lifecycle ------------------------------------------------

    async def start(self, host: str = "127.0.0.1", port: int = 0) -> int:
        """Listen on ``host:port`` (0 = any free port). Returns the port."""
        server = await asyncio.start_server(self._serve, host, port)
        self._servers.append(server)
        bound = server.sockets[0].getsockname()[1]
        if self.port is None:
            self.port = bound
        return bound

    async def stop(self) -> None:
        """Close all listeners and client connections."""
        for server in self._servers:
            server.close()
        for writer in list(self._clients):
            writer.close()
        for server in self._servers:
            await server.wait_closed()
        self._servers.clear()

    async def disconnect_clients(self) -> None:
        """Drop all client connections (simulates a network glitch)."""
        for writer in list(self._clients):
            writer.close()

    @property
    def client_count(self) -> int:
        """Number of currently connected clients."""
        return len(self._clients)

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._clients.add(writer)
        try:
            buffer = b""
            while data := await reader.read(1024):
                buffer += data
                *lines, buffer = re.split(rb"\r\n|\r|\n", buffer)
                for raw in lines:
                    if command := raw.decode("latin-1").strip():
                        await self._handle(command, writer)
        except ConnectionError:
            pass
        finally:
            self._clients.discard(writer)
            writer.close()

    async def _reply(self, writer: asyncio.StreamWriter, *lines: str) -> None:
        for line in lines:
            writer.write(line.encode("latin-1") + b"\r\n")
        with contextlib.suppress(ConnectionError):
            await writer.drain()

    async def _broadcast(self, *lines: str) -> None:
        for client in list(self._clients):
            await self._reply(client, *lines)

    # -- protocol ---------------------------------------------------------

    def _query(self, command: str) -> str | None:
        """Answer for a ``?`` query, or ``None`` if unknown."""
        s = self.state
        flag = lambda on: "0" if on else "1"  # noqa: E731 - Pioneer: 0 = on/muted
        answers = {
            "?P": f"PWR{flag(s.power)}",
            "?V": f"VOL{s.volume:03d}",
            "?M": f"MUT{flag(s.mute)}",
            "?F": f"FN{s.input_id}",
            "?S": f"SR{s.listening_mode}",
            "?RGD": f"RGD<{s.model}/SYXCN5>",
            "?SSI": f'SSI"{s.firmware}"',
            "?SVB": f"SVB{s.mac}" if s.mac else None,  # older models lack ?SVB
            "?FL": _hex_display(s.inputs.get(s.input_id, "") if s.power else ""),
            "?AP": f"APR{flag(s.zone2_power)}",
            "?ZV": f"ZV{s.zone2_volume:02d}",
            "?Z2M": f"Z2MUT{flag(s.zone2_mute)}",
            "?ZS": f"Z2F{s.zone2_input}",
            "?AST": "AST0502" + "1111100010000000" + "00000" + "111110001000000000",
            "?MC": f"MC{s.mcacc_memory}",
            "?SPK": f"SPK{s.speaker_mode}",
            "?SAB": f"SAB{s.sleep_minutes:03d}",
            "?TO": f"TO{int(s.tone_on)}",
            "?ATL": f"ATL{s.dynamic_range}",
        }
        if s.input_id == "02":  # tuner queries only answer while on the tuner
            answers |= {"?PR": f"PR{s.tuner_preset}", "?FR": f"FR{s.tuner_frequency}"}
        if command[1:] in s.unsupported:
            return None
        return answers.get(command)

    async def _handle(self, command: str, writer: asyncio.StreamWriter) -> None:
        _LOGGER.debug("<- %s", command)
        self.received.append(command)
        s = self.state

        if command.startswith("?"):
            if match := re.fullmatch(r"\?RGB(\d{2})", command):
                name = s.inputs.get(match[1])
                await self._reply(writer, f"RGB{match[1]}0{name}" if name else "E06")
            elif (answer := self._query(command)) is not None:
                await self._reply(writer, answer)
            else:
                await self._reply(writer, "E04")
            return

        if command == "PO":
            if not s.power:
                s.power = True
                self._powered_on_at = time.monotonic()
            await self._broadcast("PWR0", f"VOL{s.volume:03d}", f"FN{s.input_id}")
            return
        if command == "PF":
            s.power = False
            await self._broadcast("PWR1")
            return
        if not s.power:
            await self._reply(writer, "E04")  # main zone in standby
            return
        if time.monotonic() - self._powered_on_at < self.busy_after_power_on:
            await self._reply(writer, "E02")  # still starting up
            return

        if match := re.fullmatch(r"(\d{3})VL", command):
            value = int(match[1])
            if value > 185:
                await self._reply(writer, "E04")
                return
            s.volume = value
            await self._broadcast(f"VOL{s.volume:03d}")
        elif command in ("VU", "VD"):
            step = s.volume_step if command == "VU" else -s.volume_step
            s.volume = max(0, min(185, s.volume + step))
            await self._broadcast(f"VOL{s.volume:03d}")
        elif command in ("MO", "MF", "MZ"):
            s.mute = {"MO": True, "MF": False, "MZ": not s.mute}[command]
            await self._broadcast(f"MUT{'0' if s.mute else '1'}")
        elif match := re.fullmatch(r"(\d{2})FN", command):
            if match[1] not in s.inputs:
                await self._reply(writer, "E06")
                return
            s.input_id = match[1]
            await self._broadcast(f"FN{s.input_id}")
        elif match := re.fullmatch(r"(\d{4})SR", command):
            if match[1] not in VSX921_LISTENING_MODES:
                await self._reply(writer, "E04")
                return
            s.listening_mode = match[1]
            await self._broadcast(f"SR{s.listening_mode}")
        elif re.sub(r"^(?:[A-G]\d{2}|\d+)", "", command) in s.unsupported:
            await self._reply(writer, "E04")
        elif match := re.fullmatch(r"([1-6])MC", command):
            s.mcacc_memory = int(match[1])
            await self._broadcast(f"MC{s.mcacc_memory}")
        elif match := re.fullmatch(r"([0-3])SPK", command):
            s.speaker_mode = int(match[1])
            await self._broadcast(f"SPK{s.speaker_mode}")
        elif match := re.fullmatch(r"([0-3])SAA", command):
            s.dimmer = int(match[1])
            await self._broadcast(f"SAA{s.dimmer}")
        elif match := re.fullmatch(r"(000|030|060|090)SAB", command):
            s.sleep_minutes = int(match[1])
            await self._broadcast(f"SAB{s.sleep_minutes:03d}")
        elif match := re.fullmatch(r"([01])TO", command):
            s.tone_on = match[1] == "1"
            await self._broadcast(f"TO{int(s.tone_on)}")
        elif match := re.fullmatch(r"([0-3])ATL", command):
            s.dynamic_range = int(match[1])
            await self._broadcast(f"ATL{s.dynamic_range}")
        elif match := re.fullmatch(r"([A-G]0[1-9])PR", command):
            if s.input_id != "02":
                await self._reply(writer, "E02")
                return
            s.tuner_preset = match[1]
            await self._broadcast(f"PR{s.tuner_preset}", f"FR{s.tuner_frequency}")
        else:
            await self._reply(writer, "E04")


async def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="address to listen on (default: localhost only; 0.0.0.0 inside containers)",
    )
    parser.add_argument(
        "--port", type=int, action="append", help="port(s) to listen on (default 8102 and 23)"
    )
    parser.add_argument("--power-on", action="store_true", help="start switched on")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)

    simulator = PioneerSimulator(busy_after_power_on=1.0)
    simulator.state.power = args.power_on
    for port in args.port or [8102, 23]:
        await simulator.start(args.host, port)
        _LOGGER.info("Simulated %s listening on %s:%s", simulator.state.model, args.host, port)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(_main())
