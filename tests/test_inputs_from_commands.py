"""A command picked as an activity's input, for a device with no inputs, is that input.

The input picker offers such a device's commands, and every remote's build skipped the
one picked ("'AVR-235' has no input 'InputDvd'"): the activity never switched.
"""
from __future__ import annotations

import json

from afterglow import project_devices

from test_harmony_650 import _nec


def _project():
    receiver = {"id": "avr", "label": "AVR-235", "type": "StereoReceiver", "inputs": [],
                "signals": {"PowerToggle": _nec(7, 1), "InputDvd": _nec(7, 2),
                            "InputCd": _nec(7, 3), "VolumeUp": _nec(7, 4)},
                "commands": [["VolumeUp", "", "", "", "VolumeUp"]]}
    return {"devices": [receiver], "activities": [
        {"id": "1", "label": "Play a DVD", "volume": "avr", "control": "avr",
         "power_on_devices": ["avr"], "enter": [["input", "avr", "InputDvd"]]}]}


def test_the_command_becomes_the_devices_input_under_its_own_name():
    # named as the command is, as Logitech's software showed it: no "DVD" made up
    project = _project()
    said = project_devices.inputs_from_commands(project)
    assert project["devices"][0]["inputs"] == [["InputDvd", "InputDvd"]]
    assert project["activities"][0]["enter"] == [["input", "avr", "InputDvd"]]
    assert len(said) == 1 and "InputDvd" in said[0]
    # done once: a second pass, and a second activity picking it, find the input there
    project["activities"].append({"id": "2", "label": "x", "input": ["avr", "InputDvd"]})
    assert project_devices.inputs_from_commands(project) == []
    assert project["activities"][1]["input"] == ["avr", "InputDvd"]
    assert project["devices"][0]["inputs"] == [["InputDvd", "InputDvd"]]


def test_a_step_naming_an_inputs_command_says_the_inputs_own_name():
    project = _project()
    project["devices"][0]["inputs"] = [["DVD", "InputDvd"]]
    assert project_devices.inputs_from_commands(project) == []
    assert project["activities"][0]["enter"] == [["input", "avr", "DVD"]]
    assert project["devices"][0]["inputs"] == [["DVD", "InputDvd"]]


def test_an_input_someone_named_from_its_command_stays_as_it_is():
    # a project an earlier version gave "DVD" keeps it: the name may have been chosen
    project = _project()
    project["devices"][0]["inputs"] = [["DVD", "InputDvd"]]
    project["activities"][0]["enter"] = [["input", "avr", "DVD"]]
    before = json.loads(json.dumps(project))
    assert project_devices.inputs_from_commands(project) == []
    assert project == before


def test_a_device_with_inputs_of_its_own_is_left_as_it_is():
    for own in ({"inputs": [["TV", "InputCd"]]},
                {"input_cycle": {"next": "InputCd", "values": ["A", "B"]}},
                {"states": [{"id": "Input", "values": ["A", "B"]}]}):
        project = _project()
        project["devices"][0].update(own)
        before = json.loads(json.dumps(project))
        assert project_devices.inputs_from_commands(project) == []
        assert project == before
    # nor is a name that is no command of the device
    project = _project()
    project["activities"][0]["enter"] = [["input", "avr", "Phono"]]
    assert project_devices.inputs_from_commands(project) == []
    assert project["devices"][0]["inputs"] == []


def test_the_activity_switches_on_the_harmony_650_and_one():
    from afterglow.backends.harmony_650 import compose
    from afterglow.backends.harmony_one import generate
    for build in (lambda p: compose.build(p, stamp_fields=(0, 0, 12, 0, 0, 2026)),
                  generate.build):
        assert any("has no input 'InputDvd'" in line
                   for line in build(_project())["skipped"])
        project = _project()
        project_devices.inputs_from_commands(project)
        assert build(project)["skipped"] == []


def test_a_build_makes_the_input_without_changing_the_callers_project(tmp_path):
    from afterglow.build_service import ConfigBuildService
    project = {**_project(), "settings": {"remote": "harmony-650"}, "name": "t"}
    before = json.loads(json.dumps(project))
    lines = []
    ConfigBuildService(tmp_path, log=lines.append).build(project)
    assert project == before
    assert any(line.startswith("NOTE: 'AVR-235': InputDvd") for line in lines)
    assert not any("has no input" in line for line in lines)


def test_a_device_from_a_database_without_input_names_keeps_its_commands_names():
    from afterglow import corpus_provider
    assert corpus_provider._inputs({"InputHdmi1", "InputDvd", "VolumeUp"}) == [
        ["InputDvd", "InputDvd"], ["InputHdmi1", "InputHdmi1"]]
