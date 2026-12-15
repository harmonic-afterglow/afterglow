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
import json
import shutil
import threading
from pathlib import Path

from ..cancel import Cancelled  # noqa: F401 - where the window's code finds it
from ..qt.QtCore import QObject, QThread, QTimer, pyqtSignal

DELAY_MS = 1200
# a problem that is a count past its maximum (limits.TooMuch) starts with this; the bar
# then says why it has no number, and points at the Limits marker
OVER_A_LIMIT = "over a limit: "
# a problem that is no room to build in (the disk full, the cache and temp folders not
# writable) starts with this; the bar says so in words a user can act on
NO_ROOM = "no room: "


class _NoRoom(Exception):
    """The measure could not make its folder to build in."""


def fingerprint(project: dict) -> str:
    """What a build of the project depends on, as text to compare: "saved_by", the
    version a save stamps on it, is not part of what is built."""
    return json.dumps({k: v for k, v in project.items() if k != "saved_by"},
                      sort_keys=True, default=str)


_BUILT = {"seen": None, "path": None}
_BUILT_LOCK = threading.Lock()


def _keep(project: dict, artifact) -> None:
    """Keep the measure's build of `project` for what takes the space, which splits the
    same build (space_detail.breakdown): a 222-device 900 took 87 s more to build it again
    for the window after the bar had measured it."""
    artifact = Path(artifact)
    if not artifact.is_file():
        return
    from .. import work_folder
    try:
        kept = str(work_folder.mkstemp("measured-", ".ezhex"))     # gone with the process
        shutil.copy2(artifact, kept)
    except OSError as exc:
        # no room to keep it: the bar still has its number, the window builds its own
        from ..applog import LOG
        LOG.info("space bar: the measured build was not kept: %s", exc)
        return
    with _BUILT_LOCK:
        old = _BUILT["path"]
        _BUILT.update(seen=fingerprint(project), path=kept)
    if old:
        Path(old).unlink(missing_ok=True)


def built_for(project: dict) -> Path | None:
    """The measure's build of exactly this project, if it is the last one measured."""
    with _BUILT_LOCK:
        if _BUILT["path"] and _BUILT["seen"] == fingerprint(project) \
                and Path(_BUILT["path"]).is_file():
            return Path(_BUILT["path"])
    return None


def _forget_built() -> None:
    with _BUILT_LOCK:
        if _BUILT["path"]:
            Path(_BUILT["path"]).unlink(missing_ok=True)
        _BUILT.update(seen=None, path=None)


import atexit  # noqa: E402 - the kept build goes with the process
atexit.register(_forget_built)


class Stoppable(QThread):
    """A thread whose build can be stopped (`cancel`): the space bar's measure, and the
    breakdown of what takes the space (gui/space_detail.py). The build stops at its next
    checkpoint (cancel.py) - between devices, commands and activities, or while it waits
    for another build - never from an exception sent into the thread, which could land
    where stopping leaves a lock held. Nothing is emitted for a stopped build."""

    what = "build"

    def __init__(self):
        super().__init__()
        self._stop = threading.Event()

    def cancel(self) -> None:
        self._stop.set()

    def run(self) -> None:
        from .. import cancel
        try:
            with cancel.watching(self._stop):
                self.work()
        except cancel.Cancelled:
            from ..applog import LOG
            LOG.info("space bar: the %s was stopped", self.what)
        except Exception as exc:          # noqa: BLE001 - the last resort, see failed()
            from ..applog import LOG
            LOG.exception("space bar: the %s stopped on an error", self.what)
            if not self._stop.is_set():
                try:
                    self.failed(str(exc) or type(exc).__name__)
                except Exception:         # noqa: BLE001 - nothing more can be done here
                    LOG.exception("space bar: the %s could not say it failed", self.what)

    def work(self) -> None:
        raise NotImplementedError

    def failed(self, reason: str) -> None:
        """An error work() did not catch: say so the way a finished one does, so nothing
        waits on this thread for ever (the bar on "Measuring..."). Stopped ones say
        nothing, as always."""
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

    def failed(self, reason: str) -> None:
        self.done.emit(self.generation, None, reason, [])

    def _measure(self) -> None:
        from .. import limits, remotes, space
        from ..build_service import ConfigBuildService
        from .. import work_folder
        # the counts (commands on a device, steps in a sequence...) the build makes on
        # the way (limits.py): the Limits marker's, with no second build for them
        recorded: list = []
        folder = None
        try:
            try:
                folder = work_folder.mkdtemp("space-")
            except OSError as exc:
                raise _NoRoom(str(exc) or type(exc).__name__) from exc
            profile = remotes.for_project(self.project)
            # on "first flash only" with the welcome in, the most a Flash can write (it
            # builds the welcome in for a remote with no Afterglow configuration yet), as
            # Flash judges it (welcome.most)
            from .. import welcome
            project = copy.deepcopy(welcome.most(self.project))
            project.setdefault("settings", {})["out_file"] = str(folder / "measure.ezhex")
            with limits.recording() as recorded:
                # not refused here: a refusal removes its file, and the breakdown wants
                # it; past the true limit the report says so all the same
                result = ConfigBuildService(self.root, record=False,
                                            refuse=False).build_result(project)
            _keep(self.project, result.artifact)
            self.done.emit(self.generation, space.judge_file(profile, result.artifact), "",
                           space.limit_rows(recorded))
        except _NoRoom as exc:            # nowhere to build: said on the bar, logged
            from ..applog import LOG
            LOG.warning("space bar: no folder to measure in: %s", exc)
            self.done.emit(self.generation, None, NO_ROOM + str(exc), [])
        except limits.TooMuch as over:    # not built: a count is past its maximum
            self.done.emit(self.generation, None, OVER_A_LIMIT + str(over),
                           space.limit_rows(recorded))
        except Exception as exc:     # noqa: BLE001 - said on the bar, never raised
            from ..applog import LOG
            LOG.info("space bar: the project could not be measured: %s", exc)
            self.done.emit(self.generation, None, str(exc) or type(exc).__name__,
                           space.limit_rows(recorded))
        finally:
            if folder is not None:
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
        # the measure running now is of what the project was: its number would be
        # dropped, so it is stopped at its next checkpoint rather than run on (a minute,
        # for a 222-device 900) while the new one waits for it
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
        self.stale.emit()
        self._timer.start(DELAY_MS)

    def forget(self) -> None:
        """Another project was opened: measure the next one shown even if it is the same
        as the last (reopened), since what the bar showed was cleared."""
        self._seen = None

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
