"""Every remote in the picker: the representative household (tests/projects.py) is built,
the built file imported, and what came back compared with what went in - not with an
earlier import, which passes whatever the first import lost.

What a remote cannot carry back is listed in KNOWN_LOSSES, one entry per loss with its
reason. A loss not on the list fails the test; so does an entry whose loss is gone, so a
fix takes its entry off and the list stays the map of what is still lost.
"""
from __future__ import annotations

import contextlib
import io
from copy import deepcopy
from fnmatch import fnmatch
from pathlib import Path

import pytest

import projects
from afterglow import importer, ir_protocol

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.slow

FIVE_XX = ("harmony-515", "harmony-520", "harmony-525", "harmony-550", "harmony-555",
           "harmony-xbox360")
GSPM = ("harmony-one", "harmony-650", "harmony-700", "harmony-800", *FIVE_XX)

SMALL_GSPM = ("harmony-one", "harmony-650", "harmony-700", *FIVE_XX)   # all but the 800
ARCH_7 = ("harmony-688",)
THOUSAND = ("harmony-1000",)
THE_880S = ("harmony-720", "harmony-785", "harmony-880", "harmony-885", "harmony-880-pro",
            "harmony-890", "harmony-895")

# (remotes, fact patterns, reason): one entry per loss. A fact is "<device or activity
# name>/<what>" as `facts` names it; the patterns are fnmatch patterns over it.
KNOWN_LOSSES: list[tuple[tuple[str, ...], tuple[str, ...], str]] = [
    ((*SMALL_GSPM, *ARCH_7, *THE_880S, *THOUSAND), ("*/manufacturer", "*/model"),
     "the file has no place for a device's maker and model"),
    (ARCH_7, ("*/type",),
     "the file has no device types, and an activity's type is only the activity key that "
     "starts it: it comes back as the first type that key starts (a CD activity on Listen "
     "to Music as a music server, a DVD on the 659's Movie key as a recorder)"),
    (ARCH_7, ("*/leave",),
     "a Harmony 688 sends one IR command as an activity is left, on the mode's exit "
     "event, as Logitech's 620 and 659 do and a 688 was seen to: an input step there "
     "is left out, with a note"),
    (("harmony-650", "harmony-700", *FIVE_XX), ("*/type",),
     "a device or activity type is only a row icon there; it comes back generic"),
    (THE_880S, ("*/type",),
     "a type is only its picture in the menus, and this household has those off"),
    (THOUSAND, ("AV Receiver/type", "Listen to Music/type"),
     "a device or activity type is only the picture on its tile, and Logitech's theme has "
     "no picture of an amplifier or of listening to a CD: they are drawn, and come back, "
     "as a receiver and as a generic activity"),
    ((*SMALL_GSPM, *THE_880S), ("Living Room TV/command [0-9]/*", "AV Receiver/command Mute/*"),
     "a command on a hard key comes back named after the key (\"0\" -> Number0, "
     "Mute -> VolumeMute): the file keeps the key, not the command's own name"),
    (("harmony-550", "harmony-555", "harmony-880-pro"), ("Watch TV/layout sound", "Watch a Movie in the Living Room/layout sound",
               "Listen to Music/layout sound"),
     "the same rename seen through the Sound layout: its Mute key sends the receiver's "
     "Mute, which comes back as VolumeMute"),
    # Help asks after every input an activity sets, by its own name, and that name comes
    # back; one no activity sets is asked after nowhere, and keeps its command's name
    ((*SMALL_GSPM, *ARCH_7, *THE_880S, *THOUSAND), ("AV Receiver/inputs",),
     "an input no activity selects comes back named after its command"),
    ((*SMALL_GSPM, *ARCH_7, *THE_880S), ("*/power_off_devices",),
     "not stored: these remotes switch off every device an activity neither switches on "
     "nor leaves as it is, so the switch-off list is implied and a rebuild does the same"),
    (("harmony-650", "harmony-700", *FIVE_XX, *ARCH_7, *THE_880S), ("Off/devices",),
     "not stored when the Off list names every device with power: that is what no list "
     "means to these builders, so a rebuild switches off the same devices"),
    (FIVE_XX, ("*/name",),
     "an activity name longer than the screen's title comes back cut (\"...in t..\")"),
]


# -- what a project says, by name ---------------------------------------------------------

def _frame(signal: dict) -> tuple | None:
    """A signal's first frame as (carrier kHz, marks and spaces), or None when it cannot
    be played here (a remote's native code)."""
    if signal.get("kind") == "protocol":
        signal, _state = ir_protocol.render_transmission(signal)
    if signal.get("kind") != "waveform":
        return None
    pulses = []
    for pulse in signal.get("pulses_us") or []:
        if pulse < 0 and -pulse >= 20000:
            break
        pulses.append(pulse)
    return round((signal.get("carrier_hz") or 0) / 1000), tuple(pulses)


def _same_code(a: dict, b: dict) -> bool:
    """The same first frame: same carrier to the kHz, same count of marks and spaces,
    each within 10% or 100 us (the coarsest remote's step)."""
    left, right = _frame(a), _frame(b)
    if left is None or right is None:
        return False
    if abs(left[0] - right[0]) > 1 or len(left[1]) != len(right[1]):
        return False
    return all((x > 0) == (y > 0) and abs(x - y) <= max(100, abs(x) // 10)
               for x, y in zip(left[1], right[1]))


def _steps(steps, names) -> tuple:
    out = []
    for step in steps or []:
        step = list(step) if isinstance(step, (list, tuple)) else step
        if isinstance(step, list) and len(step) >= 2:
            out.append((step[0], names.get(str(step[1]), step[1]), *map(str, step[2:])))
        else:
            out.append(repr(step))
    return tuple(out)


def _button(button, names):
    if button is None:
        return None
    if isinstance(button, dict):
        if button.get("macro"):
            return (button.get("label"), "macro", _steps(button["macro"], names))
        return (button.get("label"), names.get(str(button.get("device"))),
                button.get("command"))
    label, device, command, *_icon = button
    return (label, names.get(str(device)), command)


def facts(project: dict) -> dict[str, object]:
    """Everything the household says, keyed by "<name>/<what>", devices by their names
    instead of their ids (a remote renumbers them)."""
    out: dict[str, object] = {}
    devices = project.get("devices") or []
    names = {str(d.get("id")): d.get("label") for d in devices}
    from afterglow import activity_layouts, remotes
    try:
        layouts = remotes.for_project(project).activity_layouts
    except Exception:          # a project naming no remote this build knows
        layouts = False
    for device in devices:
        at = device.get("label")
        out[f"{at}/type"] = device.get("type")
        out[f"{at}/manufacturer"] = device.get("mfr") or device.get("manufacturer") or None
        out[f"{at}/model"] = device.get("model") or None
        for row in device.get("commands") or []:
            name, label, *_cells = row
            # an empty label is the name shown as it is
            out[f"{at}/command {name}/label"] = label or name
            key = row[4] if len(row) > 4 else None
            # one key or several: a list where the remote binds one command to many
            out[f"{at}/command {name}/key"] = tuple(key) if isinstance(key, (list, tuple)) \
                else (key,) if key else None
        for name, signal in (device.get("signals") or {}).items():
            out[f"{at}/command {name}/code"] = signal
        for field in ("power_cmd", "power_on_cmd", "power_off_cmd", "power_delay"):
            out[f"{at}/{field}"] = device.get(field) or None
        out[f"{at}/inputs"] = tuple((entry[0], str(entry[1])) for entry in
                                    device.get("inputs") or [])
    for activity in project.get("activities") or []:
        at = activity.get("label")
        out[f"{at}/type"] = activity.get("type")
        for role in ("display", "volume", "control"):
            out[f"{at}/{role}"] = names.get(str(activity.get(role)))
        for field in ("power_on_devices", "power_off_devices", "power_leave_devices"):
            out[f"{at}/{field}"] = frozenset(names.get(str(d), d)
                                             for d in activity.get(field) or [])
        for field in ("enter", "leave"):
            out[f"{at}/{field}"] = _steps(activity.get(field), names)
        buttons = list(activity.get("soft_buttons") or [])
        # the 900 and 1100 read their screen buttons back as the group they are drawn in
        for group, members in activity.get("screen_groups") or []:
            if group == "Misc" and not buttons:
                buttons = [None] * (1 + max((b.get("position", 0) for b in members), default=-1))
                for member in members:
                    buttons[member.get("position", 0)] = member
        while buttons and buttons[-1] is None:
            buttons.pop()
        out[f"{at}/screen buttons"] = tuple(_button(b, names) for b in buttons)
        out[f"{at}/favourites"] = tuple(
            (entry[0], entry[1], str(entry[2])) for entry in activity.get("image_buttons") or [])
        for key, steps in (activity.get("hard_macros") or {}).items():
            out[f"{at}/key {key}"] = _steps(steps, names)
        if layouts:
            # the Sound and Picture layouts as the remote gets them (defaults resolved):
            # the device each turns the keys over to, what its keys send, its buttons
            for kind, layout in activity_layouts.resolve(activity, devices).items():
                out[f"{at}/layout {kind}"] = (
                    names.get(str(layout.get("device"))),
                    tuple(sorted((key, _steps(steps, names)) for key, steps in
                                 (layout.get("hard_macros") or {}).items())),
                    tuple(_button(b, names) for b in layout.get("soft_buttons") or [] if b))
    for key, value in (project.get("settings") or {}).items():
        if key not in ("out_file", "remote"):
            out[f"Settings/{key}"] = value
    out["Off/devices"] = frozenset(names.get(str(d), d) for d in project.get("power_off_all") or [])
    return out


def _named_as_sent(sent: dict, back: dict) -> dict[str, str]:
    """Give each device and activity that came back under a shortened name the name it
    was sent with, so one cut name is one loss and not every fact about it; {sent: back}
    for those."""
    cut = {}
    for field in ("devices", "activities"):
        names = [item.get("label") for item in sent.get(field) or []]
        for item in back.get(field) or []:
            label = item.get("label") or ""
            if label in names or not label:
                continue
            whole = [name for name in names if name.startswith(label.rstrip(". "))]
            if len(whole) == 1:
                cut[whole[0]] = label
                item["label"] = whole[0]
    return cut


def losses(sent: dict, back: dict) -> dict[str, str]:
    """What the import does not give back: {fact: what came back instead}."""
    back = deepcopy(back)
    lost = {f"{name}/name": repr(label) for name, label in _named_as_sent(sent, back).items()}
    have, got = facts(sent), facts(back)
    for fact, value in have.items():
        # what the household leaves unsaid a remote may fill in: not a loss
        if value in (None, (), frozenset()):
            continue
        returned = got.get(fact)
        if fact.endswith("/code"):
            if not isinstance(returned, dict) or not _same_code(value, returned):
                lost[fact] = "missing" if returned is None else "another code"
            continue
        if returned != value:
            lost[fact] = repr(returned)
    return lost


def _round_trip(remote, skin, tmp_path) -> dict:
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for(remote, skin)
    out = tmp_path / f"{remote}-{skin}.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        back = importer.import_file(out).project
    return losses(projects.project_for(remote, skin), back)


def _matches(fact: str, patterns) -> bool:
    return any(fnmatch(fact, pattern) for pattern in patterns)


@pytest.mark.parametrize("remote, skin", projects.picker())
def test_the_household_comes_back_from_every_remote(remote, skin, tmp_path):
    lost = _round_trip(remote, skin, tmp_path)
    ours = [entry for entry in KNOWN_LOSSES if remote in entry[0]]
    new = {fact: back for fact, back in lost.items()
           if not any(_matches(fact, patterns) for _remotes, patterns, _why in ours)}
    assert not new, f"{remote} (skin {skin}) loses, and KNOWN_LOSSES does not say why: {new}"
    stale = [why for _remotes, patterns, why in ours
             if not any(_matches(fact, patterns) for fact in lost)]
    assert not stale, f"{remote} (skin {skin}) no longer loses: {stale} - take it off the list"


def test_every_known_loss_names_a_remote_in_the_picker():
    offered = {remote for remote, _skin in projects.picker()}
    for remotes_, patterns, why in KNOWN_LOSSES:
        assert remotes_ and set(remotes_) <= offered, why
        assert patterns and why, remotes_
