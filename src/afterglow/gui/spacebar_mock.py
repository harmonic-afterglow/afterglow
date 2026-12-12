"""PROTOTYPE - throwaway mock-up of the "space used" bar. Not for merging.

Hard-coded numbers, no measuring. Driven by `mock.json` in the working folder (the
headless UI's files folder): the window polls it and redraws the bottom strip, so each
state can be screenshotted from the real window. `applied.json` says when a state is shown
and where the windows are.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..qt.QtCore import QPoint, QRectF, Qt, QTimer
from ..qt.QtGui import QColor, QPainter, QPalette
from ..qt.QtWidgets import (QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout,
                            QLabel, QMessageBox, QPushButton, QToolButton, QVBoxLayout,
                            QWidget)

MB = 1_000_000
CAPACITY = 1_769_472                 # Harmony 650/700 config area (facts, section 7)
BAR_MAX = int(CAPACITY * 0.97)       # the bar's maximum, ~3% below the true end

STATES = {
    # state: (bytes used, stale)
    "normal": (int(BAR_MAX * 0.40), False),
    "near": (int(BAR_MAX * 0.92), False),
    "over": (1_741_000, False),
    "toobig": (1_830_000, False),
    "atsafe": (BAR_MAX, False),
    "attrue": (CAPACITY - 3_000, False),
    "stale": (int(BAR_MAX * 0.92), True),
    "limits": (int(BAR_MAX * 0.30), False),
    "novalue": (None, False),
}
NORMAL, AMBER, RED = "#3a8a3a", "#c98a00", "#c62828"

BREAKDOWN = [                        # 40% of the bar: a 650 shaped like section 5
    ("Pictures (logos and icons)", 0.37),
    ("Commands and IR codes", 0.20),
    ("Letters for screen text (fonts)", 0.19),
    ("Activities and screens", 0.17),
    ("Fixed part every configuration has", 0.07),
]
LIMITS = [                           # counts nearest their limits
    ("Commands on TV", 250, 255),
    ("Steps when Watch TV starts", 120, 247),
    ("Activities", 6, 249),
]


def _mb(n):
    return f"{n / MB:.2f}"


def _colour(fraction):
    return RED if fraction > 1 else AMBER if fraction >= 0.9 else NORMAL


class SpaceBar(QToolButton):
    """Placement A: a compact bar with its text inside, as a field of the strip."""

    def __init__(self):
        super().__init__()
        self.setAutoRaise(True)
        self.used, self.stale, self.limit = None, False, None
        self.setFixedWidth(130)

    WIDTH = 130          # the scale ends at the safe limit; nothing past it is shown

    def set_state(self, used, stale, limit=None):
        self.used, self.stale, self.limit = used, stale, limit
        if limit:
            name, n, of = limit
            self.setFixedWidth(self.fontMetrics().horizontalAdvance(
                f"{name} - {n} of {of}") + 24)
        else:
            self.setFixedWidth(self.WIDTH)
        self.update()

    def fraction(self):
        if self.limit:
            return self.limit[1] / self.limit[2]
        return self.used / BAR_MAX

    def text_shown(self):
        if self.limit:
            name, n, of = self.limit
            return f"{name} - {n} of {of}"
        if self.used > BAR_MAX:          # one state, whether or not the true limit holds
            return f"Over by {-(-(self.used - BAR_MAX) // 1000)} KB"
        return f"{_mb(self.used)} of {_mb(BAR_MAX)} MB"

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.used is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        pal = self.palette()
        track = pal.color(QPalette.ColorRole.Base)
        colour = QColor("#8a8a8a") if self.stale else QColor(_colour(self.fraction()))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, 3, 3)
        w = r.width() * min(1.0, self.fraction())      # full and red once over
        fill = QColor(colour)
        fill.setAlpha(110 if self.stale else 150)
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(r.x(), r.y(), w, r.height()), 3, 3)
        p.setPen(colour)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 3, 3)
        text = pal.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText) \
            if self.stale else pal.color(QPalette.ColorRole.WindowText)
        p.setPen(text)
        f = p.font()
        if self.fraction() > 1 and not self.stale:
            f.setBold(True)
        p.setFont(f)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text_shown())
        p.end()


class ContentsWithLine(QToolButton):
    """Placement B: the "N devices - M activities" field with a thin line under its text."""

    def __init__(self, original: QToolButton):
        super().__init__()
        self.setAutoRaise(True)
        self.setToolTip(original.toolTip())
        self.used, self.stale, self.limit = None, False, None

    def set_state(self, used, stale, limit=None):
        self.used, self.stale, self.limit = used, stale, limit
        if used is None:
            self.setToolTip("Devices and activities in this project")
        elif limit:
            self.setToolTip(f"{limit[0]} - {limit[1]} of {limit[2]}")
        else:
            self.setToolTip(f"Space on the remote: {_mb(used)} of {_mb(BAR_MAX)} MB used")
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.used is None:
            return
        p = QPainter(self)
        frac = self.limit[1] / self.limit[2] if self.limit else self.used / BAR_MAX
        colour = QColor("#8a8a8a") if self.stale else QColor(_colour(frac))
        tw = self.fontMetrics().horizontalAdvance(self.text())
        x0 = (self.width() - tw) / 2
        y = self.height() - 5
        track = QColor(colour)
        track.setAlpha(60)
        p.fillRect(QRectF(x0, y, tw, 3), track)
        w = tw * min(1.0, frac)
        p.fillRect(QRectF(x0, y, w, 3), colour)
        p.end()


class Breakdown(QFrame):
    """D: what takes the space, shown on clicking the bar."""

    def __init__(self, parent, used):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        lay = QVBoxLayout(self)
        head = QLabel(f"<b>Space on the remote</b> - {_mb(used)} of {_mb(BAR_MAX)} MB "
                      f"used ({round(100 * used / BAR_MAX)}%)")
        lay.addWidget(head)
        note = QLabel(f"1.72 MB is the size known to be safe. The remote's memory ends "
                      f"at {_mb(CAPACITY)} MB: Flash asks first past the safe size, and "
                      f"stops past the end.")
        note.setWordWrap(True)
        note.setFixedWidth(440)
        lay.addWidget(note)
        grid = QGridLayout()
        for row, (name, share) in enumerate(BREAKDOWN):
            grid.addWidget(QLabel(name), row, 0)
            size = QLabel(f"{_mb(used * share)} MB")
            size.setAlignment(Qt.AlignmentFlag.AlignRight)
            grid.addWidget(size, row, 1)
            grid.addWidget(_MiniBar(share), row, 2)
        lay.addLayout(grid)
        lay.addSpacing(6)
        lay.addWidget(QLabel("<b>Closest to a limit</b>"))
        grid = QGridLayout()
        for row, (name, n, of) in enumerate(LIMITS):
            grid.addWidget(QLabel(name), row, 0)
            num = QLabel(f"{n} of {of}")
            num.setAlignment(Qt.AlignmentFlag.AlignRight)
            grid.addWidget(num, row, 1)
            grid.addWidget(_MiniBar(n / of, _colour(n / of)), row, 2)
        lay.addLayout(grid)
        lay.addSpacing(6)
        tip = QLabel("Pictures take the most space. Removing logos you do not use "
                     "frees the most.\nTV is near its 255 commands: remove ones you "
                     "never use before adding more.")
        lay.addWidget(tip)


class _MiniBar(QWidget):
    def __init__(self, fraction, colour="#5b7fbf"):
        super().__init__()
        self.fraction, self.colour = fraction, colour
        self.setFixedSize(90, 10)

    def paintEvent(self, event):
        p = QPainter(self)
        c = QColor(self.colour)
        t = QColor(c)
        t.setAlpha(50)
        p.fillRect(self.rect(), t)
        p.fillRect(QRectF(0, 0, self.width() * min(1, self.fraction), self.height()), c)
        p.end()


def _dark_palette():
    pal = QPalette()
    for role, c in ((QPalette.ColorRole.Window, "#2b2b2b"),
                    (QPalette.ColorRole.WindowText, "#e6e6e6"),
                    (QPalette.ColorRole.Base, "#1e1e1e"),
                    (QPalette.ColorRole.AlternateBase, "#333333"),
                    (QPalette.ColorRole.Text, "#e6e6e6"),
                    (QPalette.ColorRole.Button, "#353535"),
                    (QPalette.ColorRole.ButtonText, "#e6e6e6"),
                    (QPalette.ColorRole.ToolTipBase, "#353535"),
                    (QPalette.ColorRole.ToolTipText, "#e6e6e6"),
                    (QPalette.ColorRole.Highlight, "#3d6fb4"),
                    (QPalette.ColorRole.HighlightedText, "#ffffff"),
                    (QPalette.ColorRole.Light, "#9a9a9a"),
                    (QPalette.ColorRole.Midlight, "#6a6a6a"),
                    (QPalette.ColorRole.Mid, "#5a5a5a"),
                    (QPalette.ColorRole.Dark, "#8c8c8c"),
                    (QPalette.ColorRole.Shadow, "#0e0e0e")):
        pal.setColor(role, QColor(c))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                 QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor("#7a7a7a"))
    return pal


class Mock:
    def __init__(self, window):
        self.w = window
        self.sb = window.status
        self.file = Path.cwd() / "mock.json"
        self.seq = None
        self.light = QApplication.palette()
        self.bar = SpaceBar()
        self.bar.clicked.connect(self.show_breakdown)
        self.marker = QToolButton()
        self.marker.setAutoRaise(True)
        self.marker.setText("Limits")
        self.marker.setStyleSheet(f"color: {AMBER}; font-weight: bold;")
        self.marker.setToolTip("Commands on TV - 250 of 255")
        self.line = ContentsWithLine(self.sb.contents)
        self.line.clicked.connect(self.show_breakdown)
        self.popup = None
        self.dialog = None
        self.used = None
        t = QTimer(window)
        t.timeout.connect(self.poll)
        t.start(250)
        self.timer = t

    def poll(self):
        try:
            cfg = json.loads(self.file.read_text())
        except (OSError, ValueError):
            return
        if cfg.get("seq") == self.seq:
            return
        self.seq = cfg.get("seq")
        self.apply(cfg)
        QTimer.singleShot(1500, lambda: self.report(cfg))

    def report(self, cfg):
        wins = []
        for top in QApplication.topLevelWidgets():
            if top.isVisible():
                g = top.frameGeometry()
                wins.append([g.x(), g.y(), g.width(), g.height()])
        (Path.cwd() / "applied.json").write_text(json.dumps(
            {"seq": cfg.get("seq"), "windows": wins,
             "min": [self.w.minimumSizeHint().width(), self.w.minimumSizeHint().height()]}))

    def apply(self, cfg):
        app = QApplication.instance()
        app.setPalette(_dark_palette() if cfg.get("theme") == "dark" else self.light)
        for d in (self.popup, self.dialog):
            if d is not None:
                d.close()
        self.popup = self.dialog = None
        # fields back to plain
        for wdg in (self.bar, self.marker, self.line):
            self.sb.removeWidget(wdg)
            wdg.hide()
        self.sb.contents.show()
        self.sb._fields = (self.sb.contents, self.sb.file, self.sb.remote, self.sb.saved)
        self.sb._keep = ()
        self.sb.clearMessage()
        self._project()

        placement = cfg.get("placement", "A")
        used, stale = STATES[cfg.get("state", "normal")]
        self.used = used
        limits = cfg.get("limits")          # None, "i", "ii"
        limit = ("Commands on TV", 250, 255) if limits == "ii" else None
        if placement in ("A", "A-keep") and used is not None:
            self.bar.set_state(used, stale, limit)
            self.bar.setToolTip("Space on the remote - click for what takes it")
            self.sb.insertPermanentWidget(0, self.bar)
            self.bar.show()
            extra = [self.bar]
            if limits == "i":
                self.sb.insertPermanentWidget(1, self.marker)
                self.marker.show()
                extra.append(self.marker)
            if placement == "A":
                self.sb._fields = tuple(extra) + self.sb._fields
            else:
                self.sb._keep = tuple(extra)
        elif placement == "B":
            self.line.set_state(used, stale, limit)
            self.line.setText(self.sb.contents.text())
            self.sb.insertPermanentWidget(0, self.line)
            self.sb.contents.hide()
            self.line.show()
            extra = [self.line]
            if limits == "i" and used is not None:
                self.sb.insertPermanentWidget(1, self.marker)
                self.marker.show()
                extra.append(self.marker)
            self.sb._fields = tuple(extra) + (self.sb.file, self.sb.remote, self.sb.saved)

        size = cfg.get("size", "normal")
        if size == "min":
            hint = self.w.minimumSizeHint()
            self.w.resize(hint)
        else:
            self.w.resize(900, 600)
        self.w.move(0, 0)
        msg = cfg.get("message") or ""
        QTimer.singleShot(150, lambda: self._message(msg, cfg))

    def _message(self, msg, cfg):
        if msg:
            self._show_message(msg)
        what = cfg.get("dialog")
        if what == "breakdown":
            self.show_breakdown()
        elif what == "warn":
            self.warn(bool(cfg.get("ticked")))
        elif what == "refuse":
            self.refuse()

    def _show_message(self, text):
        """The strip's own showMessage, with the bar kept when the placement says so."""
        sb = self.sb
        keep = getattr(sb, "_keep", ())
        room = (sb.width() - sum(f.sizeHint().width() for f in sb._fields)
                - sum(k.width() for k in keep) - 40)
        crowded = bool(text) and sb.fontMetrics().horizontalAdvance(text) > room
        for field in sb._fields:
            field.setHidden(crowded)
        sb.setToolTip(text)
        if keep and crowded:
            # the bar stays: the message gets what is left, shortened with "..."
            from ..qt.QtCore import Qt as _Qt
            left = sb.width() - sum(k.width() for k in keep) - 40
            text = sb.fontMetrics().elidedText(text, _Qt.TextElideMode.ElideRight, left)
        super(type(sb), sb).showMessage(text, 0)

    def _project(self):
        from .. import remotes
        profile = remotes.get("harmony-650")
        project = {"devices": [{}] * 5, "activities": [{}] * 4,
                   "settings": {"remote": "harmony-650", "skin": 72}}
        self.sb.show_project(project, "/home/user/Documents/Afterglow/Projects/"
                             "Living room.json", profile, False)

    def show_breakdown(self):
        used = self.used or int(BAR_MAX * 0.4)
        self.popup = Breakdown(self.w, used)
        self.popup.adjustSize()
        anchor = self.bar if self.bar.isVisible() else self.line
        pos = anchor.mapToGlobal(QPoint(anchor.width(), 0))
        self.popup.move(max(0, pos.x() - self.popup.width()),
                        pos.y() - self.popup.height() - 2)
        self.popup.show()

    def warn(self, ticked=False):
        """Past the safe limit, before the true one: Flash waits for the tick."""
        from ..qt.QtWidgets import QCheckBox, QDialogButtonBox, QStyle
        box = QDialog(self.w)
        box.setWindowTitle("Over the safe size")
        outer = QHBoxLayout(box)
        icon = QLabel()
        icon.setPixmap(box.style().standardIcon(
            QStyle.StandardPixmap.SP_MessageBoxWarning).pixmap(40, 40))
        icon.setAlignment(Qt.AlignmentFlag.AlignTop)
        outer.addWidget(icon)
        lay = QVBoxLayout()
        outer.addLayout(lay)
        head = QLabel("<b>This configuration is 25&nbsp;KB over the size known to be "
                      "safe for this remote.</b>")
        body = QLabel(_keep_units(
            "Safe size for a Harmony 650: 1.72 MB. This configuration: 1.74 MB. It "
            "still fits - the remote's memory ends at 1.77 MB - but nobody has tested "
            "a configuration this close to the end on a real remote.\n\n"
            "What could happen: the remote may not start the configuration properly. If "
            "so, put back the copy Afterglow saves from the remote before flashing.\n\n"
            "To get under the safe size, remove at least 25 KB. Pictures take the most "
            "space: removing two or three logos you do not use is enough. Click the "
            "space bar to see what takes the rest."))
        for label in (head, body):
            label.setWordWrap(True)
            label.setFixedWidth(430)
            lay.addWidget(label)
        check = QCheckBox("I understand, flash anyway")
        if QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128:
            # Fusion outlines the box in the window colour made darker, which all but
            # vanishes on a dark window: a lighter outline and fill for this box
            own = check.palette()
            own.setColor(QPalette.ColorRole.Window, QColor("#9a9a9a"))
            own.setColor(QPalette.ColorRole.Base, QColor("#3c3c3c"))
            check.setPalette(own)
        lay.addSpacing(4)
        lay.addWidget(check)
        buttons = QDialogButtonBox()
        go = buttons.addButton("Flash", QDialogButtonBox.ButtonRole.AcceptRole)
        cancel = buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        cancel.setDefault(True)
        go.setEnabled(False)
        check.toggled.connect(go.setEnabled)
        buttons.accepted.connect(box.accept)
        buttons.rejected.connect(box.reject)
        lay.addWidget(buttons)
        check.setChecked(ticked)
        self.dialog = box
        box.adjustSize()
        box.move(self.w.x() + (self.w.width() - box.width()) // 2,
                 self.w.y() + (self.w.height() - box.height()) // 3)
        box.show()

    def refuse(self):
        box = QMessageBox(self.w)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("Too big for the remote")
        box.setText("This configuration does not fit on the remote, so it was not "
                    "flashed.")
        box.setInformativeText(_keep_units(
            "It is 114 KB over the safe size of 1.72 MB, as the space bar shows, and "
            "also too big for the remote's memory, which ends at 1.77 MB. Flashing it "
            "would overwrite the part of the remote's memory that keeps its own "
            "records.\n\nRemove at least 61 KB to make it fit, or 114 KB to get back "
            "under the safe size. Pictures take the most "
            "space - 0.68 MB of it. Click the space bar at the bottom of the window "
            "to see what takes the rest."))
        box.addButton(QMessageBox.StandardButton.Ok)
        self.dialog = box
        box.setModal(False)
        box.show()


def _keep_units(text):
    """Rich text, so a number and its unit never wrap apart ("0.68" / "MB")."""
    import re
    text = re.sub(r"(\d) (MB|KB)", r"\1&nbsp;\2", text)
    return "<p>" + text.replace("\n\n", "</p><p>") + "</p>"


def install(window):
    window._spacebar_mock = Mock(window)
