"""Saving a project's devices to the library keeps how each dials a channel. The key that
confirms the number ("finish") is a command name in a project and a SendCommand step as
read from a 900 or 1100; the library kept only the second, so a device saved from a
project lost its confirm key."""
from __future__ import annotations

import json

import projects
from afterglow import library


def _saved_numeric(tmp_path, finish):
    project = projects.project_for("harmony-900")
    device = project["devices"][0]
    device["numeric"] = {"finish": finish}
    shelf = tmp_path / "library"
    library.learn(project, tmp_path, library=shelf)
    saved = [json.loads(path.read_text()) for path in (shelf / "devices").glob("*.json")]
    entry = next(item for item in saved if item.get("model") == device.get("model")
                 and item.get("manufacturer") == device.get("mfr"))
    return device, entry.get("numeric")


def test_a_project_devices_confirm_key_is_saved(tmp_path):
    device, numeric = _saved_numeric(tmp_path, None)
    command = device["commands"][0][0]
    _device, numeric = _saved_numeric(tmp_path / "b", command)
    assert numeric == {"finish": command}


def test_a_confirm_step_read_from_a_900_is_saved_as_its_command(tmp_path):
    device, _ = _saved_numeric(tmp_path, None)
    command = device["commands"][0][0]
    _device, numeric = _saved_numeric(
        tmp_path / "b", {"op": "SendCommand", "params": [["Command", command]]})
    assert numeric == {"finish": command}
