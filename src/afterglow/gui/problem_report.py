"""Help > Save a Problem Report: the one file to attach to a report (problem_report).

Asks one thing - whether the project goes with it - and where to save; nothing personal
leaves the computer unless the person ticks the project in.
"""
from __future__ import annotations

import time
from pathlib import Path

from ..qt.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QLabel,
                            QMessageBox, QVBoxLayout)

EXPLAINED = (
    "A problem report is one file to attach when you report a problem. It holds the "
    "log of this session and the ones before it, what Afterglow asked libconcord and "
    "what it did, this Afterglow's version and the remote last connected.\n\n"
    "Folders and your account name are left out: a file is named by its name alone.")
PROJECT = "Include the project (its devices, activities and settings)"
PROJECT_NOTE = ("Your name as the remote's owner and your RF bases' addresses are left "
                "out of it.")


class ProblemReportDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Save a Problem Report")
        layout = QVBoxLayout(self)
        text = QLabel(EXPLAINED)
        text.setWordWrap(True)
        layout.addWidget(text)
        self.include_project = QCheckBox(PROJECT)
        layout.addWidget(self.include_project)
        note = QLabel(PROJECT_NOTE)
        note.setWordWrap(True)
        note.setEnabled(False)
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setMinimumWidth(460)


def default_name(now: float | None = None) -> str:
    return time.strftime("afterglow-problem-report-%Y-%m-%d-%H%M.zip",
                         time.localtime(now if now is not None else time.time()))


def save_problem_report(window, project: dict | None) -> Path | None:
    """Ask, then write the report where the person chose; the path, or None."""
    from .. import applog, concord, paths, problem_report
    from ..qt.QtCore import PYQT_VERSION_STR, QT_VERSION_STR

    dialog = ProblemReportDialog(window)
    try:
        if not dialog.exec():
            return None
        include = dialog.include_project.isChecked()
    finally:
        dialog.deleteLater()
    start = str(paths.app_dir() / default_name())
    chosen, _ = QFileDialog.getSaveFileName(window, "Save a Problem Report", start,
                                            "Zip files (*.zip)")
    if not chosen:
        return None
    target = Path(chosen if chosen.lower().endswith(".zip") else chosen + ".zip")
    log = applog.path()
    try:
        problem_report.write(
            target, log_paths=[log.with_name(log.name + ".1"), log],
            project=project if include else None, identity=concord.LAST_IDENTITY,
            extra=[f"Qt {QT_VERSION_STR} - PyQt {PYQT_VERSION_STR}"])
    except OSError as exc:
        from .. import problems
        QMessageBox.warning(window, "Save a Problem Report",
                            f"The report was not saved. {problems.why_not_written(exc)} "
                            "Choose another folder, such as the Desktop.")
        return None
    QMessageBox.information(window, "Save a Problem Report",
                            f"Saved {target.name} - attach it to your report.")
    return target
