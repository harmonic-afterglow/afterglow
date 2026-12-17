"""A removal tidies only what it emptied itself. A key someone set to do nothing - an
empty list, in an activity's keys or a Sound or Picture layout's - stays so; a key whose
steps the removal took out goes back to its default, and the removal counts it. Every
removal anywhere in a project gave every key set to do nothing its default back."""
from __future__ import annotations

import projects
from afterglow import project_devices
from afterglow import project_references as refs


def _opened(remote):
    return project_devices.normalise_project(projects.project_for(remote))


def test_a_5xx_layout_key_set_to_do_nothing_stays_so():
    project = _opened("harmony-555")
    watch, movie = project["activities"][0], project["activities"][1]
    # as a 5xx import stores a layout: keys changed from the default, one set to nothing
    watch["layouts"] = {"sound": {"hard_macros": {
        "VolumeMute": [], "VolumeUp": [["command", "amp", "VolumeUp"]]}}}
    movie["layouts"] = {"picture": {"hard_macros": {"Info": []}}}
    gone = refs.remove(project, refs.COMMAND, "amp", ["VolumeUp"])
    assert watch["layouts"] == {"sound": {"hard_macros": {"VolumeMute": []}}}
    assert movie["layouts"] == {"picture": {"hard_macros": {"Info": []}}}
    assert gone.defaulted == 1


def test_a_900_activity_key_set_to_do_nothing_stays_so():
    project = _opened("harmony-900")
    watch, movie = project["activities"][0], project["activities"][1]
    watch["hard_macros"]["Menu"] = []                  # does nothing, on purpose
    movie["hard_macros"]["Exit"] = []
    gone = refs.remove(project, refs.COMMAND, "bd", ["Popcorn"])
    assert "Guide" not in movie["hard_macros"]         # its one step went: the default
    assert movie["hard_macros"]["Exit"] == []
    assert watch["hard_macros"]["Menu"] == []
    assert gone.defaulted == 1


def test_screen_buttons_and_favourites_empty_on_purpose_stay():
    project = _opened("harmony-900")
    watch = project["activities"][0]
    kept_macro = {"label": "Nothing yet", "macro": []}
    watch["soft_buttons"] = [*watch["soft_buttons"], kept_macro, None, None]
    watch["image_buttons"] = [["Later", "macro", []]]
    refs.remove(project, refs.COMMAND, "bd", ["Popcorn"])
    assert watch["soft_buttons"][-3:] == [kept_macro, None, None]
    assert watch["image_buttons"] == [["Later", "macro", []]]


def test_a_button_the_removal_emptied_still_goes():
    project = _opened("harmony-900")
    watch = project["activities"][0]
    watch["soft_buttons"] = [["Guide", "tv", "Guide"],
                             {"label": "Pop", "macro": [["command", "bd", "Popcorn"]]}]
    refs.remove(project, refs.COMMAND, "bd", ["Popcorn"])
    assert watch["soft_buttons"] == [["Guide", "tv", "Guide"]]


def test_removing_a_device_leaves_keys_set_to_do_nothing():
    project = _opened("harmony-555")
    watch = project["activities"][0]
    watch["layouts"] = {"sound": {"hard_macros": {"VolumeMute": []}}}
    project_devices.remove_device(project, "bd")
    assert watch["layouts"] == {"sound": {"hard_macros": {"VolumeMute": []}}}


def test_the_device_editor_says_how_many_keys_go_back(qapp_or_skip):
    from afterglow.gui.device_wizard import DeviceEditor
    project = _opened("harmony-900")
    project["activities"][1]["hard_macros"]["Exit"] = []
    editor = DeviceEditor([], existing=project["devices"][2], project=project)
    editor.removed_commands = lambda: ["Popcorn"]
    editor.removed_inputs = lambda: []
    assert editor._keys_defaulted() == 1
    assert project["activities"][1]["hard_macros"]["Guide"]   # the copy, not the project
