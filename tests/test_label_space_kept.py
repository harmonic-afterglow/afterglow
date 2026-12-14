"""A screen button whose two words do not fit one line comes back with its space on the
650, 700 and 5xx: the build keeps the space where it draws nothing, and the readers take a
space at a line's edge as a word ending there. Logitech's lines have none, so what they
read is as before."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import pytest

import projects

ROOT = Path(__file__).resolve().parents[1]
LABELS = ["Movie Night", "Game Time", "Kids Corner", "Late Show"]   # left, right, left, right


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-700", "harmony-555",
                                    "harmony-525"])
def test_two_word_buttons_come_back_whole(remote, tmp_path):
    from afterglow import importer
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for(remote, None)
    watch = next(a for a in project["activities"] if a["label"] == "Watch TV")
    watch["soft_buttons"] = [{"label": label, "macro": [["command", "tv", "Menu"]]}
                             for label in LABELS]
    out = tmp_path / "out.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        back = importer.import_file(out).project
    watch = next(a for a in back["activities"] if a["label"] == "Watch TV")
    shown = [b[0] if isinstance(b, list) else b["label"] for b in watch["soft_buttons"]]
    assert shown == LABELS


def test_logitech_lines_join_as_before():
    from afterglow.backends.harmony_555.importing import join_lines
    from afterglow.backends.harmony_650.importing import Image
    for join in (join_lines, lambda lines: Image.join(None, lines)):
        assert join(["Power", "Toggle"]) == "PowerToggle"
        assert join(["Movie", "Night"]) == "MovieNight"     # as Logitech draws a name
        assert join(["Watch a", "DVD"]) == "Watch a DVD"
        assert join(["Movie ", "Night"]) == "Movie Night"
        assert join(["Movie", " Night"]) == "Movie Night"
