"""The physical keys of the 880, the 885 and the 880 Pro: which scan code each one sends.

A project names keys the way every Harmony remote's software does - `VolumeUp`,
`DirectionLeft`, `Number7`. The configuration binds them by scan code: a context or a
page binds key `0x80 | scan`. The three remotes share one keyboard matrix, but not what
is printed on it: the 885 has the four colour keys, the 880 two arrows where two of them
are, and the 880 Pro Sound and Picture and a mute key in another place. So a code is read
with the remote's own table, by its skin.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

from dataclasses import dataclass

# The keys that are the same on all three.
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

# The keys the remote's own flow uses, which no device command is bound to.
FLOW = ("Activities", "Off", "Help", "Device", "ScreenPrev", "ScreenNext", "Media", "Glow",
        "Sound", "Picture")

# The eight keys beside the screen, in the order a page fills its cells: left then right,
# row by row.
SCREEN_KEYS = (0x05, 0x2D, 0x06, 0x2E, 0x07, 0x30, 0x08, 0x2C)


def code(scan: int) -> int:
    """The key code a context or a page binds a scan code by."""
    return 0x80 | scan


# Where each key beside the screen puts its label: its cell, by key code.
CELLS = {code(scan): cell for cell, scan in enumerate(SCREEN_KEYS)}


@dataclass(frozen=True)
class Keypad:
    """One remote's keys: its name and its scan code by key name."""

    name: str
    scans: dict[str, int]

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


SKINS = {
    15: Keypad("Harmony 880", {
        **_SHARED, "VolumeMute": 0x0B, "PrevChannel": 0x28, "UpArrow": 0x14,
        "DownArrow": 0x34}),
    17: Keypad("Harmony 885", {
        **_SHARED, "VolumeMute": 0x0B, "PrevChannel": 0x28, "Green": 0x13, "Red": 0x14,
        "Blue": 0x34, "Yellow": 0x3C}),
    39: Keypad("Harmony 880 Pro", {
        **_SHARED, "Sound": 0x0B, "Picture": 0x28, "DownArrow": 0x13, "VolumeMute": 0x14,
        "PrevChannel": 0x34, "UpArrow": 0x3C}),
}
