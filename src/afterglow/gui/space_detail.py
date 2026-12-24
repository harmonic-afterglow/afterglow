"""What takes the space: a list and a picture of the same parts, linked (space_detail.py).

Opened by clicking the space bar, for a remote whose builds can be split. Each measure the
bar shows is a tab (the 900's and 1100's memory and file sizes):

- the **list** has every part, largest first, with a bar against the largest beside it
  (the header keeps the relation to the safe size); a device
  or activity opens to what it is made of. Fixed, Shared, Free and the rows that belong
  to no one are in it, so it adds up to the bar;
- the **picture** (a treemap) shows only what the owner made and can change: the devices
  and activities, each with its parts inside, and Shared as a group of its own. Fixed and
  free space are left out, and the header says how much that is.

Hovering or selecting in one shows the same part in the other; clicking a cell opens its
owner in both, with a way back; a double-click (or Enter in the list) opens the device's
or activity's editor. Nothing here removes anything.

Drawn with QPainter from the palette, so it follows light and dark and every platform's
style; no style sheets.
"""
from __future__ import annotations

import math

from ..i18n import later, listed, tr, translated, trn
from ..qt.QtCore import QPointF, QRectF, Qt, pyqtSignal
from ..qt.QtGui import QColor, QFont, QFontMetrics, QPainter, QPalette, QPen
from ..qt.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel,
                             QProgressBar, QPushButton, QSplitter, QSplitterHandle,
                             QStackedWidget, QStyledItemDelegate, QTabWidget, QToolTip,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)
from .. import space, space_detail as sd
from .space_meter import Stoppable

TITLE = later("What takes the space")
RESPLIT_MS = 800                  # after an edit, the window splits again once they pause
PICTURE_MIN_WIDTH = 620           # below this the picture is hidden; the list stays
FLAGGED = 3                       # over the safe size: the largest owners flagged
FLAG = later("largest - remove first")
PART_ROLE = Qt.ItemDataRole.UserRole + 1
TAB_NAMES = {"image": later("Space on the remote"), "memory": later("Memory"),
             "zip": later("File size"),
             "unpacked": later("Files on the remote")}


# --- words ----------------------------------------------------------------------------

def amount(b: sd.Breakdown, n: int) -> str:
    """A part's size in its measure's unit: bytes, or percent of the safe count. Never
    read as the safe limit when it is not (space.size): the room still free of a nearly
    empty measure is just under it."""
    if b.counted:
        share = 100 * n / b.safe
        if 0 < share < 0.1:
            return "<0.1%"
        if n < b.safe and f"{share:.1f}" == "100.0":
            return "99.9%"
        return f"{share:.1f}%"
    if n < 1000:
        return trn("{n:,} byte", "{n:,} bytes", n)
    if n < 10_000:
        return f"{n / 1000:.1f} KB"
    return space.size(n, limit=b.safe)


HEADINGS = {"image": later("Space on the {model}"),
            "memory": later("Memory the {model} needs to load it"),
            "zip": later("Size of the file sent to the {model}"),
            "unpacked": later("Space its files take on the {model}")}


def heading(b: sd.Breakdown, model: str) -> str:
    """The bar's own sentence for this measure."""
    label = translated(HEADINGS.get(b.measure, "{model}"), model=model)
    reading = space.Reading(b.measure, b.used, b.safe, b.true)
    if b.counted:          # rounded as the bar and the Flash dialog round it
        share = space.share_shown(reading)
        # tr: {label} is "Space on the ...", "Memory the ... needs to load it" and the like
        line = tr("{label}: {share}% of what it is known to handle", label=label, share=share)
    else:
        # written as the bar writes it, so the two say the same number the same way
        line = tr("{label}: {of_safe} known to be safe", label=label,
                  of_safe=space.of_safe(reading))
    if b.used > b.safe:
        line += " - " + tr("over by {amount}", amount=space.amount(reading, b.used - b.safe))
    if b.true is not None and b.used > b.true:
        # one base: a count is said in % of the safe count throughout, so the limit is
        # given as such, never as a second difference beside "over by"
        # its own line: one long sentence ran to the window's edge (Windows, macOS)
        if b.counted:
            line += "\n" + tr("It is past the remote's limit, about {percent}% of the same count, "
                              "so it cannot be written until it is under that.",
                              percent=space.percent(reading, b.true))
        else:
            line += "\n" + tr("It is past the remote's limit of {limit}, so it cannot be written: "
                              "remove at least {amount} to make it fit.", limit=amount(b, b.true),
                              amount=space.amount(reading, b.used - b.true))
    if b.counted and b.unit:            # the count itself, under the percentage
        line += "\n" + tr("{used} of {safe} {unit}", used=f"{b.used:,}", safe=f"{b.safe:,}",
                          unit=translated(b.unit))
    return line


def left_out(b: sd.Breakdown) -> str:
    """What the picture does not show, said in the header."""
    fixed = sum(p.size for p in b.parts if p.kind == sd.FIXED)
    other = sum(p.size for p in b.parts if p.kind == sd.OTHER)
    # tr: put into "Not shown in the picture: ... and ..."
    said = []
    if fixed:
        said.append(tr("{amount} every configuration carries", amount=amount(b, fixed)))
    if other:
        said.append(tr("{amount} that belongs to no one device or activity",
                       amount=amount(b, other)))
    if not said:
        return ""
    return tr("Not shown in the picture: {parts}.", parts=listed(said))


def tooltip(part: sd.Part, b: sd.Breakdown, owner: sd.Part | None = None) -> str:
    """What a part is, as the list and the picture say it on hover; `owner`, the
    top-level part it is in."""
    lines = [part.name if owner is None or owner is part else f"{part.name} - {owner.name}"]
    if b.counted:
        lines.append(tr("{amount} of the safe count ({size} of {safe})",
                        amount=amount(b, part.size), size=f'{part.size:,}', safe=f'{b.safe:,}'))
    else:
        share = 100 * part.size / b.safe
        lines.append(tr("{amount} - {share}% of the safe size", amount=amount(b, part.size),
                        share='<0.1' if 0 < share < 0.1 else f'{share:.1f}'))
    if part.pictures and part.kind != sd.FREE:
        if b.counted:
            lines.append(tr("Its pictures' names: {amount} of it. The pictures themselves count in "
                            "the file sizes.", amount=amount(b, part.pictures)))
        elif part.pictures == part.size:
            lines.append(tr("A picture."))
        else:
            lines.append(tr("Pictures: {amount} of it.", amount=amount(b, part.pictures)))
    if part.users:
        lines.append(tr("Used by {names}.", names=", ".join(part.users)))
    if part.also_shared:
        total = sum(n for n, _others in part.also_shared)
        others = sorted({o for _n, names in part.also_shared for o in names})
        named = ", ".join(others[:3])
        if len(others) > 3:
            named = trn("{names} and {n} more", len(others) - 3, names=named)
        lines.append(tr("Also uses {amount} shared with {named}, counted in Shared, not here.",
                        amount=amount(b, total), named=named))
    if part.note:
        lines.append(part.note)
    if part.kind in sd.OWNED:
        lines.append(tr("Click to see what it is made of. Double-click to edit it."))
    elif owner is not None and owner.kind in sd.OWNED:
        lines.append(tr("Double-click to edit {name}.", name=owner.name))
    return "\n".join(lines)


def as_tip(text: str) -> str:
    """A tooltip that is never read as markup: Qt guesses rich text from a name such as
    "<b>", so the text is escaped and handed over as rich text on purpose."""
    from html import escape
    return "<qt>" + escape(text, quote=False).replace("\n", "<br>") + "</qt>"


def flagged(b: sd.Breakdown) -> set:
    """Over the safe size: the largest devices and activities, by identity."""
    if b.used <= b.safe:
        return set()
    owned = sorted((p for p in b.parts if p.kind in sd.OWNED), key=lambda p: -p.size)
    return {id(p) for p in owned[:FLAGGED]}


# --- colours --------------------------------------------------------------------------

SATURATION = 150          # of 255: a native accent at full saturation turns neon


def colours(palette: QPalette | None = None) -> dict:
    """A colour per kind of part, from the application palette's highlight: devices in
    it, activities and shared things a turn round the colour wheel. The application's,
    not a widget's: an item view's highlight can be another colour in some styles.
    Saturation is capped: macOS's accent is fully saturated, which made the turned
    colours neon green and magenta. The names on them are black or white by contrast
    (text_on), which reads at 4.58:1 or more on any colour."""
    if palette is None:
        from ..qt.QtWidgets import QApplication
        palette = QApplication.palette()
    base = palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.Highlight)
    hue, sat, light, _a = base.getHsl()
    if hue < 0 or sat < 60:                # a grey highlight: a blue of the same light
        hue, sat = 210, 160
    sat = min(sat, SATURATION)
    dark = palette.color(QPalette.ColorRole.Window).lightness() < 128
    light = max(70, min(150 if dark else 140, light))

    def turn(degrees):
        return QColor.fromHsl((hue + degrees) % 360, sat, light)
    return {sd.DEVICE: turn(0), sd.ACTIVITY: turn(-80), sd.SHARED: turn(70),
            sd.FIXED: palette.color(QPalette.ColorRole.Mid),
            sd.OTHER: palette.color(QPalette.ColorRole.Mid),
            sd.FREE: palette.color(QPalette.ColorRole.Base),
            "warn": QColor("#ef5350") if dark else QColor("#c62828")}


def _linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(c: QColor) -> float:
    return (0.2126 * _linear(c.redF()) + 0.7152 * _linear(c.greenF())
            + 0.0722 * _linear(c.blueF()))


def contrast(a: QColor, b: QColor) -> float:
    """WCAG's contrast ratio, 1 to 21."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def shade(colour: QColor, palette: QPalette, step: int) -> QColor:
    """A part inside an owner: its owner's colour, nearer the window's for each level."""
    window = palette.color(QPalette.ColorRole.Window)
    t = min(0.6, 0.28 * step)
    return QColor(round(colour.red() + (window.red() - colour.red()) * t),
                  round(colour.green() + (window.green() - colour.green()) * t),
                  round(colour.blue() + (window.blue() - colour.blue()) * t))


def text_on(colour: QColor) -> QColor:
    """Black or white, whichever reads better on `colour`."""
    black, white = QColor("black"), QColor("white")
    return black if contrast(black, colour) >= contrast(white, colour) else white


# --- the treemap ----------------------------------------------------------------------

def squarify(sizes: list, rect: QRectF) -> list:
    """Rectangles for `sizes` (largest first) filling `rect`, each as square as the rest
    allow (Bruls, Huizing and van Wijk's squarified layout)."""
    total = sum(sizes)
    if total <= 0 or rect.width() <= 0 or rect.height() <= 0:
        return [QRectF() for _ in sizes]
    scale = rect.width() * rect.height() / total
    areas = [s * scale for s in sizes]
    out: list = [None] * len(sizes)
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    i = 0

    def worst(row, side):
        s = sum(row)
        if s <= 0 or side <= 0:
            return math.inf
        return max(max(side * side * a / (s * s), (s * s) / (side * side * a))
                   for a in row if a > 0) if any(a > 0 for a in row) else math.inf
    while i < len(areas):
        side = min(w, h)
        row = [areas[i]]
        j = i + 1
        while j < len(areas) and worst(row + [areas[j]], side) <= worst(row, side):
            row.append(areas[j])
            j += 1
        s = sum(row)
        if w >= h:                      # a column on the left
            col = s / h if h else 0
            yy = y
            for k, a in enumerate(row):
                hh = a / col if col else 0
                out[i + k] = QRectF(x, yy, col, hh)
                yy += hh
            x, w = x + col, w - col
        else:                           # a row on top
            rh = s / w if w else 0
            xx = x
            for k, a in enumerate(row):
                ww = a / rh if rh else 0
                out[i + k] = QRectF(xx, y, ww, rh)
                xx += ww
            y, h = y + rh, h - rh
        i = j
    return out


class Treemap(QWidget):
    """The parts the owner made, as rectangles by size; the parts of each inside it."""

    hovered = pyqtSignal(object)        # Part or None
    clicked = pyqtSignal(object)
    activated = pyqtSignal(object)      # double-click

    HEADER = 18                         # an owner's name strip above its parts
    LABEL_MIN = (46, 16)                # a cell smaller than this has no label

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(200, 160)
        self.breakdown = None
        self.parts: list = []
        self.flags: set = set()
        self.cells: list = []           # (rect, part, depth), outer first
        self.selected = None
        self.hover = None
        self.empty_text = ""
        self.kind, self.depth, self.path_owner = None, 0, None

    def show_parts(self, breakdown, parts, flags=frozenset(), empty_text="", kind=None,
                   depth=0, owner=None):
        """`kind`: the owner's, when the parts are an owner's opened (`depth` levels
        down); else each part's own."""
        self.breakdown, self.parts, self.flags = breakdown, list(parts), set(flags)
        self.kind, self.depth = kind, depth
        self.path_owner = owner
        self.empty_text = empty_text
        self.selected = self.hover = None
        self._layout()
        self.update()

    def set_selected(self, part):
        self.selected = part
        self.update()

    def set_hover(self, part):
        if part is not self.hover:
            self.hover = part
            self.update()

    def cell_of(self, part):
        for rect, p, _depth in self.cells:
            if p is part:
                return rect
        return None

    def resizeEvent(self, event):
        self._layout()
        super().resizeEvent(event)

    def _layout(self):
        self.cells = []
        parts = [p for p in self.parts if p.size > 0]
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        for rect, part in zip(squarify([p.size for p in parts], area), parts):
            self.cells.append((rect, part, 0))
            inner = rect.adjusted(2, self.HEADER, -2, -2)
            kids = [c for c in part.children if c.size > 0]
            if kids and inner.width() > 24 and inner.height() > 18:
                for r, c in zip(squarify([c.size for c in kids], inner), kids):
                    self.cells.append((r, c, 1))

    def part_at(self, point):
        found = None
        for rect, part, _depth in self.cells:
            if rect.contains(QPointF(point)):
                found = part              # the innermost: children come after
        return found

    def owner_of(self, part):
        """The top-level part a cell belongs to."""
        for rect, p, depth in self.cells:
            if depth == 0 and (p is part or any(c is part for c in p.children)):
                return p
        return None

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        palette = self.palette()
        colour = colours()
        painter.fillRect(self.rect(), palette.color(QPalette.ColorRole.Base))
        if not self.cells:
            painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(QRectF(self.rect()).adjusted(12, 12, -12, -12),
                             int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                             self.empty_text)
            return
        metrics = QFontMetrics(self.font())
        owners = {}
        for rect, part, depth in self.cells:
            if depth == 0:
                owners[id(part)] = part
                base = colour.get(self.kind or part.kind, colour[sd.DEVICE])
            else:
                parent = self.owner_of(part)
                base = colour.get(self.kind or (parent.kind if parent else sd.DEVICE),
                                  colour[sd.DEVICE])
            fill = shade(base, palette, self.depth + depth) if self.depth + depth \
                else base
            if part is self.hover:
                fill = fill.lighter(118)
            painter.fillRect(rect, fill)
            painter.setPen(QPen(palette.color(QPalette.ColorRole.Base), 1))
            painter.drawRect(rect)
            if rect.width() >= self.LABEL_MIN[0] and rect.height() >= self.LABEL_MIN[1]:
                painter.setPen(text_on(fill))
                label_rect = rect.adjusted(4, 1, -3, 0)
                if depth == 0:
                    label_rect.setHeight(self.HEADER - 2)
                text = metrics.elidedText(f"{part.name}  {amount(self.breakdown, part.size)}",
                                          Qt.TextElideMode.ElideRight,
                                          int(label_rect.width()))
                if text.endswith("…"):          # Qt's ellipsis: ASCII instead
                    text = text[:-1].rstrip() + "..."
                if depth == 1 or len(text) > 4:
                    painter.drawText(label_rect, int(Qt.AlignmentFlag.AlignLeft
                                                     | Qt.AlignmentFlag.AlignTop), text)
        # flagged owners, then the selection, drawn over everything
        for rect, part, depth in self.cells:
            if depth == 0 and id(part) in self.flags:
                painter.setPen(QPen(colour["warn"], 3))
                painter.drawRect(rect.adjusted(1.5, 1.5, -1.5, -1.5))
        if self.selected is not None:
            rect = self.cell_of(self.selected)
            if rect is not None:
                painter.setPen(QPen(palette.color(QPalette.ColorRole.Text), 2,
                                    Qt.PenStyle.SolidLine))
                painter.drawRect(rect.adjusted(1, 1, -1, -1))
                painter.setPen(QPen(palette.color(QPalette.ColorRole.Base), 1,
                                    Qt.PenStyle.DashLine))
                painter.drawRect(rect.adjusted(1, 1, -1, -1))

    def mouseMoveEvent(self, event):
        part = self.part_at(event.position())
        if part is not self.hover:
            self.set_hover(part)
            self.hovered.emit(part)
        if part is not None:
            owner = self.path_owner or self.owner_of(part)
            QToolTip.showText(event.globalPosition().toPoint(),
                              as_tip(tooltip(part, self.breakdown, owner)), self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, event):
        self.set_hover(None)
        self.hovered.emit(None)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            part = self.part_at(event.position())
            if part is not None:
                self.clicked.emit(part)

    def mouseDoubleClickEvent(self, event):
        part = self.part_at(event.position())
        if part is not None:
            self.activated.emit(part)


# --- the list -------------------------------------------------------------------------

UNOWNED = (sd.FIXED, sd.OTHER, sd.FREE)


def scales(parts: list) -> dict:
    """{id(part): the size its bar is drawn against}: the largest of its siblings, so
    the largest is a full bar. At the top only the owners' and Shared set the scale;
    Fixed, Free and the rows no one owns are drawn on it, capped at full."""
    out = {}

    def level(siblings, top):
        ruling = [p.size for p in siblings if not top or p.kind not in UNOWNED]
        largest = max(ruling or [p.size for p in siblings] or [0])
        for p in siblings:
            out[id(p)] = largest
            level(p.children, False)
    level(parts, True)
    return out


class _Delegate(QStyledItemDelegate):
    """Paints the hovered part's row and the bar column from the palette."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.hover = None

    def paint(self, painter, option, index):
        part = index.siblingAtColumn(0).data(PART_ROLE)
        if part is not None and part is self.hover:
            colour = option.palette.color(QPalette.ColorRole.Highlight)
            colour.setAlpha(60)
            painter.fillRect(option.rect, colour)
        if index.column() != 2 or part is None:
            super().paint(painter, option, index)
            return
        palette = option.palette
        track = QRectF(option.rect).adjusted(4, 5, -4, -5)
        painter.save()
        painter.setPen(QPen(palette.color(QPalette.ColorRole.Mid), 1))
        painter.drawRect(track)
        share = self.view.compared(part)
        if share > 0:
            fill = QRectF(track.x(), track.y(), max(1.0, track.width() * share),
                          track.height())
            kind = self.view.kind_of(part)
            grey = part.kind in UNOWNED      # Fixed, Free, no one's: grey, capped
            painter.fillRect(fill, palette.color(QPalette.ColorRole.Mid) if grey
                             else colours().get(kind, palette.color(
                                 QPalette.ColorRole.Mid)))
        painter.restore()


class PartList(QTreeWidget):
    """Every part, largest first; a device or activity opens to its parts."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(4)
        self.setHeaderLabels([tr("What"), tr("Size"), tr("Compared"), ""])
        self.headerItem().setToolTip(2, tr("Each bar against the largest beside it: the largest is "
                                           "a full bar."))
        self.setMouseTracking(True)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.delegate = _Delegate(self)
        self.setItemDelegate(self.delegate)
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(2, 90)
        self.breakdown = None
        self.scale: dict = {}           # id(part) -> the size its bar is drawn against
        self.items: dict = {}           # id(part) -> item
        self.owner: dict = {}           # id(part) -> its top-level part

    def show_breakdown(self, b, flags):
        self.clear()
        self.breakdown, self.items, self.owner = b, {}, {}
        self.scale = scales(b.parts)
        bold = QFont(self.font())
        bold.setBold(True)

        def add(parent, part, top):
            item = QTreeWidgetItem(parent, [part.name, amount(b, part.size), "",
                                            translated(FLAG) if id(part) in flags else ""])
            item.setData(0, PART_ROLE, part)
            item.setTextAlignment(1, int(Qt.AlignmentFlag.AlignRight
                                         | Qt.AlignmentFlag.AlignVCenter))
            tip = as_tip(tooltip(part, b, top))
            for column in range(4):
                item.setToolTip(column, tip)
            if id(part) in flags:
                for column in (0, 3):
                    item.setFont(column, bold)
            self.items[id(part)] = item
            self.owner[id(part)] = top
            for child in part.children:
                add(item, child, top)
            return item
        for part in b.parts:
            add(self, part, part)
        # the last column holds only the "largest - remove first" marks: none, no column
        self.setColumnHidden(3, not flags)

    def compared(self, part) -> float:
        """How full the part's bar is: against the largest beside it, at most 1."""
        largest = self.scale.get(id(part), 0)
        return min(1.0, part.size / largest) if largest else 0.0

    def kind_of(self, part):
        top = self.owner.get(id(part))
        return top.kind if top is not None else part.kind

    def item_of(self, part):
        return self.items.get(id(part))

    def set_hover(self, part):
        if self.delegate.hover is not part:
            self.delegate.hover = part
            self.viewport().update()


# --- the splitter ---------------------------------------------------------------------

class _Handle(QSplitterHandle):
    """The bar between the list and the picture, with the grip the window's rows use:
    six dots in drag_rows.grip_colour, stronger under the pointer. Some styles (Windows')
    draw a splitter handle as plain background, so nothing showed it could be dragged."""

    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
        self._over = False

    def enterEvent(self, event):
        self._over = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._over = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        from .drag_rows import _dots, grip_colour
        painter = QPainter(self)
        side = min(self.width(), 12)
        rect = QRectF((self.width() - side) / 2, (self.height() - 3 * side) / 2,
                      side, 3 * side)
        for i in range(3):
            _dots(painter, QRectF(rect.x(), rect.y() + i * side, side, side),
                  grip_colour(self.palette(), self._over))
        painter.end()


class Splitter(QSplitter):
    def createHandle(self):
        return _Handle(self.orientation(), self)


# --- one measure ----------------------------------------------------------------------

class MeasureView(QWidget):
    """One measure: the breadcrumb, then the list and the picture in a splitter."""

    open_owner = pyqtSignal(tuple)

    def __init__(self, b: sd.Breakdown, model: str, parent=None):
        super().__init__(parent)
        self.breakdown, self.model = b, model
        self.flags = flagged(b)
        self.path: list = []            # the parts opened in the picture, outer first
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)       # the heading clear of the tabs
        self.heading = QLabel(heading(b, model))
        self.heading.setWordWrap(True)
        bold = QFont(self.heading.font())
        bold.setBold(True)
        self.heading.setFont(bold)
        layout.addWidget(self.heading)
        self.left_out = QLabel(left_out(b))
        self.left_out.setWordWrap(True)
        self.left_out.setVisible(bool(self.left_out.text()))   # empty: no blank line
        layout.addWidget(self.left_out)
        crumbs = QHBoxLayout()
        # a push button on every platform: a tool button outside a toolbar is an old
        # square bevelled box on macOS (as the rows' buttons were, ui_helpers.icon_button)
        from .symbols import icon as symbol
        self.back = QPushButton(symbol("arrow_back"), tr("Back"))     # the app's own arrow
        self.back.setAutoDefault(False)          # Return in the dialog does not go back
        self.back.clicked.connect(self.go_back)
        self.crumb = QLabel()
        for label in (self.heading, self.left_out, self.crumb):
            label.setTextFormat(Qt.TextFormat.PlainText)     # a name is never markup
        crumbs.addWidget(self.back)
        crumbs.addWidget(self.crumb, 1)
        layout.addLayout(crumbs)
        self.splitter = Splitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(10)
        self.list = PartList()
        self.picture = Treemap()
        self.splitter.addWidget(self.list)
        self.splitter.addWidget(self.picture)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 4)
        self.splitter.setChildrenCollapsible(False)
        self.list.setMinimumWidth(300)
        self.splitter.setSizes([440, 520])
        layout.addWidget(self.splitter, 1)

        self.list.show_breakdown(b, self.flags)
        self.list.currentItemChanged.connect(self._row_chosen)
        self.list.itemEntered.connect(self._row_hovered)
        self.list.itemActivated.connect(self._row_activated)
        self.list.itemDoubleClicked.connect(self._row_activated)
        self.picture.hovered.connect(self._cell_hovered)
        self.picture.clicked.connect(self._cell_clicked)
        self.picture.activated.connect(self._activate)
        self._show_level()

    # -- the picture's level

    def top_parts(self):
        return [p for p in self.breakdown.parts if p.kind in sd.OWNED + (sd.SHARED,)]

    def _show_level(self):
        if self.path:
            parts = self.path[-1].children
            empty = tr("{name} has no parts to show.", name=self.path[-1].name)
        else:
            parts = self.top_parts()
            empty = tr("Nothing a device or activity made takes space here yet.")
        self.picture.show_parts(self.breakdown, parts,
                                self.flags if not self.path else (), empty,
                                kind=self.path[0].kind if self.path else None,
                                depth=len(self.path),
                                owner=self.path[0] if self.path else None)
        names = [tr("All")] + [p.name for p in self.path]
        self.crumb.setText(" > ".join(names))
        self.back.setEnabled(bool(self.path))
        current = self.list.currentItem()
        if current is not None:
            self.picture.set_selected(current.data(0, PART_ROLE))

    def open_part(self, part):
        """Open a part in both: the picture shows its parts, the list expands it."""
        if not part.children:
            return
        chain = self._chain(part)
        if chain is None:
            return
        self.path = chain
        self._show_level()
        item = self.list.item_of(part)
        if item is not None:
            item.setExpanded(True)
            self.list.setCurrentItem(item)
            self.list.scrollToItem(item)

    def go_back(self):
        if self.path:
            self.path.pop()
            self._show_level()

    def _chain(self, part):
        """The parts from the top down to `part`."""
        def find(parts, trail):
            for p in parts:
                if p is part:
                    return trail + [p]
                found = find(p.children, trail + [p])
                if found:
                    return found
            return None
        return find(self.breakdown.parts, [])

    # -- links

    def _row_chosen(self, current, _previous):
        part = current.data(0, PART_ROLE) if current is not None else None
        self.picture.set_selected(part)

    def _row_hovered(self, item, _column):
        part = item.data(0, PART_ROLE)
        self.list.set_hover(part)
        self.picture.set_hover(part)

    def _cell_hovered(self, part):
        """A cell under the pointer: its row is highlighted, or the closed row it is in.
        Hovering opens nothing and scrolls nothing - only a click does."""
        item = self.list.item_of(part) if part is not None else None
        if item is None:
            self.list.set_hover(part)
            return
        shown, parent = item, item.parent()
        while parent is not None:
            if not parent.isExpanded():
                shown = parent              # the outermost closed row it is inside
            parent = parent.parent()
        self.list.set_hover(shown.data(0, PART_ROLE))

    def _cell_clicked(self, part):
        """A cell clicked: at the top, its owner opens in both (and the part clicked is
        the row chosen); further in, a part with parts of its own opens."""
        target = part if self.path else (self.picture.owner_of(part) or part)
        if target.children:
            self.open_part(target)
        item = self.list.item_of(part)
        if item is not None:
            self.list.setCurrentItem(item)
            self.list.scrollToItem(item)

    def _row_activated(self, item, _column=0):
        self._activate(item.data(0, PART_ROLE))

    def _activate(self, part):
        """Double-click or Enter: the device's or activity's editor."""
        owner = self.list.owner.get(id(part)) if part is not None else None
        if owner is not None and owner.key is not None:
            self.open_owner.emit(owner.key)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.picture.setVisible(self.width() >= PICTURE_MIN_WIDTH)


# --- the window -----------------------------------------------------------------------

class _Split(Stoppable):
    done = pyqtSignal(object, str)      # [Breakdown] or None, the reason when None
    what = "breakdown"

    def __init__(self, project, root):
        super().__init__()
        self.project, self.root = project, root

    def failed(self, reason):
        self.done.emit(None, reason)

    def work(self):
        from .space_meter import built_for
        try:
            self.done.emit(sd.breakdown(self.project, self.root,
                                        built_for(self.project)), "")
        except space.TooBig as refused:
            self.done.emit(None, tr("It is too big to build: {reason}", reason=refused))
        except Exception as exc:          # noqa: BLE001 - said in the window
            if self._stop.is_set():
                return                    # superseded: its result was not wanted anyway
            from ..applog import LOG
            LOG.info("what takes the space: not split: %s", exc)
            self.done.emit(None, str(exc) or type(exc).__name__)


class DetailDialog(QDialog):
    """The window: one tab per measure, each a list and a picture."""

    open_owner = pyqtSignal(tuple)

    # the last breakdown shown, for the window opened again on the same project: a big
    # 1100 took 30 s to split again each time (the fingerprint of the project, the
    # folder it was built in, the bar's numbers it gave, the breakdowns)
    _last: tuple | None = None

    def __init__(self, parent, project: dict, root, model: str, numbers=None):
        super().__init__(parent)
        self.setWindowTitle(translated(TITLE))
        self.setModal(False)
        self.setMinimumSize(460, 340)
        self.resize(980, 620)
        self.root, self.model = root, model
        self.worker = None
        self._pending = None            # the newest project, while a build still runs
        self._seen = None               # the project last split, as space_meter sees it
        self._numbers = None            # the bar's numbers for the breakdown shown
        self._next = None
        self._using_built = False       # the running split takes the bar's build
        from ..qt.QtCore import QTimer
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self.measure(self._next))
        self.views: list = []
        layout = QVBoxLayout(self)
        self.status = QLabel(tr("Measuring..."))
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        # a moving bar while a breakdown builds, so the page is seen to be working
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setTextVisible(False)
        self.busy.setFixedWidth(160)
        top = QHBoxLayout()
        top.addWidget(self.status)
        top.addWidget(self.busy)
        top.addStretch(1)
        layout.addLayout(top)
        self.tabs = QTabWidget()
        # built as the main window's (app.py): document mode but on macOS, where it
        # turns the centred segmented tabs into a flat strip of old left-aligned ones
        import sys
        self.tabs.setDocumentMode(sys.platform != "darwin")
        self.tabs.tabBar().setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # one measure (the 650's) is shown on its own, not in a tab widget with its bar
        # hidden: on macOS that left the tabs' band empty above it
        self.single = QWidget()
        single = QVBoxLayout(self.single)
        single.setContentsMargins(0, 0, 0, 0)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.tabs)
        self.pages.addWidget(self.single)
        layout.addWidget(self.pages, 1)
        foot = QHBoxLayout()
        hint = QLabel(tr("Hover a part to see what it is; click it to open it. Double-click a "
                         "device or activity to edit it. Nothing here removes anything."))
        hint.setWordWrap(True)
        foot.addWidget(hint, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        foot.addWidget(buttons)
        layout.addLayout(foot)
        self.measure(project, numbers=numbers)

    def refresh(self, project: dict, report) -> None:
        """The bar measured the project again: split it again only when it changed, or
        when its number moved with the same project (a logo edited on disk) - not on
        every recheck - and only once the edits pause (RESPLIT_MS)."""
        from .space_meter import built_for, fingerprint
        seen = fingerprint(project)
        if (self.worker is not None and not self._using_built and seen == self._seen
                and built_for(project) is not None):
            self.measure(project)        # building it itself: take the bar's build now
            return
        numbers = ({r.kind: r.used for r in report.readings}
                   if report is not None else None)
        if seen == self._seen and (numbers is None or self._numbers is None
                                   or numbers == self._numbers):
            return
        self._next = project
        self._timer.start(RESPLIT_MS)

    def measure(self, project: dict, numbers=None):
        """Split the project (again, after an edit), keeping what was open. Never waits:
        a breakdown still running is stopped, and the newest project is split once its
        thread has ended (`_ended`) - it may be waiting on a Flash's or Export's build.
        `numbers`, the bar's measures ({kind: used}) when the window opens: the last
        breakdown is shown again at once if the project and those numbers are the same
        (a picture edited on disk changes the numbers, not the project)."""
        import copy

        from .space_meter import fingerprint
        seen = fingerprint(project)
        last = DetailDialog._last
        if (numbers is not None and last is not None and last[0] == seen
                and last[1] == str(self.root) and last[2] == numbers):
            self._seen = seen
            # once the window is up, as a split's result arrives: laid out before it had
            # its width, the wrapped heading was sized for a narrow one and left blank
            # space above and below it
            from ..qt.QtCore import QTimer
            QTimer.singleShot(0, lambda: self._display(last[3], ""))
            return
        self._seen, self._numbers = seen, None
        self._pending = copy.deepcopy(project)
        self.status.setText(tr("Measuring..."))
        self.status.show()
        self.busy.show()
        if self.worker is not None:
            self.worker.cancel()
            return
        self._start()

    def _start(self):
        from .space_meter import built_for
        project, self._pending = self._pending, None
        self._using_built = built_for(project) is not None
        worker = _Split(project, self.root)
        worker.done.connect(self._shown)
        worker.finished.connect(lambda ended=worker: self._ended(ended))
        self.worker = worker
        worker.start()

    def _ended(self, ended):
        if self.worker is ended:
            self.worker = None
        ended.deleteLater()
        if self.worker is None and self._pending is not None:
            self._start()

    def _state(self):
        """What is open, by name, to reopen after a new breakdown."""
        view = self.current_view()
        if not isinstance(view, MeasureView):
            return None
        current = view.list.currentItem()
        return (self.tabs.currentIndex(), [p.name for p in view.path],
                current.text(0) if current is not None else None)

    def _shown(self, breakdowns, reason):
        if self.sender() is not self.worker or self._pending is not None:
            return                      # an older project's; the newest is next
        self._display(breakdowns, reason)
        if breakdowns:
            DetailDialog._last = (self._seen, str(self.root), dict(self._numbers),
                                  breakdowns)

    def _display(self, breakdowns, reason):
        state = self._state()
        self.tabs.clear()
        for old in self.views:
            old.setParent(None)
            old.deleteLater()
        self.views = []
        self.busy.hide()
        if not breakdowns:
            self.status.setText(tr("This project could not be split: {reason}", reason=reason))
            return
        self.status.setText("")                # read by nothing once it is hidden
        self.status.hide()
        self._numbers = {b.measure: b.used for b in breakdowns}
        for b in breakdowns:
            view = MeasureView(b, self.model)
            view.open_owner.connect(self.open_owner)
            self.views.append(view)
            if len(breakdowns) > 1:
                self.tabs.addTab(view, translated(TAB_NAMES.get(b.measure, b.measure)))
            else:
                self.single.layout().addWidget(view)
        self.pages.setCurrentWidget(self.tabs if len(breakdowns) > 1 else self.single)
        if state is not None:
            self._restore(*state)

    def current_view(self):
        """The measure shown: the current tab's, or the one measure's."""
        if self.pages.currentWidget() is self.single:
            return self.views[0] if self.views else None
        return self.tabs.currentWidget()

    def _restore(self, tab, path, current):
        if 0 <= tab < self.tabs.count():
            self.tabs.setCurrentIndex(tab)
        view = self.current_view()
        parts = view.breakdown.parts
        for name in path:
            match = next((p for p in parts if p.name == name), None)
            if match is None:
                break
            view.open_part(match)
            parts = match.children
        if current is not None:
            found = view.list.findItems(current, Qt.MatchFlag.MatchExactly
                                        | Qt.MatchFlag.MatchRecursive, 0)
            if found:
                view.list.setCurrentItem(found[0])

    def cancel_build(self):
        """Stop the running breakdown where it is; the thread to wait for, or None.
        Waits for nothing: the main window waits for it with the bar's (app.py)."""
        worker = self.worker
        if worker is None or not worker.isRunning():
            return None
        worker.cancel()
        return worker

    def closeEvent(self, event):
        self._pending = None
        self._timer.stop()
        self.cancel_build()          # its thread ends on its own; nothing waits here
        super().closeEvent(event)
