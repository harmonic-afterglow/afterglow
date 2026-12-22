"""A Flipper .ir file may hold two commands of one name, or of names differing only in
case. Both are brought in, the later one numbered, and the count said is what was kept."""
from __future__ import annotations

from afterglow import public_ir_sources

FILE = """Filetype: IR signals file
Version: 1
#
name: Power
type: parsed
protocol: NEC
address: 04 00 00 00
command: 08 00 00 00
#
name: power
type: parsed
protocol: NEC
address: 04 00 00 00
command: 09 00 00 00
#
name: Power
type: parsed
protocol: NEC
address: 04 00 00 00
command: 0A 00 00 00
"""


def test_every_command_of_a_flipper_file_keeps_a_name_of_its_own():
    from afterglow.gui.device_commands import _distinct_names
    commands = public_ir_sources.flipper_file(FILE)
    names = [entry["name"] for entry in _distinct_names(commands)]
    assert names == ["Power", "power (2)", "Power (3)"]
    assert len({name.lower() for name in names}) == 3


def test_a_device_brings_in_all_three_and_says_three(qapp_or_skip, tmp_path, monkeypatch):
    from afterglow.gui.device_editor import DeviceEditor
    from afterglow.qt import QtWidgets
    path = tmp_path / "remote.ir"
    path.write_text(FILE)
    said = []
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName",
                        staticmethod(lambda *a, **k: (str(path), "")))
    monkeypatch.setattr(QtWidgets.QMessageBox, "information",
                        staticmethod(lambda _parent, _title, text, *a: said.append(text)))
    device = {"id": "7", "label": "TV", "type": "Television", "commands": [], "signals": {}}
    project = {"settings": {"remote": "harmony-one"}, "devices": [device], "activities": []}
    editor = DeviceEditor([], existing=device, project=project)
    editor.page_cmds._flipper_file()
    names = [row[0] for row in editor.page_cmds.get_commands()]
    assert sorted(names) == ["Power", "Power (3)", "power (2)"]
    assert said and said[0].startswith("3 command(s)")
