"""Favourites on the sheet for every remote that has them (favourites_sheet), and the
build's own word on a name it will cut (backends.drawn_labels)."""
from __future__ import annotations

import dataclasses

import pytest

from afterglow import backends, remotes

LONG = "Discovery Science Channel HD"


def _project(remote: str) -> dict:
    import projects
    return projects.project_for(remote)


@pytest.mark.parametrize("remote, kind, cut", [
    ("harmony-650", "favourites", True), ("harmony-700", "favourites", True),
    ("harmony-800", "favourites", True), ("harmony-one", "favourites", False),
    ("harmony-555", "activity_buttons", True)])
def test_a_build_that_draws_a_name_says_whether_it_cuts_it(remote, kind, cut):
    drawn = backends.drawn_labels(remotes.get(remote), _project(remote), kind,
                                  ["BBC One", LONG, None])
    assert drawn[0] == {"lines": ["BBC One"], "cut": False}
    assert drawn[1]["cut"] is cut
    assert drawn[2] is None


@pytest.mark.parametrize("remote", ["harmony-900", "harmony-1100"])
def test_a_remote_whose_firmware_sets_the_text_is_not_measured(remote):
    """The 900's and 1100's own Flash draws a favourite's name: no build can tell."""
    assert backends.drawn_labels(remotes.get(remote), _project(remote), "favourites",
                                 [LONG]) is None


def test_a_cut_is_any_character_left_out_not_a_line_break():
    assert not backends.cut_label("InputComponent1", ["Input", "Component1"])
    assert not backends.cut_label("InputBlu-ray", ["InputBlu-", "ray"])
    assert backends.cut_label(LONG, ["Discovery", "Science Channel"])
    assert backends.cut_label(LONG, ["Discov..", "Channe.."])


def test_the_650s_lead_comes_from_its_profile():
    assert remotes.get("harmony-650").favourites_lead == "Commands"
    assert remotes.get("harmony-700").favourites_lead == "Commands"
    assert remotes.get("harmony-900").favourites_lead is None


def test_a_profile_s_favourites_must_say_what_it_means():
    profile = remotes.get("harmony-650")
    interface = dict(profile.interface, favourites={"lead": 3})
    with pytest.raises(ValueError, match="interface.favourites"):
        remotes._check_interface("x", interface, {})


DEVICES = [{"id": "tv", "label": "TV", "commands": [["Select"], ["Guide"]]}]


def _sheet(remote, favourites, qapp):
    from afterglow.gui.favourites_sheet import FavouritesPage
    return FavouritesPage(DEVICES, {"label": "Watch TV", "control": "tv",
                                    "image_buttons": favourites},
                          remote=remotes.get(remote) if remote else None)


def test_the_650_puts_its_commands_button_first_and_nothing_before_it(qapp_or_skip):
    page = _sheet("harmony-650", [["BBC One", "channel", "101", ""],
                                  [LONG, "channel", "102", ""]], qapp_or_skip)
    shown = [page.describe(entry)[0] for entry in page.sheet.entries]
    assert shown == ["Commands", "BBC One", LONG]
    assert page.sheet.fixed == 1
    page.sheet.set_current(2)
    assert page.current() == 1 and page.label.text() == LONG
    page.sheet.moved.emit(2, 1)
    assert [entry[0] for entry in page.get_buttons()] == [LONG, "BBC One"]
    page._set([])
    assert page.sheet.entries == []                 # no favourites, no Commands either


def test_a_name_the_650_cuts_is_marked_before_the_build(qapp_or_skip):
    page = _sheet("harmony-650", [["BBC One", "channel", "101", ""],
                                  [LONG, "channel", "102", ""]], qapp_or_skip)
    page._measure()
    assert page.describe(page.entries[1])[1].startswith("cut - 102")
    assert page.describe(page.entries[0])[1] == "101"
    page.sheet.set_current(2)
    # the note is its own line, whole; the row says only the place
    assert 'The remote shows "Discov..' in page.said.text() and not page.said.isHidden()
    assert page.place.full_text() == "page 1, place 3"


def test_two_favourites_on_one_number_are_marked_on_both(qapp_or_skip):
    page = _sheet("harmony-900", [["BBC One", "channel", "101", ""],
                                  ["BBC One HD", "channel", "101", ""],
                                  ["ITV", "channel", "103", ""]], qapp_or_skip)
    assert page.describe(page.entries[0])[1] == "101 - also p1"
    assert page.describe(page.entries[1])[1] == "101 - also p1"
    assert page.describe(page.entries[2])[1] == "103"
    page.sheet.set_current(1)
    assert "BBC One also tunes to 101, page 1, place 1." in page.said.text()
    page.sheet.set_current(2)
    assert page.said.isHidden()


def test_a_logo_can_be_taken_away_and_the_label_shows_again(qapp_or_skip):
    page = _sheet("harmony-900", [["BBC One", "channel", "101", "bbc.png"]], qapp_or_skip)
    page.sheet.set_current(0)
    assert page.no_logo.isEnabled()
    page._drop_logo()
    assert page.get_buttons() == [("BBC One", "channel", "101", "")]
    assert not page.no_logo.isEnabled()


def test_the_activity_editor_s_favourites_section_is_the_sheet(qapp_or_skip):
    from afterglow.gui.activity_wizard import ActivityEditor
    from afterglow.gui.favourites_sheet import FavouritesSheet
    for remote in ("harmony-900", "harmony-one", "harmony-800", "harmony-650"):
        editor = ActivityEditor(DEVICES, existing={
            "id": "1", "label": "TV", "control": "tv",
            "image_buttons": [["BBC One", "channel", "101", ""]]}, remote=remote)
        assert isinstance(editor.p3, FavouritesSheet)
        assert editor.p3.sheet.in_view == 2
        assert editor._collect()["image_buttons"] == [("BBC One", "channel", "101", "")]


def test_a_5xx_button_the_build_cuts_is_marked(qapp_or_skip):
    from afterglow.gui.activity_sheet import ActivityScreenPage
    page = ActivityScreenPage(DEVICES, {"soft_buttons": [
        {"label": "Guide", "device": "tv", "command": "Guide"},
        {"label": "Watch a Movie in the Living Room", "device": "tv",
         "command": "Select"}]}, remote=remotes.get("harmony-555"))
    page._measure()
    assert page._describe(page._entries[0]) == ("Guide", "", None)
    assert page._describe(page._entries[1])[1] == "cut - Select"


def test_picking_the_650s_commands_button_says_why_it_cannot_move(qapp_or_skip):
    page = _sheet("harmony-650", [["BBC One", "channel", "101", ""]], qapp_or_skip)
    page.sheet.set_current(0)
    assert page.current() == -1
    assert "Commands" in page.place.full_text() and "cannot move" in page.place.full_text()
    assert not page.label.isEnabled() and not page.remove_btn.isEnabled()
    page.sheet.set_current(1)                       # and a favourite's fields come back
    assert page.label.isEnabled() and page.remove_btn.isEnabled()


@pytest.mark.parametrize("remote, logitech", [
    ("harmony-900", None), ("harmony-1100", None), ("harmony-one", 24),
    ("harmony-800", 24), ("harmony-650", 23), ("harmony-700", 23)])
def test_more_favourites_than_known_is_said_not_blocked(remote, logitech, qapp_or_skip):
    profile = remotes.get(remote)
    assert profile.favourites_logitech == logitech
    assert logitech or profile.favourites_seen is not None, "a count is in the profile"
    beyond = min(n for n in (logitech, profile.favourites_seen) if n is not None)
    favourites = [[f"Fav {n}", "channel", str(100 + n), ""] for n in range(beyond + 1)]
    page = _sheet(remote, favourites[:beyond], qapp_or_skip)
    assert page.untested.isHidden()
    page._set(favourites)
    assert not page.untested.isHidden()
    text = page.untested.full_text()
    assert "not tested on the remote" in text
    assert (f"({logitech})" in text) if beyond == logitech else ("file we have seen" in text)
    assert ("has favourites" in text) == (beyond == 0)
    assert page.add_btn.isEnabled() and len(page.get_buttons()) == beyond + 1


def test_logitech_s_number_counts_channels_not_commands(qapp_or_skip):
    """A real 600 file has 26 on one activity's favourites pages, 11 of them channels:
    within the 23 channels Logitech's software allowed, so no line."""
    favourites = [[f"Ch {n}", "channel", str(n), ""] for n in range(11)] + \
                 [[f"Cmd {n}", "command", ["tv", "Guide"], ""] for n in range(15)]
    page = _sheet("harmony-650", favourites, qapp_or_skip)
    assert page.untested.isHidden()


def test_a_names_only_remote_with_its_own_grid_needs_only_its_profile(qapp_or_skip):
    """The 650 path is the model: what a remote's favourites look like comes from its
    profile - logos or names, a lead or none, their own page grid - never its id."""
    profile = remotes.get("harmony-900")
    interface = dict(profile.interface, favourite_logos=False,
                     favourites={"grid": [1, 4]})
    remotes._check_interface("x", interface, profile.preferences)
    names_only = dataclasses.replace(profile, interface=interface)
    from afterglow.gui.favourites_sheet import FavouritesPage
    page = FavouritesPage(DEVICES, {"label": "Watch TV", "control": "tv",
                                    "image_buttons": [["BBC One", "channel", "101", ""]] * 5},
                          remote=names_only)
    assert page.sheet.grid == (1, 4) and page.pages() == 2
    assert not page.logos and page.sheet.fixed == 0
    with pytest.raises(ValueError, match="interface.favourites"):
        remotes._check_interface("x", dict(interface, favourites={"grid": [0, 4]}),
                                 profile.preferences)


def _scrolling_profile():
    """A made-up profile shaped like the 688 family's (which lives on its own branch): one
    profile for several skins, favourites a names-only list that scrolls one at a time,
    about 3 in view, at most 254, and on one skin a line about where they sit."""
    profile = remotes.get("harmony-900")
    interface = dict(profile.interface, favourite_logos=False, favourites={
        "grid": [1, 3], "scrolls": True, "limit": 254,
        "notes": {"50": "On this model the favourites follow the screen buttons on the "
                        "activity's page."}})
    remotes._check_interface("x", interface, profile.preferences)
    return dataclasses.replace(profile, interface=interface)


def _scrolling(favourites, skin=None):
    from afterglow.gui import activity_buttons
    from afterglow.gui.favourites_sheet import FavouritesPage
    activity_buttons.know_project_settings({"skin": skin} if skin else {})
    try:
        return FavouritesPage(DEVICES, {"label": "Watch TV", "control": "tv",
                                        "image_buttons": favourites},
                              remote=_scrolling_profile())
    finally:
        activity_buttons.know_project_settings({})


def _channels(n):
    return [[f"Channel {k}", "channel", str(100 + k), ""] for k in range(n)]


def test_a_list_that_scrolls_is_one_column_with_no_pages(qapp_or_skip):
    page = _scrolling(_channels(7))
    sheet = page.sheet
    assert sheet.scrolls and sheet.pages() == 1 and sheet.laid_grid() == (1, 8)
    # a column moves up and down
    assert page.earlier_btn.accessibleName() == "Move up"
    assert page.later_btn.accessibleName() == "Move down"
    assert sheet.heading(0) == "About 3 in view - the list scrolls one at a time"
    xs = {sheet.canvas.place_rect(i).x() for i in range(7)}
    ys = [sheet.canvas.place_rect(i).y() for i in range(7)]
    assert len(xs) == 1 and ys == sorted(ys) and len(set(ys)) == 7
    assert "page" not in page.summary.text()          # "Watch TV - 7 favourites"
    sheet.set_current(5)
    assert page.place.full_text() == "place 6"
    assert "page" not in sheet.describe_place(5)
    assert not page.logos and sheet.fixed == 0
    sheet.moved.emit(5, 0)                             # a drag still reorders
    assert page.get_buttons()[0][0] == "Channel 5"


def test_a_limit_stops_add_and_says_so(qapp_or_skip):
    page = _scrolling(_channels(253))
    assert page.add_btn.isEnabled() and page.untested.isHidden()
    page._set(_channels(254))
    assert not page.add_btn.isEnabled()
    assert page.untested.full_text() == \
        "The remote holds at most 254 favourites on an activity."
    page._set(_channels(256))                          # from an import: said, not cut
    assert page.untested.full_text().endswith("- remove 2.")
    assert len(page.get_buttons()) == 256


def test_a_model_s_own_line_shows_on_that_model_only(qapp_or_skip):
    assert _scrolling(_channels(2), skin=10).note.isHidden()
    page = _scrolling(_channels(2), skin=50)
    assert not page.note.isHidden()
    assert "follow the screen buttons" in page.note.full_text()


def test_the_scrolling_keys_must_say_what_they_mean():
    profile = remotes.get("harmony-900")
    for bad in ({"scrolls": "yes"}, {"limit": -1}, {"notes": {"x": "text"}},
                {"notes": {"50": 3}}):
        with pytest.raises(ValueError, match="interface.favourites"):
            remotes._check_interface("x", dict(profile.interface, favourites=bad),
                                     profile.preferences)
