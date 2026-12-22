"""A Harmony 900 favourite channel is written as Logitech writes it - Station, Number,
Slot and Image alone - so the remote dials it through the tuning device's <Numeric>
(HAO.lua expandChannel), wherever that sends what the digit keys would. Each step list it
replaces cost the 900's screen program about 40 nodes of its fixed heap."""

from __future__ import annotations

import contextlib
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

import projects
from afterglow import ezhex

ROOT = Path(__file__).resolve().parents[1]


def _built(project, path) -> ET.Element:
    from afterglow.build_service import ConfigBuildService
    project["settings"]["out_file"] = str(path)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
    payload = ezhex.read(path.read_bytes()).payload
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        return ET.fromstring(archive.read("userconfig/UserConfiguration.xml"))


def _page(root, label, group="Misc") -> list[str]:
    device = next(d for d in root.findall("Device")
                  if d.findtext("Presentation/Label") == label)
    return [re.sub(r"^\d+_|_Hold$", "", b.findtext("ActionId"))
            for b in device.findall(f"Presentation/ControlGroup[@name='{group}']/Button")]


def _numeric_tv(project, **numeric):
    tv = project["devices"][0]                   # it has its digit keys, 0-9
    tv["numeric"] = numeric or True
    return tv


def _channels(root, label="Watch TV"):
    activity = next(a for a in root.findall("Activity")
                    if a.findtext("Presentation/Label") == label)
    return activity.findall(".//ChannelList/Channel")


def test_a_favourite_the_number_block_dials_alike_is_written_as_logitech_does(tmp_path):
    project = projects.project_for("harmony-900")
    _numeric_tv(project)
    channels = _channels(_built(project, tmp_path / "a.ezhex"))
    assert channels and all([child.tag for child in channel] == ["Station", "Number", "Slot"]
                            for channel in channels)


def test_a_confirm_key_the_number_block_also_sends_is_dialled_through_it(tmp_path):
    project = projects.project_for("harmony-900")
    _numeric_tv(project, finish="Guide")
    project["activities"][0]["channel_confirm"] = "Guide"
    channels = _channels(_built(project, tmp_path / "a.ezhex"))
    assert all(channel.find("Actions") is None for channel in channels)


def test_where_the_number_block_would_send_otherwise_the_steps_stay(tmp_path):
    for numeric, confirm in (({}, "Guide"),            # a confirm the block does not send
                             ({"fixed": 4}, None),     # zeros the steps do not send
                             ({"finish": "Guide"}, None)):
        project = projects.project_for("harmony-900")
        _numeric_tv(project, **numeric)
        project["activities"][0]["channel_confirm"] = confirm
        channels = _channels(_built(project, tmp_path / "a.ezhex"))
        assert all(channel.findtext("Option") == "SendAsCharacters"
                   and channel.find("Actions") is not None for channel in channels)
    project = projects.project_for("harmony-900")                # no number block at all
    channels = _channels(_built(project, tmp_path / "b.ezhex"))
    assert all(channel.find("Actions") is not None for channel in channels)


def test_a_rebuild_of_an_import_writes_the_same_configuration(tmp_path):
    from afterglow import importer
    project = projects.project_for("harmony-900")
    _numeric_tv(project)
    first = _built(project, tmp_path / "a.ezhex")
    with contextlib.redirect_stdout(io.StringIO()):
        read = importer.import_file(tmp_path / "a.ezhex").project
    read["settings"] = dict(project["settings"])
    again = _built(read, tmp_path / "b.ezhex")
    for label in ("Living Room TV", "AV Receiver", "Blu-ray Player"):
        assert _page(again, label) == _page(first, label)
        assert _page(again, label, "HardButtons") == _page(first, label, "HardButtons")
    assert ([ET.tostring(c) for c in _channels(again)]
            == [ET.tostring(c) for c in _channels(first)])


def test_an_older_build_s_favourite_steps_are_still_read_as_channels(tmp_path):
    from afterglow import importer
    project = projects.project_for("harmony-900")
    _numeric_tv(project, fixed=4)                  # steps kept: the block pads with zeros
    _built(project, tmp_path / "a.ezhex")
    with contextlib.redirect_stdout(io.StringIO()):
        read = importer.import_file(tmp_path / "a.ezhex").project
    watch = next(a for a in read["activities"] if a["label"] == "Watch TV")
    assert [b[1:3] for b in watch["image_buttons"]] == [["channel", "101"], ["channel", "231"]]
    assert not watch.get("channels_via_numeric")


@pytest.mark.parametrize("remote", ["harmony-900", "harmony-1100"])
def test_two_labels_for_one_channel_survive_editor_build_and_import(remote, qapp_or_skip, tmp_path):
    from afterglow import importer
    from test_favourites_sheet import _sheet

    project = projects.project_for(remote)
    buttons = [["BBC One", "channel", "101", None], ["BBC One HD", "channel", 101, None]]
    page = _sheet(remote, buttons, qapp_or_skip)
    project["activities"][0]["image_buttons"] = page.get_buttons()
    out = tmp_path / "aliases.ezhex"
    _built(project, out)
    again = importer.import_file(out).project
    assert [b[:3] for b in again["activities"][0]["image_buttons"]] == [
        ["BBC One", "channel", "101"], ["BBC One HD", "channel", "101"]]


def test_the_same_station_can_appear_on_two_pages(tmp_path):
    from afterglow import importer

    project = projects.project_for("harmony-900")
    buttons = [["News", "channel", "101", None],
               ["Sport", "channel", "102", None],
               ["News", "channel", 101, None]]
    project["activities"][0]["image_buttons"] = buttons
    out = tmp_path / "repeated.ezhex"
    _built(project, out)
    again = importer.import_file(out).project
    assert [b[:3] for b in again["activities"][0]["image_buttons"]] == [
        ["News", "channel", "101"], ["Sport", "channel", "102"], ["News", "channel", "101"]]
