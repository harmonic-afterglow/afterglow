"""The one box a failure is shown in (problems.py says what goes in it).

The main text is the person's: what happened, what is safe, what to do. The technical
line sits under Show Details. A fault in Afterglow - and only a fault - gets a "Save a
Problem Report..." button, which opens Help > Save a Problem Report directly.
"""
from __future__ import annotations

from ..qt.QtWidgets import QMessageBox

from .. import problems
from ..applog import LOG

REPORT_BUTTON = "Save a Problem Report..."


def _save_report(parent):
    window = parent.window() if parent is not None else None
    save = getattr(window, "_save_problem_report", None)
    if save is not None:
        save()
        return
    from .problem_report import save_problem_report
    save_problem_report(window, None)


def show(parent, title: str, said: problems.Said, *, modal: bool = True,
         icon=QMessageBox.Icon.Warning) -> QMessageBox:
    """Put `said` up in a box titled `title`. Modal unless asked otherwise (the
    uncaught-error notice must not stop the interface). Only a fault gets a box of its
    own, with Show Details and the report button; anything else is a plain warning,
    its technical line in the log."""
    if not said.fault:
        return QMessageBox.warning(parent, title, said.full)
    box = QMessageBox(icon, title, said.full, QMessageBox.StandardButton.Close, parent)
    if said.details:
        box.setDetailedText(said.details)
    report = None
    if said.fault:
        report = box.addButton(REPORT_BUTTON, QMessageBox.ButtonRole.ActionRole)
    box.setDefaultButton(QMessageBox.StandardButton.Close)

    def clicked(button):
        if report is not None and button is report:
            _save_report(parent)
    box.buttonClicked.connect(clicked)
    _present(box, modal, said)
    return box


def _present(box, modal: bool, _said) -> None:
    """Put the box up; tests replace this (tests/conftest.py) so none waits for a
    click."""
    if modal:
        box.exec()
    else:
        box.setModal(False)
        box.show()


def report(parent, title: str, exc: BaseException, doing: str = "other",
           file=None) -> problems.Said:
    """Log `exc` with its traceback (so a problem report holds it), then show it as the
    person reads it. Returns what was said."""
    LOG.error("%s: %s", title, exc, exc_info=exc)
    said = problems.explain(exc, doing, file)
    show(parent, title, said)
    return said


def show_text(parent, title: str, text: str) -> None:
    """Show a failure that arrives as text - a remote operation's outcome
    (remote_ops.run_with_progress) - with its report button when it was a fault."""
    said = getattr(text, "said", None) or problems.Said(str(text))
    show(parent, title, said)
