"""How a line stands out in the Flash tab's log.

Today only one kind does: the ask to unplug the remote and plug it back in, or to plug
one in (concord's REPLUG_* and PLUG_IN_* lines), which people read past when it was
three plain lines among the rest.
It is bold, in a colour taken from the window's palette so it reads on a light and on a
dark background, and it is inserted as plain text, never read as markup.

`colour` already knows the other kinds a log line could be (an error, a warning, done);
they are not applied yet.
"""
from __future__ import annotations

from .. import concord
from ..qt.QtGui import QColor, QFont, QPalette, QTextCharFormat, QTextCursor

ASK, ERROR, WARNING, DONE = "ask", "error", "warning", "done"
# hue in degrees, saturation 0-1: amber for what the person has to do (and warnings),
# red for errors, green for done
HUES = {ASK: (32, 0.95), WARNING: (32, 0.95), ERROR: (2, 0.75), DONE: (130, 0.6)}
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
    palette's Base: darker on a light background, lighter on a dark one."""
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
    """The kind of a line that stands out, or None for a plain one."""
    if line in (concord.REPLUG_ASK, concord.REPLUG_BACK, concord.PLUG_IN_ASK) or any(
            line.startswith(reminder.split(":")[0] + ":") for reminder in (
                concord.REPLUG_REMIND_PLUG, concord.PLUG_IN_REMIND)):
        return ASK
    return None


def append(box, line: str) -> None:
    """`line` at the end of the log box (a QTextEdit), standing out if its kind does."""
    kind = kind_of(line)
    if kind is None:
        box.append(line)
        return
    cursor = box.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    if not box.document().isEmpty():
        cursor.insertBlock()
    styled = QTextCharFormat()
    styled.setFontWeight(QFont.Weight.Bold)
    styled.setForeground(colour(kind, box.palette()))
    cursor.insertText(line, styled)
    # the next line is plain again: append() takes the format at the end
    cursor.setCharFormat(QTextCharFormat())
    box.setTextCursor(cursor)
    box.setCurrentCharFormat(QTextCharFormat())


def text_colour(kind: str, widget) -> str:
    """A style sheet colour for a status label, from `colour` of the widget's palette:
    a fixed dark red (#b00020) or green was close to invisible on a dark theme."""
    return f"color: {colour(kind, widget.palette()).name()};"
