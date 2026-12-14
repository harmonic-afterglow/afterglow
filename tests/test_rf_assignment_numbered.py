"""A device given a number on the way into a 900 file keeps its RF blaster.

The 900 numbers devices whose ids are not numbers - a Harmony One's are "harmony-one-0"
- and the activities and Off list followed; the RF blaster assignments, keyed by the old
id, were then pruned as naming a device the configuration did not have, and the device
emitted from the remote's front instead (first sweep #22)."""
from __future__ import annotations

import contextlib
import io

from conftest import ROOT
from afterglow import ir_signal

MAC = "00:11:22:33:44:55"


def test_a_numbered_device_keeps_its_rf_blaster(tmp_path, unpacked):
    from afterglow.build_service import ConfigBuildService
    tv = {"schema": "afterglow-project-device/1", "id": "harmony-one-0", "label": "TV",
          "type": "Television", "mfr": "", "model": "",
          "commands": [["PowerToggle", "PowerToggle", "", "", None]],
          "signals": {"PowerToggle": ir_signal.protocol_signal(
              "nec1", {"address": 4, "command": 8})},
          "power_cmd": "PowerToggle"}
    out = tmp_path / "out.ezhex"
    project = {"devices": [tv], "activities": [], "power_off_all": ["harmony-one-0"],
               "settings": {"remote": "harmony-900", "out_file": str(out),
                            "rf": {"receivers": [{"mac": MAC, "label": "1"}],
                                   "assign": {"harmony-one-0": "1"}}}}
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
    tree = unpacked(out)
    rf = (tree / "platformconfig" / "XmlUserRfSetting.xml").read_text()
    assert "40009001" in rf and MAC in rf
    # the caller's project is left as it was
    assert project["settings"]["rf"]["assign"] == {"harmony-one-0": "1"}
