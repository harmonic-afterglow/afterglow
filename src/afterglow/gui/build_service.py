"""Qt wrapper around the headless build service."""
from pathlib import Path

from ..qt.QtCore import QThread, pyqtSignal

from .. import limits, problems, space
from ..applog import LOG
from ..build_service import ConfigBuildService

__all__ = ["ConfigBuildService", "BuildWorker"]


class BuildWorker(QThread):
    log = pyqtSignal(str)
    success = pyqtSignal()
    failure = pyqtSignal(object)        # problems.Said
    too_big = pyqtSignal(object)        # space.TooBig: refused past the remote's limit
    too_many = pyqtSignal(str)          # limits.TooMuch: over a count, what and where

    def __init__(self, root: Path, project: dict):
        super().__init__()
        self.root, self.project = root, project

    def run(self) -> None:
        try:
            ConfigBuildService(self.root, self.log.emit).build(self.project)
            self.success.emit()
        except space.TooBig as exc:   # said in a dialog of its own (space_dialogs.refuse)
            LOG.info("Build refused: %s", exc)
            self.too_big.emit(exc)
        except limits.TooMuch as exc:  # the same: a dialog (space_dialogs.refuse_counts)
            LOG.info("Build refused: %s", exc)
            self.too_many.emit(str(exc))
        except Exception as exc:  # shown to the user by UpdateTab
            # The one line shown is rarely enough to find the cause; the log keeps where.
            LOG.exception("Build failed")
            self.failure.emit(problems.explain(exc, "build"))
