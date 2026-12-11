"""Two devices with one label keep their own states through a One or 800 build and
import (#16): their variables were named alike, and inputs set by hand - matched to a
device by that name alone - went to the other one."""
from __future__ import annotations

import contextlib
import copy
import io
from pathlib import Path

import pytest

import projects
from afterglow import importer

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("remote", ["harmony-one", "harmony-800"])
def test_two_devices_with_one_label_keep_their_own_inputs(remote, tmp_path):
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for(remote)
    tv = project["devices"][0]
    twin = copy.deepcopy(tv)
    twin["id"] = "tv2"
    tv["inputs"] = [["One"], ["Two"]]
    twin["inputs"] = [["AV"], ["PC"], ["Game"]]
    project["devices"].append(twin)
    for activity in project["activities"]:
        activity["enter"] = [step for step in activity.get("enter") or []
                             if step[1] != "tv"] + (
            [["input", "tv", "Two"]] if "tv" in activity.get("power_on_devices", []) else [])
    project["activities"].append({
        "id": "two", "label": "Second TV", "type": "VirtualTelevisionN",
        "control": "tv2", "display": "tv2", "power_on_devices": ["tv2"],
        "enter": [["input", "tv2", "Game"]]})
    out = tmp_path / "twins.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        back = importer.import_file(out).project
    first, second = [device for device in back["devices"]
                     if device["label"].startswith(tv["label"])]
    assert len(first["inputs"]) == 2 and len(second["inputs"]) == 3
    [watch] = [a for a in back["activities"] if a["label"] == "Watch TV"]
    assert [step[1] for step in watch["enter"] if step[0] == "input"
            and step[1] in (first["id"], second["id"])] == [first["id"]]
    [other] = [a for a in back["activities"] if a["label"] == "Second TV"]
    # its third input, by whatever name the import gives it
    assert ["input", second["id"], second["inputs"][2][0]] in other["enter"]
