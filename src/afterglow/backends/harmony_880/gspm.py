"""The Harmony 880's `TPTP` image: its header, sections and checksum.

Architecture 8 is an older relative of the Harmony One's `GSPM` image, and the family's
shared readers address it by the One's section numbers. The module has the family's name
for that reason; the magic is `TPTP`, the end marker `DKDK`, the base `0x020000`, the
header word `0x1500`, and the key table opens with `WLWL` at `0x5f`. The master index has
the One's twenty places with two of them empty: section 8 and section 19, the touch
zones a remote without a touch screen has no use for.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

import struct


BASE = 0x020000
MAGIC = b"TPTP"
END_MARKER = b"DKDK"
HEADER_CONSTANT = 0x1500
BUTTON_MAP_OFFSET = 0x5F
BUTTON_MAP_MAGIC = b"WLWL"
SECTION_COUNT = 20
SECTION_INDEX = 0x0C
ABSENT_SECTIONS = (8, 19)
CHECKSUM_SEED = (0x21, 0x43)
# the checksum's two bytes and the end marker's four
TRAILER_SIZE = 6


def checksum(data: bytes, end: int) -> tuple[int, int]:
    """The firmware's two-lane XOR over the complete pairs before ``end``."""
    end -= end % 2
    low, high = CHECKSUM_SEED
    return low ^ _xor(data[0:end:2]), high ^ _xor(data[1:end:2])


def _xor(lane: bytes) -> int:
    value, width = int.from_bytes(lane, "little"), len(lane)
    while width > 1:
        half = (width + 1) // 2
        value = (value & ((1 << (8 * half)) - 1)) ^ (value >> (8 * half))
        width = half
    return value


def seal(body: bytes, base: int = BASE) -> bytes:
    """Close a body with its checksum and end marker, the header's end pointer set."""
    out = bytearray(body) + bytes(2) + END_MARKER
    marker = len(body) + 2
    struct.pack_into("<I", out, 4, base + marker)
    out[marker - 2:marker] = bytes(checksum(out, marker - 2))
    return bytes(out)


def _sections(payload: bytes, checksum_offset: int) -> tuple[int | None, ...]:
    """Section offsets relative to the payload, by the One's section numbers."""
    out: list[int | None] = []
    for section in range(SECTION_COUNT):
        absolute = struct.unpack_from("<I", payload, SECTION_INDEX + section * 4)[0]
        if section in ABSENT_SECTIONS:
            if absolute:
                raise ValueError(f"TPTP section {section} is not empty: {absolute:#08x}")
            out.append(None)
            continue
        relative = absolute - BASE
        if not 0 <= relative < checksum_offset:
            raise ValueError(
                f"TPTP section {section} points outside the configuration: {absolute:#08x}")
        out.append(relative)
    present = [offset for offset in out if offset is not None]
    if len(present) != len(set(present)):
        raise ValueError("TPTP section pointers are not unique")
    return tuple(out)


def validate(payload: bytes) -> dict:
    """Check what the format says of any whole image: its markers, its end, its checksum
    and that every section lies inside it."""
    if not isinstance(payload, bytes):
        raise TypeError("TPTP payload must be bytes")
    if len(payload) < BUTTON_MAP_OFFSET + len(BUTTON_MAP_MAGIC) + 1 + TRAILER_SIZE:
        raise ValueError("TPTP payload is shorter than its fixed header")
    if payload[:4] != MAGIC:
        raise ValueError(f"TPTP magic is {payload[:4]!r}, expected {MAGIC!r}")
    end_vector, constant = struct.unpack_from("<II", payload, 4)
    if constant != HEADER_CONSTANT:
        raise ValueError(
            f"TPTP header constant is {constant:#x}, expected {HEADER_CONSTANT:#x}")
    marker = end_vector - BASE
    if marker < 2 or marker + 4 != len(payload):
        raise ValueError(
            f"TPTP end vector {end_vector:#08x} does not point at the final DKDK marker")
    if payload[marker:] != END_MARKER:
        raise ValueError("TPTP end vector does not point at DKDK")
    end = BUTTON_MAP_OFFSET + len(BUTTON_MAP_MAGIC)
    if payload[BUTTON_MAP_OFFSET:end] != BUTTON_MAP_MAGIC:
        raise ValueError(f"TPTP key table marker WLWL is absent at {BUTTON_MAP_OFFSET:#x}")
    actual, stored = checksum(payload, marker - 2), tuple(payload[marker - 2:marker])
    if actual != stored:
        raise ValueError(
            f"TPTP checksum mismatch: computed {actual[0]:02x}{actual[1]:02x}, "
            f"stored {stored[0]:02x}{stored[1]:02x}")
    sections = _sections(payload, marker - 2)
    return {
        "ok": True,
        "validator": "harmony-880/tptp-structural",
        "size": len(payload),
        "end_vector": end_vector,
        "checksum": f"{actual[0]:02x}{actual[1]:02x}",
        "sections": sum(offset is not None for offset in sections),
        "preserved_bytes": len(payload),
    }


def section_ranges(payload: bytes) -> dict[int, tuple[int, int]]:
    """Validated section ranges as offsets into the payload."""
    validate(payload)
    checksum_offset = len(payload) - TRAILER_SIZE
    sections = _sections(payload, checksum_offset)
    starts = sorted(offset for offset in sections if offset is not None)
    following = dict(zip(starts, starts[1:] + [checksum_offset]))
    return {index: (start, following[start])
            for index, start in enumerate(sections) if start is not None}
