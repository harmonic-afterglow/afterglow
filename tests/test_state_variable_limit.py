"""A state variable is written by `0x80 | index`, so only 0-127 can be written: a project
whose devices need more is refused by name, where it would have written the wrong one
(variable 130 as 2, one of the firmware's own)."""
from __future__ import annotations

import contextlib
import io

import pytest

from afterglow import ir_signal

import projects


def _devices(count: int) -> list[dict]:
    out = []
    for k in range(count):
        names = ["PowerOn", "PowerOff", "InputA", "InputB"]
        out.append({"schema": "afterglow-project-device/1", "id": f"d{k}",
                    "label": f"Dev {k}", "type": "Television",
                    "signals": {n: ir_signal.protocol_signal("nec1", {"address": k % 256,
                                                                      "command": i})
                                for i, n in enumerate(names)},
                    "commands": [[n, n, "", "", None] for n in names],
                    "power_on_cmd": "PowerOn", "power_off_cmd": "PowerOff",
                    "inputs": [["A", "InputA"], ["B", "InputB"]]})
    return out


# 52 on the 650: from 58 devices its delay variables pass 256 first, refused already
@pytest.mark.parametrize("remote, count", [("harmony-555", 70), ("harmony-one", 70),
                                           ("harmony-650", 52), ("harmony-800", 70)])
def test_more_devices_than_writable_state_variables_is_refused(remote, count,
                                                               build_remote):
    # the wording is limits.py's since the count limits became data (2026-12-14)
    with pytest.raises(ValueError, match=r"state variables \(each device has two: its "
                       r"power and its input\); this remote holds at most 128\. Use fewer "
                       r"devices"):
        build_remote(remote, _devices(count))


@pytest.fixture
def build_remote(tmp_path):
    from pathlib import Path

    from afterglow.build_service import ConfigBuildService

    def _build(remote, devices):
        project = projects.project_for(remote, None)
        project["devices"], project["activities"] = devices, []
        project["power_off_all"] = [d["id"] for d in devices]
        project["settings"]["out_file"] = str(tmp_path / f"{remote}.ezhex")
        with contextlib.redirect_stdout(io.StringIO()):
            ConfigBuildService(Path(__file__).resolve().parents[1], lambda _m: None
                               ).build(project)
    return _build
