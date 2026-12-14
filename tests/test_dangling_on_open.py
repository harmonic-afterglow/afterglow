"""Opening a project that names a command, input or device it no longer has drops
nothing: it says so once, without waiting for an answer, and leaves the project as it
was. Save's warning and the build are where anything is left out (decided 2026-12-11)."""
from __future__ import annotations

import copy
import json

import projects
from afterglow import project_references as refs


def _with_a_missing_command():
    project = projects.project_for("harmony-650")
    tv = project["devices"][0]
    gone = "Guide"
    tv["commands"] = [row for row in tv["commands"] if row[0] != gone]
    tv["signals"].pop(gone, None)
    watch = project["activities"][0]
    watch.setdefault("image_buttons", []).append([gone, "command", [tv["id"], gone], None])
    return project, tv, watch


def test_what_is_missing_is_said_by_whose_it_is_and_where():
    project, tv, watch = _with_a_missing_command()
    said = refs.dangling_said(project)
    assert said is not None and said.isascii()
    # the household's own Guide button, and the favourite added here
    assert "2 place(s) use a command its device no longer has" in said
    assert f"{tv['label']}: command 'Guide' - activity {watch['label']!r}, button 'Guide'" \
        in said
    assert f"{tv['label']}: command 'Guide' - activity {watch['label']!r}, favourite " \
        "'Guide'" in said
    assert "Nothing was changed." in said


def test_a_project_with_nothing_missing_says_nothing():
    assert refs.dangling_said(projects.project_for("harmony-650")) is None


def test_a_device_that_is_gone_is_named_by_its_id():
    project, _tv, watch = _with_a_missing_command()
    watch["image_buttons"].append(["Ghost", "command", ["999", "Play"], None])
    said = refs.dangling_said(project)
    assert "a device that is gone (id 999), its command 'Play'" in said


def test_opening_says_it_once_and_changes_nothing(qapp_or_skip, tmp_path, monkeypatch):
    from afterglow.gui import app
    from afterglow.qt.QtCore import QSettings
    QSettings("Afterglow", "Afterglow").remove(app.LAST_PROJECT_KEY)
    window = app.MainWindow()
    try:
        for dangling in (True, False):
            if dangling:
                project, _tv, _watch = _with_a_missing_command()
            else:
                project = projects.project_for("harmony-650")
            path = tmp_path / f"p-{dangling}.json"
            path.write_text(json.dumps(project))
            before = copy.deepcopy(json.loads(path.read_text()))
            window._load_project_file(path)
            box = window._dangling_box
            if dangling:
                assert box is not None and not box.isModal() and box.isVisible()
                assert "Guide" in box.text()
                box.close()
            else:
                assert box is None
            assert json.loads(path.read_text()) == before, "opening wrote nothing"
            assert refs.dangling(window.project) if dangling else not refs.dangling(
                window.project)
    finally:
        QSettings("Afterglow", "Afterglow").remove(app.LAST_PROJECT_KEY)
