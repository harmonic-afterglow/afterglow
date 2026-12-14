"""Each build leaves one line in the log file: the remote and skin it is for, its sizes,
its checksum and its file's name - so a report says which build the remote is running."""
from __future__ import annotations

import contextlib
import io

import pytest

import projects
from conftest import ROOT


@pytest.mark.parametrize("remote, skin", [("harmony-900", 61), ("harmony-650", 75),
                                          ("harmony-555", 48)])
def test_a_build_says_what_it_built(tmp_path, caplog, remote, skin):
    from afterglow import ezhex
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for(remote, skin)
    out = tmp_path / "living room.ezhex"
    project["settings"]["out_file"] = str(out)
    caplog.set_level("INFO", logger="afterglow.build")
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
    [line] = [r.getMessage() for r in caplog.records if r.name == "afterglow.build"]
    raw = out.read_bytes()
    contents = ezhex.read(raw)
    assert f"(skin {skin})" in line
    assert f"{len(raw)} bytes, payload {len(contents.payload)}" in line
    assert f"checksum 0x{contents.declared:08X}" in line
    assert line.endswith(" - living room.ezhex")
    assert str(tmp_path) not in line
