"""The Harmony 688's keys: the code each raises, and the name Logitech's software gave it.

A device page's key table is in the order of `DEVICE_KEYS`, the order Logitech's software
wrote it in every 688 configuration seen; the help pictures that say what each key does are
in the order of `PICTURES`. A 670 is another keypad and has its own codes.

Format reference: docs/harmony_688/platform.md
"""
from __future__ import annotations

# (code, the key's name on its help picture, the key a project binds a command to)
DEVICE_KEYS = (
    (0x83, "Up", "DirectionUp"),
    (0x96, "Down", "DirectionDown"),
    (0xB9, "Left", "DirectionLeft"),
    (0xBC, "Right", "DirectionRight"),
    (0x8F, "OK", "Select"),
    (0xAE, "Exit", "Exit"),
    (0x92, "Info", "Info"),
    (0xB4, "Menu", "Menu"),
    (0x98, "Guide", "Guide"),
    (0xBA, "Volume Up", "VolumeUp"),
    (0x90, "Volume Down", "VolumeDown"),
    (0x84, "Mute", "VolumeMute"),
    (0x86, "Channel Up", "ChannelUp"),
    (0x8C, "Channel Down", "ChannelDown"),
    (0x9F, "Prev", "PrevChannel"),
    (0xA9, "0", "Number0"),
    (0xA2, "1", "Number1"),
    (0xA1, "2", "Number2"),
    (0xB0, "3", "Number3"),
    (0xA8, "4", "Number4"),
    (0xA7, "5", "Number5"),
    (0x9E, "6", "Number6"),
    (0xA0, "7", "Number7"),
    (0x9A, "8", "Number8"),
    (0xA4, "9", "Number9"),
)
PICTURES = ("VolumeMute", *(f"Number{n}" for n in range(10)), "DirectionUp", "DirectionDown",
            "DirectionLeft", "DirectionRight", "Select", "Exit", "Info", "Menu", "Guide",
            "VolumeUp", "VolumeDown", "ChannelUp", "ChannelDown", "PrevChannel")
ACTIVITY_PICTURES = (*(f"Number{n}" for n in range(10)), "VolumeMute", "ChannelUp",
                     "ChannelDown", "PrevChannel", "DirectionUp", "DirectionDown",
                     "DirectionLeft", "DirectionRight", "Select", "Exit", "Info", "Menu",
                     "Guide", "VolumeUp", "VolumeDown")
DIGITS = tuple(f"Number{n}" for n in range(10))

HELP, DEVICES, MAP = 0xBD, 0xAC, 0xFD     # Help, Devices, and a device page's key map
