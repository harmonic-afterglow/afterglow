"""A screen button whose only step sets a device's input was skipped on import - the
reader kept buttons that send something - so it vanished with no note."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import pytest

from afterglow import importer
from afterglow.build_service import ConfigBuildService

import projects


@pytest.mark.parametrize("remote", ["harmony-one", "harmony-650", "harmony-555"])
def test_a_button_that_only_sets_an_input_comes_back(remote, tmp_path):
    project = projects.project_for(remote, None)
    watch = project["activities"][0]
    watch["soft_buttons"] = [{"label": "HDMI 2", "macro": [["input", "tv", "HDMI 2"]]},
                             ["Guide", "tv", "Guide"]]
    out = tmp_path / "x.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(Path(__file__).resolve().parents[1], lambda _m: None
                           ).build(project)
        back = importer.import_file(out).project
    buttons = back["activities"][0]["soft_buttons"]
    labelled = {(b["label"] if isinstance(b, dict) else b[0]): b for b in buttons}
    assert "HDMI 2" in labelled, buttons
    macro = labelled["HDMI 2"]["macro"]
    # by its name, or on the One and 650/700 by its command's (the input names entry in
    # test_every_remote_round_trip's KNOWN)
    assert [step[0] for step in macro] == ["input"]
    assert macro[0][2] in ("HDMI 2", "InputHdmi2")
