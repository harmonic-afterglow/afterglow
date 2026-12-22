"""Moving a project to another remote keeps what that remote can do and lists the rest.

The target here is a made-up remote cut down from the Harmony 900's profile - fewer keys,
no touchscreen, no RF, no remote-kept settings, fewer types, an IR backend that cannot
send NEC - so every kind of loss happens at once and each has to be reported.
"""
from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace

import pytest

from afterglow import ir_signal, migrate, paths, remotes


def _small_remote(**changes):
    data = json.loads(remotes.profile_path("harmony-900").read_text(encoding="utf-8"))
    data.update(id="small", model="Small Remote", status="experimental",
                identity={"arch": 15, "skin": 99})
    data["capabilities"] = {"hard_keys": True}
    vocabulary = data["vocabulary"]
    vocabulary["hard_keys"] = ["VolumeUp", "VolumeDown", "Menu", "SkipForward"]
    vocabulary["hard_key_layout"] = []
    vocabulary["device_types"] = {"Television": "Television",
                                  "HomeAppliance": "Home appliance"}
    vocabulary["activity_types"] = [["Watch TV", "VirtualTelevisionN"],
                                    ["Custom", "VirtualGeneric"]]
    data["properties"]["device"].pop("Dimmer")
    # No RF and none of the 900's own settings files: its interface says so.
    data["preferences"] = {}
    data["interface"]["settings"] = ["output_file", "owner", "language"]
    # No touchscreen, and so no page of screen buttons or favourites.
    data["interface"]["activity_pages"] = [
        page for page in data["interface"]["activity_pages"]
        if page not in ("screen_buttons", "favourites")]
    profile = remotes._from_json(data)
    return replace(profile, **changes) if changes else profile


def _nec(command):
    return ir_signal.protocol_signal("nec1", {"address": 1, "command": command})


def _project():
    return {
        "settings": {"remote": "harmony-900", "rf": {
            "receivers": [{"label": "1", "mac": "00:04:20:e0:00:0b:82:7b"}],
            "assign": {"2": "1:0"}}, "sound": "1", "first_name": "A"},
        "devices": [
            {"schema": "afterglow-project-device/1", "id": "1", "label": "TV",
             "type": "Television", "mfr": "T", "model": "M",
             "commands": [["VolumeUp", "VolumeUp", "", "", "VolumeUp"],
                          ["Next", "Next", "", "", "Skip"],
                          ["Guide", "Guide", "", "", "Guide"]],
             "signals": {"VolumeUp": _nec(1), "Next": _nec(2), "Guide": _nec(3)},
             "properties": {"IsDisplayDevice": "true", "PressPreSilence": "0"}},
            {"schema": "afterglow-project-device/1", "id": "2", "label": "Lamp",
             "type": "Light", "mfr": "T", "model": "L",
             "commands": [["On", "On", "", "", None]], "signals": {"On": _nec(4)},
             "properties": {"Dimmer": "false"}},
        ],
        "activities": [{
            "id": "10", "label": "Watch", "type": "VirtualDvd", "display": "1",
            "control": "1", "hard_macros": {"Guide": [["command", "1", "Guide"]],
                                            "Menu": [["command", "1", "Next"]]},
            "soft_buttons": [["Lamp on", "2", "On"]], "bound_keys": ["Guide", "Menu"]}],
    }


def _changes(report, subject):
    return [row for row in report if row["subject"] == subject]


def test_the_original_project_is_left_as_it_was():
    project = _project()
    before = deepcopy(project)
    migrated, _report = migrate.migrate(project, _small_remote())
    assert project == before
    assert migrated["settings"]["remote"] == "small"


def test_every_loss_is_in_the_report():
    migrated, report = migrate.migrate(_project(), _small_remote())
    tv, watch = migrated["devices"][0], migrated["activities"][0]

    # an old key name is renamed first, so it survives under the name the remote uses
    assert [row["change"] for row in _changes(report, "Physical keys")] == ["renamed"]
    assert tv["commands"][1][4] == "SkipForward"
    # a key the remote does not have loses its binding, and says so
    assert tv["commands"][2][4] is None
    assert "Guide" not in watch["hard_macros"] and watch["bound_keys"] == ["Menu"]
    # types it lacks fall back to the most generic one it has
    assert migrated["devices"][1]["type"] == "HomeAppliance"
    assert watch["type"] == "VirtualGeneric"
    # no touchscreen, no RF, no remote-kept settings
    assert "soft_buttons" not in watch
    assert migrated["settings"]["rf"] == "front"
    assert "sound" not in migrated["settings"] and migrated["settings"]["first_name"] == "A"
    # a property the source has and the target lacks goes; one nobody catalogues stays
    assert "Dimmer" not in migrated["devices"][1]["properties"]
    assert tv["properties"]["PressPreSilence"] == "0"
    assert {row["change"] for row in report} == {"renamed", "substituted", "removed"}
    assert all(row["detail"] for row in report)


def test_commands_the_target_cannot_send_go_with_whatever_sends_them():
    small = _small_remote()
    target = replace(small, infrared={"native_protocols": [], "waveform": None},
                     capabilities={"hard_keys": True, "touchscreen": True},
                     interface={**small.interface, "activity_pages": [
                         *small.interface["activity_pages"], "screen_buttons"]})
    migrated, report = migrate.migrate(_project(), target)
    assert all(not device["signals"] for device in migrated["devices"])
    assert all(not device["commands"] for device in migrated["devices"])
    watch = migrated["activities"][0]
    assert watch["hard_macros"] == {} and watch["soft_buttons"] == []
    lost = [row["detail"] for row in report if "cannot send this command" in row["detail"]]
    assert len(lost) == 4


def test_a_remote_that_cannot_be_built_for_is_refused():
    with pytest.raises(remotes.NotBuildable):
        migrate.migrate(_project(), _small_remote(status=remotes.READ_ONLY))


def test_migrating_to_the_same_remote_changes_nothing_a_user_made(configs, unpacked):
    """A real imported project moved to the remote it came from is the identity."""
    from afterglow.importer import build_project
    project = build_project(str(unpacked(configs[0])))
    migrated, report = migrate.migrate(project, remotes.get("harmony-900"))
    assert report == []
    assert migrated == project


# the interface
def test_the_remote_is_shown_above_the_tabs_and_not_set_on_one(qapp_or_skip):
    from afterglow.gui.remote_bar import RemoteBar
    from afterglow.gui.tabs import SettingsTab
    assert not hasattr(SettingsTab({"settings": {}}), "remote")
    bar = RemoteBar()
    bar.set_profile(remotes.get("harmony-900"))
    assert "Harmony 900" in bar.name.text() and "verified" in bar.status.text()
    bar.set_profile(_small_remote())
    assert "experimental" in bar.status.text() and "saves what is on" in bar.note.text()


def test_the_review_lists_every_change_by_what_it_happens_to(qapp_or_skip):
    from afterglow.gui.remote_bar import MigrationDialog
    _migrated, report = migrate.migrate(_project(), _small_remote())
    dialog = MigrationDialog(remotes.get("harmony-900"), _small_remote(), report)
    shown = sum(dialog.tree.topLevelItem(i).childCount()
                for i in range(dialog.tree.topLevelItemCount()))
    assert shown == len(report)
    assert dialog.save.text() == "Save as new project..."


def test_a_device_saved_in_the_editor_moves_to_a_remote_with_fewer_keys(qapp_or_skip):
    """Moving a Harmony 900 project to the One failed with "'tuple' object does not
    support item assignment": a device saved in the editor kept its command rows as
    tuples, and dropping the colour keys the One has not wrote into them."""
    from afterglow import ir_signal, migrate, remotes
    from afterglow.gui.device_editor import DeviceEditor
    signal = ir_signal.protocol_signal("nec1", {"address": 1, "command": 1})
    device = {"schema": "afterglow-project-device/1", "id": "1", "label": "Box",
              "type": "SetTopBox", "mfr": "T", "model": "M",
              "commands": [["Red", "Red", "", "", "Red"], ["Menu", "Menu", "", "", "Menu"]],
              "signals": {"Red": signal, "Menu": signal}}
    project = {"settings": {"remote": "harmony-900"}, "devices": [device], "activities": []}
    project["devices"][0] = DeviceEditor([], existing=device, project=project)._collect()
    moved, report = migrate.migrate(project, remotes.get("harmony-one"))
    rows = {row[0]: row[4] for row in moved["devices"][0]["commands"]}
    assert rows == {"Red": None, "Menu": "Menu"}
    assert any("Red" in row["detail"] for row in report)


def _screen_project(remote, skin=None):
    project = _project()
    project["settings"] = {"remote": remote, **({"skin": skin} if skin else {})}
    project["activities"][0].update(
        soft_buttons=[{"label": "Menu", "device": "1", "command": "Menu", "icon": "myTV"},
                      None, {"label": "Guide", "device": "1", "command": "Guide"}],
        image_buttons=[["BBC One", "channel", "101", "bbc.png"]])
    return project


@pytest.mark.parametrize("source, target", [("harmony-650", "harmony-700"),
                                            ("harmony-one", "harmony-650"),
                                            ("harmony-900", "harmony-700")])
def test_a_650_or_700_keeps_screen_buttons_and_favourites_as_far_as_it_shows_them(
        source, target):
    """The 650 and 700 have pages of both, with no touchscreen: buttons and favourites
    come along, losing only what these screens cannot draw - icons, logos, gaps."""
    migrated, report = migrate.migrate(_screen_project(source), target)
    watch = migrated["activities"][0]
    assert watch["soft_buttons"] == [{"label": "Menu", "device": "1", "command": "Menu"},
                                     {"label": "Guide", "device": "1", "command": "Guide"}]
    assert watch["image_buttons"] == [["BBC One", "channel", "101", ""]]
    details = " ".join(row["detail"] for row in report)
    assert "touchscreen" not in details
    assert "icons" in details and "logos" in details and "gaps" in details


@pytest.mark.parametrize("target", ["harmony-650", "harmony-700", "harmony-555"])
def test_an_icon_only_button_shows_its_command_s_name_where_icons_are_not_drawn(target):
    """A 900's icon-only buttons are read as lists, an 1100's within its groups: both
    kept their icon and an empty label on a remote that draws labels alone, so they
    were built as blank buttons with no row in the review. Such a button takes its
    command's label as the device has it, else the command's name - never one made up."""
    project = {"settings": {"remote": "harmony-900"},
               "devices": [{"id": "d1", "label": "Box", "type": "Television", "commands": [
                   ["ChannelUp", "Channel Up", "", "", None],
                   ["Teletext", "", "", "", None]]}],
               "activities": [{"id": "a1", "label": "Watch", "control": "d1",
                               "soft_buttons": [["", "d1", "ChannelUp", "arrow_up"],
                                                ["", "d1", "Teletext", "teletext_on"],
                                                ["Mine", "d1", "Teletext", "tv"]]},
                              {"id": "a2", "label": "Films", "control": "d1",
                               "screen_groups": [["Misc", [
                                   {"slot": "SideBarRight4", "label": "", "icon": "eject",
                                    "device": "d1", "command": "ChannelUp"},
                                   {"label": "", "icon": "star",
                                    "macro": [["command", "d1", "Teletext"]]}]]]}]}
    moved, report = migrate.migrate(project, target)
    watch, films = moved["activities"]
    assert [entry[0] for entry in watch["soft_buttons"]] == ["Channel Up", "Teletext",
                                                              "Mine"]
    assert not any(entry[3] for entry in watch["soft_buttons"])
    grouped = films["soft_buttons"]             # the groups made one list (cause E)
    assert grouped[0]["label"] == "Channel Up" and "icon" not in grouped[0]
    assert grouped[1]["label"] == "" and "icon" not in grouped[1]
    rows = {row["subject"]: row["detail"] for row in report}
    assert "3 screen button icons" in rows["Activity 'Watch'"]
    assert "2 that had no label now show their command's name" in rows["Activity 'Watch'"]
    assert "no command to name them by" in rows["Activity 'Films'"]
    # a remote that draws icons keeps them as they were
    kept, _report = migrate.migrate(project, "harmony-one")
    assert kept["activities"][0]["soft_buttons"][0] == ["", "d1", "ChannelUp", "arrow_up"]


def _grouped_1100_activity():
    """An 1100 activity's screen as its importer gives it: groups (the tabs), each
    repeating the sidebar, and the number pad's buttons drawn by their place."""
    sidebar = [{"slot": "SideBarRight1", "label": "Gids", "device": "d1",
                "command": "Guide"},
               {"slot": "SideBarRight4", "label": "", "icon": "eject", "device": "d1",
                "command": "Eject"}]
    return {"settings": {"remote": "harmony-1100", "skin": 62},
            "devices": [{"id": "d1", "label": "Player", "type": "DVD", "commands": [
                ["Guide", "Guide", "", "", None], ["Eject", "Eject", "", "", None],
                ["Play", "Afspelen", "", "", None], ["Aspect", "Aspect", "", "", None],
                *[[str(digit), str(digit), "", "", None] for digit in range(10)]]}],
            "activities": [{"id": "a1", "label": "Film", "control": "d1",
                            "screen_groups": [
                                ["Misc", [*sidebar, {"label": "Aspect", "position": 0,
                                                     "device": "d1", "command": "Aspect"}]],
                                ["Transport", [*sidebar, {"slot": "Play", "label": "",
                                                          "device": "d1",
                                                          "command": "Play"}]],
                                ["Numbers", [*sidebar, *[
                                    {"slot": f"Number{digit}", "label": "", "device": "d1",
                                     "command": str(digit)} for digit in range(10)]]]]}]}


@pytest.mark.parametrize("target", ["harmony-650", "harmony-700", "harmony-one",
                                    "harmony-800", "harmony-555"])
def test_the_1100_s_groups_of_buttons_become_one_list_where_none_are_shown(target):
    """Measured on an 1100 moved to the 650: its build had every button, but the sidebar
    once a group and the number pad as ten blank buttons, which the 650's importer then
    read back as favourite channels (29 buttons came back as 19). Each button is listed
    once, and one the 1100 drew by its place takes its command's name."""
    moved, report = migrate.migrate(_grouped_1100_activity(), target)
    film = moved["activities"][0]
    assert "screen_groups" not in film
    labels = [entry["label"] for entry in film["soft_buttons"]]
    assert labels == ["Gids", "Eject" if not remotes.get(target).screen_icons else "",
                      "Aspect", "Afspelen", *[str(digit) for digit in range(10)]]
    assert not any("slot" in entry or "position" in entry for entry in film["soft_buttons"])
    said = " ".join(row["detail"] for row in report if row["subject"] == "Activity 'Film'")
    assert "3 groups of screen buttons made one list of 14" in said
    assert "4 repeated in more than one group are listed once" in said
    assert "11 that the remote drew by their place" in said


def test_the_900_keeps_the_1100_s_groups():
    moved, _report = migrate.migrate(_grouped_1100_activity(), "harmony-900")
    assert len(moved["activities"][0]["screen_groups"]) == 3


def test_a_remote_with_pages_of_its_own_keeps_icons_logos_and_gaps():
    migrated, report = migrate.migrate(_screen_project("harmony-900"), "harmony-one")
    watch = migrated["activities"][0]
    assert watch["soft_buttons"][1] is None and watch["soft_buttons"][0]["icon"] == "myTV"
    assert watch["image_buttons"][0][3] == "bbc.png"


def test_the_model_comes_along_only_where_the_target_has_it():
    """A 600 project (skin 71) moved to the 700 is for a 700, not for a skin the 700's
    build refuses; moved within its own remote it stays a 600."""
    to_700, report = migrate.migrate(_screen_project("harmony-650", skin=71), "harmony-700")
    assert "skin" not in to_700["settings"]
    # being the target's own is what moving to it means, not a change to report:
    # "skin 71 is not a Harmony 700's" was a row
    assert not any(row["subject"] == "Remote model" for row in report)
    same, _report = migrate.migrate(_screen_project("harmony-650", skin=71), "harmony-650")
    assert same["settings"]["skin"] == 71
    chosen, _report = migrate.migrate(_screen_project("harmony-650", skin=71), "harmony-650",
                                      skin=75)
    assert chosen["settings"]["skin"] == 75


def test_the_board_comes_along_only_where_the_target_is_made_on_it():
    """An 1100 project names its board (0.5.0); moved to the 900 it kept it, and every
    build and the space bar stopped on "Harmony 900 is not made on board 0.5.0", with
    nothing in the window to change it. The board follows the model, as the skin does."""
    project = _screen_project("harmony-1100", skin=62)
    project["settings"]["board"] = "0.5.0"
    to_900, report = migrate.migrate(project, "harmony-900")
    assert "board" not in to_900["settings"] and "skin" not in to_900["settings"]
    assert not any("board" in row["detail"].lower() for row in report)
    kept, _report = migrate.migrate(project, "harmony-1100")
    assert kept["settings"]["board"] == "0.5.0"


def test_a_board_the_model_is_not_made_on_is_a_worded_problem():
    """Said for the person, not "may be a fault in Afterglow": the way out is theirs."""
    from afterglow.backends.v1 import Backend
    from afterglow.problems import Problem, explain
    with pytest.raises(Problem) as raised:
        Backend._as_sold(remotes.get("harmony-900"), {"board": "0.5.0"})
    said = explain(raised.value, "build")
    assert not said.fault and "Change Remote" in said.text
    assert "fault" not in said.full.lower()


@pytest.mark.parametrize("source, target, old, new", [
    ("harmony-525", "harmony-900", "NumberStar", "NumberPlus"),
    ("harmony-900", "harmony-525", "NumberPlus", "NumberStar"),
    ("harmony-550", "harmony-900", "PageUp", "UpArrow")])
def test_a_renamed_key_stays_bound_in_the_activities_that_route_it(
        source, target, old, new):
    """A device's key the target calls by another name moved to the new name, but an
    imported activity's `bound_keys` kept the old one, which the target does not have
    and dropped: the key went dead in every such activity while the review said "1
    binding moved". The activity's binding is renamed with the device's."""
    project = {"settings": {"remote": source},
               "devices": [{"id": "d1", "label": "Box", "type": "Television",
                            "commands": [["Tilde", "Tilde", "", "", [old]]]}],
               "activities": [{"id": "a1", "label": "Watch", "control": "d1",
                               "bound_keys": [old, "VolumeUp"], "hard_macros": {}}]}
    moved, _report = migrate.migrate(project, target)
    renamed = moved["devices"][0]["commands"][0][4]
    assert renamed == [new]
    assert new in moved["activities"][0]["bound_keys"]
    assert old not in moved["activities"][0]["bound_keys"]


@pytest.mark.parametrize("target, said", [("harmony-555", True), ("harmony-one", True),
                                           ("harmony-900", True), ("harmony-700", False)])
def test_a_wait_between_devices_the_target_does_not_use_is_said(target, said):
    """The 650's and 700's wait before the next device was dropped on every other remote
    without a word. It stays in the project, and the review says it is not used there."""
    project = {"settings": {"remote": "harmony-650"},
               "devices": [{"id": "1", "label": "TV", "inter_device_delay": 500,
                            "commands": []},
                           {"id": "2", "label": "Amp", "commands": []}],
               "activities": []}
    moved, report = migrate.migrate(project, target)
    assert moved["devices"][0]["inter_device_delay"] == 500
    rows = [row for row in report if row["subject"] == "Waits between devices"]
    assert bool(rows) is said
    if said:
        assert rows[0]["change"] == "hidden" and "TV" in rows[0]["detail"] \
            and "Amp" not in rows[0]["detail"]


def test_the_report_names_keys_and_settings_as_the_remote_prints_them():
    """It said "UpArrow, DownArrow, NumberPlus" of the 900's Page up, Page down and Clear,
    and "time_format" of its Clock setting."""
    project = {"settings": {"remote": "harmony-900", "time_format": "nonsense"},
               "devices": [{"id": "tv", "label": "TV", "commands": [
                   ["PageUp", "PageUp", "", "", "UpArrow"],
                   ["Clear", "Clear", "", "", "NumberPlus"]]}],
               "activities": []}
    _moved, report = migrate.migrate(project, "harmony-1100")
    details = " ".join(row["detail"] for row in report)
    assert "Clear (+)" in details and "NumberPlus" not in details
    assert "Clock" in details and "time_format" not in details


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-700"])
def test_a_gap_between_screen_buttons_closes_up_in_a_650_or_700_build(remote):
    """These pages fill their places in turn; a gap a project brings - hand-made, or
    from a remote that keeps them - is closed up, not a crash."""
    import importlib
    household = importlib.import_module("test_harmony_650")._household()
    compose = importlib.import_module("afterglow.backends.harmony_650.compose")
    buttons = household["activities"][0].get("soft_buttons") or []
    household["activities"][0]["soft_buttons"] = [None, *buttons, None]
    built = compose.build(household, directory=paths.scaffolds(remote),
                          stamp_fields=(0, 0, 12, 0, 0, 2026))
    assert built["image"] and built["skipped"] == []


@pytest.mark.parametrize("target", ["harmony-one", "harmony-650", "harmony-700",
                                    "harmony-900"])
def test_the_5xx_clear_key_lands_on_the_clear_key(target):
    """The 515, 525 and Xbox 360 call the key left of 0 NumberStar ("* clear") and the
    555 Clear, these remotes NumberPlus ("Clear (+)"): a command on it was dropped, as a
    key the target does not have."""
    project = {"settings": {"remote": "harmony-900"}, "activities": [],
               "devices": [{"id": "tv", "label": "TV", "commands": [
                   ["Clear", "Clear", "", "", "NumberStar"],
                   ["Back", "Back", "", "", "Clear"]]}]}
    moved, report = migrate.migrate(project, target)
    assert [row[4] for row in moved["devices"][0]["commands"]] == ["NumberPlus"] * 2
    assert not [row for row in report if row["change"] == "removed"]


def test_key_alias_collision_requires_a_choice_before_build(tmp_path):
    import projects
    from afterglow.build_service import ConfigBuildService
    from afterglow.problems import Problem

    project = projects.project_for("harmony-900")
    on, off = project["devices"][0]["commands"][:2]
    on[4], off[4] = ["NumberStar", "VolumeUp"], "Clear"
    moved, report = migrate.migrate(project, "harmony-900")
    message = next(row["detail"] for row in report if row["change"] == "todo")
    assert "PowerOn" in message and "PowerOff" in message and "Clear (+)" in message
    assert moved["devices"][0]["commands"][0][4] == ["NumberPlus", "VolumeUp"]
    with pytest.raises(Problem, match="PowerOn.*PowerOff"):
        ConfigBuildService(tmp_path).build(moved)


def test_favourites_come_along_to_a_remote_that_shows_them_on_the_activity_s_screen():
    """The 1100 and the 1000 have no editor page of favourites: they are a corner of the
    activity's screen. A move dropped them, saying the remote has none."""
    project = _screen_project("harmony-one")
    for target in ("harmony-1100", "harmony-1000"):
        migrated, report = migrate.migrate(project, target)
        assert migrated["activities"][0]["image_buttons"][0][:3] == [
            "BBC One", "channel", "101"], target
        assert not any("favourites" in row["detail"] for row in report)


def test_an_imported_activity_gets_the_tabs_of_a_remote_that_has_them():
    """A 900's import says its properties are complete. On the 1000 that read as an
    activity with none of its screens: a page of buttons alone, its favourites hidden."""
    from afterglow import remotes
    project = _screen_project("harmony-900")
    project["activities"][0].update(type="VirtualTelevisionN", properties_complete=True,
                                    properties={})
    migrated, _report = migrate.migrate(project, "harmony-1000")
    shown = [tab["group"] for tab in remotes.get("harmony-1000").shown_tabs(
        migrated["activities"][0])]
    assert shown == ["Transport", "Numbers", "Favorites", "Misc"]
    # one that came from a remote with tabs keeps exactly the ones it had
    project["activities"][0]["properties"] = {"ControlGroup_Misc": "True"}
    migrated, _report = migrate.migrate(project, "harmony-1000")
    assert migrated["activities"][0]["properties_complete"] is True
