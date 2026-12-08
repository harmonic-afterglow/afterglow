"""Every structure and every pointer in a Harmony 688 configuration, and a writer.

A configuration is a program for the remote's own interpreter together with its data,
and everything in it refers to everything else by flash address. `read` cuts one into its
blocks, every byte in exactly one, and records every pointer field. `write` lays blocks out
end to end and fills each pointer in from where its target landed: read and written back, a
configuration is byte-for-byte the one read, and with its blocks moved, the same
configuration at other addresses. A part of the format no configuration has been seen using
is refused rather than guessed at.

Format reference: docs/harmony_688/configuration.md
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field

BASE = 0x020000
MAGIC, STRINGS, END = b"BMBM", b"JHJH", b"GHGH"
ENTRIES = 20
STRINGS_AT = 0x58            # the firmware looks for JHJH here
INSTRUCTION = 3

# header entries
END_MARKER, NAME_TREE, JOURNAL, TIMESTAMP, SCREENS, FONTS, IR, VARIABLES = 0, 1, 3, 4, 5, 6, 7, 9
SWITCHES, ROUTINES, DIGITS, MODES, BOOT, INDEXED = 11, 12, 13, 14, 15, 16

TIMESTAMP_SIZE = 13          # DE AD, six clock bytes, BE EF, a three-byte value read at reset
JOURNAL_SIZE = 8             # u16 records, u24 first and u24 end address of the flash log
GLYPH_CODES = 254
DIGIT_TABLE_SIZE = 44        # flag, u24, byte, three instructions, ten digit instructions
NUMBER_ENTRY_HEAD = 6        # flag, most digits, seconds, an instruction
NUMBER_SIZE = 6              # u24 number in BCD, the instruction it runs
SIGNAL_SIZE = 23             # lead flag, u16 carrier period, u16 on time, 2 x 3 frame pointers
SCREEN_HEAD = 18
# A screen item is an instruction and then, for each of flag bits 1-5 that is set, a
# field: bit 1 its label (a pointer to a string), 3 its bitmap (a pointer), 5 its key
# table (a pointer), 4 a two-byte value - each screen button's number on a 659's list of
# an activity's screen buttons (type 10); 2 is unseen and taken to be a pointer.
ITEM_FIELDS = (1, 2, 3, 4, 5)
VALUE = 4


def item_fields(flags: int) -> list[tuple[int, int, int]]:
    """(bit, offset in the item, size) of each field an item of a screen with `flags`
    has after its instruction."""
    out, at = [], INSTRUCTION
    for bit in ITEM_FIELDS:
        if flags >> bit & 1:
            size = 2 if bit == VALUE else INSTRUCTION
            out.append((bit, at, size))
            at += size
    return out


def item_size(flags: int) -> int:
    return INSTRUCTION + sum(size for _bit, _at, size in item_fields(flags))


class NotUnderstood(ValueError):
    """A configuration using a part of the format nobody has seen used."""


@dataclass
class Block:
    start: int
    end: int
    kind: str
    pointers: list[int] = field(default_factory=list)   # offsets of pointer fields in it


@dataclass
class Layout:
    payload: bytes
    blocks: dict[int, Block] = field(default_factory=dict)

    def u8(self, at: int) -> int:
        return self.payload[at]

    def u16(self, at: int) -> int:
        return int.from_bytes(self.payload[at:at + 2], "little")

    def u24(self, at: int) -> int:
        return int.from_bytes(self.payload[at:at + 3], "little")

    def target(self, at: int) -> int | None:
        value = self.u24(at)
        if not value:
            return None
        if not BASE <= value < BASE + len(self.payload):
            raise NotUnderstood(f"pointer at {at:#x} to {value:#08x} is outside the "
                                "configuration")
        return value - BASE

    def add(self, start: int, size: int, kind: str, pointers=()) -> bool:
        """Record a block once; False if it was already there."""
        if start in self.blocks:
            known = self.blocks[start]
            if known.kind != kind:
                raise NotUnderstood(f"{start:#x} is both a {known.kind} and a {kind}")
            return False
        self.blocks[start] = Block(start, start + size, kind,
                                   [at - start for at in pointers])
        return True


def _rle_size(layout: Layout, at: int) -> int:
    """A bitmap: 00 ends it, 01-3F that many literal bytes, 40 the next page, 41-7F one
    byte repeated, 80-FF a run of blank or black columns."""
    start = at
    while True:
        code = layout.u8(at)
        at += 1
        if code == 0:
            return at - start
        if code < 0x40:
            at += code
        elif 0x40 < code < 0x80:
            at += 1


def _frames_size(layout: Layout, at: int) -> int:
    """A set of IR frames: 16-bit words - each frame 01 00, its gap, then mark and
    space timings - ending at the first 00 00."""
    end = at
    while layout.payload[end:end + 2] != b"\0\0":
        end += 2
        if end >= len(layout.payload):
            raise NotUnderstood(f"IR frames at {at:#x} have no end")
    return end + 2 - at


def _string_size(layout: Layout, at: int) -> int:
    return layout.payload.index(0, at) - at + 1


def _events(layout: Layout, at: int, kind: str = "events") -> None:
    """A key table or a mode: a count and (event, instruction) pairs."""
    layout.add(at, 1 + 4 * layout.u8(at), kind)


def _table(layout: Layout, at: int, count_size: int, kind: str, skip: int = 0
           ) -> list[int | None]:
    """A count, `skip` more bytes, then that many pointers; their targets."""
    count = layout.u16(at) if count_size == 2 else (layout.u24(at) if count_size == 3
                                                     else layout.u8(at))
    first = at + count_size + skip
    fields = [first + 3 * i for i in range(count)]
    layout.add(at, count_size + skip + 3 * count, kind, fields)
    return [layout.target(f) for f in fields]


def _screen(layout: Layout, at: int) -> None:
    items, item_size_, flags = layout.u16(at), layout.u8(at + 3), layout.u8(at + 4)
    fields = item_fields(flags)
    if item_size_ != item_size(flags):
        raise NotUnderstood(f"screen at {at:#x}: {item_size_}-byte items for flags {flags:#04x}")
    if {bit for bit, _at, _size in fields} - {1, 3, 4, 5}:
        raise NotUnderstood(f"screen at {at:#x} uses item fields "
                            f"{[bit for bit, _at, _size in fields]}")
    pointed = [(bit, offset) for bit, offset, _size in fields if bit != VALUE]
    pointers = [at + 9]
    for item in range(items):
        base = at + SCREEN_HEAD + item * item_size_
        pointers += [base + offset for _bit, offset in pointed]
    if not layout.add(at, SCREEN_HEAD + items * item_size_, "screen", pointers):
        return
    keys = layout.target(at + 9)
    if keys is not None:
        _events(layout, keys)
    for item in range(items):
        base = at + SCREEN_HEAD + item * item_size_
        for bit, offset in pointed:
            target = layout.target(base + offset)
            if target is None:
                continue
            if bit == 1:
                layout.add(target, _string_size(layout, target), "string")
            elif bit == 3:
                layout.add(target, _rle_size(layout, target), "bitmap")
            else:
                _events(layout, target)


def _variable(layout: Layout, at: int) -> None:
    handlers, size = layout.u24(at + 4), 7
    for _ in range(handlers):
        size += 11 if layout.u8(at + size) & 0x7F == 3 else 8
    layout.add(at, size, "variable")


def _number_entry(layout: Layout, at: int) -> None:
    """A number entry (`3F C0`-`C3`, `74`; firmware 0x01712e, 0x01719c): a flag, the most
    digits (0: no limit), the seconds to wait for the next digit (0: no wait), an
    instruction, then a u24 count and that many (u24 number, instruction) pairs, the number
    as its digits in BCD. With flag bit 0 the firmware reads only the one instruction and
    no pairs: unseen, refused."""
    if layout.u8(at) & 1:
        raise NotUnderstood(f"number entry at {at:#x} has flag bit 0 set")
    count = layout.u24(at + NUMBER_ENTRY_HEAD)
    layout.add(at, NUMBER_ENTRY_HEAD + 3 + NUMBER_SIZE * count, "number entry")


def read(payload: bytes) -> Layout:
    """Cut `payload` into its blocks, every byte in exactly one."""
    if payload[:4] != MAGIC or payload[STRINGS_AT:STRINGS_AT + 4] != STRINGS:
        raise NotUnderstood("not a BMBM configuration")
    layout = Layout(payload)
    layout.add(0, STRINGS_AT, "header",
               [5 + 4 * j for j in range(ENTRIES) if layout.u24(5 + 4 * j)])
    layout.add(STRINGS_AT, 4, "marker")
    if any(payload[4 + 4 * j] for j in range(ENTRIES)):
        raise NotUnderstood("a header entry has a flag set")
    entry = {j: layout.target(5 + 4 * j) for j in range(ENTRIES)}
    if set(j for j, at in entry.items() if at is not None) != {
            END_MARKER, NAME_TREE, JOURNAL, TIMESTAMP, SCREENS, FONTS, IR, VARIABLES,
            SWITCHES, ROUTINES, DIGITS, MODES, BOOT, INDEXED}:
        raise NotUnderstood("an unexpected set of header entries")

    end = entry[END_MARKER]
    if payload[end:] != END:
        raise NotUnderstood("the end marker is not GHGH at the end")
    layout.add(end, 4, "end")

    tree = entry[NAME_TREE]
    size = layout.u16(tree + 2)
    if payload[tree:tree + 2] != b"\xed\xfe" or payload[tree + size:tree + size + 2] != b"\xef\xbe":
        raise NotUnderstood("the name tree is not ED FE ... EF BE")
    layout.add(tree, size + 2, "names")
    layout.add(entry[JOURNAL], JOURNAL_SIZE, "journal")        # flash addresses, not ours
    layout.add(entry[TIMESTAMP], TIMESTAMP_SIZE, "timestamp")
    layout.add(entry[BOOT], INSTRUCTION, "boot")

    screen_table = entry[SCREENS]
    count = layout.u24(screen_table + 3)
    fields = [screen_table + 6 + 3 * i for i in range(count)]
    layout.add(screen_table, 6 + 3 * count, "screens", fields)
    for f in fields:
        _screen(layout, layout.target(f))

    for font in _table(layout, entry[FONTS], 1, "fonts"):
        glyphs = [font + 2 + 3 * code for code in range(GLYPH_CODES)]
        layout.add(font, 2 + 3 * GLYPH_CODES, "font", glyphs)
        for f in glyphs:
            glyph = layout.target(f)
            if glyph is not None:
                layout.add(glyph, 1 + layout.u8(glyph), "glyph")

    for bank in _table(layout, entry[IR], 1, "ir banks"):
        for signal in _table(layout, bank, 1, "ir bank"):
            frames = [signal + 5 + 3 * i for i in range(6)]
            layout.add(signal, SIGNAL_SIZE, "signal", frames)
            for f in frames:
                target = layout.target(f)
                if target is not None:
                    layout.add(target, _frames_size(layout, target), "frames")

    for variable in _table(layout, entry[VARIABLES], 2, "variables", skip=6):
        _variable(layout, variable)
    for routine in _table(layout, entry[ROUTINES], 2, "routines"):
        layout.add(routine, 1 + INSTRUCTION * layout.u8(routine), "routine")
    for digits in _table(layout, entry[DIGITS], 1, "digit tables"):
        layout.add(digits, DIGIT_TABLE_SIZE, "digits")
    for mode in _table(layout, entry[MODES], 1, "modes"):
        _events(layout, mode, "mode")
    if _table(layout, entry[SWITCHES], 1, f"table {SWITCHES}"):
        raise NotUnderstood(f"header entry {SWITCHES} is not empty")
    for record in _table(layout, entry[INDEXED], 1, "number entries"):
        _number_entry(layout, record)

    _close(layout)
    return layout


def _close(layout: Layout) -> None:
    """Take the bytes no pointer reaches as strings, if they are, and check every byte
    is in one block."""
    at = 0
    for start in sorted(layout.blocks):
        block = layout.blocks[start]
        if start > at:
            # strings no label reaches; anything else is a structure not understood
            gap = layout.payload[at:start]
            if at < STRINGS_AT + 4 or not all(32 <= c < 127 or c == 0 for c in gap) \
                    or gap[-1] != 0:
                raise NotUnderstood(f"{at:#x}-{start:#x} belongs to no structure")
            for end in [at + i + 1 for i, c in enumerate(gap) if c == 0]:
                layout.blocks[at] = Block(at, end, "string")
                at = end
        if start < at:
            if block.kind == "string" and block.end <= at:
                continue                       # inside the string before: "" or a tail
            raise NotUnderstood(f"{block.kind} at {start:#x} overlaps the block before it")
        at = max(at, block.end)
    if at != len(layout.payload):
        raise NotUnderstood("the blocks do not reach the end")


def _containing(starts: list[int], address: int) -> int:
    """The start of the block `address` is in, from the sorted `starts`."""
    return starts[bisect_right(starts, address) - 1]


def blocks_in_order(layout: Layout) -> list[Block]:
    """The blocks as laid out, a string that lies inside another left out."""
    out, at = [], 0
    for start in sorted(layout.blocks):
        if start < at:
            continue
        out.append(layout.blocks[start])
        at = layout.blocks[start].end
    return out


def write(layout: Layout, order: list[Block] | None = None,
          padding: dict[int, int] | None = None) -> bytes:
    """Lay `order` (every block, by default as read) end to end, `padding[start]` zero
    bytes before the block that started at `start`, and fill every pointer in."""
    order = order or blocks_in_order(layout)
    where: dict[int, int] = {}           # old address -> new, for every block and string
    at = 0
    for block in order:
        at += (padding or {}).get(block.start, 0)
        where[block.start] = at
        at += block.end - block.start
    placed = sorted(where)
    out = bytearray(at)
    for block in order:
        new = where[block.start]
        out[new:new + block.end - block.start] = layout.payload[block.start:block.end]
        for offset in block.pointers:
            old = layout.target(block.start + offset)
            if old is None:
                continue
            outer = _containing(placed, old)       # a string inside another moves with it
            moved = where[outer] + old - outer
            out[new + offset:new + offset + 3] = (BASE + moved).to_bytes(3, "little")
    if bytes(out[STRINGS_AT:STRINGS_AT + 4]) != STRINGS:
        raise ValueError("JHJH must stay at 0x58: move nothing before it")
    return bytes(out)


def canonical(layout: Layout) -> tuple[list[tuple], list[tuple]]:
    """The configuration with its addresses taken out, the same however its blocks are
    laid out: every block reached from the header, in the order its pointers reach it,
    as its kind and bytes with each pointer replaced by (the rank of the block pointed
    into, the offset in it); and, apart and sorted, the strings no pointer reaches."""
    starts = sorted(layout.blocks)
    rank: dict[int, int] = {0: 0}
    queue, reached = [0], []
    while queue:
        start = queue.pop(0)
        block = layout.blocks[start]
        data = bytearray(layout.payload[block.start:block.end])
        refs = []
        for offset in block.pointers:
            old = layout.target(block.start + offset)
            data[offset:offset + 3] = b"\0\0\0"
            if old is None:
                refs.append(None)
                continue
            outer = old if old in layout.blocks else _containing(starts, old)
            if outer not in rank:
                rank[outer] = len(rank)
                queue.append(outer)
            refs.append((rank[outer], old - outer))
        reached.append((block.kind, bytes(data), tuple(refs)))
    loose = sorted((block.kind, layout.payload[block.start:block.end])
                   for start, block in layout.blocks.items() if start not in rank
                   and block.kind not in ("marker", "end"))
    return reached, loose
