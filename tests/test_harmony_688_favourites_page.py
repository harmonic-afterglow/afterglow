"""The 688 family's Favourites page: the shared sheet as Media displays it - names
only, one column, three per page, at most 254 - with a line on the 670 and 620, which
keep their favourites after the activity's screen buttons."""
from __future__ import annotations

import pytest

import projects
from afterglow import backends, remotes
from test_screen_sheet import DEVICES, _opened_through_every_section


def _page(favourites, skin):
    from afterglow.gui import activity_buttons
    from afterglow.gui.favourites_sheet import FavouritesPage
    activity_buttons.know_project_settings({"skin": skin})
    try:
        return FavouritesPage(DEVICES, {"label": "Watch TV", "control": "1",
                                        "image_buttons": favourites},
                              remote=remotes.get("harmony-688"))
    finally:
        activity_buttons.know_project_settings({})


def _channels(n):
    return [[f"Channel {k}", "channel", str(100 + k), None] for k in range(n)]


def test_the_activity_editor_has_the_page():
    assert "favourites" in remotes.get("harmony-688").interface["activity_pages"]


@pytest.mark.parametrize("skin", [10, 12, 9, 50, 58])
def test_ten_favourites_fill_three_pages_and_start_a_fourth(qapp_or_skip, skin):
    page = _page(_channels(10), skin)
    sheet = page.sheet
    assert sheet.laid_grid() == (1, 3) and sheet.pages() == 4
    assert [sheet.place_of(i) for i in range(10)] == [(i // 3 + 1, i % 3 + 1) for i in range(10)]
    assert "10 favourites, 4 pages" in page.summary.text()
    assert sheet.heading(3) == "Page 4"
    assert not page.logos and sheet.fixed == 0
    assert page.later_btn.accessibleName() == "Move down"
    assert sheet.canvas.landing_line(3).dy() == 0
    sheet.set_current(9)
    assert page.said.text() == "Page 4, place 1"
    assert [entry[0] for entry in page.get_buttons()] == [f"Channel {k}" for k in range(10)]
    sheet.set_current(2)
    page.later_btn.click()
    assert page.get_buttons()[3][0] == "Channel 2"


def test_add_stops_at_what_the_format_holds(qapp_or_skip):
    page = _page(_channels(254), 10)
    assert not page.add_btn.isEnabled()
    assert page.untested.full_text() == \
        "The remote holds at most 254 favourites on an activity."


@pytest.mark.parametrize("skin, line", [(10, False), (12, False), (9, False),
                                        (50, True), (58, True)])
def test_the_models_without_media_say_where_favourites_go(qapp_or_skip, skin, line):
    page = _page(_channels(2), skin)
    assert page.note.isHidden() is not line
    if line:
        assert "follow the screen buttons" in page.note.full_text()


def test_the_build_keeps_each_name_whole_so_none_is_measured():
    """The 688's firmware draws a favourite's name from the whole text the build stores."""
    assert backends.drawn_labels(remotes.get("harmony-688"), {"settings": {"skin": 10}},
                                 "favourites", ["Discovery Science Channel HD"]) is None


@pytest.mark.parametrize("skin", [10, 50])
def test_the_activity_editor_opens_through_every_section(qapp_or_skip, skin):
    from afterglow.gui import activity_buttons
    from afterglow.gui.activity_wizard import ActivityEditor
    activity_buttons.know_project_settings({"skin": skin})
    try:
        _opened_through_every_section(ActivityEditor(
            DEVICES, existing={"id": "7", "label": "TV", "control": "1",
                               "image_buttons": _channels(3)},
            remote=remotes.get("harmony-688")))
    finally:
        activity_buttons.know_project_settings({})


@pytest.mark.parametrize("skin", [10, 50])
def test_favourites_read_back_from_a_build_open_on_the_page(qapp_or_skip, skin):
    """An import's favourites are [label, kind, payload, image], as every importer's."""
    import projects
    from afterglow.backends.harmony_688 import generate, importing, keys
    from test_harmony_688_generate import BUILT
    project = projects.project_for("harmony-688", skin)
    keypad = keys.SKINS[skin]
    built = generate.platform(BUILT, project["devices"], activities=project["activities"],
                              keypad=keypad)
    read, _notes = importing.read_project(built, keypad)
    watch = read["activities"][0]
    assert [f[:3] for f in watch["image_buttons"]] == [["BBC One", "channel", "101"],
                                                      ["News", "channel", "231"]]
    page = _page(watch["image_buttons"], skin)
    assert [e[0] for e in page.get_buttons()] == ["BBC One", "News"]


@pytest.mark.parametrize("skin", [9, 50])
def test_ok_with_nothing_changed_writes_nothing_on_other_models(qapp_or_skip, skin):
    import json

    import projects
    from test_activity_ok_unchanged import _ok
    project = projects.project_for("harmony-688", skin)
    for index, activity in enumerate(project["activities"]):
        assert json.dumps(_ok(project, index), indent=2) == json.dumps(activity, indent=2)


def test_favourites_saved_without_a_picture_field_open_in_the_editor(
        qapp_or_skip, tmp_path):
    """A test build of 16 December imported a 659's favourites as [name, kind, payload].
    A project saved from it stopped its activity's editor: "expected 4, got 3"."""
    import json

    from afterglow.gui import app
    from afterglow.gui.activity_wizard import ActivityEditor
    project = projects.project_for("harmony-688")
    tv, watch = project["devices"][0]["id"], project["activities"][0]
    watch["image_buttons"] = [["CBC", "channel", "4"], ["Guide", "command", [tv, "Guide"]],
                              ["Logo", "channel", "5", "logo.png"]]
    path = tmp_path / "old.json"
    path.write_text(json.dumps(project))
    window = app.MainWindow()
    try:
        window._load_project_file(path)
        activity = window.project["activities"][0]
        assert activity["image_buttons"] == [
            ["CBC", "channel", "4", None], ["Guide", "command", [tv, "Guide"], None],
            ["Logo", "channel", "5", "logo.png"]]
        editor = ActivityEditor(window.project["devices"], window, existing=activity,
                                remote=remotes.get("harmony-688"),
                                activities=window.project["activities"])
        editor.deleteLater()
    finally:
        window._dirty = False
        window.close()
