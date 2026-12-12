"""A long press is Press with a held time, as Logitech's own files write it (every
Duration in the real 900/1100 files is on a Press send), and every builder writes the time
on a Hold send too, so "Held for" stays open for both - and an imported Press of 2000 ms
opens showing it."""
from __future__ import annotations


def test_an_imported_long_press_opens_with_its_time_and_both_stay_open(qapp_or_skip):
    from afterglow.gui.macro import CommandPicker
    devices = [{"id": "1", "label": "Apple TV", "commands": [["Home", "Home"]]}]
    picker = CommandPicker(devices, preset=("1", "Home", "Press", 2000))
    assert picker.mod_combo.currentData() == "Press"
    assert picker.held.isEnabled() and picker.held.value() == 2000
    picker.mod_combo.setCurrentIndex(picker.mod_combo.findData("Hold"))
    assert picker.held.isEnabled() and picker.held.value() == 2000
    assert "Press with a time" in picker.held.toolTip()
    picker.accept()
    assert picker.result_cmd == ("1", "Home", "Hold") and picker.result_held == 2000
