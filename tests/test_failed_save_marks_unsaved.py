"""A save that fails after Change Remote or opening a shareable project leaves the window
marked unsaved, not "Saved" over a project that is only in the window (#32)."""
from __future__ import annotations

import pytest

import projects


@pytest.fixture
def win(qapp_or_skip, monkeypatch):
    from afterglow.gui.app import MainWindow
    from afterglow.qt.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    window = MainWindow()
    monkeypatch.setattr(window, "_write_project", lambda _path: False)   # the disk is full
    yield window
    window._mark_clean()            # closing an unsaved window asks; nothing to ask here
    window.close()


def test_a_bundle_whose_copy_cannot_be_saved_is_marked_unsaved(win, monkeypatch, tmp_path):
    from afterglow import project_bundle
    monkeypatch.setattr(project_bundle, "open_bundle",
                        lambda _path, _folder: projects.project_for("harmony-900"))
    win._mark_clean()
    win.open_bundle(str(tmp_path / "shared.afterglow"))
    assert win._dirty


def test_a_moved_project_that_cannot_be_saved_is_marked_unsaved(win, monkeypatch, tmp_path):
    from afterglow.gui import app
    from afterglow.qt.QtWidgets import QFileDialog
    win.project.clear()
    win.project.update(projects.project_for("harmony-900"))
    win._mark_clean()
    monkeypatch.setattr(app.MigrationDialog, "exec", lambda self: True)
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *a, **k: (str(tmp_path / "moved.json"), ""))
    monkeypatch.setattr("afterglow.gui.default_remote.offer_after_change",
                        lambda *a, **k: None)
    win.change_remote("harmony-one", 54)
    assert win.project["settings"]["remote"] == "harmony-one"
    assert win._dirty
