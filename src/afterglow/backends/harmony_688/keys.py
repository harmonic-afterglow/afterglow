"""The keypads of the architecture-7 remotes: the code each key raises, and its name.

The 688 (skin 10), the 676 (skin 12), the 675 (skin 16) and the 670 (skin 50) run the
same firmware and the
same kind of configuration, but each keypad is wired its own way, so the same key raises
another code on each: Mute is `84` on a 688 and `B3` on a 670 or 676. Each keypad below
is the key table Logitech's software wrote for that remote.

A device page's key table is in the order of a keypad's `device_keys`, the order Logitech's
software wrote the 688's in; the help pictures that say what each key does are in the
order of `PICTURES`.

Format reference: docs/harmony_688/platform.md
"""
from __future__ import annotations

from dataclasses import dataclass

# the keys a project binds a command to, in the order a key table is written in
ORDER = ("DirectionUp", "DirectionDown", "DirectionLeft", "DirectionRight", "Select", "Exit",
         "Info", "Menu", "Guide", "VolumeUp", "VolumeDown", "VolumeMute", "ChannelUp",
         "ChannelDown", "PrevChannel", *(f"Number{n}" for n in range(10)))
LATER = ("Play", "Pause", "Rewind", "FastForward", "Stop", "Record", "SkipBack", "SkipForward",
         "PageUp", "PageDown", "NumberPlus", "NumberEnter", "Red", "Green", "Yellow", "Blue")
PICTURES = ("VolumeMute", *(f"Number{n}" for n in range(10)), "DirectionUp", "DirectionDown",
            "DirectionLeft", "DirectionRight", "Select", "Exit", "Info", "Menu", "Guide",
            "VolumeUp", "VolumeDown", "ChannelUp", "ChannelDown", "PrevChannel", *LATER)
ACTIVITY_PICTURES = (*(f"Number{n}" for n in range(10)), "VolumeMute", "ChannelUp",
                     "ChannelDown", "PrevChannel", "DirectionUp", "DirectionDown",
                     "DirectionLeft", "DirectionRight", "Select", "Exit", "Info", "Menu",
                     "Guide", "VolumeUp", "VolumeDown", *LATER)
DIGITS = tuple(f"Number{n}" for n in range(10))

# Help down, Devices, and Help held - a key + 0x40 is it held a second - showing a key map;
# the same on every keypad
HELP, DEVICES, MAP = 0xBD, 0xAC, 0xFD

# what each activity key starts: the first activity of one of these types
TV = ("VirtualTelevisionN", "VirtualPvr", "VirtualTiVo", "VirtualReplayTV",
      "VirtualMediaCenterTv", "VirtualTeletext")
MUSIC = ("VirtualMusicServer", "VirtualCdJukebox", "VirtualCdMulti", "VirtualMinidisc",
         "VirtualTape", "VirtualRadioSimple", "VirtualSatelliteMusic", "VirtualMediaCenterMusic")
DVD = ("VirtualDvd", "VirtualLaserdisc")
VIDEO = ("VirtualVcr", "VirtualVcrRecorder", "VirtualMediaCenterVideos",
         "VirtualMediaCenterPictures", "VirtualGameConsole")


@dataclass(frozen=True)
class Keypad:
    name: str
    # (code, the key's name on its help picture, the key a project binds a command to),
    # in the order a key table is written in
    device_keys: tuple[tuple[int, str, str], ...]
    light: int                # Glow: a tap toggles the backlight, held (+ 0x40) 30 s on
    # (code, the activity types it starts); Logitech bound its Watch TV key, the others
    # follow it
    activity_keys: tuple[tuple[int, tuple[str, ...]], ...]
    # Sound and Picture: each switches a page to its Sound or Picture Mode copy, which
    # keeps the page's keys and lists the device's sound or picture commands
    # None on a remote without them (the 675)
    sound: int | None
    picture: int | None
    # Media: an activity's favorites, listed; None on a remote without the key (the 670)
    media: int | None = None

    def code(self, key_name: str) -> int | None:
        return next((c for c, _b, k in self.device_keys if k == key_name), None)

    def button(self, key_name: str) -> str:
        return next(b for _c, b, k in self.device_keys if k == key_name)

    def mode_key(self, kind: str) -> int | None:
        """The key that shows a page's Sound or Picture page; None without it."""
        return {"sound": self.sound, "picture": self.picture}[kind]

    @property
    def key_names(self) -> frozenset[str]:
        return frozenset(k for _c, _b, k in self.device_keys)


def _keypad(name: str, codes: dict[str, tuple[int, str]], light: int, activity_keys,
            sound: int | None, picture: int | None, media: int | None = None) -> Keypad:
    order = [*ORDER, *LATER]
    return Keypad(name, tuple((codes[k][0], codes[k][1], k) for k in order if k in codes),
                  light, activity_keys, sound, picture, media)


# The digits are the same codes on all four.
_DIGITS = {f"Number{n}": (code, str(n)) for n, code in
           enumerate((0xA9, 0xA2, 0xA1, 0xB0, 0xA8, 0xA7, 0x9E, 0xA0, 0x9A, 0xA4))}

# Read from two 688 configurations' key-map pictures, which name each key and the command
# it sends; the keys none of them binds from a 688 itself, with a configuration binding
# every code to a screen naming it (tools/harmony_688_key_probe.py).
H688 = _keypad("688", {
    "DirectionUp": (0x83, "Up"), "DirectionDown": (0x96, "Down"),
    "DirectionLeft": (0xB9, "Left"), "DirectionRight": (0xBC, "Right"),
    "Select": (0x8F, "OK"), "Exit": (0xAE, "Exit"), "Info": (0x92, "Info"),
    "Menu": (0xB4, "Menu"), "Guide": (0x98, "Guide"),
    "VolumeUp": (0xBA, "Volume Up"), "VolumeDown": (0x90, "Volume Down"),
    "VolumeMute": (0x84, "Mute"), "ChannelUp": (0x86, "Channel Up"),
    "ChannelDown": (0x8C, "Channel Down"), "PrevChannel": (0x9F, "Prev"), **_DIGITS,
    "Play": (0x9B, "Play"), "Pause": (0xAD, "Pause"), "Rewind": (0xB3, "Rewind"),
    "FastForward": (0xB6, "Fast Forward"), "Stop": (0xAF, "Stop"),
    "Record": (0x9C, "Record"), "SkipBack": (0xBB, "Skip Back"),
    "SkipForward": (0xBF, "Skip Forward"), "PageUp": (0xB8, "Page Up"),
    "PageDown": (0xB2, "Page Down"), "NumberPlus": (0xA6, "+ *"),
    "NumberEnter": (0xAA, "Enter"),
}, 0x95, ((0x87, TV), (0x82, MUSIC), (0x88, DVD), (0x81, VIDEO)), 0x8A, 0xA5, 0x89)

# Read from Logitech's 670 configuration of 2025: each key-map picture names a key and its
# command, and a page's keys and pictures are in the same order, which with the keys that
# send the same signal names every code. Its + and E keys no configuration seen binds;
# its activity keys are taken to be the 676's, unread on a 670 itself.
H670 = _keypad("670", {
    "DirectionUp": (0x8F, "Up"), "DirectionDown": (0x95, "Down"),
    "DirectionLeft": (0x90, "Left"), "DirectionRight": (0x8C, "Right"),
    "Select": (0x96, "OK"), "Exit": (0x89, "Exit"), "Info": (0xA5, "Info"),
    "Menu": (0x8A, "Menu"), "Guide": (0xB8, "Guide"),
    "VolumeUp": (0xAE, "Volume Up"), "VolumeDown": (0x9C, "Volume Down"),
    "VolumeMute": (0xB3, "Mute"), "ChannelUp": (0xAF, "Channel Up"),
    "ChannelDown": (0xB6, "Channel Down"), "PrevChannel": (0x9B, "Prev"), **_DIGITS,
    "Play": (0x92, "Play"), "Pause": (0xBC, "Pause"), "Rewind": (0xB4, "Rewind"),
    "FastForward": (0x98, "Fast Forward"), "Stop": (0xB9, "Stop"),
    "Record": (0xBA, "Record"), "SkipBack": (0xBB, "Skip Back"),
    "SkipForward": (0xBF, "Skip Forward"), "PageUp": (0x86, "Up Arrow"),
    "PageDown": (0x83, "Down Arrow"),
}, 0xAD, ((0x82, TV), (0x88, MUSIC), (0x81, (*DVD, *VIDEO))), 0x84, 0x9F)

# Read the same way from Logitech's 676 configuration of 2026; its + key and its Page keys
# (A and B), which no configuration seen binds, from a 676 itself with the key probe. Its
# activity keys are round, each with a picture: Blue a disc (81), Green a television (82,
# the one Logitech's binds), Red a note (88); Purple, a star, is More.
H676 = _keypad("676", {
    "DirectionUp": (0x8F, "Up"), "DirectionDown": (0x95, "Down"),
    "DirectionLeft": (0x90, "Left"), "DirectionRight": (0x8C, "Right"),
    "Select": (0x96, "OK"), "Exit": (0xB9, "Exit"), "Info": (0x92, "Info"),
    "Menu": (0xB4, "Menu"), "Guide": (0x98, "Guide"),
    "VolumeUp": (0xAE, "Volume Up"), "VolumeDown": (0x9C, "Volume Down"),
    "VolumeMute": (0xB3, "Mute"), "ChannelUp": (0xAF, "Channel Up"),
    "ChannelDown": (0xB6, "Channel Down"), "PrevChannel": (0x9B, "Prev"), **_DIGITS,
    "Play": (0xB8, "Play"), "Pause": (0x89, "Pause"), "Rewind": (0x83, "Rewind"),
    "FastForward": (0x86, "Fast Forward"), "Stop": (0xA5, "Stop"),
    "Record": (0x8A, "Record"), "SkipBack": (0x84, "Skip Back"),
    "SkipForward": (0x9F, "Skip Forward"), "PageUp": (0xBB, "A"), "PageDown": (0xBF, "B"),
    "NumberPlus": (0xA6, "+"), "NumberEnter": (0xAA, "E"),
}, 0xAD, ((0x82, TV), (0x88, MUSIC), (0x81, (*DVD, *VIDEO))), 0xBA, 0xBC, 0xB2)

# The 675 is the 676's body printed otherwise: around OK, Exit and Info where the 676 has
# Sound and Picture, Menu and Guide where it has Exit and Info, red and blue where it has
# Menu and Guide, green and yellow where it has A and B (Page); Prev is Back. A key's code
# is its place on the board, so each is the 676's key in its place - taken from the 676,
# not read from a 675 yet. It has no Sound, Picture or Page keys.
H675 = _keypad("675", {
    **{key: H676.device_keys[[k for _c, _b, k in H676.device_keys].index(key)][:2]
       for key in ("DirectionUp", "DirectionDown", "DirectionLeft", "DirectionRight",
                   "Select", "VolumeUp", "VolumeDown", "VolumeMute", "ChannelUp",
                   "ChannelDown", *DIGITS, "Play", "Pause", "Rewind", "FastForward",
                   "Stop", "Record", "SkipBack", "SkipForward", "NumberPlus",
                   "NumberEnter")},
    "Exit": (H676.sound, "Exit"), "Info": (H676.picture, "Info"),
    "Menu": (H676.code("Exit"), "Menu"), "Guide": (H676.code("Info"), "Guide"),
    "Red": (H676.code("Menu"), "Red"), "Blue": (H676.code("Guide"), "Blue"),
    "Green": (H676.code("PageUp"), "Green"), "Yellow": (H676.code("PageDown"), "Yellow"),
    "PrevChannel": (H676.code("PrevChannel"), "Back"),
}, H676.light, H676.activity_keys, None, None, H676.media)

KEYPADS = {"688": H688, "676": H676, "675": H675, "670": H670}
SKINS = {10: H688, 12: H676, 16: H675, 50: H670}

# the 688's, as the rest of the backend has always named them
DEVICE_KEYS = H688.device_keys
ACTIVITY_KEYS = H688.activity_keys
