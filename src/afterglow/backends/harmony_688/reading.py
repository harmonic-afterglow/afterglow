"""A Harmony 688 configuration as the program it is: its screens, routines, modes, state
variables, IR banks and fonts, each as plain values, with every pointer followed.

bmbm.py cuts a configuration into its blocks; this reads what the blocks say, for the
importer (importing.py) to recognise devices and activities in. An instruction is kept
as its (opcode, operand) pair, as the interpreter sees it.

Format reference: docs/harmony_688/configuration.md
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import bmbm, drawing

Instruction = tuple[int, int]          # (opcode, operand)


@dataclass
class Item:
    instruction: Instruction
    label: str | None = None
    bitmap: list[list[int]] | None = None
    keys: dict[int, Instruction] | None = None
    value: int | None = None           # flag bit 4: what `75` selects it by


@dataclass
class Screen:
    number: int
    kind: int                          # 9 a question, 6 a page, 4 a list, 3 a picture
    flags: int
    fonts: int
    item_font: int
    top: int                           # text lines at the top, then at the bottom
    bottom: int
    keys: dict[int, Instruction]
    shown: Instruction
    items: list[Item]

    @property
    def lines(self) -> list[str]:
        """The text lines: the top lines, then the bottom ones."""
        return [item.label or "" for item in self.items[:self.top + self.bottom]]

    @property
    def choices(self) -> list[Item]:
        """The items after the text lines: those that can be selected."""
        return self.items[self.top + self.bottom:]


@dataclass
class Handler:
    kind: int
    before: int
    after: int
    instruction: Instruction
    back: Instruction | None = None


@dataclass
class Variable:
    number: int
    name: str
    initial: int
    size: int
    handlers: list[Handler] = field(default_factory=list)

    @property
    def device(self) -> str | None:
        return self.name.split("::", 1)[0] if "::" in self.name else None

    @property
    def role(self) -> str:
        """What it holds, without its device and its number of values: Power, Input."""
        return self.name.split("::", 1)[-1].rsplit("_", 1)[0]


@dataclass
class Signal:
    flag: int
    period: int
    on: int
    press: list[int]                  # words as stored, without the 00 00 that ends them
    hold: list[int] | None


@dataclass
class Config:
    payload: bytes
    layout: bmbm.Layout
    screens: list[Screen]
    routines: list[list[Instruction]]
    modes: list[dict[int, Instruction]]
    variables: list[Variable]
    banks: list[list[Signal]]
    fonts: list[dict[int, bytes]]      # code -> glyph columns
    boot: Instruction
    clock: tuple[int, ...]             # s, m, h, day - 1, month - 1, year - 2000
    start_screen: int
    # each number entry's numbers, as the digits typed, and what each runs
    number_entries: list[list[tuple[str, Instruction]]] = field(default_factory=list)


def _instruction(layout: bmbm.Layout, at: int) -> Instruction:
    return layout.u8(at + 2), layout.u16(at)


def _events(layout: bmbm.Layout, at: int | None) -> dict[int, Instruction]:
    if at is None:
        return {}
    out: dict[int, Instruction] = {}
    for i in range(layout.u8(at)):
        out.setdefault(layout.u8(at + 1 + 4 * i), _instruction(layout, at + 2 + 4 * i))
    return out


def _string(payload: bytes, at: int) -> str:
    return payload[at:payload.index(b"\0", at)].decode("latin-1")


def _words(layout: bmbm.Layout, at: int | None) -> list[int] | None:
    if at is None:
        return None
    out = []
    while layout.u16(at):
        out.append(layout.u16(at))
        at += 2
    return out


def _table(layout: bmbm.Layout, at: int, count_size: int, skip: int = 0) -> list[int]:
    count = int.from_bytes(layout.payload[at:at + count_size], "little")
    first = at + count_size + skip
    return [layout.target(first + 3 * i) for i in range(count)]


def _screen(layout: bmbm.Layout, number: int, at: int) -> Screen:
    count, flags = layout.u16(at), layout.u8(at + 4)
    size = layout.u8(at + 3)
    items = []
    for i in range(count):
        base = at + bmbm.SCREEN_HEAD + i * size
        item = Item(_instruction(layout, base))
        for bit, offset, _size in bmbm.item_fields(flags):
            if bit == bmbm.VALUE:
                item.value = layout.u16(base + offset)
                continue
            target = layout.target(base + offset)
            if target is None:
                continue
            if bit == 1:
                item.label = _string(layout.payload, target)
            elif bit == 3:
                item.bitmap = drawing.decode_bitmap(layout.payload, target)
            elif bit == 5:
                item.keys = _events(layout, target)
        items.append(item)
    return Screen(number, layout.u8(at + 2), flags, layout.u8(at + 5),
                  layout.u8(at + 6) & 0x0F, layout.u8(at + 7), layout.u8(at + 8),
                  _events(layout, layout.target(at + 9)), _instruction(layout, at + 12), items)


def _names(layout: bmbm.Layout, at: int) -> dict[int, str]:
    """The state variables' names by number: the records under StateVariables."""
    out, end = {}, at + layout.u16(at + 2)
    at += 5
    while at < end and layout.u8(at) == 0xA7:
        length = layout.u16(at + 1)
        parent, number = layout.u16(at + 3), layout.u16(at + 5)
        raw = layout.payload[at + 7:at + 3 + length]
        try:
            name = raw.decode("utf-8")          # ours, a device named in any alphabet
        except UnicodeDecodeError:
            name = raw.decode("latin-1")
        if parent == 1:
            out[number] = name
        at += 3 + length
    return out


def read(payload: bytes) -> Config:
    layout = bmbm.read(payload)

    def entry(n: int) -> int:
        return layout.target(5 + 4 * n)

    table = entry(bmbm.SCREENS)
    screens = [_screen(layout, n, layout.target(table + 6 + 3 * n))
               for n in range(layout.u24(table + 3))]
    routines = [[_instruction(layout, at + 1 + 3 * i) for i in range(layout.u8(at))]
                for at in _table(layout, entry(bmbm.ROUTINES), 2)]
    modes = [_events(layout, at) for at in _table(layout, entry(bmbm.MODES), 1)]
    names = _names(layout, entry(bmbm.NAME_TREE))
    variables = []
    for number, at in enumerate(_table(layout, entry(bmbm.VARIABLES), 2, skip=6)):
        variable = Variable(number, names.get(number, f"Variable_{number}"),
                            layout.u16(at), layout.u16(at + 2))
        place = at + 7
        for _ in range(layout.u24(at + 4)):
            kind = layout.u8(place)
            handler = Handler(kind, layout.u16(place + 1), layout.u16(place + 3),
                              _instruction(layout, place + 5))
            if kind & 0x7F == 3:
                handler.back = _instruction(layout, place + 8)
                place += 3
            variable.handlers.append(handler)
            place += 8
        variables.append(variable)
    banks = []
    for bank in _table(layout, entry(bmbm.IR), 1):
        signals = []
        for at in _table(layout, bank, 1):
            hold = _words(layout, layout.target(at + 8))
            signals.append(Signal(layout.u8(at), layout.u16(at + 1), layout.u16(at + 3),
                                  _words(layout, layout.target(at + 5)) or [],
                                  hold or None))
        banks.append(signals)
    fonts = []
    for font in _table(layout, entry(bmbm.FONTS), 1):
        glyphs = {}
        for code in range(bmbm.GLYPH_CODES):
            glyph = layout.target(font + 2 + 3 * code)
            if glyph is not None:
                glyphs[code] = payload[glyph + 1:glyph + 1 + layout.u8(glyph)]
        fonts.append(glyphs)
    number_entries = []
    for at in _table(layout, entry(bmbm.INDEXED), 1):
        first = at + bmbm.NUMBER_ENTRY_HEAD + 3
        number_entries.append([
            (f"{layout.u24(first + bmbm.NUMBER_SIZE * i):x}",
             _instruction(layout, first + bmbm.NUMBER_SIZE * i + 3))
            for i in range(layout.u24(at + bmbm.NUMBER_ENTRY_HEAD))])
    stamp = entry(bmbm.TIMESTAMP)
    return Config(payload, layout, screens, routines, modes, variables, banks, fonts,
                  _instruction(layout, entry(bmbm.BOOT)), tuple(payload[stamp + 2:stamp + 8]),
                  layout.u24(table), number_entries)


def text_in(pages: list[list[int]], page: int, glyphs: dict[int, bytes],
            start: int = 0) -> str:
    """The text drawn on one page of a picture from column `start`, read with a font's
    glyphs: at each column the widest glyph drawn there, then a blank column; blank
    columns between glyphs are spaces, and those before the first are not read. A
    column no glyph explains ends the text with "?"."""
    row = pages[page]
    # one shape can be several characters - Logitech's I and l are one glyph, and our
    # face's O and 0 - told apart by the characters beside it, once the text is read
    chars: dict[bytes, list[str]] = {}
    for code, columns in sorted(glyphs.items()):
        if any(columns):
            chars.setdefault(bytes(columns), []).append(chr(code))
    shapes = sorted(chars, key=len, reverse=True)
    blank = len(glyphs.get(0x20, b"\0\0"))
    out: list[list[str]] = []
    x, spaces, unread = start, 0, False
    while x < len(row):
        found = next((shape for shape in shapes
                      if bytes(row[x:x + len(shape)]) == shape
                      and (x + len(shape) >= len(row) or row[x + len(shape)] == 0)), None)
        if found is not None:
            if spaces and out:
                out.append([" " * max(1, round(spaces / (blank + 1)))])
            out.append(chars[found])
            x += len(found) + 1
            spaces = 0
        elif row[x] == 0:
            spaces += 1
            x += 1
        else:
            unread = True
            break
    return _told_apart(out) + ("?" if unread else "")


def _told_apart(read: list[list[str]]) -> str:
    """The characters read, each shape that is several of them as the ones beside it say:
    a letter, not a digit, beside a letter ("OK", not "0K"); lower case after a letter
    when a lower-case letter is beside it ("Play", not "PIay"), else upper ("IR", "PIP")."""
    # a neighbour is a letter, or lower case, when every character it can be is - K and
    # Cyrillic К are one shape in our face, and both letters
    def letter(j: int) -> bool:
        return 0 <= j < len(read) and all(c.isalpha() for c in read[j])

    def small(j: int) -> bool:
        return letter(j) and all(c.islower() for c in read[j])

    out = []
    for i, options in enumerate(read):
        if len(options) == 1:
            out.append(options[0])
            continue
        near = (i - 1, i + 1)
        letters = [c for c in options if c.isalpha()]
        digits = [c for c in options if not c.isalpha()]
        if letters and digits:
            options = letters if any(letter(j) for j in near) else digits
        lower = [c for c in options if c.islower()]
        upper = [c for c in options if not c.islower()]
        out.append((lower if letter(i - 1) and lower and any(small(j) for j in near)
                    else upper or lower)[0])
    return "".join(out)
