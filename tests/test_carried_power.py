"""Power edits on a device read from a 900 or 1100 reach the build.

Such a device carries its configuration's states whole, and the builder wrote them back
as read; the power fields the device editor shows were only a view of the Power state,
so changing the power command or delay there changed nothing the remote received.
"""
from __future__ import annotations

import contextlib
import io

from afterglow import project_devices
from afterglow.backends.harmony_pk import states as states_mod
from afterglow.backends.harmony_pk.builder.devices import carried_power


def _send(command, device="7"):
    return {"target": "Device", "operation": "SendCommand",
            "params": [["DeviceId", device], ["Command", command], ["Modifier", "Press"]]}


def _carried():
    return [{"id": "Power", "values": ["Off", "On"], "delay": 4000,
             "actions": [{"group": "RelativeActions", "kind": "NextAction", "name": None,
                          "actions": [_send("PowerToggle")]}]},
            {"id": "Input", "values": ["HDMI1"],
             "actions": [{"group": "DiscreteActions", "kind": "SetAction",
                          "name": "HDMI1", "actions": [_send("InputHdmi1")]}]}]


def _device(**fields):
    return dict({"id": "7", "states": _carried(), "power_cmd": "PowerToggle",
                 "power_delay": 4000}, **fields)


def test_an_untouched_device_s_states_are_handed_back_as_they_are():
    states = _carried()
    assert carried_power(_device(states=states), states) is states


def test_discrete_power_chosen_in_the_editor_replaces_the_toggle():
    spec = _device(power_cmd=None, power_on_cmd="PowerOn", power_off_cmd="PowerOff")
    power = states_mod.power_commands(carried_power(spec, spec["states"]))
    assert (power.get("on"), power.get("off"), power.get("toggle")) == (
        "PowerOn", "PowerOff", None)
    assert power["delay"] == 4000


def test_a_new_power_delay_is_written_and_nothing_else_changes():
    spec = _device(power_delay=6000)
    out = carried_power(spec, spec["states"])
    assert states_mod.power_commands(out) == {"toggle": "PowerToggle", "delay": 6000}
    assert out[1] == _carried()[1]


def test_no_delay_is_invented_where_the_configuration_had_none():
    """The editor shows a default delay when the configuration had none."""
    states = _carried()
    del states[0]["delay"]
    assert carried_power(_device(states=states, power_delay=1500), states) is states


def test_a_rename_reaches_the_carried_states():
    device = _device()
    project_devices.rename_commands(device, {"PowerToggle": "Power", "InputHdmi1": "HDMI 1"})
    assert states_mod.power_commands(device["states"])["toggle"] == "Power"
    assert device["states"][1]["actions"][0]["actions"][0]["params"][1] == ["Command",
                                                                            "HDMI 1"]
    # and the power fields still agree with the states, so nothing is regenerated
    assert carried_power(device, device["states"]) is device["states"]


def test_every_device_of_a_real_configuration_keeps_its_states(configs, configs_1100,
                                                                tmp_path):
    from afterglow import ezhex, importer
    for index, config in enumerate(list(configs) + list(configs_1100)):
        tree = tmp_path / f"tree-{index}"
        with contextlib.redirect_stdout(io.StringIO()):
            ezhex.unpack(str(config), str(tree))
            project = importer.build_project(str(tree))
        for device in project["devices"]:
            if device.get("states"):
                assert carried_power(device, device["states"]) is device["states"], (
                    config.name, device.get("label"))
