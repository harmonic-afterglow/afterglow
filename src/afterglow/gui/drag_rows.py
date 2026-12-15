"""Reorder a list or a table by dragging its rows by their grip.

Order is something people see - devices and activities in the remote's lists, startup
steps in the order they run, buttons on a screen - and moving a row three places with
Up and Down buttons was three clicks and a squint; the device and activity lists had no
way at all. Qt's own drag and drop moves items but loses whatever widgets sit in the
rows (a combo box, a key button, a whole card), so this does the dragging itself: it
says which row went where, and the owner reorders its own data and redraws.

Each row shows a grip where dragging starts - `grip_icon()` in a table's row header,
`Grip` on a card. A row can be dragged from anywhere that does not take the mouse itself.
Both are drawn when they are painted, in `grip_colour` of the palette then in use: a
grey baked in once (the Mid role, or a fixed one) was near-black on a dark theme.
"""
from __future__ import annotations

from typing import Callable

from ..qt.QtCore import QByteArray, QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, pyqtSlot
from ..qt.QtGui import (QColor, QCursor, QGuiApplication, QIcon, QIconEngine, QPainter,
                        QPalette, QPixmap)
from ..qt.QtWidgets import (QAbstractItemView, QApplication, QFrame, QSizePolicy,
                             QTableWidget, QTableWidgetItem, QWidget)

EDGE = 18             # how near the top or bottom a drag scrolls the view


# how far a grip's colour goes from the background toward the text; a little further
# under the row hover, so it stands out there too
GRIP_SHARE, GRIP_HOVER_SHARE = 0.5, 0.7
GRIP_CONTRAST = 3.0          # WCAG 1.4.11, a graphic against what is behind it


def _luminance(colour: QColor) -> float:
    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    return (0.2126 * channel(colour.red()) + 0.7152 * channel(colour.green())
            + 0.0722 * channel(colour.blue()))


def contrast(one: QColor, other: QColor) -> float:
    light, dark = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def grip_colour(palette: QPalette, strong: bool = False) -> QColor:
    """A muted text colour: the palette's Text blended toward its Base, never so far
    that it stops standing out against Base (GRIP_CONTRAST). `strong` for a row under
    the pointer."""
    base = palette.color(QPalette.ColorRole.Base)
    text = palette.color(QPalette.ColorRole.Text)
    share = GRIP_HOVER_SHARE if strong else GRIP_SHARE
    while True:
        colour = QColor(*(round(b + (t - b) * share) for b, t in (
            (base.red(), text.red()), (base.green(), text.green()),
            (base.blue(), text.blue()))))
        if share >= 1 or contrast(colour, base) >= GRIP_CONTRAST:
            return colour
        share = min(1.0, share + 0.05)


def _dots(painter: QPainter, rect: QRectF, colour: QColor) -> None:
    """Six dots, two across and three down: the mark people know means "drag me"."""
    size = min(rect.width(), rect.height())
    x0, y0 = rect.x() + (rect.width() - size) / 2, rect.y() + (rect.height() - size) / 2
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(colour)
    dot = size / 8
    for column in (size * 0.36, size * 0.64):
        for row in (size * 0.25, size * 0.5, size * 0.75):
            painter.drawEllipse(QRectF(x0 + column - dot / 2 - 0.5, y0 + row - dot / 2,
                                       dot, dot))


class _GripEngine(QIconEngine):
    """The row-header grip, drawn in the application's palette whenever it is painted,
    so a theme changed while the window is open is followed."""

    def paint(self, painter, rect, mode, state):
        _dots(painter, QRectF(rect), grip_colour(QGuiApplication.palette()))

    def pixmap(self, size: QSize, mode, state) -> QPixmap:
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, QRect(0, 0, size.width(), size.height()), mode, state)
        painter.end()
        return pixmap

    def clone(self):
        return _GripEngine()


def grip_icon() -> QIcon:
    return QIcon(_GripEngine())


class Grip(QWidget):
    """The grip on a card or beside a button: the drag_indicator symbol, painted in
    `grip_colour` of the widget's palette each time, stronger while the row it sits in
    (an ancestor with a true `hovered`) is under the pointer."""

    def __init__(self, size: int = 18, parent=None):
        super().__init__(parent)
        self.size = size
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def sizeHint(self):
        return QSize(self.size + 2, self.size)

    def hovered(self) -> bool:
        widget = self.parentWidget()
        while widget is not None:
            if getattr(widget, "hovered", False) is True:
                return True
            widget = widget.parentWidget()
        return False

    def colour(self) -> QColor:
        return grip_colour(self.palette(), self.hovered())

    def paintEvent(self, _event):
        from ..qt.QtSvg import QSvgRenderer
        from .symbols import svg
        renderer = QSvgRenderer(QByteArray(svg("drag_indicator", self.colour().name())))
        side = min(self.size, self.width(), self.height())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF((self.width() - side) / 2,
                                        (self.height() - side) / 2, side, side))
        painter.end()


class RowDragger(QObject):
    """Lets `view`'s rows be dragged into a new order; `moved(from_row, to_row)` is
    called once a row is dropped somewhere else, `to_row` counted after it has left."""

    def __init__(self, view: QAbstractItemView, moved: Callable[[int, int], None],
                 movable: Callable[[int], bool] | None = None):
        super().__init__(view)
        self.view = view
        self.moved = moved
        self.movable = movable or (lambda _row: True)
        self._start = None
        self._row = None
        self._dragging = False
        self._line = QFrame(view.viewport())
        self._line.setFixedHeight(2)
        self._line.setStyleSheet("background: palette(highlight);")
        self._line.hide()
        view.viewport().installEventFilter(self)
        if isinstance(view, QTableWidget):
            header = view.verticalHeader()
            header.viewport().installEventFilter(self)
            header.setCursor(Qt.CursorShape.OpenHandCursor)
            header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
            # After the insert has finished: changing header items while the model is
            # still inserting the row aborts Qt.
            # A method of this object, not a lambda: Qt drops the connection when the
            # view and this go, rather than call into a deleted table later.
            view.model().rowsInserted.connect(self._rows_inserted,
                                              Qt.ConnectionType.QueuedConnection)
            self.refresh_grips()

    @pyqtSlot()
    def _rows_inserted(self):
        self.refresh_grips()

    def refresh_grips(self):
        """A grip in every row header instead of the row's number."""
        icon, none = grip_icon(), QIcon()
        for row in range(self.view.rowCount()):
            item = self.view.verticalHeaderItem(row)
            if item is None or item.text():
                item = QTableWidgetItem("")
                self.view.setVerticalHeaderItem(row, item)
            item.setIcon(icon if self.movable(row) else none)

    def _rows(self) -> int:
        return self.view.model().rowCount()

    def _row_at(self, y) -> int:
        index = self.view.indexAt(QPoint(4, int(y)))
        return index.row() if index.isValid() else -1

    def _gap(self, y) -> tuple[int, int]:
        """The gap a drop at height `y` lands in, and where to draw it."""
        row = self._row_at(y)
        if row < 0:
            last = self._rows() - 1
            if last < 0:
                return 0, 0
            first = self.view.visualRect(self.view.model().index(0, 0))
            if y < first.top():
                return 0, first.top()
            bottom = self.view.visualRect(self.view.model().index(last, 0)).bottom()
            return self._rows(), bottom
        rect = self.view.visualRect(self.view.model().index(row, 0))
        if y < rect.center().y():
            return row, rect.top()
        return row + 1, rect.bottom()

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress and \
                event.button() == Qt.MouseButton.LeftButton:
            row = self._row_at(event.position().y())
            if row >= 0 and self.movable(row):
                self._start, self._row = event.position(), row
            return False
        if kind == QEvent.Type.MouseMove and self._row is not None and \
                event.buttons() & Qt.MouseButton.LeftButton:
            y = event.position().y()
            if not self._dragging:
                if (event.position() - self._start).manhattanLength() < \
                        QApplication.startDragDistance():
                    return False
                self._dragging = True
                QApplication.setOverrideCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            self._scroll(y)
            _gap, at = self._gap(y)
            self._line.setGeometry(0, max(0, at - 1), self.view.viewport().width(), 2)
            self._line.show()
            self._line.raise_()
            return True
        if kind == QEvent.Type.MouseButtonRelease and self._row is not None:
            dragged, row = self._dragging, self._row
            self._finish()
            if dragged:
                gap, _at = self._gap(event.position().y())
                target = gap - 1 if gap > row else gap
                if target != row and 0 <= target < self._rows():
                    self.moved(row, target)
                return True
        return False

    def _scroll(self, y):
        bar = self.view.verticalScrollBar()
        if y < EDGE:
            bar.setValue(bar.value() - bar.singleStep())
        elif y > self.view.viewport().height() - EDGE:
            bar.setValue(bar.value() + bar.singleStep())

    def _finish(self):
        if self._dragging:
            QApplication.restoreOverrideCursor()
        self._dragging = False
        self._start = self._row = None
        self._line.hide()


def moved_list(items: list, from_row: int, to_row: int) -> list:
    """`items` with the one at `from_row` moved to `to_row`."""
    items = list(items)
    items.insert(to_row, items.pop(from_row))
    return items


def move_table_row(table: QTableWidget, from_row: int, to_row: int) -> None:
    """Move a table row whose cells are all items - no widgets in it - and select it."""
    items = [table.takeItem(from_row, column) for column in range(table.columnCount())]
    table.removeRow(from_row)
    table.insertRow(to_row)
    for column, item in enumerate(items):
        if item is not None:
            table.setItem(to_row, column, item)
    table.selectRow(to_row)
