"""One of the 1100's activity screens as a picture: its side bars down both edges, and
between them its middle - the screen's own fixed places (Play, 7, Disc 1), or the first
page of the activity's favourites or buttons, as the remote shows them.

The editor used to put the side bars and the middle in widgets of their own, squeezed into
a 4:3 box above a list: the side bars covered the middle and its arrows, and a place with
both an icon and a text drew the text over the icon. Here everything is painted by one
widget at the room the tab gives it. A side-bar place draws its icon, or its text, or
the icon with its text small under it - never one over the other - and a place that sends
nothing is drawn dimmed, as the remote dims it.

The tiles' faces are the sheet's own (`screen_sheet.paint_face`), in the theme's roles
(`screen_sheet.colours`); the remote's artwork, its icons and the owner's logos, is drawn
as it is.

A place is clicked to change it (`place_clicked`). A side-bar place is dragged onto
another to swap the two (`swapped`) - by our own mouse tracking, as the sheet drags, not
QDrag. A tile of the middle page, clicked, asks to open the whole sheet at it
(`middle_clicked`). The keyboard walks the places with the arrows, and Enter or Space
clicks one.
"""
from __future__ import annotations

from typing import Callable

from ..qt.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, pyqtSignal
from ..qt.QtGui import QCursor, QFont, QPainter, QPainterPath, QPen, QPixmap, QRegion
from ..qt.QtWidgets import (QApplication, QSizePolicy, QStyle, QStyleOptionFocusRect,
                             QToolTip, QWidget)

from .screen_sheet import HeldTile, accent_pen, colours, paint_face

GAP = 6               # between places, and round the picture's edge
SIDE_MIN, SIDE_MAX = 76, 104    # a side bar's width
FOOT = 20             # the middle page's "Page 1 of 3" line


class ScreenPicture(QWidget):
    """The picture of one screen.

    `face(slot)` gives a place's (text, caption, icon) and whether the remote dims it;
    `tip(slot)` its tooltip. The middle is set with `show_places(rows)` - rows of slot
    names, None where the remote draws nothing - `show_page(entries, grid, describe,
    pages)`, or `show_note(text)`."""

    place_clicked = pyqtSignal(str)
    swapped = pyqtSignal(str, str)
    middle_clicked = pyqtSignal(int)

    def __init__(self, sides: list, face: Callable, tip: Callable, parent=None):
        super().__init__(parent)
        self.left = [slot for slot in sides if slot.startswith("SideBarLeft")]
        self.right = [slot for slot in sides if slot.startswith("SideBarRight")]
        self.face, self.tip = face, tip
        self.middle = ("note", "")
        self.focus = -1                   # the keyboard's place, in `_targets` order
        self.drag = None
        self.held = None
        self._press = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(420, 240)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAccessibleName("Screen picture")

    # - what is shown -------------------------------------------------------------
    def show_places(self, rows: list):
        self.middle = ("places", [list(row) for row in rows])
        self._changed()

    def show_page(self, entries: list, grid: tuple, describe: Callable, pages: int):
        self.middle = ("page", list(entries), tuple(grid), describe, pages)
        self._changed()

    def show_note(self, text: str):
        self.middle = ("note", text)
        self._changed()

    def _changed(self):
        self.focus = min(self.focus, len(self._targets()) - 1)
        self.update()

    def refresh(self):
        self.update()

    # - geometry ------------------------------------------------------------------
    def sizeHint(self):
        # as short as it may be: it grows into the room the page has (Expanding), and
        # a taller wish, asked as the page's height for its width by the editor's scroll
        # area, made the page scroll rather than let the picture give way
        return QSize(640, self.minimumHeight())

    def heightForWidth(self, width):                     # noqa: N802 - Qt's name
        """The height the picture is drawn at for ``width``, at most: it takes less
        where the page has less room. Asked of the layout as height for width, it
        pushed the words under it out of the editor at its opening size on the Mac."""
        return max(240, min(420, int(width * 0.52)))

    def resizeEvent(self, event):                         # noqa: N802 - Qt's name
        super().resizeEvent(event)
        tallest = self.heightForWidth(self.width())
        if self.maximumHeight() != tallest:
            self.setMaximumHeight(tallest)

    def _frame(self) -> QRectF:
        height = min(self.height(), self.heightForWidth(self.width()))
        return QRectF(0.5, 0.5, self.width() - 1, height - 1)

    def _side_width(self) -> float:
        return max(SIDE_MIN, min(SIDE_MAX, self._frame().width() * 0.13))

    def side_rect(self, slot: str) -> QRectF:
        frame = self._frame()
        column = self.left if slot in self.left else self.right
        index = column.index(slot)
        width = self._side_width()
        height = (frame.height() - GAP * (len(column) + 1)) / max(1, len(column))
        x = frame.left() + GAP if column is self.left else frame.right() - GAP - width
        return QRectF(x, frame.top() + GAP + index * (height + GAP), width, height)

    def middle_rect(self) -> QRectF:
        frame = self._frame()
        width = self._side_width()
        return frame.adjusted(width + 2 * GAP, GAP, -(width + 2 * GAP), -GAP)

    def _cells(self) -> list:
        """[(rect, what)] for the middle's places: ("slot", name), ("tile", index) or
        ("free", index) - past the last entry, room only."""
        kind = self.middle[0]
        area = self.middle_rect()
        out = []
        if kind == "places":
            rows = self.middle[1]
            columns = max((len(row) for row in rows), default=1)
            height = (area.height() - GAP * (len(rows) - 1)) / max(1, len(rows))
            width = (area.width() - GAP * (columns - 1)) / max(1, columns)
            # a fixed place is never wider than it is tall by much: the remote's are
            # round or square keys, not bars
            width = min(width, max(height * 1.8, 40))
            left = area.left() + (area.width() - columns * width - (columns - 1) * GAP) / 2
            for r, row in enumerate(rows):
                for c, slot in enumerate(row):
                    if slot:
                        out.append((QRectF(left + c * (width + GAP),
                                           area.top() + r * (height + GAP), width, height),
                                    ("slot", slot)))
        elif kind == "page":
            entries, (columns, rows) = self.middle[1], self.middle[2]
            area = area.adjusted(0, 0, 0, -FOOT)
            width = (area.width() - GAP * (columns - 1)) / columns
            height = (area.height() - GAP * (rows - 1)) / rows
            for index in range(columns * rows):
                rect = QRectF(area.left() + (index % columns) * (width + GAP),
                              area.top() + (index // columns) * (height + GAP), width,
                              height)
                out.append((rect, ("tile" if index < len(entries) else "free", index)))
        return out

    def _targets(self) -> list:
        """Every place that does something when clicked, in reading order: the left
        bar, the middle, the right bar - [(rect, what)]."""
        left = [(self.side_rect(slot), ("slot", slot)) for slot in self.left]
        right = [(self.side_rect(slot), ("slot", slot)) for slot in self.right]
        middle = [cell for cell in self._cells() if cell[1][0] != "free"]
        return left + middle + right

    def menu_point(self, slot: str, width: int):
        """Where a place's menu opens, in screen coordinates: beside the place, never
        over its name - right of it, or left of it for the right-hand bar."""
        rect = next((r for r, what in self._targets() if what == ("slot", slot)), None)
        if rect is None:
            return QCursor.pos()
        rect = rect.toAlignedRect()
        if slot in self.right:
            return self.mapToGlobal(rect.topLeft()) - QPoint(width + GAP, 0)
        return self.mapToGlobal(rect.topRight()) + QPoint(GAP, 0)

    def target_at(self, point) -> tuple | None:
        for rect, what in self._targets():
            if rect.contains(QPointF(point)):
                return what
        return None

    # - painting ------------------------------------------------------------------
    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange,
                            QEvent.Type.ApplicationPaletteChange,
                            QEvent.Type.EnabledChange, QEvent.Type.FontChange):
            self.update()

    def _small(self) -> QFont:
        small = QFont(self.font())
        small.setPointSizeF(max(6.0, self.font().pointSizeF() * 0.85))
        return small

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = colours(self.palette(), self.isEnabled())
        small = self._small()
        frame = self._frame()
        if colour["outlined"]:
            painter.setPen(QPen(colour["border"], 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colour["page"])
        painter.drawRoundedRect(frame, 12, 12)
        for slot in self.left + self.right:
            self._place(painter, self.side_rect(slot), slot, colour, small, side=True)
        kind = self.middle[0]
        if kind == "note":
            painter.setFont(self.font())
            painter.setPen(colour["page_text"])
            painter.drawText(self.middle_rect().adjusted(GAP, GAP, -GAP, -GAP),
                             int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                             self.middle[1])
        for rect, (what, key) in self._cells():
            if what == "slot":
                self._place(painter, rect, key, colour, small)
            elif what == "tile":
                entries, describe = self.middle[1], self.middle[3]
                entry = entries[key]
                painter.save()
                if entry is None:
                    painter.setPen(QPen(colour["free"], 1.2, Qt.PenStyle.DashLine))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)
                    font = QFont(small)
                    font.setItalic(True)
                    painter.setFont(font)
                    painter.setPen(colour["page_text"])
                    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "empty place")
                else:
                    painter.setPen(QPen(colour["border"], 1))
                    painter.setBrush(colour["tile"])
                    painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
                    paint_face(painter, rect, describe(entry), colour, self.font(), small)
                painter.restore()
            else:
                painter.setPen(QPen(colour["free"], 1, Qt.PenStyle.DotLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        if kind == "page":
            pages = self.middle[4]
            area = self.middle_rect()
            painter.setFont(self.font())
            painter.setPen(colour["page_text"])
            painter.drawText(QRectF(area.left(), area.bottom() - FOOT + 2, area.width(),
                                    FOOT - 2), Qt.AlignmentFlag.AlignCenter,
                             f"Page 1 of {pages}")
        self._marks(painter, colour)
        painter.end()

    def _place(self, painter: QPainter, rect: QRectF, slot: str, colour: dict,
               small: QFont, side: bool = False):
        text, caption, icon, dim = self.face(slot)
        painter.save()
        if self.drag is not None and self.drag["source"] == slot:
            painter.setPen(QPen(colour["free"], 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)
            painter.restore()
            return
        if dim:
            painter.setPen(QPen(colour["free"], 1, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        else:
            painter.setPen(QPen(colour["border"], 1))
            painter.setBrush(colour["tile"])
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        paint_face(painter, rect, (text, caption, icon), colour, self.font(), small,
                   quiet=dim, icon_caption=side)
        painter.restore()

    def _marks(self, painter: QPainter, colour: dict):
        """The keyboard's place, and where a held side-bar place would go."""
        targets = self._targets()
        if self.hasFocus() and 0 <= self.focus < len(targets) and self.drag is None:
            option = QStyleOptionFocusRect()
            option.initFrom(self)
            option.rect = targets[self.focus][0].adjusted(-3, -3, 3, 3).toRect()
            option.backgroundColor = colour["page"]
            self.style().drawPrimitive(QStyle.PrimitiveElement.PE_FrameFocusRect, option,
                                       painter, self)
        if self.drag is not None and self.drag["target"] is not None:
            rect = self.side_rect(self.drag["target"])
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for pen in accent_pen(painter, colour, colour["tile"], 3, Qt.PenStyle.DashLine):
                painter.setPen(pen)
                painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 6, 6)

    # - the held side-bar place -----------------------------------------------------
    def _held_picture(self, slot: str) -> tuple:
        rect = self.side_rect(slot)
        ratio = self.devicePixelRatioF()
        margin = 10
        picture = QPixmap(round((rect.width() + 2 * margin) * ratio),
                          round((rect.height() + 2 * margin) * ratio))
        picture.setDevicePixelRatio(ratio)
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = colours(self.palette())
        tile = QRectF(margin, margin, rect.width(), rect.height())
        painter.setBrush(colour["tile"])
        for pen in accent_pen(painter, colour, colour["tile"], 2):
            painter.setPen(pen)
            painter.drawRoundedRect(tile, 6, 6)
        text, caption, icon, dim = self.face(slot)
        paint_face(painter, tile, (text, caption, icon), colour, self.font(), self._small(),
                   quiet=dim, icon_caption=True)
        painter.end()
        # the window's mask: the tile's own rounded outline, so no square corner shows
        outline = QPainterPath()
        outline.addRoundedRect(tile.adjusted(-1.5, -1.5, 1.5, 1.5), 7, 7)
        shape = QRegion(outline.toFillPolygon().toPolygon())
        return picture, shape

    def _begin_drag(self, slot: str):
        picture, shape = self._held_picture(slot)
        self.drag = {"source": slot, "target": None, "picture": picture, "shape": shape}
        if self.held is None:
            self.held = HeldTile()
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
        self.setFocus()
        self.update()

    def _follow(self, global_point):
        drag = self.drag
        point = self.mapFromGlobal(global_point.toPoint())
        what = self.target_at(point)
        drag["target"] = what[1] if what and what[0] == "slot" and \
            what[1] in self.left + self.right and what[1] != drag["source"] else None
        self.held.show_at(drag["picture"], global_point, drag["shape"])
        self.update()

    def _end_drag(self):
        drag, self.drag = self.drag, None
        if drag is not None:
            QApplication.restoreOverrideCursor()
            if self.held is not None:
                self.held.hide()
            self.update()
        return drag

    # - input -----------------------------------------------------------------------
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            what = self.target_at(event.position())
            self._press = (event.position(), what) if what else None
            if what:
                self.focus = self._targets().index(
                    next(t for t in self._targets() if t[1] == what))
                self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        press = self._press
        if self.drag is None and press is not None and press[1][0] == "slot" and \
                press[1][1] in self.left + self.right and \
                event.buttons() & Qt.MouseButton.LeftButton and \
                (event.position() - press[0]).manhattanLength() >= \
                QApplication.startDragDistance():
            self._begin_drag(press[1][1])
        if self.drag is not None:
            self._follow(event.globalPosition())
        else:
            what = self.target_at(event.position())
            self.setCursor(Qt.CursorShape.PointingHandCursor if what
                           else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        press, self._press = self._press, None
        if event.button() == Qt.MouseButton.LeftButton:
            if self.drag is not None:
                self._follow(event.globalPosition())
                drag = self._end_drag()
                if drag["target"] is not None:
                    self.swapped.emit(drag["source"], drag["target"])
            elif press is not None and self.target_at(event.position()) == press[1]:
                self._click(press[1])
        super().mouseReleaseEvent(event)

    def _click(self, what):
        kind, key = what
        if kind == "slot":
            self.place_clicked.emit(key)
        elif kind == "tile":
            self.middle_clicked.emit(key)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if self.focus < 0 and self._targets():
            self.focus = 0
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()

    def keyPressEvent(self, event):
        if self.drag is not None:
            if event.key() == Qt.Key.Key_Escape:
                self._end_drag()
            return
        targets = self._targets()
        key = event.key()
        if not targets:
            return super().keyPressEvent(event)
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            here = targets[max(self.focus, 0)][0].center()
            dx, dy = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                      Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}[key]
            best, score = None, None
            for index, (rect, _what) in enumerate(targets):
                delta = rect.center() - here
                along = delta.x() * dx + delta.y() * dy
                if along <= 1:
                    continue
                across = abs(delta.y()) if dx else abs(delta.x())
                value = along + 2 * across
                if score is None or value < score:
                    best, score = index, value
            if best is not None:
                self.focus = best
                self.update()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and \
                0 <= self.focus < len(targets):
            self._click(targets[self.focus][1])
            return
        super().keyPressEvent(event)

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            what = self.target_at(event.pos())
            text = ""
            if what and what[0] == "slot":
                text = self.tip(what[1])
            elif what and what[0] == "tile":
                text = "Click to edit every page"
            if text:
                QToolTip.showText(event.globalPos(), text, self)
            else:
                QToolTip.hideText()
                event.ignore()
            return True
        return super().event(event)

    def place_names(self) -> list:
        """The places as they are laid out, for tests and screen readers."""
        return [what for _rect, what in self._targets()]

