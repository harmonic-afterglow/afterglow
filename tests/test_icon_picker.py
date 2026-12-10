"""OK in the button icon picker with nothing clicked kept no icon when the button's own
was not among those shown - a file the extracted set lacks, or a place's smaller set -
so opening the picker and pressing OK removed it."""
from __future__ import annotations

import pytest


def test_ok_without_a_click_keeps_an_icon_the_picker_does_not_show(qapp_or_skip):
    from afterglow.gui import icon_picker
    if not icon_picker.available():
        pytest.skip("no button artwork here")
    shown = icon_picker.available()[0]
    picker = icon_picker.IconPicker("NotInTheSet", only=[shown])
    picker.accept()
    assert picker.chosen == "NotInTheSet"


def test_a_name_differing_only_in_case_is_kept_as_it_was(qapp_or_skip):
    from afterglow.gui import icon_picker
    if not icon_picker.available():
        pytest.skip("no button artwork here")
    name = icon_picker.available()[0]
    picker = icon_picker.IconPicker(name.upper())
    assert picker.list.currentItem().text() == name
    picker.accept()
    assert picker.chosen == name.upper()


def test_no_icon_still_clears_it(qapp_or_skip):
    from afterglow.gui import icon_picker
    if not icon_picker.available():
        pytest.skip("no button artwork here")
    picker = icon_picker.IconPicker(icon_picker.available()[0])
    picker._clear()
    assert picker.chosen is None
