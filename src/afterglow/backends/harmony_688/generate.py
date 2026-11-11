"""A Harmony 688 configuration built from nothing, the way Logitech's software built one.

Every build starts from the platform layer Logitech's software wrote into every
configuration it made for this remote: the clock, the global keys, the Off mode and its
two pictures, and the Activities list. What is set up on top of it - devices, activities,
help - comes later; with none, this is what Logitech's own 670 configuration of 2025, made
with no activities, also holds.

Laid out in the order Logitech laid its configurations out, and read back by bmbm.py
before it is returned, so a structure built wrong is refused here rather than on a remote.

Format reference: docs/harmony_688/platform.md
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ... import bdf, paths
from . import bmbm, drawing

SCAFFOLD = "harmony-688"
FACE = "fonts/galmuri/GalmuriAfterglow7-688.bdf.gz"
OFF_PICTURE, MORE_PICTURE = "images/off.png", "images/off-more.png"

# opcodes
SET_SETTING, SUB, NAVIGATE, SHOW, CALL = 0x3F, 0x1F, 0x0F, 0x7E, 0x7F
MODE, PUSH, BACKLIGHT = 0xFF, 0xFE, 0xEC
CURRENT_MODE, CURRENT_SCREEN = 0xFE, 0xFD
ENTER, RESELECT = 1, 5

# keys
OFF_KEY, ACTIVITIES_KEY, MORE_KEY = 0xBE, 0x8E, 0x99
LIGHT_KEY, LIGHT_ON_KEY = 0x95, 0xD5
NAVIGATION = {0xB7: 0xFFD0, 0xAB: 0xFFD1, 0xB1: 0xFFD2, 0x8D: 0xFFD4, 0x93: 0xFFD5,
              0x94: 0xFFD6}

OFF_MODE = 3                 # modes 1 and 2 are empty in every configuration seen
SETTINGS = (15, 15, 2, 2)    # settings 0-3, then 4 := 100, as the boot routine of 2016 on
LAST_SETTING = (4, 100)
CLOCK = ("Second_60", "Minute_60", "Hour_24", "Day_31", "Month_12")
JOURNAL = bytes.fromhex("003c00001e00e01f")  # 15360 records, flash 0x1E0000-0x1FE000
PICTURE, LIST = 3, 4
PICTURE_FLAGS, LIST_FLAGS = 0x89, 0x83


def op(code: int, operand: int = 0) -> bytes:
    return operand.to_bytes(2, "little") + bytes((code,))


def sub(which: int, value: int) -> bytes:
    return op(SUB, which << 8 | value)


def events(pairs: list[tuple[int, bytes]]) -> bytes:
    return bytes((len(pairs),)) + b"".join(bytes((event,)) + instruction
                                          for event, instruction in pairs)


class Assembly:
    """Blocks laid end to end, each pointer filled in from where its target landed."""

    def __init__(self):
        self.out = bytearray()
        self.at: dict[str, int] = {}
        self.fixups: list[tuple[int, str]] = []

    def place(self, name: str, data: bytes, pointers: dict[int, str] | None = None) -> None:
        if name in self.at:
            raise ValueError(f"{name} is placed twice")
        self.at[name] = len(self.out)
        self.fixups += [(len(self.out) + offset, target)
                        for offset, target in (pointers or {}).items()]
        self.out += data

    def table(self, name: str, head: bytes, targets: list[str]) -> None:
        """A head (a count and what follows it) and a pointer to each target."""
        self.place(name, head + bytes(3 * len(targets)),
                   {len(head) + 3 * i: target for i, target in enumerate(targets)})

    def finish(self) -> bytes:
        for at, target in self.fixups:
            self.out[at:at + 3] = (bmbm.BASE + self.at[target]).to_bytes(3, "little")
        return bytes(self.out)


def _font(face: bdf.Bitmap, bold: bool) -> list[bytes | None]:
    """A glyph for each byte a label can hold, which is its Latin-1 character."""
    glyphs: list[bytes | None] = []
    for code in range(bmbm.GLYPH_CODES):
        glyph = face.glyph(chr(code)) if code >= 0x20 and not 0x7F <= code < 0xA0 else None
        if glyph is None:
            glyphs.append(None)
            continue
        columns = drawing.glyph_columns(glyph)
        columns = drawing.emboldened(columns) if bold else columns
        glyphs.append(bytes((len(columns),)) + columns)
    return glyphs


def label(text: str) -> bytes:
    return text.encode("latin-1") + b"\0"


def platform(built: datetime, scaffold: Path | None = None) -> bytes:
    """The configuration with no devices and no activities, built at `built`."""
    directory = Path(paths.scaffolds(SCAFFOLD) if scaffold is None else scaffold)
    face = bdf.Bitmap.read(directory / FACE)
    year = built.year - 2000
    clock = (built.second, built.minute, built.hour, built.day - 1, built.month - 1, year)
    names = [*CLOCK, f"Year_{year + 2}"]

    a = Assembly()
    entries = {bmbm.END_MARKER: "end", bmbm.NAME_TREE: "names", bmbm.JOURNAL: "journal",
               bmbm.TIMESTAMP: "timestamp", bmbm.SCREENS: "screens", bmbm.FONTS: "fonts",
               bmbm.IR: "ir banks", bmbm.VARIABLES: "variables", bmbm.SWITCHES: "switches",
               bmbm.ROUTINES: "routines", bmbm.DIGITS: "digit tables", bmbm.MODES: "modes",
               bmbm.BOOT: "boot", bmbm.INDEXED: "indexed"}
    a.place("header", bmbm.MAGIC + bytes(bmbm.STRINGS_AT - 4),
            {5 + 4 * entry: target for entry, target in entries.items()})
    a.place("marker", bmbm.STRINGS)

    # the labels, all of them first
    lines = {"title": "Choose Activity:", "hint": '("Next" for more)'}
    for name, text in lines.items():
        a.place(f"label {name}", label(text))

    # the screens, each after its key table and what its items point at
    off, more, activities = 0, 1, 2
    pictures = (("off", OFF_PICTURE, [(key, op(SHOW, more)) for key in [*NAVIGATION, MORE_KEY]]),
                ("more", MORE_PICTURE, [(MORE_KEY, op(SHOW, off))]))
    for number, (name, picture, keys) in enumerate(pictures):
        a.place(f"keys {name}", events(keys))
        a.place(f"unused label {name}", b"\0")        # an empty label no item points at
        a.place(f"bitmap {name}", drawing.encode_bitmap(
            drawing.pages_from_png((directory / picture).read_bytes())))
        a.place(f"screen {number}",
                bytes((1, 0, PICTURE, 6, PICTURE_FLAGS, 0, 0, 0, 0)) + bytes(9)
                + op(0) + bytes(3),
                {9: f"keys {name}", 21: f"bitmap {name}"})
    a.place("keys activities", events([(ACTIVITIES_KEY, op(0x07, 0xFFFE))]))
    a.place("unused label activities", b"\0")
    a.place(f"screen {activities}",
            bytes((2, 0, LIST, 6, LIST_FLAGS, 0x01, 0x01, 1, 1)) + bytes(9)
            + op(0) + bytes(3) + op(0) + bytes(3),
            {9: "keys activities", 21: "label title", 27: "label hint"})
    screens = [f"screen {n}" for n in (off, more, activities)]
    # a u24 Logitech wrote as 1 in every configuration, then the count
    a.table("screens", (1).to_bytes(3, "little") + len(screens).to_bytes(3, "little"),
            screens)

    # the fonts: 0 the bold the screens' titles use, 1 the regular
    for number, bold in ((0, True), (1, False)):
        glyphs = _font(face, bold)
        for code, glyph in enumerate(glyphs):
            if glyph is not None:
                a.place(f"glyph {number} {code}", glyph)
        # a code the font does not draw keeps a zero pointer
        a.place(f"font {number}", b"\xfd\x08" + bytes(3 * bmbm.GLYPH_CODES),
                {2 + 3 * code: f"glyph {number} {code}"
                 for code, glyph in enumerate(glyphs) if glyph is not None})
    fonts = ["font 0", "font 1"]
    a.table("fonts", bytes((len(fonts),)), fonts)

    # the clock: each of seconds to month rolling over adds one to the next
    for number, value in enumerate(clock):
        handlers = b""
        if 1 <= number <= 4:
            handlers = b"\0" + (0xFFFE).to_bytes(2, "little") + bytes(2) \
                + sub(0xF2, number + 1)
        a.place(f"variable {number}", value.to_bytes(2, "little")
                + int(names[number].rsplit("_", 1)[1]).to_bytes(2, "little")
                + (len(handlers) // 8).to_bytes(3, "little") + handlers)
    count = len(clock).to_bytes(2, "little")
    a.table("variables", count + count + bytes(2) + (0x40).to_bytes(2, "little"),
            [f"variable {n}" for n in range(len(clock))])
    a.place("switches", b"\0")

    # the modes: 0 the keys every mode has, then 1 and 2 empty, then Off
    show_off, off_enter, boot = 0, 1, 2
    global_keys = [(key, op(NAVIGATE, value)) for key, value in NAVIGATION.items()]
    global_keys += [(OFF_KEY, sub(MODE, OFF_MODE)), (MORE_KEY, op(NAVIGATE, 0xFFA1)),
                    (LIGHT_KEY, sub(BACKLIGHT, 0x80)), (LIGHT_ON_KEY, sub(BACKLIGHT, 30)),
                    (ACTIVITIES_KEY, op(SHOW, activities))]
    modes = [events(global_keys), events([]), events([]),
             events([(ENTER, op(CALL, off_enter)), (RESELECT, op(CALL, show_off))])]
    for number, mode in enumerate(modes):
        a.place(f"mode {number}", mode)
    a.table("modes", bytes((len(modes),)), [f"mode {n}" for n in range(len(modes))])

    a.place("names", _names(["Clock::" + name for name in names]))
    a.place("boot", op(CALL, boot))
    a.place("journal", JOURNAL)
    a.place("timestamp", b"\xde\xad" + bytes(clock) + b"\xbe\xef" + bytes(3))
    a.place("indexed", b"\0")

    routines = [
        [op(SHOW, off)],
        [op(CALL, show_off)],
        [*(op(SET_SETTING, (0xF0 | s) << 8 | v) for s, v in enumerate(SETTINGS)),
         sub(PUSH, 0), sub(PUSH, CURRENT_MODE), sub(PUSH, CURRENT_SCREEN),
         sub(MODE, OFF_MODE), op(SET_SETTING, (0xF0 | LAST_SETTING[0]) << 8 | LAST_SETTING[1])],
    ]
    for number, instructions in enumerate(routines):
        a.place(f"routine {number}", bytes((len(instructions),)) + b"".join(instructions))
    a.place("digit tables", b"\0")
    a.place("ir banks", b"\0")
    a.table("routines", len(routines).to_bytes(2, "little"),
            [f"routine {n}" for n in range(len(routines))])
    a.place("end", bmbm.END)

    payload = a.finish()
    bmbm.read(payload)
    return payload


def _names(variables: list[str]) -> bytes:
    """Root, StateVariables under it, and each variable under that, by number."""
    records = [(0, 0, "Root"), (0, 1, "StateVariables")]
    records += [(1, number, name) for number, name in enumerate(variables)]
    body = b"".join(b"\xa7" + (4 + len(name)).to_bytes(2, "little")
                    + parent.to_bytes(2, "little") + number.to_bytes(2, "little")
                    + name.encode("ascii") for parent, number, name in records)
    return b"\xed\xfe" + (5 + len(body)).to_bytes(2, "little") + b"\0" + body + b"\xef\xbe"


def platform_pictures(layout: bmbm.Layout) -> tuple[bytes, bytes]:
    """The Off mode's two pictures in a configuration: the one its reselect shows, and
    the one the More key turns that to."""
    def instructions(routine: int) -> list[tuple[int, int]]:
        table = layout.target(5 + 4 * bmbm.ROUTINES)
        at = layout.target(table + 2 + 3 * routine)
        return [(layout.u8(at + 3 + 3 * i), layout.u16(at + 1 + 3 * i))
                for i in range(layout.u8(at))]

    def event(at: int, wanted: int) -> tuple[int, int]:
        pairs = [(layout.u8(at + 1 + 4 * i), at + 2 + 4 * i) for i in range(layout.u8(at))]
        where = next(place for code, place in pairs if code == wanted)
        return layout.u8(where + 2), layout.u16(where)

    def screen(number: int) -> int:
        return layout.target(layout.target(5 + 4 * bmbm.SCREENS) + 6 + 3 * number)

    boot = layout.target(5 + 4 * bmbm.BOOT)
    mode = [operand & 0xFF for code, operand in instructions(layout.u16(boot))
            if code == SUB and operand >> 8 == MODE][-1]
    mode_at = layout.target(layout.target(5 + 4 * bmbm.MODES) + 1 + 3 * mode)
    code, routine = event(mode_at, RESELECT)
    shown = [operand for code, operand in instructions(routine) if code == SHOW][0]
    code, other = event(layout.target(screen(shown) + 9), MORE_KEY)
    out = []
    for number in (shown, other):
        bitmap = layout.target(screen(number) + bmbm.SCREEN_HEAD + 3)
        out.append(layout.payload[bitmap:layout.blocks[bitmap].end])
    return out[0], out[1]
