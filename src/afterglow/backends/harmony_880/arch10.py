"""Architecture 10, the Harmony 890's and 895's: the 880's configuration in another
container.

The structures are the 880's but for a few; what differs is where the image lies, the order
of the header's places and what those hold. `read` gives such an image as its structures and
`rewrite` the same bytes again, as container.py does for the 880's.

The readers of this backend know the 880's container alone: arch10_reading.py gives an image
in that form for them. A build is made in this one from the start (arch10_building.py), its
structures placed by `FORM`.

Format reference: docs/harmony_880/arch10.md
"""
from __future__ import annotations

import struct

from . import container, drawing, gspm, ui_index
from .container import NotUnderstood

ARCH = 10
BASE = 0x030000
HEADER_CONSTANT = 0x1700
BUTTON_MAP_OFFSET = 0x67
HEADER_SIZE = BUTTON_MAP_OFFSET + len(gspm.BUTTON_MAP_MAGIC)
SLOTS = 22
NO_SLOT = (21,)                  # empty in every file seen
ORIGIN = BASE - gspm.BASE
CALL_PROGRAM, RETURN = 0x16, 0x17
PLACES = 3                       # the parameter group of 24-bit numbers has them by six
MEMORY_FROM = 21                 # the first place of the memory whose starting values are kept
PLACES_GROUP = 1                 # of the parameters: the places of six numbers in memory
LAST_PARAMETERS = (30, 30, 40, 0, 0)     # a group the 880's have not
# each remote's memory by its skin: how many bytes of it a configuration gives, and the last
# of them - the numbers the 880's second group of parameters has, and what stands before
_NUMBERS = struct.pack("<6H", 38, 38, 20, 20, 26, 26)
MEMORY = {19: (1020, b"\1" + _NUMBERS), 23: (1023, b"\xe3\0\0\0" + _NUMBERS)}
ENTRY_LEAD = 18                  # how far into an extender's command its pointer leads

SECTIONS = {
    0: "identity", 1: "actions", 2: "parameter table", 3: "archive", 4: "build date",
    5: "event map", 6: "device table", 7: "one zero", 8: "three zeros", 9: "screen table",
    10: "font table", 11: "context table", 12: "action table", 13: "extender table",
    14: "program table", 15: "timer table", 16: "memory", 17: "variables",
    18: "value map table", 19: "number sender table", 20: "digit entries"}
SECTION_OF = {kind: slot for slot, kind in SECTIONS.items()}


def is_one(payload: bytes) -> bool:
    """Whether an image says it is architecture 10's."""
    return payload[:4] == gspm.MAGIC and payload[8:12] == struct.pack("<I", HEADER_CONSTANT)


def without_padding(payload: bytes) -> bytes:
    """An image up to the end its header names, where only zeros follow: a file read off a
    remote can have them, since what it was read with took more than the image."""
    end = int.from_bytes(payload[4:8], "little") - BASE + len(gspm.END_MARKER)
    if is_one(payload) and HEADER_SIZE < end < len(payload) \
            and payload[end - len(gspm.END_MARKER):end] == gspm.END_MARKER \
            and not any(payload[end:]):
        return payload[:end]
    return payload


def seal(body: bytes) -> bytes:
    """Close a body with its checksum and end marker, the header's end pointer set."""
    return gspm.seal(body, BASE)


def validate(payload: bytes) -> dict:
    """Check what the format says of any whole image: its markers, its end, its checksum
    and that every slot leads into it."""
    if not isinstance(payload, bytes):
        raise TypeError("TPTP payload must be bytes")
    if len(payload) < HEADER_SIZE + 1 + gspm.TRAILER_SIZE:
        raise ValueError("TPTP payload is shorter than its fixed header")
    if not is_one(payload):
        raise ValueError("this is not a configuration of architecture 10")
    marker = struct.unpack_from("<I", payload, 4)[0] - BASE
    if marker + 4 != len(payload) or payload[marker:] != gspm.END_MARKER:
        raise ValueError("TPTP end vector does not point at the final DKDK marker")
    if payload[BUTTON_MAP_OFFSET:HEADER_SIZE] != gspm.BUTTON_MAP_MAGIC:
        raise ValueError(f"TPTP key table marker WLWL is absent at {BUTTON_MAP_OFFSET:#x}")
    actual, stored = gspm.checksum(payload, marker - 2), tuple(payload[marker - 2:marker])
    if actual != stored:
        raise ValueError(
            f"TPTP checksum mismatch: computed {actual[0]:02x}{actual[1]:02x}, "
            f"stored {stored[0]:02x}{stored[1]:02x}")
    for slot, address in enumerate(_index(payload, 0)):
        if slot in NO_SLOT and address:
            raise ValueError(f"TPTP slot {slot} is not empty: {address:#08x}")
        if slot not in NO_SLOT and not HEADER_SIZE <= address - BASE < marker - 2:
            raise ValueError(
                f"TPTP slot {slot} points outside the configuration: {address:#08x}")
    return {"ok": True, "validator": "harmony-880/arch10-structural", "size": len(payload)}


def section_ranges(payload: bytes) -> dict[int, tuple[int, int]]:
    """What each slot leads to, up to where the next one's begins, as offsets into the
    payload."""
    validate(payload)
    starts = {slot: address - BASE for slot, address in enumerate(_index(payload, 0)) if address}
    ends = sorted(starts.values())[1:] + [len(payload) - gspm.TRAILER_SIZE]
    following = dict(zip(sorted(starts.values()), ends))
    return {slot: (start, following[start]) for slot, start in starts.items()}


def _index(data: bytes, at: int) -> tuple[int, ...]:
    return struct.unpack_from(f"<{SLOTS}I", data, at + gspm.SECTION_INDEX)


# --- the structures that are not the 880's

def _header(data, at):
    return {"constant": struct.unpack_from("<I", data, at + 8)[0],
            "sections": [address - gspm.BASE if address else None
                         for address in _index(data, at)]}


def _write_header(fields):
    out = gspm.MAGIC + bytes(4) + struct.pack("<I", fields["constant"])
    for offset in fields["sections"]:
        out += struct.pack("<I", 0 if offset is None else gspm.BASE + offset)
    return out + bytes(BUTTON_MAP_OFFSET - len(out)) + gspm.BUTTON_MAP_MAGIC


def _identity(data, at):
    if data[at:at + 2] != bytes([ARCH, ARCH]):
        raise NotUnderstood("the architecture record is not architecture 10's")
    return {"skin": data[at + 2], "version": int.from_bytes(data[at + 3:at + 7], "little")}


def _write_identity(fields):
    return bytes([ARCH, ARCH, fields["skin"]]) + fields["version"].to_bytes(4, "little")


def _archive(data, at):
    size = struct.unpack_from("<I", data, at)[0]
    if data[at + 4:at + 8] != b"PK\3\4" or at + 4 + size > len(data):
        raise NotUnderstood("the archive's place holds none")
    return {"data": data[at + 4:at + 4 + size]}


def _write_archive(fields):
    return struct.pack("<I", len(fields["data"])) + fields["data"]


def _zeros(count):
    def read_zeros(data, at):
        if data[at:at + count] != bytes(count):
            raise NotUnderstood("a place that is empty in every file seen is not")
        return {}
    return read_zeros, lambda _fields: bytes(count)


def _memory(data, at):
    size = struct.unpack_from("<I", data, at)[0]
    if at + 4 + size > len(data):
        raise NotUnderstood("the bytes kept for the remote run past the image")
    return {"data": data[at + 4:at + 4 + size]}


def _variables(data, at):
    return {"targets": container._pointers(data, at + 2, struct.unpack_from("<H", data, at)[0])}


def _write_variables(fields):
    return struct.pack("<H", len(fields["targets"])) + b"".join(
        map(container._pointer, fields["targets"]))


def _variable(data, at):
    width, place, first, highest = struct.unpack_from("<BBHH", data, at)
    if width not in (1, 2):
        raise NotUnderstood(f"a variable is {width} bytes wide")
    number, changed = struct.unpack_from(">qI", data, at + 6)
    count = struct.unpack_from("<H", data, at + 18)[0]
    return {"width": width, "place": place, "first": first, "highest": highest,
            "id": number, "changed": changed, "after_count": data[at + 20],
            "transitions": [struct.unpack_from("<BHHHB", data, at + 21 + 8 * row)
                            for row in range(count)]}


def _write_variable(fields):
    rows = fields["transitions"]
    return (struct.pack("<BBHH", fields["width"], fields["place"], fields["first"],
                        fields["highest"])
            + struct.pack(">qI", fields["id"], fields["changed"])
            + struct.pack("<HB", len(rows), fields["after_count"])
            + b"".join(struct.pack("<BHHHB", *row) for row in rows))


def _parameters(data, at):
    # the one group of 24-bit numbers has as many as the 880's has of 16
    if data[at] == 6 and data[at + 3] == data[at + 6] == 0:
        return {"places": [int.from_bytes(data[at + 1 + PLACES * row:][:PLACES], "little")
                           for row in range(6)]}
    return container._parameters(data, at)


def _write_parameters(fields):
    if "places" in fields:
        return bytes([len(fields["places"])]) + b"".join(
            place.to_bytes(PLACES, "little") for place in fields["places"])
    return container._write_parameters(fields)


def _letters(data, at):
    end = data.find(b"\0", at)
    if end < 0:
        raise NotUnderstood("a line of letters has no end")
    return {"glyphs": data[at:end]}


def _program(data, at):
    """The 880's drawing instructions, with a part another drawing has too: a call to it,
    and its return."""
    items, cursor = [], at
    while True:
        try:
            read = ui_index.drawing_program(data, cursor)
        except ValueError as exc:
            raise NotUnderstood(str(exc)) from exc
        items += read["instructions"]
        last = items[-1] if items else {}
        if read["stopped"] != "unknown_opcode" or last["value"] not in (CALL_PROGRAM, RETURN):
            break
        # the 880's reader stops at what the 880 does not have
        cursor = last["offset"] + 1
        if items.pop()["value"] == RETURN:
            items.append({"offset": cursor - 1, "opcode": "return"})
            read["stopped"] = "return"
            break
        items.append({"offset": cursor - 1, "opcode": "call",
                      "target": container._offset(data, cursor)})
        cursor += 3
    if read["stopped"] not in ("end", "jump", "return"):
        raise NotUnderstood(f"a drawing program stops at {read['stopped']}")
    end = at + sum(len(_instruction(item)) for item in items)
    return {"instructions": items,
            "closed": read["stopped"] in ("jump", "return") and data[end] == drawing.END}


def _instruction(item: dict) -> bytes:
    if item["opcode"] == "call":
        return bytes([CALL_PROGRAM]) + drawing.pointer(item["target"])
    return bytes([RETURN]) if item["opcode"] == "return" else drawing.encode(item)


def _write_program(fields):
    return b"".join(map(_instruction, fields["instructions"])) + bytes(fields["closed"])


def _entry(data, at):
    """A command that goes to the wireless extender. What its first bytes say is not known;
    they may tell whose extender it is."""
    own = at + ENTRY_LEAD
    if container._offset(data, own) != at or data[own + 3] != 1 or data[own + 6]:
        raise NotUnderstood("an extender's command does not name itself")
    return {"lead": data[at:own], "self": at,
            "kind": struct.unpack_from("<H", data, own + 4)[0],
            "times": struct.unpack_from("<II", data, own + 7),
            "codes": [struct.unpack_from("<HB", data, own + 16 + 3 * row)
                      for row in range(data[own + 15])]}


def _write_entry(fields):
    return (fields["lead"] + drawing.pointer(fields["self"]) + b"\1"
            + struct.pack("<HB", fields["kind"], 0) + struct.pack("<II", *fields["times"])
            + bytes([len(fields["codes"])])
            + b"".join(struct.pack("<HB", *code) for code in fields["codes"]))


KINDS = {
    **{kind: pair for kind, pair in container.KINDS.items() if kind not in ("names", "log area")},
    "header": (_header, _write_header),
    "identity": (_identity, _write_identity),
    "archive": (_archive, _write_archive),
    "one zero": _zeros(1),
    "three zeros": _zeros(3),
    "memory": (_memory, _write_archive),
    "variables": (_variables, _write_variables),
    "variable": (_variable, _write_variable),
    "parameters": (_parameters, _write_parameters),
    "letters": (_letters, lambda fields: fields["glyphs"] + b"\0"),
    "program": (_program, _write_program),
    "extender table": (container._table16, container._write_table16),
    "extender entry": (_entry, _write_entry),
}
LEADS_TO = {**container.LEADS_TO, "extender table": "extender entry"}
FORM = container.Form(KINDS, SECTIONS, LEADS_TO, HEADER_SIZE, validate, seal, ORIGIN)


def read(payload: bytes) -> container.Layout:
    """Every structure of a valid image, and the bytes none of them owns. Offsets count
    from the address the 880's do."""
    return container.read(payload, FORM)


def rewrite(layout: container.Layout) -> bytes:
    """The image a layout says, as container.rewrite gives the 880's."""
    return container.rewrite(layout, FORM)
