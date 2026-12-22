"""A read-only remote's configuration opens as a project and is edited, but nothing offers
to build or write one: Flash to Remote asked to "Back up and write" it first, and refused
only once the build began."""
from __future__ import annotations

import pytest

from afterglow import remotes
from afterglow.remotes import RemoteProfile


@pytest.fixture
def window(qapp_or_skip, monkeypatch):
    """A window whose project is for a remote only read, and what message boxes say."""
    from afterglow.gui import tabs
    from afterglow.gui.app import MainWindow
    from afterglow.qt.QtWidgets import QFileDialog, QMessageBox
    said = []
    monkeypatch.setattr(QMessageBox, "information",
                        lambda _parent, title, text, *a, **k: said.append((title, text)))
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *a, **k: pytest.fail("asked where to save a build"))
    window = MainWindow()
    said.clear()
    monkeypatch.setattr(tabs, "project_remote",
                        lambda _project: RemoteProfile(id="x", model="Only Read"))
    window.said = said
    yield window
    window.close()


def test_flash_and_export_say_the_remote_is_only_read(window, monkeypatch):
    tab = window.update_tab
    monkeypatch.setattr(tab, "_confirm_experimental",
                        lambda _profile: pytest.fail("offered to write"))
    monkeypatch.setattr(tab, "_build", lambda *a, **k: pytest.fail("built"))
    tab.flash()
    window.export_ezhex()
    assert len(window.said) == 2
    for _title, text in window.said:
        assert text.startswith("Afterglow cannot build for the ")
        assert "it can only read its configurations" in text


def test_the_bar_over_a_project_says_what_read_only_means(qapp_or_skip):
    from afterglow.gui.remote_bar import RemoteBar, STATUS_MEANING
    bar = RemoteBar()
    bar.set_profile(RemoteProfile(id="x", model="Only Read"))
    assert bar.note.text() == STATUS_MEANING[remotes.READ_ONLY]
    assert "Experimental" not in bar.note.text()
