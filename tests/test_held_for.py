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


def test_a_command_typed_out_in_full_is_chosen(qapp_or_skip):
    """Add Command's OK stayed grey until a command was picked from the list or Return
    pressed, though its name was typed out in full. A part of a name, or the name in
    another case, is still not a command."""
    from afterglow.qt.QtTest import QTest
    from afterglow.gui.macro import CommandPicker
    devices = [{"id": "tv", "label": "TV", "signals": {},
                "commands": [["PowerOn", "PowerOn"], ["Menu", "Menu"], ["MenuTop", "MenuTop"]]}]
    picker = CommandPicker(devices)
    line = picker.cmd_combo.lineEdit()
    assert not picker.ok.isEnabled()
    QTest.keyClicks(line, "Men")
    assert not picker.ok.isEnabled()
    QTest.keyClicks(line, "u")
    assert picker.ok.isEnabled()
    picker.accept()
    assert picker.result_cmd == ("tv", "Menu", "Press")
    picker = CommandPicker(devices, preset=("tv", "PowerOn", "Press"))
    assert picker.ok.isEnabled()
    line = picker.cmd_combo.lineEdit()
    line.selectAll()
    QTest.keyClicks(line, "menu")
    assert not picker.ok.isEnabled()
