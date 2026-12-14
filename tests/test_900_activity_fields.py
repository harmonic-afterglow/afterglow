"""Activity fields other remotes' imports leave the way they do build on the 900 (#36):
a type of None (One, 650 and 5xx files keep no type) and a favourite's confirm key
given as [device, command]."""
from __future__ import annotations

import contextlib
import io
import re
import zipfile
from pathlib import Path

import projects
from afterglow import ezhex

ROOT = Path(__file__).resolve().parents[1]


def _built_xml(project, tmp_path) -> str:
    from afterglow.build_service import ConfigBuildService
    out = tmp_path / "fields.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
    payload = ezhex.read(out.read_bytes()).payload
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        return archive.read("userconfig/UserConfiguration.xml").decode("utf-8", "replace")


def test_an_activity_of_type_none_builds_as_one_with_no_type(tmp_path):
    project = projects.project_for("harmony-900")
    project["activities"][0]["type"] = None
    xml = _built_xml(project, tmp_path)
    assert "<Type>VirtualTelevisionN</Type>" in xml


def test_a_confirm_key_on_another_device_is_sent_there(tmp_path):
    project = projects.project_for("harmony-900")
    watch = next(a for a in project["activities"] if a["label"] == "Watch TV")
    watch["image_buttons"] = [["BBC One", "channel", 101, None]]
    watch["channel_confirm"] = ["amp", "Mute"]
    xml = _built_xml(project, tmp_path)
    channel = xml[xml.index("<Station>BBC One</Station>"):]
    channel = channel[:channel.index("</Channel>")]
    actions = re.findall(r"<Action>(.*?)</Action>", channel)
    assert len(actions) == 4                                  # 1, 0, 1 and the confirm
    devices = [re.search(r'name="DeviceId">([^<]*)<', action)[1] for action in actions]
    assert len(set(devices[:3])) == 1 and devices[3] != devices[0]   # the receiver's key
    assert ">Mute<" in actions[3]
