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
    # the keys no Logitech configuration seen binds, read from the remote itself
    # (tools/harmony_688_key_probe.py)
    (0x9B, "Play", "Play"),
    (0xAD, "Pause", "Pause"),
    (0xB3, "Rewind", "Rewind"),
    (0xB6, "Fast Forward", "FastForward"),
    (0xAF, "Stop", "Stop"),
    (0x9C, "Record", "Record"),
    (0xBB, "Skip Back", "SkipBack"),
    (0xBF, "Skip Forward", "SkipForward"),
    (0xB8, "Page Up", "PageUp"),
    (0xB2, "Page Down", "PageDown"),
    (0xA6, "+ *", "NumberPlus"),
    (0xAA, "Enter", "NumberEnter"),
)
LATER = ("Play", "Pause", "Rewind", "FastForward", "Stop", "Record", "SkipBack", "SkipForward",
         "PageUp", "PageDown", "NumberPlus", "NumberEnter")
PICTURES = ("VolumeMute", *(f"Number{n}" for n in range(10)), "DirectionUp", "DirectionDown",
            "DirectionLeft", "DirectionRight", "Select", "Exit", "Info", "Menu", "Guide",
            "VolumeUp", "VolumeDown", "ChannelUp", "ChannelDown", "PrevChannel", *LATER)
ACTIVITY_PICTURES = (*(f"Number{n}" for n in range(10)), "VolumeMute", "ChannelUp",
                     "ChannelDown", "PrevChannel", "DirectionUp", "DirectionDown",
                     "DirectionLeft", "DirectionRight", "Select", "Exit", "Info", "Menu",
                     "Guide", "VolumeUp", "VolumeDown", *LATER)
DIGITS = tuple(f"Number{n}" for n in range(10))

# Help down, Devices, and Help held - a key + 0x40 is it held a second - showing a key map
HELP, DEVICES, MAP = 0xBD, 0xAC, 0xFD
MEDIA = 0x89                              # no key a project names; left unbound

# The activity keys, and the activity types each starts: the first activity of one of its
# types. Logitech's configurations bound WATCH TV to their Watch TV; the rest follow it.
ACTIVITY_KEYS = (
    (0x87, ("VirtualTelevisionN", "VirtualPvr", "VirtualTiVo", "VirtualReplayTV",
            "VirtualMediaCenterTv", "VirtualTeletext")),
    (0x82, ("VirtualMusicServer", "VirtualCdJukebox", "VirtualCdMulti", "VirtualMinidisc",
            "VirtualTape", "VirtualRadioSimple", "VirtualSatelliteMusic",
            "VirtualMediaCenterMusic")),
    (0x88, ("VirtualDvd", "VirtualLaserdisc")),
    (0x81, ("VirtualVcr", "VirtualVcrRecorder", "VirtualMediaCenterVideos",
            "VirtualMediaCenterPictures", "VirtualGameConsole")),
)
