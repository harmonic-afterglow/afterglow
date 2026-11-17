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

from datetime import datetime
from pathlib import Path

from ... import bdf, ir_protocol, paths
from . import activities as activity_plans
from . import bmbm, drawing, infrared, keys, limits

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
HELP_EVENT = 0x7D            # Help let go before it is held: an activity asks its questions
EXIT = 2
HELD = 0x40                  # a key's code + this: it is held
NAVIGATION = {0xB7: 0xFFD0, 0xAB: 0xFFD1, 0xB1: 0xFFD2, 0x8D: 0xFFD4, 0x93: 0xFFD5,
              0x94: 0xFFD6}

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
# A key's command waits a tenth of a second before the next, as in Logitech's 688
# configuration of 2016: a device's longer gap between keys, which Logitech's older ones
# waited after every key, drops presses made faster than it.
KEY_GAP = 1
LONGEST_ROUTINE = 16         # instructions; a longer routine goes on in another
PICTURE_FLAGS, LIST_FLAGS = 0x89, 0x83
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
             scaffold: Path | None = None, activities: list[dict] = (),
             skipped: list[str] | None = None, keypad: keys.Keypad = keys.H688,
             backlight: int = SETTINGS[1], backlight_keys: int = SETTINGS[3],
             welcome: bool = False) -> bytes:
    """The configuration built at `built` for the project's `devices` and `activities`;
    with neither, the platform layer alone. `keypad` is the remote's: the 688's, the
    676's or the 670's. `backlight` is how many seconds the light stays on, and
    `backlight_keys` which keys turn it on - `ALL_KEYS` or `FLOW_KEYS`, as Logitech's
    software set them (docs/harmony_688/program.md, Settings). With `welcome`, the remote
    shows Logitech's help as an activity starts and the remote turns off, until it is
    hidden (docs/harmony_688/platform.md, The welcome). What an activity asks for
    that the remote cannot do is added to `skipped`."""
    if not 1 <= backlight <= 0xFF:
        raise ValueError(f"the backlight stays on 1 to 255 seconds, not {backlight}")
    if backlight_keys not in (ALL_KEYS, FLOW_KEYS):
        raise ValueError(f"no backlight key setting {backlight_keys}")
    settings = (SETTINGS[0], backlight, SETTINGS[2], backlight_keys)
    directory = Path(paths.scaffolds(SCAFFOLD) if scaffold is None else scaffold)
    face = bdf.Bitmap.read(directory / FACE)
    plan = [_device_plan(device, library, keypad) for device in devices]
    planned = activity_plans.plan({"devices": list(devices), "activities": list(activities)},
                                  plan, keypad)
    acts = planned["activities"]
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
        screens += [f"activity key map {a}", f"activity {a}", f"activity sound {a}",
                    f"activity picture {a}"]
        for c, _check in enumerate(checks[a]):
            screens += [f"now {a} {c}", f"is {a} {c}", f"fixed {a} {c}"]
        screens += [f"asked {a} {c}" for c in range(len(checks[a]))]
        screens.append(f"activity devices {a}")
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
        for name, steps in [*act["keys"].items(), *((f"page {i}", steps) for i, (_l, steps)
                                                     in enumerate(act["page"]))]:
            if len(steps) > 1 or steps[0][0] != "send":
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

    def text(value: str) -> str:
        if value not in labels:
            labels[value] = f"label {len(labels)}"
            asm.place(labels[value], label(value))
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
                button = keypad.button(key_name)
                pictures.append(_picture(face, [(0, 0, "Button:", True), (1, 5, button, False),
                                                (2, 0, "Action:", True),
                                                (3, 5, f"IR: {bound[key_name]}", False),
                                                (5, 0, "-Exit", True)]))
        bodies[f"key map {n}"] = (
            bytes((len(pictures), 0, PICTURE, 6, PICTURE_FLAGS, 0, 0, 0, 0)),
            [(op(SHOW, page), None) for _p in pictures], [], pictures)
        page_keys = [(code, op(CALL, routine[f"send {n} {bound[key_name]}"]))
                     for code, _b, key_name in keypad.device_keys if key_name in bound]
        page_keys.append((keys.MAP, op(SHOW, screen[f"key map {n}"])))
        mode_keys = {"sound": keypad.sound, "picture": keypad.picture}
        # Sound and Picture switch to the mode pages and back, as Logitech's did; a mode
        # page keeps the page's keys, and its key map is the page's
        for mode, mode_items in device["modes"].items():
            here = [(code, op(SHOW, page if other == mode else screen[f"{other} {n}"]))
                    for other, code in mode_keys.items()
                    if other == mode or other in device["modes"]]
            items = [(op(0), text(device["name"])), (op(0), text(f"({mode.title()} Mode)"))]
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
                             [(keys.DEVICES, op(CALL, routine["show off"]))], [])
    off_pages = [drawing.encode_bitmap(drawing.pages_from_png((directory / name).read_bytes()))
                 for name in (OFF_PICTURE, MORE_PICTURE)]
    picture_head = bytes((1, 0, PICTURE, 6, PICTURE_FLAGS, 0, 0, 0, 0))
    bodies["off"] = (picture_head, [(op(0), None)],
                     [(key, op(SHOW, screen["more"])) for key in [*NAVIGATION, MORE_KEY]],
                     off_pages[:1])
    bodies["more"] = (picture_head, [(op(0), None)], [(MORE_KEY, op(SHOW, screen["off"]))],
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
                action = f"IR: {steps[0][2]}" if len(steps) == 1 and steps[0][0] == "send" \
                    else "Sequence"
                pictures.append(_picture(face, [(0, 0, "Button:", True), (1, 5, button, False),
                                                (2, 0, "Action:", True), (3, 5, action, False),
                                                (5, 0, "-Exit", True)]))
        bodies[f"activity key map {a}"] = (
            bytes((len(pictures), 0, PICTURE, 6, PICTURE_FLAGS, 0, 0, 0, 0)),
            [(op(SHOW, screen[f"activity {a}"]), None) for _p in pictures], [], pictures)
        page_keys = [(code, press(key_name, act["keys"][key_name]))
                     for code, _b, key_name in keypad.device_keys if key_name in act["keys"]]
        page_keys.append((keys.MAP, op(SHOW, screen[f"activity key map {a}"])))
        # Sound and Picture: the activity's keys under a title, with the sound commands of
        # its volume device and the picture commands of its display
        mode_keys = {"sound": keypad.sound, "picture": keypad.picture}
        for mode, code in mode_keys.items():
            n = act[mode]
            mode_items = plan[n]["modes"].get(mode, []) if n is not None else []
            items = [(op(0), text(mode.title())), (op(0), text(f"({act['name']})"))]
            items += [(op(CALL, routine[f"send {n} {command}"]), text(name))
                      for command, name in mode_items]
            here = [(other_code, show if other == mode
                     else op(SHOW, screen[f"activity {other} {a}"]))
                    for other, other_code in mode_keys.items()]
            bodies[f"activity {mode} {a}"] = (
                bytes((len(items), 0, PAGE, 6, LIST_FLAGS, 0x01, 0, 1, 1)),
                items, page_keys + here, [])
        items = [(op(0), text(act["name"]))]
        items += [(press(f"page {i}", steps), text(name))
                  for i, (name, steps) in enumerate(act["page"])]
        bodies[f"activity {a}"] = (bytes((len(items), 0, PAGE, 6, LIST_FLAGS, 0x01, 0, 1, 0)),
                                   items, page_keys + [(code, op(SHOW, screen[f"activity {mode} {a}"]))
                                                       for mode, code in mode_keys.items()], [])
        help_key = [(keys.HELP, show)]
        last = len(checks[a]) - 1
        for c, (kind, n, value) in enumerate(checks[a]):
            name = plan[n]["name"]
            if kind == "on":
                now, asked = ["Now is the", name, "on?"], ["Is the", name, "on?"]
            else:
                state = plan[n]["inputs"][value][0]
                now = ["Now is the", name, "set to", f"{state}?"]
                asked = ["Is the", name, "set to", f"{state}?"]
            after = op(SHOW, screen[f"asked {a} {c + 1}"]) if c < last else show
            bodies[f"now {a} {c}"] = _question(face, now, op(SHOW, screen[f"fixed {a} {c}"]),
                                               op(CALL, routine[f"no, now {a} {c}"]),
                                               help_key, text)
            bodies[f"is {a} {c}"] = _question(face, asked, op(SHOW, screen[f"fixed {a} {c}"]),
                                              op(CALL, routine[f"no, is {a} {c}"]),
                                              help_key, text)
            bodies[f"fixed {a} {c}"] = _question(face, ["Did that Fix the", "Problem?"], show,
                                                 after, help_key, text)
            bodies[f"asked {a} {c}"] = _question(face, asked, after,
                                                 op(CALL, routine[f"no, is {a} {c}"]),
                                                 help_key, text)
        bodies[f"activity devices {a}"] = (
            bytes((len(plan), 0, LIST, 6, LIST_FLAGS, 0x01, 0, 0, 0)),
            [(op(SHOW, screen[f"page {n}"]), text(device["name"]))
             for n, device in enumerate(plan)],
            [(keys.DEVICES, show)], [])
    bodies["activities"] = (bytes((2 + len(acts), 0, LIST, 6, LIST_FLAGS, 0x01, 0x01, 1, 1)),
                            [(op(0), text("Choose Activity:")),
                             (op(0), text('("Next" for more)'))]
                            + [(sub(MODE, FIRST_ACTIVITY_MODE + a), text(act["name"]))
                               for a, act in enumerate(acts)],
                            [(ACTIVITIES_KEY, op(0x07, 0xFFFE))], [])

    if welcome:
        def page(words: list[str]) -> bytes:
            lines: list[str] = []
            for word in " ".join(words).split():
                if lines and _width(face, f"{lines[-1]} {word}", False) <= drawing.WIDTH:
                    lines[-1] = f"{lines[-1]} {word}"
                else:
                    lines.append(word)
            if len(lines) > 5:
                raise ValueError(f"{' '.join(words)!r} does not fit a Harmony 688 picture")
            more = 'Press "Next"...'
            return _picture(face, [(row, 0, line, False) for row, line in enumerate(lines)]
                            + [(5, drawing.WIDTH - _width(face, more, False), more, False)])

        tour_head = (2, 0, PICTURE, 9, TOUR_FLAGS, 0, 0, 0, 0)
        off_help = page(["The Harmony thinks all your devices are off. If any are",
                         "still on, press Help now."])
        set_up = page(["If any devices are not set up correctly, press Help now."])
        hidden = page(["To hide this help for good, turn off the welcome in",
                       "Afterglow."])
        for t in tours:
            if t == "off":
                back, own_keys, show_on = op(CALL, routine["show off"]), [], op(0)
                first = page(["Welcome to your Harmony Remote."])
                second = off_help
            else:
                a = int(t)
                back = op(CALL, routine[f"show activity {a}"])
                own_keys = bodies[f"activity {a}"][2]
                show_on = op(0x80 + tour_variable, 1)
                first = page(["The Harmony has now set up your system for this activity."])
                second = set_up
            bodies[f"tour {t} 0"] = (bytes(tour_head), [(op(0), None), (op(0), None)],
                                     own_keys, [first, second],
                                     {"show": show_on, "items": [[], [(MORE_KEY, back)]]})
            bodies[f"tour {t} 1"] = (bytes((1, *tour_head[1:])), [(op(0), None)], own_keys,
                                     [second],
                                     {"items": [[(MORE_KEY, op(SHOW, screen[f"hide {t}"]))]]})
            bodies[f"hide {t}"] = _question(face, ["Do you want", "to hide this help?"],
                                            op(CALL, routine[f"hide tour {t}"]), back,
                                            own_keys, text)
            bodies[f"hidden {t}"] = (bytes((1, *tour_head[1:])), [(op(0), None)], own_keys,
                                     [hidden], {"items": [[(MORE_KEY, back)]]})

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
        else:
            body = b"".join(instruction + bytes(3) for instruction, _label in items)
            pointers.update({SCREEN_ITEMS + 6 * i + 3: item_label
                             for i, (_instruction, item_label) in enumerate(items)})
        asm.place(f"screen {number}", head + bytes(9) + body, pointers)
    names = [f"screen {n}" for n in range(len(screens))]
    # a u24 Logitech wrote as 1 in every configuration, then the count
    asm.table("screens", (1).to_bytes(3, "little") + len(names).to_bytes(3, "little"), names)

    # the fonts: 0 the bold the screens' titles use, 1 the regular
    for number, bold in ((0, True), (1, False)):
        glyphs = _font(face, bold)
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
    global_keys = [(key, op(NAVIGATE, value)) for key, value in NAVIGATION.items()]
    global_keys += [(OFF_KEY, sub(MODE, OFF_MODE)), (MORE_KEY, op(NAVIGATE, 0xFFA1)),
                    (keypad.light, sub(BACKLIGHT, 0x80)),
                    (keypad.light + HELD, sub(BACKLIGHT, 30)),
                    (ACTIVITIES_KEY, op(SHOW, screen["activities"]))]
    off_mode = [(ENTER, op(CALL, routine["off enter"])),
                (RESELECT, op(CALL, routine["show off"]))]
    if powered:
        off_mode.append((keys.HELP, op(SHOW, screen[f"asked {powered[0]}"])))
    if plan:
        off_mode.append((keys.DEVICES, op(SHOW, screen["devices"])))
    for code, types in keypad.activity_keys:
        starts = next((a for a, act in enumerate(acts) if act["type"] in types), None)
        if starts is not None:
            global_keys.insert(-1, (code, sub(MODE, FIRST_ACTIVITY_MODE + starts)))
    modes = [events(global_keys), events([]), events([]), events(off_mode)]
    for a, _act in enumerate(acts):
        mode = [(ENTER, op(CALL, routine[f"start {a}"])),
                (RESELECT, op(CALL, routine[f"show activity {a}"])), (EXIT, op(0))]
        if checks[a]:
            mode.append((HELP_EVENT, op(SHOW, screen[f"asked {a} 0"])))
        if plan:
            mode.append((keys.DEVICES, op(SHOW, screen[f"activity devices {a}"])))
        modes.append(events(mode))
    for number, mode in enumerate(modes):
        asm.place(f"mode {number}", mode)
    asm.table("modes", bytes((len(modes),)), [f"mode {n}" for n in range(len(modes))])

    asm.place("names", _names([name for name, *_rest in variables]))
    asm.place("boot", op(CALL, routine["boot"]))
    asm.place("journal", JOURNAL)
    asm.place("timestamp", b"\xde\xad" + bytes(clock) + b"\xbe\xef" + bytes(3))
    asm.place("indexed", b"\0")

    code: dict[str, list[bytes]] = {
        "show off": [op(SHOW, screen["off"])],
        "off enter": [op(CALL, routine["show off"])]
        + [op(CALL, routine[f"set off {n}"]) for n in powered],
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

    def steps_code(steps) -> list[bytes]:
        out = []
        for step in steps:
            if step[0] == "send":
                out.append(op(CALL, routine[f"sequence {step[1]} {step[2]}"]))
            elif step[0] == "wait":
                out.append(op(IR_END, step[1] << 8 | min(0xFF, max(1, round(step[2] / 100)))))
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
            + [op(CALL, routine[f"set off {n}"]) for n in act["off"]]
            + steps_code(act["enter"]))
        for name, steps in macros.items():
            if name.startswith(f"macro {a} "):
                code[name] = steps_code(steps)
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
    limits.check(payload)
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


# The device types with a Sound Mode page and a Picture Mode page, as Logitech's
# configurations of 2016-2026 gave them: a TV, player or recorder both, an AV receiver Sound
# alone, a set-top box Picture alone, a light or climate device neither
SOUND_TYPES = frozenset({
    "Amplifier", "Receiver", "Television", "TvDvd", "TvDvdVcr", "TvHdd", "TvVcr", "Projector",
    "DvdCd", "DvdCdGame", "DvdCdRadio", "DvdRecorder", "DvdVcr", "DvdVcrReceiver", "DvdrVcr",
    "Laserdisc", "Pvr", "Vcr", "MediaCenterPC", "Cd", "CdJukebox", "CdRadioCassette",
    "Cassette", "Dat", "Minidisc", "MusicServer", "RadioTuner"})
PICTURE_TYPES = frozenset({
    "Television", "TvDvd", "TvDvdVcr", "TvHdd", "TvVcr", "Projector", "Monitor", "DvdCd",
    "DvdCdGame", "DvdCdRadio", "DvdRecorder", "DvdVcr", "DvdVcrReceiver", "DvdrVcr",
    "Laserdisc", "Pvr", "Vcr", "MediaCenterPC", "SetTopBox", "Satellite", "CableBox",
    "GameConsole"})
# The commands a mode page lists, by name with case, spaces and punctuation left out:
# Logitech's listed Audio and SubTitle in Sound, SubTitle, Fav and the PIP commands in
# Picture; the sound and picture modes and the aspect are ours
MODE_ITEMS = {
    "sound": ("audio", "audiomode", "soundmode", "surround", "subtitle", "adsubt"),
    "picture": ("subtitle", "adsubt", "pip", "pipswap", "pipmove", "pipinput", "fav",
                "picturemode", "aspect", "aspectratio"),
}


def _plain(name: str) -> str:
    return "".join(c for c in name.lower() if c.isalnum())


def _mode_items(device: dict, plan: dict) -> dict[str, list[tuple[str, str]]]:
    """Each mode page a device has, with the (command, label)s it lists."""
    kind = device.get("type")
    labels = dict(plan["page"])
    out = {}
    for mode, types in (("sound", SOUND_TYPES), ("picture", PICTURE_TYPES)):
        if kind in types:
            wanted = MODE_ITEMS[mode]
            out[mode] = sorted(((command, labels.get(command, command))
                                for command in plan["commands"] if _plain(command) in wanted),
                               key=lambda item: wanted.index(_plain(item[0])))
    return out


def _device_plan(device: dict, library=None, keypad: keys.Keypad = keys.H688) -> dict:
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
    on_keys = [(key_name, bound_to[key_name]) for _code, _b, key_name in keypad.device_keys
               if key_name in bound_to]
    taken = {command for _key, command in on_keys}
    page = [(name, labels.get(name, name)) for name in (e[0] for e in device["commands"])
            if name in signals and name not in taken]
    on = device.get("power_on_cmd") or device.get("power_cmd")
    off = device.get("power_off_cmd") or device.get("power_cmd")
    # a device with no power commands to send is switched by hand: like one always on,
    # the remote leaves it out of power and Help
    always_on = bool(device.get("always_on")) or not (
        on and off and on in signals and off in signals)
    commands = list(dict.fromkeys([command for _key, command in on_keys]
                                  + [name for name, _l in page]))
    inputs = [(name, command) for name, command in device.get("inputs") or []
              if command in signals]
    digits = [bound_to.get(name) for name in keys.DIGITS]
    plan = {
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
    plan["modes"] = _mode_items(device, plan)
    return plan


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
