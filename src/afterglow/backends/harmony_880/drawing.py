"""An 880's drawing programs, one instruction at a time: the reader is the GSPM family's
(ui_index.py), and this writes back what it read.

Text is one byte a character, every byte but the terminator a glyph's code: arch 8 has no
two-byte codes, as the One and the 650 have.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

import struct

from . import gspm

END, RECTANGLE, BITMAP, PICTURE_REGION, TEXT, INLINE_TEXT = range(6)
ATTRIBUTE, ATOM, SWITCH, JUMP, INVERT = 0x10, 0x11, 0x12, 0x14, 0x15


def glyph_codes(stored: bytes) -> list[int]:
    """The codes a stored line of glyphs holds."""
    return list(stored)


def glyphs_end(payload: bytes, offset: int) -> int:
    """Where a zero-terminated line of glyphs ends (its terminator), or -1."""
    return payload.find(b"\x00", offset)


def pointer(offset: int) -> bytes:
    """An offset into the image as the 24-bit address it holds."""
    return (gspm.BASE + offset).to_bytes(3, "little")


def encode(item: dict) -> bytes:
    """The bytes of one instruction, as ui_index.drawing_program reads it."""
    kind = item["opcode"]
    if kind == "end":
        return bytes([END])
    if kind == "jump":
        return bytes([JUMP]) + pointer(item["target"])
    if kind == "attribute":
        return bytes([ATTRIBUTE, item["value"]])
    if kind in ("bitmap", "text"):
        return (bytes([BITMAP if kind == "bitmap" else TEXT, item["x"], item["y"]])
                + pointer(item["target"]))
    if kind == "picture_region":
        return bytes([PICTURE_REGION, item["x"], item["y"], item["source_x"],
                      item["source_y"], item["width"], item["height"]]) + pointer(item["target"])
    if kind == "inline_text":
        return bytes([INLINE_TEXT, item["x"], item["y"]]) + bytes.fromhex(item["glyphs"]) + b"\0"
    if kind == "atom":
        return bytes([ATOM]) + struct.pack("<HB", item["operand"], item["category"])
    if kind == "rectangle":
        return bytes([RECTANGLE, item["x"], item["y"], item["width"], item["height"]]) \
            + struct.pack("<H", item["color"])
    if kind == "invert":
        return bytes([INVERT, item["x"], item["y"], item["width"], item["height"]])
    if kind == "switch":
        out = bytearray([SWITCH, item["selector"], len(item["cases"])])
        for value, target in item["cases"]:
            out += bytes([value]) + pointer(target)
        out.append(len(item["ranges"]))
        for low, high, target in item["ranges"]:
            out += bytes([low, high]) + pointer(target)
        return bytes(out)
    raise ValueError(f"no arch-8 drawing instruction is a {kind!r}")
