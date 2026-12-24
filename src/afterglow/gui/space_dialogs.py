"""What Flash and Export say about a configuration past the remote's safe size (space.py).

- Up to the safe limit: nothing.
- Between the safe and the true limit: a warning, and Flash (or Save) stays off until
  "I understand, ... anyway" is ticked. A dialog of its own: QMessageBox's checkbox was
  not drawn under the headless test display.
- Past the true limit: refused, saying what is over, by how much and what to remove.

Editing is never blocked; only these two steps ask.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..i18n import tr, trc
from ..qt.QtCore import Qt
from ..qt.QtGui import QColor, QPalette
from ..qt.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox,
                             QHBoxLayout, QLabel, QMessageBox, QVBoxLayout)


def _rich(text: str) -> str:
    """Paragraphs, with a number never wrapped apart from its unit ("61" / "KB")."""
    from html import escape
    text = re.sub(r"(\d) (MB|KB|%)", "\\1\u00a0\\2", escape(text))
    return "<p>" + text.replace("\n\n", "</p><p>").replace("\u00a0", "&nbsp;") + "</p>"


class OverSafeDialog(QDialog):
    """Between the safe and the true limit: go on only once the box is ticked."""

    def __init__(self, parent, report, model: str, action: str):
        from .. import space
        super().__init__(parent)
        title, heading, body = space.warning(report, model)
        self.setWindowTitle(title)
        outer = QHBoxLayout(self)
        icon = QLabel()
        from .space_bar import AMBER
        from .symbols import pixmap as symbol
        icon.setPixmap(symbol("warning", AMBER, 40))    # the app's own, not the style's
        icon.setAlignment(Qt.AlignmentFlag.AlignTop)
        outer.addWidget(icon)
        column = QVBoxLayout()
        outer.addLayout(column)
        for text, bold in ((heading, True), (body, False)):
            label = QLabel(f"<b>{_rich(text)}</b>" if bold else _rich(text))
            label.setWordWrap(True)
            label.setFixedWidth(440)
            column.addWidget(label)
        self.tick = QCheckBox(tr("I understand, flash anyway") if action == "flash" else
                              tr("I understand, save anyway"))
        _visible_box(self.tick)
        column.addSpacing(4)
        column.addWidget(self.tick)
        buttons = QDialogButtonBox()
        self.go = buttons.addButton(trc("a button", "Flash") if action == "flash"
                                    else tr("Save"),
                                    QDialogButtonBox.ButtonRole.AcceptRole)
        cancel = buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        cancel.setDefault(True)
        self.go.setEnabled(False)
        self.tick.toggled.connect(self.go.setEnabled)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)


def _visible_box(check: QCheckBox) -> None:
    """Fusion draws a checkbox's square in the window colour made darker, which all but
    vanishes on a dark window: there it gets a lighter outline and fill."""
    if QApplication.palette().color(QPalette.ColorRole.Window).lightness() >= 128:
        return
    own = check.palette()
    own.setColor(QPalette.ColorRole.Window, QColor("#9a9a9a"))
    own.setColor(QPalette.ColorRole.Base, QColor("#3c3c3c"))
    check.setPalette(own)


def refuse(parent, report, model: str, done: str) -> None:
    """Past the true limit. `done` is what did not happen: "flashed" or "saved"."""
    from .. import space
    title, heading, body = space.refusal(report, model, done)
    box = QMessageBox(QMessageBox.Icon.Critical, title, heading,
                      QMessageBox.StandardButton.Ok, parent)
    box.setInformativeText(_rich(body))
    box.exec()


def refuse_counts(parent, said: str, model: str, done: str) -> None:
    """Over a count limit (limits.TooMuch): the same dialog as past the true size."""
    from .. import space
    title, heading, body = space.count_refusal(said, model, done)
    box = QMessageBox(QMessageBox.Icon.Critical, title, heading,
                      QMessageBox.StandardButton.Ok, parent)
    box.setInformativeText(body)
    box.exec()


GO, REFUSED, DECLINED = "go", "refused", "declined"


def fits(parent, profile, path: Path, action: str, skin=None) -> bool:
    """Judge a built or chosen file; True to go on. `action` is "flash" or "save"."""
    return outcome(parent, profile, path, action, skin) == GO


def outcome(parent, profile, path: Path, action: str, skin=None) -> str:
    """As `fits`, saying why not: GO; REFUSED, past the remote's true limit (its dialog
    shown); or DECLINED, over the safe size and the person chose not to go on."""
    from .. import remotes, space
    from ..applog import LOG
    try:
        report = space.judge_file(profile, path)
    except Exception as exc:          # noqa: BLE001 - the write checks it again
        LOG.warning("could not measure %s against %s's limits: %s", path, profile.id, exc)
        return GO
    if report is None:
        return GO
    model = remotes.model_name(profile, skin)
    for r in report.readings:
        LOG.info("space: %s %s of safe %s, true %s (%s)", r.kind, r.used, r.safe, r.true,
                 r.zone)
    if report.zone == space.OVER_TRUE:
        refuse(parent, report, model, "flashed" if action == "flash" else "saved")
        return REFUSED
    if report.zone == space.OVER_SAFE:
        accepted = OverSafeDialog(parent, report, model, action).exec() == \
            QDialog.DialogCode.Accepted
        return GO if accepted else DECLINED
    return GO
