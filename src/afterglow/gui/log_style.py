"""How lines look in the Flash tab's log.

A few kinds of line stand out, and the rest are plain - a log where most lines are
coloured points at nothing:

- an ask, the person has something to do (concord's REPLUG_* and PLUG_IN_* lines):
  bold amber
- a warning or caution: amber, not bold, so that an ask still stands out from it
- an error: red; the line that says an operation failed: bold red
- the line that says an operation finished: green
- libconcord's own trace, were it shown: the palette's placeholder text, as it is

The hues are Afterglow's own, a stated exception to using the theme's colours: the
person who asked for them wanted them the same on every desktop. Their lightness is
still chosen against the log's Base, so each reads on a light and on a dark background
(WCAG AA), and is chosen again when the palette changes (`attach`).

What kind a line is comes with the line, from whoever wrote it, never from its words -
except concord's asks, which are concord's own constants (`kind_of`). Every line is
inserted as plain text, never read as markup.
"""
from __future__ import annotations

from ..i18n import translated
from .. import concord
from ..qt.QtCore import QEvent, QObject
from ..qt.QtGui import QColor, QFont, QPalette, QTextCharFormat, QTextCursor

ASK, ERROR, FAILED, WARNING, DONE, TRACE = (
    "ask", "error", "failed", "warning", "done", "trace")
KINDS = (ASK, ERROR, FAILED, WARNING, DONE, TRACE)     # a block's user state is the index
BOLD = {ASK, FAILED}
# hue in degrees, saturation 0-1: amber for what the person has to do (and warnings),
# red for errors, green for done
HUES = {ASK: (32, 0.95), WARNING: (32, 0.95), ERROR: (2, 0.75), FAILED: (2, 0.75),
        DONE: (130, 0.6)}
CONTRAST = 4.5                   # WCAG AA for normal text, against the log's background


def _luminance(colour: QColor) -> float:
    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    return (0.2126 * channel(colour.red()) + 0.7152 * channel(colour.green())
            + 0.0722 * channel(colour.blue()))


def contrast(one: QColor, other: QColor) -> float:
    light, dark = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def colour(kind: str, palette: QPalette) -> QColor:
    """The kind's hue at the lightness nearest the middle that still reads against the
    palette's Base: darker on a light background, lighter on a dark one. The trace takes
    the palette's placeholder text as it is."""
    if kind == TRACE:
        return palette.color(QPalette.ColorRole.PlaceholderText)
    base = palette.color(QPalette.ColorRole.Base)
    hue, saturation = HUES[kind]
    toward_dark = _luminance(base) > 0.18
    lightness = 0.5
    candidate = QColor.fromHslF(hue / 360, saturation, lightness)
    while contrast(candidate, base) < CONTRAST and 0.0 < lightness < 1.0:
        lightness = max(0.0, lightness - 0.02) if toward_dark else min(1.0, lightness + 0.02)
        candidate = QColor.fromHslF(hue / 360, saturation, lightness)
    return candidate


def kind_of(line: str) -> str | None:
    """The kind of one of concord's own lines (the asks while it waits for a remote, and
    the word that it is still trying), or None."""
    if line in map(translated, (concord.REPLUG_ASK, concord.REPLUG_BACK, concord.PLUG_IN_ASK)):
        return ASK
    # a reminder is told by its words around the time left
    if any(line.startswith(start) and line.endswith(end) for start, end in (
            translated(reminder, left="\0").split("\0") for reminder in (
                concord.REPLUG_REMIND_UNPLUG, concord.REPLUG_REMIND_PLUG,
                concord.PLUG_IN_REMIND))):
        return ASK
    if line == translated(concord.REPLUG_HINT):
        return WARNING
    return None


def _format(kind: str | None, palette: QPalette) -> QTextCharFormat:
    styled = QTextCharFormat()
    if kind is not None:
        styled.setForeground(colour(kind, palette))
        if kind in BOLD:
            styled.setFontWeight(QFont.Weight.Bold)
    return styled


def append(box, line: str, kind: str | None = None) -> None:
    """`line` at the end of the log box (a QTextEdit), in the look of `kind` - or, given
    none, of concord's line it is, else plain. Only the first nonblank line of a failure is bold."""
    if kind is None:
        kind = kind_of(line)
    cursor = box.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    if not box.document().isEmpty():
        cursor.insertBlock()
    first = cursor.block()
    headline_pending = kind == FAILED
    if headline_pending:
        kind = ERROR
    cursor.insertText(line, _format(kind, box.palette()))
    state = KINDS.index(kind) if kind is not None else -1
    block = first
    while block.isValid():
        if headline_pending and block.text().strip():
            block.setUserState(KINDS.index(FAILED))
            _style_block(block, box.palette())
            headline_pending = False
        else:
            block.setUserState(state)
        if block == cursor.block():
            break
        block = block.next()
    # the next line starts plain
    cursor.setCharFormat(QTextCharFormat())
    box.setTextCursor(cursor)
    box.setCurrentCharFormat(QTextCharFormat())
    box.ensureCursorVisible()


def _style_block(block, palette: QPalette) -> None:
    cursor = QTextCursor(block)
    cursor.setPosition(block.position() + block.length() - 1, QTextCursor.MoveMode.KeepAnchor)
    cursor.setCharFormat(_format(KINDS[block.userState()], palette))


def recolour(box) -> None:
    """Give every styled line the colour for the box's palette now: the lightness that
    reads depends on the Base it was chosen against."""
    palette = box.palette()
    block = box.document().begin()
    while block.isValid():
        if 0 <= block.userState() < len(KINDS):
            _style_block(block, palette)
        block = block.next()


class _Recolour(QObject):
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.PaletteChange:
            recolour(watched)
        return False


def attach(box) -> None:
    """Recolour the box's lines whenever its palette changes - a theme switched while
    the log is shown."""
    box._log_style_filter = _Recolour(box)
    box.installEventFilter(box._log_style_filter)


def text_colour(kind: str, widget) -> str:
    """A style sheet colour for a status label, from `colour` of the widget's palette:
    a fixed dark red (#b00020) or green was close to invisible on a dark theme."""
    return f"color: {colour(kind, widget.palette()).name()};"
