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

from ..qt.QtCore import Qt, pyqtSignal
from ..qt.QtWidgets import QStatusBar, QToolButton

from .remote_bar import STATUS_COLOURS, status_meaning

UNSAVED_COLOUR = "#b26a00"

# macOS draws an auto-raised tool button boxed even when not hovered, so the four fields
# read as buttons in a row of boxes. There they are plain text, as a Mac status line is,
# and the hand cursor says they can be clicked. Set on the bar, not on each field: the
# fields' own sheets (a status's colour, "Unsaved changes" in bold) add to it.
MAC_PLAIN_FIELDS = ("QToolButton { border: none; background: transparent; "
                    "padding: 1px 6px; }")


def _field(tooltip: str) -> QToolButton:
    button = QToolButton()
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

    def __init__(self, parent=None):
        super().__init__(parent)
        if sys.platform == "darwin":
            self.setStyleSheet(MAC_PLAIN_FIELDS)
        self.contents = _field("Devices and activities in this project")
        self.file = _field("Open the folder this project is saved in")
        self._remote_tip = ("The remote this project is for. Click to move the "
                            "project to another remote - you see every change first.")
        self.remote = _field(self._remote_tip)
        self.saved = _field("Click to save")
        for button, signal in ((self.contents, self.contents_clicked),
                               (self.file, self.file_clicked),
                               (self.remote, self.remote_clicked),
                               (self.saved, self.saved_clicked)):
            button.clicked.connect(signal)
            self.addPermanentWidget(button)
        self._fields = (self.contents, self.file, self.remote, self.saved)
        self.messageChanged.connect(self._message_changed)

    def showMessage(self, text: str, timeout: int = 0) -> None:
        """A message that does not fit beside the fields has the strip to itself while it
        shows, and the fields come back when it goes: the 900's "Converted 44 command(s)
        to portable protocols..." on opening a project ended at "so they work on ever".
        The whole message is in the tooltip as well, for one too long even for that."""
        room = self.width() - sum(field.sizeHint().width() for field in self._fields) - 40
        crowded = bool(text) and self.fontMetrics().horizontalAdvance(text) > room
        for field in self._fields:
            field.setHidden(crowded)
        self.setToolTip(text)
        super().showMessage(text, timeout)

    def _message_changed(self, text: str) -> None:
        if not text:
            for field in self._fields:
                field.setHidden(False)
            self.setToolTip("")

    def show_project(self, project: dict, path, profile, dirty: bool) -> None:
        devices = len(project.get("devices") or [])
        activities = len(project.get("activities") or [])
        self.contents.setText(f"{devices} device{'s' * (devices != 1)} - "
                              f"{activities} activit{'ies' if activities != 1 else 'y'}")

        if path:
            self.file.setText(Path(path).name if Path(path).name != "project.json"
                              else f"{Path(path).parent.name}/project.json")
            self.file.setToolTip(f"{path}\nClick to open its folder")
            self.file.setEnabled(True)
        else:
            self.file.setText("Not saved yet")
            self.file.setToolTip("This project has no file yet")
            self.file.setEnabled(False)

        if profile is None:
            self.remote.setText("No remote chosen")
            self.remote.setStyleSheet("")
        else:
            from .. import remotes
            name = remotes.model_name(profile, (project.get("settings") or {}).get("skin"))
            self.remote.setText(f"{name} - {profile.status}")
            colour = STATUS_COLOURS.get(profile.status)
            self.remote.setStyleSheet(f"color: {colour};" if colour and
                                      not profile.verified else "")
            self.remote.setToolTip(f"{status_meaning(profile)}\n{self._remote_tip}".strip())

        if dirty:
            self.saved.setText("Unsaved changes")
            self.saved.setStyleSheet(f"color: {UNSAVED_COLOUR}; font-weight: bold;")
            self.saved.setToolTip("Click to save (Ctrl+S)")
        elif not path:
            self.saved.setText("New project")     # nothing in it yet worth nagging about
            self.saved.setStyleSheet("")
            self.saved.setToolTip("Click to save (Ctrl+S)")
        else:
            self.saved.setText("Saved")
            self.saved.setStyleSheet("")
            self.saved.setToolTip("Everything is saved")
