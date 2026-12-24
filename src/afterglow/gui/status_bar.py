"""The strip along the bottom of the window: what the project is, and whether it is saved.

Laid out like an editor's status bar - short fields on the right, each one a flat
button that does the obvious thing when clicked - so the state of the project is always
in view without taking room from the tabs. Messages that come and go (a save, a moved
library) appear on the left: one short sentence each, with a file's name but no folder
or path, and several events said as one ("Example themes copied"); the details go to
the log (tests/test_status_messages.py).
"""
from __future__ import annotations

import sys
from pathlib import Path

from ..i18n import tr, trn
from ..qt.QtCore import QSize, Qt, pyqtSignal
from ..qt.QtWidgets import (QSizePolicy, QStatusBar, QStyle, QStyleOptionToolButton,
                             QStylePainter, QToolButton, QWidget)

from .remote_bar import STATUS_COLOURS, status_meaning, status_name
from .space_bar import LimitsMarker, SpaceBar
from .ui_helpers import keep_sheet_live

UNSAVED_COLOUR = "#b26a00"

# macOS draws an auto-raised tool button boxed even when not hovered, so the four fields
# read as buttons in a row of boxes. There they are plain text, as a Mac status line is,
# and the hand cursor says they can be clicked. Set on the bar, not on each field: the
# fields' own sheets (a status's colour, "Unsaved changes" in bold) add to it.
MAC_PLAIN_FIELDS = ("QToolButton { border: none; background: transparent; "
                    "padding: 1px 2px; }")


def _shortened(metrics, text: str, room: int) -> str:
    """`text` cut at a word to fit `room` pixels, ending in "..." (plain ASCII: Qt's own
    eliding ends in a Unicode ellipsis)."""
    if metrics.horizontalAdvance(text) <= room:
        return text
    words = text.split(" ")
    while len(words) > 1:
        words.pop()
        shortened = " ".join(words).rstrip(" -,") + "..."
        if metrics.horizontalAdvance(shortened) <= room:
            return shortened
    return text[:max(1, room // max(1, metrics.averageCharWidth()) - 3)] + "..."


FILE_WIDTH = 220            # pixels for the project's file name


def _middle(metrics, text: str, room: int) -> str:
    """`text` with its middle replaced by "..." to fit `room` pixels (plain ASCII)."""
    if metrics.horizontalAdvance(text) <= room:
        return text
    keep = len(text)
    while keep > 4:
        keep -= 1
        head, tail = text[:(keep + 1) // 2], text[len(text) - keep // 2:]
        if metrics.horizontalAdvance(f"{head}...{tail}") <= room:
            return f"{head}...{tail}"
    return text[:4] + "..."


class _Field(QToolButton):
    """A field of the strip that gives way in a narrow window: at its own width while
    there is room, and down to a few letters, its text cut with "...", where there is
    not. At their full widths the fields with Qt 5's wider letters made the window wider
    than an 800-pixel screen."""

    LEAST = 48                            # pixels a field keeps however narrow

    def __init__(self, gives_way: bool = True, parent=None):
        super().__init__(parent)
        self.gives_way = gives_way
        if gives_way:
            # a tool button is Fixed: its layout would never take less than its full
            # width. Maximum, not Preferred: it shrinks and never grows
            self.setSizePolicy(QSizePolicy.Policy.Maximum,
                               self.sizePolicy().verticalPolicy())


    def minimumSizeHint(self):                               # noqa: N802 - Qt's name
        if not self.gives_way:
            return super().minimumSizeHint()
        return QSize(min(self.sizeHint().width(), self.LEAST), self.sizeHint().height())

    def paintEvent(self, _event):                            # noqa: N802 - Qt's name
        if not self.gives_way:
            super().paintEvent(_event)
            return
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        spare = self.width() - self.sizeHint().width()
        if spare < 0 and option.text:
            metrics = self.fontMetrics()
            option.text = _shortened(metrics, option.text,
                                     max(8, metrics.horizontalAdvance(option.text) + spare))
        QStylePainter(self).drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)


def _field(tooltip: str, gives_way: bool = True) -> QToolButton:
    button = _Field(gives_way)
    button.setAutoRaise(True)                  # flat until hovered, like KWrite's
    button.setToolTip(tooltip)
    if sys.platform == "darwin":
        button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class ProjectStatusBar(QStatusBar):
    """Remote, contents, file and saved state, each clickable."""

    remote_clicked = pyqtSignal()
    contents_clicked = pyqtSignal()
    file_clicked = pyqtSignal()
    saved_clicked = pyqtSignal()
    space_clicked = pyqtSignal()
    limits_clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        if sys.platform == "darwin":
            self.setStyleSheet(MAC_PLAIN_FIELDS)
            # a widget with a sheet keeps the palette it had when the sheet was set: on
            # the test Mac the strip kept the old colour after the system turned dark
            # or light, and was sent no palette event of its own
            keep_sheet_live(self)
        # What the strip shows falls in two groups (QStatusBar's own): what describes the
        # project - its contents, its file, its remote - gives way to a message while
        # one shows (addWidget); the space bar, the Limits marker and Saved stay
        # (addPermanentWidget). A message then has all the strip but those three: the
        # longest the app says fits whole at 900 pixels, and a narrower window shortens
        # it with "..." and the whole of it in the tooltip, never pushing the bar out.
        self._message, self._timeout, self._since = "", 0, 0.0
        self.contents = _field(tr("Devices and activities in this project"))
        self.file = _field(tr("Open the folder this project is saved in"))
        self._remote_tip = tr("The remote this project is for. Click to move the project to "
                              "another remote - you see every change first.")
        self.remote = _field(self._remote_tip)
        # Saved stays whole: it keeps its place beside a message, and squeezed while the
        # other fields showed it took back its room under the message and cut it
        self.saved = _field(tr("Click to save"), gives_way=False)
        self.space = SpaceBar()
        self.limits = LimitsMarker()
        # the informational fields stay at the right, next to the bar, while no message
        # shows: an empty stretch before them takes the room on the left
        self.addWidget(QWidget(), 1)
        for button, signal in ((self.contents, self.contents_clicked),
                               (self.file, self.file_clicked),
                               (self.remote, self.remote_clicked)):
            button.clicked.connect(signal)
            self.addWidget(button)
        # the bar opens what takes the space where the remote's builds can be split;
        # the Limits marker, the counts nearest a limit
        self.limits.clicked.connect(self.limits_clicked)
        self.space.clicked.connect(self.space_clicked)
        for widget in (self.limits, self.space):
            widget.hide()
            self.addPermanentWidget(widget)
        self.saved.clicked.connect(self.saved_clicked)
        self.addPermanentWidget(self.saved)
        self._fields = (self.contents, self.file, self.remote)
        self.messageChanged.connect(self._message_changed)

    def _room(self) -> int:
        """The pixels a message has: up to the first field that stays."""
        kept = [w for w in (self.limits, self.space, self.saved) if not w.isHidden()]
        left = min((w.geometry().x() for w in kept if w.geometry().width() > 0),
                   default=0)
        if left <= 0:                         # not laid out yet: by their sizes
            left = self.width() - sum(max(w.sizeHint().width(), w.minimumWidth())
                                      for w in kept) - 12 * len(kept)
        return max(40, left - 16)

    def showMessage(self, text: str, timeout: int = 0) -> None:
        """A message has the strip but the bar, the Limits marker and Saved; one longer
        than that is shortened with "..." (again whenever the window is resized), and the
        whole of it is in the tooltip."""
        import time
        self._message, self._timeout, self._since = text, timeout, time.monotonic()
        self.setToolTip(text)
        super().showMessage(_shortened(self.fontMetrics(), text, self._room()) if text
                            else text, timeout)

    def showEvent(self, event) -> None:
        """A message set before the window was shown (what the start did): Qt hides the
        fields under a message only when they are on screen by then, and drew the two
        over each other where the texts are long."""
        super().showEvent(event)
        if self._message and self.currentMessage():
            text, timeout = self._message, self._timeout
            self.clearMessage()
            self.showMessage(text, timeout)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._message and self.currentMessage():
            text = _shortened(self.fontMetrics(), self._message, self._room())
            if text != self.currentMessage():
                # what is left of its time, not a fresh one (0 would keep it for good)
                import time
                left = self._timeout - int(1000 * (time.monotonic() - self._since))
                super().showMessage(text, max(1, left) if self._timeout else 0)

    def show_space(self, report, stale: bool, problem: str, model: str,
                   limits: list[dict]) -> None:
        """The bar for a remote with limits (`report` None until first measured); hidden
        with the marker when `model` is empty, for a remote without."""
        self.space.setVisible(bool(model))
        if model:
            self.space.show_report(report, stale, problem, model)
        self.limits.setVisible(self.limits.show_limits(limits))

    def _message_changed(self, text: str) -> None:
        if not text:
            self._message = ""
            self.setToolTip("")

    def show_project(self, project: dict, path, profile, dirty: bool) -> None:
        devices = len(project.get("devices") or [])
        activities = len(project.get("activities") or [])
        self.contents.setText(" - ".join((
            trn("{n} device", "{n} devices", devices),
            trn("{n} activity", "{n} activities", activities))))

        if path:
            name = (Path(path).name if Path(path).name != "project.json"
                    else f"{Path(path).parent.name}/project.json")
            # a long name is shortened in its middle, so its start and its end still
            # tell it apart; the whole path is in the tooltip
            self.file.setText(_middle(self.fontMetrics(), name, FILE_WIDTH))
            self.file.setToolTip(f"{path}\n" + tr("Click to open its folder"))
            self.file.setEnabled(True)
        else:
            self.file.setText(tr("Not saved yet"))
            self.file.setToolTip(tr("This project has no file yet"))
            self.file.setEnabled(False)

        if profile is None:
            self.remote.setText(tr("No remote chosen"))
            self.remote.setStyleSheet("")
        else:
            from .. import remotes
            name = remotes.model_name(profile, (project.get("settings") or {}).get("skin"))
            self.remote.setText(f"{name} - {status_name(profile)}")
            colour = STATUS_COLOURS.get(profile.status)
            self.remote.setStyleSheet(f"color: {colour};" if colour and
                                      not profile.verified else "")
            self.remote.setToolTip(f"{status_meaning(profile)}\n{self._remote_tip}".strip())

        if dirty:
            self.saved.setText(tr("Unsaved changes"))
            self.saved.setStyleSheet(f"color: {UNSAVED_COLOUR}; font-weight: bold;")
            self.saved.setToolTip(tr("Click to save (Ctrl+S)"))
        elif not path:
            self.saved.setText(tr("New project"))     # nothing in it yet worth nagging about
            self.saved.setStyleSheet("")
            self.saved.setToolTip(tr("Click to save (Ctrl+S)"))
        else:
            self.saved.setText(tr("Saved"))
            self.saved.setStyleSheet("")
            self.saved.setToolTip(tr("Everything is saved"))
