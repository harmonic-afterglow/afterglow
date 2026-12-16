"""The 688 family's Favourites page: the shared sheet as the list Media scrolls - names
only, one column, about 3 in view, at most 254 - with a line on the 670 and 620, which
keep their favourites after the activity's screen buttons."""
from __future__ import annotations

import pytest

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
def test_the_page_is_a_names_only_list_that_scrolls(qapp_or_skip, skin):
    page = _page(_channels(5), skin)
    sheet = page.sheet
    assert sheet.scrolls and sheet.pages() == 1 and sheet.laid_grid()[0] == 1
    assert sheet.heading(0) == "About 3 in view - the list scrolls one at a time"
    assert not page.logos and sheet.fixed == 0
    assert [entry[0] for entry in page.get_buttons()] == [f"Channel {k}" for k in range(5)]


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
