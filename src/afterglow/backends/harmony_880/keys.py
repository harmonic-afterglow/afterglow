"""The physical keys of the 880 and its relatives: which scan code each one sends.

A project names keys the way every Harmony remote's software does - `VolumeUp`,
`DirectionLeft`, `Number7`. The configuration binds them by scan code: a context or a
page binds key `0x80 | scan`. The 880, the 885 and the 880 Pro share one keyboard matrix,
but not what is printed on it: the 885 has the four colour keys, the 880 two arrows where
two of them are, and the 880 Pro Sound and Picture and a mute key in another place. The 785
and the 720 have a matrix of their own, with three keys on each side of the screen instead
of four, and the 720 lacks the colour keys. So a code is read with the remote's own table, by
its skin.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

# The keys that are the same on the 880, the 885 and the 880 Pro.
_SHARED = {
    "Activities": 0x01, "Off": 0x02, "Help": 0x03, "Device": 0x0A, "ScreenPrev": 0x0C,
    "VolumeUp": 0x0D, "DirectionLeft": 0x0E, "VolumeDown": 0x0F, "DirectionUp": 0x10,
    "Menu": 0x11, "Exit": 0x12, "Stop": 0x15, "Record": 0x16, "Rewind": 0x17,
    "SkipBack": 0x18, "Number1": 0x19, "Number4": 0x1A, "Number8": 0x1B, "Number7": 0x1D,
    "NumberPlus": 0x1F, "Number0": 0x20, "Select": 0x21, "DirectionDown": 0x22,
    "DirectionRight": 0x23, "ChannelDown": 0x24, "ChannelUp": 0x25, "Media": 0x26,
    "Glow": 0x29, "ScreenNext": 0x2B, "Guide": 0x32, "Info": 0x33, "SkipForward": 0x35,
    "FastForward": 0x36, "Pause": 0x37, "Play": 0x38, "Number2": 0x39, "Number3": 0x3A,
    "Number6": 0x3B, "Number5": 0x3D, "Number9": 0x3E, "NumberEnter": 0x3F,
}

# The keys the 785 and the 720 share.
_SLIM = {
    "DownArrow": 0x01, "Exit": 0x02, "ChannelUp": 0x03, "ChannelDown": 0x04,
    "DirectionLeft": 0x05, "VolumeUp": 0x06, "DirectionUp": 0x07, "DirectionRight": 0x08,
    "DirectionDown": 0x09, "VolumeDown": 0x0A, "Select": 0x0B, "Number2": 0x11,
    "Number1": 0x12, "Number6": 0x13, "Number3": 0x14, "SkipBack": 0x15, "Stop": 0x16,
    "SkipForward": 0x17, "Play": 0x18, "VolumeMute": 0x19, "PrevChannel": 0x1B,
    "ScreenNext": 0x21, "Menu": 0x22, "Info": 0x23, "UpArrow": 0x24, "Number8": 0x25,
    "NumberPlus": 0x26, "Number0": 0x27, "NumberEnter": 0x28, "Number7": 0x29,
    "Number4": 0x2A, "Number5": 0x2B, "Number9": 0x2C, "Rewind": 0x2D, "Record": 0x2E,
    "FastForward": 0x2F, "Pause": 0x30, "Activities": 0x35, "Help": 0x36, "Device": 0x37,
    "Off": 0x38, "ScreenPrev": 0x3D, "Guide": 0x3E,
}

# The keys the remote's own flow uses, which no device command is bound to.
FLOW = ("Activities", "Off", "Help", "Device", "ScreenPrev", "ScreenNext", "Media", "Glow",
        "Sound", "Picture")


def code(scan: int) -> int:
    """The key code a context or a page binds a scan code by."""
    return 0x80 | scan


@dataclass(frozen=True)
class Keypad:
    """One remote's keys: its name and its scan code by key name, and the keys beside its
    screen in the order a page fills its cells - left then right, row by row - with how
    high a row of the page is; and the architecture its configurations are."""

    name: str
    scans: dict[str, int]
    screen_keys: tuple[int, ...] = (0x05, 0x2D, 0x06, 0x2E, 0x07, 0x30, 0x08, 0x2C)
    row_height: int = 32
    arch: int = 8

    @cached_property
    def screen_codes(self) -> tuple[int, ...]:
        """The key codes of the keys beside the screen, cell by cell."""
        return tuple(map(code, self.screen_keys))

    @cached_property
    def cells(self) -> dict[int, int]:
        """Where each key beside the screen puts its label: its cell, by key code."""
        return {key_code: cell for cell, key_code in enumerate(self.screen_codes)}

    @property
    def answers(self) -> tuple[int, int]:
        """The codes of Help's Yes and No: the two keys beside the last row."""
        return self.screen_codes[-2:]

    def by_name(self, name: str) -> int | None:
        """The key code of a named key, or None for a key this remote does not have."""
        scan = self.scans.get(name)
        return None if scan is None else code(scan)

    def name_of(self, key_code: int) -> str | None:
        """The key a row binds by ``key_code``; None for a code that is no named key: a
        key beside the screen, a key released, an event."""
        if not key_code & 0x80:
            return None
        return next((name for name, scan in self.scans.items()
                     if scan == key_code & 0x7F), None)

    @property
    def command_keys(self) -> tuple[str, ...]:
        """The keys a device's command can be on."""
        return tuple(name for name in self.scans if name not in FLOW)


_EIGHT_EIGHTY = {**_SHARED, "VolumeMute": 0x0B, "PrevChannel": 0x28, "UpArrow": 0x14,
                 "DownArrow": 0x34}
_COLOURS = {**_SHARED, "VolumeMute": 0x0B, "PrevChannel": 0x28, "Green": 0x13, "Red": 0x14,
            "Blue": 0x34, "Yellow": 0x3C}
_THREE_ROWS = {"screen_keys": (0x39, 0x33, 0x3A, 0x31, 0x3B, 0x34), "row_height": 42}
SKINS = {
    15: Keypad("Harmony 880", _EIGHT_EIGHTY),
    17: Keypad("Harmony 885", _COLOURS),
    19: Keypad("Harmony 890", _EIGHT_EIGHTY, arch=10),
    23: Keypad("Harmony 895", _COLOURS, arch=10),
    39: Keypad("Harmony 880 Pro", {
        **_SHARED, "Sound": 0x0B, "Picture": 0x28, "DownArrow": 0x13, "VolumeMute": 0x14,
        "PrevChannel": 0x34, "UpArrow": 0x3C}),
    44: Keypad("Harmony 720", dict(_SLIM), **_THREE_ROWS),
    45: Keypad("Harmony 785", {
        **_SLIM, "Red": 0x1A, "Green": 0x3F, "Yellow": 0x1C, "Blue": 0x0C}, **_THREE_ROWS),
}
