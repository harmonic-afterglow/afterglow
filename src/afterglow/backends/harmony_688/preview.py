"""A Harmony 688 screen drawn as the remote's firmware draws it, to look at before flashing.

Only the screen types worked out from the firmware are drawn; another is refused rather
than guessed at, since a preview that is wrong looks the same as one that is right.

Format reference: docs/harmony_688/screens.md
"""
from __future__ import annotations

from . import bmbm, drawing

WIDTH, ROWS = drawing.WIDTH, 6
PICTURE, LIST = 3, 4


def _font(layout: bmbm.Layout, number: int) -> int:
    return layout.target(layout.target(5 + 4 * bmbm.FONTS) + 1 + 3 * number)


def _columns(layout: bmbm.Layout, font: int, text: bytes) -> list[int]:
    """The string's glyphs one blank column apart."""
    out: list[int] = []
    for code in text:
        glyph = layout.target(font + 2 + 3 * code)
        if glyph is None:
            continue
        if out:
            out.append(0)
        out += layout.payload[glyph + 1:glyph + 1 + layout.u8(glyph)]
    return out


def _centred(columns: list[int], selected: bool) -> list[int]:
    """Centred across the width, or from the left edge if it does not fit; a selected
    line's left edge is a column in."""
    half = (len(columns) + WIDTH) >> 1
    start = selected if WIDTH - selected + 2 < half else WIDTH - half
    row = [0] * WIDTH
    for x, column in enumerate(columns[:WIDTH - start]):
        row[start + x] = column
    return row


def render(layout: bmbm.Layout, number: int, first: int = 0, selected: int | None = None
           ) -> list[list[int]]:
    """Screen `number`'s six pages of column bytes, its list scrolled to item `first` of
    those that can be selected, `selected` the one highlighted."""
    screen = layout.target(layout.target(5 + 4 * bmbm.SCREENS) + 6 + 3 * number)
    count, kind = layout.u16(screen), layout.u8(screen + 2)
    size, flags = layout.u8(screen + 3), layout.u8(screen + 4)
    fonts, item_font = layout.u8(screen + 5), layout.u8(screen + 6) & 0xF
    top, bottom = layout.u8(screen + 7), layout.u8(screen + 8)
    fields = [bit for bit in bmbm.ITEM_FIELDS if flags >> bit & 1]

    def field(item: int, bit: int) -> int | None:
        return layout.target(screen + bmbm.SCREEN_HEAD + item * size
                             + bmbm.INSTRUCTION * (1 + fields.index(bit)))

    def label(item: int) -> bytes:
        at = field(item, 1)
        return layout.payload[at:layout.payload.index(0, at)] if at is not None else b""

    if kind == PICTURE:
        pages = drawing.decode_bitmap(layout.payload, field(0, 3))
        return [(page + [0] * WIDTH)[:WIDTH] for page in (pages + [[]] * ROWS)[:ROWS]]
    if kind != LIST:
        raise bmbm.NotUnderstood(f"screen {number} is of type {kind}, not drawn here yet")

    pages, row = [], 0
    for line in range(top + bottom):
        font = _font(layout, fonts >> 4 if line < top else fonts & 0xF)
        pages.append(_centred(_columns(layout, font, label(line)), False))
        row += 1
    if row % 2:
        pages.append([0] * WIDTH)
        row += 1
    item = top + bottom + first
    while row < ROWS:
        if item >= count:
            pages += [[0] * WIDTH, [0] * WIDTH]
        else:
            lit = item - top - bottom == selected
            band = _centred(_columns(layout, _font(layout, item_font), label(item)), lit)
            # an item is drawn four rows down, across two pages; selected, inverted
            mask = 0xFF if lit else 0
            pages.append([(column << 4 & 0xFF) ^ mask for column in band])
            pages.append([(column >> 4) ^ mask for column in band])
        item += 1
        row += 2
    return pages[:ROWS]
