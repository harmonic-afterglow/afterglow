"""Every page of a remote's screen at once, as the remote lays them out.

The editors used to show a list of buttons beside a small preview of one page: the list
did not say where a page ended, turning the preview's page did not move the list, and
the list's two columns said the same thing on almost every row. This draws the pages
themselves - one block per page, in the remote's own grid, side by side as the room
allows - and it is where buttons are picked, read and moved.

A tile shows its button's text, wrapped at its capitals when it is one long name
(InputComponent1 as Input / Component1) and cut with "..", as the remotes cut one, only
when it still does not fit. Under it, small, the command it sends when that differs from
the text. A gap - a place the remote leaves blank - is a dashed outline; the free places
after the last button a faint dotted one.

Tiles grow to use the room (`grow`): as large as lets every page be seen at once, and
when nothing lets that, small, as many pages to a row as fit, and the sheet scrolls -
many pages are scanned, not admired.

The keyboard does everything the mouse does: arrows walk the places across pages, Home
and End, PageUp and PageDown a page, Ctrl+arrows (Cmd on a Mac) move the picked button a
place, Delete removes it, Enter or F2 asks to edit it.

A tile is dragged by the mouse, and so is a command from a list beside the sheet
(`begin_drag` and friends): dropped between two tiles it goes there and the ones after it
move a place on, across pages - a bar shows where, and `hint` says it in words; dropped
on an empty place it fills it, and nothing moves; dropped on a tile with Alt (Option on a
Mac) held the two change places. Near the sheet's top or bottom edge the sheet scrolls,
Escape puts the tile back, and a drop outside the sheet does nothing. The dragging is our
own mouse tracking, not QDrag: QDrag's loop blocks the event loop on Windows, where the
scrolling timer would never fire, and it would carry the drag out of the window.
"""
from __future__ import annotations

import math
import re
import sys
from typing import Callable

from ..i18n import tr, trn
from ..qt.QtCore import QEvent, QLineF, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from ..qt.QtGui import (QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QPainter,
                        QPainterPath, QPalette, QPen, QPixmap, QRegion)
from ..qt.QtWidgets import (QApplication, QFrame, QLabel, QLayout, QScrollArea, QSizePolicy,
                             QStyle, QStyleOptionFocusRect, QToolTip, QWidget, QWidgetItem)

from .icons import pixmap as glyph_pixmap

# the pieces of a page and of the sheet, in pixels
SPACING, PAD, HEAD, PAGE_GAP_X, PAGE_GAP_Y = 6, 8, 18, 8, 10
TILE_MIN = (96, 50)
TILE_MAX = (200, 110)
LIST_ROW_HEIGHT = TILE_MIN[1]   # a row of a list the remote scrolls
ASPECT_MAX = 0.9          # a tile is at most this tall for its width
ASPECT_LOW = 0.6          # flatter than this, a tile reads as narrower than it is
SCROLL_EDGE = 24          # how near the top or bottom edge a drag scrolls the sheet
SCROLL_STEP, SCROLL_EVERY_MS = 14, 40


def modifier(name: str) -> str:
    """A modifier key as the keyboard in front of the user calls it: Option and Cmd on a
    Mac (Qt's Ctrl is the Command key there), Alt and Ctrl elsewhere."""
    mac = sys.platform == "darwin"
    return {"alt": "Option" if mac else "Alt", "ctrl": "Cmd" if mac else "Ctrl"}[name]


def grow(width: float, height: float, grid: tuple, pages: int, *, aspect: float = ASPECT_MAX,
         smallest: tuple = TILE_MIN, largest: tuple = TILE_MAX,
         visible: int | None = None) -> tuple[int, int, int]:
    """(tile width, tile height, pages per row) for `pages` of `grid` in a sheet of
    `width` x `height`.

    1. The largest tile at which the first `visible` pages (all by default) are in view,
       trying 1, 2, 3... pages to a row: as wide as its share of the row allows, as tall
       as the height allows up to `aspect` of its width, never past `largest`.
    2. If nothing of at least `smallest` does that, compact: `smallest` wide, a little
       taller where `aspect` allows, as many pages to a row as fit; the sheet scrolls.
    """
    columns, rows = grid
    pages = max(1, pages)
    visible = pages if visible is None else max(1, min(visible, pages))

    def fit(per_row, lines):
        tile_w = min(((width + PAGE_GAP_X) / per_row - PAGE_GAP_X - 2 * PAD
                      - (columns - 1) * SPACING) / columns, largest[0])
        room = ((height + PAGE_GAP_Y) / lines - PAGE_GAP_Y - HEAD - 2 * PAD
                - (rows - 1) * SPACING) / rows
        tile_h = min(room, tile_w * aspect, largest[1])
        if tile_w < smallest[0] or tile_h < smallest[1]:
            return None
        return int(tile_w), int(tile_h)

    def size(tile):
        # a long flat strip of a tile is not a big one: two 198 x 51 rows of pages lost
        # to two 102 x 92 pages side by side
        return min(tile[0], tile[1] / ASPECT_LOW), tile[0] * tile[1]

    best = None
    for per_row in range(1, pages + 1):
        got = fit(per_row, math.ceil(visible / per_row))
        if got and (best is None or size(got) > size(best)):
            best = (*got, per_row)
    if best is not None:
        return best
    tile_h = max(smallest[1], min(int(smallest[0] * aspect), largest[1]))
    block = columns * smallest[0] + (columns - 1) * SPACING + 2 * PAD
    per_row = min(pages, max(1, int((width + PAGE_GAP_X) // (block + PAGE_GAP_X))))
    # as wide as the row leaves room for, so a page alone in its row is not left-aligned
    # in half the sheet; as short as compact asks
    tile_w = ((width + PAGE_GAP_X) / per_row - PAGE_GAP_X - 2 * PAD
              - (columns - 1) * SPACING) / columns
    return int(max(smallest[0], min(tile_w, largest[0]))), tile_h, per_row


def pieces(word: str) -> list[str]:
    """A long unspaced name in the pieces it may break at - before a capital - with
    nothing added or changed, and a run of digits kept with the piece before it:
    InputComponent1 is Input, Component1. A break before the digit left "1" alone on a
    line in Windows' wider font."""
    parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+|[^A-Za-z\d]+", word) or [word]
    out = []
    for part in parts:
        if out and part.isdigit():
            out[-1] += part
        else:
            out.append(part)
    return out


def fit_lines(metrics: QFontMetrics, text: str, width: int, lines: int) -> list[str]:
    """`text` on at most `lines` lines of `width`: wrapped at spaces, a word too wide
    wrapped at its capitals, and what still does not fit ending in "..", as the remotes
    cut."""
    tokens = []
    for word in text.split():
        if metrics.horizontalAdvance(word) > width:
            parts = pieces(word)
            tokens += [(" ", parts[0])] + [("", part) for part in parts[1:]]
        else:
            tokens.append((" ", word))
    out, line = [], ""
    for glue, word in tokens:
        trial = line + glue + word if line else word
        if metrics.horizontalAdvance(trial) <= width or not line:
            line = trial
        else:
            out.append(line)
            line = word
    if line:
        out.append(line)
    cut = len(out) > lines
    out = out[:max(1, lines)]
    for index, line in enumerate(out):
        if metrics.horizontalAdvance(line) > width or (cut and index == len(out) - 1):
            while line and metrics.horizontalAdvance(line + "..") > width:
                line = line[:-1]
            out[index] = line.rstrip() + ".."
    return out


TEXT_CONTRAST = 4.5       # WCAG 1.4.3: primary text and the picked tile
QUIET_CONTRAST = 1.5       # quiet text and outlines: the theme's own, unless nearly gone
PANEL_STEP, PANEL_MOST = 1.06, 1.6   # a page panel's step from its tiles: faint, not heavy
EDGE_STEP = 1.15           # a tile's edge apart from both the tile and the panel


def _luminance(colour: QColor) -> float:
    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    return (0.2126 * channel(colour.red()) + 0.7152 * channel(colour.green())
            + 0.0722 * channel(colour.blue()))


def seen(colour: QColor, over: QColor) -> QColor:
    """A colour as it shows over an opaque one: a theme's PlaceholderText is often its
    Text at half strength. For measuring only - nothing is painted with the result."""
    share = colour.alphaF()
    return QColor.fromRgbF(*(over.getRgbF()[k] + (colour.getRgbF()[k] - over.getRgbF()[k])
                             * share for k in range(3)))


def contrast(one: QColor, other: QColor) -> float:
    one = seen(one, other)
    light, dark = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _name(group, choice) -> str:
    chosen_group, role = choice if isinstance(choice, tuple) else (group, choice)
    prefix = "Disabled " if chosen_group == QPalette.ColorGroup.Disabled and \
        group != QPalette.ColorGroup.Disabled else ""
    return prefix + _role_name(role)


def _role_name(role) -> str:
    """A palette role's name. PyQt6's enums carry it; PyQt5's are plain numbers, so
    there it is looked up among QPalette's own names."""
    name = getattr(role, "name", None)
    if isinstance(name, str):
        return name
    kind = QPalette.ColorRole
    old = {"Background", "Foreground", "NColorRoles"}      # Qt 5's other names
    return next((attr for attr in dir(QPalette) if attr not in old
                 and isinstance(getattr(QPalette, attr, None), kind)
                 and getattr(QPalette, attr) == role), str(int(role)))


def pick_named(palette: QPalette, group, choices, backs, needed: float) -> tuple:
    """`pick`, and the name of the role it took: for the notes' tables."""
    for choice in choices:
        chosen_group, role = choice if isinstance(choice, tuple) else (group, choice)
        colour = palette.color(chosen_group, role)
        if all(contrast(colour, back) >= needed for back in backs):
            return colour, _name(group, choice)
    return colour, _name(group, choices[-1])


def pick(palette: QPalette, group, choices, backs, needed: float) -> QColor:
    """The first of ``choices`` - palette roles, or (group, role) - that stands
    ``needed`` : 1 against every one of ``backs``; else the last. Only ever a role of the
    theme as it is: a computed tint looked wrong on an unusual theme."""
    colour = None
    for choice in choices:
        chosen_group, role = choice if isinstance(choice, tuple) else (group, choice)
        colour = palette.color(chosen_group, role)
        if all(contrast(colour, back) >= needed for back in backs):
            return colour
    return colour


def _panel(palette: QPalette, group, base: QColor):
    """(page panel, outlined): the lightest step from the tile the theme offers - the
    first of AlternateBase, Midlight, Window, Button whose step from Base is between
    PANEL_STEP (faint, as the approved mock-up) and PANEL_MOST, and that still carries
    WindowText. Where no role does (macOS light: all of them white, and Mid a heavy
    1.9:1), the page is Window, drawn as an outline instead of a fill."""
    role = QPalette.ColorRole
    ink = palette.color(group, role.WindowText)
    for choice in (role.AlternateBase, role.Midlight, role.Window, role.Button):
        colour = palette.color(group, choice)
        step = contrast(colour, base)
        if PANEL_STEP <= step <= PANEL_MOST and contrast(ink, colour) >= TEXT_CONTRAST:
            return colour, False, _role_name(choice)
    return palette.color(group, role.Window), True, "Window, outlined"


def colours(palette: QPalette, enabled: bool = True) -> dict:
    """What the sheet paints, each a role of the widget's own palette, in its Disabled
    group while the sheet is disabled. Nothing is mixed; the only judgement is which of
    a few roles to take:
    - behind the pages Base; a tile Base with Text on it (a card in the theme's own list
      colours); a page panel as `_panel` chooses, or an outlined page where the theme
      offers no faint step;
    - quiet text (captions, "Page 1", "empty place", rows already on the screen and
      their "page N") the theme's own quiet role, PlaceholderText, else the Disabled
      group's text, as it is - the system draws its own placeholder text that way, under
      4.5:1 - refused only where nearly invisible (1.5:1), then the next role;
    - tile edges Mid, else the Disabled text, Dark, Shadow: apart from tile and panel;
    - free-place outlines Mid, else the Disabled text, Dark, Shadow (1.5:1 floor);
    - primary text Text on Base, as the theme pairs them;
    - the picked tile Highlight with HighlightedText, else Text, WindowText or Base on
      Highlight, the first that reads 4.5:1, else Base with Text and a heavier frame;
      its frame the accent;
    - the landing bar, swap outline and held tile's edge the accent (Accent from Qt 6.6,
      else Highlight) whatever its contrast, made visible by their shape and, where the
      accent is under 1.5:1 against what is behind it, a hairline in Text.
    """
    role = QPalette.ColorRole
    group = QPalette.ColorGroup.Active if enabled else QPalette.ColorGroup.Disabled
    off = QPalette.ColorGroup.Disabled
    base = palette.color(group, role.Base)
    page, outlined, page_role = _panel(palette, group, base)
    accent = getattr(role, "Accent", role.Highlight)
    highlight = palette.color(group, role.Highlight)
    # Fusion's own white on its blue is 3.7:1: the next role that reads on Highlight;
    # where none does (Fusion dark's #2a82da), the picked tile is Base with Text, and
    # the frame alone marks it
    picked, picked_role = highlight, "Highlight"
    picked_text, picked_text_role = pick_named(
        palette, group, (role.HighlightedText, role.Text, role.WindowText, role.Base),
        [highlight], TEXT_CONTRAST)
    if contrast(picked_text, picked) < TEXT_CONTRAST:
        picked, picked_role = base, "Base"
        picked_text, picked_text_role = palette.color(group, role.Text), "Text"
    page_text, page_text_role = pick_named(
        palette, group, (role.PlaceholderText, (off, role.WindowText), (off, role.Text),
                         role.WindowText), [page], QUIET_CONTRAST)
    caption, caption_role = pick_named(
        palette, group, (role.PlaceholderText, (off, role.Text), role.Text), [base],
        QUIET_CONTRAST)
    # a tile's edge apart from both the tile and the panel it sits on (the Disabled
    # text before Dark: macOS dark reports Dark as a bright #bfbfbf)
    border, border_role = pick_named(
        palette, group, (role.Mid, (off, role.Text), role.Dark, role.Shadow, role.Text),
        [base, page], EDGE_STEP)
    free, free_role = pick_named(
        palette, group, (role.Mid, (off, role.WindowText), role.Dark, role.Shadow,
                         role.WindowText), [page], QUIET_CONTRAST)
    accent_role = "Accent" if hasattr(role, "Accent") else "Highlight"
    return {
        "roles": {"page": page_role, "tile": "Base", "text": "Text",
                  "page_text": page_text_role, "caption": caption_role,
                  "border": border_role, "free": free_role, "picked": picked_role,
                  "picked_text": picked_text_role, "mark": accent_role},
        "back": base, "page": page, "tile": base, "outlined": outlined,
        "text": palette.color(group, role.Text),
        "page_text": page_text, "caption": caption, "border": border, "free": free,
        "picked": picked, "picked_text": picked_text,
        "picked_fill": picked is highlight,
        # the user's accent, whatever its contrast: shape and a hairline in Text where
        # it nearly vanishes make it seen, never black in its place
        "frame": palette.color(group, accent), "mark": palette.color(group, accent),
        "hairline": palette.color(group, role.Text),
    }


def pairs(colour: dict) -> list:
    """Every (what, foreground, background, needed) the sheet draws with ``colour``: what
    the four-theme test measures."""
    c = colour
    return [("tile text", c["text"], c["tile"], TEXT_CONTRAST),
            ("tile caption", c["caption"], c["tile"], QUIET_CONTRAST),
            ("page title", c["page_text"], c["page"], QUIET_CONTRAST),
            ("empty place", c["page_text"], c["page"], QUIET_CONTRAST),
            ("picked text", c["picked_text"], c["picked"], TEXT_CONTRAST),
            ("tile edge", c["border"], c["tile"], QUIET_CONTRAST),
            ("free place", c["free"], c["page"], QUIET_CONTRAST),
            ]


class Column(QLayout):
    """Parts one under another, the layout itself deciding their heights: for a width
    it asks only the parts' least - a wrapped line its height for that width, any other
    part its minimum - so an editor's scroll area, which asks a page its height for its
    width, scrolls only when even that does not fit. The room left goes to the parts
    added with a stretch, each up to its most: a widget's ``tallest(width)`` where it
    has one (the 1100's screen picture keeps its proportions), else its maximum height.

    A QVBoxLayout asked the parts' preferred heights instead, and a picture that capped
    itself from its resize event re-entered the layout from inside a resize: a crash on
    Qt 5. Nothing here changes a widget's constraints; it only places the parts."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list = []            # [layout item, stretch]

    # - what a layout holds -------------------------------------------------------
    def add(self, part, stretch: int = 0):
        """Add a widget or a layout under the others."""
        if isinstance(part, QLayout):
            self.addChildLayout(part)
            item = part
        else:
            self.addChildWidget(part)
            item = QWidgetItem(part)
        self._items.append([item, stretch])
        self.invalidate()

    def addItem(self, item):                               # noqa: N802 - Qt's name
        self._items.append([item, 0])
        self.invalidate()

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):                          # noqa: N802 - Qt's name
        return self._items[index][0] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):                          # noqa: N802 - Qt's name
        if 0 <= index < len(self._items):
            return self._items.pop(index)[0]
        return None

    def expandingDirections(self):                         # noqa: N802 - Qt's name
        return Qt.Orientation.Horizontal | Qt.Orientation.Vertical

    # - sizes ---------------------------------------------------------------------
    def _gap(self) -> int:
        gap = self.spacing()
        if gap < 0:
            parent = self.parentWidget()
            style = parent.style() if parent is not None else QApplication.style()
            gap = style.pixelMetric(QStyle.PixelMetric.PM_LayoutVerticalSpacing)
        return max(0, gap)

    def _shown(self) -> list:
        return [(item, stretch) for item, stretch in self._items if not item.isEmpty()]

    @staticmethod
    def _least(item, width: int) -> int:
        if item.hasHeightForWidth():
            return item.heightForWidth(width)
        return item.minimumSize().height()

    @staticmethod
    def _most(item, width: int) -> int:
        widget = item.widget()
        tallest = getattr(widget, "tallest", None) if widget is not None else None
        if callable(tallest):
            return max(item.minimumSize().height(), tallest(width))
        if item.hasHeightForWidth():
            return item.heightForWidth(width)
        return item.maximumSize().height()

    def _frame(self) -> tuple:
        margins = self.contentsMargins()
        return margins.left() + margins.right(), margins.top() + margins.bottom()

    def hasHeightForWidth(self) -> bool:                   # noqa: N802 - Qt's name
        return True

    def heightForWidth(self, width: int) -> int:           # noqa: N802 - Qt's name
        across, down = self._frame()
        inner = max(0, width - across)
        shown = self._shown()
        return down + sum(self._least(item, inner) for item, _s in shown) + \
            self._gap() * max(0, len(shown) - 1)

    def minimumSize(self):                                 # noqa: N802 - Qt's name
        across, down = self._frame()
        shown = self._shown()
        width = max([item.minimumSize().width() for item, _s in shown] + [0])
        return QSize(width + across, self.heightForWidth(width + across))

    def sizeHint(self):                                    # noqa: N802 - Qt's name
        across, down = self._frame()
        shown = self._shown()
        width = max([item.sizeHint().width() for item, _s in shown] + [0])
        height = sum(max(self._least(item, width), item.sizeHint().height())
                     for item, _s in shown)
        return QSize(width + across,
                     height + down + self._gap() * max(0, len(shown) - 1))

    def heights(self, width: int, height: int) -> list:
        """Each shown part's height in a room ``width`` x ``height`` (inside margins)."""
        shown = self._shown()
        least = [self._least(item, width) for item, _s in shown]
        most = [max(low, self._most(item, width)) for (item, _s), low in zip(shown, least)]
        given = list(least)
        spare = height - sum(given) - self._gap() * max(0, len(shown) - 1)
        # first the parts with no stretch, up to what they would like
        for index, (item, stretch) in enumerate(shown):
            if spare <= 0:
                break
            if not stretch:
                more = min(spare, max(0, min(item.sizeHint().height(), most[index])
                                      - given[index]))
                given[index] += more
                spare -= more
        # then the stretching ones share the rest by stretch, each up to its most
        growing = [index for index, (_item, stretch) in enumerate(shown) if stretch]
        while spare > 0 and growing:
            total = sum(shown[index][1] for index in growing)
            handed = 0
            for index in list(growing):
                share = max(1, spare * shown[index][1] // total)
                more = min(share, most[index] - given[index], spare - handed)
                given[index] += max(0, more)
                handed += max(0, more)
                if given[index] >= most[index]:
                    growing.remove(index)
            if handed == 0:
                break
            spare -= handed
        return given

    def setGeometry(self, rect):                           # noqa: N802 - Qt's name
        super().setGeometry(rect)
        margins = self.contentsMargins()
        inner = rect.adjusted(margins.left(), margins.top(), -margins.right(),
                              -margins.bottom())
        y = inner.top()
        for (item, _stretch), height in zip(self._shown(),
                                            self.heights(inner.width(), inner.height())):
            item.setGeometry(QRect(inner.left(), y, inner.width(), height))
            y += height + self._gap()


def roomy(label: QLabel) -> QLabel:
    """A one-line label that takes the width it is given and never asks for more: its
    text cut at the page's edge, the whole of it in the tooltip. A long line had widened
    the page past the dialog, with a horizontal scroll bar and More, Remove and
    Change... cut off."""
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    label.setMinimumWidth(0)
    label.setTextFormat(Qt.TextFormat.AutoText)
    return label


class OwnDrag:
    """For a list of commands the sheet takes drags from (a QListWidget or QTreeWidget
    first in the bases). Qt's drag is on only so a press on a picked row keeps the other
    picked rows until the mouse is let go; the drag itself is the sheet's own tracking
    (`begin_drag`), never QDrag: a double-click and a drag had carried Qt's own picture
    of the row, with no landing bar and no hint."""

    def startDrag(self, _actions):                          # noqa: N802 - Qt's name
        return


def press_kinds() -> tuple:
    """The events that start a press: the second press of a double-click comes as its
    own kind, and a drag right after it was left to Qt."""
    return (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick)


class Quiet(QLabel):
    """A secondary line - a note, the hint, a count - in the theme's own quiet text
    (PlaceholderText) as it is, unless nearly invisible on the window; chosen again
    whenever the theme changes: "color: gray" was one grey on every theme."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self._choose()

    def _choose(self):
        if not getattr(self, "_quiet", True):        # an Elided label that is not quiet
            return
        palette = self.palette()
        window = palette.color(QPalette.ColorRole.Window)
        placeholder = palette.color(QPalette.ColorRole.PlaceholderText)
        role = (QPalette.ColorRole.PlaceholderText
                if contrast(placeholder, window) >= QUIET_CONTRAST
                else QPalette.ColorRole.WindowText)
        if role != self.foregroundRole():      # setting it sends a palette change
            self.setForegroundRole(role)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange,
                            QEvent.Type.ApplicationPaletteChange):
            self._choose()


class Elided(Quiet):
    """A one-line label - "<b>Button</b> - page 1, place 2" - cut to the width it has
    with the platform's ellipsis, never mid-word after a dash, the whole of it in the
    tooltip. Clipped, it had read "Favourites' button - the remote p".

    Its text stays whole (a screen reader hears all of it); the cut is worked out and
    drawn when it is painted. It used to set its own text again from its resize event,
    which changed it from inside a layout pass."""

    def __init__(self, text: str = "", parent=None, quiet: bool = False):
        self._quiet = quiet
        super().__init__("", parent)
        roomy(self)
        self.setTextFormat(Qt.TextFormat.RichText)
        self._full = ""
        self.setText(text)

    def setText(self, text: str):                           # noqa: N802 - Qt's name
        self._full = text
        super().setText(text)
        self.update()

    def full_text(self) -> str:
        return self._full

    def _cut(self, room: int) -> tuple:
        """(bold, rest, cut) of the text as it fits ``room`` pixels."""
        match = re.match(r"<b>(.*?)</b>(.*)", self._full, re.S)
        bold, rest = (match.group(1), match.group(2)) if match else ("", self._full)
        bold, rest = _unescape(bold), _unescape(re.sub(r"<[^>]+>", "", rest))
        heavy = QFont(self.font())
        heavy.setBold(True)
        bold_w = QFontMetrics(heavy).horizontalAdvance(bold)
        metrics = self.fontMetrics()
        cut = False
        if bold_w > room:
            bold = QFontMetrics(heavy).elidedText(bold, Qt.TextElideMode.ElideRight, room)
            rest, cut = "", True
        elif metrics.horizontalAdvance(rest) > room - bold_w:
            short = metrics.elidedText(rest, Qt.TextElideMode.ElideRight, room - bold_w)
            # never end on the separator: "Macro, 1 step -..." reads as cut mid-thought
            body = short[:-1].rstrip(" -") if short else ""
            rest = (body + short[-1:]) if body.strip() else ""
            cut = True
        return bold, rest, cut

    def _room(self) -> int:
        return max(0, self.contentsRect().width() - 2)

    def shown_text(self) -> str:
        """What is drawn at the width it has now, bold and the rest."""
        bold, rest, _cut = self._cut(self._room())
        return bold + rest

    def tip(self) -> str:
        """The whole text, where the width it has now cuts it; else nothing."""
        return re.sub(r"<[^>]+>", "", _unescape(self._full)) \
            if self._cut(self._room())[2] else ""

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip and not self.toolTip():
            tip = self.tip()
            if tip:
                QToolTip.showText(event.globalPos(), tip, self)
            else:
                QToolTip.hideText()
                event.ignore()
            return True
        return super().event(event)

    def paintEvent(self, _event):                            # noqa: N802 - Qt's name
        bold, rest, _cut = self._cut(self._room())
        painter = QPainter(self)
        group = QPalette.ColorGroup.Active if self.isEnabled() \
            else QPalette.ColorGroup.Disabled
        painter.setPen(self.palette().color(group, self.foregroundRole()))
        rect = QRectF(self.contentsRect()).adjusted(1, 0, -1, 0)
        heavy = QFont(self.font())
        heavy.setBold(True)
        width = QFontMetrics(heavy).horizontalAdvance(bold) + \
            self.fontMetrics().horizontalAdvance(rest)
        x = rect.left()
        align = self.alignment()
        if align & Qt.AlignmentFlag.AlignHCenter:
            x += max(0.0, (rect.width() - width) / 2)
        elif align & Qt.AlignmentFlag.AlignRight:
            x += max(0.0, rect.width() - width)
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if bold:
            painter.setFont(heavy)
            painter.drawText(QRectF(x, rect.top(), rect.right() - x, rect.height()),
                             flags, bold)
            x += QFontMetrics(heavy).horizontalAdvance(bold)
        if rest:
            painter.setFont(self.font())
            painter.drawText(QRectF(x, rect.top(), max(0.0, rect.right() - x),
                                    rect.height()), flags, rest)


def _unescape(text: str) -> str:
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"') \
        .replace("&amp;", "&")


def accent_pen(painter: QPainter, colour: dict, behind: QColor, width: float,
               style=Qt.PenStyle.SolidLine):
    """Stroke the current path in the accent; under it, a hairline in Text where the
    accent nearly vanishes on ``behind`` (an orange accent on a light panel)."""
    pens = [QPen(colour["mark"], width, style)]
    if contrast(colour["mark"], behind) < QUIET_CONTRAST:
        pens.insert(0, QPen(colour["hairline"], width + 2, style))
    return pens


def paint_face(painter: QPainter, rect: QRectF, face: tuple, colour: dict, font: QFont,
               small: QFont, picked: bool = False, *, quiet: bool = False,
               icon_caption: bool = False):
    """A tile's face - (text, caption, icon) - inside `rect`: the sheet's tiles and the
    1100's screen picture share it. `icon` is one of the remote's glyphs by name, or a
    picture (a favourite's logo); with `icon_caption` the text goes small under the icon,
    as a side bar of the 1100 puts it, never over it. `quiet` draws the text as a place
    the remote dims."""
    text, caption, icon = face
    inner = rect.adjusted(6, 4, -6, -4)
    metrics = QFontMetrics(font)
    small_metrics = QFontMetrics(small)
    text_role = "picked_text" if picked else ("caption" if quiet else "text")
    picture = None
    if isinstance(icon, QPixmap):
        picture = icon if not icon.isNull() else None
    elif icon:
        picture = glyph_pixmap(icon, 64)
        picture = picture if not picture.isNull() else None
    caption_lines = 1
    if picture is not None and icon_caption and text:
        # a side bar's text goes small under its icon, on two lines where it needs them
        caption, text = text, ""
        caption_lines = 2 if small_metrics.horizontalAdvance(caption) > inner.width() \
            and inner.height() >= 24 + 2 * small_metrics.height() else 1
    captions = fit_lines(small_metrics, caption, int(inner.width()), caption_lines) \
        if caption else []
    caption_h = small_metrics.height() * len(captions)
    lines = []
    if picture is not None:
        logo = isinstance(icon, QPixmap)
        line_count = 0
        if text:
            spare = inner.height() - caption_h - 24
            line_count = 2 if logo and spare >= 3 * metrics.height() else 1
        room = inner.height() - caption_h - line_count * metrics.height()
        if logo:
            fitted = picture.scaled(int(inner.width()), int(max(12, room - 2)),
                                    Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
        else:
            side = int(max(12, min(room, inner.width(), 48)))
            fitted = picture.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
        if text:
            lines = fit_lines(metrics, text, int(inner.width()), line_count)
        block = fitted.height() + len(lines) * metrics.height() + caption_h
        top = inner.top() + max(0.0, (inner.height() - block) / 2)
        painter.drawPixmap(int(inner.center().x() - fitted.width() / 2), int(top), fitted)
        top += fitted.height()
    else:
        room = max(1, int((inner.height() - caption_h) // metrics.height()))
        lines = fit_lines(metrics, text, int(inner.width()), min(3, room)) if text else []
        top = inner.top() + (inner.height() - caption_h - len(lines) * metrics.height()) / 2
    painter.setFont(font)
    painter.setPen(colour[text_role])
    for number, line in enumerate(lines):
        painter.drawText(QRectF(inner.left(), top + number * metrics.height(),
                                inner.width(), metrics.height()),
                         Qt.AlignmentFlag.AlignCenter, line)
    if captions:
        painter.setFont(small)
        painter.setPen(colour["picked_text" if picked else "caption"])
        below = top + len(lines) * metrics.height() if picture is not None else \
            inner.bottom() - caption_h
        below = min(below, inner.bottom() - caption_h)
        for number, line in enumerate(captions):
            if len(captions) == 1:
                line = small_metrics.elidedText(caption, Qt.TextElideMode.ElideRight,
                                                int(inner.width()))
            painter.drawText(QRectF(inner.left(), below + number * small_metrics.height(),
                                    inner.width(), small_metrics.height()),
                             Qt.AlignmentFlag.AlignCenter, line)


class HeldTile(QWidget):
    """The tile being dragged, in a window of its own that follows the pointer: drawn
    inside the sheet it was cut at a page's edge (Mac) and at the sheet's (Windows), and
    not drawn at all outside it - three commands dragged near the right edge showed a
    corner and no count."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.picture = QPixmap()

    def show_at(self, picture: QPixmap, global_point, shape=None, above=False):
        if picture is not self.picture:
            self.picture = picture
            # its size in the window's pixels (deviceIndependentSize, which Qt 5 lacks)
            ratio = picture.devicePixelRatio() or 1
            self.resize(round(picture.width() / ratio), round(picture.height() / ratio))
            # the window is the tile's shape: where nothing composites windows (a bare
            # X server, cage) a translucent margin showed black
            if shape is not None:
                self.setMask(shape)
        # the tile sits 10 px below and right of the pointer (its picture's margin), so
        # the landing bar at the pointer stays in sight; near the sheet's bottom edge it
        # goes above the pointer, off the hint line under the sheet
        point = global_point.toPoint()
        if above:
            point.setY(point.y() - self.height() + 8)
        self.move(point)
        if not self.isVisible():
            self.show()
        self.raise_()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.picture)


class SheetCanvas(QWidget):
    """The painted pages. `ScreenSheet` holds it in a scroll area and keeps its size."""

    def __init__(self, sheet: "ScreenSheet"):
        super().__init__()
        self.sheet = sheet
        self.tile = TILE_MIN
        self.per_row = 1
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def changeEvent(self, event):
        """A theme or style change mid-session repaints in the new colours: nothing is
        kept from an earlier paint."""
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange,
                            QEvent.Type.ApplicationPaletteChange,
                            QEvent.Type.EnabledChange):
            self.update()

    # - geometry ----------------------------------------------------------------
    def block_size(self) -> tuple[float, float]:
        columns, rows = self.sheet.laid_grid()
        return (columns * self.tile[0] + (columns - 1) * SPACING + 2 * PAD,
                HEAD + rows * self.tile[1] + (rows - 1) * SPACING + 2 * PAD)

    def page_rect(self, page: int) -> QRectF:
        width, height = self.block_size()
        return QRectF((page % self.per_row) * (width + PAGE_GAP_X),
                      (page // self.per_row) * (height + PAGE_GAP_Y), width, height)

    def place_rect(self, index: int) -> QRectF:
        columns, _rows = self.sheet.laid_grid()
        page, slot = divmod(index, self.sheet.per_page)
        block = self.page_rect(page)
        return QRectF(block.x() + PAD + (slot % columns) * (self.tile[0] + SPACING),
                      block.y() + HEAD + PAD + (slot // columns) * (self.tile[1] + SPACING),
                      *self.tile)

    def place_at(self, point) -> int:
        """The place under `point`, or -1."""
        for index in range(self.sheet.pages() * self.sheet.per_page):
            if self.place_rect(index).contains(QPointF(point)):
                return index
        return -1

    def lay_out(self, width: int, height: int):
        """Size the tiles for a viewport of `width` x `height` (`grow`)."""
        if self.sheet.scrolls:
            # a list the remote scrolls: one short row per place across the sheet's
            # width, every one in one column - the heading says how many are in view;
            # held to a list's width, it had left a third of the sheet empty
            tile_w, tile_h, per_row = int(max(width - 2 * PAD - 2, TILE_MIN[0])), \
                LIST_ROW_HEIGHT, 1
        else:
            tile_w, tile_h, per_row = grow(width, height, self.sheet.grid,
                                           self.sheet.pages(), visible=self.sheet.in_view)
        self.tile, self.per_row = (tile_w, tile_h), per_row
        block_w, block_h = self.block_size()
        lines = math.ceil(self.sheet.pages() / per_row)
        # sized, not constrained: this runs in the sheet's resize event, and a fixed size
        # set there changed constraints from inside a layout pass
        size = QSize(max(width, int(per_row * (block_w + PAGE_GAP_X) - PAGE_GAP_X)),
                     int(lines * (block_h + PAGE_GAP_Y) - PAGE_GAP_Y))
        if size != self.size():
            self.resize(size)
        self.update()

    # - painting ----------------------------------------------------------------
    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = colours(self.palette(), self.isEnabled())
        small = QFont(self.font())
        small.setPointSizeF(max(6.0, self.font().pointSizeF() * 0.85))
        for page in range(self.sheet.pages()):
            block = self.page_rect(page)
            if colour["outlined"]:
                painter.setPen(QPen(colour["border"], 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(block.adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(colour["page"])
                painter.drawRoundedRect(block, 9, 9)
            painter.setFont(small)
            painter.setPen(colour["page_text"])
            painter.drawText(QRectF(block.x() + PAD + 2, block.y() + 2, block.width(), HEAD),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                             self.sheet.heading(page))
            for slot in range(self.sheet.per_page):
                index = page * self.sheet.per_page + slot
                self._tile(painter, index, colour, small)
        if self.sheet.drag is not None:
            self._drag_marks(painter, colour, small)

    def _drag_marks(self, painter: QPainter, colour: dict, small: QFont):
        """Where a held tile would land. The tile itself is drawn by `HeldTile`, above
        everything, so no edge of the sheet or of a page cuts it."""
        drag = self.sheet.drag
        target = drag["target"]
        if target is None:
            return
        painter.save()
        kind, index = target
        if kind == "insert":
            line = self.landing_line(index, drag.get("after"))
            faint = contrast(colour["mark"], colour["page"]) < QUIET_CONTRAST
            painter.setPen(QPen(colour["hairline"], 1) if faint else Qt.PenStyle.NoPen)
            painter.setBrush(colour["mark"])
            path = QPainterPath()
            one, other = line.p1(), line.p2()
            if line.dy() == 0:            # a list of rows: across them, between two
                path.addRoundedRect(QRectF(one.x(), one.y() - 3, line.dx(), 6), 3, 3)
                ends = (one - QPointF(1, 0), other + QPointF(1, 0))
            else:
                path.addRoundedRect(QRectF(one.x() - 3, one.y(), 6, line.dy()), 3, 3)
                ends = (one - QPointF(0, 1), other + QPointF(0, 1))
            for end in ends:
                path.addEllipse(end, 5, 5)
            painter.drawPath(path.simplified())
        else:
            rect = self.place_rect(index)
            # a tile to swap with keeps its face, only framed - its text had vanished
            # under a fill; an empty place is only framed too
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for pen in accent_pen(painter, colour, colour["tile"], 3, Qt.PenStyle.DashLine):
                painter.setPen(pen)
                painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 6, 6)
        painter.restore()

    def landing_line(self, index: int, after: bool = False) -> QLineF:
        """The landing bar for a drop before ``index``: down the edge of a tile on a
        page, across the edge of a row in a list. With ``after`` the pointer is over the
        tile before it, and the bar is at that tile's far edge, where the pointer is -
        the start of the next row or page had been out of view when that page was
        scrolled away."""
        last = len(self.sheet.entries) - 1
        if index > last or (after and index > 0):
            rect = self.place_rect(max(min(index, last + 1) - 1, 0))
            end = last >= 0
        else:
            rect = self.place_rect(index)
            end = False
        if self.sheet.laid_grid()[0] == 1:
            y = rect.bottom() + SPACING / 2 if end else rect.top() - SPACING / 2
            return QLineF(rect.left() - 3, y, rect.right() + 3, y)
        x = rect.right() + SPACING / 2 if end else rect.left() - SPACING / 2
        return QLineF(x, rect.top() - 3, x, rect.bottom() + 3)

    def held_size(self) -> tuple:
        """The held tile's size: a tile's own, and a list's row no wider than a big
        tile - as wide as the list, it hung far past the dialog beside the pointer."""
        if self.sheet.scrolls:
            return min(self.tile[0], TILE_MAX[0]), self.tile[1]
        return self.tile

    def held_shape(self, count: int) -> QRegion:
        """The held tile's outline, and its count badge's: the HeldTile window's mask."""
        x, y = 10, 10
        width, height = (int(v) for v in self.held_size())
        shape = QRegion(x, y, width + 2, height + 2, QRegion.RegionType.Rectangle)
        corner = 3                                     # trim the rounded corners a little
        for cx, cy in ((x, y), (x + width + 2 - corner, y), (x, y + height + 2 - corner),
                       (x + width + 2 - corner, y + height + 2 - corner)):
            shape -= QRegion(cx, cy, corner, corner)
        if count > 1:
            shape += QRegion(x + width - 16, y - 8, 27, 19, QRegion.RegionType.Ellipse)
        return shape

    def held_picture(self, entry, count: int) -> QPixmap:
        """The held tile as a picture, with its shadow and the count of what it carries,
        for `HeldTile`."""
        colour = colours(self.palette())
        small = QFont(self.font())
        small.setPointSizeF(max(6.0, self.font().pointSizeF() * 0.85))
        ratio = self.devicePixelRatioF()
        margin = 14
        tile = self.held_size()
        width, height = tile[0] + 2 * margin, tile[1] + 2 * margin
        picture = QPixmap(round(width * ratio), round(height * ratio))
        picture.setDevicePixelRatio(ratio)
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(margin - 4, margin - 4, *tile)
        painter.setBrush(colour["tile"])
        for pen in accent_pen(painter, colour, colour["tile"], 2):
            painter.setPen(pen)
            painter.drawRoundedRect(rect, 6, 6)
        if entry is None:
            font = QFont(small)
            font.setItalic(True)
            painter.setFont(font)
            painter.setPen(colour["caption"])
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, tr("empty place"))
        else:
            self._face(painter, rect, entry, colour, small)
        if count > 1:
            painter.setFont(small)
            badge = QRectF(rect.right() - 16, rect.top() - 8, 26, 18)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colour["picked"])
            painter.drawRoundedRect(badge, 9, 9)
            painter.setPen(colour["picked_text"])
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(count))
        painter.end()
        return picture

    def _tile(self, painter: QPainter, index: int, colour: dict, small: QFont):
        rect = self.place_rect(index)
        entries = self.sheet.entries
        picked = index == self.sheet.current
        painter.save()
        if index >= len(entries):
            # past the last button: room, not a place
            painter.setPen(QPen(colour["free"], 1, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
            painter.restore()
            return
        entry = entries[index]
        drag = self.sheet.drag
        if drag is not None and drag["source"] == index:
            painter.setPen(QPen(colour["free"], 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)
            painter.restore()
            return
        if entry is None:
            painter.setPen(QPen(colour["frame"] if picked else colour["free"],
                                2 if picked else 1.2, Qt.PenStyle.DashLine))
            painter.setBrush(colour["picked"] if picked else Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)
            font = QFont(small)
            font.setItalic(True)
            painter.setFont(font)
            painter.setPen(colour["picked_text"] if picked else colour["page_text"])
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, tr("empty place"))
        else:
            painter.setBrush(colour["picked"] if picked else colour["tile"])
            if picked:
                for pen in accent_pen(painter, colour, colour["page"],
                                      2 if colour["picked_fill"] else 3):
                    painter.setPen(pen)
                    painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 6, 6)
            else:
                painter.setPen(QPen(colour["border"], 1))
                painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 6, 6)
            self._face(painter, rect, entry, colour, small, picked)
        if picked and self.hasFocus():
            # the style's own focus frame
            option = QStyleOptionFocusRect()
            option.initFrom(self)
            option.rect = rect.adjusted(-3, -3, 3, 3).toRect()
            option.backgroundColor = colour["page"]
            self.style().drawPrimitive(QStyle.PrimitiveElement.PE_FrameFocusRect, option,
                                       painter, self)
        painter.restore()

    def _face(self, painter: QPainter, rect: QRectF, entry, colour: dict, small: QFont,
              picked: bool = False):
        paint_face(painter, rect, self.sheet.describe(entry), colour, self.font(), small,
                   picked)

    # - input -------------------------------------------------------------------
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            index = self.place_at(event.position())
            if 0 <= index < len(self.sheet.entries):
                self.sheet.set_current(index)
                self._press = (event.position(), index) if self.sheet.free(index) else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        press = getattr(self, "_press", None)
        if self.sheet.drag is None and press is not None and \
                event.buttons() & Qt.MouseButton.LeftButton and \
                (event.position() - press[0]).manhattanLength() >= \
                QApplication.startDragDistance():
            self.sheet.begin_drag(self.sheet.entries[press[1]], source=press[1])
        if self.sheet.drag is not None:
            self.sheet.update_drag(event.globalPosition())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._press = None
        if self.sheet.drag is not None and event.button() == Qt.MouseButton.LeftButton:
            self.sheet.update_drag(event.globalPosition())
            self.sheet.finish_drag()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        index = self.place_at(event.position())
        if 0 <= index < len(self.sheet.entries):
            self.sheet.set_current(index)
            self.sheet.edit_requested.emit(index)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if self.sheet.current < 0 and self.sheet.entries and self.sheet.drag is None:
            self.sheet.set_current(0)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()

    def keyPressEvent(self, event):
        if self.sheet.drag is not None:
            if event.key() == Qt.Key.Key_Escape:
                self.sheet.cancel_drag()
            else:
                self.sheet.update_drag()          # Alt pressed or let go
            return
        if not self.sheet.key(event.key(), event.modifiers()):
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if self.sheet.drag is not None:
            self.sheet.update_drag()
            return
        super().keyReleaseEvent(event)


class ScreenSheet(QScrollArea):
    """A remote's screen pages for `entries` - the page's own list, None for a gap - in a
    `grid` of (columns, rows). `describe(entry)` gives a tile its (text, caption, icon).

    Signals: `current_changed(index)` when the pick moves; `moved(from, to)` once the
    owner should move an entry (it moves its own list and calls `set_entries`);
    `remove_requested(index)` and `edit_requested(index)` from the keyboard."""

    current_changed = pyqtSignal(int)
    moved = pyqtSignal(int, int)
    remove_requested = pyqtSignal(int)
    edit_requested = pyqtSignal(int)
    exchanged = pyqtSignal(int, int)          # a tile and another place change places
    dropped_in = pyqtSignal(str, int)         # what a list dragged in: insert/fill, where
    hint = pyqtSignal(str)                    # what a drop here would do; "" when none

    def __init__(self, grid: tuple = (2, 3), describe: Callable | None = None, parent=None):
        super().__init__(parent)
        self.grid = tuple(grid)
        self.entries: list = []
        self.current = -1
        self.describe = describe or (lambda entry: (str(entry[1]), "", None))
        self.canvas = SheetCanvas(self)
        self.setWidget(self.canvas)
        self.setWidgetResizable(False)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        # behind the pages the theme's Base, as behind a list's rows; a page is Window
        self.viewport().setBackgroundRole(QPalette.ColorRole.Base)
        self.viewport().setAutoFillBackground(True)
        self.canvas.setBackgroundRole(QPalette.ColorRole.Base)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusProxy(self.canvas)
        self.setMinimumSize(QSize(2 * (TILE_MIN[0] + PAD) + SPACING + 24, 160))
        self.setAccessibleName(tr("Screen pages"))
        self.gaps = True                   # whether a drop may fill an empty place
        self.fixed = 0                     # leading places the remote puts there itself
        self.fixed_end = 0                 # and the same at the end
        self.holds_favourites = False      # what the hint calls the tiles after a drop
        self.in_view = None                # pages tiles are sized to keep in view; all
        # a list the remote scrolls one place at a time: one
        # column of every place, `grid`'s rows in view, no pages
        self.scrolls = False
        self.drag = None
        self.held = None                   # the HeldTile window, made at the first drag
        self._scroller = QTimer(self)
        self._scroller.setInterval(SCROLL_EVERY_MS)
        self._scroller.timeout.connect(self._scroll_tick)

    # - what is shown -----------------------------------------------------------
    @property
    def per_page(self) -> int:
        if self.scrolls:                   # every place, and one for the next at the end
            return len(self.entries) + 1
        return self.grid[0] * self.grid[1]

    def laid_grid(self) -> tuple[int, int]:
        """The grid a page is drawn in: the remote's, or a scrolling list's one column
        of every place."""
        return (1, self.per_page) if self.scrolls else self.grid

    def heading(self, page: int) -> str:
        if self.scrolls:
            rows = self.grid[1]
            return tr("About {rows} in view - the list scrolls one at a time", rows=rows)
        return tr("Page {page}", page=page + 1)

    def where(self, index: int) -> str:
        """"page 2, place 3", or a scrolling list's "place 7"."""
        page, place = self.place_of(index)
        return tr("place {place}", place=place) if self.scrolls else \
            tr("page {page}, place {place}", page=page, place=place)

    def pages(self) -> int:
        return max(1, -(-len(self.entries) // self.per_page))

    def free(self, index: int) -> bool:
        """Whether the entry at ``index`` is the owner's to move and change, not one the
        remote puts there itself."""
        return self.fixed <= index < len(self.entries) - self.fixed_end

    def place_of(self, index: int) -> tuple[int, int]:
        """(page, place), both from 1."""
        page, slot = divmod(index, self.per_page)
        return page + 1, slot + 1

    def set_entries(self, entries: list, current: int | None = None):
        self.entries = list(entries)
        if current is not None:
            self.current = current
        if self.current >= len(self.entries):
            self.current = len(self.entries) - 1
        self._lay_out()
        self._announce()
        self.current_changed.emit(self.current)

    def set_current(self, index: int):
        index = max(-1, min(index, len(self.entries) - 1))
        if index == self.current:
            return
        self.current = index
        self.canvas.update()
        self.show_current()
        self._announce()
        self.current_changed.emit(index)

    def show_current(self):
        """Scroll the picked place into view."""
        if self.current >= 0:
            rect = self.canvas.place_rect(self.current)
            self.ensureVisible(int(rect.center().x()), int(rect.center().y()),
                               int(rect.width() / 2) + 4, int(rect.height() / 2) + HEAD)

    def describe_place(self, index: int) -> str:
        """The picked place in words, for a screen reader and the fields row."""
        if not 0 <= index < len(self.entries):
            return ""
        where = self.where(index)
        entry = self.entries[index]
        if entry is None:
            return tr("Empty place, {where}", where=where)
        text, caption, _icon = self.describe(entry)
        if caption:
            return tr("Button {text}, sends {command}, {where}", text=text or caption,
                      command=caption, where=where)
        return tr("Button {text}, {where}", text=text or caption, where=where)

    def _announce(self):
        self.canvas.setAccessibleName(self.describe_place(self.current) or tr("Screen pages"))
        self.canvas.setAccessibleDescription(
            trn("{places} places on {n} page", "{places} places on {n} pages", self.pages(),
                places=len(self.entries)))

    def _lay_out(self):
        viewport = self.viewport()
        self.canvas.lay_out(viewport.width(), viewport.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay_out()

    # - the keyboard --------------------------------------------------------------
    def key(self, key, modifiers) -> bool:
        """Act on a key; False for one this does not take."""
        if not self.entries:
            return False
        columns, rows = self.grid
        moving = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        here = max(self.current, 0)
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1,
                Qt.Key.Key_Up: -columns, Qt.Key.Key_Down: columns}.get(key)
        if step is not None:
            target = max(0, min(len(self.entries) - 1, here + step))
            if moving:
                if self.free(self.current) and self.free(target) and target != self.current:
                    self.moved.emit(self.current, target)
            else:
                self.set_current(target)
            return True
        if key == Qt.Key.Key_Home:
            self.set_current(0)
        elif key == Qt.Key.Key_End:
            self.set_current(len(self.entries) - 1)
        elif key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            step = self.per_page if key == Qt.Key.Key_PageDown else -self.per_page
            self.set_current(max(0, min(len(self.entries) - 1, here + step)))
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.free(self.current):
            self.remove_requested.emit(self.current)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2) and \
                self.free(self.current):
            self.edit_requested.emit(self.current)
        else:
            return False
        return True

    # - dragging ----------------------------------------------------------------
    def begin_drag(self, entry, source: int | None = None, count: int = 1):
        """Start holding `entry` - the tile at `source`, or `count` commands from a list
        when `source` is None. The pointer is followed with `update_drag`."""
        self.drag = {"entry": entry, "source": source, "count": count, "point": None,
                     "global": None, "target": None, "after": False,
                     "picture": self.canvas.held_picture(entry, count),
                     "shape": self.canvas.held_shape(count)}
        if self.held is None:
            self.held = HeldTile()
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
        if source is not None:
            # a tile's drag takes the keys (Escape, Alt); one from a list leaves them
            # with the list and the pick as it was, until the drop
            self.canvas.setFocus()
        self._scroller.start()
        self.canvas.update()

    def update_drag(self, global_point=None):
        """Follow the pointer at `global_point` (screen coordinates); with None, again at
        the last one - Alt was pressed or let go, or the sheet scrolled under it."""
        drag = self.drag
        if drag is None:
            return
        if global_point is not None:
            drag["global"] = QPointF(global_point)
        if drag["global"] is None:
            return
        inside = self.viewport().rect().contains(
            self.viewport().mapFromGlobal(drag["global"].toPoint()))
        point = self.canvas.mapFromGlobal(drag["global"].toPoint())
        drag["point"] = QPointF(point) if inside else None
        alt = bool(QGuiApplication.queryKeyboardModifiers() & Qt.KeyboardModifier.AltModifier)
        drag["target"] = self._target(QPointF(point), alt) if inside else None
        bottom = self.viewport().mapToGlobal(self.viewport().rect().bottomLeft()).y()
        above = drag["global"].y() + self.canvas.tile[1] + 14 > bottom
        self.held.show_at(drag["picture"], drag["global"], drag["shape"], above)
        self.hint.emit(self._hint(drag["target"]))
        self.canvas.update()

    def finish_drag(self):
        """Drop what is held where the pointer is; outside the sheet, nothing happens."""
        drag = self._end_drag()
        if drag is None or drag["target"] is None:
            return
        kind, index = drag["target"]
        source = drag["source"]
        if source is None:
            self.dropped_in.emit(kind, index)
        elif kind == "insert":
            self.moved.emit(source, index - 1 if index > source else index)
        else:
            self.exchanged.emit(source, index)

    def cancel_drag(self):
        """Put the held tile back where it was (Escape)."""
        self._end_drag()

    def _end_drag(self):
        drag, self.drag = self.drag, None
        if drag is not None:
            QApplication.restoreOverrideCursor()
        if self.held is not None:
            self.held.hide()
        self._scroller.stop()
        self.hint.emit("")
        self.canvas.update()
        return drag

    def _target(self, point: QPointF, alt: bool):
        """("insert", before which index), ("fill", an empty place), ("swap", a tile) -
        or None where a drop would change nothing."""
        drag = self.drag
        entries = self.entries
        places = self.pages() * self.per_page
        index, best = -1, None
        for place in range(places):
            rect = self.canvas.place_rect(place).adjusted(-SPACING, -SPACING,
                                                          SPACING, SPACING)
            if rect.contains(point):
                index = place
                break
            centre = self.canvas.place_rect(place).center()
            distance = (centre - point).manhattanLength()
            if best is None or distance < best:
                index, best = place, distance
        if index < 0:
            return None
        source = drag["source"]
        if index < self.fixed:
            index = self.fixed            # nothing goes before what the remote puts first
            point = QPointF(self.canvas.place_rect(index).left(), point.y())
        if index >= len(entries) - self.fixed_end:
            target = ("insert", len(entries) - self.fixed_end)     # nor after what it puts last
        elif index != source and entries[index] is None and self.gaps:
            target = ("fill", index)
        elif alt and source is not None and index != source:
            target = ("swap", index)
        else:
            rect = self.canvas.place_rect(index)
            # a list's rows stack: the lower half of one is after it
            drag["after"] = (point.y() >= rect.center().y() if self.laid_grid()[0] == 1
                             else point.x() >= rect.center().x())
            target = ("insert", index + 1 if drag["after"] else index)
        if source is not None and target[0] == "insert" and target[1] in (source, source + 1):
            return None
        return target

    def _name(self, entry) -> str:
        if entry is None:
            return tr("the empty place")
        text, caption, _icon = self.describe(entry)
        return text or caption or tr("the button")

    def _hint(self, target) -> str:
        """What a drop here would do, in words (every form is in built/stage-3.md)."""
        drag = self.drag
        if drag is None:
            return ""
        count = drag["count"]
        many = count > 1
        # tr: {what} in these is a button's own text, or "the button", "the empty place"
        what = self._name(drag["entry"])
        if target is None:
            return tr("Not here: let go to put it back.") if drag["source"] is not None \
                else tr("Not here: let go to add nothing.")
        kind, index = target
        if kind == "fill":
            if many:
                return tr("Over an empty place: the first of the {count} commands fills it and the "
                          "other {others} follow it.", count=count, others=count - 1)
            return tr("Over an empty place: {what} fills it. Nothing else moves.", what=what)
        if kind == "swap":
            other = self._name(self.entries[index])
            return tr("{alt} held: {what} and {other} change places. Nothing else moves.",
                      alt=modifier('alt'), what=what, other=other)
        if index >= len(self.entries):
            return trn("Drop here: the {n} commands go at the end.", count) if many else \
                tr("Drop here: {what} goes at the end.", what=what)
        page = self.place_of(index)[0]
        before = self._name(self.entries[index])
        elsewhere = (not self.scrolls and (
            drag["source"] is None or self.place_of(drag["source"])[0] != page))
        if many:
            goes = (trn("Drop here: the {n} commands go on page {page}, before {before}", count,
                        page=page, before=before) if elsewhere else
                    trn("Drop here: the {n} commands go before {before}", count, before=before))
        else:
            goes = (tr("Drop here: {what} goes on page {page}, before {before}", what=what,
                       page=page, before=before) if elsewhere else
                    tr("Drop here: {what} goes before {before}", what=what, before=before))
        moves = (trn("{before} and the favourites after it move one place on.",
                     "{before} and the favourites after it move {n} places on.", count,
                     before=before) if self.holds_favourites else
                 trn("{before} and the buttons after it move one place on.",
                     "{before} and the buttons after it move {n} places on.", count,
                     before=before))
        return f"{goes}; {moves}"

    def _scroll_tick(self):
        """Scroll while a drag is held near the top or bottom edge."""
        drag = self.drag
        if drag is None or drag["global"] is None:
            return
        y = self.viewport().mapFromGlobal(drag["global"].toPoint()).y()
        bar = self.verticalScrollBar()
        if 0 <= y < SCROLL_EDGE:
            step = -SCROLL_STEP
        elif self.viewport().height() - SCROLL_EDGE < y <= self.viewport().height():
            step = SCROLL_STEP
        else:
            return
        before = bar.value()
        bar.setValue(before + step)
        if bar.value() != before:
            self.update_drag()
