"""One representative project per remote, made here, so a test can take every remote in
the picker through the same household instead of the two-device one each backend file
writes for itself.

The household is what a real one has: three devices - one with codes typed into the
command editor's hexadecimal cells, one with typed protocol values, one with a learned
recording and a command its owner renamed - and three activities with power plans,
inputs, screen buttons, favourites and keys of their own. What a remote cannot hold is
left out by what its profile offers (its hard keys, its activity pages), never by a list
of remote names here.

``project_for(remote, skin)`` gives a fresh copy each call; nothing in it depends on
files outside the repository.
"""
from __future__ import annotations

from copy import deepcopy

from afterglow import device_json, ir_signal, remotes

SCHEMA = "afterglow-project-device/1"

# A recording no decoder names: uneven marks and spaces, as a learned code from an odd
# appliance is. Every value a multiple of 10 us so no remote's resolution moves it far.
RECORDING = [3400, -1700, 430, -1290, 430, -430, 430, -430, 430, -1290, 430, -1290,
             430, -430, 860, -430, 430, -1290, 430, -430, 860, -860, 430, -1290,
             430, -430, 430, -1290, 430, -30000]


def _keyed(profile, wanted: dict) -> dict:
    """``{command: key}`` for the keys this remote has."""
    keys = set(profile.hard_keys)
    return {command: key for command, key in wanted.items() if key in keys}


def television(profile) -> dict:
    """Codes typed into the editor's hexadecimal cells (address 04, command per row)."""
    names = ["PowerOn", "PowerOff", "InputHdmi1", "InputHdmi2", "VolumeUp", "VolumeDown",
             "Mute", "ChannelUp", "ChannelDown", "Guide", "Menu", "Select", "Exit",
             "DirectionUp", "DirectionDown", "Info",
             "0", "1", "2", "3", "4", "5", "6", "7", "8", "9"]
    signals = {name: ir_signal.protocol_signal("nec1", {"address": 0, "command": 0})
               for name in names}
    cells = {name: ("04", f"{number + 0x10:02X}") for number, name in enumerate(names)}
    keys = _keyed(profile, {
        "ChannelUp": "ChannelUp", "ChannelDown": "ChannelDown", "Guide": "Guide",
        "Menu": "Menu", "Select": "Select", "Exit": "Exit", "Info": "Info",
        "DirectionUp": "DirectionUp", "DirectionDown": "DirectionDown",
        **{str(n): f"Number{n}" for n in range(10)}})
    rows = [[name, name, *cells[name], keys.get(name)] for name in names]
    return {"schema": SCHEMA, "id": "tv", "label": "Living Room TV", "type": "Television",
            "mfr": "Synthetic", "model": "TV-1",
            "signals": device_json.update_signal_fields(signals, rows),
            "commands": rows,
            "power_on_cmd": "PowerOn", "power_off_cmd": "PowerOff", "power_delay": 4000,
            "inputs": [["HDMI 1", "InputHdmi1"], ["HDMI 2", "InputHdmi2"]]}


def receiver(profile) -> dict:
    """Typed protocol values, as a library or an archive gives them."""
    codes = {"PowerToggle": 0x15, "VolumeUp": 0x12, "VolumeDown": 0x13, "Mute": 0x14,
             "InputCd": 0x25, "InputTv": 0x26, "InputGame": 0x27}
    keys = _keyed(profile, {"VolumeUp": "VolumeUp", "VolumeDown": "VolumeDown",
                            "Mute": "VolumeMute"})
    return {"schema": SCHEMA, "id": "amp", "label": "AV Receiver", "type": "Amplifier",
            "mfr": "Synthetic", "model": "AVR-2",
            "signals": {name: ir_signal.protocol_signal("sony12", {"code": code})
                        for name, code in codes.items()},
            "commands": [[name, name, "", "", keys.get(name)] for name in codes],
            "power_cmd": "PowerToggle", "power_delay": 2000,
            "inputs": [["CD", "InputCd"], ["TV", "InputTv"], ["Game", "InputGame"]]}


def player(profile) -> dict:
    """A learned recording, and a command its owner renamed ("Popcorn" sends what the
    remote it was learned from called Eject)."""
    codes = {"PowerToggle": 0x0C, "Play": 0x35, "Pause": 0x30, "Stop": 0x36,
             "Rewind": 0x32, "FastForward": 0x34, "Popcorn": 0x2D}
    signals = {name: ir_signal.protocol_signal("rc5-13", {"code": 0x1400 | code})
               for name, code in codes.items()}
    signals["Subtitle"] = ir_signal.waveform(RECORDING, carrier_hz=36000)
    keys = _keyed(profile, {"Play": "Play", "Pause": "Pause", "Stop": "Stop",
                            "Rewind": "Rewind", "FastForward": "FastForward"})
    names = [*codes, "Subtitle"]
    return {"schema": SCHEMA, "id": "bd", "label": "Blu-ray Player", "type": "DvdCd",
            "mfr": "Synthetic", "model": "BD-3",
            "signals": signals,
            "commands": [[name, name, "", "", keys.get(name)] for name in names],
            "power_cmd": "PowerToggle"}


def _has(profile, page: str) -> bool:
    return page in profile.activity_pages


def activities(profile) -> list[dict]:
    keys = set(profile.hard_keys)
    watch = {
        "id": "watch", "label": "Watch TV", "type": "VirtualTelevisionN",
        "display": "tv", "volume": "amp", "control": "tv",
        "power_on_devices": ["tv", "amp"], "power_off_devices": ["bd"],
        "enter": [["input", "tv", "HDMI 1"], ["input", "amp", "TV"]],
    }
    # a name longer than a small screen's title, and a step on the way out
    movie = {
        "id": "movie", "label": "Watch a Movie in the Living Room", "type": "VirtualDvd",
        "display": "tv", "volume": "amp", "control": "bd",
        "power_on_devices": ["tv", "amp", "bd"],
        "enter": [["input", "tv", "HDMI 2"], ["input", "amp", "TV"]],
        "leave": [["command", "bd", "Stop"], ["input", "tv", "HDMI 1"]],
    }
    # the TV left as it is (it may be showing something else), the player switched off
    music = {
        "id": "music", "label": "Listen to Music", "type": "VirtualCdMulti",
        "volume": "amp", "control": "amp",
        "power_on_devices": ["amp"], "power_leave_devices": ["tv"],
        "power_off_devices": ["bd"],
        "enter": [["input", "amp", "CD"]],
    }
    if _has(profile, "screen_buttons"):
        watch["soft_buttons"] = [["Guide", "tv", "Guide"],
                                 {"label": "Movie Night", "macro": [
                                     ["command", "tv", "Menu"], ["delay", "tv", 500],
                                     ["command", "tv", "Select"]]}]
        movie["soft_buttons"] = [["Popcorn", "bd", "Popcorn"], ["Subtitle", "bd", "Subtitle"]]
    if _has(profile, "favourites"):
        watch["image_buttons"] = [["BBC One", "channel", 101, None],
                                  ["News", "channel", 231, None]]
    if _has(profile, "hard_buttons"):
        if "Info" in keys:
            watch["hard_macros"] = {"Info": [["command", "tv", "Info"],
                                             ["command", "tv", "Exit"]]}
        if "Guide" in keys:
            movie["hard_macros"] = {"Guide": [["command", "bd", "Popcorn"]]}
    return [watch, movie, music]


def settings(profile, skin=None) -> dict:
    """The remote's own settings, each away from its default where the profile offers a
    choice: a second language, the other clock, the backlight's timeout halved."""
    out = {"remote": profile.id}
    if skin is not None and skin != profile.skin:
        out["skin"] = skin
    if len(profile.languages) > 1:
        out["locale"] = profile.languages[1][1]
    if "owner" in profile.settings_fields:
        out.update(first_name="Test", last_name="Owner")
    for key, preference in profile.preferences.items():
        if not isinstance(preference, dict) or "default" not in preference:
            continue
        choices = [value for _label, value in preference.get("choices") or []]
        if choices:
            out[key] = next(value for value in choices if value != preference["default"])
        elif str(preference["default"]).isdigit():
            out[key] = str(int(preference["default"]) // 2)
    return out


def project_for(remote: str, skin=None) -> dict:
    """The household, for ``remote`` (a profile id) and one of its skins."""
    profile = remotes.get(remote)
    project = {"devices": [television(profile), receiver(profile), player(profile)],
               "activities": activities(profile),
               "power_off_all": ["tv", "amp", "bd"],
               "settings": settings(profile, skin)}
    return deepcopy(project)


def picker() -> list[tuple[str, int]]:
    """Every remote the picker offers that can be built, with each of its skins: one
    entry per skin, as the picker lists them."""
    return [(profile.id, skin) for profile in remotes.load_all()
            if profile.buildable for skin in profile.skins]
