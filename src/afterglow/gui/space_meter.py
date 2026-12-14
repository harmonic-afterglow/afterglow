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
import tempfile
from pathlib import Path

from ..qt.QtCore import QObject, QThread, QTimer, pyqtSignal

DELAY_MS = 1200
# a problem that is a count past its maximum (limits.TooMuch) starts with this; the bar
# then says why it has no number, and points at the Limits marker
OVER_A_LIMIT = "over a limit: "


class _Measure(QThread):
    done = pyqtSignal(int, object, str, object)  # generation, Report or None, problem,
    #                                              the count limits (space.limit_rows)

    def __init__(self, generation: int, project: dict, root: Path):
        super().__init__()
        self.generation, self.project, self.root = generation, project, root

    def run(self) -> None:
        from .. import limits, remotes, space
        from ..build_service import ConfigBuildService
        folder = Path(tempfile.mkdtemp(prefix="afterglow-space-"))
        # the counts (commands on a device, steps in a sequence...) the build makes on
        # the way (limits.py): the Limits marker's, with no second build for them
        recorded: list = []
        try:
            profile = remotes.for_project(self.project)
            # as Export builds it: on "first flash only" with the welcome in, the most a
            # Flash can write (it adds the welcome to a remote with no Afterglow
            # configuration yet), and what Flash judges too
            project = self.project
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
            self._timer.stop()
            return
        # "saved_by" is the version a save stamps on it, not part of what is built
        seen = json.dumps({k: v for k, v in project.items() if k != "saved_by"},
                          sort_keys=True, default=str)
        if seen == self._seen:
            return
        self._seen, self._project = seen, project
        self._generation += 1
        self.stale.emit()
        self._timer.start(DELAY_MS)

    def _start(self) -> None:
        if self._project is None:
            return
        if self._worker is not None and self._worker.isRunning():
            self._timer.start(DELAY_MS)          # one build at a time; this one is next
            return
        worker = _Measure(self._generation, copy.deepcopy(self._project), self.root)
        worker.done.connect(self._done)
        worker.finished.connect(self._finished)
        self._worker = worker
        worker.start()

    def _finished(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()

    def _done(self, generation: int, report, problem: str, rows) -> None:
        if generation != self._generation:
            return                               # the project changed since; next build
        self.measured.emit(report, problem, rows)

    def wait(self, msecs: int = 30000) -> None:
        """For the window closing: let a running build finish rather than kill it."""
        self._timer.stop()
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(msecs)
