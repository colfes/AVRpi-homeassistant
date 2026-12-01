"""Front-panel text: scrolling frames reassembled into stable text."""

from __future__ import annotations

import pytest

from custom_components.pioneer_avr.display import MAX_TEXT, DisplayText

WIDTH = 14


def scroll_frames(text: str, gap: int = 4, start: int = 0, count: int | None = None) -> list[str]:
    """Frames of ``text`` scrolling through the display, as aiopioneer reports them.

    aiopioneer strips the spaces at both ends of each frame.
    """
    cycle = text + " " * gap
    endless = cycle * (2 + (WIDTH // len(cycle)) + (count or 0) // len(cycle))
    count = len(cycle) * 2 if count is None else count
    return [endless[i : i + WIDTH].strip() for i in range(start, start + count)]


def feed_all(display: DisplayText, frames: list[str]) -> list[str | None]:
    """Feed ``frames``; return each distinct text shown, in order."""
    shown: list[str | None] = []
    for frame in frames:
        display.feed(frame)
        if not shown or shown[-1] != display.text:
            shown.append(display.text)
    return shown


def test_static_text() -> None:
    display = DisplayText()
    display.feed("BD")
    assert display.text == "BD"
    display.feed("BD")
    display.feed("AUTO SURROUND")
    assert display.text == "AUTO SURROUND"


def test_scrolling_text_is_shown_in_full_after_one_pass() -> None:
    display = DisplayText()
    title = "Radio Paradise - Main Mix  ROCK"
    shown = feed_all(display, scroll_frames(title))
    assert shown == [scroll_frames(title)[0], "Radio Paradise - Main Mix ROCK"]


def test_scroll_resuming_after_a_flash_keeps_the_text() -> None:
    display = DisplayText()
    title = "Artist Name - Some Long Title"
    frames = scroll_frames(title)
    feed_all(display, frames)
    full = display.text
    display.feed("VOL -35.0dB")  # volume change flashes on the display
    display.feed("MUTE ON")
    assert display.text == full
    # The scroll goes on further along than the last frame before the flash.
    feed_all(display, scroll_frames(title, start=9, count=40))
    assert display.text == full


def test_new_text_replaces_the_old() -> None:
    display = DisplayText()
    feed_all(display, scroll_frames("First Station Name Here"))
    display.feed("DVD")
    assert display.text == "DVD"
    shown = feed_all(display, scroll_frames("Second Station, Other Song"))
    assert shown[-1] == "Second Station, Other Song"


def test_text_that_never_repeats_is_capped() -> None:
    display = DisplayText()
    endless = "".join(f"{i:04d} " for i in range(200))
    frames = [endless[i : i + WIDTH].strip() for i in range(len(endless) - WIDTH)]
    feed_all(display, frames)
    assert display.text is not None
    assert len(display.text) <= MAX_TEXT
    assert display.text.startswith("0000 0001")


def test_blank_and_none() -> None:
    display = DisplayText()
    display.feed("NETWORK")
    display.feed("")  # blank display between texts: keep the last text
    assert display.text == "NETWORK"
    display.feed(None)  # standby / disconnected
    assert display.text is None
    assert list(display.recent) == ["NETWORK", ""]


@pytest.mark.parametrize("text", ["Radio Paradise - Main Mix  ROCK", "SWR3 - Die Nachrichten"])
@pytest.mark.parametrize("gap", [3, 4, 8, 13, 14, 30])
@pytest.mark.parametrize("start", range(0, 50, 7))
def test_joining_mid_scroll(text: str, gap: int, start: int) -> None:
    """After (re)connecting, the text may be anywhere in its scroll.

    It settles on the full text, started at the gap, after a few changes.
    """
    display = DisplayText()
    shown = feed_all(display, scroll_frames(text, gap=gap, start=start, count=150))
    assert shown[-1] == " ".join(text.split())
    assert len(shown) <= 4


@pytest.mark.parametrize("gap", [4, 20])
@pytest.mark.parametrize("cut", [1, 10, 20, 30, 38])
def test_other_text_after_a_scroll(gap: int, cut: int) -> None:
    display = DisplayText()
    first = scroll_frames("First text that scrolls", gap=gap)
    feed_all(display, [*first, *first[:cut], "DVD"])
    assert display.text == "DVD"
    feed_all(display, scroll_frames("Second, other long text", gap=gap))
    assert display.text == "Second, other long text"
