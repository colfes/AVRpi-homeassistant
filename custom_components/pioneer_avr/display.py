"""Front-panel text, reassembled from what the receiver reports.

The receiver reports its 14-character front display (``FL``) as it changes.
Long text, such as "artist - title" on a network source, scrolls through
the display one character at a time, so a sensor fed with the raw frames
would change state twice a second. ``DisplayText`` turns that into stable
text:

* a frame that is the previous one moved left by up to three characters
  continues a scroll; its new characters are appended. aiopioneer strips
  the spaces at both ends of a frame, so the gap between the end of the
  text and its next pass shows up as frames that shrink, go blank and grow
  again; once a scroll is under way, those continue it too;
  A frame that is the previous one with a character more at the end or
  less at the start is a scroll step however short it is;
* once the scroll shows its first frame again, the text is complete and
  replaces the first frame as ``text``. If the text was first seen halfway
  through a scroll (just after connecting), it is turned to start after the
  widest gap, which is normally where the receiver starts it;
* any other frame is new text and is shown at once, unless it is a part of
  the text already known (the scroll resuming after something flashed);
* short messages that flash up while turning the volume or muting are
  ignored; those have entities of their own.

Whitespace is collapsed in the result. No Home Assistant imports.
"""

from __future__ import annotations

import re
from collections import deque
from typing import Final

#: Largest step between two scroll frames, in characters.
MAX_SHIFT: Final = 3
#: Characters two frames must share to start treating them as a scroll.
MIN_OVERLAP: Final = 6
#: Characters on the display; scroll frames fill it (minus stripped spaces).
DISPLAY_WIDTH: Final = 14
#: Give up looking for the end of a scroll after this many characters.
MAX_TEXT: Final = 255
#: Stands for a gap that scrolled through the display (blank frames).
GAP: Final = " " * DISPLAY_WIDTH
#: Narrower runs of spaces are not taken for the gap between two passes.
MIN_GAP: Final = 3
#: Frames kept for the diagnostics download.
RECENT_FRAMES: Final = 30

_TRANSIENT: Final = re.compile(r"\bVOL\b.*dB|^MUTE(?: ON| OFF)?$|^-?\d+(?:\.\d)?\s?dB$", re.I)


def _tidy(text: str) -> str:
    """Collapse runs of whitespace and trim."""
    return " ".join(text.split())


def scroll_tail(previous: str, frame: str, min_overlap: int = MIN_OVERLAP) -> str | None:
    """Return what ``frame`` adds if it continues scrolling ``previous``, else None.

    ``min_overlap`` is how many characters the two must share.
    """
    for shift in range(MAX_SHIFT + 1):  # 0: ``previous`` had lost a leading space
        overlap = previous[shift:].lstrip()  # spaces moving in from the left vanish
        if len(overlap) < min_overlap or not frame.startswith(overlap) or frame == previous:
            continue
        if overlap:
            return frame[len(overlap) :]
        # Nothing shared: the text scrolled out and starts coming back in,
        # a character or two at a time; the gap lies in between.
        if len(frame) <= 2:
            return GAP + frame
    if frame and frame == previous[1:].lstrip():
        return ""  # one character scrolled out, none in (end of the text)
    if previous and frame[:-1] == previous:
        return frame[-1]  # one character scrolled in (start of the text)
    return None


def _start_after_gap(cycle: str) -> str:
    """Turn one pass of scrolling text to start after its widest gap of spaces.

    Unchanged unless one gap is clearly the widest. The pass is circular: its
    end runs on into its start.
    """
    widths = sorted(((len(gap[0]), gap) for gap in re.finditer(r"\s+", cycle)), key=lambda w: w[0])
    if (
        not widths
        or widths[-1][0] < MIN_GAP
        or (len(widths) > 1 and widths[-2][0] == widths[-1][0])
    ):
        return cycle
    widest = widths[-1][1]
    return cycle[widest.end() :] + cycle[: widest.start()]


class DisplayText:
    """Stable text of the front display; feed it every reported frame."""

    def __init__(self) -> None:
        """Start with nothing shown."""
        self.text: str | None = None
        self.recent: deque[str] = deque(maxlen=RECENT_FRAMES)
        self._frame: str | None = None  # last frame fed (not transient)
        self._first = ""  # first frame of the current text
        self._buffer = ""  # the current text as reassembled so far
        self._scrolling = False  # a scroll step was seen since ``_first``
        self._complete = False  # ``_buffer`` holds one full pass
        self._joined = False  # ``_first`` was the first frame seen, maybe mid-scroll

    def clear(self) -> None:
        """Forget everything (standby, disconnect, other input)."""
        self.text = self._frame = None
        self._first = self._buffer = ""
        self._scrolling = self._complete = self._joined = False

    def feed(self, frame: str | None) -> None:
        """Take the frame the receiver reports now (may repeat the last one)."""
        if frame is None:
            if self._frame is not None or self.text is not None:
                self.clear()
            return
        if frame == self._frame:
            return
        self.recent.append(frame)
        if _TRANSIENT.search(frame) or (not frame.strip() and not self._scrolling):
            return
        frame = frame.strip()
        previous, self._frame = self._frame, frame
        tail = None
        if previous is not None:
            tail = scroll_tail(previous, frame, 0 if self._scrolling else MIN_OVERLAP)
        if tail is None:
            # Until a first pass is complete we may still be mid-scroll.
            self._new_text(frame, joined=previous is None or self._joined)
            return
        self._scrolling = True
        if len(self._first) < MIN_OVERLAP <= len(frame) and not self._complete:
            # Too short to recognise the next pass by (it may occur inside the
            # text): start over from this frame; the start is found at the gap.
            self._first = self._buffer = frame
            self._joined = True
            return
        if not self._complete:
            self._buffer += tail or (GAP if not frame else "")
            self._check_complete()

    def _new_text(self, frame: str, *, joined: bool) -> None:
        if self._complete and len(frame) > DISPLAY_WIDTH - MAX_SHIFT:
            known = _tidy(self._buffer)
            if _tidy(frame) in f"{known} {known}":
                self._scrolling = True
                return  # the known scroll, resuming elsewhere
        self._first = self._buffer = frame
        self._scrolling = self._complete = False
        self._joined = joined
        self.text = _tidy(frame)

    def _check_complete(self) -> None:
        end = self._buffer.find(self._first, 1)  # spaces kept: finds the gap
        if end < 0:
            end = _tidy(self._buffer).find(_tidy(self._first), 1)
            if end > 0:
                self._buffer = _tidy(self._buffer)
        if end > 0:
            self._buffer = self._buffer[:end]
            if self._joined:
                self._buffer = _start_after_gap(self._buffer)
        elif len(self._buffer) <= MAX_TEXT:
            return
        self._complete = True
        self.text = _tidy(self._buffer)[:MAX_TEXT]
