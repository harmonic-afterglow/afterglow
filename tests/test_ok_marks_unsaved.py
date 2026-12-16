"""OK in an editor marks the project unsaved only when it changed something: an
untouched OK left the title's star and "Unsaved changes" though the file it then saved
was the same."""
from __future__ import annotations

import pytest

import projects

REMOTES = ("harmony-900", "harmony-1100", "harmony-one", "harmony-650", "harmony-555")


def _accepting(monkeypatch, cls, change=lambda editor: None):
    def exec_(editor):
        change(editor)
        editor.accept()
        return int(editor.result_spec is not None)
    monkeypatch.setattr(cls, "exec", exec_)


def _changes(tab):
    said = []
    tab.changed.connect(lambda: said.append(True))
    return said


@pytest.mark.parametrize("remote", REMOTES)
def test_an_untouched_activity_ok_changes_nothing(remote, qapp_or_skip, monkeypatch):
    from afterglow.gui import tabs
    project = projects.project_for(remote)
    _accepting(monkeypatch, tabs.ActivityEditor)
    tab = tabs.ActivitiesTab(project)
    said = _changes(tab)
    for index in range(len(project["activities"])):
        tab.edit_activity(index)
    assert said == []


def test_a_real_activity_edit_marks_it(qapp_or_skip, monkeypatch):
    from afterglow.gui import tabs
    project = projects.project_for("harmony-900")
    _accepting(monkeypatch, tabs.ActivityEditor,
               lambda editor: editor.p0.label_edit.setText("Watch the News"))
    tab = tabs.ActivitiesTab(project)
    said = _changes(tab)
    tab.edit_activity(0)
    assert said == [True] and project["activities"][0]["label"] == "Watch the News"


def _device_ok(monkeypatch, result):
    from afterglow.gui import tabs

    def exec_(editor):
        editor.result_spec = result(editor)
        return 1
    monkeypatch.setattr(tabs.DeviceEditor, "exec", exec_)
    for name in ("removed_commands", "renames", "removed_inputs", "input_renames"):
        monkeypatch.setattr(tabs.DeviceEditor, name,
                            lambda _self: [] if name.startswith("removed") else {})
    monkeypatch.setattr(tabs.DeviceEditor, "rf_token", lambda _self: None, raising=False)


def test_a_device_ok_that_gives_back_the_same_device_marks_nothing(qapp_or_skip,
                                                                   monkeypatch):
    # what the device editor's own OK writes for an untouched device is not yet the
    # device as it was (defaults, the code column): this is the marking alone
    import copy

    from afterglow.gui import tabs
    project = projects.project_for("harmony-1100")
    before = copy.deepcopy(project["devices"][0])
    _device_ok(monkeypatch, lambda editor: copy.deepcopy(before))
    tab = tabs.DevicesTab(project, [])
    said = _changes(tab)
    tab.edit_device(0)
    assert said == []
    _device_ok(monkeypatch, lambda editor: dict(copy.deepcopy(before), label="Den TV"))
    tab.edit_device(0)
    assert said == [True]


ALL = ("harmony-900", "harmony-1100", "harmony-one", "harmony-515", "harmony-520",
       "harmony-525", "harmony-550", "harmony-555", "harmony-650", "harmony-700",
       "harmony-800", "harmony-xbox360")


def _opened(remote):
    """The household as the window has it once opened (normalise_project)."""
    from afterglow import project_devices
    return project_devices.normalise_project(projects.project_for(remote))


@pytest.mark.parametrize("remote", ALL)
def test_an_untouched_device_save_leaves_the_device_as_it_was(remote, qapp_or_skip,
                                                              monkeypatch):
    # the editor wrote its defaults (always_on, delays, timing), the code column it
    # fills in, and its own key order into every device it opened
    import json

    from afterglow.gui import tabs
    project = _opened(remote)
    before = json.dumps(project, indent=2)
    _accepting(monkeypatch, tabs.DeviceEditor)
    tab = tabs.DevicesTab(project, [])
    said = _changes(tab)
    for index in range(len(project["devices"])):
        tab.edit_device(index)
    assert said == []
    assert json.dumps(project, indent=2) == before


def test_a_changed_timing_is_written_and_marks_it(qapp_or_skip, monkeypatch):
    from afterglow.gui import tabs
    project = _opened("harmony-555")
    assert "input_delay" not in project["devices"][0]

    def change(editor):
        editor.page_timing.input_delay.setValue(700)
    _accepting(monkeypatch, tabs.DeviceEditor, change)
    tab = tabs.DevicesTab(project, [])
    said = _changes(tab)
    tab.edit_device(0)
    assert said == [True] and project["devices"][0]["input_delay"] == 700
    # and nothing else it did not have
    assert "always_on" not in project["devices"][0]


def test_a_layout_key_set_to_do_nothing_survives_a_device_save(qapp_or_skip, monkeypatch):
    # the clean-up after a removed command ran on every Save, removed or not, and took
    # the empty key - "does nothing" in a layout - so it went back to its default
    import json

    from afterglow.gui import tabs
    project = _opened("harmony-555")
    project["activities"][0]["layouts"] = {"sound": {"hard_macros": {"VolumeMute": []}}}
    before = json.dumps(project, indent=2)
    _accepting(monkeypatch, tabs.DeviceEditor)
    tabs.DevicesTab(project, []).edit_device(1)
    assert json.dumps(project, indent=2) == before
