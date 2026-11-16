"""A Harmony 688 configuration built from nothing, the way Logitech's software built one.

Every build starts from the platform layer Logitech's software wrote into every
configuration it made for this remote: the clock, the global keys, the Off mode and its
two pictures, and the Activities list. A project's devices go on top of it as Logitech's
software put them there: their signals, power and inputs, help, page, key map and list.
With no devices this is what Logitech's own 670 configuration of 2025, made with no
activities, also holds; activities are not built yet.

Laid out in the order Logitech laid its configurations out, and read back by bmbm.py
before it is returned, so a structure built wrong is refused here rather than on a remote.

Format reference: docs/harmony_688/platform.md
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ... import bdf, ir_protocol, paths
from . import bmbm, drawing, infrared, keys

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
PICTURE, LIST, PAGE, QUESTION = 3, 4, 6, 9
SCREEN_ITEMS = bmbm.SCREEN_HEAD
IR_PRESS, IR_END, QUIET = 0x7D, 0x7C, 0x07
# A key's command waits a tenth of a second before the next, as in Logitech's 688
# configuration of 2016: a device's longer gap between keys, which Logitech's older ones
# waited after every key, drops presses made faster than it.
KEY_GAP = 1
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
    try:
        return text.encode("latin-1") + b"\0"
    except UnicodeEncodeError:
        raise ValueError(f"{text!r} has a character the Harmony 688's fonts cannot hold") from None


def _width(face: bdf.Bitmap, text: str, bold: bool) -> int:
    widths = [len(drawing.glyph_columns(face.glyph(c))) + bold for c in text if face.glyph(c)]
    return sum(widths) + len(widths) - 1 if widths else 0


def wrapped(face: bdf.Bitmap, words: list[str], bold: bool, width: int = drawing.WIDTH
            ) -> list[str]:
    """Lines as Logitech's questions break: a word at a time while it fits, each line
    after the first starting with a space; a device's name is one word."""
    lines: list[str] = []
    for word in words:
        if lines and _width(face, f"{lines[-1]} {word}", bold) <= width:
            lines[-1] = f"{lines[-1]} {word}"
        else:
            lines.append(f" {word}" if lines else word)
    return lines


def _picture(face: bdf.Bitmap, lines: list[tuple[int, int, str, bool]]) -> bytes:
    """A picture of text: each (page, column, text, bold) drawn as the remote would."""
    pages = [[0] * drawing.WIDTH for _ in range(6)]
    for page, x, text, bold in lines:
        for char in text:
            glyph = face.glyph(char)
            if glyph is None:
                continue
            columns = drawing.glyph_columns(glyph)
            for column in drawing.emboldened(columns) if bold else columns:
                if x < drawing.WIDTH:
                    pages[page][x] |= column
                x += 1
            x += 1
    return drawing.encode_bitmap(pages)


def platform(built: datetime, devices: list[dict] = (), library=None,
             scaffold: Path | None = None) -> bytes:
    """The configuration built at `built` for the project's `devices`, with no
    activities; with no devices, the platform layer alone."""
    directory = Path(paths.scaffolds(SCAFFOLD) if scaffold is None else scaffold)
    face = bdf.Bitmap.read(directory / FACE)
    plan = [_device_plan(device, library) for device in devices]
    year = built.year - 2000
    clock = (built.second, built.minute, built.hour, built.day - 1, built.month - 1, year)
    clock_names = [*CLOCK, f"Year_{year + 2}"]

    # every screen and routine numbered before anything refers to one
    # Help and Off reach the devices with power commands, in the project's order
    powered = [n for n, device in enumerate(plan) if device["powered"]]
    following = dict(zip(powered, powered[1:]))
    screens: list[str] = []
    for n in powered:
        screens += [f"now off {n}", f"is off {n}", f"fixed {n}"]
    screens += [f"asked {n}" for n in powered]
    for n, _device in enumerate(plan):
        screens += [f"key map {n}", f"page {n}"]
    if plan:
        screens.append("devices")
    screens += ["off", "more", "activities"]
    screen = {name: number for number, name in enumerate(screens)}

    routines = ["show off"]
    for n in powered:
        routines += [f"no, now {n}", f"no, is {n}"]
    for n, device in enumerate(plan):
        routines += [f"send {n} {command}" for command in device["commands"]]
        if n in powered:
            routines += [f"power on {n}"]
    routines += ["off enter", "boot"]
    routines += [f"quietly off {n}" for n in powered]
    routines += [f"set off {n}" for n in powered]
    routine = {name: number for number, name in enumerate(routines)}

    # the clock: each of minutes to months rolling over to 0 adds one to the next
    variables = [("Clock::" + name, value, int(name.rsplit("_", 1)[1]),
                  _handler(0xFFFE, 0, sub(0xF2, n + 1)) if 1 <= n <= 4 else b"")
                 for n, (name, value) in enumerate(zip(clock_names, clock))]
    power_variable = {}
    for n, device in enumerate(plan):
        if n in powered:
            power_variable[n] = len(variables)
            handlers = _handler(1, 0, op(CALL, routine[f"power on {n}"])) \
                + _handler(0, 1, op(CALL, routine[f"send {n} {device['off']}"]))
            variables.append((f"{device['name']}::Power_2", 1, 2, handlers))
        if device["inputs"]:
            handlers = b"".join(_handler(0xFFFE, k, op(CALL, routine[f"send {n} {command}"]))
                                for k, (_name, command) in enumerate(device["inputs"]))
            variables.append((f"{device['name']}::Input_{len(device['inputs'])}", 0,
                              len(device["inputs"]), handlers))

    a = Assembly()
    entries = {bmbm.END_MARKER: "end", bmbm.NAME_TREE: "names", bmbm.JOURNAL: "journal",
               bmbm.TIMESTAMP: "timestamp", bmbm.SCREENS: "screens", bmbm.FONTS: "fonts",
               bmbm.IR: "ir banks", bmbm.VARIABLES: "variables", bmbm.SWITCHES: "switches",
               bmbm.ROUTINES: "routines", bmbm.DIGITS: "digit tables", bmbm.MODES: "modes",
               bmbm.BOOT: "boot", bmbm.INDEXED: "indexed"}
    a.place("header", bmbm.MAGIC + bytes(bmbm.STRINGS_AT - 4),
            {5 + 4 * entry: target for entry, target in entries.items()})
    a.place("marker", bmbm.STRINGS)

    # the labels, all of them first, each once
    labels: dict[str, str] = {}

    def text(value: str) -> str:
        if value not in labels:
            labels[value] = f"label {len(labels)}"
            a.place(labels[value], label(value))
        return labels[value]

    bodies: dict[str, tuple] = {}         # screen -> (header, items, keys, pictures)
    help_key = [(keys.HELP, op(CALL, routine["show off"]))]
    for n in powered:
        device = plan[n]
        after = op(SHOW, screen[f"asked {following[n]}"]) if n in following \
            else op(CALL, routine["show off"])
        questions = {
            f"now off {n}": (["Now is the", device["name"], "off?"],
                             op(SHOW, screen[f"fixed {n}"]), op(CALL, routine[f"no, now {n}"])),
            f"is off {n}": (["Is the", device["name"], "off?"],
                            op(SHOW, screen[f"fixed {n}"]), op(CALL, routine[f"no, is {n}"])),
            f"fixed {n}": (["Did that Fix the", "Problem?"], op(CALL, routine["show off"]),
                           after),
        }
        for name, (words, yes, no) in questions.items():
            bodies[name] = _question(face, words, yes, no, help_key, text)
    for n in powered:
        yes = op(SHOW, screen[f"asked {following[n]}"]) if n in following \
            else op(CALL, routine["show off"])
        bodies[f"asked {n}"] = _question(face, ["Is the", plan[n]["name"], "off?"], yes,
                                         op(CALL, routine[f"no, is {n}"]), help_key, text)
    for n, device in enumerate(plan):
        page = screen[f"page {n}"]
        bound = dict(device["keys"])
        pictures = []
        for key_name in keys.PICTURES:
            if key_name in bound:
                button = next(b for _c, b, k in keys.DEVICE_KEYS if k == key_name)
                pictures.append(_picture(face, [(0, 0, "Button:", True), (1, 5, button, False),
                                                (2, 0, "Action:", True),
                                                (3, 5, f"IR: {bound[key_name]}", False),
                                                (5, 0, "-Exit", True)]))
        bodies[f"key map {n}"] = (
            bytes((len(pictures), 0, PICTURE, 6, PICTURE_FLAGS, 0, 0, 0, 0)),
            [(op(SHOW, page), None) for _p in pictures], [], pictures)
        page_keys = [(code, op(CALL, routine[f"send {n} {bound[key_name]}"]))
                     for code, _b, key_name in keys.DEVICE_KEYS if key_name in bound]
        page_keys.append((keys.MAP, op(SHOW, screen[f"key map {n}"])))
        items = [(op(0), text(device["name"]))]
        items += [(op(CALL, routine[f"send {n} {command}"]), text(name))
                  for command, name in device["page"]]
        bodies[f"page {n}"] = (bytes((len(items), 0, PAGE, 6, LIST_FLAGS, 0x01, 0, 1, 0)),
                               items, page_keys, [])
    if plan:
        bodies["devices"] = (bytes((len(plan), 0, LIST, 6, LIST_FLAGS, 0x01, 0, 0, 0)),
                             [(op(SHOW, screen[f"page {n}"]), text(device["name"]))
                              for n, device in enumerate(plan)],
                             [(keys.DEVICES, op(CALL, routine["show off"]))], [])
    off_pages = [drawing.encode_bitmap(drawing.pages_from_png((directory / name).read_bytes()))
                 for name in (OFF_PICTURE, MORE_PICTURE)]
    picture_head = bytes((1, 0, PICTURE, 6, PICTURE_FLAGS, 0, 0, 0, 0))
    bodies["off"] = (picture_head, [(op(0), None)],
                     [(key, op(SHOW, screen["more"])) for key in [*NAVIGATION, MORE_KEY]],
                     off_pages[:1])
    bodies["more"] = (picture_head, [(op(0), None)], [(MORE_KEY, op(SHOW, screen["off"]))],
                      off_pages[1:])
    bodies["activities"] = (bytes((2, 0, LIST, 6, LIST_FLAGS, 0x01, 0x01, 1, 1)),
                            [(op(0), text("Choose Activity:")),
                             (op(0), text('("Next" for more)'))],
                            [(ACTIVITIES_KEY, op(0x07, 0xFFFE))], [])

    # the screens, each after its key table and what its items point at
    for number, name in enumerate(screens):
        head, items, screen_keys, pictures = bodies[name]
        a.place(f"keys {number}", events(screen_keys))
        pointers = {9: f"keys {number}"}
        a.place(f"unused label {number}", b"\0")        # an empty label no item points at
        if pictures:
            for i, picture in enumerate(pictures):
                a.place(f"bitmap {number} {i}", picture)
            body = b"".join(instruction + bytes(3) for instruction, _label in items)
            pointers.update({SCREEN_ITEMS + 6 * i + 3: f"bitmap {number} {i}"
                             for i in range(len(items))})
        else:
            body = b"".join(instruction + bytes(3) for instruction, _label in items)
            pointers.update({SCREEN_ITEMS + 6 * i + 3: item_label
                             for i, (_instruction, item_label) in enumerate(items)})
        a.place(f"screen {number}", head + bytes(9) + body, pointers)
    names = [f"screen {n}" for n in range(len(screens))]
    # a u24 Logitech wrote as 1 in every configuration, then the count
    a.table("screens", (1).to_bytes(3, "little") + len(names).to_bytes(3, "little"), names)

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

    for number, (_name, value, size, handlers) in enumerate(variables):
        count = sum(1 for _ in _each_handler(handlers))
        a.place(f"variable {number}", value.to_bytes(2, "little") + size.to_bytes(2, "little")
                + count.to_bytes(3, "little") + handlers)
    count = len(variables).to_bytes(2, "little")
    a.table("variables", count + count + bytes(2) + (0x40).to_bytes(2, "little"),
            [f"variable {n}" for n in range(len(variables))])
    a.place("switches", b"\0")

    # the modes: 0 the keys every mode has, then 1 and 2 empty, then Off
    global_keys = [(key, op(NAVIGATE, value)) for key, value in NAVIGATION.items()]
    global_keys += [(OFF_KEY, sub(MODE, OFF_MODE)), (MORE_KEY, op(NAVIGATE, 0xFFA1)),
                    (LIGHT_KEY, sub(BACKLIGHT, 0x80)), (LIGHT_ON_KEY, sub(BACKLIGHT, 30)),
                    (ACTIVITIES_KEY, op(SHOW, screen["activities"]))]
    off_mode = [(ENTER, op(CALL, routine["off enter"])),
                (RESELECT, op(CALL, routine["show off"]))]
    if powered:
        off_mode.append((keys.HELP, op(SHOW, screen[f"asked {powered[0]}"])))
    if plan:
        off_mode.append((keys.DEVICES, op(SHOW, screen["devices"])))
    modes = [events(global_keys), events([]), events([]), events(off_mode)]
    for number, mode in enumerate(modes):
        a.place(f"mode {number}", mode)
    a.table("modes", bytes((len(modes),)), [f"mode {n}" for n in range(len(modes))])

    a.place("names", _names([name for name, *_rest in variables]))
    a.place("boot", op(CALL, routine["boot"]))
    a.place("journal", JOURNAL)
    a.place("timestamp", b"\xde\xad" + bytes(clock) + b"\xbe\xef" + bytes(3))
    a.place("indexed", b"\0")

    code: dict[str, list[bytes]] = {
        "show off": [op(SHOW, screen["off"])],
        "off enter": [op(CALL, routine["show off"])]
        + [op(CALL, routine[f"set off {n}"]) for n in powered],
        "boot": [*(op(SET_SETTING, (0xF0 | s) << 8 | v) for s, v in enumerate(SETTINGS)),
                 sub(PUSH, 0), sub(PUSH, CURRENT_MODE), sub(PUSH, CURRENT_SCREEN),
                 sub(MODE, OFF_MODE),
                 op(SET_SETTING, (0xF0 | LAST_SETTING[0]) << 8 | LAST_SETTING[1])],
    }
    # a device's signals are its own bank: an IR instruction names the bank, then the
    # signal in it, or the tenths of a second to wait after it
    for n, device in enumerate(plan):
        if len(device["commands"]) > 0xFF:
            raise ValueError(f"{device['name']!r} has more commands than a bank holds")
        for i, command in enumerate(device["commands"]):
            code[f"send {n} {command}"] = [op(IR_PRESS, n << 8 | i),
                                           op(IR_END, n << 8 | KEY_GAP)]
        if n not in powered:
            continue
        off = op(CALL, routine[f"send {n} {device['off']}"])
        quiet = op(CALL, routine[f"quietly off {n}"])
        code[f"no, now {n}"] = [off, quiet, op(SHOW, screen[f"is off {n}"])]
        code[f"no, is {n}"] = [off, quiet, op(SHOW, screen[f"now off {n}"])]
        code[f"power on {n}"] = [op(CALL, routine[f"send {n} {device['on']}"]),
                                 op(IR_END, n << 8 | device["power delay"])]
        variable = 0x80 + power_variable[n]
        code[f"quietly off {n}"] = [op(QUIET, 0xFFFF), op(variable, 1)]
        code[f"set off {n}"] = [op(variable, 1)]
    for name in routines:
        instructions = code[name]
        a.place(f"routine {routine[name]}", bytes((len(instructions),)) + b"".join(instructions))

    for n, device in enumerate(plan):
        digits = [op(CALL, routine[f"send {n} {command}"]) for command in device["digits"]]
        if len(digits) == 10:
            a.place(f"digits {n}", bytes(14) + b"".join(digits))
    tables = [f"digits {n}" for n in range(len(plan)) if f"digits {n}" in a.at]
    a.table("digit tables", bytes((len(tables),)), tables)

    # the IR: a bank of each device's signals, in the order its routines send them
    for n, device in enumerate(plan):
        for i, signal in enumerate(device["signals"]):
            a.place(f"press {n} {i}", signal.press)
            if signal.hold:
                a.place(f"hold {n} {i}", signal.hold)
            a.place(f"release {n} {i}", b"\0\0")
            frames = [f"press {n} {i}", f"hold {n} {i}" if signal.hold else f"release {n} {i}",
                      f"release {n} {i}"]
            a.place(f"signal {n} {i}", signal.head() + bytes(18),
                    {5 + 3 * k: frames[k % 3] for k in range(6)})
        a.table(f"bank {n}", bytes((len(device["signals"]),)),
                [f"signal {n} {i}" for i in range(len(device["signals"]))])
    a.table("ir banks", bytes((len(plan),)), [f"bank {n}" for n in range(len(plan))])
    a.table("routines", len(routines).to_bytes(2, "little"),
            [f"routine {n}" for n in range(len(routines))])
    a.place("end", bmbm.END)

    payload = a.finish()
    bmbm.read(payload)
    return payload


def _handler(before: int, after: int, instruction: bytes) -> bytes:
    """Kind 0: the instruction once, when the variable goes from `before` to `after`."""
    return b"\0" + before.to_bytes(2, "little") + after.to_bytes(2, "little") + instruction


def _each_handler(handlers: bytes):
    at = 0
    while at < len(handlers):
        yield handlers[at:at + 8]
        at += 8


def _question(face, words, yes, no, screen_keys, text) -> tuple:
    """A type 9 screen: up to four lines of the question, then Yes and No."""
    lines = wrapped(face, words, bold=True)
    if len(lines) > 4:
        raise ValueError(f"{' '.join(words)!r} does not fit a Harmony 688 question")
    lines += [""] * (4 - len(lines))
    items = [(op(0), text(line)) for line in lines] + [(yes, text("Yes")), (no, text("No"))]
    return (bytes((len(items), 0, QUESTION, 6, LIST_FLAGS, 0x01, 0, 4, 0)), items,
            screen_keys, [])


def _device_plan(device: dict, library=None) -> dict:
    """What a device brings: its commands in the order their signals are laid out -
    those on keys in key order, then those on its page - and its power, inputs and
    digits, each by command name."""
    library = {**ir_protocol.catalog(), **(device.get("portable_protocol_definitions") or {}),
               **(library or {})}
    signals = device.get("signals") or {}
    labels = dict((name, shown) for name, shown in device.get("screen_buttons") or [])
    bound_to = {}
    for entry in device.get("commands") or []:
        name, bound = entry[0], entry[4] if len(entry) > 4 else None
        for key in [bound] if isinstance(bound, str) else bound or []:
            if name in signals and key not in bound_to:
                bound_to[key] = name
    on_keys = [(key_name, bound_to[key_name]) for _code, _b, key_name in keys.DEVICE_KEYS
               if key_name in bound_to]
    taken = {command for _key, command in on_keys}
    page = [(name, labels.get(name, name)) for name in (e[0] for e in device["commands"])
            if name in signals and name not in taken]
    on = device.get("power_on_cmd") or device.get("power_cmd")
    off = device.get("power_off_cmd") or device.get("power_cmd")
    always_on = bool(device.get("always_on"))
    if not always_on and (not on or not off or on not in signals or off not in signals):
        raise ValueError(f"{device.get('label')!r} has no power command a Harmony 688 can "
                         "send; a device without one is not built yet")
    commands = list(dict.fromkeys([command for _key, command in on_keys]
                                  + [name for name, _l in page]))
    inputs = [(name, command) for name, command in device.get("inputs") or []
              if command in signals]
    digits = [bound_to.get(name) for name in keys.DIGITS]
    return {
        "name": device["label"],
        "keys": on_keys,
        "page": page,
        "commands": commands,
        "signals": [infrared.lower(signals[name], library) for name in commands],
        "on": on, "off": off,
        "powered": not always_on,       # an always-on device is left out of power and Help
        "inputs": inputs,
        "digits": digits if all(digits) else [],
        "interkey": min(0xFF, max(1, round((device.get("press_interkey") or 100) / 100))),
        "power delay": min(0xFF, max(1, round((device.get("power_delay") or 0) / 100))),
    }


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
