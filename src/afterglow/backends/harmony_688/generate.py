"""A Harmony 688 configuration built from nothing, the way Logitech's software built one.

Every build starts from the platform layer Logitech's software wrote into every
configuration it made for this remote: the clock, the global keys, the Off mode and its
two pictures, and the Activities list. A project's devices go on top of it as Logitech's
software put them there: their signals, power and inputs, help, page, key map and list.
Its activities, each a mode, go on top of those. With no devices this is what
Logitech's own 670 configuration of 2025, made with no activities, also holds.

Laid out in the order Logitech laid its configurations out, and read back by bmbm.py
before it is returned, so a structure built wrong is refused here rather than on a remote.

Format reference: docs/harmony_688/platform.md
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import functools
import json

from ...i18n import tr
from ... import activity_layouts, bdf, ir_protocol, paths, project_devices
from ...bold import glyph as emboldened
from ...limits import Limit
from ...limits import check as check_counts
from . import activities as activity_plans
from . import bmbm, catalogue, drawing, infrared, keys, limits

SCAFFOLD = "harmony-688"
FACE = "fonts/galmuri/GalmuriAfterglow7-688.bdf.gz"
LOGO = "images/harmony.png"
# A scaffold's or a theme's look: its typeface and its pictures, by file (scaffold README)
MANIFEST, MANIFEST_SCHEMA = "assets.json", "afterglow-688-theme/1"
LOGO_ROWS = 32               # the Off screen's top four pages; its words go under them


class Face:
    """A theme's typeface over the scaffold's: a letter the theme's face lacks, or draws
    outside the remote's eight rows, is the scaffold's, so a theme can be a face of
    capitals alone and every translation still draws."""

    def __init__(self, own: bdf.Bitmap, fallback: bdf.Bitmap | None = None):
        self.own, self.fallback = own, fallback
        self.index = {**(fallback.index if fallback else {}), **own.index}

    def glyph(self, char: str) -> dict | None:
        glyph = self.own.glyph(char)
        if self.fallback is None:
            return glyph
        if glyph is not None:
            try:
                drawing.glyph_columns(glyph)
                return glyph
            except (ValueError, IndexError):
                pass
        return self.fallback.glyph(char)


@dataclass(frozen=True)
class Look:
    face: Face
    logo: bytes              # the Harmony logo, a PNG of any size


def manifest(directory: Path) -> dict:
    """A scaffold's or theme's `assets.json` (the One family's shape: `typeface` by role,
    `pictures` by role as file and size), or exactly what is wrong with it."""
    path = Path(directory) / MANIFEST
    if not path.is_file():
        raise FileNotFoundError(f"{path} does not exist, so {directory} is not a "
                                "Harmony 688 look")
    data = json.loads(path.read_text("utf-8"))
    if data.get("schema") != MANIFEST_SCHEMA:
        raise ValueError(f"{path} declares {data.get('schema')!r}, not {MANIFEST_SCHEMA!r}")
    return data


def _file(directory: Path, scaffold: Path, kind: str, role: str) -> Path:
    """A look's file for a role: the theme's where it names one it has, else the
    scaffold's, so a theme of a logo alone is its manifest and that picture."""
    for folder in (directory, scaffold):
        entry = (manifest(folder).get(kind) or {}).get(role)
        name = entry.get("file") if isinstance(entry, dict) else entry
        if name and (folder / name).is_file():
            return folder / name
    raise FileNotFoundError(f"the Harmony 688 scaffold has no {kind} {role!r}")


@functools.lru_cache(maxsize=1)
def default_face() -> bdf.Bitmap:
    """The scaffold's typeface: Galmuri Afterglow 7 688."""
    return bdf.Bitmap.read(Path(paths.scaffolds(SCAFFOLD)) / FACE)


def look(directory: Path | None = None) -> Look:
    """What a build draws with: the scaffold's typeface and logo, or a theme's - a folder
    laid out like the scaffold (themes.py) - over the scaffold's."""
    scaffold = Path(paths.scaffolds(SCAFFOLD))
    directory = scaffold if directory is None else Path(directory)
    own = bdf.Bitmap.read(_file(directory, scaffold, "typeface", "regular"))
    same = directory.resolve() == scaffold.resolve()
    return Look(face=Face(own, None if same else default_face()),
                logo=_file(directory, scaffold, "pictures", "harmony").read_bytes())

# opcodes
SET_SETTING, SUB, NAVIGATE, SHOW, CALL = 0x3F, 0x1F, 0x0F, 0x7E, 0x7F
MODE, PUSH, BACKLIGHT = 0xFF, 0xFE, 0xEC
CURRENT_MODE, CURRENT_SCREEN = 0xFE, 0xFD
ENTER, RESELECT = 1, 5

# keys
# the 688's; a keypad's own are keys.Keypad's
OFF_KEY, ACTIVITIES_KEY, MORE_KEY = keys.H688.off, keys.H688.activities, keys.H688.more
EXIT = 2
HELD = keys.HELD
SCREEN_KEY_TARGETS = (0xFFD0, 0xFFD1, 0xFFD2, 0xFFD4, 0xFFD5, 0xFFD6)


def navigation(keypad: keys.Keypad) -> dict[int, int]:
    """Each screen key and the item it selects."""
    return dict(zip(keypad.screen_keys, SCREEN_KEY_TARGETS))

OFF_MODE = 3                 # modes 1 and 2 are empty in every configuration seen
FIRST_ACTIVITY_MODE = 4      # then a mode for each activity
OTHER = 0xFFFD               # a handler's "from": any value but the new one
SETTINGS = (15, 15, 2, 2)    # settings 0-3, then 4 := 100, as the boot routine of 2016 on
LAST_SETTING = (4, 100)
# setting 3: every key turns the backlight on, or only the keys the remote's own flow
# answers - Off, Help, More, Devices, Next, the screen and activity keys
ALL_KEYS, FLOW_KEYS = 2, 3
CLOCK = ("Second_60", "Minute_60", "Hour_24", "Day_31", "Month_12")
JOURNAL = bytes.fromhex("003c00001e00e01f")  # 15360 records, flash 0x1E0000-0x1FE000
PICTURE, LIST, PAGE, QUESTION = 3, 4, 6, 9
SCREEN_ITEMS = bmbm.SCREEN_HEAD
IR_PRESS, IR_END, QUIET = 0x7D, 0x7C, 0x07
# A key's command waits its device's gap between keys, as in every Logitech arch-7
# configuration read (688, 676, 670, 659, 620; table in afterglow-research/harmony-688.md):
# 0.1 to 0.5 s. A device with a longer gap (1 s and more in Logitech's) sends its keys
# with no wait at all, its gap kept for sequences. Logitech never had a key wait more than
# half a second, so that is the line (unconfirmed between 0.5 and 1 s). A key pressed
# during the wait is never seen. A device with no gap set waits a tenth of a second.
KEY_GAP = 1
LONGEST_KEY_GAP = 5          # tenths of a second
BARE_KEY_GAP = 10            # the shortest gap Logitech sent keys with no wait for (1 s)
LONGEST_ROUTINE = 16         # instructions; a longer routine goes on in another
CHANNEL_DIGITS = 6           # a number entry's number: three bytes of BCD
LONGEST_WAIT = 0xFF          # tenths of a second one 7C waits; a longer wait is several
PICTURE_FLAGS, LIST_FLAGS = 0x89, 0x83
# a list of favorites, as the 659's favourite channels (type 10): flags 0 and 1, a label
# (1), a two-byte value (4), keys to the selected item first (6), paging round (7)
FAVORITES, FAVORITE_FLAGS, FAVORITE_SIZE, NO_VALUE = 10, 0xD3, 8, 0xFFFF
NEXT_PAGE, PREVIOUS_PAGE = 0xFFA1, 0xFFA0
BACK_KEYS = ("Exit", "Info", "Menu", "Guide")   # on the list: send, then the page again
TOUR_FLAGS = 0xA9            # a picture whose pages each have a key table of their own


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


# The codes a label's letter that Latin-1 has no place for is given, in turn: those
# Latin-1 leaves to control characters, which no label holds otherwise
SPARE_CODES = (*range(0x80, 0xA0), *range(0x01, 0x20), 0x7F)


class CodePage:
    """Each letter a build's labels hold, by the byte a label holds it as: Latin-1's own
    code, else one of the spare codes, given in the order letters are first met. The
    fonts then draw each code as its letter."""

    def __init__(self):
        self.extra: dict[str, int] = {}

    def encode(self, text: str) -> bytes:
        out = bytearray()
        for char in text:
            code = ord(char)
            if 0x20 <= code < 0x7F or 0xA0 <= code < bmbm.GLYPH_CODES:
                out.append(code)
                continue
            if char not in self.extra:
                if len(self.extra) == len(SPARE_CODES):
                    from ...problems import Problem, say
                    raise Problem(say("build.too_many_letters", count=len(SPARE_CODES),
                                      name=text))
                self.extra[char] = SPARE_CODES[len(self.extra)]
            out.append(self.extra[char])
        return bytes(out) + b"\0"

    def char(self, code: int) -> str | None:
        """The letter a code is drawn as."""
        for char, spare in self.extra.items():
            if spare == code:
                return char
        return chr(code) if 0x20 <= code < 0x7F or 0xA0 <= code < bmbm.GLYPH_CODES else None


def _cannot_show(char: str):
    """A letter the fonts cannot draw, said for the person; which name has it is not
    known here, so the letter is the name."""
    from ...problems import Problem, say
    return Problem(say("build.cannot_show", name=char, characters=f"'{char}'"))


def _cannot_show_in(text: str):
    from ...problems import Problem, say
    bad = [c for c in dict.fromkeys(text) if c != " " and (not c.isprintable() or ord(c) > 0xFF)]
    return Problem(say("build.cannot_show", name=text,
                       characters=", ".join(f"'{c}'" for c in bad) or "?"))


def _columns(face: bdf.Bitmap, char: str, bold: bool) -> bytes | None:
    """A character as the remote draws it, in bold (afterglow.bold) or as it is; None when the
    face lacks it, ValueError when it draws it outside the remote's rows."""
    glyph = face.glyph(char)
    if glyph is None:
        return None
    columns = drawing.glyph_columns(glyph)
    if not bold:
        return columns

    def regular(other: str) -> bytes | None:
        try:
            return _columns(face, other, False)
        except (ValueError, IndexError):
            return None
    return emboldened(char, columns, regular)


def _font(face: bdf.Bitmap, bold: bool, page: CodePage | None = None) -> list[bytes | None]:
    """A glyph for each byte a label can hold: its Latin-1 character, or the letter the
    build's code page gave it."""
    page = page or CodePage()
    glyphs: list[bytes | None] = []
    for code in range(bmbm.GLYPH_CODES):
        char = page.char(code)
        try:
            columns = _columns(face, char, bold) if char is not None else None
        except (ValueError, IndexError):
            columns = None
        if columns is None and char in page.extra:
            raise _cannot_show(char)
        glyphs.append(None if columns is None else bytes((len(columns),)) + columns)
    return glyphs


def label(text: str, page: CodePage | None = None) -> bytes:
    """A label's bytes: Latin-1, and each letter beyond it by the code `page` gives it.
    A tab or a line break, which Logitech's database has in a few command names
    ("Shift+Tab\t"), is a space."""
    if any(char in "\t\n\r\v\f" for char in text):
        text = " ".join(text.translate({ord(c): " " for c in "\t\n\r\v\f"}).split())
    if page is None:
        try:
            return text.encode("latin-1") + b"\0"
        except UnicodeEncodeError:
            raise _cannot_show_in(text) from None
    for char in text:
        if char != " " and not char.isprintable():
            raise _cannot_show_in(text)
    return page.encode(text)


# A soft hyphen in a translation marks where a long word may break: drawn as "-" only
# when the word breaks there, and not at all otherwise.
SOFT_HYPHEN = "\u00ad"


def _width(face: bdf.Bitmap, text: str, bold: bool) -> int:
    drawn = [_columns(face, char, bold) for char in text if char != SOFT_HYPHEN]
    widths = [len(columns) for columns in drawn if columns is not None]
    return sum(widths) + len(widths) - 1 if widths else 0


def _break_word(word: str, fits, cut: bool = False) -> tuple[str, str] | None:
    """The word as the part that still `fits` and the rest: after its last hyphen (or
    soft hyphen, drawn as one) that leaves the part fitting, as Logitech's German One
    breaks "Home Entertainment-/Anlage". With none: with `cut`, where it stops fitting
    (at least one letter); without, None."""
    best = None
    for at, char in enumerate(word[:-1]):
        if char == "-" and fits(word[:at + 1]):
            best = (word[:at + 1], word[at + 1:])
        elif char == SOFT_HYPHEN and fits(word[:at] + "-"):
            best = (word[:at] + "-", word[at + 1:])
    if best is not None or not cut:
        return best
    at = 1
    while at < len(word) - 1 and fits(word[:at + 1]):
        at += 1
    return word[:at], word[at:]


def wrapped(face: bdf.Bitmap, words: list[str], bold: bool, width: int = drawing.WIDTH,
            cut: bool = True) -> list[str]:
    """Lines as Logitech's questions break: a word at a time while it fits, each line
    after the first starting with a space. A word that does not fit fills the line up to
    its last hyphen that does, and goes on at the start of the next. A word wider than a
    line breaks at a hyphen, else - with `cut` - where it stops fitting; without, it runs
    past the line's end."""
    def fits(text: str) -> bool:
        return _width(face, text, bold) <= width
    lines: list[str] = []
    queue = [(word, True) for word in words]       # (word, whether a space precedes it)
    while queue:
        word, spaced = queue.pop(0)
        glue = " " if spaced else ""
        if lines:
            if fits(f"{lines[-1]}{glue}{word}"):
                lines[-1] += glue + word
                continue
            part = _break_word(word, lambda head: fits(f"{lines[-1]}{glue}{head}"))
            if part is not None:
                lines[-1] += glue + part[0]
                queue.insert(0, (part[1], False))
                continue
        # a new line; the rest of a broken word starts it with no space, so the lines
        # still run on into the words they were
        start = " " if lines and spaced else ""
        part = None if fits(start + word) else _break_word(
            word, lambda head: fits(start + head), cut)
        if part is not None:
            lines.append(start + part[0])
            queue.insert(0, (part[1], False))
        else:
            lines.append(start + word)
    return [line.replace(SOFT_HYPHEN, "") for line in lines]


def wrapped_lines(face: bdf.Bitmap, segments: list[list[str]], bold: bool,
                  width: int = drawing.WIDTH, cut: bool = True) -> list[str]:
    """Each segment - a line of a message, as its words - wrapped as Logitech's questions
    break (`wrapped`), one after another: a message's own line breaks are kept."""
    out: list[str] = []
    for words in segments:
        out += wrapped(face, words, bold, width, cut) if words else [""]
    return out


def _picture(face: bdf.Bitmap, lines: list[tuple[int, int, str, bool]]) -> bytes:
    """A picture of text: each (page, column, text, bold) drawn as the remote would."""
    pages = [[0] * drawing.WIDTH for _ in range(6)]
    for page, x, text, bold in lines:
        for char in text:
            columns = _columns(face, char, bold)
            if columns is None:
                continue
            for column in columns:
                if x < drawing.WIDTH:
                    pages[page][x] |= column
                x += 1
            x += 1
    return drawing.encode_bitmap(pages)


def platform(built: datetime, devices: list[dict] = (), library=None,
             scaffold: Path | None = None, activities: list[dict] = (),
             skipped: list[str] | None = None, keypad: keys.Keypad = keys.H688,
             backlight: int = SETTINGS[1], backlight_keys: int = SETTINGS[3],
             welcome: bool = False, words: catalogue.Words = catalogue.ENGLISH,
             off_order: list | None = None, off_all: list | None = None) -> bytes:
    """The configuration built at `built` for the project's `devices` and `activities`;
    with neither, the platform layer alone. `keypad` is the remote's: the 688's, the
    676's or the 670's. `backlight` is how many seconds the light stays on, and
    `backlight_keys` which keys turn it on - `ALL_KEYS` or `FLOW_KEYS`, as Logitech's
    software set them (docs/harmony_688/program.md, Settings). With `welcome`, the remote
    shows Logitech's help as an activity starts and the remote turns off, until it is
    hidden (docs/harmony_688/platform.md, The welcome). What an activity asks for
    that the remote cannot do is added to `skipped`. `words` are the words it draws, in
    the project's language (catalogue.py). `off_order` is the project's
    `power_off_order`: the order Off, and an activity starting, switch devices off;
    `off_all` its `power_off_all`, the devices Off switches off (every one with power
    without it)."""
    if not 1 <= backlight <= 0xFF:
        raise ValueError(f"the backlight stays on 1 to 255 seconds, not {backlight}")
    if backlight_keys not in (ALL_KEYS, FLOW_KEYS):
        raise ValueError(f"no backlight key setting {backlight_keys}")
    settings = (SETTINGS[0], backlight, SETTINGS[2], backlight_keys)
    drawn = look(scaffold)
    face = drawn.face

    def ask(key: str, **values) -> list[list[str]]:
        """A question's words, wrapped: a translation too long for four lines is the
        English, and the log says so."""
        asked = words.tokens(key, **values)
        if len(wrapped_lines(face, asked, bold=True, cut=False)) <= 4 \
                or words.is_english(key):
            return asked
        _too_long(words, key)
        return catalogue.ENGLISH.tokens(key, **values)
    def line(key: str, bold: bool = True) -> str:
        """A one-line label's words: a translation wider than the screen - or than the
        English, which may run a column past it - is the English, and the log says so."""
        said = words(key)
        room = max(drawing.WIDTH, _width(face, catalogue.ENGLISH(key), bold))
        if words.is_english(key) or _width(face, said, bold) <= room:
            return said
        _too_long(words, key)
        return catalogue.ENGLISH(key)
    plan = [_device_plan(device, library, keypad) for device in devices]
    if skipped is not None:
        skipped += [tr("{device}: its input {input} is reached in steps, which a Harmony 688 "
                       "input cannot send; it is left out", device=repr(device.get("label")),
                       input=repr(name))
                    for device, entry in zip(devices, plan) for name in entry["stepped"]]
    planned = activity_plans.plan({"devices": list(devices), "activities": list(activities)},
                                  plan, keypad)
    acts = planned["activities"]
    check_counts(_counts(devices, plan, acts, keypad, welcome))
    # Off and an activity switch devices off in the project's chosen order; Help still
    # asks after them in the project's own
    ids = [device.get("id") for device in devices]

    def in_off_order(numbers: list[int]) -> list[int]:
        return project_devices.in_off_order({"power_off_order": off_order}, numbers,
                                            key=lambda n: ids[n])
    if skipped is not None:
        skipped += planned["skipped"]
    year = built.year - 2000
    clock = (built.second, built.minute, built.hour, built.day - 1, built.month - 1, year)
    clock_names = [*CLOCK, f"Year_{year + 2}"]

    # every screen and routine numbered before anything refers to one
    # Help and Off reach the devices with power commands, in the project's order
    powered = [n for n, device in enumerate(plan) if device["powered"]]
    following = dict(zip(powered, powered[1:]))
    screens: list[str] = []
    # an activity whose favorites Media lists: its favorites' numbers on the list, and
    # the number entry - its own, in order - of those that are channels
    listing: dict[int, list[int]] = {}
    for n in powered:
        screens += [f"now off {n}", f"is off {n}", f"fixed {n}"]
    screens += [f"asked {n}" for n in powered]
    for n, device in enumerate(plan):
        screens += [f"key map {n}", f"page {n}", *(f"{mode} {n}" for mode in device["modes"])]
    if plan:
        screens.append("devices")
    screens += ["off", "more"]
    # an activity's Help asks whether each device it needs is on, then set to its input
    checks = {a: [("on", n, None) for n in act["on"]]
              + [("input", n, value) for n, value in act["inputs"]]
              for a, act in enumerate(acts)}
    for a, act in enumerate(acts):
        screens += [f"activity key map {a}", f"activity {a}",
                    *(f"activity {kind} {a}" for kind in act["layouts"])]
        for c, _check in enumerate(checks[a]):
            screens += [f"now {a} {c}", f"is {a} {c}", f"fixed {a} {c}"]
        screens += [f"asked {a} {c}" for c in range(len(checks[a]))]
        screens.append(f"activity devices {a}")
        if keypad.media is not None and len(act["page"]) > act["favorites"]:
            screens.append(f"favorites {a}")
            listing[a] = list(range(len(act["page"]) - act["favorites"]))
    screens.append("activities")
    tours = (["off"] if welcome else []) + ([str(a) for a in range(len(acts))] if welcome else [])
    for t in tours:
        screens += [f"tour {t} 0", f"tour {t} 1", f"hide {t}", f"hidden {t}"]
    screen = {name: number for number, name in enumerate(screens)}

    routines = ["show off"]
    for n in powered:
        routines += [f"no, now {n}", f"no, is {n}"]
    for n, device in enumerate(plan):
        routines += [f"send {n} {command}" for command in device["commands"]]
        if n in powered:
            routines += [f"power on {n}"]
    # a command sent in a sequence waits the device's gap between keys, not a key's
    in_sequence = {(n, plan[n]["off"]) for n in powered}
    in_sequence |= {(n, command) for n, device in enumerate(plan)
                    for _name, command in device["inputs"]}
    macros = {}
    for a, act in enumerate(acts):
        named = [*act["keys"].items(), *((f"page {i}", steps) for i, (_l, steps)
                                         in enumerate(act["page"]))]
        for kind, layout in act["layouts"].items():
            named += [(f"{kind} {name}", steps) for name, steps in layout["keys"].items()]
            named += [(f"{kind} page {i}", steps) for i, (_l, steps) in enumerate(layout["page"])]
        for name, steps in named:
            if steps and (len(steps) > 1 or steps[0][0] != "send"):
                macros[f"macro {a} {name}"] = steps
        for steps in [act["enter"], *macros.values()]:
            in_sequence |= {(step[1], step[2]) for step in steps if step[0] == "send"}
    routines += [f"sequence {n} {command}" for n, device in enumerate(plan)
                 for command in device["commands"] if (n, command) in in_sequence]
    routines += ["off enter", "boot"]
    for a, act in enumerate(acts):
        routines += [f"show activity {a}", f"start {a}", *(m for m in macros
                                                           if m.startswith(f"macro {a} "))]
        for c, _check in enumerate(checks[a]):
            routines += [f"no, now {a} {c}", f"no, is {a} {c}"]
    entry_of: dict[int, int] = {}
    for a, favorites in listing.items():
        numbers = acts[a].get("channels") or []
        routines += [f"show favorites {a}", *(f"pick {a} {i}" for i in favorites)]
        if any(numbers):
            entry_of[a] = len(entry_of)
            routines += [f"entered {a} {i}" for i in favorites
                         if i < len(numbers) and numbers[i]]
            routines += [f"digit {a} {d}" for d in range(10)
                         if f"Number{d}" in acts[a]["keys"]]
        routines += [f"back {a} {key}" for key in BACK_KEYS if key in acts[a]["keys"]]
    # a command sent on leaving is the exit event's own call to its send routine, as
    # Logitech's 620 and 659 have it; with a number entry to stop as well, both go in one
    # routine of its own
    routines += [f"leave {a}" for a, act in enumerate(acts)
                 if act.get("leave") and a in entry_of]
    routines += [f"quietly off {n}" for n in powered]
    routines += [f"quietly on {n}" for n in powered]
    inputs_set = sorted({(n, value) for act in acts for n, value in act["inputs"]})
    routines += [f"quietly input {n} {value}" for n, value in inputs_set]
    routines += [f"set off {n}" for n in powered]
    routines += [f"set on {n}" for n in powered]
    routines += [f"set input {n} {value}" for n, value in inputs_set]
    if welcome:
        routines += [f"if tour {value}" for value in range(3)]
        routines += [f"hide tour {t}" for t in tours] + ["tour off"]
    routine = {name: number for number, name in enumerate(routines)}

    # the clock: each of minutes to months rolling over to 0 adds one to the next
    variables = [("Clock::" + name, value, int(name.rsplit("_", 1)[1]),
                  _handler(0xFFFE, 0, sub(0xF2, n + 1)) if 1 <= n <= 4 else b"")
                 for n, (name, value) in enumerate(zip(clock_names, clock))]
    power_variable, input_variable = {}, {}
    for n, device in enumerate(plan):
        if n in powered:
            power_variable[n] = len(variables)
            handlers = _handler(1, 0, op(CALL, routine[f"power on {n}"])) \
                + _handler(0, 1, op(CALL, routine[f"sequence {n} {device['off']}"]))
            variables.append((f"{device['name']}::Power_2", 1, 2, handlers))
        if device["inputs"]:
            # sent only when the input changes, as from 2016
            input_variable[n] = len(variables)
            handlers = b"".join(_handler(OTHER, k, op(CALL, routine[f"sequence {n} {command}"]))
                                for k, (_name, command) in enumerate(device["inputs"]))
            variables.append((f"{device['name']}::Input_{len(device['inputs'])}", 0,
                              len(device["inputs"]), handlers))

    # a listed activity's channel picked, and the one the list sets it to - as the 659's
    # Watch TV::Channel and SurfFavoriteChannels; the number of favorites until one is
    # Two bytes of the 64 the variables have (limits.py) each: an activity they do not
    # fit lists its favorites all the same, each sending itself, and the list does not
    # keep the one picked
    channel_variable, surf_variable = {}, {}
    room = limits.VARIABLE_BYTES - len(variables) - (1 if welcome else 0)
    for a, favorites in listing.items():
        if room < 2:
            if skipped is not None:
                skipped.append(tr("activity {name}: no room left in the remote's memory for "
                                  "its favorites list to remember the one picked",
                                  name=repr(acts[a]["name"])))
            continue
        room -= 2
        count = len(favorites)
        channel_variable[a] = len(variables)
        variables.append((f"{acts[a]['name']}::Channel_{count}", count, count,
                          b"".join(_handler(0xFFFE, i, op(CALL, routine[f"pick {a} {i}"]))
                                   for i in favorites)))
        surf_variable[a] = len(variables)
        variables.append((f"{acts[a]['name']}::SurfFavoriteChannels_Channel_{count}", count,
                          count, b"".join(_handler(0xFFFE, i, op(0x80 + channel_variable[a], i))
                                          for i in favorites)))

    if welcome:
        # 0 until an activity has started, then 1; 2 once hidden; the name Logitech gave it
        tour_variable = len(variables)
        variables.append(("TrainingWheel::TrainingWheelVisibility_3", 0, 3, b""))

    asm = Assembly()
    entries = {bmbm.END_MARKER: "end", bmbm.NAME_TREE: "names", bmbm.JOURNAL: "journal",
               bmbm.TIMESTAMP: "timestamp", bmbm.SCREENS: "screens", bmbm.FONTS: "fonts",
               bmbm.IR: "ir banks", bmbm.VARIABLES: "variables", bmbm.SWITCHES: "switches",
               bmbm.ROUTINES: "routines", bmbm.DIGITS: "digit tables", bmbm.MODES: "modes",
               bmbm.BOOT: "boot", bmbm.INDEXED: "indexed"}
    asm.place("header", bmbm.MAGIC + bytes(bmbm.STRINGS_AT - 4),
            {5 + 4 * entry: target for entry, target in entries.items()})
    asm.place("marker", bmbm.STRINGS)

    # the labels, all of them first, each once
    labels: dict[str, str] = {}
    codes = CodePage()

    def text(value: str) -> str:
        if value not in labels:
            labels[value] = f"label {len(labels)}"
            asm.place(labels[value], label(value, codes))
        return labels[value]

    bodies: dict[str, tuple] = {}         # screen -> (header, items, keys, pictures)
    help_key = [(keypad.help, op(CALL, routine["show off"]))]
    for n in powered:
        device = plan[n]
        after = op(SHOW, screen[f"asked {following[n]}"]) if n in following \
            else op(CALL, routine["show off"])
        named = {"device": device["name"]}
        questions = {
            f"now off {n}": (ask("help.now-off", **named),
                             op(SHOW, screen[f"fixed {n}"]), op(CALL, routine[f"no, now {n}"])),
            f"is off {n}": (ask("help.is-off", **named),
                            op(SHOW, screen[f"fixed {n}"]), op(CALL, routine[f"no, is {n}"])),
            f"fixed {n}": (ask("help.fixed"), op(CALL, routine["show off"]),
                           after),
        }
        for name, (asked, yes, no) in questions.items():
            bodies[name] = _question(face, asked, yes, no, help_key, text, words)
    for n in powered:
        yes = op(SHOW, screen[f"asked {following[n]}"]) if n in following \
            else op(CALL, routine["show off"])
        bodies[f"asked {n}"] = _question(face, ask("help.is-off",
                                                             device=plan[n]["name"]), yes,
                                         op(CALL, routine[f"no, is {n}"]), help_key, text,
                                         words)
    for n, device in enumerate(plan):
        page = screen[f"page {n}"]
        bound = dict(device["keys"])
        pictures = []
        for key_name in keys.PICTURES:
            if key_name in bound:
                button = keypad.button(key_name)
                pictures.append(_key_map(face, words, button,
                                         words("keymap.ir", command=bound[key_name])))
        bodies[f"key map {n}"] = (
            bytes((len(pictures), 0, PICTURE, 6, PICTURE_FLAGS, 0, 0, 0, 0)),
            [(op(SHOW, page), None) for _p in pictures], [], pictures)
        page_keys = [(code, op(CALL, routine[f"send {n} {bound[key_name]}"]))
                     for code, _b, key_name in keypad.device_keys if key_name in bound]
        page_keys.append((keypad.map, op(SHOW, screen[f"key map {n}"])))
        mode_keys = {"sound": keypad.sound, "picture": keypad.picture}
        # Sound and Picture switch to the mode pages and back, as Logitech's did; a mode
        # page keeps the page's keys, and its key map is the page's
        for mode, mode_items in device["modes"].items():
            here = [(code, op(SHOW, page if other == mode else screen[f"{other} {n}"]))
                    for other, code in mode_keys.items()
                    if other == mode or other in device["modes"]]
            items = [(op(0), text(device["name"])), (op(0), text(line(f"page.{mode}-mode")))]
            items += [(op(CALL, routine[f"send {n} {command}"]), text(name))
                      for command, name in mode_items]
            bodies[f"{mode} {n}"] = (
                bytes((len(items), 0, PAGE, 6, LIST_FLAGS, 0x01, 0, 1, 1)),
                items, page_keys + here, [])
        items = [(op(0), text(device["name"]))]
        items += [(op(CALL, routine[f"send {n} {command}"]), text(name))
                  for command, name in device["page"]]
        bodies[f"page {n}"] = (bytes((len(items), 0, PAGE, 6, LIST_FLAGS, 0x01, 0, 1, 0)),
                               items, page_keys + [(mode_keys[mode], op(SHOW, screen[f"{mode} {n}"]))
                                                   for mode in device["modes"]], [])
    if plan:
        bodies["devices"] = (bytes((len(plan), 0, LIST, 6, LIST_FLAGS, 0x01, 0, 0, 0)),
                             [(op(SHOW, screen[f"page {n}"]), text(device["name"]))
                              for n, device in enumerate(plan)],
                             [(keypad.devices, op(CALL, routine["show off"]))], [])
    off_pages = _off_pictures(face, drawn.logo, words)
    picture_head = bytes((1, 0, PICTURE, 6, PICTURE_FLAGS, 0, 0, 0, 0))
    bodies["off"] = (picture_head, [(op(0), None)],
                     [(key, op(SHOW, screen["more"])) for key in [*navigation(keypad), keypad.more]],
                     off_pages[:1])
    bodies["more"] = (picture_head, [(op(0), None)], [(keypad.more, op(SHOW, screen["off"]))],
                      off_pages[1:])
    for a, act in enumerate(acts):
        show = op(CALL, routine[f"show activity {a}"])

        def press(name, steps):
            if f"macro {a} {name}" in routine:
                return op(CALL, routine[f"macro {a} {name}"])
            _kind, n, command = steps[0]
            return op(CALL, routine[f"send {n} {command}"])

        pictures = []
        for key_name in keys.ACTIVITY_PICTURES:
            if key_name in act["keys"]:
                steps = act["keys"][key_name]
                button = keypad.button(key_name)
                action = words("keymap.ir", command=steps[0][2]) \
                    if len(steps) == 1 and steps[0][0] == "send" else words("keymap.sequence")
                pictures.append(_key_map(face, words, button, action))
        bodies[f"activity key map {a}"] = (
            bytes((len(pictures), 0, PICTURE, 6, PICTURE_FLAGS, 0, 0, 0, 0)),
            [(op(SHOW, screen[f"activity {a}"]), None) for _p in pictures], [], pictures)
        page_keys = [(code, press(key_name, act["keys"][key_name]))
                     for code, _b, key_name in keypad.device_keys if key_name in act["keys"]]
        page_keys.append((keypad.map, op(SHOW, screen[f"activity key map {a}"])))
        # Sound and Picture (activity_layouts): the activity's keys with those its layout
        # binds over them, under a title, then the layout's buttons; key map the page's
        mode_keys = {kind: code for kind, code in (("sound", keypad.sound),
                                                   ("picture", keypad.picture))
                     if kind in act["layouts"]}
        for kind, layout in act["layouts"].items():
            items = [(op(0), text(line(f"layout.{kind}"))),
                     (op(0), text(f"({act['name']})"))]
            items += [(press(f"{kind} page {i}", steps), text(name))
                      for i, (name, steps) in enumerate(layout["page"]) if steps]
            layout_keys = [(code, press(f"{kind} {key_name}", layout["keys"][key_name]))
                           for code, _b, key_name in keypad.device_keys
                           if key_name in layout["keys"]]
            layout_keys.append((keypad.map, op(SHOW, screen[f"activity key map {a}"])))
            here = [(code, show if other == kind
                     else op(SHOW, screen[f"activity {other} {a}"]))
                    for other, code in mode_keys.items()]
            bodies[f"activity {kind} {a}"] = (
                bytes((len(items), 0, PAGE, 6, LIST_FLAGS, 0x01, 0, 1, 1)),
                items, layout_keys + here, [])
        # its page: its screen buttons, and its favorites after them on a remote with no
        # Media key to show them on a page of their own
        on_page = act["page"][:act["favorites"]] if f"favorites {a}" in screen \
            else act["page"]
        items = [(op(0), text(act["name"]))]
        items += [(press(f"page {i}", steps), text(name))
                  for i, (name, steps) in enumerate(on_page)]
        bodies[f"activity {a}"] = (bytes((len(items), 0, PAGE, 6, LIST_FLAGS, 0x01, 0, 1, 0)),
                                   items, page_keys + [(code, op(SHOW, screen[f"activity {kind} {a}"]))
                                                       for kind, code in mode_keys.items()], [])
        # Media lists the activity's favorites as Logitech's 659 lists its favourite
        # channels (screen type 10, its Media key): a heading, then the favorites, all
        # from the left (firmware 0x01155C); each sets the list's variable to its number,
        # which sets the channel picked, which sends it and selects it (75). Shown, it
        # selects the channel picked last. Up and Down both turn its pages, Left and Right
        # do nothing, Exit, Info, Menu and Guide send and go back to the page, a digit also
        # goes to the number entry, Help held shows no key map, and Media again goes back
        if a in listing:
            numbers = act.get("channels") or []
            heading = "favorites.channels" if numbers and all(numbers) else "favorites.title"
            favorites = act["page"][act["favorites"]:]
            items = [(op(0), text(line(heading)))]
            items += [(op(0x80 + surf_variable[a], i) if a in surf_variable
                       else op(CALL, routine[f"pick {a} {i}"]), text(name))
                      for i, (name, _steps) in enumerate(favorites)]
            turning = {keypad.code("DirectionUp"): op(NAVIGATE, NEXT_PAGE),
                       keypad.code("DirectionDown"): op(NAVIGATE, NEXT_PAGE),
                       keypad.code("DirectionLeft"): op(0),
                       keypad.code("DirectionRight"): op(0)}
            for key in BACK_KEYS:
                if f"back {a} {key}" in routine:
                    turning[keypad.code(key)] = op(CALL, routine[f"back {a} {key}"])
            for d in range(10):
                if f"digit {a} {d}" in routine:
                    turning[keypad.code(f"Number{d}")] = op(CALL, routine[f"digit {a} {d}"])
            list_keys = [(code, turning.pop(code, instruction))
                         for code, instruction in page_keys if code != keypad.map]
            list_keys += [(code, instruction) for code, instruction in turning.items()
                          if code is not None]
            bodies[f"favorites {a}"] = (
                bytes((len(items), 0, FAVORITES, FAVORITE_SIZE, FAVORITE_FLAGS, 0x01, 0x01,
                       1, 0)),
                items, list_keys + [(keypad.media, show)], [],
                {"values": [NO_VALUE] + list(range(len(favorites))),
                 "show": op(CALL, routine[f"show favorites {a}"]) if a in surf_variable
                 else op(0)})
        help_key = [(keypad.help, show)]
        last = len(checks[a]) - 1
        for c, (kind, n, value) in enumerate(checks[a]):
            name = plan[n]["name"]
            if kind == "on":
                now = ask("help.now-on", device=name)
                asked = ask("help.is-on", device=name)
            else:
                state = plan[n]["inputs"][value][0]
                now = ask("help.now-input", device=name, input=state)
                asked = ask("help.is-input", device=name, input=state)
            after = op(SHOW, screen[f"asked {a} {c + 1}"]) if c < last else show
            bodies[f"now {a} {c}"] = _question(face, now, op(SHOW, screen[f"fixed {a} {c}"]),
                                               op(CALL, routine[f"no, now {a} {c}"]),
                                               help_key, text, words)
            bodies[f"is {a} {c}"] = _question(face, asked, op(SHOW, screen[f"fixed {a} {c}"]),
                                              op(CALL, routine[f"no, is {a} {c}"]),
                                              help_key, text, words)
            bodies[f"fixed {a} {c}"] = _question(face, ask("help.fixed"), show,
                                                 after, help_key, text, words)
            bodies[f"asked {a} {c}"] = _question(face, asked, after,
                                                 op(CALL, routine[f"no, is {a} {c}"]),
                                                 help_key, text, words)
        bodies[f"activity devices {a}"] = (
            bytes((len(plan), 0, LIST, 6, LIST_FLAGS, 0x01, 0, 0, 0)),
            [(op(SHOW, screen[f"page {n}"]), text(device["name"]))
             for n, device in enumerate(plan)],
            [(keypad.devices, show)], [])
    bodies["activities"] = (bytes((2 + len(acts), 0, LIST, 6, LIST_FLAGS, 0x01, 0x01, 1, 1)),
                            [(op(0), text(line("activities.title"))),
                             (op(0), text(line("activities.more", bold=False)))]
                            + [(sub(MODE, FIRST_ACTIVITY_MODE + a), text(act["name"]))
                               for a, act in enumerate(acts)],
                            [(keypad.activities, op(0x07, 0xFFFE))], [])

    if welcome:
        def page(key: str, said: catalogue.Words = words) -> bytes:
            lines: list[str] = []
            for word in said(key).split():
                if lines and _width(face, f"{lines[-1]} {word}", False) <= drawing.WIDTH:
                    lines[-1] = f"{lines[-1]} {word}"
                else:
                    lines.append(word)
            if len(lines) > 5 and not said.is_english(key):
                _too_long(said, key)
                return page(key, catalogue.ENGLISH)
            if len(lines) > 5:
                raise ValueError(f"{said(key)!r} does not fit a Harmony 688 picture")
            more = words("tour.next")
            return _picture(face, [(row, 0, line, False) for row, line in enumerate(lines)]
                            + [(5, drawing.WIDTH - _width(face, more, False), more, False)])

        tour_head = (2, 0, PICTURE, 9, TOUR_FLAGS, 0, 0, 0, 0)
        off_help = page("tour.off-help")
        set_up = page("tour.set-up-help")
        hidden = page("tour.hidden")
        for t in tours:
            if t == "off":
                back, own_keys, show_on = op(CALL, routine["show off"]), [], op(0)
                first = page("tour.welcome")
                second = off_help
            else:
                a = int(t)
                back = op(CALL, routine[f"show activity {a}"])
                own_keys = bodies[f"activity {a}"][2]
                show_on = op(0x80 + tour_variable, 1)
                first = page("tour.set-up")
                second = set_up
            bodies[f"tour {t} 0"] = (bytes(tour_head), [(op(0), None), (op(0), None)],
                                     own_keys, [first, second],
                                     {"show": show_on, "items": [[], [(keypad.more, back)]]})
            bodies[f"tour {t} 1"] = (bytes((1, *tour_head[1:])), [(op(0), None)], own_keys,
                                     [second],
                                     {"items": [[(keypad.more, op(SHOW, screen[f"hide {t}"]))]]})
            bodies[f"hide {t}"] = _question(face, ask("tour.hide"),
                                            op(CALL, routine[f"hide tour {t}"]), back,
                                            own_keys, text, words)
            bodies[f"hidden {t}"] = (bytes((1, *tour_head[1:])), [(op(0), None)], own_keys,
                                     [hidden], {"items": [[(keypad.more, back)]]})

    # the screens, each after its key table and what its items point at
    for number, name in enumerate(screens):
        head, items, screen_keys, pictures, *extra = bodies[name]
        extra = extra[0] if extra else {}
        asm.place(f"keys {number}", events(screen_keys))
        pointers = {9: f"keys {number}"}
        asm.place(f"unused label {number}", b"\0")        # an empty label no item points at
        shown = extra.get("show", op(0))
        if extra.get("items"):
            # each picture with a key table of its own (flag bit 5): Next on the last
            for i, (picture, own) in enumerate(zip(pictures, extra["items"])):
                asm.place(f"bitmap {number} {i}", picture)
                asm.place(f"item keys {number} {i}", events(own))
            body = b"".join(instruction + bytes(6) for instruction, _label in items)
            pointers.update({SCREEN_ITEMS + 9 * i + 3: f"bitmap {number} {i}"
                             for i in range(len(items))})
            pointers.update({SCREEN_ITEMS + 9 * i + 6: f"item keys {number} {i}"
                             for i in range(len(items))})
            asm.place(f"screen {number}", head + bytes(3) + shown + bytes(3) + body, pointers)
            continue
        if pictures:
            for i, picture in enumerate(pictures):
                asm.place(f"bitmap {number} {i}", picture)
            body = b"".join(instruction + bytes(3) for instruction, _label in items)
            pointers.update({SCREEN_ITEMS + 6 * i + 3: f"bitmap {number} {i}"
                             for i in range(len(items))})
        elif extra.get("values"):
            # each item a label and a two-byte value (flag bit 4)
            body = b"".join(instruction + bytes(3) + value.to_bytes(2, "little")
                            for (instruction, _label), value in zip(items, extra["values"]))
            pointers.update({SCREEN_ITEMS + FAVORITE_SIZE * i + 3: item_label
                             for i, (_instruction, item_label) in enumerate(items)})
        else:
            body = b"".join(instruction + bytes(3) for instruction, _label in items)
            pointers.update({SCREEN_ITEMS + 6 * i + 3: item_label
                             for i, (_instruction, item_label) in enumerate(items)})
        asm.place(f"screen {number}", head + bytes(3) + shown + bytes(3) + body, pointers)
    names = [f"screen {n}" for n in range(len(screens))]
    # a u24 Logitech wrote as 1 in every configuration, then the count
    asm.table("screens", (1).to_bytes(3, "little") + len(names).to_bytes(3, "little"), names)

    # the fonts: 0 the bold the screens' titles use, 1 the regular
    for number, bold in ((0, True), (1, False)):
        glyphs = _font(face, bold, codes)
        for code, glyph in enumerate(glyphs):
            if glyph is not None:
                asm.place(f"glyph {number} {code}", glyph)
        # a code the font does not draw keeps a zero pointer
        asm.place(f"font {number}", b"\xfd\x08" + bytes(3 * bmbm.GLYPH_CODES),
                {2 + 3 * code: f"glyph {number} {code}"
                 for code, glyph in enumerate(glyphs) if glyph is not None})
    fonts = ["font 0", "font 1"]
    asm.table("fonts", bytes((len(fonts),)), fonts)

    for number, (_name, value, size, handlers) in enumerate(variables):
        count = sum(1 for _ in _each_handler(handlers))
        asm.place(f"variable {number}", value.to_bytes(2, "little") + size.to_bytes(2, "little")
                + count.to_bytes(3, "little") + handlers)
    count = len(variables).to_bytes(2, "little")
    asm.table("variables", count + count + bytes(2) + (0x40).to_bytes(2, "little"),
            [f"variable {n}" for n in range(len(variables))])
    asm.place("switches", b"\0")

    # the modes: 0 the keys every mode has, then 1 and 2 empty, then Off
    global_keys = [(key, op(NAVIGATE, value)) for key, value in navigation(keypad).items()]
    global_keys += [(keypad.off, sub(MODE, OFF_MODE)), (keypad.more, op(NAVIGATE, 0xFFA1)),
                    (keypad.light, sub(BACKLIGHT, 0x80)),
                    (keypad.light + HELD, sub(BACKLIGHT, 30)),
                    (keypad.activities, op(SHOW, screen["activities"]))]
    off_mode = [(ENTER, op(CALL, routine["off enter"])),
                (RESELECT, op(CALL, routine["show off"]))]
    if powered:
        off_mode.append((keypad.help, op(SHOW, screen[f"asked {powered[0]}"])))
    if plan:
        off_mode.append((keypad.devices, op(SHOW, screen["devices"])))
    for code, types in keypad.activity_keys:
        starts = next((a for a, act in enumerate(acts) if act["type"] in types), None)
        if starts is not None:
            global_keys.insert(-1, (code, sub(MODE, FIRST_ACTIVITY_MODE + starts)))
    modes = [events(global_keys), events([]), events([]), events(off_mode)]
    for a, act in enumerate(acts):
        stop = op(SET_SETTING, 0xC100 | entry_of[a]) if a in entry_of else op(0)
        if f"leave {a}" in routine:
            stop = op(CALL, routine[f"leave {a}"])
        elif act.get("leave"):
            stop = op(CALL, routine["send {} {}".format(*act["leave"][1:])])
        mode = [(ENTER, op(CALL, routine[f"start {a}"])),
                (RESELECT, op(CALL, routine[f"show activity {a}"])), (EXIT, stop)]
        if checks[a]:
            mode.append((keypad.help_let_go, op(SHOW, screen[f"asked {a} 0"])))
        if plan:
            mode.append((keypad.devices, op(SHOW, screen[f"activity devices {a}"])))
        if f"favorites {a}" in screen:
            mode.append((keypad.media, op(SHOW, screen[f"favorites {a}"])))
        modes.append(events(mode))
    for number, mode in enumerate(modes):
        asm.place(f"mode {number}", mode)
    asm.table("modes", bytes((len(modes),)), [f"mode {n}" for n in range(len(modes))])

    asm.place("names", _names([name for name, *_rest in variables]))
    asm.place("boot", op(CALL, routine["boot"]))
    asm.place("journal", JOURNAL)
    asm.place("timestamp", b"\xde\xad" + bytes(clock) + b"\xbe\xef" + bytes(3))
    # the number entries (entry 16), as the 659's: no most digits, no wait, no instruction
    # of its own, then each channel's digits in BCD and what it runs
    for a, t in entry_of.items():
        numbers = acts[a]["channels"]
        pairs = [(int(numbers[i], 16), op(CALL, routine[f"entered {a} {i}"]))
                 for i in listing[a] if i < len(numbers) and numbers[i]
                 and len(numbers[i]) <= CHANNEL_DIGITS]
        asm.place(f"number entry {t}", bytes(6) + len(pairs).to_bytes(3, "little")
                  + b"".join(number.to_bytes(3, "little") + run for number, run in pairs))
    asm.table("indexed", bytes((len(entry_of),)),
              [f"number entry {t}" for t in range(len(entry_of))])

    code: dict[str, list[bytes]] = {
        "show off": [op(SHOW, screen["off"])],
        "off enter": [op(CALL, routine["show off"])]
        + [op(CALL, routine[f"set off {n}"]) for n in in_off_order(
            powered if off_all is None else [n for n in powered if ids[n] in off_all])],
        "boot": [*(op(SET_SETTING, (0xF0 | s) << 8 | v) for s, v in enumerate(settings)),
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
            code[f"send {n} {command}"] = [op(IR_PRESS, n << 8 | i)] + (
                [op(IR_END, n << 8 | device["key gap"])] if device["key gap"] else [])
        if n not in powered:
            continue
        off = op(CALL, routine[f"send {n} {device['off']}"])
        quiet = op(CALL, routine[f"quietly off {n}"])
        code[f"no, now {n}"] = [off, quiet, op(SHOW, screen[f"is off {n}"])]
        code[f"no, is {n}"] = [off, quiet, op(SHOW, screen[f"now off {n}"])]
        code[f"power on {n}"] = [op(CALL, routine[f"send {n} {device['on']}"]),
                                 *_waits(n, device["power delay"])]
        variable = 0x80 + power_variable[n]
        code[f"quietly off {n}"] = [op(QUIET, 0xFFFF), op(variable, 1)]
        code[f"quietly on {n}"] = [op(QUIET, 0xFFFF), op(variable, 0)]
        code[f"set off {n}"] = [op(variable, 1)]
        code[f"set on {n}"] = [op(variable, 0)]
    for n, value in inputs_set:
        variable = 0x80 + input_variable[n]
        code[f"quietly input {n} {value}"] = [op(QUIET, 0xFFFF), op(variable, value)]
        code[f"set input {n} {value}"] = [op(variable, value)]
    for n, device in enumerate(plan):
        for i, command in enumerate(device["commands"]):
            if (n, command) in in_sequence:
                code[f"sequence {n} {command}"] = [op(IR_PRESS, n << 8 | i),
                                                   op(IR_END, n << 8 | device["interkey"])]

    def press_of(a, name, steps) -> bytes:
        """What pressing a key or button of activity `a` runs, as its page has it."""
        if f"macro {a} {name}" in routine:
            return op(CALL, routine[f"macro {a} {name}"])
        _kind, n, command = steps[0]
        return op(CALL, routine[f"send {n} {command}"])

    def steps_code(steps) -> list[bytes]:
        out = []
        for step in steps:
            if step[0] == "send":
                out.append(op(CALL, routine[f"sequence {step[1]} {step[2]}"]))
            elif step[0] == "wait":
                out += _waits(step[1], max(1, round(step[2] / 100)))
            else:
                out.append(op(0x80 + input_variable[step[1]], step[2]))
        return out

    for a, act in enumerate(acts):
        code[f"show activity {a}"] = [op(SHOW, screen[f"activity {a}"])]
        # its page first, then each device it needs on, its inputs, the rest off
        code[f"start {a}"] = (
            ([op(CALL, routine["if tour 2"]), op(CALL, routine[f"show activity {a}"]),
              op(CALL, routine["if tour 1"]), op(SHOW, screen[f"tour {a} 1"]),
              op(CALL, routine["if tour 0"]), op(SHOW, screen[f"tour {a} 0"])]
             if welcome else [op(CALL, routine[f"show activity {a}"])])
            + [op(CALL, routine[f"set on {n}"]) for n in act["on"]]
            + [op(CALL, routine[f"set input {n} {value}"]) for n, value in act["inputs"]]
            + [op(CALL, routine[f"set off {n}"]) for n in in_off_order(act["off"])]
            + steps_code(act["enter"]))
        for name, steps in macros.items():
            if name.startswith(f"macro {a} "):
                code[name] = steps_code(steps)
        if a in listing:
            first = act["favorites"]
            code[f"show favorites {a}"] = [sub(0xEF, channel_variable[a]), sub(0xF7, 0x75)] \
                if a in channel_variable else [op(0)]
            for i in listing[a]:
                code[f"pick {a} {i}"] = [press_of(a, f"page {first + i}",
                                                  act["page"][first + i][1]), op(0x75, i)]
                if f"entered {a} {i}" in routine:
                    code[f"entered {a} {i}"] = ([op(QUIET, 0xFFFF),
                                                 op(0x80 + channel_variable[a], i)]
                                                if a in channel_variable else []) \
                        + [op(0x75, i)]
            for d in range(10):
                if f"digit {a} {d}" in routine:
                    code[f"digit {a} {d}"] = [
                        press_of(a, f"Number{d}", act["keys"][f"Number{d}"]),
                        op(0x74, entry_of[a] << 8 | d)]
            for key in BACK_KEYS:
                if f"back {a} {key}" in routine:
                    code[f"back {a} {key}"] = [press_of(a, key, act["keys"][key]),
                                               op(CALL, routine[f"show activity {a}"])]
        if a in entry_of:
            code[f"start {a}"].append(op(SET_SETTING, 0xC000 | entry_of[a]))
        if f"leave {a}" in routine:
            code[f"leave {a}"] = [op(SET_SETTING, 0xC100 | entry_of[a]),
                                  op(CALL, routine["send {} {}".format(*act["leave"][1:])])]
        for c, (kind, n, value) in enumerate(checks[a]):
            if kind == "on":
                fix = [op(CALL, routine[f"power on {n}"]),
                       op(CALL, routine[f"quietly on {n}"])]
            else:
                fix = [op(CALL, routine[f"sequence {n} {plan[n]['inputs'][value][1]}"]),
                       op(CALL, routine[f"quietly input {n} {value}"])]
            code[f"no, now {a} {c}"] = fix + [op(SHOW, screen[f"is {a} {c}"])]
            code[f"no, is {a} {c}"] = fix + [op(SHOW, screen[f"now {a} {c}"])]
    if welcome:
        # B := v, then skip the caller's next instruction unless the variable is v
        for value in range(3):
            code[f"if tour {value}"] = [op(0x7A, value),
                                        op(SET_SETTING, 0xD100 | tour_variable)]
        for t in tours:
            code[f"hide tour {t}"] = [op(0x80 + tour_variable, 2),
                                      op(SHOW, screen[f"hidden {t}"])]
        code["tour off"] = [op(CALL, routine["if tour 2"]), op(CALL, routine["show off"]),
                            op(CALL, routine["if tour 1"]), op(SHOW, screen["tour off 1"]),
                            op(CALL, routine["if tour 0"]), op(SHOW, screen["tour off 0"])]
        code["off enter"][0] = op(CALL, routine["tour off"])
    # a long routine goes on in another, called last: the interpreter holds 40
    # instructions, a routine's all at once, and Logitech's longest was 16
    for name in list(routines):
        instructions = code[name]
        while len(instructions) > LONGEST_ROUTINE:
            rest = f"{name} part {len(routines)}"
            routine[rest] = len(routines)
            routines.append(rest)
            head = instructions[:LONGEST_ROUTINE - 1] + [op(CALL, routine[rest])]
            asm.place(f"routine {routine[name]}", bytes((len(head),)) + b"".join(head))
            name, instructions = rest, instructions[LONGEST_ROUTINE - 1:]
        asm.place(f"routine {routine[name]}", bytes((len(instructions),)) + b"".join(instructions))

    for n, device in enumerate(plan):
        digits = [op(CALL, routine[f"send {n} {command}"]) for command in device["digits"]]
        if len(digits) == 10:
            asm.place(f"digits {n}", bytes(14) + b"".join(digits))
    tables = [f"digits {n}" for n in range(len(plan)) if f"digits {n}" in asm.at]
    asm.table("digit tables", bytes((len(tables),)), tables)

    # the IR: a bank of each device's signals, in the order its routines send them
    for n, device in enumerate(plan):
        for i, signal in enumerate(device["signals"]):
            asm.place(f"press {n} {i}", signal.press)
            if signal.hold:
                asm.place(f"hold {n} {i}", signal.hold)
            asm.place(f"release {n} {i}", b"\0\0")
            frames = [f"press {n} {i}", f"hold {n} {i}" if signal.hold else f"release {n} {i}",
                      f"release {n} {i}"]
            asm.place(f"signal {n} {i}", signal.head() + bytes(18),
                    {5 + 3 * k: frames[k % 3] for k in range(6)})
        asm.table(f"bank {n}", bytes((len(device["signals"]),)),
                [f"signal {n} {i}" for i in range(len(device["signals"]))])
    asm.table("ir banks", bytes((len(plan),)), [f"bank {n}" for n in range(len(plan))])
    asm.table("routines", len(routines).to_bytes(2, "little"),
            [f"routine {n}" for n in range(len(routines))])
    asm.place("end", bmbm.END)

    payload = asm.finish()
    bmbm.read(payload)
    limits.check_program(payload)
    return payload


def _handler(before: int, after: int, instruction: bytes) -> bytes:
    """Kind 0: the instruction once, when the variable goes from `before` to `after`."""
    return b"\0" + before.to_bytes(2, "little") + after.to_bytes(2, "little") + instruction


def _each_handler(handlers: bytes):
    at = 0
    while at < len(handlers):
        yield handlers[at:at + 8]
        at += 8


def _question(face, segments, yes, no, screen_keys, text,
              words: catalogue.Words = catalogue.ENGLISH) -> tuple:
    """A type 9 screen: up to four lines of the question, then Yes and No. A word too
    wide for a line is cut onto the next, unless that takes a fifth line: then it runs
    past the line's end, and so does whatever a fifth line would still hold."""
    lines = wrapped_lines(face, segments, bold=True)
    if len(lines) > 4:
        lines = wrapped_lines(face, segments, bold=True, cut=False)
    if len(lines) > 4:                               # a long name's: past the edge, but whole
        lines = [*lines[:3], "".join(lines[3:])]
    lines += [""] * (4 - len(lines))
    items = [(op(0), text(line)) for line in lines] + [(yes, text(words("answer.yes"))),
                                                       (no, text(words("answer.no")))]
    return (bytes((len(items), 0, QUESTION, 6, LIST_FLAGS, 0x01, 0, 4, 0)), items,
            screen_keys, [])


def _key_map(face, words: catalogue.Words, button: str, action: str) -> bytes:
    """A key map picture: the key's name and what it does."""
    named = words(f"key.{button}") if f"key.{button}" in catalogue._ENGLISH else button
    return _picture(face, [(0, 0, words("keymap.button"), True), (1, 5, named, False),
                           (2, 0, words("keymap.action"), True), (3, 5, action, False),
                           (5, 0, words("keymap.exit"), True)])


def _off_pictures(face, logo: bytes, words: catalogue.Words) -> list[bytes]:
    """The Off screen's two pictures, drawn as the SST-768's are: the look's Harmony logo
    - any PNG, fitted into the top 32 rows and dithered - with "off.next" under it against
    the right; and "off.more", its paragraphs from the left. A translation too long for
    its picture is the English, and the log says so."""
    def lines_of(key: str, most: int, said: catalogue.Words = words) -> list[str]:
        rows: list[str] = []
        for paragraph in said(key).split("\n\n"):
            if rows:
                rows.append("")
            rows += [line.strip() for line in wrapped_lines(
                face, [line.split() for line in paragraph.split("\n")], bold=False)]
        if len(rows) > most and not said.is_english(key):
            _too_long(said, key)
            return lines_of(key, most, catalogue.ENGLISH)
        return rows[:most]
    first = drawing.picture(logo, drawing.WIDTH, LOGO_ROWS) + [[0] * drawing.WIDTH] * 2
    for row, line in enumerate(lines_of("off.next", 2), start=LOGO_ROWS // drawing.PAGE):
        x = max(0, drawing.WIDTH - _width(face, line, False))
        first[row] = drawing.decode_bitmap(_picture(face, [(row, x, line, False)]), 0)[row]
    more = lines_of("off.more", 6)
    return [drawing.encode_bitmap(first),
            _picture(face, [(row, 0, line, False) for row, line in enumerate(more) if line])]


def _too_long(words: catalogue.Words, key: str) -> None:
    import logging
    logging.getLogger("afterglow").warning(
        "%s.po, message %s: too long for the Harmony 688's screen; English used",
        words.language, key)


def _mode_items(device: dict, plan: dict,
                keypad: keys.Keypad = keys.H688) -> dict[str, list[tuple[str, str]]]:
    """Each mode page a device has (activity_layouts.device_kinds) and the keypad has a
    key for, with the (command, label)s it lists: the rows it keeps, else its sound or
    picture settings that it can send (activity_layouts.device_buttons)."""
    return {kind: [(command, label) for label, _id, command
                   in activity_layouts.device_buttons(device, kind)
                   if command in plan["commands"]]
            for kind in activity_layouts.device_kinds(device)}


# The counts the format holds, each a byte in a table or an instruction (report-2 of
# afterglow-research/688-limits-2026-12-13). On a 688 on 2026-12-14: 251 activities, a
# 255-row device page, 255 devices (one command each), 120 database devices, a
# 200-step macro, a 1.75 MB configuration.
MOST_ROWS = 0xFF             # items on a screen, the writer's byte: a page's title and 254
MOST_DEVICES = 0xFF          # IR banks: a byte; the Devices list: a byte
MOST_SIGNALS = 0xFF          # signals in a bank: a byte, and the IR operand's low byte
MOST_ACTIVITIES = 0xFF - FIRST_ACTIVITY_MODE    # modes: a byte, four of them the remote's
MOST_GAP = LONGEST_WAIT * 100                    # ms between keys: one wait


def counts(devices: list[dict], activities: list[dict] = (),
           keypad: keys.Keypad = keys.H688, welcome: bool = False) -> list[Limit]:
    """Every count a build of the project fills, against what a Harmony 688 holds: what a
    build checks (limits.check) and an editor can show. Nothing is lowered to IR."""
    plan = [_device_plan(device, None, keypad, lower=False) for device in devices]
    acts = activity_plans.plan({"devices": list(devices), "activities": list(activities)},
                               plan, keypad)["activities"]
    return _counts(devices, plan, acts, keypad, welcome)


def _clock_advice(powered: int, selecting: int, welcome: bool) -> str:
    return (tr("The clock takes {clock}, each device switched on and off one ({switched}), each "
               "with inputs one more ({inputs}), the welcome 1. Mark some devices as always on, "
               "or leave the inputs off some.",
               clock=len(CLOCK) + 1, switched=powered, inputs=selecting) if welcome else
            tr("The clock takes {clock}, each device switched on and off one ({switched}), each "
               "with inputs one more ({inputs}). Mark some devices as always on, or leave the "
               "inputs off some.", clock=len(CLOCK) + 1, switched=powered, inputs=selecting))


def _counts(devices, plan, acts, keypad, welcome) -> list[Limit]:
    project = tr("the project")
    out = [Limit("devices", tr("devices"), len(plan), MOST_DEVICES, project,
                 tr("Remove devices.")),
           Limit("activities", tr("activities"), len(acts), MOST_ACTIVITIES, project,
                 tr("Remove activities."))]
    powered = [d["name"] for d in plan if d["powered"]]
    selecting = [d["name"] for d in plan if d["inputs"]]
    used = len(CLOCK) + 1 + len(powered) + len(selecting) + (1 if welcome else 0)
    out.append(Limit("memory_for_power_and_inputs", tr("bytes of memory for power and inputs"),
                     used, limits.VARIABLE_BYTES, project,
                     _clock_advice(len(powered), len(selecting), welcome)))
    for device, entry in zip(devices, plan):
        here = tr('device "{name}"', name=entry["name"])
        out.append(Limit("commands_per_device", tr("commands with IR"), len(entry["commands"]),
                         MOST_SIGNALS, here, tr("Remove commands, or split the device in two.")))
        out.append(Limit("commands_per_device_page", tr("commands on its page"),
                         len(entry["page"]), MOST_ROWS - 1, here,
                         tr("Put more of them on keys, or leave some off its Screen page.")))
        for mode, items in entry["modes"].items():
            out.append(Limit("commands_per_device_page", tr("commands on its page"), len(items),
                             MOST_ROWS - 2,
                             tr("{place} {page} page", place=here, page=mode), tr("Remove some.")))
        out.append(Limit("wait_between_keys_ms", tr("milliseconds of wait between keys"),
                         int(device.get("press_interkey") or 0), MOST_GAP, here,
                         tr("Shorten it.")))
    for act in acts:
        here = tr('activity "{name}"', name=act["name"])
        listed = keypad.media is not None
        buttons = act["favorites"] if listed else len(act["page"])
        out.append(Limit("screen_buttons_per_activity",
                         tr("screen buttons") if listed else
                         tr("screen buttons and favorites"), buttons,
                         MOST_ROWS - 1, here, tr("Remove some.")))
        if listed:
            out.append(Limit("favorites_per_activity", tr("favorites"),
                             len(act["page"]) - act["favorites"], MOST_ROWS - 1, here,
                             tr("Remove some.")))
        for kind, layout in act["layouts"].items():
            out.append(Limit("screen_buttons_per_activity", tr("screen buttons"),
                             sum(1 for _n, steps in layout["page"] if steps), MOST_ROWS - 2,
                             tr("{place} {page} page", place=here, page=kind), tr("Remove some.")))
    return out


def _waits(bank: int, tenths: int) -> list[bytes]:
    """Wait `tenths` of a second: one 7C holds 25.5 s, a longer wait is several in a row."""
    out = []
    while True:
        part = min(tenths, LONGEST_WAIT)
        out.append(op(IR_END, bank << 8 | part))
        tenths -= part
        if tenths <= 0:
            return out


def _device_plan(device: dict, library=None, keypad: keys.Keypad = keys.H688,
                 lower: bool = True) -> dict:
    """What a device brings: its commands in the order their signals are laid out -
    those on keys in key order, then those on its page - and its power, inputs and
    digits, each by command name."""
    library = {**ir_protocol.catalog(), **(device.get("portable_protocol_definitions") or {}),
               **(library or {})}
    signals = device.get("signals") or {}
    bound_to = {}
    for entry in device.get("commands") or []:
        name, bound = entry[0], entry[4] if len(entry) > 4 else None
        for key in [bound] if isinstance(bound, str) else bound or []:
            if name in signals and key not in bound_to:
                bound_to[key] = name
    on_keys = [(key_name, bound_to[key_name]) for _code, _b, key_name in keypad.device_keys
               if key_name in bound_to]
    taken = {command for _key, command in on_keys}
    if device.get("screen_buttons") is not None:
        # the page arranged on its Screen page: in its order, under its texts, a command
        # on a key or twice where it is there so; a gap closes up, as a list has none
        page = [(entry[0], entry[1] or entry[0])
                for entry in project_devices.screen_buttons(device)
                if entry is not None and entry[0] in signals]
    else:
        page = [(name, name) for name in (e[0] for e in device["commands"])
                if name in signals and name not in taken]
    on = device.get("power_on_cmd") or device.get("power_cmd")
    off = device.get("power_off_cmd") or device.get("power_cmd")
    # a device with no power commands to send is switched by hand: like one always on,
    # the remote leaves it out of power and Help
    always_on = bool(device.get("always_on")) or not (
        on and off and on in signals and off in signals)
    # an input reached in steps (a list: press Input, then Right...) has no one command
    # for the remote's input variable to send; it is left out, and the build says so
    entries = [entry for entry in device.get("inputs") or [] if len(entry) > 1]
    stepped = [entry[0] for entry in entries if not isinstance(entry[1], str)]
    inputs = [(entry[0], entry[1]) for entry in entries
              if isinstance(entry[1], str) and entry[1] in signals]
    # then its power and input commands, which a device may have as signals alone - an
    # input made of a command picked for a device with none (inputs_from_commands)
    # and every other command it has a signal for, which an activity may send: a page
    # arranged on the Screen page need not show them all
    commands = list(dict.fromkeys([command for _key, command in on_keys]
                                  + [name for name, _l in page]
                                  + [e[0] for e in device["commands"] if e[0] in signals]
                                  + ([] if always_on else [on, off])
                                  + [command for _name, command in inputs]))
    digits = [bound_to.get(name) for name in keys.DIGITS]
    plan = {
        "name": device["label"],
        "keys": on_keys,
        "page": page,
        "commands": commands,
        "signals": [_lowered(device, name, signals[name], library) for name in commands]
        if lower else [],
        "on": on, "off": off,
        "powered": not always_on,       # an always-on device is left out of power and Help
        "inputs": inputs, "stepped": stepped,
        "digits": digits if all(digits) else [],
        "interkey": min(0xFF, max(1, round((device.get("press_interkey") or 100) / 100))),
        "key gap": _key_gap(device.get("press_interkey")),
        "power delay": max(1, round((device.get("power_delay") or 0) / 100)),
    }
    plan["modes"] = _mode_items(device, plan, keypad)
    return plan


def _lowered(device: dict, name: str, signal: dict, library) -> infrared.Signal:
    try:
        return infrared.lower(signal, library)
    except ValueError as exc:
        raise ValueError(f"{device.get('label')!r}: its command {name!r} cannot be sent: "
                         f"{exc}") from None


def _key_gap(interkey) -> int | None:
    """What a key's command waits after it, in tenths of a second (KEY_GAP): None for none."""
    if not interkey:
        return KEY_GAP
    gap = max(1, round(interkey / 100))
    return gap if gap <= LONGEST_KEY_GAP else None


def _names(variables: list[str]) -> bytes:
    """Root, StateVariables under it, and each variable under that, by number."""
    records = [(0, 0, "Root"), (0, 1, "StateVariables")]
    records += [(1, number, name) for number, name in enumerate(variables)]
    body = b"".join(b"\xa7" + (4 + len(name)).to_bytes(2, "little")
                    + parent.to_bytes(2, "little") + number.to_bytes(2, "little")
                    + name.encode("utf-8") for parent, number, name in records)
    return b"\xed\xfe" + (5 + len(body)).to_bytes(2, "little") + b"\0" + body + b"\xef\xbe"


def platform_pictures(layout: bmbm.Layout, keypad: keys.Keypad = keys.H688
                      ) -> tuple[bytes, bytes]:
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
    code, other = event(layout.target(screen(shown) + 9), keypad.more)
    out = []
    for number in (shown, other):
        bitmap = layout.target(screen(number) + bmbm.SCREEN_HEAD + 3)
        out.append(layout.payload[bitmap:layout.blocks[bitmap].end])
    return out[0], out[1]
