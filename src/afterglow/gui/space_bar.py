"""The space bar and the Limits marker at the right of the bottom strip (status_bar.py).

The bar ends at the remote's safe limit (space.py): green, amber from 90%, and full and
red past it, saying by how much ("Over by 25 KB"). Nothing past the safe limit is drawn:
whether the configuration still fits at all is said at Flash and Export, where it
matters. The marker beside it appears only while a count (commands on a device, steps in
a sequence...) is near or at its maximum. Both open the same small popup.
"""
from __future__ import annotations

from ..i18n import tr, translated
from ..qt.QtCore import QPoint, QRectF, Qt
from ..qt.QtGui import QColor, QPainter, QPalette
from ..qt.QtWidgets import QFrame, QGridLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from .space_meter import NO_ROOM, OVER_A_LIMIT     # the meter's wording of a count over

GREEN, AMBER, RED, GREY = "#3a8a3a", "#c98a00", "#c62828", "#8a8a8a"
WIDTH = 130
NEAR_LIMIT = 0.9               # a count this close to its maximum shows the marker


def colour(share: float) -> str:
    from .. import space
    return RED if share > 1 else AMBER if share >= space.NEAR else GREEN


class SpaceBar(QToolButton):
    """The bar, with its text inside. Hidden for a remote whose profile gives no limits."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAutoRaise(True)
        self.setFixedWidth(WIDTH)
        self.report = None
        self.stale = False
        self.problem = ""
        self.model = ""

    def show_report(self, report, stale: bool, problem: str, model: str) -> None:
        from .. import space
        self.report, self.stale, self.problem, self.model = report, stale, problem, model
        if stale and (problem or report is None):
            # a measure is running: what an earlier build could not say is not this one's
            tip = tr("Measuring how much of the remote this configuration takes - a large project "
                     "can take a minute...")
        elif report is not None and not problem:
            tip = space.bar_tooltip(report, model)
            if stale:
                tip = tr("Measuring the latest changes - this is the last number.") + "\n" + tip
        elif problem.startswith(OVER_A_LIMIT):
            tip = (tr("Not built: this project is over a limit of the remote, so its size is not "
                      "known - see Limits.") + "\n" + problem[len(OVER_A_LIMIT):])
        elif problem.startswith(NO_ROOM):
            tip = (tr("Not measured: there is no room to build the configuration in. The disk may "
                      "be full, or Afterglow cannot write to its cache or temp folder. Free some "
                      "space; the next change to the project measures it again.")
                   + "\n" + problem[len(NO_ROOM):])
        elif problem:
            tip = tr("The configuration could not be built to measure it, so its size is not "
                     "known: {problem}", problem=problem)
        else:
            tip = tr("Measuring how much of the remote this configuration takes...")
        self.setToolTip(tip)
        # the same in English whatever it says; a language with longer words gets the room
        self.setFixedWidth(max(WIDTH, self.fontMetrics().horizontalAdvance(self.text_shown())
                               + 20))
        self.update()

    def text_shown(self) -> str:
        from .. import space
        if self.stale and (self.problem or self.report is None):
            return tr("Measuring...")
        if self.problem.startswith(OVER_A_LIMIT):
            return tr("Over a limit")
        if self.problem:
            return tr("Not measured")
        if self.report is None:
            return tr("Measuring...")
        return space.bar_text(self.report.fullest)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        pal = self.palette()
        reading = None if self.problem or self.report is None else self.report.fullest
        grey = self.stale or reading is None
        tone = QColor(GREY if grey else colour(reading.share))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(pal.color(QPalette.ColorRole.Base))
        p.drawRoundedRect(r, 3, 3)
        if reading is not None:
            fill = QColor(tone)
            fill.setAlpha(110 if grey else 150)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(r.x(), r.y(), r.width() * min(1.0, reading.share),
                                     r.height()), 3, 3)
        p.setPen(tone)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 3, 3)
        text = QColor(pal.color(QPalette.ColorRole.WindowText))
        if grey:
            text.setAlpha(150)               # greyed, but still readable on dark windows
        p.setPen(text)
        font = p.font()
        font.setBold(reading is not None and reading.share > 1 and not grey)
        p.setFont(font)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text_shown())
        p.end()


class LimitsMarker(QToolButton):
    """"Limits", shown while a count is near or at its maximum."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAutoRaise(True)
        self.setText(tr("Limits"))
        self.limits = []

    def show_limits(self, limits: list[dict]) -> bool:
        """The counts near their maximum; whether the marker shows."""
        near = [lim for lim in limits if lim["maximum"]
                and lim["used"] / lim["maximum"] >= NEAR_LIMIT]
        self.limits = sorted(near, key=lambda lim: -lim["used"] / lim["maximum"])
        if not self.limits:
            return False
        full = any(lim["used"] >= lim["maximum"] for lim in self.limits)
        self.setStyleSheet(f"color: {RED if full else AMBER}; font-weight: bold;")
        self.setToolTip(tr("Near a limit of the remote:") + "\n" + "\n".join(
            lim["name"] + " - " + tr("{used} of {maximum}", used=lim["used"],
                                     maximum=lim["maximum"]) for lim in self.limits)
            + "\n" + tr("Click for details."))
        return True


class _MiniBar(QWidget):
    def __init__(self, share: float, tone: str):
        super().__init__()
        self.share, self.tone = share, tone
        self.setFixedSize(90, 10)

    def paintEvent(self, event):
        p = QPainter(self)
        c = QColor(self.tone)
        track = QColor(c)
        track.setAlpha(50)
        p.fillRect(self.rect(), track)
        p.fillRect(QRectF(0, 0, self.width() * min(1.0, self.share), self.height()), c)
        p.end()


class SpacePopup(QFrame):
    """What the bar measures, each measure against its safe size, and the counts nearest
    their maximum; one line on where Flash and Export stop."""

    def __init__(self, parent, report, limits: list[dict], model: str):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        lay = QVBoxLayout(self)
        if report is not None:
            self._measures(lay, report, model)
        if limits:
            lay.addSpacing(6)
            lay.addWidget(QLabel("<b>" + tr("Closest to a limit") + "</b>"))
            grid = QGridLayout()
            for row, lim in enumerate(limits[:5]):
                share = lim["used"] / lim["maximum"]
                grid.addWidget(QLabel(lim["name"]), row, 0)
                shown = QLabel(tr("{used} of {maximum}", used=lim["used"], maximum=lim["maximum"]))
                shown.setAlignment(Qt.AlignmentFlag.AlignRight)
                grid.addWidget(shown, row, 1)
                grid.addWidget(_MiniBar(share, RED if share >= 1 else AMBER), row, 2)
            lay.addLayout(grid)

    @staticmethod
    def _measures(lay, report, model: str) -> None:
        from .. import space
        lay.addWidget(QLabel("<b>" + tr("How much of the {model} this configuration takes",
                                        model=model) + "</b>"))
        grid = QGridLayout()
        for row, r in enumerate(sorted(report.readings, key=lambda r: -r.share)):
            grid.addWidget(QLabel(translated(space.LABELS[r.kind])), row, 0)
            value = (f"{space.share_shown(r)}%" if r.counted
                     else space.of_safe(r))
            shown = QLabel(value)
            shown.setAlignment(Qt.AlignmentFlag.AlignRight)
            grid.addWidget(shown, row, 1)
            grid.addWidget(_MiniBar(r.share, colour(r.share)), row, 2)
        lay.addLayout(grid)
        first = report.fullest
        if first.true is None:
            text = tr("Past the safe size, Flash and Export ask before going on; they never stop.")
            if first.edge:
                text += " " + tr("Past about {percent}% the remote stopped working in use when "
                                 "measured.", percent=space.percent(first, first.edge))
            if first.basis == "emulator":
                text += " " + tr("The safe size was found in an emulator, not yet on a real "
                                 "remote.")
        else:
            end = (tr("about {percent}%", percent=space.percent(first, first.true)) if first.counted
                   else space.size(first.true))
            if first.estimated:
                end = space.estimated(end)
            text = tr("Past the safe size, Flash and Export ask before going on; past {end} the "
                      "remote cannot take it, and they stop.", end=end)
        note = QLabel(text)
        note.setWordWrap(True)
        note.setFixedWidth(420)
        lay.addWidget(note)
        # the Flash dialogs' hint, until a view of what takes what replaces it
        hint = QLabel(translated(space.HINTS[first.kind]))
        hint.setWordWrap(True)
        hint.setFixedWidth(420)
        lay.addWidget(hint)

    def show_above(self, anchor: QWidget) -> None:
        self.adjustSize()
        corner = anchor.mapToGlobal(QPoint(anchor.width(), 0))
        self.move(max(0, corner.x() - self.width()), corner.y() - self.height() - 2)
        self.show()
