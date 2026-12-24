"""The one box a failure is shown in (problems.py says what goes in it).

The main text is the person's: what happened, what is safe, what to do. The technical
line sits under Show Details. A fault in Afterglow - and only a fault - gets a "Save a
Problem Report..." button, which opens Help > Save a Problem Report directly.
Every box has Show Details when there is a line to show.
"""
from __future__ import annotations

from ..i18n import later, translated
from ..qt.QtWidgets import QMessageBox

from .. import problems
from ..applog import LOG

REPORT_BUTTON = later("Save a Problem Report...")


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
    uncaught-error notice must not stop the interface). `said.details` - the technical
    line, and for some failures a further hint (an unsupported remote's file is a good
    backup) - sits under Show Details; only a fault gets the report button."""
    box = QMessageBox(icon, title, said.full, QMessageBox.StandardButton.Close, parent)
    if said.details:
        box.setDetailedText(said.details)
    report = None
    if said.fault:
        report = box.addButton(translated(REPORT_BUTTON), QMessageBox.ButtonRole.ActionRole)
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
    said = problems.explain(exc, doing, file)
    # the details too: a Problem's own (a short file, a refused write) are not in the
    # exception's text, and nothing else would put them in the log
    LOG.error("%s: %s\n%s", title, exc, said.details, exc_info=exc)
    show(parent, title, said)
    return said


def show_text(parent, title: str, text: str) -> None:
    """Show a failure that arrives as text - a remote operation's outcome
    (remote_ops.run_with_progress) - with its report button when it was a fault."""
    said = getattr(text, "said", None) or problems.Said(str(text))
    show(parent, title, said)
