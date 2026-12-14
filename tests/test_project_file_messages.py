"""Opening, sharing and saving a project say what went wrong in the person's words
(docs/error-messages.md): a file that is not a project, a shareable project that will
not open, a folder that refuses a save. These pin the key facts."""
from __future__ import annotations

import errno
import json

import pytest

from afterglow import problems, project_bundle


def test_a_json_file_that_is_not_a_project_points_to_import(tmp_path):
    from afterglow.gui.app import MainWindow
    path = tmp_path / "list.json"
    path.write_text(json.dumps([1, 2, 3]))
    with pytest.raises(problems.Problem) as raised:
        MainWindow._load_project_file(None, path)
    assert "is not an Afterglow project" in str(raised.value)
    assert "File > Import .ezhex" in str(raised.value)


def test_a_shareable_project_that_is_not_one_says_so(tmp_path):
    path = tmp_path / "x.afterglow"
    path.write_text("nope")
    with pytest.raises(project_bundle.BundleError) as raised:
        project_bundle.open_bundle(path, tmp_path / "out")
    said = problems.explain(raised.value, "open", path)
    assert said.full.startswith("'x.afterglow' is not a shareable project, or it is damaged")
    assert "zip" not in said.full and not said.fault


def test_a_save_refused_names_the_reason_without_the_temporary_file():
    exc = PermissionError(errno.EACCES, "Permission denied", "Living room.json.saving")
    why = problems.why_not_written(exc)
    said = problems.say("save.failed", folder="C:/Users/x/Documents", why=why)
    assert "not allowed to write in that folder" in said
    assert ".saving" not in said and "Errno" not in said
    assert "File > Save Project As" in said and "still open" in said
