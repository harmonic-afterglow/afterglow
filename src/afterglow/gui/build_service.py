"""Qt wrapper around the headless build service."""
from pathlib import Path

from ..qt.QtCore import QThread, pyqtSignal

from .. import space
from ..applog import LOG
from ..build_service import ConfigBuildService

__all__ = ["ConfigBuildService", "BuildWorker"]


class BuildWorker(QThread):
    log = pyqtSignal(str)
    success = pyqtSignal()
    failure = pyqtSignal(str)
    too_big = pyqtSignal(object)        # space.TooBig: refused past the remote's limit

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
        except Exception as exc:  # shown to the user by UpdateTab
            # The one line shown is rarely enough to find the cause; the log keeps where.
            LOG.exception("Build failed")
            self.failure.emit(str(exc))
