"""Why a device was not saved, said the same way by the wizard and the editor."""
import logging

from ..i18n import tr
from ..qt.QtWidgets import QMessageBox

from .. import problems


def _cannot_save(parent, problem) -> None:
    """Say why a device was not saved. Save used to do nothing at all: the reason went
    only to the log. One the person can put right (problems.Problem) is said as it is;
    anything else is said by problems.explain, with the report offered for a fault."""
    if isinstance(problem, problems.Problem):
        logging.getLogger(__name__).info("device not saved: %s", problem)
        QMessageBox.warning(parent, tr("The device was not saved"), str(problem))
        return
    from .problem_box import report
    report(parent, tr("The device was not saved"), problem, "device")
