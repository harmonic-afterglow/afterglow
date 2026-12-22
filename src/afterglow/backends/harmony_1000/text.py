"""Laying text out as a Harmony 1000 draws it: lines broken and placed before the remote
sees them.

The remote draws a label's stored lines at their stored places and lays nothing out itself
(docs/harmony_1000/text.md), so whoever writes a configuration breaks every label into
lines and places them. These rules are read off the 1,365 labels of a configuration
Logitech's server wrote:

- a label is broken at spaces and where a lower-case letter meets an upper-case one
  ("InputHdmi1" -> "Input", "Hdmi1") or a letter meets a digit, and pieces are put back on a line while they fit
  the box less 2 pixels, joined as they were (a space, or nothing between "Mode" and
  "Up"); a word too long for a line is cut to fit with "..";
- a line is the font's size high, and there are as many as the box holds;
- lines are centred in the box across, and down by default; a title sits at the top of
  its box; on an icon tile (an activity's or a device's) the last line sits on the box's
  bottom edge and the lines stack upwards, and are stored last line first; a tile has two
  lines at most, under its picture.

Widths are PrimaSans BT's, the remote's font, from the scaffold's `metrics.json` (made by
tools/harmony_1000_scaffold.py from the firmware's font files).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

ELLIPSIS = ".."
MARGIN = 2                     # a line fills its box less this much
CENTRE, TOP, BOTTOM_UP = "centre", "top", "bottom-up"


class Metrics:
    """PrimaSans BT's widths, regular and bold, at 9 to 24 pixels."""

    def __init__(self, data: dict):
        self.font = data["font"]
        characters = data["characters"]
        self.tables = {key: dict(zip(characters, widths))
                       for key, widths in data["widths"].items()}
        self.characters = set(characters)

    @classmethod
    def load(cls, path: Path) -> "Metrics":
        return cls(json.loads(Path(path).read_text("utf-8")))

    def width(self, text: str, size: int, bold: bool) -> int:
        table = self.tables.get(f"{1 if bold else 0}/{size}")
        if table is None:
            raise ValueError(f"no widths for {self.font} at {size} pixels")
        fallback = table.get("?", size // 2)
        return sum(table.get(c, fallback) for c in text)

    def missing(self, text: str) -> set[str]:
        """Characters of `text` the remote's font does not have (it draws a box)."""
        return {c for c in text if c not in self.characters and c not in "\n"}


@dataclass
class Box:
    x: int
    y: int
    width: int
    height: int


def pieces(line: str) -> list[tuple[str, str]]:
    """A line's breakable pieces, each with what joined it to the one before: a space, or
    nothing where a lower-case letter met an upper-case one."""
    out = []
    for word in (w for w in re.split(r"[ _]+", line) if w):
        parts = re.split(r"(?<=[a-z\u00df-\u00ff])(?=[A-Z\u00c0-\u00de])"
                         r"|(?<=[A-Za-z\u00c0-\u00ff])(?=[0-9])", word)
        for index, part in enumerate(parts):
            out.append((part, "" if index else (" " if out else "")))
    return out


def cut(word: str, room: int, width) -> str:
    """`word` cut to fit `room` with an ellipsis."""
    for end in range(len(word) - 1, 0, -1):
        candidate = word[:end] + ELLIPSIS
        if width(candidate) <= room:
            return candidate
    return word[:1] + ELLIPSIS


def wrap(text: str, room: int, most: int, width) -> list[str]:
    """`text` broken into at most `most` lines no wider than `room`; a line break in the
    text always breaks."""
    lines = []
    for paragraph in text.replace("\\n", "\n").split("\n"):
        line = ""
        for part, joint in pieces(paragraph.strip()):
            if line and width(line + joint + part) <= room:
                line += joint + part
                continue
            if line:
                lines.append(line)
            line = part if width(part) <= room else cut(part, room, width)
        lines.append(line)
    while len(lines) > 1 and not lines[-1]:
        lines.pop()
    if len(lines) > most:
        lines = lines[:most]
        if width(lines[-1] + ELLIPSIS) > room:
            lines[-1] = cut(lines[-1], room, width)
        else:
            lines[-1] += ELLIPSIS
    return lines


def layout(metrics: Metrics, text: str, box: Box, size: int, bold: bool,
           place: str = CENTRE, most: int | None = None
           ) -> tuple[list[str], list[int], list[int]]:
    """(lines, x of each, baseline y of each), in the order the remote stores them; at
    most `most` lines, or as many as the box holds."""
    def width(s):
        return metrics.width(s, size, bold)
    most = min(most or 99, max(1, box.height // size))
    lines = wrap(text, box.width - MARGIN, most, width)
    xs = [box.x + (box.width - width(line)) // 2 for line in lines]
    count = len(lines)
    if place == BOTTOM_UP:
        bottom = box.y + box.height
        ys = [bottom - (count - 1 - i) * size for i in range(count)]
        return lines[::-1], xs[::-1], ys[::-1]
    first = box.y + size if place == TOP else box.y + (box.height - count * size) // 2 + size
    return lines, xs, [first + i * size for i in range(count)]
