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
  (``ATL``), dialog enhancement (``ATH``) and tuner presets (``PR``/``FR``,
  only while the input is TUNER, also stepped with ``TPI``/``TPD``).
  Codes listed in ``SimulatedState.unsupported`` answer ``E04``, like models
  without that feature.
* Zone 2: power (``AP``), volume (``ZV``, 0..81), mute (``Z2M``) and input
  (``ZS``); works while the main zone is in standby.
* Front display (``FL``): the input name, or ``SimulatedState.display``;
  ``show()`` pushes a new frame like the real display does. With
  ``--demo-scroll`` (standalone), network inputs scroll a "now playing" text
  through the display, a frame every 0.4 s.
* Media controls (``NW``, ``BT``, ``IP``) are recorded but have no effect.
* Remote keys for the on-screen menus: ``HM`` opens a small home menu,
  ``CUP``/``CDN`` move through it, ``CEN``/``CRT`` enter and leave an item,
  ``KOF`` closes it; ``ATA``/``VPA``/``HPA``/``CLC``/``STS`` show a title.
  All of it is visible on the front display (``FL``).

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

#: Inputs with media controls (network, internet radio, media server, ...).
NETWORK_INPUTS = {"26", "38", "44", "45"}

#: Text scrolled through the display by ``--demo-scroll``.
DEMO_NOW_PLAYING = "Radio Paradise - Main Mix: Pink Floyd - Time"

#: The simulated home menu (front-display text of each item).
HOME_MENU = ["1.Auto MCACC", "2.Manual MCACC", "3.Data Mgmt", "4.System Setup", "5.Network Info"]

#: Text shown by the remote's shortcut keys.
MENU_KEY_TITLES = {
    "ATA": "AUDIO PARAM",
    "VPA": "VIDEO PARAM",
    "HPA": "HDMI OUTPUT",
    "CLC": "CH LEVEL",
    "STS": "STATUS",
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
    dialog_enhancement: int = 0  # 0 off, 1 flat, 2..5 = +1..+4
    display: str | None = None  # front display; None = the input name
    menu_item: int | None = None  # open home-menu item, None = menu closed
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

    # -- front display ----------------------------------------------------

    @property
    def display_frame(self) -> str:
        """What the front display shows now."""
        s = self.state
        if not s.power:
            return ""
        return s.display if s.display is not None else s.inputs.get(s.input_id, "")

    async def show(self, text: str) -> None:
        """Put ``text`` (up to 14 characters) on the display and push it."""
        self.state.display = text
        await self._broadcast(_hex_display(text))

    async def demo_scroll(self, text: str = DEMO_NOW_PLAYING, interval: float = 0.4) -> None:
        """Scroll ``text`` through the display while a network input is on (runs forever)."""
        cycle = text + " " * 6
        position = 0
        while True:
            await asyncio.sleep(interval)
            s = self.state
            if not (s.power and s.input_id in NETWORK_INPUTS):
                position = 0
                continue
            window = (cycle * 2)[position : position + 14]
            position = (position + 1) % len(cycle)
            await self.show(window)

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
            "?FL": _hex_display(self.display_frame),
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
            "?ATH": f"ATH{s.dialog_enhancement}",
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

        if await self._handle_zone2(command, writer):
            return
        if command == "PO":
            if not s.power:
                s.power = True
                self._powered_on_at = time.monotonic()
            await self._broadcast(
                "PWR0", f"VOL{s.volume:03d}", f"FN{s.input_id}", _hex_display(self.display_frame)
            )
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
            s.display = None  # shows the new input's name
            await self._broadcast(f"FN{s.input_id}", _hex_display(self.display_frame))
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
        elif match := re.fullmatch(r"([0-5])ATH", command):
            s.dialog_enhancement = int(match[1])
            await self._broadcast(f"ATH{s.dialog_enhancement}")
        elif command in ("HM", "CUP", "CDN", "CLE", "CRI", "CEN", "CRT", "KOF", *MENU_KEY_TITLES):
            await self._menu_key(command)
        elif re.fullmatch(r"\d{2}(?:NW|BT|IP)", command):
            pass  # media controls: recorded in ``received`` only
        elif command in ("TPI", "TPD"):
            if s.input_id != "02":
                await self._reply(writer, "E02")
                return
            index = (ord(s.tuner_preset[0]) - ord("A")) * 9 + int(s.tuner_preset[1:]) - 1
            index = (index + (1 if command == "TPI" else -1)) % 63
            s.tuner_preset = f"{chr(ord('A') + index // 9)}{index % 9 + 1:02d}"
            await self._broadcast(f"PR{s.tuner_preset}", f"FR{s.tuner_frequency}")
        elif match := re.fullmatch(r"([A-G]0[1-9])PR", command):
            if s.input_id != "02":
                await self._reply(writer, "E02")
                return
            s.tuner_preset = match[1]
            await self._broadcast(f"PR{s.tuner_preset}", f"FR{s.tuner_frequency}")
        else:
            await self._reply(writer, "E04")

    async def _menu_key(self, command: str) -> None:
        """React to a remote key of the on-screen menus (no reply, like the receiver)."""
        s = self.state
        if command == "HM":
            s.menu_item = 0
        elif command in MENU_KEY_TITLES:
            s.menu_item = None
            await self.show(MENU_KEY_TITLES[command])
            return
        elif command == "KOF" or (command == "CRT" and s.menu_item is None):
            s.menu_item = None
            s.display = None
            await self._broadcast(_hex_display(self.display_frame))
            return
        elif s.menu_item is None:
            return  # cursor keys do nothing outside the menu
        elif command in ("CUP", "CDN"):
            step = 1 if command == "CDN" else -1
            s.menu_item = (s.menu_item + step) % len(HOME_MENU)
        elif command == "CEN":
            await self.show("> " + HOME_MENU[s.menu_item][2:])
            return
        await self.show(HOME_MENU[s.menu_item])

    async def _handle_zone2(self, command: str, writer: asyncio.StreamWriter) -> bool:
        """Carry out a zone 2 command; False if ``command`` is not one."""
        s = self.state
        if command in ("APO", "APF"):
            s.zone2_power = command == "APO"
            await self._broadcast(f"APR{'0' if s.zone2_power else '1'}")
            if s.zone2_power:
                await self._broadcast(f"ZV{s.zone2_volume:02d}", f"Z2F{s.zone2_input}")
            return True
        if not re.fullmatch(r"\d{2}ZV|ZU|ZD|Z2MO|Z2MF|\d{2}ZS", command):
            return False
        if not s.zone2_power:
            await self._reply(writer, "E04")
        elif match := re.fullmatch(r"(\d{2})ZV", command):
            s.zone2_volume = min(81, int(match[1]))
            await self._broadcast(f"ZV{s.zone2_volume:02d}")
        elif command in ("ZU", "ZD"):
            s.zone2_volume = max(0, min(81, s.zone2_volume + (1 if command == "ZU" else -1)))
            await self._broadcast(f"ZV{s.zone2_volume:02d}")
        elif command in ("Z2MO", "Z2MF"):
            s.zone2_mute = command == "Z2MO"
            await self._broadcast(f"Z2MUT{'0' if s.zone2_mute else '1'}")
        elif match := re.fullmatch(r"(\d{2})ZS", command):
            s.zone2_input = match[1]
            await self._broadcast(f"Z2F{s.zone2_input}")
        return True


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
    parser.add_argument(
        "--demo-scroll", action="store_true", help="scroll a track title on network inputs"
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)

    simulator = PioneerSimulator(busy_after_power_on=1.0)
    simulator.state.power = args.power_on
    for port in args.port or [8102, 23]:
        await simulator.start(args.host, port)
        _LOGGER.info("Simulated %s listening on %s:%s", simulator.state.model, args.host, port)
    if args.demo_scroll:
        await simulator.demo_scroll()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(_main())
