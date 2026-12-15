"""A remote that shows no picture for something leaves no room for one in the editor.

A 5xx has no device or activity types and no icons on its screen buttons; the 650 and
700 have types but draw no picture of them (the 688 family's types only choose the activity
key that starts it), and favourites without logos. Hiding the
picture control while keeping its room left blank areas: an icon column in the device and
activity rows, tall rows in the screen-button and favourite lists, and a dialog as tall as
its macro table under a plain command. What each remote shows is read from its profile,
so every remote in the library is checked, and a project moved to a remote with pictures
gets the room back.
"""
from __future__ import annotations

import pytest

from afterglow import remotes

PROFILES = [profile.id for profile in remotes.load_all() if profile.buildable]


def _glyphs(card):
    from afterglow.qt.QtWidgets import QLabel
    return [label for label in card.findChildren(QLabel) if label.maximumWidth() == 42]


@pytest.mark.parametrize("remote", PROFILES)
def test_a_device_row_has_an_icon_only_where_the_remote_draws_one(qapp_or_skip, remote):
    from afterglow.gui.tabs import DeviceCard
    profile = remotes.get(remote)
    project = {"settings": {"remote": remote}, "devices": [], "activities": []}
    card = DeviceCard({"id": "d1", "label": "TV", "type": "Television", "commands": []},
                      lambda *_: None, lambda *_: None, project=project)
    wanted = bool(profile.device_types) and profile.draws_type_icons
    assert len(_glyphs(card)) == (1 if wanted else 0)


@pytest.mark.parametrize("remote", PROFILES)
def test_an_activity_row_has_an_icon_only_where_the_remote_draws_one(qapp_or_skip, remote):
    from afterglow import vocabulary
    from afterglow.gui.tabs import ActivityCard
    profile = remotes.get(remote)
    names = {t: t for t in vocabulary.activity_types(profile)}
    card = ActivityCard({"id": "a1", "label": "Watch TV", "type": "VirtualTelevisionN"},
                        {}, lambda *_: None, lambda *_: None, type_names=names,
                        remote=profile)
    wanted = bool(names) and profile.draws_type_icons
    assert len(_glyphs(card)) == (1 if wanted else 0)


def test_only_the_650_700_and_688_family_have_types_but_no_pictures_of_them():
    drawn = {remote: remotes.get(remote).draws_type_icons for remote in PROFILES}
    typed = {remote for remote in PROFILES if remotes.get(remote).device_types}
    assert {remote for remote in typed if not drawn[remote]} == {"harmony-650",
                                                                 "harmony-700",
                                                                 "harmony-688"}


def test_a_list_without_pictures_has_rows_as_tall_as_their_text(qapp_or_skip):
    from afterglow.gui.activity_buttons import PREVIEW, _ButtonTable
    with_pictures = _ButtonTable(["Icon", "Label", "Does"])
    without = _ButtonTable(["Icon", "Label", "Does"], pictures=False)
    assert not with_pictures.isColumnHidden(0) and without.isColumnHidden(0)
    assert with_pictures.verticalHeader().defaultSectionSize() == PREVIEW + 8
    assert without.verticalHeader().defaultSectionSize() < PREVIEW


def _devices():
    return [{"id": "d1", "label": "TV", "commands": [["Guide"]]}]


def test_a_button_without_an_icon_is_no_taller_than_what_it_asks(qapp_or_skip):
    from afterglow.gui.activity_buttons import ScreenButtonDialog
    plain = ScreenButtonDialog(_devices(), shows=("label",))
    with_icon = ScreenButtonDialog(_devices(), shows=("label", "icon"))
    assert plain.height() < with_icon.height()
    # no room kept for the macro table while a command is picked
    command = plain.height()
    plain.action.kind.select_data("macro")
    assert plain.height() > command
    plain.action.kind.select_data("command")
    assert plain.height() == command


def test_a_favourite_without_a_logo_is_no_taller_than_what_it_asks(qapp_or_skip):
    from afterglow.gui.activity_buttons import FavouriteDialog
    plain = FavouriteDialog(_devices(), logos=False)
    with_logo = FavouriteDialog(_devices(), logos=True)
    assert plain.height() < with_logo.height()
    channel = plain.height()
    plain.action.kind.select_data("macro")
    assert plain.height() > channel
