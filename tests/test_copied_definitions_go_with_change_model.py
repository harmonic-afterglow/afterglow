"""The definition of a protocol comes with a command copied from another device, and is
kept with the device for as long as a command of it uses the protocol. With another model
picked nothing did, and the old one's definitions were saved in the new one for good."""
from __future__ import annotations

import json

import pytest

from afterglow import ir_protocol, ir_signal, irp_portable, project_devices


def _definition(protocol, name="Test"):
    return dict(json.loads((ir_protocol.LIBRARY / "nec1.json").read_text()),
                id=protocol, name=name)


def _signal(name, protocol="nec1"):
    return ir_signal.protocol_signal(protocol, {"address": 4, "command": 5}, name=name)


def _device(signals, **more):
    return {"schema": project_devices.SCHEMA, "id": "7", "label": "TV",
            "type": "Television", "mfr": "A", "model": "M",
            "commands": [[name, name, "", "", None] for name in signals],
            "signals": signals, **more}


COPIED = ("Picture", _signal("Picture", "irp-copied"), _definition("irp-copied"))


@pytest.fixture(params=["editor", "wizard"])
def dialog(request, qapp_or_skip):
    from afterglow.gui.device_editor import DeviceEditor
    from afterglow.gui.device_wizard import DeviceWizard
    if request.param == "wizard":
        return DeviceWizard([])
    device = _device({"Power": _signal("Power")})
    return DeviceEditor([], existing=device, project={
        "settings": {"remote": "harmony-one"}, "devices": [device], "activities": []})


def _pick(dialog, model):
    dialog._loaded_tpl = model
    dialog.page_cmds.load_template(model)


def _definitions(dialog):
    return dialog._collect().get("portable_protocol_definitions") or {}


def test_a_copied_definition_goes_with_the_model_it_was_copied_into(dialog):
    dialog.page_cmds.copy_commands([COPIED])
    assert set(_definitions(dialog)) == {"irp-copied"}
    _pick(dialog, _device({"Menu": _signal("Menu")}))
    assert _definitions(dialog) == {}


def test_a_copied_definition_goes_with_its_command_alone(dialog):
    page = dialog.page_cmds
    page.copy_commands([COPIED, ("Wide", _signal("Wide", "irp-copied"), COPIED[2])])
    page.table.selectRow(page._row_of("Picture"))
    page._remove_selected()
    assert set(_definitions(dialog)) == {"irp-copied"}      # Wide is still sent with it
    page.table.selectRow(page._row_of("Wide"))
    page._remove_selected()
    assert _definitions(dialog) == {}
    other = _definition("irp-copied", "Another device's")
    page.copy_commands([(*COPIED[:2], other)])
    assert _definitions(dialog) == {"irp-copied": other}


def test_a_model_s_own_definitions_stay_and_a_copy_after_it_brings_its_own(dialog):
    dialog.page_cmds.copy_commands([COPIED])
    own = _definition("irp-own")
    _pick(dialog, _device({"Menu": _signal("Menu", "irp-own")},
                          portable_protocol_definitions={"irp-own": own}))
    assert _definitions(dialog) == {"irp-own": own}
    other = _definition("irp-copied", "Another device's")
    dialog.page_cmds.copy_commands([(*COPIED[:2], other)])
    assert _definitions(dialog) == {"irp-own": own, "irp-copied": other}


def test_a_code_typed_after_change_model_does_not_bring_the_old_definitions_back(
        qapp_or_skip, monkeypatch):
    from afterglow.gui.device_editor import DeviceEditor
    device = _device({"Picture": COPIED[1]},
                     portable_protocol_definitions={"irp-copied": COPIED[2]})
    editor = DeviceEditor([], existing=device, project={
        "settings": {"remote": "harmony-one"}, "devices": [device], "activities": []})
    typed = _definition("irp-typed")
    monkeypatch.setitem(irp_portable._COMPILED, "irp-typed", typed)
    _pick(editor, _device({"Menu": _signal("Menu")}))
    editor.page_cmds._put_code("Wide", _signal("Wide", "irp-typed"), "typed", "Typed")
    assert _definitions(editor) == {"irp-typed": typed}


def test_what_an_import_brought_stays_while_the_model_does(qapp_or_skip):
    """Copied, removed and saved: the device's own definitions are not looked at."""
    from afterglow.gui.device_editor import DeviceEditor
    own = {name: _definition(name) for name in ("irp-used", "irp-spare")}
    device = _device({"Power": _signal("Power", "irp-used")},
                     portable_protocol_definitions=own)
    editor = DeviceEditor([], existing=device, project={
        "settings": {"remote": "harmony-one"}, "devices": [device], "activities": []})
    page = editor.page_cmds
    page.copy_commands([COPIED])
    page.table.selectRow(1)
    page._remove_selected()
    assert _definitions(editor) == own
