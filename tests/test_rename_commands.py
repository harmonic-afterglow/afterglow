"""A command renamed in the device editor keeps its code, and is followed everywhere.

A tester renamed two commands imported from a MyHarmony configuration and Save did
nothing: the code was looked up under the new name, found nothing, and the device was
refused for "missing signals" - in the log only. The power choice, inputs, page and the
activities using it also kept the old name.
"""
from __future__ import annotations

WAVE = {"schema": "afterglow-ir-signal/1", "kind": "waveform", "carrier_hz": 38000,
        "pulses_us": [9000, -4500, 560, -560, 560, -40000], "name": "Power"}


def _device():
    return {"schema": "afterglow-project-device/1", "id": "7", "label": "Switch",
            "type": "AudioVideoSwitch", "mfr": "", "model": "",
            "commands": [["Power", "Power", "", "", None], ["Input1", "", "", "", None]],
            "signals": {"Power": dict(WAVE), "Input1": dict(WAVE, name="Input1")},
            "power_cmd": "Power", "inputs": [["HDMI 1", "Input1"]],
            "screen_buttons": [["Power", "Power"]]}


def test_a_renamed_command_keeps_its_code_and_its_place(qapp_or_skip):
    from afterglow.gui.device_wizard import DeviceEditor
    project = {"settings": {"remote": "harmony-one"}, "devices": [_device()],
               "activities": []}
    editor = DeviceEditor([], existing=project["devices"][0], project=project)
    table = editor.page_cmds.table
    table.item(0, 0).setText("Hdmi 6x2 Power")
    table.item(1, 0).setText("HDMI One")
    spec = editor._collect()                      # used to raise "missing signals"
    assert spec["signals"]["Hdmi 6x2 Power"]["pulses_us"] == WAVE["pulses_us"]
    assert "Power" not in spec["signals"]
    assert spec["power_cmd"] == "Hdmi 6x2 Power"
    assert spec["inputs"] == [["HDMI 1", "HDMI One"]]
    assert spec["screen_buttons"][0][0] == "Hdmi 6x2 Power"
    assert editor.renames() == {"Power": "Hdmi 6x2 Power", "Input1": "HDMI One"}


def test_the_activities_follow_a_renamed_command():
    from afterglow import project_devices
    device = _device()
    activity = {"id": "1001", "label": "Watch",
                "enter": [["command", "7", "Power"], ["command", "8", "Power"]],
                "hard_macros": {"Menu": [["command", "7", "Input1"]]},
                "soft_buttons": [{"label": "P", "device": "7", "command": "Power"},
                                 ["In", "7", "Input1"]],
                "image_buttons": [["Ch", "command", ["7", "Power"], None]]}
    project_devices.rename_commands(device, {"Power": "On/Off"}, [activity])
    assert activity["enter"] == [["command", "7", "On/Off"], ["command", "8", "Power"]]
    assert activity["soft_buttons"][0]["command"] == "On/Off"
    assert activity["image_buttons"][0][2] == ["7", "On/Off"]
    assert activity["hard_macros"]["Menu"] == [["command", "7", "Input1"]]


def test_save_says_why_a_device_cannot_be_saved(qapp_or_skip, monkeypatch, problem_boxes):
    from afterglow.gui import device_wizard
    project = {"settings": {"remote": "harmony-one"}, "devices": [_device()],
               "activities": []}
    editor = device_wizard.DeviceEditor([], existing=project["devices"][0], project=project)
    monkeypatch.setattr(editor, "_collect", lambda: (_ for _ in ()).throw(
        ValueError("missing signals for ['X']")))
    editor.accept()
    said = [shown.full for shown in problem_boxes]
    assert said and "missing signals" in said[0].lower()
    assert editor.result_spec is None


def test_a_command_is_copied_from_another_device_with_its_code(qapp_or_skip):
    """A model's database entry lacked a button the tester's other device had."""
    from afterglow.gui.device_wizard import DeviceEditor
    other = dict(_device(), id="8", label="Old TV",
                 commands=[["Picture", "Picture", "", "", None]],
                 signals={"Picture": dict(WAVE, name="Picture")})
    project = {"settings": {"remote": "harmony-one"}, "devices": [_device(), other],
               "activities": []}
    editor = DeviceEditor([], existing=project["devices"][0], project=project)
    commands = editor.page_cmds
    assert not commands.copy_btn.isHidden()
    commands.copy_commands([("Picture", other["signals"]["Picture"]),
                            ("Power", other["signals"]["Picture"])])   # a name it has
    spec = editor._collect()
    assert spec["signals"]["Picture"]["pulses_us"] == WAVE["pulses_us"]
    assert "Power (2)" in spec["signals"] and spec["signals"]["Power"] == WAVE


def test_a_renamed_command_is_followed_into_sequences_and_states():
    """An import's sequences - an input chosen in several steps, a state's route to a
    value - named the old command after a model was matched, and the build stopped."""
    from afterglow import project_devices
    device = _device()
    device["inputs"] = [["Input 1", ["Command 1F", {"delay_ms": 300},
                                     {"set": "Screen", "to": "1"}]]]
    device["control_states"] = [{"id": "Screen", "values": ["1"],
                                 "select": {"1": {"steps": ["Command 1F"]}},
                                 "next": [{"command": "Command 1F", "hold_ms": None}]}]
    project_devices.rename_commands(device, {"Command 1F": "Wide"})
    assert device["inputs"] == [["Input 1", ["Wide", {"delay_ms": 300},
                                             {"set": "Screen", "to": "1"}]]]
    assert device["control_states"][0]["select"] == {"1": {"steps": ["Wide"]}}
    assert device["control_states"][0]["next"] == [{"command": "Wide", "hold_ms": None}]


# A code is the row's, not the name's (device_commands.CODE_KEY).

def _recording(number):
    """A captured code, told apart by its last space; a captured code has no address
    and command cells, which for a protocol code overwrote whatever was looked up."""
    return dict(WAVE, pulses_us=WAVE["pulses_us"][:-1] + [-40000 - number])


def _codes(names):
    return {"schema": "afterglow-project-device/1", "id": "7", "label": "TV",
            "type": "Television", "mfr": "", "model": "",
            "commands": [[n, n, "", "", None] for n in names],
            "signals": {n: dict(_recording(i), name=n) for i, n in enumerate(names)}}


def _editor(device):
    from afterglow.gui.device_wizard import DeviceEditor
    project = {"settings": {"remote": "harmony-900"}, "devices": [device], "activities": []}
    return DeviceEditor([], existing=device, project=project)


def _command_of(spec, name):
    return -40000 - spec["signals"][name]["pulses_us"][-1]


def test_a_rename_onto_a_removed_name_keeps_the_renamed_row_s_code(qapp_or_skip):
    """Remove Power, rename PowerToggle to Power: Power took the removed row's code."""
    editor = _editor(_codes(["Power", "PowerToggle"]))
    page = editor.page_cmds
    page.table.selectRow(0)
    page._remove_selected()
    page.table.item(0, 0).setText("Power")
    spec = editor._collect()
    assert _command_of(spec, "Power") == 1            # PowerToggle's, not the removed 0
    assert set(spec["signals"]) == {"Power"}


def test_a_chain_of_renames_keeps_each_row_s_code(qapp_or_skip):
    """Back to Return, then Exit to Back: the old Exit row sent Back's code."""
    editor = _editor(_codes(["Back", "Exit"]))
    table = editor.page_cmds.table
    table.item(0, 0).setText("Return")
    table.item(1, 0).setText("Back")
    spec = editor._collect()
    assert _command_of(spec, "Return") == 0 and _command_of(spec, "Back") == 1


def test_power_follows_its_row_through_a_chain_of_renames(qapp_or_skip):
    device = dict(_codes(["A", "B"]), power_on_cmd="A", power_off_cmd="B")
    editor = _editor(device)
    table = editor.page_cmds.table
    table.item(1, 0).setText("C")                    # B to C first,
    table.item(0, 0).setText("B")                    # then A to B
    spec = editor._collect()
    assert (spec["power_on_cmd"], spec["power_off_cmd"]) == ("B", "C")


def test_the_device_s_own_references_are_renamed_once(qapp_or_skip):
    """The editor renamed the carried fields, then DevicesTab renamed the device again."""
    from afterglow.gui import tabs
    device = dict(_codes(["A", "B"]), numeric={"digits": {"1": "A"}})
    project = {"settings": {"remote": "harmony-900"}, "devices": [device],
               "activities": [{"id": "1001", "label": "Watch",
                               "enter": [["command", "7", "A"]]}]}
    real_exec = tabs.DeviceEditor.exec

    def exec_(editor):
        editor.page_cmds.table.item(1, 0).setText("C")
        editor.page_cmds.table.item(0, 0).setText("B")
        editor.accept()
        return 1
    tabs.DeviceEditor.exec = exec_
    try:
        tab = tabs.DevicesTab(project, [])
        tab.edit_device(0)
    finally:
        tabs.DeviceEditor.exec = real_exec
    saved = project["devices"][0]
    assert saved["numeric"] == {"digits": {"1": "B"}}
    assert project["activities"][0]["enter"] == [["command", "7", "B"]]


def test_a_code_brought_in_keeps_with_its_row_when_renamed(qapp_or_skip):
    """A code learned as a new row was kept under the name it was learned as; renamed,
    the row had no code and Save was refused for good."""
    editor = _editor(_codes(["Power"]))
    page = editor.page_cmds
    page._put_code("Menu", _recording(9), "learned", "Learned")
    page.table.item(1, 0).setText("Home")
    spec = editor._collect()
    assert _command_of(spec, "Home") == 9 and "Menu" not in spec["signals"]


def test_a_code_brought_in_goes_with_its_row_when_removed(qapp_or_skip):
    editor = _editor(_codes(["Power"]))
    page = editor.page_cmds
    page._put_code("Menu", _recording(9), "learned", "Learned")
    page.table.selectRow(1)
    page._remove_selected()
    assert set(editor._collect()["signals"]) == {"Power"}


def test_copy_from_onto_a_name_renamed_away_keeps_both_codes(qapp_or_skip):
    editor = _editor(_codes(["Back"]))
    page = editor.page_cmds
    page.table.item(0, 0).setText("Return")
    page.copy_commands([("Back", _recording(5))])
    spec = editor._collect()
    assert _command_of(spec, "Return") == 0 and _command_of(spec, "Back") == 5


def test_a_copied_command_brings_its_protocol_definition(qapp_or_skip):
    """A command copied from a device whose protocol only that device carries (a typed
    or Flipper code, a Logitech database protocol) must bring the definition: otherwise
    deleting the source device later leaves the copy with an unknown protocol."""
    from afterglow.gui.device_wizard import DeviceEditor
    import json

    from afterglow import ir_protocol
    definition = dict(json.loads((ir_protocol.LIBRARY / "nec1.json").read_text()),
                      id="irp-test", name="Test (IRP)")
    from afterglow import ir_signal
    signal = ir_signal.protocol_signal("irp-test", {"address": 4, "command": 5}, name="Picture")
    other = dict(_device(), id="8", label="Old TV",
                 commands=[["Picture", "Picture", "", "", None]],
                 signals={"Picture": signal},
                 portable_protocol_definitions={"irp-test": definition})
    project = {"settings": {"remote": "harmony-one"}, "devices": [_device(), other],
               "activities": []}
    editor = DeviceEditor([], existing=project["devices"][0], project=project)
    editor.page_cmds.copy_commands([("Picture", signal, definition)])
    spec = editor._collect()
    assert spec["portable_protocol_definitions"]["irp-test"] == definition
