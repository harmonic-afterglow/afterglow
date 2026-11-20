"""Pictures and glyphs in the Harmony 688's own terms: column bytes on eight-row pages.

The scaffold keeps pictures as PNG files and the typeface as a BDF font, so either can be
edited with ordinary tools; a build turns them into what the configuration holds. Both go
through the standard library only (`afterglow.imaging`, `afterglow.bdf`), as the format
layer takes no dependency.

Format reference: docs/harmony_688/configuration.md
"""
from __future__ import annotations

from ... import imaging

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


def shades(data: bytes) -> list[list[float]]:
    """A PNG's rows as grey levels, 0 black to 255 white, laid over white where it is
    transparent; colour weighed as the eye weighs it."""
    image = imaging.decode(data)
    return [[255 - alpha / 255 * (255 - (0.299 * red + 0.587 * green + 0.114 * blue))
             for red, green, blue, alpha in row] for row in image["rows"]]


def fitted(rows: list[list[float]], width: int, height: int) -> list[list[float]]:
    """`rows` shrunk to fit `width` x `height`, its proportions kept, each new pixel the
    average of the area it covers; a picture that fits already is left as it is."""
    source_h, source_w = len(rows), len(rows[0])
    factor = min(width / source_w, height / source_h, 1.0)
    if factor == 1.0:
        return rows
    new_w, new_h = max(1, round(source_w * factor)), max(1, round(source_h * factor))
    out = []
    for y in range(new_h):
        top, bottom = y * source_h / new_h, (y + 1) * source_h / new_h
        line = []
        for x in range(new_w):
            left, right = x * source_w / new_w, (x + 1) * source_w / new_w
            total = weight = 0.0
            for sy in range(int(top), min(source_h, -int(-bottom // 1))):
                cover_y = min(bottom, sy + 1) - max(top, sy)
                for sx in range(int(left), min(source_w, -int(-right // 1))):
                    cover = cover_y * (min(right, sx + 1) - max(left, sx))
                    total += rows[sy][sx] * cover
                    weight += cover
            line.append(total / weight)
        out.append(line)
    return out


def dithered(rows: list[list[float]]) -> list[list[bool]]:
    """Grey levels as drawn pixels, Floyd-Steinberg: each pixel's error carried to the
    ones not yet decided. Black and white come through as they are."""
    rows = [list(row) for row in rows]
    out = []
    for y, row in enumerate(rows):
        line = []
        for x, level in enumerate(row):
            on = level < 128
            line.append(on)
            error = level - (0 if on else 255)
            for dx, dy, share in ((1, 0, 7), (-1, 1, 3), (0, 1, 5), (1, 1, 1)):
                if 0 <= x + dx < len(row) and y + dy < len(rows):
                    rows[y + dy][x + dx] += error * share / 16
        out.append(line)
    return out


def picture(data: bytes, width: int, height: int) -> list[list[int]]:
    """Any PNG as the remote can show it in a `width` x `height` box, as pages: in grey,
    shrunk to fit, dithered to black and white, centred. A black-on-white picture of
    the box's size comes through pixel for pixel."""
    drawn = dithered(fitted(shades(data), width, height))
    left, top = (width - len(drawn[0])) // 2, (height - len(drawn)) // 2
    pages = [[0] * width for _ in range(-(-height // PAGE))]
    for y, row in enumerate(drawn):
        for x, on in enumerate(row):
            if on:
                pages[(top + y) // PAGE][left + x] |= 1 << ((top + y) % PAGE)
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
