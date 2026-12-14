"""A progress dialog closed by our code once its work is done must stay closed.

QProgressDialog.closeEvent emits `canceled`. Where Cancel's handler shows the dialog
again until the worker has stopped, the final close() after a success brought it back,
without a button, saying "Cancelling..." over the success message - on every platform;
the window then had to be killed. The tests that ran these returned before the event
loop ran again, so they never saw the dialog come back."""
from __future__ import annotations

import pytest


def _visible_progress_dialogs():
    from afterglow.qt.QtWidgets import QApplication, QProgressDialog
    return [w for w in QApplication.topLevelWidgets()
            if isinstance(w, QProgressDialog) and w.isVisible()]


def _deleted(widget) -> bool:
    from afterglow.qt import API
    if API == "PyQt5":
        from PyQt5 import sip
    else:
        from PyQt6 import sip
    return sip.isdeleted(widget)


def _settle(ms: int = 200):
    from afterglow.qt.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


@pytest.fixture(autouse=True)
def no_dialog_left():
    """Each test sees only its own dialogs: one a failing test left up is closed."""
    yield
    for dialog in _visible_progress_dialogs():
        dialog.canceled.disconnect()
        dialog.hide()
        dialog.deleteLater()


@pytest.fixture
def free():
    from afterglow.gui import busy
    yield busy
    holder = busy.holder()
    if holder is not None:
        busy.give(holder)


@pytest.mark.parametrize("operation, method", [("learn", "_learn"), ("identify", "_identify")])
def test_a_remote_operation_that_succeeds_leaves_no_progress_dialog(
        qapp_or_skip, free, monkeypatch, operation, method):
    from afterglow.gui import remote_ops
    monkeypatch.setattr("afterglow.gui.usb_driver.offer_before_operation",
                        lambda _parent: None)
    monkeypatch.setattr(remote_ops.RemoteWorker, method,
                        lambda worker, *a, **k: worker.done.emit(True, "Done."))
    ok, message, _result = remote_ops.run_with_progress(None, operation, "Working", "x")
    assert ok and message == "Done."
    _settle()
    assert _visible_progress_dialogs() == [], "the closed dialog came back"


def test_a_list_worked_through_to_the_end_leaves_no_progress_dialog(qapp_or_skip,
                                                                      monkeypatch):
    import time

    from afterglow.gui import background

    def slow(item):
        time.sleep(0.05)
        return item * 2
    from afterglow.qt import QtWidgets
    # Whether the dialog came back here hung on which ran first, its deleteLater or the
    # show() Cancel's handler queued. So the dialog each() makes is one whose deleteLater
    # does nothing: kept alive, it shows if the handler ran. Made through a subclass
    # handed in where background.each finds the class - patching a Qt class's __init__
    # broke under an event filter on the application (two objects, a dead wrapper).

    class Kept(QtWidgets.QProgressDialog):
        made: list = []

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            Kept.made.append(self)

        def deleteLater(self):
            pass
    monkeypatch.setattr(QtWidgets, "QProgressDialog", Kept)
    # delay 0: the dialog is shown, as it is on any look-up that takes a moment
    assert background.each(None, [1, 2, 3], slow, lambda i, item: f"{item}",
                           delay_ms=0) == [2, 4, 6]
    _settle()
    assert len(Kept.made) == 1
    # a dialog Qt deleted all the same is not showing either
    assert not any(not _deleted(d) and d.isVisible() for d in Kept.made), \
        "the closed dialog came back"


def test_a_call_that_returns_leaves_no_progress_dialog(qapp_or_skip):
    import time

    from afterglow.gui import background
    assert background.call(None, "x", lambda: time.sleep(0.05) or 7, delay_ms=0) == 7
    _settle()
    assert _visible_progress_dialogs() == []
