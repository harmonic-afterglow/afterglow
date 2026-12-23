"""The whole of an 880 configuration, structure by structure, and the same bytes again.

`read` follows every pointer the format has from the master index and decodes each
structure into its fields. `rewrite` encodes those fields again at the places they came
from, computes the end pointer and the checksum, and gives the image back. A byte no
structure owns is kept as it is in `Layout.unread` and counted; a structure that does not
decode is named in `Layout.refused`, and its bytes are then among the unread. Nothing is
dropped, and an image nobody changed comes back byte for byte.

A writer starts here: the blocks are what it lays out, and their pointers - always
offsets into the image - what it moves.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
import struct

from . import drawing, gspm, named_index, ui_index

HEADER_SIZE = gspm.BUTTON_MAP_OFFSET + len(gspm.BUTTON_MAP_MAGIC)
EVENT_MAP_ROWS = 30
WAVEFORM_WORDS = 4096
# the action instruction that runs another action list, by its number
CALL = 0x7F


class NotUnderstood(ValueError):
    """A structure that does not decode as the format says it does."""


@dataclass
class Block:
    """One structure: where it starts, what it is and its decoded fields."""
    start: int
    kind: str
    fields: dict
    size: int = 0


@dataclass
class Layout:
    """An image as its structures, and what is left between them."""
    size: int
    blocks: dict[tuple[int, str], Block] = field(default_factory=dict)
    unread: list[tuple[int, bytes]] = field(default_factory=list)
    refused: Counter = field(default_factory=Counter)

    def of(self, kind: str) -> list[Block]:
        return [block for block in self.blocks.values() if block.kind == kind]

    @property
    def unread_bytes(self) -> int:
        return sum(len(data) for _start, data in self.unread)

    def report(self) -> dict:
        """What was read, by kind, and what was not."""
        return {
            "size": self.size,
            "blocks": dict(Counter(block.kind for block in self.blocks.values())),
            "unread_bytes": self.unread_bytes,
            "unread": [{"offset": start, "size": len(data)} for start, data in self.unread],
            "refused": dict(self.refused),
        }


# --- one structure each: a decoder from the image, an encoder back

def _u24(data: bytes, at: int) -> int:
    if not 0 <= at <= len(data) - 3:
        raise NotUnderstood(f"a pointer at {at:#x} lies outside the image")
    return int.from_bytes(data[at:at + 3], "little")


def _offset(data: bytes, at: int) -> int:
    target = _u24(data, at) - gspm.BASE
    if not 0 <= target < len(data) - gspm.TRAILER_SIZE:
        raise NotUnderstood(f"the pointer at {at:#x} leads outside the image")
    return target


def _optional(data: bytes, at: int) -> int | None:
    return _offset(data, at) if _u24(data, at) else None


def _pointer(target: int | None) -> bytes:
    return bytes(3) if target is None else drawing.pointer(target)


def _instruction(data: bytes, at: int) -> tuple[int, int]:
    return struct.unpack_from("<HB", data, at)


def _pointers(data: bytes, at: int, count: int) -> list[int | None]:
    return [_optional(data, at + 3 * index) for index in range(count)]


def _header(data, at):
    index = [struct.unpack_from("<I", data, gspm.SECTION_INDEX + 4 * slot)[0]
             for slot in range(gspm.SECTION_COUNT)]
    return {"constant": struct.unpack_from("<I", data, 8)[0],
            "sections": [value - gspm.BASE if value else None for value in index]}


def _write_header(fields):
    out = gspm.MAGIC + bytes(4) + struct.pack("<I", fields["constant"])
    for offset in fields["sections"]:
        out += struct.pack("<I", 0 if offset is None else gspm.BASE + offset)
    return out + bytes(gspm.BUTTON_MAP_OFFSET - len(out)) + gspm.BUTTON_MAP_MAGIC


def _names(data, at):
    report = named_index.inspect(data)
    return {"records": [(record["type"], record["id"], record["raw_name"])
                        for record in report["records"]],
            "declared": int.from_bytes(data[at + 2:at + 5], "little")}


def _write_names(fields):
    body = b"".join(b"\xa7" + struct.pack("<HHH", len(raw) // 2 + 4, kind, number)
                    + bytes.fromhex(raw) for kind, number, raw in fields["records"])
    return b"\xed\xfe" + fields["declared"].to_bytes(3, "little") + body + b"\xef\xbe"


def _identity(data, at):
    first, architecture, skin, version = data[at:at + 4]
    if (first, architecture) != (8, 8):
        raise NotUnderstood("the architecture record is not architecture 8's")
    return {"skin": skin, "version": int.from_bytes(data[at + 3:at + 7], "little")}


def _write_identity(fields):
    return bytes([8, 8, fields["skin"]]) + fields["version"].to_bytes(4, "little")


def _log_area(data, at):
    return {"records": struct.unpack_from("<H", data, at)[0],
            "start": _u24(data, at + 2), "end": _u24(data, at + 5)}


def _write_log_area(fields):
    return (struct.pack("<H", fields["records"]) + fields["start"].to_bytes(3, "little")
            + fields["end"].to_bytes(3, "little"))


def _stamp(data, at):
    if data[at:at + 2] != b"\xdf\xad" or data[at + 9:at + 14] != b"\xbf\xef\0\0\0":
        raise NotUnderstood("the build date has not its two markers")
    names = ("second", "minute", "hour", "day", "weekday", "month", "year")
    return dict(zip(names, data[at + 2:at + 9]))


def _write_stamp(fields):
    return b"\xdf\xad" + bytes(fields.values()) + b"\xbf\xef\0\0\0"


def _event_map(data, at):
    count = struct.unpack_from("<H", data, at + 3)[0]
    if count != EVENT_MAP_ROWS:
        raise NotUnderstood(f"the event map holds {count} events")
    return {"fallback": _u24(data, at),
            "rows": [(data[at + 5 + 4 * row], _u24(data, at + 6 + 4 * row))
                     for row in range(count)]}


def _write_event_map(fields):
    return (fields["fallback"].to_bytes(3, "little") + struct.pack("<H", len(fields["rows"]))
            + b"".join(bytes([key]) + screen.to_bytes(3, "little")
                       for key, screen in fields["rows"]))


def _table8(data, at):
    return {"targets": _pointers(data, at + 1, data[at])}


def _write_table8(fields):
    return bytes([len(fields["targets"])]) + b"".join(map(_pointer, fields["targets"]))


def _table16(data, at):
    return {"targets": _pointers(data, at + 2, struct.unpack_from("<H", data, at)[0])}


def _write_table16(fields):
    return struct.pack("<H", len(fields["targets"])) + b"".join(
        map(_pointer, fields["targets"]))


def _table24(data, at):
    return {"targets": _pointers(data, at + 3, _u24(data, at))}


def _write_table24(fields):
    return len(fields["targets"]).to_bytes(3, "little") + b"".join(
        map(_pointer, fields["targets"]))


def _command_group(data, at):
    if data[at]:
        raise NotUnderstood("a device's command table does not open with a zero")
    return {"targets": _pointers(data, at + 3, struct.unpack_from("<H", data, at + 1)[0])}


def _write_command_group(fields):
    return b"\0" + _write_table16(fields)


def _command(data, at):
    # `at` is the record's own start; the command table points seven bytes in
    count = data[at + 11]
    if data[at + 7] != 1 or _offset(data, at + 8) != at or count not in (1, 2):
        raise NotUnderstood("a command record does not name itself")
    return {"lead": data[at], "period": _u24(data, at + 1), "half": _u24(data, at + 4),
            "groups": [_pointers(data, at + 12 + 9 * group, 3) for group in range(count)],
            "self": at}


def _write_command(fields):
    return (bytes([fields["lead"]]) + fields["period"].to_bytes(3, "little")
            + fields["half"].to_bytes(3, "little") + b"\x01" + _pointer(fields["self"])
            + bytes([len(fields["groups"])])
            + b"".join(_pointer(part) for group in fields["groups"] for part in group))


def _waveform(data, at):
    words = []
    while len(words) < WAVEFORM_WORDS and at + 2 * len(words) + 2 <= len(data):
        words.append(struct.unpack_from("<H", data, at + 2 * len(words))[0])
        if not words[-1]:
            return {"words": words}
    raise NotUnderstood("a waveform has no end")


def _write_waveform(fields):
    return struct.pack(f"<{len(fields['words'])}H", *fields["words"])


def _bindings(data, at):
    count, wide = data[at], False
    if not count:
        count, wide = data[at + 1], True
    size, start = (5, at + 2) if wide else (4, at + 1)
    if start + size * count > len(data):
        raise NotUnderstood("a list of keys runs past the image")
    return {"wide": wide, "rows": [tuple(data[start + size * row:start + size * row + size])
                                   for row in range(count)]}


def _write_bindings(fields):
    rows = fields["rows"]
    return (bytes([0, len(rows)]) if fields["wide"] else bytes([len(rows)])) + b"".join(
        map(bytes, rows))


def _screen(data, at):
    count = struct.unpack_from("<H", data, at + 4)[0]
    return {"kind": data[at], "bindings": _offset(data, at + 1),
            "targets": _pointers(data, at + 6, count)}


def _write_screen(fields):
    return (bytes([fields["kind"]]) + _pointer(fields["bindings"])
            + struct.pack("<H", len(fields["targets"]))
            + b"".join(map(_pointer, fields["targets"])))


def _page(data, at):
    return {"bindings": _offset(data, at), "program": _offset(data, at + 3)}


def _write_page(fields):
    return _pointer(fields["bindings"]) + _pointer(fields["program"])


def _program(data, at):
    try:
        read = ui_index.drawing_program(data, at)
    except ValueError as exc:
        raise NotUnderstood(str(exc)) from exc
    if read["stopped"] not in ("end", "jump"):
        raise NotUnderstood(f"a drawing program stops at {read['stopped']}")
    end = at + sum(len(drawing.encode(item)) for item in read["instructions"])
    # Logitech closes a program with an end even after a jump, where nothing reaches it
    return {"instructions": read["instructions"],
            "closed": read["stopped"] == "jump" and data[end] == drawing.END}


def _write_program(fields):
    return b"".join(map(drawing.encode, fields["instructions"])) + bytes(fields["closed"])


def _font(data, at):
    height, first, count = data[at:at + 3]
    if not count:
        first, count = 0, first
    return {"height": height, "first": first, "targets": _pointers(data, at + 3, count)}


def _write_font(fields):
    count = len(fields["targets"])
    head = [fields["first"], count] if fields["first"] else [count, 0]
    return bytes([fields["height"], *head]) + b"".join(map(_pointer, fields["targets"]))


def _runs(data, at):
    """A run-coded picture's or glyph's stream, up to and with its closing zero."""
    end = at
    while data[end]:
        end += 1 if data[end] & 0x80 else 1 + 2 * data[end]
        if end >= len(data) - gspm.TRAILER_SIZE:
            raise NotUnderstood("a run-coded picture has no end")
    return data[at:end + 1]


def _glyph(data, at):
    return {"width": data[at], "runs": _runs(data, at + 1)}


def _write_glyph(fields):
    return bytes([fields["width"]]) + fields["runs"]


def _picture(data, at):
    mode, width, height = struct.unpack_from("<BHH", data, at)
    if mode not in (0, 1) or not 0 < width <= 256 or not 0 < height <= 256:
        raise NotUnderstood(f"a picture is of mode {mode}, {width} by {height}")
    pixels = data[at + 5:at + 5 + 2 * width * height] if mode == 0 else _runs(data, at + 5)
    return {"mode": mode, "width": width, "height": height, "pixels": pixels}


def _write_picture(fields):
    return struct.pack("<BHH", fields["mode"], fields["width"],
                       fields["height"]) + fields["pixels"]


def _actions(data, at):
    return {"atoms": [_instruction(data, at + 1 + 3 * atom) for atom in range(data[at])]}


def _write_actions(fields):
    return bytes([len(fields["atoms"])]) + b"".join(
        struct.pack("<HB", *atom) for atom in fields["atoms"])


def _timer(data, at):
    return {"kind": data[at], "seconds": _u24(data, at + 1),
            "instruction": _instruction(data, at + 4)}


def _write_timer(fields):
    return (bytes([fields["kind"]]) + fields["seconds"].to_bytes(3, "little")
            + struct.pack("<HB", *fields["instruction"]))


def _variables(data, at):
    count, narrow, wide, again = struct.unpack_from("<4H", data, at)
    if narrow + wide != count:
        raise NotUnderstood("the state variables' widths do not add up")
    return {"narrow": narrow, "wide": wide, "again": again,
            "targets": _pointers(data, at + 8, count)}


def _write_variables(fields):
    return struct.pack("<4H", len(fields["targets"]), fields["narrow"], fields["wide"],
                       fields["again"]) + b"".join(map(_pointer, fields["targets"]))


def _variable(data, at):
    first, highest, count = struct.unpack_from("<3H", data, at)
    return {"first": first, "highest": highest, "after_count": data[at + 6],
            "transitions": [struct.unpack_from("<BHHHB", data, at + 7 + 8 * row)
                            for row in range(count)]}


def _write_variable(fields):
    rows = fields["transitions"]
    return struct.pack("<3HB", fields["first"], fields["highest"], len(rows),
                       fields["after_count"]) + b"".join(
        struct.pack("<BHHHB", *row) for row in rows)


def _value_map(data, at):
    cursor = at + 2
    cases = []
    for _case in range(data[at + 1]):
        cases.append((struct.unpack_from("<H", data, cursor)[0], _offset(data, cursor + 2)))
        cursor += 5
    ranges = []
    for row in range(data[cursor]):
        low, high = struct.unpack_from("<HH", data, cursor + 1 + 7 * row)
        ranges.append((low, high, _offset(data, cursor + 5 + 7 * row)))
    return {"lead": data[at], "cases": cases, "ranges": ranges}


def _write_value_map(fields):
    return (bytes([fields["lead"], len(fields["cases"])])
            + b"".join(struct.pack("<H", value) + _pointer(target)
                       for value, target in fields["cases"])
            + bytes([len(fields["ranges"])])
            + b"".join(struct.pack("<HH", low, high) + _pointer(target)
                       for low, high, target in fields["ranges"]))


def _parameters(data, at):
    return {"values": list(struct.unpack_from(f"<{data[at]}H", data, at + 1))}


def _write_parameters(fields):
    return struct.pack(f"<B{len(fields['values'])}H", len(fields["values"]),
                       *fields["values"])


def _number_sender(data, at):
    return {"flags": data[at], "base": _u24(data, at + 1), "minimum": data[at + 4],
            "instructions": [_instruction(data, at + 5 + 3 * place) for place in range(3)],
            "targets": [_offset(data, at + 14 + 3 * place) for place in range(3)]}


def _write_number_sender(fields):
    return (bytes([fields["flags"]]) + fields["base"].to_bytes(3, "little")
            + bytes([fields["minimum"]])
            + b"".join(struct.pack("<HB", *atom) for atom in fields["instructions"])
            + b"".join(map(_pointer, fields["targets"])))


def _digits(data, at):
    return {"atoms": [_instruction(data, at + 3 * digit) for digit in range(10)]}


def _write_digits(fields):
    return b"".join(struct.pack("<HB", *atom) for atom in fields["atoms"])


def _digit_entries(data, at):
    if data[at:at + 2] != b"\0\0":
        raise NotUnderstood("the digit entry table is not empty")
    return {}


def _write_digit_entries(_fields):
    return bytes(2)


KINDS = {
    "header": (_header, _write_header),
    "names": (_names, _write_names),
    "identity": (_identity, _write_identity),
    "log area": (_log_area, _write_log_area),
    "build date": (_stamp, _write_stamp),
    "event map": (_event_map, _write_event_map),
    "device table": (_table8, _write_table8),
    "command table": (_command_group, _write_command_group),
    "command": (_command, _write_command),
    "waveform": (_waveform, _write_waveform),
    "screen table": (_table24, _write_table24),
    "screen": (_screen, _write_screen),
    "page": (_page, _write_page),
    "bindings": (_bindings, _write_bindings),
    "copied bindings": (_bindings, _write_bindings),
    "program": (_program, _write_program),
    "font table": (_table16, _write_table16),
    "font": (_font, _write_font),
    "glyph": (_glyph, _write_glyph),
    "picture": (_picture, _write_picture),
    "context table": (_table8, _write_table8),
    "action table": (_table16, _write_table16),
    "actions": (_actions, _write_actions),
    "program table": (_table16, _write_table16),
    "timer table": (_table8, _write_table8),
    "timer": (_timer, _write_timer),
    "variables": (_variables, _write_variables),
    "variable": (_variable, _write_variable),
    "value map table": (_table8, _write_table8),
    "value map": (_value_map, _write_value_map),
    "parameter table": (_table8, _write_table8),
    "parameters": (_parameters, _write_parameters),
    "number sender table": (_table8, _write_table8),
    "number sender": (_number_sender, _write_number_sender),
    "digits": (_digits, _write_digits),
    "digit entries": (_digit_entries, _write_digit_entries),
}

# Each section's own structure, and what the pointers of a table lead to.
SECTIONS = {0: "names", 1: "identity", 2: "log area", 3: "build date", 4: "event map",
            5: "device table", 6: "screen table", 7: "font table", 9: "actions",
            10: "context table", 11: "action table", 12: "program table",
            13: "timer table", 14: "variables", 15: "value map table",
            16: "parameter table", 17: "number sender table", 18: "digit entries"}
LEADS_TO = {"device table": "command table", "screen table": "screen", "screen": "page",
            "font table": "font", "font": "glyph", "context table": "bindings",
            "action table": "actions", "program table": "program", "timer table": "timer",
            "variables": "variable", "value map table": "value map",
            "parameter table": "parameters", "number sender table": "number sender",
            "number sender": "digits"}


@dataclass(frozen=True)
class Form:
    """One architecture's container: how each structure is read and written, what each
    section is and what a table's pointers lead to. ``origin`` is how far the image lies
    behind the address this module's offsets count from (arch10.py)."""
    kinds: dict[str, tuple[Callable, Callable]]
    sections: dict[int, str]
    leads_to: dict[str, str]
    header_size: int
    validate: Callable[[bytes], dict]
    seal: Callable[[bytes], bytes]
    origin: int = 0


ARCH_8 = Form(KINDS, SECTIONS, LEADS_TO, HEADER_SIZE, gspm.validate, gspm.seal)


def _follow(block: Block, form: Form) -> list[tuple[int, str]]:
    """Every structure ``block`` points at, with the kind it has to be."""
    fields, kind = block.fields, block.kind
    out = []
    if kind in form.leads_to:
        out += [(target, form.leads_to[kind]) for target in fields["targets"]
                if target is not None]
    if kind == "header":
        out += [(offset, form.sections[section])
                for section, offset in enumerate(fields["sections"]) if offset is not None]
        out.append((form.origin + form.header_size, "bindings"))
    elif kind == "command table":
        # a command's pointer leads seven bytes into its record
        out += [(target - 7, "command") for target in fields["targets"] if target is not None]
    elif kind == "extender table":
        # and an extender's command, architecture 10's alone, eighteen
        out = [(target - 18, kind) for target, kind in out]
    elif kind == "command":
        out += [(part, "waveform") for group in fields["groups"] for part in group
                if part is not None]
    elif kind == "screen":
        out.append((fields["bindings"], "bindings"))
    elif kind == "page":
        out += [(fields["bindings"], "bindings"), (fields["program"], "program")]
    elif kind == "value map":
        out += [(target, "program") for *_value, target in fields["cases"] + fields["ranges"]]
    elif kind == "program":
        for item in fields["instructions"]:
            if item["opcode"] in ("jump", "call"):
                out.append((item["target"], "program"))
            elif item["opcode"] == "text" and "letters" in form.kinds:
                out.append((item["target"], "letters"))
            elif item["opcode"] == "switch":
                out += [(target, "program") for *_value, target
                        in item["cases"] + item["ranges"]]
            elif item["opcode"] in ("bitmap", "picture_region"):
                out.append((item["target"], "picture"))
    return out


def encode(block: Block, form: Form = ARCH_8) -> bytes:
    """A block's bytes, from its fields."""
    return form.kinds[block.kind][1](block.fields)


def read(payload: bytes, form: Form = ARCH_8) -> Layout:
    """Every structure of a valid image, and the bytes none of them owns."""
    form.validate(payload)
    origin = form.origin
    payload = bytes(origin) + payload
    layout = Layout(len(payload))
    body = len(payload) - gspm.TRAILER_SIZE
    owned = bytearray(b"\1" * origin + bytes(body - origin))
    pending = [(origin, "header")]

    def take(start: int, kind: str) -> Block | None:
        if (start, kind) in layout.blocks:
            return None
        try:
            block = Block(start, kind, form.kinds[kind][0](payload, start))
            data = encode(block, form)
        except (NotUnderstood, KeyError, IndexError, struct.error, ValueError):
            layout.refused[kind] += 1
            return None
        end = start + len(data)
        # The header's end pointer is the image's own, written when it is sealed.
        if start < origin or end > body or (kind != "header" and data != payload[start:end]) \
                or (kind == "header" and (data[:4], data[8:])
                    != (payload[start:start + 4], payload[start + 8:end])):
            layout.refused[kind] += 1
            return None
        block.size = len(data)
        layout.blocks[(start, kind)] = block
        owned[start:end] = b"\1" * len(data)
        return block

    def follow():
        while pending:
            block = take(*pending.pop())
            if block is not None:
                pending.extend(_follow(block, form))
                if block.kind == "screen":
                    # a screen's own drawing program sits after its own keys
                    keys = take(block.fields["bindings"], "bindings") \
                        or layout.blocks.get((block.fields["bindings"], "bindings"))
                    if keys is not None:
                        pending.append((keys.start + keys.size, "program"))
    follow()
    _copied_lists(payload, layout, take, _gaps(owned))
    layout.unread = [(start, payload[start:end]) for start, end in _gaps(owned)]
    return layout


def _gaps(owned: bytearray) -> list[tuple[int, int]]:
    out, cursor = [], 0
    while (start := owned.find(b"\0", cursor)) >= 0:
        end = owned.find(b"\1", start)
        cursor = len(owned) if end < 0 else end
        out.append((start, cursor))
    return out


def _copied_lists(payload: bytes, layout: Layout, take, gaps) -> None:
    """Logitech keeps a second copy of every page's keys, one after another, that nothing
    points at. A copy calls an action list of its own that does the same, so it is told by
    what its rows do. A gap is read as copies only when it is nothing else: lists from its
    first byte to its last, each one meaning what a page's does."""
    lists = [layout.blocks.get((target, "actions")) for table in layout.of("action table")
             for target in table.fields["targets"]]

    def meaning(fields: dict) -> tuple:
        out = [fields["wide"]]
        for *tag, low, high, opcode in fields["rows"]:
            number = low | high << 8
            called = lists[number] if opcode == CALL and number < len(lists) else None
            out.append((*tag, opcode, number if called is None
                        else tuple(called.fields["atoms"])))
        return tuple(out)
    known = {meaning(block.fields) for block in layout.of("bindings")}
    for start, end in gaps:
        found, cursor = [], start
        while cursor < end:
            try:
                fields = _bindings(payload, cursor)
            except (NotUnderstood, IndexError):
                break
            if meaning(fields) not in known:
                break
            found.append(cursor)
            cursor += len(_write_bindings(fields))
        if cursor == end:
            for at in found:
                take(at, "copied bindings")


def rewrite(layout: Layout, form: Form = ARCH_8) -> bytes:
    """The image a layout says: every structure encoded from its fields, the unread bytes
    as they were, sealed with a new end pointer and checksum."""
    out = bytearray(layout.size - gspm.TRAILER_SIZE)
    for start, data in layout.unread:
        out[start:start + len(data)] = data
    for block in layout.blocks.values():
        data = encode(block, form)
        if len(data) != block.size:
            raise ValueError(
                f"the {block.kind} at {block.start:#x} no longer fits where it was")
        out[block.start:block.start + len(data)] = data
    return form.seal(bytes(out[form.origin:]))
