"""While Afterglow talks to the remote, the window stays open and the project stays in it:
closing tore the worker thread down part-way through a write, and a remote stopped
part-way through one shows an error until it is written again."""
from __future__ import annotations

import pytest


class _Running:
    """A worker as the window sees one: under way, doing ``operation``."""

    def __init__(self, operation):
        self.operation = operation

    def isRunning(self):
        return True


@pytest.fixture
def window(qapp_or_skip, monkeypatch):
    # as with libconcord installed: without it the remote buttons stay off whatever the
    # remote is doing (test_flash_without_libconcord.py), and CI's machines have none
    from afterglow import concord
    monkeypatch.setattr(concord, "available", lambda: True)
    from afterglow.qt.QtWidgets import QMessageBox
    said = []
    monkeypatch.setattr(QMessageBox, "information",
                        lambda _parent, title, text, *a, **k: said.append(text))
    from afterglow.gui.app import MainWindow
    win = MainWindow()
    win.said = said
    yield win
    win.update_tab._worker = None
    win._dirty = False
    win.close()


@pytest.mark.parametrize("operation, says", [("write", "writing"), ("read", "reading")])
def test_the_window_stays_while_the_remote_is_busy(window, operation, says):
    from afterglow.qt.QtGui import QCloseEvent
    window.update_tab._worker = _Running(operation)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted()
    assert says in window.said[-1]
    # nor is the project replaced under it
    project = dict(window.project)
    window.new_project()
    window.change_remote("harmony-one")
    assert window.project == project
    window.update_tab._worker = None
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()


# The blind spot: the window asked only the Flash tab's worker, so the build before a
# write, an Export, and whatever a dialog was doing (Learn, Flash a Configuration File)
# counted as nothing. One lock now holds the remote for all of them (gui/busy.py).

@pytest.fixture
def free():
    from afterglow.gui import busy
    yield busy
    holder = busy.holder()
    if holder is not None:
        busy.give(holder)


@pytest.mark.parametrize("operation", ["build", "learn", "flash", "driver"])
def test_the_window_stays_whatever_holds_the_remote(window, free, operation):
    from afterglow.qt.QtGui import QCloseEvent
    owner = object()
    free.take(operation, owner)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted()
    project = dict(window.project)
    window.new_project()
    assert window.project == project
    free.give(owner)
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()


def test_export_during_a_write_is_refused_and_leaves_the_buttons_alone(
        window, free, monkeypatch):
    from afterglow.gui import busy
    tab = window.update_tab
    said = []
    monkeypatch.setattr(busy, "say_busy", lambda _parent, exc: said.append(str(exc)))
    monkeypatch.setattr(tab, "_ready_to_build", lambda: True)
    free.take("write", object())
    tab._busy(True)
    tab.export_to(tab.out_path())
    assert said == ["the remote is busy: writing a configuration"]
    assert not tab.flash_btn.isEnabled()          # Export no longer turns them back on
    assert tab._run("identify") is None           # nor does a second session start


def test_a_dialog_s_remote_operation_is_refused_while_the_remote_is_held(free):
    from afterglow.gui import remote_ops
    free.take("write", object())
    ok, message, result = remote_ops.run_with_progress(None, "learn", "Learning", "x")
    assert not ok and result is None
    assert message.startswith("the remote is busy: writing a configuration")


def test_the_remote_is_free_once_the_worker_has_stopped(window, free, monkeypatch):
    from afterglow.gui import remote_ops
    from afterglow.qt.QtCore import QEventLoop
    monkeypatch.setattr(remote_ops.RemoteWorker, "_identify",
                        lambda worker: worker.done.emit(True, "fine"))
    tab = window.update_tab
    worker = tab._run("identify")
    assert free.current() == "identify"
    loop = QEventLoop()
    worker.finished.connect(loop.quit)
    worker.start()
    loop.exec()
    assert free.current() is None and tab.flash_btn.isEnabled()


def test_cancel_keeps_the_progress_window_until_the_worker_stops(qapp_or_skip, free,
                                                                 monkeypatch):
    """A progress dialog hides itself on Cancel; it unlocked the window while the
    worker ran on, and the remote could be reached from somewhere else."""
    import threading

    from afterglow.gui import remote_ops
    from afterglow.qt.QtCore import QTimer
    from afterglow.qt.QtWidgets import QApplication, QProgressDialog
    release = threading.Event()

    def slow(worker):
        release.wait(5)
        worker.done.emit(False, "Cancelled.")
    monkeypatch.setattr(remote_ops.RemoteWorker, "_learn", slow)
    seen = {}

    def press_cancel():
        dialog = next(w for w in QApplication.topLevelWidgets()
                      if isinstance(w, QProgressDialog) and w.isVisible())
        dialog.canceled.emit()                     # as its Cancel button does
        QTimer.singleShot(100, lambda: look(dialog))

    def look(dialog):
        seen["visible"], seen["held"] = dialog.isVisible(), free.current()
        release.set()
    QTimer.singleShot(100, press_cancel)
    ok, _message, _result = remote_ops.run_with_progress(None, "learn", "Learning", "x")
    assert seen == {"visible": True, "held": "learn"}
    assert not ok and free.current() is None
