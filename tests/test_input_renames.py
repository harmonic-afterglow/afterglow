"""An input renamed or removed on the Power and inputs page is followed by the
activities that switch to it. rename_inputs existed, and only model matching called it:
an activity kept switching to "HDMI 1" after the input was called "Console", and the
build switched to nothing."""
from __future__ import annotations

WAVE = {"schema": "afterglow-ir-signal/1", "kind": "waveform", "carrier_hz": 38000,
        "pulses_us": [9000, -4500, 560, -560, 560, -40000]}


def _project():
    names = ("Power", "InputHdmi1", "InputHdmi2")
    device = {"schema": "afterglow-project-device/1", "id": "7", "label": "TV",
              "type": "Television", "mfr": "", "model": "",
              "commands": [[n, n, "", "", None] for n in names],
              "signals": {n: dict(WAVE, name=n) for n in names},
              "power_cmd": "Power",
              "inputs": [["HDMI 1", "InputHdmi1"], ["HDMI 2", "InputHdmi2"]]}
    watch = {"id": "1001", "label": "Watch", "display": "7", "control": "7",
             "input": ["7", "HDMI 2"],
             "enter": [["input", "7", "HDMI 1"]],
             "hard_macros": {"Menu": [["input", "7", "HDMI 2"]]}}
    return {"settings": {"remote": "harmony-900"}, "devices": [device],
            "activities": [watch]}


def _edit(project, monkeypatch, change, answer=None):
    from afterglow.gui import tabs
    from afterglow.qt.QtWidgets import QMessageBox
    said = []
    answer = answer or QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(
        lambda parent, title, text, *a: said.append((title, text)) or answer))

    def exec_(editor):
        change(editor.page_inputs)
        editor.accept()
        return int(editor.result_spec is not None)
    monkeypatch.setattr(tabs.DeviceEditor, "exec", exec_)
    tabs.DevicesTab(project, []).edit_device(0)
    return said


def test_a_renamed_input_is_followed_by_the_activities(qapp_or_skip, monkeypatch):
    project = _project()

    def rename(page):
        page.table.item(0, 0).setText("Console")
        page._touch_inputs()
    assert _edit(project, monkeypatch, rename) == []
    watch = project["activities"][0]
    assert project["devices"][0]["inputs"][0] == ["Console", "InputHdmi1"]
    assert watch["enter"] == [["input", "7", "Console"]]
    assert watch["input"] == ["7", "HDMI 2"]


def test_a_removed_input_in_use_is_named_and_taken_out(qapp_or_skip, monkeypatch):
    project = _project()

    def remove(page):
        page.table.setCurrentCell(1, 0)
        page._remove_direct()
    [(title, text)] = _edit(project, monkeypatch, remove)
    assert title == "Some removed inputs are in use"
    assert "input HDMI 2 - activity 'Watch', input" in text
    assert "input HDMI 2 - activity 'Watch', Menu key" in text
    watch = project["activities"][0]
    assert "input" not in watch and "Menu" not in watch.get("hard_macros", {})
    assert watch["enter"] == [["input", "7", "HDMI 1"]]


def test_commands_and_inputs_removed_together_are_said_together(qapp_or_skip, monkeypatch):
    project = _project()
    project["activities"][0]["enter"].append(["command", "7", "InputHdmi1"])

    def remove_both(page):
        page.table.setCurrentCell(1, 0)
        page._remove_direct()

    from afterglow.gui import tabs
    # a command removed on the Commands page, as far as Save is concerned
    monkeypatch.setattr(tabs.DeviceEditor, "removed_commands", lambda self: ["InputHdmi1"])
    [(title, text)] = _edit(project, monkeypatch, remove_both)
    assert title == "Some removed commands and inputs are in use"
    assert text.startswith("These commands and inputs are removed")
