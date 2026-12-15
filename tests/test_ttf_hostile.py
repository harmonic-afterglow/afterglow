"""A remote's text can be drawn from any font its owner picks, so the font reader meets
damaged and hostile files. Each must end in a ValueError that names the font - the error
every build path already reports - and never in a raw struct or index error, nor run for
hours on a character map or a glyph built to expand without end."""
from __future__ import annotations

import struct

import pytest

from afterglow import ttf


def _font(groups=((0x41, 0x41, 1),), glyphs=(b"",), loca_past_end=False) -> bytes:
    """A minimal TrueType font: the seven tables the reader needs, a format-12 map."""
    count = len(glyphs)
    glyf = b"".join(glyphs)
    offsets, at = [], 0
    for glyph in glyphs:
        offsets.append(at)
        at += len(glyph)
    offsets.append(at)
    if loca_past_end:                           # glyph 1 starts beyond the file
        offsets[1:] = [value + 1 << 16 for value in offsets[1:]]
    cmap12 = struct.pack(">HHIII", 12, 0, 16 + 12 * len(groups), 0, len(groups))
    cmap12 += b"".join(struct.pack(">III", *group) for group in groups)
    tables = {
        "cmap": struct.pack(">HHHHI", 0, 1, 3, 10, 12) + cmap12,
        "head": bytes(18) + struct.pack(">H", 1000) + bytes(30) + struct.pack(">hh", 1, 0),
        "hhea": bytes(4) + struct.pack(">h", 800) + bytes(27) + struct.pack(">H", count),
        "hmtx": struct.pack(">Hh", 500, 0) * count,
        "maxp": struct.pack(">IH", 0x5000, count),
        "loca": b"".join(struct.pack(">I", value) for value in offsets),
        "glyf": glyf,
    }
    directory = struct.pack(">4sHHHH", b"\x00\x01\x00\x00", len(tables), 0, 0, 0)
    body, start = b"", 12 + 16 * len(tables)
    for name, data in tables.items():
        directory += struct.pack(">4sIII", name.encode(), 0, start + len(body), len(data))
        body += data + bytes(-len(data) % 4)
    return directory + body


def _square() -> bytes:
    """One closed square contour: four on-curve points with 2-byte coordinates."""
    header = struct.pack(">hhhhh", 1, 0, 0, 100, 100) + struct.pack(">HH", 3, 0)
    flags = bytes([1, 1, 1, 1])
    xs = struct.pack(">hhhh", 0, 100, 0, -100)
    ys = struct.pack(">hhhh", 0, 0, 100, 0)
    return header + flags + xs + ys


def _self_composite(copies: int) -> bytes:
    """A composite glyph made of `copies` copies of itself (glyph 1)."""
    out = struct.pack(">hhhhh", -1, 0, 0, 100, 100)
    for index in range(copies):
        more = 0x20 if index < copies - 1 else 0
        out += struct.pack(">HHbb", 0x0002 | more, 1, 0, 0)
    return out


def test_a_sound_minimal_font_reads():
    face = ttf.TrueType(_font(glyphs=(b"", _square())), "test.ttf")
    assert face.glyph("A") == 1
    assert face.contours(1)


def test_a_glyph_past_the_end_of_the_file_is_a_named_value_error():
    face = ttf.TrueType(_font(glyphs=(b"", _square()), loca_past_end=True), "cut.ttf")
    with pytest.raises(ValueError, match="cut.ttf: this font is damaged"):
        face.contours(1)


def test_a_truncated_table_directory_is_a_named_value_error():
    data = _font(glyphs=(b"", _square()))
    with pytest.raises(ValueError, match="this font is damaged"):
        ttf.TrueType(data[:40], "short.ttf")


def test_a_character_map_bigger_than_unicode_is_refused():
    everything = (0, 0x10FFFF, 1)
    data = _font(groups=(everything, everything), glyphs=(b"", _square()))
    with pytest.raises(ValueError, match="more characters than Unicode"):
        ttf.TrueType(data, "huge.ttf")


def test_a_character_map_claiming_more_groups_than_it_holds_is_refused():
    data = bytearray(_font(glyphs=(b"", _square())))
    at = data.index(struct.pack(">HHI", 12, 0, 28)) + 12
    data[at:at + 4] = struct.pack(">I", 0xFFFFFFF)
    with pytest.raises(ValueError, match="runs past its end"):
        ttf.TrueType(bytes(data), "groups.ttf")


def test_a_glyph_that_contains_itself_is_refused_not_expanded():
    face = ttf.TrueType(_font(glyphs=(b"", _self_composite(4))), "loop.ttf")
    with pytest.raises(ValueError, match="more than 4096 parts"):
        face.contours(1)
