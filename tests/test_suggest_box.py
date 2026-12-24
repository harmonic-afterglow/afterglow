"""The device search's suggestion box: what an online catalogue sends for each
keystroke opens the list, Enter takes a match, and a search that finds nothing says
why - a tester typed "Bravia" and was shown nothing, and Logitech lists none by it."""
from __future__ import annotations


def _box():
    from afterglow.gui.widgets import _SuggestBox
    box = _SuggestBox(none_found='No model number has "{text}" in it.')
    box.show()
    return box


def test_choices_arriving_for_what_is_typed_open_the_list(qapp_or_skip):
    box = _box()
    box.set_choices([])
    # the box filters the old (empty) choices first, then the catalogue answers
    box.edit.setText("XR80")
    box.set_choices(["K-65XR80", "K-65XR80M2"])
    assert box.list.isVisible() and box.list.count() == 2


def test_choices_loaded_on_their_own_keep_the_list_shut(qapp_or_skip):
    box = _box()
    box.setText("K-65")
    box.set_choices(["K-65XR80", "K-65XR80M2"])
    assert not box.list.isVisible()


def test_enter_takes_the_one_that_is_what_was_typed(qapp_or_skip):
    box = _box()
    picked = []
    box.item_chosen.connect(picked.append)
    box.set_choices(["K-65XR80", "K-65XR80M2"])
    box.edit.setText("k-65xr80")
    box.edit.returnPressed.emit()
    assert picked == ["K-65XR80"] and not box.list.isVisible()


def test_enter_takes_the_only_suggestion(qapp_or_skip):
    box = _box()
    picked = []
    box.item_chosen.connect(picked.append)
    box.set_choices(["K-65XR80", "K-65XR80M2"])
    box.edit.setText("M2")
    box.edit.returnPressed.emit()
    assert picked == ["K-65XR80M2"]


def test_enter_with_several_suggestions_takes_none(qapp_or_skip):
    box = _box()
    picked = []
    box.item_chosen.connect(picked.append)
    box.set_choices(["K-65XR80", "K-65XR80M2"])
    box.edit.setText("XR")
    box.edit.returnPressed.emit()
    assert picked == []


def test_a_search_that_finds_nothing_says_so(qapp_or_skip):
    box = _box()
    box.set_choices(["K-65XR80"])
    box.edit.setText("Bravia")
    assert box.note.isVisible() and '"Bravia"' in box.note.text()
    box.edit.setText("XR")
    assert not box.note.isVisible()


def test_one_letter_is_not_yet_a_search(qapp_or_skip):
    box = _box()
    box.set_choices([])
    box.edit.setText("B")
    assert not box.note.isVisible()
