"""Read an 880's screens and drawing programs, by the GSPM family's shared rules.

A screen slot names no touch template. Two drawing opcodes are arch 8's: `03` copies a
region of a picture to the screen and `15` inverts a rectangle; the One's `16` and `17`,
a call and its return, do not exist here and end a program as any unknown byte does.

Format reference: docs/harmony_880/image.md, docs/harmony_one/drawing.md
"""
# ruff: noqa: F821 - share() brings the family's names into this module
from .._gspm import share

share(globals(), "ui_index")

SLOT_LEAD = 0


def _picture_region(payload, at, cursor):
    if cursor + 9 > len(payload):
        return None
    x, y, source_x, source_y, width, height = payload[cursor:cursor + 6]
    return {"offset": at, "opcode": "picture_region", "x": x, "y": y,
            "source_x": source_x, "source_y": source_y, "width": width, "height": height,
            "target": _relative(payload, cursor + 6, "drawing opcode 0x03")}, cursor + 9


def _invert(payload, at, cursor):
    if cursor + 4 > len(payload):
        return None
    x, y, width, height = payload[cursor:cursor + 4]
    return {"offset": at, "opcode": "invert", "x": x, "y": y, "width": width,
            "height": height}, cursor + 4


OWN_OPCODES = {0x03: _picture_region, 0x15: _invert, 0x16: None, 0x17: None}
