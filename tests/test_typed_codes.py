"""A code typed by hand, in any protocol, and a Flipper .ir file the owner has.

A tester had a Sony 20-bit code written down and a Flipper file of their remote, and no
way to give either to a device short of learning it from a remote they did not have. Both
go through what the online catalogues already use (public_ir_sources), so a typed or
file code is sent as a database code in that protocol would be.
"""
from __future__ import annotations

import contextlib
import io

import pytest

from afterglow import ir_signal, project_devices, public_ir_sources

FLIPPER_FILE = """Filetype: IR signals file
Version: 1
#
name: Power
type: parsed
protocol: NECext
address: 04 F3 00 00
command: 08 00 00 00
#
name: Mute
type: raw
frequency: 38000
duty_cycle: 0.330000
data: 9000 4500 560 560 560 1690 560 560
#
name: Odd
type: parsed
protocol: NoSuchThing
address: 00 00 00 00
command: 01 00 00 00
"""


def _device():
    return {"schema": "afterglow-project-device/1", "id": "1", "label": "Amp",
            "type": "AudioVideoReceiver", "mfr": "M", "model": "X",
            "commands": [["VolumeUp", "VolumeUp", "", "", "VolumeUp"]],
            "signals": {"VolumeUp": ir_signal.protocol_signal(
                "nec1", {"address": 3, "command": 1})}}


def test_every_protocol_with_a_definition_can_be_typed():
    protocols = {item["name"]: item for item in public_ir_sources.typed_protocols()}
    assert protocols["Sony20"]["parameters"] == [("D", 0, 31, False), ("S", 0, 255, False),
                                                 ("F", 0, 127, False)]
    assert ("T", 0, 1, True) in protocols["RC5"]["parameters"]       # may be left out
    assert len(protocols) > 200


def test_a_typed_code_is_rendered_and_a_wrong_one_says_why():
    signal = public_ir_sources.typed_signal("sony20", {"D": 26, "S": 75, "F": 21})
    assert signal["kind"] == "protocol"
    assert signal["provenance"]["irp_parameters"] == {"D": 26, "S": 75, "F": 21}
    with pytest.raises(ValueError, match="^This code needs S and F as well"):
        public_ir_sources.typed_signal("Sony20", {"D": 26})
    with pytest.raises(ValueError, match="but in this protocol it must be .* Change it"):
        public_ir_sources.typed_signal("Sony20", {"D": 40, "S": 1, "F": 1})


def test_a_flipper_file_is_read_and_what_it_cannot_send_is_named():
    commands = public_ir_sources.flipper_file(FLIPPER_FILE)
    assert [(c["name"], c["signal"] and c["signal"]["kind"]) for c in commands] == [
        ("Power", "protocol"), ("Mute", "waveform"), ("Odd", None)]
    assert "NoSuchThing" in commands[2]["reason"]
    assert all(c["signal"]["provenance"]["kind"] == "flipper-file"
               for c in commands[:2])


def test_a_typed_code_reaches_the_device_and_the_remote(qapp_or_skip, monkeypatch, build):
    from afterglow.gui import code_entry, device_wizard
    device = _device()
    editor = device_wizard.DeviceEditor([], existing=device, project={"devices": [device]})

    def typed(dialog):
        dialog.name.setText("Input")
        dialog.set_values("Sony20", {"D": "26", "S": "0x4B", "F": "21"})
        code_entry.CodeEntryDialog.accept(dialog)
        return True
    monkeypatch.setattr(code_entry.CodeEntryDialog, "exec", typed)
    editor.page_cmds._type_code()
    spec = editor._collect()
    assert [c[0] for c in spec["commands"]] == ["VolumeUp", "Input"]
    assert spec["signals"]["Input"]["provenance"]["irp_parameters"] == {
        "D": 26, "S": 75, "F": 21}
    # the device carries the definition the code names, so it stands on its own
    assert spec["signals"]["Input"]["protocol"] in spec["portable_protocol_definitions"]
    project_devices.validate(spec)
    with contextlib.redirect_stdout(io.StringIO()):
        assert build({"devices": [spec], "activities": []}).stat().st_size


def test_a_wrong_value_keeps_the_dialog_open_and_says_why(qapp_or_skip):
    from afterglow.gui.code_entry import CodeEntryDialog
    dialog = CodeEntryDialog()
    dialog.name.setText("Input")
    dialog.set_values("Sony20", {"D": "26", "S": "zz", "F": "1"})
    dialog.accept()
    assert dialog.result is None and "number" in dialog.problem.text()
    dialog.set_values("Sony20", {"S": "300"})
    dialog.accept()
    assert dialog.result is None and dialog.problem.text().startswith("S is 300, but in this protocol it must be")


def test_a_flipper_file_brings_its_commands_in(qapp_or_skip, monkeypatch, tmp_path):
    from afterglow.qt.QtWidgets import QFileDialog, QMessageBox
    from afterglow.gui import device_wizard
    path = tmp_path / "amp.ir"
    path.write_text(FLIPPER_FILE.replace("name: Mute", "name: VolumeUp"), encoding="utf-8")
    device = _device()
    editor = device_wizard.DeviceEditor([], existing=device, project={"devices": [device]})
    told = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(path), ""))
    monkeypatch.setattr(QMessageBox, "information", lambda *a: told.append(a[2]))
    # VolumeUp is the device's already: No keeps its own code
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.No)
    editor.page_cmds._flipper_file()
    spec = editor._collect()
    assert [c[0] for c in spec["commands"]] == ["VolumeUp", "Power"]
    assert spec["signals"]["VolumeUp"] == device["signals"]["VolumeUp"]
    assert spec["commands"][0][4] == "VolumeUp"                       # its key kept
    assert "1 command(s) brought in" in told[0] and "Odd" in told[0]
    project_devices.validate(spec)
