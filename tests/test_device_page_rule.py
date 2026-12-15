"""A new project's device page on the 600/650/665/700 and the One, as Logitech's pages:
every command no hard key sends in device mode, plus Return and Home even when a key
sends them; every other command a key sends is left off, whatever it is called (Display
on Info, OK on Select as much as Menu on Menu). Counted on Logitech's own configurations
in afterglow-research/device-page-rule-2026-12-14/report.md: 96.6% of the 650 family's
commands and 94.8% of the One's follow it, against 83.6% and 82.5% for leaving off only
a command named after its key. An imported page is kept as it was read."""
from __future__ import annotations

import contextlib
import copy
import io

import pytest

import projects
from conftest import ROOT

REMOTES = ["harmony-650", "harmony-700", "harmony-one"]


def _devices_module(remote):
    if remote == "harmony-one":
        from afterglow.backends.harmony_one import devices
    else:
        from afterglow.backends.harmony_650 import devices
    return devices


def _project(remote, rows):
    """The household's television with its commands bound to keys as ``rows`` says:
    {command: keys}."""
    project = projects.project_for(remote)
    tv = project["devices"][0]
    tv.pop("screen_buttons", None)
    signal = next(iter(tv["signals"].values()))
    for name, keys in rows.items():
        tv["signals"].setdefault(name, dict(copy.deepcopy(signal), name=name))
    commands = {row[0]: row for row in tv["commands"]}
    for name, keys in rows.items():
        row = list(commands.get(name) or [name, name, "", ""])
        row = (row + [None] * 5)[:5]
        row[1] = row[1] or name
        row[4] = keys or None
        commands[name] = row
    # every other command is on no key, so only ``rows`` decides what a key sends
    tv["commands"] = [row if row[0] in rows else (list(row) + [None] * 5)[:4] + [None]
                      for row in commands.values()]
    return project


def _hidden(remote, project) -> dict:
    lowered = _devices_module(remote).lowered_devices(project)[0]["commands"]
    return {command["name"]: bool(command.get("hidden")) for command in lowered}


@pytest.mark.parametrize("remote", REMOTES)
def test_a_command_a_key_sends_is_off_the_page_whatever_its_name(remote):
    hidden = _hidden(remote, _project(remote, {"Display": ["Info"], "Okay": ["Select"],
                                               "Menu": ["Menu"], "Netflix": None}))
    assert hidden["Display"] and hidden["Okay"] and hidden["Menu"]
    assert not hidden["Netflix"]


@pytest.mark.parametrize("remote", REMOTES)
def test_return_and_home_stay_on_the_page_on_a_key(remote):
    hidden = _hidden(remote, _project(remote, {"Return": ["Exit"], "Home": ["Menu"]}))
    assert not hidden["Return"] and not hidden["Home"]


@pytest.mark.parametrize("remote", REMOTES)
def test_a_command_no_key_of_this_remote_sends_stays_on_the_page(remote):
    """A key another remote has (a 900's myTV) sends nothing here, and the second of two
    commands on one key is not what that key sends: both stay reachable on the page."""
    hidden = _hidden(remote, _project(remote, {"Favorites": ["myTV"],
                                               "Guide": ["Guide"], "EPG": ["Guide"]}))
    assert not hidden["Favorites"]
    assert hidden["Guide"] != hidden["EPG"]


@pytest.mark.parametrize("remote", REMOTES)
def test_a_device_whose_every_command_is_on_a_key_still_builds(remote, tmp_path):
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for(remote)
    tv = project["devices"][0]
    tv.pop("screen_buttons", None)
    keys = ["Info", "Guide", "Menu", "Exit", "Select", "Play", "Pause", "Stop", "Record",
            "Rewind", "FastForward", "SkipBack", "SkipForward", "DirectionUp",
            "DirectionDown", "DirectionLeft", "DirectionRight", "ChannelUp", "ChannelDown",
            "VolumeUp", "VolumeDown", "VolumeMute", "PrevChannel"]
    tv["commands"] = [(list(row) + [None] * 5)[:4] + [[keys[at % len(keys)]]]
                      for at, row in enumerate(tv["commands"])]
    project["settings"]["out_file"] = str(tmp_path / "all-keys.ezhex")
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
    assert (tmp_path / "all-keys.ezhex").stat().st_size > 0
