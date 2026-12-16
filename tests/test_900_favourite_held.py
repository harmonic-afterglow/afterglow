"""A 900/1100 favourite that sends one command held for a time - an app on a streaming box
that needs a long press - must come back held. It was read as a plain one-command
favourite (built as one Hold), and the Press's Duration went."""
from __future__ import annotations

import contextlib
import io

import projects
from conftest import ROOT


def _round_trip(tmp_path, step):
    from afterglow import ezhex, importer
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for("harmony-900")
    device = project["devices"][0]
    command = device["commands"][0][0]
    project["activities"][0]["image_buttons"] = [
        ["Long", "macro", [["command", device["id"], command, *step]], None]]
    out = tmp_path / "built.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        ezhex.unpack(str(out), str(tmp_path / "tree"))
        result = importer.import_result(str(tmp_path / "tree"))
    back = result.project["activities"][0]["image_buttons"]
    return command, next(entry for entry in back if entry[0] == "Long")


def test_a_favourite_holding_one_command_for_a_time_comes_back_held(tmp_path):
    command, entry = _round_trip(tmp_path, ["Press", 2000])
    assert entry[1] == "macro"
    (step,) = entry[2]
    assert step[2:] == [command, "Press", 2000]


def test_a_favourite_held_as_a_command_favourite_is_built_stays_a_command(tmp_path):
    """A "command" favourite is built as one Hold, so a one-step Hold is that kind."""
    command, entry = _round_trip(tmp_path, ["Hold"])
    assert entry[1] == "command"
    assert entry[2][1] == command


def test_a_favourite_holding_one_command_with_hold_and_a_time_comes_back_held(tmp_path):
    command, entry = _round_trip(tmp_path, ["Hold", 1500])
    assert entry[1] == "macro"
    (step,) = entry[2]
    assert step[2:] == [command, "Hold", 1500]


def test_a_favourite_pressing_one_command_stays_a_command(tmp_path):
    command, entry = _round_trip(tmp_path, [])
    assert entry[1] == "command"
    assert entry[2][1] == command
