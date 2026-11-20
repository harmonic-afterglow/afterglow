"""Pictures and glyphs in the Harmony 688's own terms: column bytes on eight-row pages.

The scaffold keeps pictures as PNG files and the typeface as a BDF font, so either can be
edited with ordinary tools; a build turns them into what the configuration holds. Both go
through the standard library only (`afterglow.imaging`, `afterglow.bdf`), as the format
layer takes no dependency.

Format reference: docs/harmony_688/configuration.md
"""
from __future__ import annotations

from ... import imaging, monochrome

WIDTH, PAGE = 84, 8
RUN = 63                     # the longest run or literal one code can say
SHORTEST_BLANK = 3           # shorter runs of blank or black columns stay literal bytes
SHORTEST_REPEAT = 4          # and shorter runs of another byte

# a glyph's rows, from the top: the capital's seven above the baseline and one below
TOP_ROW, BOTTOM_ROW = 6, -1


def decode_bitmap(payload: bytes, at: int) -> list[list[int]]:
    """The pages of the bitmap at `at`, each a list of column bytes."""
    pages: list[list[int]] = [[]]
    while True:
        code = payload[at]
        at += 1
        if code == 0:
            return pages[:-1] if not pages[-1] else pages
        count = code & 0x3F
        if code < 0x40:
            pages[-1] += payload[at:at + count]
            at += count
        elif code == 0x40:
            pages.append([])
        elif code < 0x80:
            pages[-1] += [payload[at]] * count
            at += 1
        else:
            pages[-1] += [0 if code < 0xC0 else 0xFF] * count


def encode_bitmap(pages: list[list[int]]) -> bytes:
    """Each page closed with the next-page code, the last one too, as Logitech's are."""
    out = bytearray()
    for page in pages:
        literal: list[int] = []
        at = 0
        while at < len(page):
            value, end = page[at], at
            while end < len(page) and page[end] == value:
                end += 1
            left = end - at
            shortest = SHORTEST_BLANK if value in (0, 0xFF) else SHORTEST_REPEAT
            while left >= shortest:
                _flush(out, literal)
                count = min(left, RUN)
                if value == 0:
                    out.append(0x80 | count)
                elif value == 0xFF:
                    out.append(0xC0 | count)
                else:
                    out += bytes((0x40 | count, value))
                left -= count
            literal += [value] * left
            at = end
        _flush(out, literal)
        out.append(0x40)
    out.append(0)
    return bytes(out)


def _flush(out: bytearray, literal: list[int]) -> None:
    while literal:
        chunk = literal[:RUN]
        del literal[:RUN]
        out.append(len(chunk))
        out += bytes(chunk)


def pages_from_png(data: bytes) -> list[list[int]]:
    """A picture's pages: a dark, opaque pixel is a pixel drawn."""
    image = imaging.decode(data)
    if image["width"] != WIDTH or image["height"] % PAGE:
        raise ValueError(f"a Harmony 688 picture is {WIDTH} pixels wide and a whole number "
                         f"of {PAGE}-pixel rows tall, not {image['width']}x{image['height']}")
    rows = [[alpha >= 128 and red + green + blue < 3 * 128
             for red, green, blue, alpha in row] for row in image["rows"]]
    return [[sum(rows[top + bit][x] << bit for bit in range(PAGE)) for x in range(WIDTH)]
            for top in range(0, image["height"], PAGE)]


def png_from_pages(pages: list[list[int]]) -> bytes:
    black, white = (0, 0, 0, 255), (255, 255, 255, 255)
    return imaging.encode([[black if x < len(page) and page[x] >> bit & 1 else white
                            for x in range(WIDTH)]
                           for page in pages for bit in range(PAGE)])


def picture(data: bytes, width: int, height: int) -> list[list[int]]:
    """Any PNG as the remote can show it in a `width` x `height` box, as pages: the
    shared one-colour drawing (monochrome.py) - grey, shrunk to fit, dithered, centred."""
    pages = [[0] * width for _ in range(-(-height // PAGE))]
    for y, row in enumerate(monochrome.picture(data, width, height)):
        for x, on in enumerate(row):
            if on:
                pages[y // PAGE][x] |= 1 << (y % PAGE)
    return pages


def glyph_columns(glyph: dict) -> bytes:
    """A BDF glyph as the remote draws it: its advance less the column the firmware
    leaves between characters, a byte a column, the top row the least significant bit."""
    columns = [0] * max(glyph["advance"] - 1, glyph["x"] + glyph["width"], 0)
    for line, row in enumerate(glyph["rows"]):
        height = glyph["y"] + glyph["height"] - 1 - line
        if not BOTTOM_ROW <= height <= TOP_ROW:
            raise ValueError("a glyph reaches outside the eight rows the remote draws")
        for x, on in enumerate(row):
            if on:
                columns[glyph["x"] + x] |= 1 << (TOP_ROW - height)
    return bytes(columns)


def emboldened(columns: bytes) -> bytes:
    """Each column drawn again one to the right, as the bold of the 688's own fonts is."""
    if not any(columns):
        return columns
    return bytes(a | b for a, b in zip(columns + b"\0", b"\0" + columns))
