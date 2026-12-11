"""A 900 favourite that dials its digits on a device other than the activity's control
device comes back dialling there, not re-dialled on the control device; a channel in an
activity with no control device is refused by name, not with KeyError None (#35)."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import pytest

import projects
from afterglow import importer

ROOT = Path(__file__).resolve().parents[1]


def _build(project, tmp_path):
    from afterglow.build_service import ConfigBuildService
    out = tmp_path / "fav.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        return importer.import_file(out).project


def test_a_favourite_dialled_on_another_device_keeps_that_device(tmp_path):
    project = projects.project_for("harmony-900")
    music = next(a for a in project["activities"] if a["label"] == "Listen to Music")
    # the receiver is in control; the favourite dials 101 on the television
    # labelled with its number, as Logitech writes a favourite dialled on a set-top box
    music["image_buttons"] = [["101", "macro", [["command", "tv", digit] for digit in "101"],
                               None]]
    back = _build(project, tmp_path)
    ids = {device["label"]: device["id"] for device in back["devices"]}
    [music] = [a for a in back["activities"] if a["label"] == "Listen to Music"]
    assert music["control"] == ids["AV Receiver"]
    [favourite] = music["image_buttons"]
    assert favourite[1] == "macro"
    assert {step[1] for step in favourite[2]} == {ids["Living Room TV"]}
    # and it builds again as it came
    again = _build(back, tmp_path)
    [music] = [a for a in again["activities"] if a["label"] == "Listen to Music"]
    assert music["image_buttons"][0][1] == "macro"


def test_a_channel_with_no_control_device_is_refused_by_name(tmp_path):
    project = projects.project_for("harmony-900")
    watch = next(a for a in project["activities"] if a["label"] == "Watch TV")
    watch["control"] = None
    watch["image_buttons"] = [["BBC One", "channel", 101, None]]
    with pytest.raises(ValueError, match="no control device"):
        _build(project, tmp_path)
