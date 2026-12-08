"""A Harmony 688 screen drawn as the remote's firmware draws it, to look at before flashing.

Only the screen types worked out from the firmware are drawn; another is refused rather
than guessed at, since a preview that is wrong looks the same as one that is right.

Format reference: docs/harmony_688/screens.md
"""
from __future__ import annotations

from . import bmbm, drawing

WIDTH, ROWS = drawing.WIDTH, 6
PICTURE, LIST, PAGE, QUESTION, FAVORITES = 3, 4, 6, 9, 10
HALF = 41                    # a two-column item's left half ends here, its right starts at 43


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


def _placed(columns: list[int], left: int, right: int, align: int, selected: bool
            ) -> list[int]:
    """A line between `left` and `right`: from the left (1), against the right (2) or
    centred (3); from the left if it does not fit. Only its own columns are returned."""
    width = right - left
    if align == 1:
        start = selected
    else:
        half = len(columns) if align == 2 else (len(columns) + width) >> 1
        start = selected if width - selected + 2 < half else width - half
    row = [0] * width
    for x, column in enumerate(columns[:max(width - start, 0)]):
        row[start + x] = column
    return row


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
    fonts, item_font = layout.u8(screen + 5), layout.u8(screen + 6)
    top, bottom = layout.u8(screen + 7), layout.u8(screen + 8)
    offsets = {bit: offset for bit, offset, _size in bmbm.item_fields(flags)}

    def field(item: int, bit: int) -> int | None:
        return layout.target(screen + bmbm.SCREEN_HEAD + item * size + offsets[bit])

    def label(item: int) -> bytes:
        at = field(item, 1)
        return layout.payload[at:layout.payload.index(0, at)] if at is not None else b""

    if kind == PICTURE:
        pages = drawing.decode_bitmap(layout.payload, field(0, 3))
        return [(page + [0] * WIDTH)[:WIDTH] for page in (pages + [[]] * ROWS)[:ROWS]]
    if kind in (PAGE, QUESTION):
        return _two_columns(layout, kind, count, fonts, item_font, top, bottom, label,
                            first, selected)
    if kind == FAVORITES:
        return _from_the_left(layout, count, fonts, item_font, top, bottom, label, first,
                              selected)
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
            band = _centred(_columns(layout, _font(layout, item_font & 0xF), label(item)), lit)
            # an item is drawn four rows down, across two pages; selected, inverted
            mask = 0xFF if lit else 0
            pages.append([(column << 4 & 0xFF) ^ mask for column in band])
            pages.append([(column >> 4) ^ mask for column in band])
        item += 1
        row += 2
    return pages[:ROWS]


def _two_columns(layout, kind, count, fonts, item_font, top, bottom, label, first, selected):
    """Types 6 and 9: two or four pages of text lines, then the items two to a band, the
    left one from the left edge and the right one against the right."""
    pages = []
    for row in range(2 if kind == PAGE else 4):
        if row < top + bottom:
            font = _font(layout, fonts >> 4 if row < top else fonts & 0xF)
            pages.append(_centred(_columns(layout, font, label(row)), False))
        else:
            pages.append([0] * WIDTH)
    font = _font(layout, item_font >> 4 if item_font >> 4 != 0xF else item_font & 0xF)
    item = top + bottom + 2 * first
    while len(pages) < ROWS:
        band = [0] * WIDTH
        lit = []
        for side, (left, right, align) in enumerate(((0, HALF, 1), (HALF + 2, WIDTH, 2))):
            if item + side >= count:
                continue
            on = item + side - top - bottom == selected
            placed = _placed(_columns(layout, font, label(item + side)), left, right, align, on)
            band[left:right] = placed
            if on:
                lit.append((left, right))
        for half in (lambda c: c << 4 & 0xFF, lambda c: c >> 4):
            page = [half(column) for column in band]
            for left, right in lit:
                page[left:right] = [c ^ 0xFF for c in page[left:right]]
            pages.append(page)
        item += 2
    return pages[:ROWS]


def _from_the_left(layout, count, fonts, item_font, top, bottom, label, first, selected):
    """Type 10 (0x010C76, 0x01155C): each text line on a page of its own, then the items,
    every line from the left edge (a selected one a column in). Where the items start on
    an odd page, the first is a line on that page, selected inverted across the page; the
    rest are drawn four rows down across two pages, selected inverted only from the row
    above the letters to the row below them (masks F8 and 0F). Past the last item the
    pages are blank."""
    def placed(item):
        lit = item - top - bottom == selected
        font = _font(layout, item_font & 0xF)
        return _placed(_columns(layout, font, label(item)), 0, WIDTH, 1, lit), lit

    pages = []
    for line in range(top + bottom):
        font = _font(layout, fonts >> 4 if line < top else fonts & 0xF)
        pages.append(_placed(_columns(layout, font, label(line)), 0, WIDTH, 1, False))
    item = top + bottom + first
    tight = len(pages) % 2 == 1
    if tight:
        if item < count:
            band, lit = placed(item)
            pages.append([c ^ 0xFF for c in band] if lit else band)
        else:
            pages.append([0] * WIDTH)
        item += 1
    while len(pages) < ROWS:
        if item >= count:
            pages += [[0] * WIDTH, [0] * WIDTH]
        else:
            band, lit = placed(item)
            upper, lower = (0xF8, 0x0F) if tight else (0xFF, 0xFF)
            pages.append([(c << 4 & 0xFF) ^ (upper if lit else 0) for c in band])
            pages.append([(c >> 4) ^ (lower if lit else 0) for c in band])
        item += 1
    return pages[:ROWS]
