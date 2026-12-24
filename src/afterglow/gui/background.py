"""Slow work - a download, an index fetched over the network - off the interface thread.

A catalogue's first answer can take a minute on a slow or captive network; asked on
the interface thread, the window stopped repainting and the desktop offered to kill
it. `call` runs the work on a thread behind a progress dialog with Cancel, spinning a
nested event loop so the caller still reads as a straight line.
"""
from __future__ import annotations

from ..i18n import tr
from ..qt.QtCore import QEventLoop, QThread, Qt, QTimer, pyqtSignal
from .garbage import collect_on_gui_thread


# How long a thread running Python keeps it before one waiting is let in. Python's own
# 5 ms is paid by the window for every event that reaches Python code while a build
# runs on a worker (the space bar's measure, a breakdown): the application-wide label
# filter (ui_helpers) and every painted widget. Showing a window is thousands of events,
# so "What takes the space" for a 222-device 900 took seconds to appear here, and on
# Windows, whose waits round to its 15.6 ms timer, the window stopped answering for a
# minute. Under 1 ms, Windows' wait rounds down to none and the build hands over at once.
# Process-wide on purpose: any worker (a measure, a breakdown, a download) makes the
# window wait the same way. It costs a build on its own nothing measurable: the 222-device
# 900 built in 60.6, 62.3 and 59.7 s at 5 ms, and 62.1, 60.9 and 60.3 s at 0.5 ms.
SWITCH_INTERVAL = 0.0005


def keep_window_answering() -> None:
    """Let the interface thread have Python quickly while a worker builds. Call once."""
    import sys
    sys.setswitchinterval(SWITCH_INTERVAL)


class Cancelled(Exception):
    """The person stopped waiting. The work itself may still finish, unseen."""


class _Worker(QThread):
    finished_with = pyqtSignal(object, object)          # result, exception

    def __init__(self, work):
        super().__init__()
        self._work = work

    def run(self):
        try:
            result = self._work()
        except BaseException as exc:                    # handed back, raised there
            self.finished_with.emit(None, exc)
        else:
            self.finished_with.emit(result, None)


# A thread whose dialog was cancelled runs on to its end; it is kept here until then,
# since destroying a running QThread aborts the process.
_ABANDONED: set = set()


def call(parent, message: str, work, *, title: str = "", delay_ms: int = 400):
    """``work()`` on a thread; its result, or its exception raised here. Cancel raises
    `Cancelled`. A dialog appears only if the work takes longer than ``delay_ms``."""
    from ..qt.QtWidgets import QProgressDialog

    collect_on_gui_thread()             # a collection on the worker deletes widgets there
    dialog = QProgressDialog(message, tr("Cancel"), 0, 0, parent)
    dialog.setWindowTitle(title or tr("Please wait"))
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    dialog.setMinimumDuration(delay_ms)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)

    loop = QEventLoop()
    outcome = {}
    worker = _Worker(work)

    def done(result, error):
        outcome.update(result=result, error=error)
        loop.quit()

    worker.finished_with.connect(done)
    dialog.canceled.connect(loop.quit)
    worker.start()
    loop.exec()
    dialog.canceled.disconnect(loop.quit)  # close() emits it (QProgressDialog.closeEvent)
    dialog.close()
    dialog.deleteLater()
    if "error" not in outcome:                         # cancelled: let it finish unseen
        _ABANDONED.add(worker)
        worker.finished.connect(lambda: _ABANDONED.discard(worker))
        raise Cancelled("stopped waiting")
    worker.wait()
    if outcome["error"] is not None:
        raise outcome["error"]
    return outcome["result"]


class _Steps(QThread):
    step = pyqtSignal(int)                              # which item is being worked on
    finished_with = pyqtSignal(object)                  # the error that stopped it, or None

    def __init__(self, items, work):
        super().__init__()
        self._items, self._work = items, work
        self.results, self.stop = [], False

    def run(self):
        try:
            for index, item in enumerate(self._items):
                if self.stop:
                    break
                self.step.emit(index)
                self.results.append(self._work(item))
        except BaseException as exc:                    # handed back, raised there
            self.finished_with.emit(exc)
        else:
            self.finished_with.emit(None)


def each(parent, items, work, message, *, title: str = "",
         delay_ms: int = 400) -> list:
    """``work(item)`` for each of ``items`` in turn on a thread, behind a progress dialog
    that says ``message(index, item)``. Their results, in order; Cancel stops before the
    next item and returns those done, so a long look-up keeps what it found."""
    from ..qt.QtWidgets import QProgressDialog

    items = list(items)
    collect_on_gui_thread()
    dialog = QProgressDialog(message(0, items[0]) if items else "", tr("Cancel"), 0,
                             len(items), parent)
    dialog.setWindowTitle(title or tr("Please wait"))
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    dialog.setMinimumDuration(delay_ms)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)

    loop = QEventLoop()
    outcome = {}
    worker = _Steps(items, work)

    def step(index):
        dialog.setValue(index)
        dialog.setLabelText(message(index, items[index]))

    def done(error):
        outcome["error"] = error
        loop.quit()

    def cancel():
        worker.stop = True
        dialog.setLabelText(tr("Stopping after this one..."))
        # a progress dialog hides itself on Cancel, which unlocked the window while
        # the worker finished its item: it stays up, without a button, until then
        dialog.setCancelButton(None)
        QTimer.singleShot(0, dialog.show)

    worker.step.connect(step)
    worker.finished_with.connect(done)
    dialog.canceled.connect(cancel)
    worker.start()
    loop.exec()
    worker.wait()
    # close() emits `canceled` (QProgressDialog.closeEvent): left connected, cancel()
    # queued a show() that brought the closed dialog back if it ran before deleteLater
    dialog.canceled.disconnect(cancel)
    dialog.close()
    dialog.deleteLater()
    if outcome["error"] is not None:
        raise outcome["error"]
    return list(worker.results)
