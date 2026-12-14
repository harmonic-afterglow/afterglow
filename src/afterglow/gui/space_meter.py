"""Keeps the space bar's number fresh: builds the project in the background after it
changes and measures what was built (space.py).

The number is always of a real build, so it is the size the remote would get, not an
estimate. A build takes from a fraction of a second to a few seconds (space-bar facts,
section 4), so it runs off the window's thread and only once the edits pause:
`DELAY_MS` after the last change. Until it is done the bar shows the last number in grey.
A Flash or Export started meanwhile waits for it (build_service.BUILD_LOCK) and is judged
on its own build, never on this number.
"""
from __future__ import annotations

import copy
import ctypes
import json
import shutil
import tempfile
import threading
from pathlib import Path

from ..qt.QtCore import QObject, QThread, QTimer, pyqtSignal

DELAY_MS = 1200
# a problem that is a count past its maximum (limits.TooMuch) starts with this; the bar
# then says why it has no number, and points at the Limits marker
OVER_A_LIMIT = "over a limit: "


def fingerprint(project: dict) -> str:
    """What a build of the project depends on, as text to compare: "saved_by", the
    version a save stamps on it, is not part of what is built."""
    return json.dumps({k: v for k, v in project.items() if k != "saved_by"},
                      sort_keys=True, default=str)


class Cancelled(BaseException):
    """Raised inside a measure's thread to stop its build (_Measure.cancel). A
    BaseException, so the backends' `except Exception` cannot swallow it."""


class Stoppable(QThread):
    """A thread whose build can be stopped where it is (`cancel`): the space bar's
    measure, and the breakdown of what takes the space (gui/space_detail.py)."""

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._thread = None          # the build's thread while it can be stopped

    def cancel(self) -> None:
        """Stop the build where it is. A build is plain Python, so the exception is
        raised at its next step; whatever it holds (BUILD_LOCK, its folder) is let go on
        the way out. Nothing is emitted for a stopped build."""
        with self._lock:
            if self._thread is not None:
                ctypes.pythonapi.PyThreadState_SetAsyncExc(
                    ctypes.c_ulong(self._thread), ctypes.py_object(Cancelled))

    def run(self) -> None:
        try:
            self._run()
        except Cancelled:
            from ..applog import LOG
            LOG.info("space bar: the %s was stopped", self.what)

    what = "build"

    def _run(self) -> None:
        with self._lock:
            self._thread = threading.get_ident()
        try:
            self.work()
        finally:
            with self._lock:
                self._thread = None

    def work(self) -> None:
        raise NotImplementedError


class _Measure(Stoppable):
    done = pyqtSignal(int, object, str, object)  # generation, Report or None, problem,
    #                                              the count limits (space.limit_rows)
    what = "measure"

    def __init__(self, generation: int, project: dict, root: Path):
        super().__init__()
        self.generation, self.project, self.root = generation, project, root

    def work(self) -> None:
        self._measure()

    def _measure(self) -> None:
        from .. import limits, remotes, space
        from ..build_service import ConfigBuildService
        folder = Path(tempfile.mkdtemp(prefix="afterglow-space-"))
        # the counts (commands on a device, steps in a sequence...) the build makes on
        # the way (limits.py): the Limits marker's, with no second build for them
        recorded: list = []
        try:
            profile = remotes.for_project(self.project)
            # on "first flash only" with the welcome in, the most a Flash can write (it
            # builds the welcome in for a remote with no Afterglow configuration yet), as
            # Flash judges it (welcome.most)
            from .. import welcome
            project = copy.deepcopy(welcome.most(self.project))
            project.setdefault("settings", {})["out_file"] = str(folder / "measure.ezhex")
            with limits.recording() as recorded:
                result = ConfigBuildService(self.root, record=False).build_result(project)
            self.done.emit(self.generation, space.judge_file(profile, result.artifact), "",
                           space.limit_rows(recorded))
        except space.TooBig as refused:   # past the true limit: the bar says by how much
            self.done.emit(self.generation, refused.report, "", space.limit_rows(recorded))
        except limits.TooMuch as over:    # not built: a count is past its maximum
            self.done.emit(self.generation, None, OVER_A_LIMIT + str(over),
                           space.limit_rows(recorded))
        except Exception as exc:     # noqa: BLE001 - said on the bar, never raised
            from ..applog import LOG
            LOG.info("space bar: the project could not be measured: %s", exc)
            self.done.emit(self.generation, None, str(exc) or type(exc).__name__,
                           space.limit_rows(recorded))
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class SpaceMeter(QObject):
    """Emits `stale` when the project changes and `measured` when its build is measured."""

    stale = pyqtSignal()
    measured = pyqtSignal(object, str, object)   # Report or None, problem ("" if none),
    #                                              count limits

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self.root = root
        self._project = None
        self._seen = None
        self._generation = 0
        self._worker = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._start)

    def consider(self, project: dict, profile) -> None:
        """The project as it is now. Measured again only when what it holds changed - a
        save, or the window's title, does not change the configuration."""
        from .. import space
        if not space.measures(profile):
            self._project, self._seen = None, None
            self._generation += 1                # a measure running now is the old one's
            self._timer.stop()
            return
        seen = fingerprint(project)
        if seen == self._seen:
            return
        self._seen, self._project = seen, project
        self._generation += 1
        self.stale.emit()
        self._timer.start(DELAY_MS)

    def recheck(self) -> None:
        """Measure the same project again, keeping its number shown meanwhile: a logo or
        theme file it uses may have been edited in another program, which changes no
        project JSON. Called when the window is used again."""
        if self._project is None or self._timer.isActive():
            return
        if self._worker is not None and self._worker.isRunning():
            return
        self._start()

    def _start(self) -> None:
        if self._project is None:
            return
        if self._worker is not None and self._worker.isRunning():
            self._timer.start(DELAY_MS)          # one build at a time; this one is next
            return
        worker = _Measure(self._generation, copy.deepcopy(self._project), self.root)
        worker.done.connect(self._done)
        # bound to its own worker: Qt says a thread is not running before `finished`
        # reaches this thread, so the next build may have started by then
        worker.finished.connect(lambda ended=worker: self._finished(ended))
        self._worker = worker
        worker.start()

    def _finished(self, ended) -> None:
        if self._worker is ended:
            self._worker = None
        ended.deleteLater()

    def _done(self, generation: int, report, problem: str, rows) -> None:
        if generation != self._generation:
            return                               # the project changed since; next build
        self.measured.emit(report, problem, rows)

    def cancel(self):
        """For the window closing: no more measures, and the running one stopped where
        it is; the thread to wait for, or None. Waits for nothing."""
        self._timer.stop()
        self._project = None
        worker = self._worker
        if worker is None or not worker.isRunning():
            return None
        worker.cancel()
        return worker

    def stop(self, msecs: int = 5000) -> bool:
        """For the window closing: stop a running build (a big project's takes most of a
        minute) and wait for its thread to end. False if it is still running after
        `msecs` - then the caller must wait() before the application ends."""
        self._timer.stop()
        self._project = None
        worker = self._worker
        if worker is None or not worker.isRunning():
            return True
        worker.cancel()
        return worker.wait(msecs)

    def wait(self) -> None:
        """Until the running build's thread has ended, however long that takes."""
        if self._worker is not None:
            self._worker.wait()
