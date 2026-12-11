"""Macro steps copied in one project and pasted after opening another go to the device
of the same name there, or are refused - not onto whichever device has the same id."""
from __future__ import annotations

import pytest


def _device(did, label):
    return {"id": did, "label": label, "commands": [["Power", "Power", "", "", None],
                                                    ["Mute", "Mute", "", "", None]],
            "signals": {}}


@pytest.fixture
def editors(qapp_or_skip):
    from afterglow.gui import macro
    made = []

    def make(devices, steps=None):
        editor = macro.MacroEditorWidget(devices, existing_macro=steps)
        made.append(editor)
        return editor
    yield make
    for editor in made:
        editor.deleteLater()
    macro._COPIED.clear()
    macro._COPIED_NAMES.clear()


def _copy_all(editor):
    editor.table.selectAll()
    editor.copy_steps()


def _steps(editor):
    from afterglow.qt.QtCore import Qt
    return [editor.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            for row in range(editor.table.rowCount())]


def test_a_paste_goes_to_the_device_of_the_same_name(editors):
    first = editors([_device("1", "TV"), _device("2", "Amp")], [["command", "1", "Power"]])
    _copy_all(first)
    # another project: id 1 is its amplifier, its TV is id 2
    second = editors([_device("1", "Amp"), _device("2", "TV")])
    second.paste_steps()
    assert [list(step)[:3] for step in _steps(second)] == [["command", "2", "Power"]]


def test_a_paste_naming_a_device_the_project_lacks_is_refused(editors, monkeypatch):
    from afterglow.qt.QtWidgets import QMessageBox
    said = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(a[2]))
    first = editors([_device("1", "TV")], [["command", "1", "Power"]])
    _copy_all(first)
    second = editors([_device("1", "Projector")])
    second.paste_steps()
    assert _steps(second) == []
    assert said and "does not have" in said[0]


def test_a_paste_in_the_same_project_is_as_before(editors):
    devices = [_device("1", "TV"), _device("2", "Amp")]
    first = editors(devices, [["command", "2", "Mute"]])
    _copy_all(first)
    second = editors(devices)
    second.paste_steps()
    assert [list(step)[:3] for step in _steps(second)] == [["command", "2", "Mute"]]
