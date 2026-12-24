"""A device moved from another remote brings its own protocols, and the 1000 sends them."""
import copy
import json

from afterglow import ir_protocol
from afterglow.backends.harmony_1000 import devices


def _project(carried: bool) -> dict:
    definition = copy.deepcopy(json.loads(
        (ir_protocol.LIBRARY / "nec1.json").read_text(encoding="utf-8")))
    definition["id"] = "structural-0123456789ab"
    signal = {"schema": "afterglow-ir-signal/1", "kind": "protocol",
              "protocol": definition["id"], "parameters": {"address": 4, "command": 8},
              "name": "Light1"}
    device = {"id": "1", "label": "Light", "commands": [["Light1", None, None, None, None]],
              "signals": {"Light1": signal}, "power_cmd": "Light1"}
    if carried:
        device["portable_protocol_definitions"] = {definition["id"]: definition}
    return {"devices": [device], "activities": []}


def test_a_protocol_the_device_carries_is_sent_as_the_installed_one_is():
    lowered, skipped = devices.lower(_project(True))
    assert not skipped and list(lowered[0].commands) == ["Light1"]
    same = _project(False)
    same["devices"][0]["signals"]["Light1"]["protocol"] = "nec1"
    installed, _ = devices.lower(same)
    assert lowered[0].sequences == installed[0].sequences
    assert lowered[0].power["on"]


def test_a_protocol_nobody_defines_is_still_left_out_by_name():
    lowered, skipped = devices.lower(_project(False))
    assert not lowered[0].commands and skipped[0].startswith("Light / Light1: ")
