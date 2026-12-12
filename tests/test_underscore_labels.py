"""A device's state variables are named from its label with spaces as `_`
(`My_TV_Power_2`), so a label that has `_` of its own read back with a space, no page
title matched it, and the device lost every command name, page and key. It comes back as
the same device with a space in its name does, and keeps its `_`."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import pytest

from afterglow import importer
from afterglow.build_service import ConfigBuildService

import projects


def _device_back(remote: str, label: str, tmp_path) -> dict:
    project = projects.project_for(remote, None)
    project["devices"][0]["label"] = label
    out = tmp_path / f"{remote}-{label}.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(Path(__file__).resolve().parents[1], lambda _m: None
                           ).build(project)
        return importer.import_file(out).project["devices"][0]


@pytest.mark.parametrize("remote", ["harmony-one", "harmony-650", "harmony-700",
                                    "harmony-555", "harmony-800"])
def test_a_label_with_an_underscore_comes_back_whole(remote, tmp_path):
    spaced = _device_back(remote, "Living TV", tmp_path)
    underscored = _device_back(remote, "Living_TV", tmp_path)
    assert underscored["label"] == "Living_TV"
    assert [row[0] for row in underscored["commands"]] == \
        [row[0] for row in spaced["commands"]]
    assert sorted(underscored["signals"]) == sorted(spaced["signals"])
