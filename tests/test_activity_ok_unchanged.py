"""OK in the activity editor with nothing changed leaves the activity as it was: no
empty keys it did not have, the devices it leaves alone in their saved order, and its
screen buttons in the form they were saved in. The editor once wrote `roles: {}`,
`leave: []`, `power_off_devices: []` and more into every activity it opened."""
from __future__ import annotations

import json

import pytest

import projects

REMOTES = ("harmony-900", "harmony-1100", "harmony-one", "harmony-650", "harmony-555",
           "harmony-515", "harmony-800", "harmony-688")


def _ok(project, index):
    from afterglow.gui.activity_wizard import ActivityEditor
    from afterglow.gui.tabs import project_remote
    editor = ActivityEditor(project["devices"], existing=project["activities"][index],
                            remote=project_remote(project),
                            activities=project["activities"])
    try:
        return editor._collect()
    finally:
        editor.deleteLater()


@pytest.mark.parametrize("remote", REMOTES)
def test_ok_with_nothing_changed_writes_nothing(remote, qapp_or_skip):
    project = projects.project_for(remote)
    for index, activity in enumerate(project["activities"]):
        before = json.dumps(activity, indent=2)
        # as the project file has it: the same text, keys in the same order
        assert json.dumps(_ok(project, index), indent=2) == before, activity["id"]


def test_the_devices_left_alone_keep_their_order(qapp_or_skip):
    project = projects.project_for("harmony-555")
    activity = project["activities"][0]
    activity["power_on_devices"] = ["tv"]
    activity["power_off_devices"] = []
    activity["power_leave_devices"] = ["bd", "amp"]      # not the Power table's order
    before = json.loads(json.dumps(activity))
    assert json.loads(json.dumps(_ok(project, 0))) == before


def test_screen_buttons_keep_the_form_they_were_saved_in(qapp_or_skip):
    project = projects.project_for("harmony-650")
    activity = next(a for a in project["activities"] if a.get("soft_buttons"))
    assert isinstance(activity["soft_buttons"][0], list)
    index = project["activities"].index(activity)
    assert _ok(project, index)["soft_buttons"] == activity["soft_buttons"]


def test_an_empty_key_the_activity_had_stays(qapp_or_skip):
    from afterglow.gui.activity_wizard import as_loaded
    loaded = {"roles": {}, "leave": []}
    assert as_loaded({"roles": {}, "leave": [], "hard_macros": {}}, loaded) == loaded


def test_a_project_without_pictures_gets_no_empty_list_of_them(qapp_or_skip):
    from types import SimpleNamespace

    from afterglow.gui.tabs import ActivitiesTab
    tab = SimpleNamespace(project={"devices": [], "activities": []})
    ActivitiesTab._keep_assets(tab, SimpleNamespace(_assets=[]))
    assert "assets" not in tab.project
    tab.project["assets"] = []                    # one it had stays
    ActivitiesTab._keep_assets(tab, SimpleNamespace(_assets=[]))
    assert tab.project["assets"] == []


@pytest.mark.parametrize("flags_last", (True, False))
def test_an_1100_activitys_properties_keep_their_order(flags_last, qapp_or_skip):
    # the screens page once wrote its flags after the other properties, and the next OK
    # wrote them in the properties editor's order: six lines moved, once
    project = projects.project_for("harmony-1100")
    flags = {"ControlGroup_Transport": "True", "ControlGroup_Numbers": "True",
             "ControlGroup_GameController": "False", "ControlGroup_Discs": "False"}
    own = {"PowerOffUnusedDevices": "True"}
    project["activities"][0]["properties"] = {**own, **flags} if flags_last \
        else {**flags, **own}
    before = json.dumps(project["activities"][0], indent=2)
    assert json.dumps(_ok(project, 0), indent=2) == before
