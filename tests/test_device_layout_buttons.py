"""A device's own Sound and Picture buttons, kept as Logitech laid them out.

Logitech's 5xx and 688 files give each device's own Sound and Picture screens rows of
their own - a receiver's Straight, Hall and Jazz, a TV's PIP and Fav. The import kept
only which of the two screens a device had, and a build filled them by guessing from the
commands' names: rows Logitech never had were added, and theirs were lost. A device may
now keep its rows (``layout_buttons``); one that keeps none is built as before.
"""
from __future__ import annotations

import copy
import json

import pytest

import projects
from afterglow import activity_layouts, project_devices


def _receiver(**extra):
    return {"id": "amp", "label": "Receiver", "type": "Amplifier",
            "commands": [["Straight", "", "", "", None], ["SurroundMode", "SurMode", "", "",
                                                           None],
                         ["VolumeUp", "VolumeUp", "", "", "VolumeUp"]], **extra}


def test_a_device_without_rows_keeps_the_guessed_ones():
    device = _receiver()
    assert activity_layouts.device_buttons(device, "sound") == \
        activity_layouts.default_buttons("sound", device) == [["SurMode", "amp",
                                                               "SurroundMode"]]


def test_a_device_with_rows_shows_them_in_order_and_an_empty_list_shows_none():
    device = _receiver(layout_buttons={"sound": [["Straight", "Straight"],
                                                 ["SurMode", "SurroundMode"]],
                                       "picture": []})
    assert activity_layouts.device_buttons(device, "sound") == [
        ["Straight", "amp", "Straight"], ["SurMode", "amp", "SurroundMode"]]
    assert activity_layouts.device_buttons(device, "picture") == []
    assert activity_layouts.device_layout(device, "sound")["soft_buttons"][0] == [
        "Straight", "amp", "Straight"]


@pytest.mark.parametrize("rows", [["Straight"], {"tone": []}, {"sound": [["a"]]},
                                  {"sound": [["a", 1]]}])
def test_malformed_rows_are_refused(rows):
    device = {"schema": project_devices.SCHEMA, "commands": [], "signals": {},
              "layout_buttons": rows}
    with pytest.raises(ValueError):
        project_devices.validate(device)


def test_a_renamed_or_removed_command_is_followed_in_the_rows():
    device = _receiver(layout_buttons={"sound": [["Straight", "Straight"],
                                                 ["SurMode", "SurroundMode"]]})
    project = {"devices": [device], "activities": []}
    project_devices.rename_commands(device, {"Straight": "Direct"}, [])
    assert device["layout_buttons"]["sound"][0] == ["Straight", "Direct"]
    project_devices.remove_commands(project, "amp", ["SurroundMode"])
    assert activity_layouts.device_buttons(device, "sound") == [
        ["Straight", "amp", "Direct"]]


# Harmony 5xx
def _555_with_rows():
    project = copy.deepcopy(projects.project_for("harmony-555"))
    player = project["devices"][2]
    # Popcorn, shown only on the player's Sound screen: no label of its own, no key and
    # no part in its power or inputs
    names = ["Popcorn", "Subtitle"]
    player["commands"] = [[row[0], "" if row[0] == "Popcorn" else row[1], *row[2:]]
                          for row in player["commands"]]
    player["layouts"] = ["sound"]
    player["layout_buttons"] = {"sound": [["Popcorn", "Popcorn"], ["Twice", "Subtitle"],
                                          ["Twice", "Subtitle"]]}
    # and on nothing an activity has
    for activity in project["activities"]:
        (activity.get("hard_macros") or {}).pop("Guide", None)
        activity["soft_buttons"] = [button for button in activity.get("soft_buttons") or []
                                    if "Popcorn" not in json.dumps(button)]
    return project, player, names


def _imported(project, tmp_path):
    import contextlib
    import io

    from afterglow import importer
    from afterglow.build_service import ConfigBuildService
    from pathlib import Path
    project = copy.deepcopy(project)
    out = tmp_path / "built.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(Path(__file__).resolve().parents[1], lambda _m: None).build(project)
        return importer.import_file(out).project


def test_a_5xx_device_s_rows_are_built_and_read_back_row_for_row(tmp_path):
    project, player, _names = _555_with_rows()
    back = next(device for device in _imported(project, tmp_path)["devices"]
                if device["label"] == player["label"])
    # the command shown only there is named by its row, as Logitech's is read
    assert back["layout_buttons"]["sound"] == [["Popcorn", "Popcorn"],
                                               ["Twice", "Subtitle"], ["Twice", "Subtitle"]]
    assert "Popcorn" in back["signals"]


def test_rows_read_back_are_what_the_build_showed_and_build_again_the_same(tmp_path):
    """Guessed rows read back as the rows the build showed - which leaves off a
    command with no label of its own - and those build again unchanged."""
    project = copy.deepcopy(projects.project_for("harmony-555"))
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = _imported(project, tmp_path / "a")
    again = _imported(first, tmp_path / "b")
    assert [device.get("layout_buttons") for device in again["devices"]] == [
        device.get("layout_buttons") for device in first["devices"]]


def test_an_untouched_device_save_keeps_its_rows(qapp_or_skip, monkeypatch):
    from afterglow.gui import tabs
    from test_ok_marks_unsaved import _accepting, _changes
    project, _amp, _names = _555_with_rows()
    project = project_devices.normalise_project(project)
    before = json.dumps(project, indent=2)
    _accepting(monkeypatch, tabs.DeviceEditor)
    tab = tabs.DevicesTab(project, [])
    said = _changes(tab)
    tab.edit_device(2)
    assert said == [] and json.dumps(project, indent=2) == before


def test_a_changed_device_save_keeps_its_rows(qapp_or_skip, monkeypatch):
    from afterglow.gui import tabs
    from test_ok_marks_unsaved import _accepting
    project, _player, _names = _555_with_rows()
    project = project_devices.normalise_project(project)
    rows = copy.deepcopy(project["devices"][2]["layout_buttons"])

    def change(editor):
        editor.page_timing.input_delay.setValue(700)
    _accepting(monkeypatch, tabs.DeviceEditor, change)
    tabs.DevicesTab(project, []).edit_device(2)
    assert project["devices"][2]["input_delay"] == 700
    assert project["devices"][2]["layout_buttons"] == rows
