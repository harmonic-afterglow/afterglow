"""A device's own Sound and Picture pages in the device editor, on the remotes whose
profile lists them (the 688 family, the 550, the 555 and the 880 Pro).

An import kept each device's rows (``layout_buttons``) and a build listed them, but no
window showed or changed them: a 659's receiver page could be read, never edited."""
from __future__ import annotations

import copy
import dataclasses
import json

import pytest

from afterglow import activity_layouts, ir_signal, project_devices, remotes
from afterglow.backends.harmony_688 import generate, importing, keys
from test_device_screen_buttons import _delete, _rename
from test_harmony_688_generate import BUILT, television
from test_ok_marks_unsaved import _accepting, _changes


def _tv(**extra) -> dict:
    """The generate tests' television with three more commands, two of them settings."""
    tv = television()
    for n, name in enumerate(("PictureMode", "SurroundMode", "Hall")):
        tv["commands"].append([name, name, "00", "", None])
        tv["signals"][name] = ir_signal.protocol_signal(
            "samsung32", {"address": 7, "command": 60 + n}, name=name)
    return {**tv, **extra}


def _project(*devices, remote="harmony-688", skin=None) -> dict:
    settings = {"remote": remote, **({"skin": skin} if skin is not None else {})}
    return project_devices.normalise_project(
        {"devices": list(devices), "activities": [], "settings": settings})


def _editor(project, index=0):
    from afterglow.gui.device_editor import DeviceEditor
    return DeviceEditor([], existing=project["devices"][index], project=project)


def _shown(page) -> list:
    return [[text, command] for command, text, *_icon in page.entries()]


def _saved(project, monkeypatch, change=lambda editor: None) -> dict:
    """The project's first device after its editor was opened, changed and saved."""
    from afterglow.gui import tabs
    _accepting(monkeypatch, tabs.DeviceEditor, change)
    tabs.DevicesTab(project, []).edit_device(0)
    return project["devices"][0]


def _pick(page, *names):
    page.commands.clearSelection()
    for row in range(page.commands.count()):
        if page.commands.item(row).text() in names:
            page.commands.item(row).setSelected(True)


def _built(device) -> bytes:
    return generate.platform(BUILT, [device])


# which remotes have the pages
def test_every_remote_with_the_two_keys_lists_the_pages(qapp_or_skip):
    listed = {p.id for p in remotes.load_all() if p.device_layout_pages()}
    assert listed == {"harmony-688", "harmony-550", "harmony-555", "harmony-880-pro"}
    assert listed == {p.id for p in remotes.load_all() if p.layout_kinds()}
    for skin in keys.SKINS:
        assert keys.SKINS[skin].sound and keys.SKINS[skin].picture
        names = _editor(_project(_tv(), skin=skin)).section_names()
        assert names[names.index("screen") + 1:][:2] == ["sound", "picture"]
    for remote in ("harmony-525", "harmony-880", "harmony-900"):
        assert not {"sound", "picture"} & set(
            _editor(_project(_tv(), remote=remote)).section_names())


def test_a_skin_without_the_two_keys_has_no_such_pages():
    profile = remotes.get("harmony-688")
    bare = dataclasses.replace(profile, interface={**profile.interface,
                                                   "skins_without_layouts": [58]})
    assert bare.device_layout_pages(58) == ()
    assert bare.device_layout_pages(10) == ("sound", "picture")


def test_a_profile_cannot_list_the_pages_without_the_keys():
    data = copy.deepcopy(remotes.get("harmony-688").to_json())
    data["interface"]["activity_layouts"] = False
    with pytest.raises(ValueError, match="Sound and Picture"):
        remotes._from_json(data)


# what the page shows is what the build lays out
@pytest.mark.parametrize("extra", [
    {}, {"type": "Amplifier"}, {"type": "Light"}, {"layouts": ["picture"]},
    {"layout_buttons": {"sound": [["Hall", "Hall"], ["Quiet", "Mute"]]}},
    {"layout_buttons": {"sound": [], "picture": [["Wide", "PictureMode"]]}}],
    ids=["default", "sound-only", "none", "chosen", "rows", "emptied"])
def test_the_pages_show_the_rows_the_build_lays_out(qapp_or_skip, extra):
    project = _project(_tv(**extra))
    device = project["devices"][0]
    modes = generate._device_plan(device, None, lower=False)["modes"]
    editor = _editor(project)
    assert {kind for kind, page in editor.layout_pages.items() if page.opens} == set(modes)
    for kind, rows in modes.items():
        assert _shown(editor.layout_pages[kind]) == [[text, command] for command, text in rows]


@pytest.mark.parametrize("extra", [
    {}, {"type": "Amplifier", "layouts": ["sound"]}, {"layouts": []},
    {"layout_buttons": {"sound": [["Hall", "Hall"]], "picture": []}},
    # a gap a removed command left, and a row whose command is gone
    {"layout_buttons": {"picture": [None, ["Wide", "PictureMode"], ["Gone", "Gone"]]}}],
    ids=["default", "said-twice", "none", "rows", "gap"])
def test_an_untouched_save_changes_nothing(qapp_or_skip, monkeypatch, extra):
    from afterglow.gui import tabs
    project = _project(_tv(**extra))
    before, built = json.dumps(project, indent=2), _built(project["devices"][0])

    def look(editor):
        for name in editor.section_names():
            editor.show_section(name)
    _accepting(monkeypatch, tabs.DeviceEditor, look)
    tab = tabs.DevicesTab(project, [])
    said = _changes(tab)
    tab.edit_device(0)
    assert said == [] and json.dumps(project, indent=2) == before
    assert _built(project["devices"][0]) == built


# changing it
def test_rows_added_renamed_moved_and_removed_are_built_and_read_back(qapp_or_skip,
                                                                      monkeypatch):
    project = _project(_tv())

    def change(editor):
        page = editor.layout_pages["sound"]
        editor.show_section("sound")
        assert _shown(page) == [["SurroundMode", "SurroundMode"]]
        _pick(page, "Hall", "Mute")
        page._add()
        page.sheet.set_current(1)
        page.text.setText("Concert")
        page._text_edited("Concert")
        page._step(-1)
        assert _shown(page) == [["Concert", "Hall"], ["SurroundMode", "SurroundMode"],
                                ["Mute", "Mute"]]
        page.sheet.set_current(1)
        page._remove()
    device = _saved(project, monkeypatch, change)
    rows = [["Concert", "Hall"], ["Mute", "Mute"]]
    assert device["layout_buttons"] == {"sound": rows} and "layouts" not in device
    # Picture, not touched, is still the default, and so is what the build gives it
    assert activity_layouts.device_buttons(device, "picture") == \
        activity_layouts.default_buttons("picture", device)
    read, notes = importing.read_project(_built(device))
    assert notes == []
    # Hall is on the device's page too, so its command keeps that name
    assert read["devices"][0]["layout_buttons"]["sound"] == rows
    assert _shown(_editor(project).layout_pages["sound"]) == rows


def test_a_page_emptied_on_purpose_is_not_the_default(qapp_or_skip, monkeypatch):
    project = _project(_tv())
    default = _built(project["devices"][0])
    page = _editor(project).layout_pages["sound"]
    assert not page.default_btn.isEnabled() and page.note.text().startswith("Default")
    device = _saved(project, monkeypatch,
                    lambda editor: editor.layout_pages["sound"]._clear())
    assert device["layout_buttons"] == {"sound": []}
    assert generate._device_plan(device, None, lower=False)["modes"]["sound"] == []
    page = _editor(project).layout_pages["sound"]
    assert page.default_btn.isEnabled() and page.note.text().startswith("Left empty")
    device = _saved(project, monkeypatch,
                    lambda editor: editor.layout_pages["sound"].default_btn.click())
    assert "layout_buttons" not in device and _built(device) == default


def test_the_line_about_the_default_never_widens_the_page(qapp_or_skip):
    """It was wider than the dialog, which then scrolled sideways."""
    editor = _editor(_project(_tv()))
    page = editor.layout_pages["sound"]
    shown = page.minimumSizeHint().width()
    assert page.note.text().startswith("Default")
    page.note.setText(page.note.text() * 5)
    page.layout().activate()
    assert page.minimumSizeHint().width() == shown


def test_which_pages_a_device_has_follows_its_type_until_chosen(qapp_or_skip, monkeypatch):
    project = _project(_tv(type="Receiver"))
    editor = _editor(project)
    sound, picture = editor.layout_pages["sound"], editor.layout_pages["picture"]
    assert sound.opens and not picture.opens
    assert "does nothing" in picture.note.text() and not picture.sheet.isEnabled()
    combo = editor.page_identity.type_combo
    combo.setCurrentIndex(combo.findData("Television"))
    editor.show_section("picture")
    assert picture.opens and picture.sheet.isEnabled()

    device = _saved(project, monkeypatch,
                    lambda editor: editor.layout_pages["picture"].opens_box.click())
    assert device["layouts"] == ["sound", "picture"] and "layout_buttons" not in device
    device = _saved(project, monkeypatch,
                    lambda editor: editor.layout_pages["picture"].default_btn.click())
    assert "layouts" not in device


# the 550, the 555 and the 880 Pro
def _there_and_back(project, folder) -> dict:
    """The project's first device, built and read back."""
    from test_device_layout_buttons import _imported
    if project["settings"]["remote"] == "harmony-880-pro":
        from test_harmony_880_build import back
        return back(project)[0]["devices"][0]
    return _imported(project, folder)["devices"][0]


@pytest.mark.parametrize("remote", ["harmony-550", "harmony-555", "harmony-880-pro"])
def test_the_other_remotes_build_the_page_the_editor_shows(qapp_or_skip, monkeypatch,
                                                           tmp_path, remote):
    """Six settings, more than a 5xx's four a page, one of them with its text cleared: a
    5xx leaves that one off a page nobody arranged."""
    tv = _tv()
    for n, name in enumerate(("SoundA", "SoundB", "SoundC", "SoundD")):
        tv["commands"].append([name, "" if name == "SoundB" else name, "00", "", None])
        tv["signals"][name] = ir_signal.protocol_signal(
            "samsung32", {"address": 7, "command": 80 + n}, name=name)
    project = _project(tv, remote=remote)
    page = _editor(project).layout_pages["sound"]
    texts = [text for text, _command in _shown(page)]
    assert "SoundA" in texts and ("SoundB" in texts) == (remote == "harmony-880-pro")
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    read = _there_and_back(copy.deepcopy(project), tmp_path / "a")["layout_buttons"]["sound"]
    assert [row[0] for row in read] == texts

    def change(editor):
        page = editor.layout_pages["sound"]
        editor.show_section("sound")
        _pick(page, "Hall", "SoundB")
        page._add()
        page.sheet.set_current(0)
        page._remove()
        editor.layout_pages["picture"].opens_box.click()
    device = _saved(project, monkeypatch, change)
    rows = device["layout_buttons"]["sound"]
    assert device["layouts"] == ["sound"] and len(rows) > 4
    assert {"Hall", "SoundB"} <= {command for _text, command in rows}
    read = _there_and_back(copy.deepcopy(project), tmp_path / "b")
    assert [row[0] for row in read["layout_buttons"]["sound"]] == [row[0] for row in rows]
    assert "picture" not in read["layout_buttons"]


# a command renamed or removed
ROWS = {"sound": [["Hall", "Hall"], ["Quiet", "Mute"]], "picture": [["Hall", "Hall"]]}


@pytest.mark.parametrize("visit", [False, True], ids=["straight", "seen-between"])
def test_a_renamed_or_removed_command_is_followed(qapp_or_skip, monkeypatch, visit):
    project = _project(_tv(layout_buttons=copy.deepcopy(ROWS)))

    def change(editor):
        look = (lambda: [editor.show_section(name) for name in ("sound", "commands")]) \
            if visit else (lambda: None)
        _rename(editor, "Hall", "Concert")
        look()
        _delete(editor, "Mute")
        look()
    device = _saved(project, monkeypatch, change)
    assert device["layout_buttons"] == {"sound": [["Hall", "Concert"]],
                                        "picture": [["Hall", "Concert"]]}


@pytest.mark.parametrize("visit", [False, True], ids=["straight", "seen-between"])
@pytest.mark.parametrize("section", ["screen", "sound"])
def test_a_command_renamed_to_a_removed_ones_name_does_not_take_its_buttons(
        qapp_or_skip, monkeypatch, section, visit):
    project = _project(_tv(layout_buttons=copy.deepcopy(ROWS),
                           screen_buttons=[["Hall", "Hall"], ["Mute", "Quiet"]]))

    def change(editor):
        _delete(editor, "Hall")
        if visit:
            editor.show_section(section)
        _rename(editor, "SurroundMode", "Hall")
    device = _saved(project, monkeypatch, change)
    assert device["layout_buttons"] == {"sound": [["Quiet", "Mute"]], "picture": []}
    assert device["screen_buttons"] == [["Mute", "Quiet"]]


def test_a_rename_undone_keeps_the_buttons(qapp_or_skip, monkeypatch):
    """The page followed the first name and lost the button when it came back."""
    project = _project(_tv(layout_buttons=copy.deepcopy(ROWS),
                           screen_buttons=[["Hall", "Hall"]]))
    before = json.dumps(project, indent=2)

    def change(editor):
        _rename(editor, "Hall", "Concert")
        for name in ("screen", "sound", "picture"):
            editor.show_section(name)
        _rename(editor, "Concert", "Hall")
    _saved(project, monkeypatch, change)
    assert json.dumps(project, indent=2) == before


def test_another_model_brings_its_own_pages(qapp_or_skip):
    project = _project(_tv(layout_buttons=copy.deepcopy(ROWS), layouts=["sound"]))
    editor = _editor(project)
    model = _tv(label="Other", model="Other")
    model["commands"] = [row for row in model["commands"] if row[0] != "Hall"]
    del model["signals"]["Hall"]
    editor._on_template_selected(model)
    spec = editor._collect()
    assert "layout_buttons" not in spec and "layouts" not in spec
    assert _shown(editor.layout_pages["sound"]) == [["SurroundMode", "SurroundMode"]]


# another remote
@pytest.mark.parametrize("target", ["harmony-555", "harmony-900", "harmony-one",
                                    "harmony-650", "harmony-880-pro"])
def test_a_move_keeps_the_rows_and_says_where_they_are_not_shown(target):
    from afterglow import migrate
    project = _project(_tv(layout_buttons={"sound": [["Concert", "Hall"]], "picture": []}))
    there, report = migrate.migrate(copy.deepcopy(project), target)[:2]
    assert there["devices"][0]["layout_buttons"] == \
        project["devices"][0]["layout_buttons"]
    shown = bool(remotes.get(target).layout_kinds())
    assert ("Sound and Picture pages" in str(report)) != shown
    back = migrate.migrate(there, "harmony-688")[0]
    assert back["devices"][0]["layout_buttons"] == project["devices"][0]["layout_buttons"]
