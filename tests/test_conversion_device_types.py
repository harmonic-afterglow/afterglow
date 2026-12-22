"""A device without a type - from a remote whose files hold none (the 688 family) - moved
to a remote that acts on the type (the 900, the 1100: capability "device_types"). It
crashed the build and the space measure with a KeyError, nothing in the conversion said
so, and the device editor showed "A/V switch" and saved it without anyone choosing it.
Now the conversion asks for a type, the build says which device has none, and the editor
shows none chosen and keeps none until one is picked."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import pytest

import projects
from afterglow import backends, migrate, remotes
from afterglow.problems import Problem

ROOT = Path(__file__).resolve().parents[1]


def _typeless(remote="harmony-800"):
    project = projects.project_for(remote)
    for device in project["devices"]:
        device.pop("type", None)
    return project


@pytest.mark.parametrize("target", ["harmony-900", "harmony-1100"])
def test_the_conversion_asks_for_a_type(target):
    project = _typeless()
    labels = [d["label"] for d in project["devices"]]
    _out, report = migrate.migrate(project, target)
    rows = [row for row in report if row["change"] == "todo"]
    assert len(rows) == 1 and rows[0]["subject"] == "Devices"
    assert all(label in rows[0]["detail"] for label in labels)
    assert "Pick one in each device's editor before building." in rows[0]["detail"]
    assert rows[0]["detail"].isascii()
    assert all(not d.get("type") for d in _out["devices"])       # nothing invented


@pytest.mark.parametrize("target", ["harmony-one", "harmony-650", "harmony-555"])
def test_a_remote_where_a_type_is_only_an_icon_does_not_ask(target):
    _out, report = migrate.migrate(_typeless(), target)
    assert not [row for row in report if row["change"] == "todo"]


@pytest.mark.parametrize("target", ["harmony-900", "harmony-1100"])
def test_build_and_measure_name_the_device_with_no_type(target, tmp_path):
    from afterglow.build_service import ConfigBuildService
    project, _report = migrate.migrate(_typeless(), target)
    first = project["devices"][0]["label"]
    want = f"'{first}' has no device type"
    with pytest.raises(Problem, match=want):
        backends.limits(remotes.for_project(project), project)
    project["settings"]["out_file"] = str(tmp_path / "out.ezhex")
    with pytest.raises(Problem, match=want), contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
    for device in project["devices"]:
        device["type"] = "Television"
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
    assert (tmp_path / "out.ezhex").exists()


def test_the_space_bar_says_why_it_is_not_measured(qapp_or_skip):
    from afterglow.gui import space_meter
    project, _report = migrate.migrate(_typeless(), "harmony-900")
    said = []
    job = space_meter._Measure(1, project, ROOT)
    job.done.connect(lambda _g, report, problem, _rows: said.append((report, problem)))
    job.work()
    assert said and said[0][0] is None
    assert "has no device type" in said[0][1]


def test_sound_and_picture_pages_are_said_not_to_be_shown():
    project = projects.project_for("harmony-555")
    tv = project["devices"][0]
    tv["layout_buttons"] = {"sound": [["Mute", "Mute"]]}
    _out, report = migrate.migrate(project, "harmony-900")
    rows = [row for row in report if row["subject"] == "Sound and Picture pages"]
    assert len(rows) == 1 and rows[0]["change"] == "hidden"
    assert tv["label"] in rows[0]["detail"] and "Their commands stay." in rows[0]["detail"]
    assert _out["devices"][0]["layout_buttons"] == tv["layout_buttons"]     # kept


def test_favourites_that_change_form_are_said():
    project = projects.project_for("harmony-650")
    assert any(a.get("image_buttons") or a.get("channels") for a in project["activities"])
    _out, report = migrate.migrate(project, "harmony-900")
    rows = [row for row in report if row["subject"] == "Favourites"]
    assert len(rows) == 1 and rows[0]["change"] == "substituted"
    assert "pages of buttons, each with a logo" in rows[0]["detail"]
    assert "a list of names" in rows[0]["detail"]
    _out, report = migrate.migrate(projects.project_for("harmony-one"), "harmony-900")
    assert not [row for row in report if row["subject"] == "Favourites"]   # the same form


def test_the_review_has_words_for_the_new_rows(qapp_or_skip):
    from afterglow.gui.remote_bar import MigrationDialog
    project = _typeless()
    _out, report = migrate.migrate(project, "harmony-900")
    dialog = MigrationDialog(remotes.get("harmony-800"), remotes.get("harmony-900"), report)
    texts = []
    root = dialog.tree.invisibleRootItem()
    for i in range(root.childCount()):
        group = root.child(i)
        texts += [group.child(k).text(0) for k in range(group.childCount())]
    assert "To do" in texts


EDITORS = ["harmony-900", "harmony-1100", "harmony-one", "harmony-650", "harmony-555",
           "harmony-800"]


@pytest.mark.parametrize("remote", EDITORS)
def test_the_editor_shows_none_chosen_and_saves_none(remote, qapp_or_skip, monkeypatch):
    from afterglow.gui.device_identity import NOT_CHOSEN
    from afterglow.gui.device_editor import DeviceEditor
    from afterglow.qt.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    project = _typeless(remote)
    device = project["devices"][0]
    editor = DeviceEditor([], existing=device, project=project)
    page = editor.page_identity
    if page._types:
        assert page.type_combo.currentIndex() == -1
        assert page.type_combo.lineEdit().placeholderText() == NOT_CHOSEN
        assert page.chosen_type() is None
    editor.accept()
    assert not (editor.result_spec or {}).get("type")


def test_a_type_picked_in_the_editor_is_saved(qapp_or_skip, monkeypatch):
    from afterglow.gui.device_editor import DeviceEditor
    project = _typeless("harmony-900")
    editor = DeviceEditor([], existing=project["devices"][0], project=project)
    combo = editor.page_identity.type_combo
    combo.setCurrentIndex(combo.findData("Television"))
    editor.accept()
    assert editor.result_spec["type"] == "Television"


def test_a_device_with_a_type_still_shows_it(qapp_or_skip):
    from afterglow.gui.device_editor import DeviceEditor
    project = projects.project_for("harmony-900")
    device = project["devices"][0]
    editor = DeviceEditor([], existing=device, project=project)
    assert editor.page_identity.chosen_type() == device["type"]
