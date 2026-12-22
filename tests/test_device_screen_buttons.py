"""A device's own page of buttons on the remote's screen.

Logitech's configurations put a chosen few of a device's commands on its page - 131 of
the 144 devices in the donors - in an order of their own (134 of 144 differ from the
command list), under names of their own, with gaps (9) and now and then one command
twice (3). The page used to be rebuilt from the command list, so an imported Harmony 900
came back with every command on it: a reporter's 16 hand-picked Spanish buttons became 44
raw command names in alphabetical order.
"""
from __future__ import annotations

import contextlib
import copy
import io
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from afterglow import ir_signal, project_devices

from conftest import entries_of


def _device(rows, **extra):
    return {"commands": [[name, label, "", "", None] for name, label in rows], **extra}


# the page a device has
def test_without_a_page_of_its_own_a_device_shows_its_labelled_commands_in_order():
    device = _device([("PowerOn", "On"), ("Guide", ""), ("Menu", "Menu")],
                     icons={"Menu": "Settings"})
    assert project_devices.screen_buttons(device) == [
        ["PowerOn", "On"], ["Menu", "Menu", "Settings"]]


def test_a_page_of_its_own_is_kept_as_it_is_less_what_the_device_lost():
    device = _device([("PowerOn", "On"), ("Guide", "Guide")], screen_buttons=[
        None, ["Guide", "TV guide"], ["Gone", "Gone"], ["Guide", "Again"], None, None])
    # a gap before the first button is Logitech's; gaps after the last are nothing
    assert project_devices.screen_buttons(device) == [
        None, ["Guide", "TV guide"], ["Guide", "Again"]]


def test_an_empty_page_of_its_own_stays_empty():
    device = _device([("PowerOn", "On")], screen_buttons=[])
    assert project_devices.screen_buttons(device) == []


def test_a_renamed_or_removed_command_is_followed_on_the_page():
    device = _device([("A", "A"), ("B", "B")],
                     screen_buttons=[["A", "Ay"], None, ["B", "Bee"], ["A", "Again"]])
    project_devices.rename_screen_command(device, "A", "Alpha")
    assert device["screen_buttons"] == [["Alpha", "Ay"], None, ["B", "Bee"],
                                        ["Alpha", "Again"]]
    project_devices.rename_screen_command(device, "B", None)
    assert device["screen_buttons"] == [["Alpha", "Ay"], None, ["Alpha", "Again"]]


@pytest.mark.parametrize("page", ["Guide", [["Guide"]], [["Guide", 3]], [[1, "x"]],
                                  [["a", "b", "c", "d"]]])
def test_a_malformed_page_is_refused(page):
    device = {"schema": project_devices.SCHEMA, "commands": [], "signals": {},
              "screen_buttons": page}
    with pytest.raises(ValueError):
        project_devices.validate(device)


# Harmony 900 and 1100
def _pages(path) -> dict:
    zip_file = entries_of(path)
    name = next(n for n in zip_file.namelist() if n.endswith("UserConfiguration.xml"))
    root = ET.fromstring(zip_file.read(name))
    out = {}
    for device in root.findall("Device"):
        misc = [group for group in device.findall("Presentation/ControlGroup")
                if group.get("name") == "Misc"]
        out[device.findtext("Id")] = [
            (button.findtext("Position"), button.findtext("Label") or "",
             button.findtext("ActionId"), button.findtext("Icon"))
            for button in (misc[0].findall("Button") if misc else [])]
    return out


def _imported(config, unpacked):
    from afterglow import importer
    with contextlib.redirect_stdout(io.StringIO()):
        return importer.build_project(str(unpacked(config)))


def test_every_real_device_page_comes_back_as_logitech_laid_it_out(
        configs, unpacked, build):
    for index, config in enumerate(configs):
        project = _imported(config, unpacked)
        project["settings"].pop("remote", None)
        rebuilt = build(project, name=f"page-{index}.ezhex")
        assert _pages(rebuilt) == _pages(config), config.name


def test_every_real_1100_device_page_comes_back_too(configs_1100, unpacked, tmp_path):
    from afterglow.build_service import ConfigBuildService
    for index, config in enumerate(configs_1100):
        project = _imported(config, unpacked)
        out = tmp_path / f"1100-{index}.ezhex"
        project["settings"].update(out_file=str(out), first_name="T", last_name="U")
        with contextlib.redirect_stdout(io.StringIO()):
            ConfigBuildService(tmp_path, lambda _m: None).build(project)
        assert _pages(out) == _pages(config), config.name


def test_a_page_arranged_in_the_project_is_what_the_remote_is_given(
        a_config, unpacked, build):
    project = _imported(a_config, unpacked)
    project["settings"].pop("remote", None)
    device = project["devices"][0]
    first, second = (row[0] for row in device["commands"][:2])
    device["screen_buttons"] = [[second, "Second"], None, [first, "First", "Settings"],
                                [second, "Twice"]]
    page = _pages(build(project))[device["id"]]
    assert page == [
        ("0", "Second", f"{device['id']}_{second}_Hold", None),
        ("2", "First", f"{device['id']}_{first}_Hold", "Settings"),
        ("3", "Twice", f"{device['id']}_{second}_Hold", None)]


# Harmony One
@pytest.fixture(scope="module")
def one_project():
    from test_harmony_one_activities import PROJECT
    project = copy.deepcopy(PROJECT)
    project["devices"][0]["screen_buttons"] = [
        ["Menu", "Menu"], None, ["PowerOn", "PowerOn"], ["Guide", "Guide"]]
    return project


def test_the_one_draws_a_device_s_page_in_its_order_under_its_labels(one_project):
    from afterglow.backends.harmony_one import devices, hub
    project = copy.deepcopy(one_project)
    project["devices"][0]["screen_buttons"] = [
        ["Menu", "Set up"], None, ["PowerOn", "On"], ["Menu", "Again"]]
    lowered = devices.lowered_devices(project)
    frames = type("Frames", (), {"buttons": ["button"]})()
    pages = hub.device_pages(lowered, frames, {"button"}, font={})
    [page] = pages[0]
    # a gap is a place left empty, as on the 900 and 1100
    assert [button and (button["name"], button["label"]) for button in page] == [
        ("Menu", "Set up"), None, ("PowerOn", "On"), ("Menu", "Again")]
    # a device with no page of its own is drawn in the order its command list has
    hidden = {command["name"] for command in lowered[1]["commands"] if command.get("hidden")}
    assert [button["name"] for page in pages[1] for button in page if button] == [
        entry[0] for entry in project["devices"][1]["commands"] if entry[0] not in hidden]


def test_a_one_device_with_no_page_is_built_in_its_command_list_order(one_project, tmp_path):
    """Logitech's One pages are never in name order, so a device with no page of its own
    follows the project's command list; its commands' numbers stay in name order."""
    from afterglow.backends.harmony_one import devices, generate
    from test_harmony_one_import import _imported as imported
    project = copy.deepcopy(one_project)
    amp = project["devices"][1]
    amp["commands"] = list(reversed(amp["commands"]))
    listed = [entry[0] for entry in amp["commands"] if entry[1]]
    assert listed != sorted(listed)
    ids = [command["name"] for command in devices.lowered_devices(project)[1]["commands"]]
    assert ids == sorted(ids)
    back = imported(generate.build(project)["image"], tmp_path)["devices"][1]
    page = [entry[0] for entry in back["screen_buttons"]]
    # a command a key sends has no button, as on Logitech's pages
    assert len(page) > 2 and page != sorted(page)
    assert page == [name for name in listed if name in page]


def test_an_imported_one_page_keeps_its_order_through_a_build(one_project, tmp_path):
    """A page read off a configuration is built as it was read, whatever its order."""
    from afterglow.backends.harmony_one import generate
    from test_harmony_one_import import _imported as imported
    first = imported(generate.build(one_project)["image"], tmp_path / "a")
    page = first["devices"][0]["screen_buttons"]
    again = imported(generate.build(first)["image"], tmp_path / "b")
    assert again["devices"][0]["screen_buttons"] == page


def test_a_one_device_s_page_reads_back_in_its_order(one_project, tmp_path):
    from afterglow.backends.harmony_one import generate
    from test_harmony_one_import import _imported as imported
    project = imported(generate.build(one_project)["image"], tmp_path)
    # the gap included: nothing is drawn or bound there, and so nothing reads back
    assert project["devices"][0]["screen_buttons"] == [
        ["Menu", "Menu"], None, ["PowerOn", "PowerOn"], ["Guide", "Guide"]]


# the editor
def test_the_screen_page_arranges_a_device_s_buttons(qapp_or_skip):
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = [["PowerOn", "On", "", "", None], ["Guide", "", "", "", None],
            ["Menu", "Menu", "", "", None]]
    page = DeviceScreenPage({}, lambda: rows)
    # nothing arranged yet: the page the labels make, and nothing written for it
    assert page.entries() == [["PowerOn", "On"], ["Menu", "Menu"]]
    spec = {"screen_buttons": "stale"}
    page.apply(spec)
    assert "screen_buttons" not in spec

    page.sheet.set_current(0)
    # Guide, which has no label of its own (the list is by name, to be found)
    assert [page.commands.item(i).text() for i in range(page.commands.count())] == [
        "Guide", "Menu", "PowerOn"]
    page.commands.setCurrentRow(0)
    page._add()                             # after the picked button
    page._add_gap()                         # after the one just added
    page._moved(3, 0)                       # Menu to the front
    page.sheet.set_current(1)
    page._text_edited("Power")
    page.apply(spec)
    assert spec["screen_buttons"] == [["Menu", "Menu"], ["PowerOn", "Power"],
                                      ["Guide", "Guide"], None]

    # a command the Commands page no longer has leaves the page when it is next shown
    rows.pop(1)
    page.refresh()
    assert page.entries() == [["Menu", "Menu"], ["PowerOn", "Power"]]
    page._clear()
    page.apply(spec)
    assert spec["screen_buttons"] == []


def _rename(editor, old, new):
    table = editor.page_cmds.table
    for row in range(table.rowCount()):
        if table.item(row, 0).text() == old:
            table.item(row, 0).setText(new)
            return
    raise AssertionError(old)


def _delete(editor, name):
    table = editor.page_cmds.table
    row = next(r for r in range(table.rowCount()) if table.item(r, 0).text() == name)
    table.clearSelection()
    table.selectRow(row)
    editor.page_cmds._remove_selected()


def _edited_page(monkeypatch, change) -> list:
    """The page of a 900's device with Hall and Mute on it, after its editor was opened,
    changed and saved."""
    from afterglow.gui import tabs
    from test_ok_marks_unsaved import _accepting
    names = ("Hall", "Mute", "Surround")
    device = _device([(name, "") for name in names], id=1, label="Amp",
                     screen_buttons=[["Hall", "Hall"], ["Mute", "Quiet"]],
                     signals={name: ir_signal.protocol_signal(
                         "samsung32", {"address": 7, "command": n}, name=name)
                         for n, name in enumerate(names)})
    project = project_devices.normalise_project(
        {"devices": [device], "activities": [], "settings": {"remote": "harmony-900"}})
    _accepting(monkeypatch, tabs.DeviceEditor, change)
    tabs.DevicesTab(project, []).edit_device(0)
    return project["devices"][0]["screen_buttons"]


def test_a_rename_undone_keeps_the_page_s_button(qapp_or_skip, monkeypatch):
    """The page followed the first name and lost the button when it came back."""
    def change(editor):
        _rename(editor, "Hall", "Concert")
        editor.show_section("screen")
        _rename(editor, "Concert", "Hall")
    assert _edited_page(monkeypatch, change) == [["Hall", "Hall"], ["Mute", "Quiet"]]


@pytest.mark.parametrize("visit", [False, True], ids=["straight", "seen-between"])
def test_a_command_renamed_to_a_removed_ones_name_does_not_take_its_button(
        qapp_or_skip, monkeypatch, visit):
    def change(editor):
        _delete(editor, "Hall")
        if visit:
            editor.show_section("screen")
        _rename(editor, "Surround", "Hall")
    assert _edited_page(monkeypatch, change) == [["Mute", "Quiet"]]


def test_the_rest_of_the_commands_are_added_and_the_ones_on_the_page_are_grey(
        qapp_or_skip):
    """A tester cleared a full page down to the buttons they wanted: the other way round
    is to start from a few and add the rest - what has no button yet, at the end."""
    from afterglow.gui.device_screen import PAGE_ROLE, DeviceScreenPage
    rows = [["PowerOn", "On", "", "", None], ["Guide", "", "", "", None],
            ["Menu", "Menu", "", "", None]]
    page = DeviceScreenPage({"screen_buttons": [["Menu", "Menu"]]}, lambda: rows)

    def grey():                     # drawn quieter: the rows with a page mark
        return [page.commands.item(i).text() for i in range(page.commands.count())
                if page.commands.item(i).data(PAGE_ROLE)]
    assert grey() == ["Menu"]
    page.rest_action.trigger()
    assert page.entries() == [["Menu", "Menu"], ["PowerOn", "On"], ["Guide", "Guide"]]
    assert grey() == ["Guide", "Menu", "PowerOn"]
    page.rest_action.trigger()              # nothing left to add
    assert len(page.entries()) == 3


def test_the_rest_leaves_out_the_commands_a_key_sends_already(qapp_or_skip):
    """The digits were on the Xbox 360's number keys, and Add the rest gave them a
    button each as well: a command on a physical key has its place."""
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = [["Menu", "Menu", "", "", None], ["1", "", "", "", "1"],
            ["2", "", "", "", ["2", "Info"]], ["Guide", "", "", "", None]]
    page = DeviceScreenPage({"screen_buttons": [["Menu", "Menu"]]}, lambda: rows)
    page.rest_action.trigger()
    assert page.entries() == [["Menu", "Menu"], ["Guide", "Guide"]]


def test_the_screen_page_keeps_an_imported_page_and_its_icons(qapp_or_skip):
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = [["PowerOn", "PowerOn", "", "", None], ["Menu", "Menu", "", "", None]]
    existing = {"screen_buttons": [None, ["Menu", "Setup", "Settings"]]}
    page = DeviceScreenPage(existing, lambda: rows)
    spec = {}
    page.apply(spec)
    assert spec["screen_buttons"] == [None, ["Menu", "Setup", "Settings"]]


# an activity's page
def _activity_pages(path) -> dict:
    zip_file = entries_of(path)
    name = next(n for n in zip_file.namelist() if n.endswith("UserConfiguration.xml"))
    root = ET.fromstring(zip_file.read(name))
    out = {}
    for activity in root.findall("Activity"):
        misc = [group for group in activity.findall("Presentation/ControlGroup")
                if group.get("name") == "Misc"]
        # a macro button's ActionList is named afresh by a build; what it runs is not
        out[activity.findtext("Id")] = sorted(
            (int(button.findtext("Position") or -1), button.findtext("Label") or "",
             button.findtext("Icon"),
             button.findtext("ActionId") if button.findtext("ActionId", "").endswith("_Hold")
             else "macro")
            for button in (misc[0].findall("Button") if misc else []))
    return out


def test_every_real_activity_page_keeps_its_places_and_gaps(configs, unpacked, build):
    """48 of the 104 pages in the 900 donors leave places empty, and 60 list their
    buttons out of position order; the remote lays a page out by position."""
    for index, config in enumerate(configs):
        project = _imported(config, unpacked)
        project["settings"].pop("remote", None)
        rebuilt = build(project, name=f"activity-{index}.ezhex")
        assert _activity_pages(rebuilt) == _activity_pages(config), config.name


def test_an_imported_activity_page_reads_in_position_order_with_its_gaps(
        configs, unpacked):
    gaps = 0
    for config in configs:
        for activity in _imported(config, unpacked)["activities"]:
            buttons = activity.get("soft_buttons") or []
            gaps += buttons.count(None)
            assert not buttons or buttons[-1] is not None
    assert gaps, "the donors leave places empty on some activity pages"


def test_an_activity_page_arranged_with_a_gap_is_built_with_it(configs, unpacked, build):
    project = next(project for project in (_imported(config, unpacked) for config in configs)
                   if project["activities"])
    project["settings"].pop("remote", None)
    device = project["devices"][0]
    command = device["commands"][0][0]
    activity = project["activities"][0]
    activity.pop("screen_groups", None)
    activity["soft_buttons"] = [None, ["Go", device["id"], command], None, None]
    page = _activity_pages(build(project))[activity["id"]]
    assert page == [(1, "Go", None, f"{device['id']}_{command}_Hold")]


def test_the_one_keeps_an_activity_s_gaps():
    from afterglow.backends.harmony_one import activities
    activity = {"soft_buttons": [None, ["A", "tv", "Menu"], None, ["B", "tv", "Guide"],
                                 None]}
    # a place left empty stays empty; there is nothing after the last button
    assert [button and button[0] for button in activities.screen_buttons(activity, [])] == [
        None, "A", None, "B"]


# not digits: a button that dials a number reads back as a favourite
FILLERS = ("ChannelUp", "Select", "InputHdmi1", "PowerOn")


def test_a_one_activity_s_gaps_read_back(tmp_path):
    from afterglow.backends.harmony_one import generate
    from test_harmony_one_activities import PROJECT
    from test_harmony_one_import import _imported as imported
    project = copy.deepcopy(PROJECT)
    project["activities"][0]["soft_buttons"] = [
        ["Guide", "tv", "Guide"], None, ["Menu", "tv", "Menu"]] + [
        [name, "tv", name] for name in FILLERS] + [None, ["Last", "tv", "InputHdmi2"]]
    back = imported(generate.build(project)["image"], tmp_path)["activities"][0]
    tv = back["soft_buttons"][0][1]
    # a gap on the first page, and one on the second
    assert back["soft_buttons"] == [["Guide", tv, "Guide"], None, ["Menu", tv, "Menu"]] + [
        [name, tv, name] for name in FILLERS] + [None, ["Last", tv, "InputHdmi2"]]


# Harmony 600 / 650 / 665 / 700
def test_the_650_draws_a_device_s_page_as_arranged(tmp_path):
    from afterglow import payloads, remotes
    from afterglow.backends.harmony_650 import backend, compose
    from test_harmony_650 import DEVICES, KEYED, TV
    project = copy.deepcopy(DEVICES)
    tv = project["devices"][0]
    tv["commands"] = [[name, name, "", "", name if name in KEYED else None] for name in TV]
    # a gap closed up, as the 650's corners fill in turn; a key's own command shown
    tv["screen_buttons"] = [["Netflix", "Apps"], None, ["Menu", "Menu"],
                            ["InputHdmi1", "HDMI 1"], ["PowerToggle", "Power"]]
    image = compose.build(project, stamp_fields=(0, 0, 12, 0, 0, 2026))["image"]
    payloads.get("blob").unpack(image, str(tmp_path))
    read = backend.import_project(str(tmp_path), remotes.get("harmony-650"), {"name": "t"})
    tv_read, player = read.project["devices"]
    # the 650 keeps only what a button draws, so its command comes back by that name
    assert [entry[1] for entry in tv_read["commands"] if entry[1]] == [
        "Apps", "Menu", "HDMI 1", "Power"]
    # a device never arranged keeps the page its labels make, as before
    assert [entry[1] for entry in player["commands"] if entry[1]] == ["Eject", "PowerToggle"]


def test_a_device_page_moved_to_the_650_loses_its_gaps_and_icons():
    from afterglow import migrate
    project = {"devices": [{"label": "TV", "commands": [["Menu", "Menu"], ["Guide", "Guide"]],
                            "screen_buttons": [["Menu", "Menu", "menu.png"], None,
                                               ["Guide", "Guide"]]}]}
    moved, report = migrate.migrate(copy.deepcopy(project), "harmony-650")
    assert moved["devices"][0]["screen_buttons"] == [["Menu", "Menu"], ["Guide", "Guide"]]
    assert {(row["subject"], row["change"]) for row in report} >= {
        ("Device 'TV'", "removed"), ("Device 'TV'", "substituted")}


# the remote's grid
@pytest.mark.parametrize("remote, device, activity, gaps", [
    ("harmony-900", (2, 3), (2, 3), True),       # ButtonImporter.as, LayoutManager.as
    ("harmony-1100", (3, 3), (3, 2), True),      # devices-group / pushlist-group swf
    ("harmony-one", (2, 3), (2, 3), True),       # pages.BUTTON_POSITIONS
    ("harmony-650", (2, 2), (2, 2), False),      # four corners, filled in turn
    ("harmony-700", (2, 2), (2, 2), False),
    ("harmony-525", (2, 2), (2, 2), True),       # four corners, one left empty
    ("harmony-555", (2, 2), (2, 2), True),
])
def test_each_remote_says_how_its_pages_are_laid_out(remote, device, activity, gaps):
    from afterglow import backends, remotes
    profile = remotes.get(remote)
    assert profile.screen_grid("device") == device
    assert profile.screen_grid("activity") == activity
    assert backends.screen_gaps(profile) is gaps


def test_the_preview_turns_to_a_picked_button_s_page(qapp_or_skip):
    from afterglow.gui.screen_preview import ScreenPreview
    preview = ScreenPreview(2, 3, "TV")
    preview.set_buttons([("A", None), None] + [(str(n), None) for n in range(9)])
    assert preview.pages() == 2
    preview.select(7)
    assert preview.page == 1
    preview.set_buttons([("A", None)])
    assert (preview.pages(), preview.page) == (1, 0)


def test_the_activity_screen_buttons_page_keeps_gaps(qapp_or_skip):
    from afterglow import remotes
    from afterglow.gui.activity_buttons import ScreenButtonsPage
    devices = [{"id": "tv", "label": "TV"}]
    existing = {"soft_buttons": [None, ["Menu", "tv", "Menu"]]}
    page = ScreenButtonsPage(devices, existing, remote=remotes.get("harmony-900"))
    assert page.get_buttons() == [None, {"label": "Menu", "device": "tv",
                                         "command": "Menu"}]
    page.table.selectRow(1)
    page._add_gap()
    page._add_gap()
    assert page.get_buttons()[:2] == [None, {"label": "Menu", "device": "tv",
                                             "command": "Menu"}]
    assert len(page._entries()) == 4 and page.preview.buttons[2:] == [None, None]


# W5-D2: a 650 or 700 project's device page, not arranged yet, as the editor shows it and
# as the build lays it out. Logitech's pages leave off a command any key sends, but Return
# and Home (98.1% of the 3,237 key-bound commands in 24 real 650-family payloads; the 63
# others are scattered over 14 households, by no key, place or type). The build did so
# since a9af5dd; the editor showed every labelled command.
KEYED = [["PowerOn", "PowerOn", "", "", None], ["Display", "Display", "", "", ["Info"]],
         ["Return", "Return", "", "", ["Exit"]], ["Netflix", "Netflix", "", "", None],
         ["Menu", "Menu", "", "", ["Menu"]], ["Setup", "Setup", "", "", ["Menu"]]]


def test_a_650_device_page_shows_what_its_build_lays_out():
    from afterglow import remotes
    rule = remotes.get("harmony-650").device_page_rule
    page = [entry[0] for entry in project_devices.screen_buttons({"commands": KEYED}, rule)]
    # Display is sent from Info, Menu from Menu: off. Return stays; Setup names Menu too,
    # but the key sends Menu, so Setup has no key and stays on the page.
    assert page == ["PowerOn", "Return", "Netflix", "Setup"]
    assert remotes.get("harmony-700").device_page_rule is rule


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-555", "harmony-800"])
def test_the_editor_preview_is_the_built_page(qapp_or_skip, tmp_path, remote):
    """A device not arranged yet: the editor shows the page the build writes. The 5xx and
    800 builds left a key's own command off (VolumeUp, Play, the digits) while the
    editor showed it."""
    import json
    from pathlib import Path

    import projects
    from afterglow import importer, remotes
    from afterglow.build_service import ConfigBuildService
    from afterglow.gui.device_screen import DeviceScreenPage
    project = projects.project_for(remote)
    for device in project["devices"]:
        device.pop("screen_buttons", None)
    profile = remotes.get(remote)
    out = tmp_path / "x.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(Path(__file__).resolve().parents[1], lambda _m: None).build(
            json.loads(json.dumps(project)))
        back = importer.import_file(out).project["devices"]
    for device, built_device in zip(project["devices"], back):
        preview = DeviceScreenPage(device, lambda d=device: d["commands"], remote=profile)
        shown = [entry[0] for entry in preview.entries() if entry]
        built = [entry[0] for entry in project_devices.screen_buttons(
            built_device, profile.device_page_rule) if entry]
        assert shown == built, device["label"]


_ONE_DONORS = [Path(__file__).resolve().parents[2] / "new_donors" / name for name in (
    "one-livingroom.ezhex", "one-plus/logitech-harmony-one-plus-remote-2.ezhex")]


@pytest.mark.slow
@pytest.mark.parametrize("path", _ONE_DONORS, ids=lambda path: path.parent.name + "/" + path.name)
def test_a_logitech_one_s_device_pages_keep_their_order_through_a_build(path, tmp_path):
    """Logitech's One pages are in an order of their own; a build keeps it."""
    if not path.is_file():
        pytest.skip("needs a Logitech Harmony One configuration")
    from afterglow import importer, recording_repair
    from afterglow.backends.harmony_one import generate
    from test_harmony_one_import import _imported as imported
    with contextlib.redirect_stdout(io.StringIO()):
        project = importer.import_file(str(path)).project
    recording_repair.repair(project)
    pages = [device.get("screen_buttons") for device in project["devices"]]
    named = [[entry[0] for entry in page if entry] for page in pages if page]
    assert any(page != sorted(page) for page in named)
    back = imported(generate.build(project)["image"], tmp_path)
    assert [device.get("screen_buttons") for device in back["devices"]] == pages


def test_a_688_familys_page_shows_four_buttons_at_a_time(qapp_or_skip):
    """A 670 tester counted two rows of two on a device's page, where the editor drew
    three: firmware 3.0 gives a page's name two of the screen's six pages and draws two
    rows of two below it, on every remote of the family (the profile's screen_grid)."""
    from afterglow import remotes
    from afterglow.gui.device_screen import DeviceScreenPage
    remote = remotes.get("harmony-688")
    assert remote.screen_grid("device") == (2, 2)
    assert remote.screen_grid("activity") == (2, 2)
    rows = [[f"Command{n}", f"Command{n}", "", "", None] for n in range(10)]
    page = DeviceScreenPage({}, lambda: rows, remote=remote)
    assert page.sheet.per_page == 4
    assert page.sheet.pages() == 3
