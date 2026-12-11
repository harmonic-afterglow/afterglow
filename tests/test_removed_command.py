"""A command removed in the device editor takes its uses with it, and says which.

A removed command's screen button stayed; once another command was renamed to the
removed one's name, the button sent that one. Save now names every place that still uses
a removed command and asks; saving takes each out by the rule of its place.
"""
from __future__ import annotations

WAVE = {"schema": "afterglow-ir-signal/1", "kind": "waveform", "carrier_hz": 38000,
        "pulses_us": [9000, -4500, 560, -560, 560, -40000]}


def _project():
    device = {"schema": "afterglow-project-device/1", "id": "7", "label": "TV",
              "type": "Television", "mfr": "", "model": "",
              "commands": [[n, n, "", "", None] for n in ("Power", "PowerToggle", "Menu")],
              "signals": {n: dict(WAVE, name=n, pulses_us=WAVE["pulses_us"][:-1] + [-40000 - i])
                          for i, n in enumerate(("Power", "PowerToggle", "Menu"))},
              "power_cmd": "PowerToggle"}
    activity = {"id": "1001", "label": "Watch", "display": "7", "control": "7",
                "enter": [["command", "7", "Power"]],
                "soft_buttons": [["Power", "7", "Power"], ["Menu", "7", "Menu"]]}
    return {"settings": {"remote": "harmony-900"}, "devices": [device],
            "activities": [activity]}


def _edit(project, monkeypatch, answer, change):
    from afterglow.gui import tabs
    from afterglow.qt.QtWidgets import QMessageBox
    said = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(
        lambda parent, title, text, *a: said.append((title, text)) or answer))

    def exec_(editor):
        change(editor.page_cmds)
        editor.accept()
        return int(editor.result_spec is not None)
    monkeypatch.setattr(tabs.DeviceEditor, "exec", exec_)
    tabs.DevicesTab(project, []).edit_device(0)
    return said


def _remove_power_and_rename_toggle(page):
    page.table.selectRow(0)
    page._remove_selected()
    page.table.item(0, 0).setText("Power")


def test_removing_a_used_command_names_its_uses_and_takes_them_out(qapp_or_skip,
                                                                  monkeypatch):
    from afterglow.qt.QtWidgets import QMessageBox
    project = _project()
    said = _edit(project, monkeypatch, QMessageBox.StandardButton.Yes,
                 _remove_power_and_rename_toggle)
    [(title, text)] = said
    assert title == "Some removed commands are in use"
    assert "Power - activity 'Watch', starting steps" in text
    assert "Power - activity 'Watch', button 'Power'" in text
    assert text.isascii()
    activity = project["activities"][0]
    # the removed command's step and button are gone; the renamed one sends only its own
    assert activity["enter"] == []
    assert activity["soft_buttons"] == [None, ["Menu", "7", "Menu"]]
    device = project["devices"][0]
    assert device["power_cmd"] == "Power"                # PowerToggle, renamed
    assert device["signals"]["Power"]["pulses_us"][-1] == -40001


def test_saying_no_keeps_the_project_as_it_was(qapp_or_skip, monkeypatch):
    import copy

    from afterglow.qt.QtWidgets import QMessageBox
    project = _project()
    before = copy.deepcopy(project)
    _edit(project, monkeypatch, QMessageBox.StandardButton.No,
          _remove_power_and_rename_toggle)
    assert project == before


def test_a_command_nothing_uses_is_removed_without_asking(qapp_or_skip, monkeypatch):
    from afterglow.qt.QtWidgets import QMessageBox
    project = _project()
    project["activities"][0]["soft_buttons"] = [["Power", "7", "Power"]]
    project["activities"][0]["enter"] = []

    def remove_menu(page):
        page.table.selectRow(2)
        page._remove_selected()
    said = _edit(project, monkeypatch, QMessageBox.StandardButton.Yes, remove_menu)
    assert said == []
    assert [row[0] for row in project["devices"][0]["commands"]] == ["Power", "PowerToggle"]
