"""The 900's and 1100's screen program reads an activity id with Number(): "act0" is NaN,
and a tap on such an activity locks every key; "0" reads as "none running" and never
starts. A build gives such an activity a positive number, as it numbers devices."""
from __future__ import annotations

import contextlib
import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

import projects
from afterglow import ezhex

ROOT = Path(__file__).resolve().parents[1]


def _built(project, path):
    from afterglow.build_service import ConfigBuildService
    project["settings"]["out_file"] = str(path)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
    payload = ezhex.read(path.read_bytes()).payload
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = archive.namelist()
        lists = (archive.read("userconfig/ActionLists.xml").decode()
                 if "userconfig/ActionLists.xml" in names else "")
        return ET.fromstring(archive.read("userconfig/UserConfiguration.xml")), lists


@pytest.mark.parametrize("remote", ["harmony-900", "harmony-1100"])
def test_an_activity_id_the_screen_cannot_number_is_given_one(remote, tmp_path):
    project = projects.project_for(remote)
    acts = project["activities"]
    acts[0]["id"], acts[1]["id"] = "act0", "0"
    if len(acts) > 2:
        acts[2]["id"] = "007"
    root, lists = _built(project, tmp_path / "a.ezhex")
    ids = [a.findtext("Id") for a in root.findall("Activity")]
    user = [i for i in ids if i != "-1"]
    assert len(user) == len(acts) and len(set(user)) == len(user)
    assert all(i.isdigit() and int(i) > 0 and i == str(int(i)) for i in user)
    assert "act0" not in lists and b"act0" not in ET.tostring(root)


def test_an_id_that_is_a_number_already_is_kept(tmp_path):
    project = projects.project_for("harmony-900")
    project["activities"][0]["id"] = "12345678"
    root, _ = _built(project, tmp_path / "a.ezhex")
    assert "12345678" in [a.findtext("Id") for a in root.findall("Activity")]


def test_two_activities_sharing_an_id_are_still_refused(tmp_path):
    project = projects.project_for("harmony-900")
    project["activities"][0]["id"] = project["activities"][1]["id"] = "act0"
    with pytest.raises(ValueError, match="share an id"):
        _built(project, tmp_path / "a.ezhex")
