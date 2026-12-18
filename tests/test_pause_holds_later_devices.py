"""A pause holds back only the devices its waits name: the firmware counts a wait down
against its own device's queue, and another device's code goes out at once (Danny Bloe's
reading of the One, 650 and 700 firmware, harmony-explorations actions.md; measured on
the 555's own firmware in our emulator: TV Select, a 3 s pause, the receiver's Number1
went out 0.2 s apart). So a pause in a sequence waits for its device and every other
device a later step sends to, and an import reads that run of waits back as one pause.
An activity's start and end keep Logitech's one wait."""
from __future__ import annotations

import contextlib
import importlib
import io
from pathlib import Path

import pytest

import projects
from afterglow import importer, pauses

ROOT = Path(__file__).resolve().parents[1]
PLANNERS = ["harmony_one", "harmony_800", "harmony_650", "harmony_555"]
INDEX = {"tv": 0, "amp": 1, "bd": 2}


def _plan(module, steps, **kwargs):
    activities = importlib.import_module(f"afterglow.backends.{module}.activities")
    skipped = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(activities, "_command", lambda _d, _t, name, _w: name)
        out = activities._steps(steps, [{}] * 3, [{}] * 3, INDEX, "here", skipped, **kwargs)
    return out, skipped


SEQUENCE = [["command", "tv", "Menu"], ["delay", "tv", 3000], ["command", "amp", "VolumeUp"],
            ["command", "bd", "Play"], ["command", "tv", "Guide"]]


@pytest.mark.parametrize("module", PLANNERS)
def test_a_pause_waits_for_every_device_sent_to_after_it(module):
    out, _ = _plan(module, SEQUENCE)
    assert out == [("send", 0, "Menu"), ("wait", 0, 3000), ("wait", 1, 3000),
                   ("wait", 2, 3000), ("send", 1, "VolumeUp"), ("send", 2, "Play"),
                   ("send", 0, "Guide")]


@pytest.mark.parametrize("module", PLANNERS)
def test_a_pause_with_only_its_own_device_after_it_is_one_wait(module):
    out, _ = _plan(module, [["command", "tv", "Menu"], ["delay", "tv", 500],
                            ["command", "tv", "Select"]])
    assert [step for step in out if step[0] == "wait"] == [("wait", 0, 500)]


@pytest.mark.parametrize("module", PLANNERS)
def test_a_start_keeps_the_one_wait(module):
    out, _ = _plan(module, SEQUENCE, hold_later=False)
    assert [step for step in out if step[0] == "wait"] == [("wait", 0, 3000)]


@pytest.mark.parametrize("module", PLANNERS)
def test_a_pause_naming_no_device_of_the_project_waits_for_the_last_one_named(module):
    """A start's steps are planned one at a time: the device before comes in as
    `previous`. It used to be dropped ("names no device")."""
    out, skipped = _plan(module, [["delay", "gone", 500]], hold_later=False, previous=1)
    assert out == [("wait", 1, 500)] and not skipped
    out, skipped = _plan(module, [["delay", "gone", 500]], hold_later=False)
    assert out == [] and skipped


def test_a_run_of_equal_waits_on_different_devices_is_one_pause():
    steps = [["command", "a", "X"], ["delay", "a", 3000], ["delay", "b", 3000],
             ["delay", "c", 3000], ["command", "b", "Y"]]
    assert pauses.one_step_per_pause(steps) == [
        ["command", "a", "X"], ["delay", "a", 3000], ["command", "b", "Y"]]


@pytest.mark.parametrize("steps, kept", [
    # not as long
    ([["delay", "a", 3000], ["delay", "b", 2000]], 2),
    # not one after another
    ([["delay", "a", 3000], ["command", "b", "Y"], ["delay", "b", 3000]], 3),
    # a device the run has named already starts the next pause
    ([["delay", "a", 3000], ["delay", "b", 3000], ["delay", "a", 3000]], 2),
])
def test_what_is_not_one_pause_stays_as_it_is(steps, kept):
    assert len(pauses.one_step_per_pause(steps)) == kept


@pytest.mark.parametrize("remote", ["harmony-one", "harmony-650", "harmony-555"])
def test_a_sequence_pause_comes_back_as_one_pause(remote, tmp_path):
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for(remote)
    labels = {d["id"]: d["label"] for d in project["devices"]}
    first, second = project["devices"][0]["id"], project["devices"][1]["id"]
    command = {d["id"]: next(c[0] for c in d["commands"] if c[0] not in (
        d.get("power_on_cmd"), d.get("power_off_cmd"))) for d in project["devices"]}
    macro = [["command", first, command[first]], ["delay", first, 3000],
             ["command", second, command[second]]]
    project["activities"][0]["soft_buttons"] = [{"label": "Pause", "macro": macro}]
    out = tmp_path / "pause.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        back = importer.import_file(out).project
    names = {d["id"]: d["label"] for d in back["devices"]}
    buttons = [b for a in back["activities"] for b in a.get("soft_buttons") or []
               if isinstance(b, dict) and b.get("label") == "Pause"]
    got = [[s[0], names.get(s[1])] + ([s[2]] if s[0] == "delay" else []) for s in buttons[0]["macro"]]
    assert got == [["command", labels[first]], ["delay", labels[first], 3000],
                   ["command", labels[second]]]
