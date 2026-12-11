"""Every place a project names a device, a command or an input, renamed and removed.

The project below uses each place once, with a name of its own, so a place an operation
misses is one name left behind. What is looked for is not found by any walker the code
has: the whole project is scanned for the old name as text, dict keys included. After a
rename the old name is nowhere and the new one is everywhere it was; after a removal the
name is nowhere, and what used it is said.

A command removed and another renamed to its name is the case that did harm: a screen
button left behind then sent the renamed command. Nothing left behind, nothing can.
"""
from __future__ import annotations

import copy

import pytest

from afterglow import project_devices

WAVE = {"schema": "afterglow-ir-signal/1", "kind": "waveform", "carrier_hz": 38000,
        "pulses_us": [9000, -4500, 560, -560, 560, -40000]}


def _device(did, label, commands, **fields):
    return {"schema": "afterglow-project-device/1", "id": did, "label": label,
            "type": "Television", "mfr": "", "model": "",
            "commands": [[name, f"label of {name}", "", "", None] for name in commands],
            "signals": {name: dict(WAVE, name=name) for name in commands}, **fields}


# Where each command is used: one place each. (device, command, place)
COMMANDS = [
    ("dTV", "tvPowerOn", "device power"),
    ("dTV", "tvPowerOff", "device power"),
    ("dTV", "tvOffStep", "device power-off steps"),
    ("dTV", "tvOffStepDict", "device power-off steps"),
    ("dTV", "tvSelHdmi1", "device input"),
    ("dTV", "tvSelMenu", "device input steps"),
    ("dTV", "tvSelOk", "device input steps"),
    ("dTV", "tvInputNext", "device input cycle"),
    ("dTV", "tvAspectWide", "device state route"),
    ("dTV", "tvAspectNext", "device state"),
    ("dTV", "tvEnter", "device number keys"),
    ("dTV", "tvDigit1", "device number keys"),
    ("dTV", "tvIconCmd", "device icons"),
    ("dTV", "tvScreenCmd", "device screen"),
    ("dTV", "tvStateCmd", "device carried states"),
    ("dTV", "tvEnterCmd", "activity starting steps"),
    ("dTV", "tvLeaveCmd", "activity ending steps"),
    ("dTV", "tvKeyCmd", "activity key"),
    ("dTV", "tvButtonCmd", "activity screen button"),
    ("dTV", "tvButtonDictCmd", "activity screen button"),
    ("dTV", "tvButtonMacroCmd", "activity screen button macro"),
    ("dTV", "tvGroupCmd", "activity screen page"),
    ("dTV", "tvGroupMacroCmd", "activity screen page macro"),
    ("dTV", "tvFavCmd", "activity favourite"),
    ("dTV", "tvFavMacroCmd", "activity favourite macro"),
    ("dTV", "tvConfirmCmd", "activity key after a favourite (on the control device)"),
    ("dBD", "bdConfirmCmd", "activity key after a favourite (a device's)"),
    ("dAMP", "ampLayoutKeyCmd", "activity layout key"),
    ("dAMP", "ampLayoutButtonCmd", "activity layout button"),
    ("dAMP", "ampSelTv", "device input"),
]
# (device, input, place)
INPUTS = [
    ("dTV", "inHdmi1", "activity starting steps"),
    ("dTV", "inHdmi2", "activity input"),
    ("dAMP", "inAmpTv", "activity ending steps"),
    ("dTV", "inOnline", "device online inputs and input cycle"),
]
DEVICES = ["dTV", "dAMP", "dBD"]

# What each operation still misses, by place: a strict expected failure each, taken off
# by the change that follows the place. {test: {place, or a name where one place has two
# outcomes: reason}}; "*" is every case.
GAPS: dict[str, dict[str, str]] = {
    "rename command": {
        place: "#12: rename_commands misses it"
        for place in ("activity screen page", "activity screen page macro",
                      "activity key after a favourite (on the control device)",
                      "activity layout key", "activity layout button")},
    "remove command": {"*": "no operation takes a removed command's uses out"},
    "remove input": {"*": "no operation takes a removed input's uses out"},
    "remove device": {"dBD": "its RF blaster assignment stays"},
    "number device": {"*": "#22: the RF blaster assignment is not renumbered"},
    "unsendable": {
        place: "#11: without_unsendable cleans only keys and screen buttons"
        for place in ("device power-off steps", "tvSelOk", "device input cycle",
                      "device state route", "device state", "tvDigit1",
                      "device icons", "device screen", "device carried states",
                      "activity starting steps", "activity ending steps",
                      "activity screen page", "activity screen page macro",
                      "activity favourite", "activity favourite macro",
                      "activity key after a favourite (on the control device)",
                      "activity key after a favourite (a device's)",
                      "activity layout key", "activity layout button")},
    "900 check": {
        place: "#19: the 900's reference check misses it"
        for place in ("device power-off steps", "device input cycle", "device state route",
                      "device state", "device number keys", "device carried states",
                      "activity layout key", "activity layout button")},
}


def _cases(test: str, rows, key=lambda row: row[-1]):
    gaps = GAPS.get(test, {})
    out = []
    for row in rows:
        reason = gaps.get("*") or gaps.get(key(row)) \
            or (gaps.get(row[1]) if isinstance(row, tuple) else None)
        marks = [pytest.mark.xfail(strict=True, reason=reason)] if reason else []
        out.append(pytest.param(*row, marks=marks) if isinstance(row, tuple)
                   else pytest.param(row, marks=marks))
    return out


def household() -> dict:
    tv_commands = [name for did, name, _place in COMMANDS if did == "dTV"]
    tv = _device(
        "dTV", "TV", tv_commands,
        power_on_cmd="tvPowerOn", power_off_cmd="tvPowerOff",
        power_off_steps=["tvOffStep", {"command": "tvOffStepDict"}],
        inputs=[["inHdmi1", "tvSelHdmi1"],
                ["inHdmi2", ["tvSelMenu", {"delay_ms": 300}, {"command": "tvSelOk"}]],
                ["inOnline", "tvSelHdmi1"]],
        online_inputs=["inOnline"],
        input_cycle={"next": ["tvInputNext"], "values": ["inOnline"]},
        control_states=[{"id": "Aspect", "values": ["Wide"],
                         "select": {"Wide": {"steps": ["tvAspectWide"]}},
                         "next": [{"command": "tvAspectNext", "hold_ms": None}]}],
        numeric={"finish": "tvEnter", "digits": {"1": "tvDigit1"}},
        icons={"tvIconCmd": "picture.png"},
        screen_buttons=[["tvScreenCmd", "On screen"]],
        states=[{"name": "Carried", "actions": [{"actions": [
            {"operation": "SendCommand",
             "params": [["DeviceId", "dTV"], ["Command", "tvStateCmd"]]}]}]}])
    amp = _device("dAMP", "Amplifier",
                  [name for did, name, _place in COMMANDS if did == "dAMP"] + ["ampPower"],
                  power_cmd="ampPower", inputs=[["inAmpTv", "ampSelTv"]])
    bd = _device("dBD", "Player",
                 [name for did, name, _place in COMMANDS if did == "dBD"] + ["bdPower"],
                 power_cmd="bdPower")
    watch = {
        "id": "aWatch", "label": "Watch", "type": "VirtualTelevisionN",
        "display": "dTV", "volume": "dAMP", "control": "dTV",
        "roles": {"Lights": "dBD"},
        "input": ["dTV", "inHdmi2"],
        "power_on_devices": ["dTV", "dAMP"], "power_off_devices": ["dBD"],
        "power_leave_devices": ["dBD"],
        "enter": [["command", "dTV", "tvEnterCmd"], ["input", "dTV", "inHdmi1"]],
        "leave": [["command", "dTV", "tvLeaveCmd"], ["input", "dAMP", "inAmpTv"]],
        "hard_macros": {"Info": [["command", "dTV", "tvKeyCmd"]]},
        "soft_buttons": [["Plain", "dTV", "tvButtonCmd"],
                         {"label": "Dict", "device": "dTV", "command": "tvButtonDictCmd"},
                         {"label": "Macro", "macro": [["command", "dTV", "tvButtonMacroCmd"],
                                                      ["delay", "dTV", 200]]}],
        "screen_groups": [["Misc", [
            {"label": "Group", "position": 0, "device": "dTV", "command": "tvGroupCmd"},
            {"label": "GroupMacro", "position": 1,
             "macro": [["command", "dTV", "tvGroupMacroCmd"]]}]]],
        "image_buttons": [["Fav", "command", ["dTV", "tvFavCmd"], None],
                          ["FavMacro", "macro", [["command", "dTV", "tvFavMacroCmd"]], None],
                          ["Channel", "channel", 5, None]],
        "channel_confirm": "tvConfirmCmd",
        "layouts": {"sound": {
            "device": "dAMP",
            "hard_macros": {"VolumeUp": [["command", "dAMP", "ampLayoutKeyCmd"]]},
            "soft_buttons": [["Layout", "dAMP", "ampLayoutButtonCmd"]]}},
    }
    movie = {"id": "aMovie", "label": "Movie", "type": "VirtualDvd",
             "display": "dTV", "control": "dBD",
             "image_buttons": [["Channel", "channel", 7, None]],
             "channel_confirm": ["dBD", "bdConfirmCmd"]}
    return {"devices": [tv, amp, bd], "activities": [watch, movie],
            "power_off_all": ["dTV", "dAMP", "dBD"], "power_off_order": ["dBD", "dTV"],
            "settings": {"remote": "harmony-900",
                         "rf": {"receivers": [], "assign": {"dBD": "1"}}}}


def occurrences(node, text) -> int:
    """How often ``text`` is anywhere in the project: a value or a key."""
    if isinstance(node, dict):
        return sum((key == text) + occurrences(value, text) for key, value in node.items())
    if isinstance(node, (list, tuple)):
        return sum(occurrences(item, text) for item in node)
    return int(node == text)


def _definitions(device, name) -> int:
    """Where a command is defined, not used: its row and its code (and the code's own
    name)."""
    return sum(row[0] == name for row in device["commands"]) \
        + (name in device["signals"]) + (device["signals"].get(name, {}).get("name") == name)


def _by_id(project, did):
    return next(d for d in project["devices"] if d["id"] == did)


def test_each_place_is_in_the_household_once():
    project = household()
    for did, name, _place in COMMANDS:
        device = _by_id(project, did)
        assert occurrences(project, name) - _definitions(device, name) >= 1, name


# -- commands ------------------------------------------------------------------------------

def _edit_rename(device, old, new):
    """What the device editor does to the device itself."""
    for row in device["commands"]:
        if row[0] == old:
            row[0] = new
    device["signals"][new] = dict(device["signals"].pop(old), name=new)


def _edit_remove(device, name):
    device["commands"] = [row for row in device["commands"] if row[0] != name]
    device["signals"].pop(name)


@pytest.mark.parametrize("did, name, place", _cases("rename command", COMMANDS))
def test_a_renamed_command_is_followed_everywhere(did, name, place):
    project = household()
    used = occurrences(project, name)
    device = _by_id(project, did)
    _edit_rename(device, name, "Renamed")
    project_devices.rename_commands(device, {name: "Renamed"}, project["activities"])
    assert occurrences(project, name) == 0, f"{place} still names {name}"
    assert occurrences(project, "Renamed") == used


@pytest.mark.parametrize("did, name, place", _cases("remove command", COMMANDS))
def test_a_removed_command_leaves_nothing_behind_and_says_what_used_it(did, name, place):
    project = household()
    device = _by_id(project, did)
    _edit_remove(device, name)
    lines = project_devices.remove_commands(project, did, [name])
    assert occurrences(project, name) == 0, f"{place} still names {name}"
    assert lines and all(name in line for line in lines)
    # and a command renamed to the removed one's name now has only its own uses
    other = device["commands"][0][0]
    own = occurrences(project, other)
    _edit_rename(device, other, name)
    project_devices.rename_commands(device, {other: name}, project["activities"])
    assert occurrences(project, name) == own


# -- inputs --------------------------------------------------------------------------------

@pytest.mark.parametrize("did, name, place", _cases("rename input", INPUTS))
def test_a_renamed_input_is_followed_everywhere(did, name, place):
    project = household()
    used = occurrences(project, name)
    project_devices.rename_inputs(_by_id(project, did), {name: "Renamed"},
                                  project["activities"])
    assert occurrences(project, name) == 0, f"{place} still names {name}"
    assert occurrences(project, "Renamed") == used


@pytest.mark.parametrize("did, name, place", _cases("remove input", INPUTS))
def test_a_removed_input_leaves_nothing_behind_and_says_what_used_it(did, name, place):
    project = household()
    device = _by_id(project, did)
    device["inputs"] = [entry for entry in device["inputs"] if entry[0] != name]
    lines = project_devices.remove_inputs(project, did, [name])
    assert occurrences(project, name) == 0, f"{place} still names {name}"
    assert lines and all(name in line for line in lines)


# -- devices -------------------------------------------------------------------------------

@pytest.mark.parametrize("did", _cases("remove device", DEVICES, key=str))
def test_a_removed_device_leaves_nothing_behind(did):
    project = household()
    lines = project_devices.remove_device(project, did)
    assert occurrences(project, did) == 0
    assert lines


@pytest.mark.parametrize("did", _cases("number device", DEVICES, key=str))
def test_a_device_given_a_number_is_followed_everywhere(did):
    """The 900 and 1100 number their devices; a device's id changes on the way into
    the file, and everything naming it has to follow - its RF blaster too."""
    from afterglow.backends.harmony_pk.builder import assemble
    project = household()
    used = occurrences(project, did)
    numbered = assemble.numbered_ids(project)
    assert occurrences(numbered, did) == 0
    new = next(d["id"] for d, old in zip(numbered["devices"], project["devices"])
               if old["id"] == did)
    assert occurrences(numbered, new) == used


# -- an activity is named by nothing but itself -------------------------------------------

def test_nothing_names_an_activity():
    project = household()
    for activity in project["activities"]:
        rest = copy.deepcopy(project)
        rest["activities"] = [a for a in rest["activities"] if a["id"] != activity["id"]]
        assert occurrences(rest, activity["id"]) == 0
        assert occurrences(rest, activity["label"]) == 0


# -- what a remote cannot send, and the 900's own check -----------------------------------

@pytest.mark.parametrize("did, name, place", _cases("unsendable", COMMANDS))
def test_a_command_a_remote_cannot_send_is_left_out_everywhere(did, name, place, monkeypatch):
    """Moving or building for a remote that cannot send a command leaves it out; what
    used it goes too, or the build fails on a name the device no longer has. One the
    device cannot work without stops the build by name instead."""
    from afterglow import migrate, remotes
    project = household()
    monkeypatch.setattr(migrate, "unsendable", lambda project, target: [
        (_by_id(project, did), [(name, "not this remote's")])])
    monkeypatch.setattr(migrate, "_capability", lambda target: object())
    target = remotes.get("harmony-900")
    vital = migrate._vital(_by_id(project, did), {name})
    if vital:
        with pytest.raises(ValueError, match=name):
            migrate.without_unsendable(project, target)
        return
    out, lines = migrate.without_unsendable(project, target)
    assert occurrences(out, name) == 0, f"{place} still names {name}"
    assert lines


# A device's own page and its icons may name a command it no longer has: the page is
# built without that button (project_devices.screen_buttons), an icon is not sent.
TOLERATED = {"device screen", "device icons"}


@pytest.mark.parametrize("did, name, place", _cases("900 check", COMMANDS))
def test_the_900_build_refuses_a_command_the_device_does_not_have(did, name, place):
    from afterglow.backends.harmony_pk.builder import references
    project = household()
    _edit_remove(_by_id(project, did), name)
    if place in TOLERATED:
        references.check(project["devices"], project["activities"])
        return
    with pytest.raises(ValueError, match=name):
        references.check(project["devices"], project["activities"])
