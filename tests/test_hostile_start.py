"""The window opens whatever its surroundings: a Documents folder nothing can be written
to (Windows' Controlled folder access does this on a first start) used to raise out of
the window's constructor, before the dialog written to explain it could appear."""
from __future__ import annotations

import os
import sys

import pytest


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="needs a folder its owner cannot write")
def test_the_window_opens_with_an_unwritable_documents_folder(
        qapp_or_skip, tmp_path, monkeypatch):
    from afterglow import paths
    locked = tmp_path / "Documents"
    locked.mkdir()
    locked.chmod(0o500)
    monkeypatch.setenv("AFTERGLOW_HOME", str(locked / "Afterglow"))
    # app_dir is cached on first use, which a full run has long passed: without this the
    # window opened on the run's own folder and the test could not fail.
    paths.app_dir.cache_clear()
    try:
        assert paths.app_dir() == locked / "Afterglow"
        from afterglow.gui.app import MainWindow
        window = MainWindow()
        window._dirty = False
        window.close()
    finally:
        locked.chmod(0o700)
        monkeypatch.undo()
        paths.app_dir.cache_clear()


def test_the_window_opens_with_two_verified_remotes_and_none_chosen(qapp_or_skip, monkeypatch):
    """A library where two remotes are verified and none says it is the default has no
    answer for a first start: the window has to open first, then ask which remote."""
    import dataclasses

    from afterglow import remotes
    from afterglow.gui import default_remote
    real = remotes.load_all
    monkeypatch.setattr(remotes, "load_all", lambda library=remotes.LIBRARY: [
        dataclasses.replace(p, status=remotes.VERIFIED, default=False)
        if p.id == "harmony-1100" else dataclasses.replace(p, default=False)
        for p in real(library)])
    monkeypatch.setattr(default_remote, "default_remote_id", lambda *_a: None)
    with pytest.raises(remotes.UnknownRemote):
        remotes.default()
    from afterglow.gui.app import MainWindow
    window = MainWindow()
    assert window.project["settings"].get("remote") is None
    window._dirty = False
    window.close()


def test_every_note_from_the_start_is_kept(qapp_or_skip, monkeypatch, caplog):
    # the status bar says what the start did in one sentence, without folders, and the
    # log keeps every note with its folder
    import logging

    from afterglow import themes
    monkeypatch.setattr(themes, "seed_examples",
                        lambda: ["copied the example theme in A", "copied the example theme in B"])
    from afterglow.gui.app import MainWindow
    with caplog.at_level(logging.INFO, logger="afterglow"):
        window = MainWindow()
    assert window.status.currentMessage() == "Example themes copied"
    assert "theme in A" in caplog.text and "theme in B" in caplog.text
    window._dirty = False
    window.close()
