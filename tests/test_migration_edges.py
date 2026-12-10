"""Two crashes on the way into a build: a non-900 project with an older or broken device
(normalise_project called a migration only the 900's backend has), and a device with a
multi-step input (migrate._vital put the list of steps into a set)."""
from __future__ import annotations

import pytest

from afterglow import migrate, project_devices


def test_an_older_900_device_in_another_remote_s_project_is_still_read():
    legacy = {"schema": "harmony-ir-device/1", "id": "1", "label": "TV",
              "manufacturer": "Test", "model": "TV", "type": "Television",
              "protocol": "Denon-K", "commands": [["PowerToggle", "Power", "", "", None]],
              "raw_codes": {"PowerToggle": "0x0000E803010100E0E067980101E0E06798"}}
    project = project_devices.normalise_project(
        {"settings": {"remote": "harmony-one"}, "devices": [legacy], "activities": []})
    assert project_devices.is_portable(project["devices"][0])


def test_a_broken_device_in_a_one_project_is_named_not_an_attribute_error():
    broken = {"schema": "afterglow-project-device/1", "id": "2", "label": "Lamp"}
    with pytest.raises(ValueError, match="needs commands"):
        project_devices.normalise_project(
            {"settings": {"remote": "harmony-one"}, "devices": [broken], "activities": []})


def test_a_multi_step_input_s_commands_are_vital():
    device = {"inputs": [["TV", ["InputNext", {"delay_ms": 500}, "InputTuner"]],
                         ["HDMI 1", "InputHdmi1"],
                         ["Game", [["command", "tv", "InputGame"]]]]}
    names = {"InputNext", "InputTuner", "InputHdmi1", "InputGame", "Menu"}
    assert migrate._vital(device, names) == [
        "InputGame", "InputHdmi1", "InputNext", "InputTuner"]
