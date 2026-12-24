"""How big a Harmony 1000 configuration may be, and the counts its firmware caps.

(Not `afterglow/limits.py`, the shared rows and refusal this fills for the 1000.)

Nothing on the remote checks a configuration before the old one is erased (client_mgr's
writeAppConfig deletes it first), so a build judges these, and only a build: nothing is
checked while a project is edited. The numbers are the profile's (`limits` in
library/remotes/harmony-1000/profile.json); this says how each is measured.

`counts(project, profile)`, from the project alone and cheap: `afterglow.limits.Limit`
rows (the backend's `limits()`) for the devices, the activities, each device's commands
and each delay. The remote sends device, command and delay as one byte each (rcsCore
SendIRCommand, SendDelayCommand); the builder holds 60 activities. A build refuses a
project past any of them (limits.check), naming each place.

`space_used(payload)`, from the built jar, is what the space bar shows and what a build,
a save and a write are judged by (space.py; the profile's `space`):
- memory - the screen program's fixed 10 MB Java heap keeps the setup and up to 50
  screens: the bytes of the 50 largest `data/menu/*.bin` plus `data/userconfiguration.bin`.
- unpacked - the jar, plus what the remote unpacks beside it (SsIr, SsRf, every sound and
  picture), in whole 1 KiB clusters.

`pictures(payload, profile)`: every picture is decoded into RAM at start: their pixels. No
end of it is known, so past what is known to work the build says so and goes on.

Research: afterglow-research/1000-limits-2026-12-14.md
"""
from __future__ import annotations

import io
import math
import struct
import zipfile

from ...i18n import tr, trn
from ...limits import Limit, device as device_place

MENU_FOLDER = "data/menu/"
SETUP = "data/userconfiguration.bin"
CACHED_SCREENS = 50                       # context.MenuContext: LRUMap(50)
UNPACKED = ("data/SsIr.bin", "data/SsRf.bin")
UNPACKED_FOLDERS = ("sound/", "image/")   # CONFIG_XDLIST "sound/* image/*"
BLOCK = 1024                              # ETFS keeps a file in whole 1 KiB clusters
FULL_SCREEN = 320 * 240
POWER_DELAY_DEFAULT = 1500                # devices.POWER_DELAY_DEFAULT


def _numbers(profile) -> dict:
    found = getattr(profile, "limits", None)
    if not found:
        raise ValueError("the Harmony 1000 profile names no limits")
    return found


# -- counts, from the project -----------------------------------------------

def _delays(steps):
    """The delays of project steps: {"delay_ms": n} and ["delay", device, ms]."""
    for step in steps or []:
        if isinstance(step, dict) and "delay_ms" in step:
            yield int(step["delay_ms"] or 0)
        elif isinstance(step, (list, tuple)) and len(step) > 2 and step[0] == "delay":
            yield int(step[2] or 0)


def _own(project: dict, profile) -> list[int]:
    """How many sequences each device takes beside its commands' own: one for every
    command something sends once by itself, one for every hold in a macro (devices.
    Device.once, held). A project that cannot be built says why when it is."""
    from . import activities, devices
    lowered: list = []
    try:
        lowered, _skipped = devices.lower(project, counting=True)
        activities.plan(project, lowered, profile)
    except (LookupError, TypeError, ValueError):
        pass
    own = [len(device.singles) + len(device.holds) for device in lowered]
    return own + [0] * (len(project.get("devices") or []) - len(own))


def _steps(value):
    return value if isinstance(value, list) else []


def counts(project: dict, profile) -> list[Limit]:
    """Every count the remote caps, from the project as it stands (no build): one
    `afterglow.limits.Limit` row per place - the project, each device, each delay."""
    from .activities import _buttons
    numbers = _numbers(profile)
    devices = project.get("devices") or []
    acts = project.get("activities") or []
    out: list[Limit] = []

    def delay(ms, where):
        # the remote counts tenths: what rounds to the maximum is still the maximum
        used = max(0, round(int(ms) / 100)) * 100
        over = used - numbers["delay_ms"]
        out.append(Limit("delay_ms", tr("ms of waiting"), used, numbers["delay_ms"], where,
                         tr("A Harmony 1000 waits at most {most} s at a time; shorten it by "
                            "{over} s.", most=f"{numbers['delay_ms'] / 1000:.1f}",
                            over=f"{max(over, 0) / 1000:.1f}")))

    over = len(devices) - numbers["devices"]
    out.append(Limit("devices", tr("devices"), len(devices), numbers["devices"],
                     tr("The project"),
                     trn("Remove {n} device.", "Remove {n} devices.", max(over, 1))))
    over = len(acts) - numbers["activities"]
    out.append(Limit("activities", tr("activities"), len(acts), numbers["activities"],
                     tr("The project"),
                     trn("Remove {n} activity.", "Remove {n} activities.", max(over, 1))))
    own = _own(project, profile)
    for index, spec in enumerate(devices):
        label = spec.get("label") or f"Device {index + 1}"
        place = device_place(label)
        # one sequence for every signal it carries (devices.lower), and its own
        used = len(spec.get("signals") or {}) + own[index]
        over = used - numbers["commands_per_device"]
        out.append(Limit("commands_per_device", tr("commands"), used,
                         numbers["commands_per_device"], place,
                         trn("Remove {n} command it does not need. One that a start, an input or a "
                             "sequence sends counts twice.",
                             "Remove {n} commands it does not need. One that a start, an input "
                             "or a sequence sends counts twice.", max(over, 1))))
        if spec.get("power_cmd") or spec.get("power_on_cmd"):
            power = spec.get("power_delay")
            delay(POWER_DELAY_DEFAULT if power is None else power,
                  tr('The power-on delay of device "{name}"', name=label))
        if spec.get("press_interkey"):
            delay(spec["press_interkey"],
                  tr('The digit delay of device "{name}"', name=label))
        if spec.get("input_delay"):
            delay(spec["input_delay"],
                  tr('The input delay of device "{name}"', name=label))
        cycle = spec.get("input_cycle") or {}
        if cycle.get("delay_ms"):
            delay(cycle["delay_ms"],
                  tr('The input stepping delay of device "{name}"', name=label))
        nested = [_steps(spec.get("power_off_steps"))]
        nested += [_steps(entry[1]) for entry in spec.get("inputs") or []
                   if isinstance(entry, (list, tuple)) and len(entry) > 1]
        nested += [_steps(cycle.get(key)) for key in ("next", "previous", "start", "finish")]
        for steps in nested:
            for ms in _delays(steps):
                delay(ms, tr('A step of device "{name}"', name=label))
    for spec in acts:
        label = spec.get("label") or "Activity"
        place = tr('activity "{name}"', name=label)
        macros = [(place, spec.get("enter")), (place, spec.get("leave"))]
        macros += [(tr("{place}, key {key},", place=place, key=slot), macro)
                   for slot, macro in (spec.get("hard_macros") or {}).items()]
        macros += [(tr('{place}, button "{name}",', place=place, name=entry[0]), entry[1])
                   for entry in _buttons(spec) if entry]
        macros += [(tr("{place}, {button} on its {screen} screen,", place=place,
                       button=entry["slot"], screen=group), entry.get("macro"))
                   for group, entries in spec.get("screen_groups") or []
                   for entry in entries if isinstance(entry, dict) and entry.get("slot")]
        macros += [(tr('{place}, favourite "{name}",', place=place, name=entry[0]), entry[2])
                   for entry in spec.get("image_buttons") or [] if entry[1] == "macro"]
        for where, macro in macros:
            for ms in _delays(macro):
                delay(ms, tr("A delay in {place}", place=where))
    return out


# -- limits known after a build, from the jar ----------------------------------

def _unpacked(name: str) -> bool:
    return name in UNPACKED or (name.startswith(UNPACKED_FOLDERS) and not name.endswith("/"))


def space_used(payload: bytes) -> dict:
    """{"memory", "unpacked"}: bytes of a built jar, as space.py judges them."""
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        entries = {info.filename: info.file_size for info in archive.infolist()}
    screens = sorted((size for name, size in entries.items()
                      if name.startswith(MENU_FOLDER)), reverse=True)

    def kept(size):
        return math.ceil(size / BLOCK) * BLOCK
    return {"memory": sum(screens[:CACHED_SCREENS]) + entries.get(SETUP, 0),
            "unpacked": kept(len(payload)) + sum(kept(size) for name, size in entries.items()
                                                 if _unpacked(name))}


def dimensions(data: bytes) -> tuple[int, int] | None:
    """(width, height) of a PNG, GIF, BMP or JPEG picture; None for anything else."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        return struct.unpack("<HH", data[6:10])
    if data[:2] == b"BM" and len(data) >= 26:
        width, height = struct.unpack("<ii", data[18:26])
        return abs(width), abs(height)
    if data[:2] == b"\xff\xd8":
        at = 2
        while at + 9 <= len(data):
            if data[at] != 0xFF:
                return None
            marker = data[at + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                at += 2
                continue
            length = struct.unpack(">H", data[at + 2:at + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                height, width = struct.unpack(">HH", data[at + 5:at + 9])
                return width, height
            at += 2 + length
    return None


def pictures(payload: bytes, profile) -> dict:
    """{"used", "safe", "message"}: the pixels of a built jar's pictures; a message, for
    the build to log, only past what is known to work."""
    safe, used = _numbers(profile)["pictures"]["safe"], 0
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        for info in archive.infolist():
            if info.filename.startswith("image/") and not info.is_dir():
                size = dimensions(archive.read(info))
                if size:
                    used += size[0] * size[1]
    message = ""
    if used > safe:
        message = trn("The pictures come to {used} million pixels when drawn, {over} million "
                      "more than the {safe} million known to work on a Harmony 1000; past that "
                      "is untested. If the remote does not start, remove pictures: about {n} "
                      "full-screen (320 x 240) one, or more smaller ones.",
                      "The pictures come to {used} million pixels when drawn, {over} million "
                      "more than the {safe} million known to work on a Harmony 1000; past that "
                      "is untested. If the remote does not start, remove pictures: about {n} "
                      "full-screen (320 x 240) ones, or more smaller ones.",
                      math.ceil((used - safe) / FULL_SCREEN), used=f"{used / 1e6:.2f}",
                      over=f"{(used - safe) / 1e6:.2f}", safe=f"{safe / 1e6:.1f}")
    return {"used": used, "safe": safe, "message": message}
