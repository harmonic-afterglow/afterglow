"""A Harmony 688, 676 or 670 configuration read back as a project: its devices, their
commands and signals, power, inputs and keys, its activities, and the remote's settings.

A configuration keeps no project, only the program Logitech's software (or generate.py,
which writes the same layout) made of one, so the project is recognised in the program:

- **Devices** are the rows of the Devices list the Off mode's Devices key shows. Each
  row's page sends from one IR bank, which is the device's signals. A command on the
  page is named by its row; a command on a key by the key map picture that says what the
  key sends ("IR: VolumeUp"), read with the configuration's own font, else by the key.
- **Power and inputs** are the device's state variables, `Device::Power_2` and
  `Device::Input_N`: what each value's handler sends, and the wait after it.
- **Activities** are the rows of the Choose Activity list, each a mode: what its enter
  routine switches on and off, the inputs it sets and what else it sends; its page's keys
  and rows; its Sound and Picture pages (activity_layouts).
- **Settings** are the boot routine's (the backlight) and the welcome's variable.

A signal is read back as its recording, and as the protocol command it is when a
protocol renders it back to the same signal (ir_recognise).

Format reference: docs/harmony_688/platform.md
"""
from __future__ import annotations

import dataclasses
import re
from collections import Counter

from ...i18n import tr
from ... import activity_layouts, ir_protocol, ir_recognise, ir_signal
from ...bold import glyph as emboldened, smeared
from ...problems import Problem, say
from . import bmbm, catalogue, generate, infrared, keys, reading

SCHEMA = "afterglow-project-device/1"
ANY, OTHER = 0xFFFE, 0xFFFD
GENERIC_ACTIVITY = "VirtualGeneric"
# the routine a welcome builds to test its variable: B := v, skip the next if not v
SKIP_TESTS = range(0xD000, 0xD600)


class Program:
    """A configuration's routines flattened into what they do, by device and command."""

    def __init__(self, config: reading.Config):
        self.config = config

    def steps(self, instruction: reading.Instruction, depth: int = 0) -> list[tuple]:
        """What an instruction does, its calls followed: `("send", bank, signal, gap)`,
        `("wait", bank, tenths)`, `("set", variable, value, quiet)`, `("show", screen)`,
        `("mode", mode)` and `("other", instruction)`. A test that skips the caller's next
        instruction (the welcome's) is left out with what it would skip."""
        return self._run([instruction], ())

    def _run(self, instructions: list[reading.Instruction],
             calling: tuple[int, ...]) -> list[tuple]:
        # a long macro is a chain of routines, each calling the next (generate.py,
        # LONGEST_ROUTINE): only a routine already being expanded is a loop
        out: list[tuple] = []
        quiet = False
        skip = False
        for code, operand in instructions:
            if skip:
                skip = False
                continue
            if code == generate.CALL:
                body = self.config.routines[operand]
                if body and body[-1][0] == generate.SET_SETTING and body[-1][1] in SKIP_TESTS:
                    skip = True
                    continue
                if operand in calling:
                    raise ValueError("a Harmony 688 routine calls itself")
                out += [list(step) for step in self._run(body, (*calling, operand))]
            elif code == generate.IR_PRESS:
                out.append(["send", operand >> 8, operand & 0xFF, None])
            elif code == generate.IR_END:
                last = out[-1] if out else None
                if last and last[0] == "send" and last[1] == operand >> 8 and last[3] is None:
                    last[3] = operand & 0xFF
                else:
                    out.append(["wait", operand >> 8, operand & 0xFF])
            elif code >= 0x80:
                out.append(["set", code - 0x80, operand, quiet])
            elif code == generate.QUIET and operand == 0xFFFF:
                quiet = True
                continue
            elif code == generate.SHOW:
                out.append(["show", operand])
            elif code == generate.SUB and operand >> 8 == generate.MODE:
                out.append(["mode", operand & 0xFF])
            elif (code, operand) != (0, 0):
                out.append(["other", (code, operand)])
            quiet = False
        return [tuple(step) for step in out]

    def followed(self, instruction: reading.Instruction, depth: int = 0) -> list[tuple]:
        """`steps`, each variable set with its handlers run followed by what the handler
        for its new value does: a 659's favourite channel sets a variable whose handler
        sets the channel, whose handler dials it."""
        if depth > 16:
            raise ValueError("a Harmony 688 variable's handlers set it again")
        out = []
        for step in self.steps(instruction, depth):
            out.append(step)
            if step[0] == "set" and not step[3]:
                variable = next((v for v in self.config.variables if v.number == step[1]),
                                None)
                for handler in variable.handlers if variable else []:
                    if handler.kind == 0 and handler.after == step[2]:
                        out += self.followed(handler.instruction, depth + 1)
        return out

    def dialled(self, steps: list[tuple]) -> str | None:
        """The number steps dial through a digit table (`B := n`, then `1F F3 t`), as the
        table sends it: its offset added, zeros in front to its least number of digits."""
        b = None
        for step in steps:
            if step[0] != "other":
                continue
            code, operand = step[1]
            if code == 0x7A:
                b = operand
            elif code == generate.SUB and operand >> 8 == 0xF3 and b is not None:
                layout = self.config.layout
                table = layout.target(layout.target(5 + 4 * bmbm.DIGITS) + 1
                                      + 3 * (operand & 0xFF))
                return str(b + layout.u24(table + 1)).zfill(layout.u8(table + 4))
        return None

    def shown(self, instruction: reading.Instruction) -> int | None:
        """The screen an instruction shows, last."""
        screens = [step[1] for step in self.steps(instruction) if step[0] == "show"]
        return screens[-1] if screens else None


def pulses(words: list[int]) -> list[int]:
    """Stored words as microseconds, marks positive, a run of one kind as one."""
    out: list[int] = []
    for word in words:
        length = 0x8000 - (word & 0x7FFF)
        signed = length if word & infrared.MARK else -length
        if out and (out[-1] > 0) == (signed > 0):
            out[-1] += signed
        else:
            out.append(signed)
    return out


def portable(signal: reading.Signal, name: str, library=None,
             definitions: dict | None = None) -> dict:
    """A stored signal as a portable one: the protocol command it is, when a protocol
    renders it back to the same signal - one of the library's, else one of the
    recording's own frame shape (ir_recognise.infer), whose definition is added to
    `definitions` - and else its recording: the press and the frame it repeats while
    held."""
    press = pulses(signal.press)
    while press and press[0] < 0:
        press.pop(0)
    carrier = round(1e8 / signal.period) if signal.period else None
    sections = None
    if signal.hold:
        hold = pulses(signal.hold)
        gap = -hold.pop(0) if hold and hold[0] < 0 else 0
        extra = -hold.pop() if hold and hold[-1] < 0 else 0
        intro = press + ([-gap] if gap else [])
        repeat = hold + [-(gap + extra)] if hold else []
        if repeat and len(intro) % 2 == 0 and len(repeat) % 2 == 0:
            press = intro + repeat
            sections = {"intro_pulses": len(intro), "repeat_pulses": len(repeat)}
    recording = ir_signal.waveform(press, name=name, carrier_hz=carrier, sections=sections,
                                   provenance={"kind": "harmony-688-import"})
    if carrier is None:
        return recording
    try:
        wanted = infrared.lower(recording)
    except ValueError:
        return recording
    catalog = {**ir_protocol.catalog(library), **(definitions or {})}
    try:
        known = ir_recognise.recognise(recording, catalog)
        if known is not None and infrared.lower(known, catalog) == wanted:
            return known
    except (ValueError, KeyError, LookupError):
        pass
    try:
        inferred = ir_recognise.infer(recording)
    except (ValueError, KeyError, LookupError):
        inferred = None
    if inferred is not None and definitions is not None:
        definition, known = inferred
        try:
            same = infrared.lower(known, {**catalog, definition["id"]: definition}) == wanted
        except (ValueError, KeyError, LookupError):
            same = False
        if same:
            definitions.setdefault(definition["id"], definition)
            return known
    return recording


def _question(screen: reading.Screen) -> str:
    """A question's words as one line: its lines run on, as they were wrapped."""
    return "".join(screen.lines).strip()


def _chained(steps: list[tuple]) -> list[tuple]:
    """Steps with a wait longer than one instruction holds back as one: our build writes
    it as full waits (generate.LONGEST_WAIT) and the rest, each on the same bank."""
    out: list[tuple] = []
    for step in steps:
        last = out[-1] if out else None
        if (step[0] == "wait" and last is not None and last[0] == "wait"
                and last[1] == step[1] and last[2] % generate.LONGEST_WAIT == 0):
            out[-1] = ("wait", step[1], last[2] + step[2])
        else:
            out.append(step)
    return out


# The words every configuration with a device draws as labels: the Activities list's title
# and the Off key's Help. A language is known by these.
ALWAYS = ("activities.title", "activities.more", "answer.yes", "answer.no", "help.fixed",
          "help.is-off", "help.now-off")


def _closed_up(text: str) -> str:
    """A text without what wrapping it onto lines adds or takes away."""
    return re.sub(r"[\s\-\u00ad]", "", text)


def drawn_language(config: reading.Config, languages) -> tuple[str | None, str | None]:
    """The translation whose words the configuration draws, by its gettext code - None for
    English - and what to say when it is neither. A language is taken for most of its own
    words of `ALWAYS`, two at least, so one that only shares a "Ja" is not; two that say
    the same are not chosen between."""
    questions = [screen for screen in config.screens
                 if screen.kind == generate.QUESTION and len(screen.choices) == 2]
    drawn = {_closed_up(text) for text in (
        *(item.label for screen in config.screens for item in screen.items if item.label),
        *map(_question, questions))}

    def says(words, key: str) -> bool:
        text = re.escape(_closed_up(words(key, device="\0")))
        said = re.compile(text.replace(re.escape("\0"), ".+"))
        return any(map(said.fullmatch, drawn))
    found = Counter()
    for words in languages:
        own = [key for key in ALWAYS if not words.is_english(key)]
        there = sum(says(words, key) for key in own)
        if there >= 2 and there * 2 > len(own):
            found[words.language] = there
    likely = [code for code, there in found.items() if there == max(found.values())]
    if len(likely) == 1:
        return likely[0], None
    if likely:
        return None, tr("the remote's own words could be in any of {languages}; a build writes "
                        "them in English until one is chosen in Remote Settings",
                        languages=", ".join(likely))
    if questions and 2 * sum(says(catalogue.ENGLISH, key) for key in ALWAYS) <= len(ALWAYS):
        return None, tr("the remote's own words are in a language Afterglow has no translation "
                        "for; a build writes them in English")
    return None, None


class Importer:
    def __init__(self, config: reading.Config, keypad: keys.Keypad, library=None):
        self.config = config
        self.keypad = keypad
        self.library = library
        self.program = Program(config)
        self.notes: list[str] = []
        self.power_variable: dict[int, str] = {}
        self.input_variable: dict[int, tuple] = {}
        self.by_code = {code: name for code, _b, name in keypad.device_keys}
        # a key map is read in whichever language the build drew it in
        self.languages = catalogue.every_language()
        self.by_button = {}
        for words in self.languages:
            for _c, button, name in keypad.device_keys:
                key = f"key.{button}"
                said = words(key) if key in catalogue._ENGLISH else button
                self.by_button.setdefault(said, name)
                self.by_button.setdefault(button, name)
        _decode_labels(config)

    # --- the platform -----------------------------------------------------------------
    def boot_steps(self) -> list[reading.Instruction]:
        _code, routine = self.config.boot
        return self.config.routines[routine]

    def off_mode(self) -> int:
        modes = [operand & 0xFF for code, operand in self.boot_steps()
                 if code == generate.SUB and operand >> 8 == generate.MODE]
        return modes[-1] if modes else generate.OFF_MODE

    def settings(self) -> dict:
        values = {operand >> 8 & 0x0F: operand & 0xFF for code, operand in self.boot_steps()
                  if code == generate.SET_SETTING and operand >> 12 == 0xF}
        out = {}
        if 1 in values:
            out["backlight_timeout"] = str(values[1])
        out["backlight_keys"] = "flow" if values.get(3) == generate.FLOW_KEYS else "all"
        out["welcome"] = "always" if any(variable.name.startswith("TrainingWheel::")
                                         for variable in self.config.variables) else "never"
        return out

    # --- devices --------------------------------------------------------------------
    def _device_rows(self) -> list[tuple[str, int]]:
        """(name, page screen) for each row of the Devices list."""
        off = self.config.modes[self.off_mode()]
        if self.keypad.devices not in off:
            return []
        listed = self.program.shown(off[self.keypad.devices])
        if listed is None:
            return []
        rows = []
        for item in self.config.screens[listed].items:
            page = self.program.shown(item.instruction)
            if page is not None and item.label:
                rows.append((item.label, page))
        return rows

    def _sends(self, instruction) -> list[tuple]:
        return [step for step in self.program.steps(instruction) if step[0] == "send"]

    def _bank_of(self, screen: reading.Screen) -> int | None:
        banks = Counter(step[1] for instruction in [*screen.keys.values(),
                                                    *(i.instruction for i in screen.items)]
                        for step in self._sends(instruction))
        return banks.most_common(1)[0][0] if banks else None

    def _key_map_names(self, screen: reading.Screen) -> dict[str, str]:
        """{key: command} as a page's key map pictures say: "Button:" the key's name,
        "Action:" "IR: " and the command, in the configuration's own fonts."""
        shown = self.program.shown(screen.keys.get(self.keypad.map, (0, 0)))
        if shown is None or not self.config.fonts:
            return {}
        bold, regular = _reading_fonts(self.config, self.languages)
        heads = {words("keymap.button") for words in self.languages}
        sends = [words("keymap.ir", command="\0").split("\0") for words in self.languages]
        out = {}
        for item in self.config.screens[shown].items:
            if not item.bitmap:
                continue
            if reading.text_in(item.bitmap, 0, bold) not in heads:
                continue
            button = reading.text_in(item.bitmap, 1, regular)
            action = reading.text_in(item.bitmap, 3, regular)
            key = self.by_button.get(button)
            if not key or action.endswith("?"):
                continue
            for before, after in sends:
                if action.startswith(before) and action.endswith(after) and \
                        len(action) > len(before) + len(after):
                    out.setdefault(key, action[len(before):len(action) - len(after)])
                    break
        return out

    def devices(self) -> list[dict]:
        config = self.config
        rows = self._device_rows()
        self.bank_device: dict[int, int] = {}
        self.signal_name: dict[tuple[int, int], str] = {}
        out = []
        pages = []
        for name, page_number in rows:
            page = config.screens[page_number]
            bank = self._bank_of(page)
            if bank is None or bank in self.bank_device:
                continue
            self.bank_device[bank] = len(out)
            out.append({"schema": SCHEMA, "id": str(len(out) + 1), "label": name})
            pages.append((bank, page))
        for bank in range(len(config.banks)):
            if bank not in self.bank_device and config.banks[bank]:
                self.bank_device[bank] = len(out)
                out.append({"schema": SCHEMA, "id": str(len(out) + 1),
                            "label": f"Device {len(out) + 1}"})
                pages.append((bank, None))
                self.notes.append(tr("IR bank {number} has no row in the Devices list; it is "
                                     "{device}", number=bank, device=repr(out[-1]["label"])))
        for (bank, page), device in zip(pages, out):
            self._fill(device, bank, page)
        return out

    def _fill(self, device: dict, bank: int, page: reading.Screen | None) -> None:
        signals = self.config.banks[bank]
        names: dict[int, str] = {}
        rows: list[list] = []
        taken: set[str] = set()

        # Logitech wrote some signals twice: a key's, which repeats while held, and a
        # sequence's - a digit table's or an input's - its press alone
        def press_of(i: int) -> list[int]:
            press = pulses(signals[i].press)
            while press and press[0] < 0:
                press.pop(0)
            return press

        presses = {i: press_of(i) for i in range(len(signals))}
        aliases: dict[int, str] = {}

        def same(a: int, b: int) -> bool:
            if signals[a].period != signals[b].period:
                return False
            shorter = min(len(presses[a]), len(presses[b])) - 1
            return shorter >= 8 and presses[a][:shorter] == presses[b][:shorter]

        def copy_of(signal: int) -> str | None:
            return next((name for i, name in names.items() if same(i, signal)), None)

        def name_for(signal: int, wanted: str, alias: bool = False) -> str:
            if signal in names:
                return names[signal]
            if signal in aliases:
                return aliases[signal]
            if alias and copy_of(signal) is not None:
                aliases[signal] = copy_of(signal)
                return aliases[signal]
            name, n = wanted, 2
            while name in taken:
                name, n = f"{wanted} {n}", n + 1
            taken.add(name)
            names[signal] = name
            return name

        key_rows: dict[str, list] = {}
        page_rows: list[list] = []
        modes: list[str] = []
        mode_screens: dict[str, reading.Screen] = {}
        if page is not None:
            told = self._key_map_names(page)
            for code, instruction in page.keys.items():
                key = self.by_code.get(code)
                sends = self._sends(instruction)
                if key and len(sends) == 1 and sends[0][1] == bank:
                    command = name_for(sends[0][2], told.get(key, key))
                    key_rows.setdefault(command, [command, command, "00", "", []])[4].append(key)
            shown: list[list] = []
            for item in page.choices:
                sends = self._sends(item.instruction)
                if len(sends) == 1 and sends[0][1] == bank and item.label:
                    command = name_for(sends[0][2], item.label)
                    shown.append([command, item.label])
                    if command not in key_rows and all(r[0] != command for r in page_rows):
                        page_rows.append([command, command, "00", "", None])
            # the page as it was: its rows in order, under their texts - a command on a
            # key now and then shown too, or shown twice
            device["screen_buttons"] = shown
            for kind, code in (("sound", self.keypad.sound), ("picture", self.keypad.picture)):
                shown_mode = self.program.shown(page.keys[code]) if code in page.keys \
                    else None
                if shown_mode is not None:
                    modes.append(kind)
                    mode_screens[kind] = self.config.screens[shown_mode]
        # the device's keys in the order a page's key table is written in
        order = {name: n for n, (_c, _b, name) in enumerate(self.keypad.device_keys)}
        for row in sorted(key_rows.values(), key=lambda r: min(order[k] for k in r[4])):
            row[4] = row[4][0] if len(row[4]) == 1 else sorted(row[4], key=order.get)
            rows.append(row)
        rows += page_rows

        def name_of(signal: int, wanted: str) -> str:
            command = name_for(signal, wanted, alias=True)
            if all(row[0] != command for row in rows):
                rows.append([command, command, "00", "", None])
            return command

        self._power_and_inputs(device, bank, name_of)
        # its own Sound and Picture pages, row for row as Logitech laid them out; a
        # command only they send is named by its row (activity_layouts.device_buttons)
        layout_buttons = {}
        other_keys: dict[str, tuple] = {}
        for kind, screen in mode_screens.items():
            listed = []
            for item in screen.choices:
                sends = self._sends(item.instruction)
                if len(sends) == 1 and sends[0][1] == bank and item.label:
                    listed.append([item.label, name_of(sends[0][2], item.label)])
            layout_buttons[kind] = listed
            # a build gives this page the device page's keys (docs/harmony_688/platform.md)
            others = []
            for code, instruction in screen.keys.items():
                sends = self._sends(instruction)
                if code not in self.by_code or len(sends) != 1 or sends[0][1] != bank:
                    continue
                own = self._sends(page.keys[code]) if code in page.keys else []
                if len(own) != 1 or own[0][1] != bank or not (
                        own[0][2] == sends[0][2] or same(own[0][2], sends[0][2])):
                    others.append(code)
            if others:
                other_keys[kind] = (others, screen)
        # a signal nothing above sends is its own command, or the one it copies. Such
        # commands are numbered in turn, not by their place in the bank: a build puts
        # the page's commands before them in an order of its own, and keeps theirs
        unnamed = 0
        for i in range(len(signals)):
            if i not in names and i not in aliases and copy_of(i) is None:
                unnamed += 1
            self.signal_name[(bank, i)] = name_of(i, f"Signal {unnamed}")
        said = {code: button for code, button, _name in self.keypad.device_keys}
        for kind, (codes, screen) in other_keys.items():
            sent = [self._sends(screen.keys[code])[0][2] for code in codes]
            told = ", ".join(f"{said[code]} ({self.signal_name[(bank, signal)]})"
                             for code, signal in zip(codes, sent))
            self.notes.append(tr(
                "{device}: these keys sent other commands on its {kind} page than on its main "
                "page: {keys}. Afterglow builds both pages with the main page's keys; the other "
                "commands are kept with the device", device=repr(device["label"]),
                kind=kind.title(), keys=told))
        device["commands"] = rows
        definitions: dict = {}
        device["signals"] = {names[i]: portable(signals[i], names[i], self.library,
                                                definitions)
                             for i in sorted(names)}
        if definitions:
            device["portable_protocol_definitions"] = definitions
        if tuple(modes) != activity_layouts.KINDS:
            device["layouts"] = modes
        if layout_buttons:
            device["layout_buttons"] = layout_buttons

    def _power_and_inputs(self, device: dict, bank: int, name_of) -> None:
        own = [v for v in self.config.variables if v.device == device["label"]]
        if not own:
            own = [v for v in self.config.variables if v.device and any(
                step[1] == bank for h in v.handlers
                for step in self._sends(h.instruction))]
        power = next((v for v in own if v.role == "Power" and v.size == 2), None)
        gaps = []
        off_gap = None
        device["always_on"] = power is None
        if power is not None:
            for handler in power.handlers:
                sends = [s for s in self._sends(handler.instruction) if s[1] == bank]
                waits = [s for s in self.program.steps(handler.instruction)
                         if s[0] == "wait" and s[1] == bank]
                if not sends:
                    continue
                command = name_of(sends[0][2], "PowerOn" if handler.after == 0 else "PowerOff")
                if handler.after == 0:
                    device["power_on_cmd"] = command
                    tenths = self._power_wait(handler.instruction, bank)
                    if tenths is None:
                        tenths = waits[0][2] if waits else (sends[0][3] or 0)
                    device["power_delay"] = tenths * 100
                elif handler.after == 1:
                    device["power_off_cmd"] = command
                    off_gap = sends[0][3]
            if not (device.get("power_on_cmd") and device.get("power_off_cmd")):
                device["always_on"] = True
            elif device["power_on_cmd"] == device["power_off_cmd"]:
                # one command both ways is a toggle, as a project says it
                device["power_cmd"] = device.pop("power_on_cmd")
                del device["power_off_cmd"]
        if power is not None and not device["always_on"]:
            self.power_variable[power.number] = device["id"]
        selector = next((v for v in own if v.role == "Input"), None)
        if selector is not None:
            inputs = []
            for value in range(selector.size):
                handlers = [h for h in selector.handlers
                            if h.after == value and h.before in (ANY, OTHER)]
                sends = [s for h in handlers[:1] for s in self._sends(h.instruction)]
                if len(sends) != 1 or sends[0][1] != bank:
                    inputs = None
                    break
                command = name_of(sends[0][2], f"Input {value + 1}")
                gaps.append(sends[0][3])
                said = self._input_names().get((selector.number, value))
                inputs.append([said or command, command])
            if inputs:
                device["inputs"] = inputs
                self.input_variable[selector.number] = (device["id"], inputs)
            else:
                self.notes.append(tr("{device}: its inputs are switched in steps, which a project "
                                     "does not hold; they are left out",
                                     device=repr(device["label"])))
        known = [off_gap] if off_gap else [g for g in gaps if g]
        if not known:
            # a device with neither: the wait after its commands, in a sequence or on a
            # key - a key waits its device's gap up to half a second (generate.KEY_GAP);
            # a tenth is also what a key waits with no gap set
            known = [after for body in self.config.routines
                     for (code, operand), (then, wait) in zip(body, body[1:])
                     if code == generate.IR_PRESS and operand >> 8 == bank
                     and then == generate.IR_END and wait >> 8 == bank
                     and wait & 0xFF != generate.KEY_GAP
                     for after in [wait & 0xFF]]
        if not known and any(body == [(generate.IR_PRESS, operand)]
                             for body in self.config.routines
                             for (code, operand) in body[:1]
                             if code == generate.IR_PRESS and operand >> 8 == bank):
            # its keys send with no wait: a gap longer than a key waits, and nothing
            # says how much longer; the shortest Logitech sent keys so with
            known = [generate.BARE_KEY_GAP]
        if known:
            device["press_interkey"] = Counter(known).most_common(1)[0][0] * 100

    def _power_wait(self, instruction, bank: int) -> int | None:
        """The power-on delay: the waits that follow the send in the routine the handler
        calls - ours, `CALL send`, then one wait or several in a row for a long one;
        Logitech's, the signal and its wait. None if the routine is not so."""
        if instruction[0] != generate.CALL:
            return None
        body = self.config.routines[instruction[1]]
        waits = [operand & 0xFF for code, operand in body[1:]
                 if code == generate.IR_END and operand >> 8 == bank]
        if not body or body[0][0] not in (generate.CALL, generate.IR_PRESS) or not waits \
                or len(waits) != len(body) - 1:
            return None
        return sum(waits)

    def _input_names(self) -> dict[tuple[int, int], str]:
        """{(variable, value): name} as an activity's Help asks after an input - "Is the
        TV set to Hdmi 2?", Logitech's "... set to the EXT 1 input?" - whose No sets the
        variable to that value."""
        if hasattr(self, "_said"):
            return self._said
        self._said: dict[tuple[int, int], str] = {}
        for screen in self.config.screens:
            if screen.kind != generate.QUESTION or len(screen.choices) != 2:
                continue
            asked = _question(screen)
            found = next((m for m in (p.match(asked) for p in self._asking()) if m), None)
            if not found:
                continue
            state = found.group("input")
            if state.startswith("the ") and state.endswith(" input"):
                state = state[4:-6]        # Logitech's "... set to the EXT 1 input?"
            for step in self.program.steps(screen.choices[1].instruction):
                if step[0] == "set" and step[3]:
                    self._said.setdefault((step[1], step[2]), state)
        return self._said

    def _asking(self) -> list[re.Pattern]:
        """How each language's Help asks after an input, as a pattern naming the input."""
        out = []
        for words in self.languages:
            for key in ("help.is-input", "help.now-input"):
                text = words(key, device="\0D\0", input="\0I\0")
                pattern = re.escape(text).replace(re.escape("\0D\0"), "(?P<device>.+?)")
                pattern = pattern.replace(re.escape("\0I\0"), "(?P<input>.+)")
                # a soft hyphen is drawn as "-" where its word broke, else not at all
                pattern = pattern.replace(re.escape(generate.SOFT_HYPHEN), "-?")
                # a line it was wrapped onto starts with a space: read as one space
                out.append(re.compile("^" + pattern.replace(r"\ ", r"\s*") + "$"))
        return out

    # --- activities -----------------------------------------------------------------
    def _project_steps(self, steps: list[tuple], devices: list[dict]) -> list[list]:
        out = []
        for step in _chained(steps):
            if step[0] == "send" and step[1] in self.bank_device:
                did = devices[self.bank_device[step[1]]]["id"]
                out.append(["command", did, self.signal_name[(step[1], step[2])]])
            elif step[0] == "wait" and step[1] in self.bank_device:
                out.append(["delay", devices[self.bank_device[step[1]]]["id"], step[2] * 100])
            elif step[0] == "set" and not step[3] and step[1] in self.input_variable:
                did, inputs = self.input_variable[step[1]]
                if step[2] < len(inputs):
                    out.append(["input", did, inputs[step[2]][0]])
        return out

    def _activity_rows(self) -> list[tuple[str, int]]:
        listed = self.program.shown(self.config.modes[0].get(self.keypad.activities, (0, 0)))
        if listed is None:
            return []
        rows = []
        for item in self.config.screens[listed].choices:
            modes = [s[1] for s in self.program.steps(item.instruction) if s[0] == "mode"]
            if modes and item.label:
                rows.append((item.label, modes[-1]))
        return rows

    def activities(self, devices: list[dict]) -> list[dict]:
        rows = self._activity_rows()
        started = {}
        for code, types in self.keypad.activity_keys:
            instruction = self.config.modes[0].get(code)
            if instruction and instruction[0] == generate.SUB \
                    and instruction[1] >> 8 == generate.MODE:
                started.setdefault(instruction[1] & 0xFF, types[0])
        out = []
        for a, (name, mode) in enumerate(rows):
            events = self.config.modes[mode] if mode < len(self.config.modes) else {}
            activity = {"id": str(a + 1), "label": name,
                        "type": started.get(mode, GENERIC_ACTIVITY)}
            self._start(activity, events.get(generate.ENTER, (0, 0)), devices)
            leave = self._leave(events.get(generate.EXIT, (0, 0)), devices)
            if leave:
                activity["leave"] = leave
            page_number = self.program.shown(events.get(generate.RESELECT, (0, 0)))
            if page_number is not None:
                # a key the page does not answer is looked up in the mode: Logitech's
                # Sound and Picture keys are its
                page = self.config.screens[page_number]
                own = {code: instruction for code, instruction in events.items()
                       if code >= 0x80}
                self._page(activity, dataclasses.replace(page, keys={**own, **page.keys}),
                           devices, events.get(generate.ENTER, (0, 0)))
            out.append(activity)
        return out

    def _start(self, activity: dict, instruction, devices: list[dict]) -> None:
        steps = self.program.steps(instruction)
        on, off, inputs, enter = [], set(), [], []
        for step in steps:
            if step[0] == "set" and not step[3]:
                if step[1] in self.power_variable:
                    did = self.power_variable[step[1]]
                    if step[2] == 0 and did not in on:
                        on.append(did)
                    elif step[2] != 0:
                        off.add(did)
                    continue
                if step[1] in self.input_variable:
                    inputs += self._project_steps([step], devices)
                    continue
            if step[0] in ("send", "wait"):
                enter += self._project_steps([step], devices)
        activity["power_on_devices"] = on
        activity["enter"] = inputs + enter
        # a device with power its start switches neither way is left as it is
        powered = set(self.power_variable.values())
        left = [device["id"] for device in devices if device["id"] in powered
                and device["id"] not in on and device["id"] not in off]
        if left:
            activity["power_leave_devices"] = left

    def _leave(self, instruction, devices: list[dict]) -> list[list]:
        """The commands the mode's exit event sends, as the activity's steps on leaving:
        Logitech's 620 and 659 send one there, by a call or a bare IR instruction, and our
        build does as they do. A number entry stopped there is the remote's own business,
        not a step."""
        return self._project_steps([step for step in self.program.steps(instruction)
                                    if step[0] == "send"], devices)

    def off_list(self, devices: list[dict]) -> list[str] | None:
        """The devices Off switches off, as `power_off_all`; None when it is every device
        with power, which is what a project without a list gets."""
        enter = self.config.modes[self.off_mode()].get(generate.ENTER, (0, 0))
        listed = {self.power_variable[step[1]] for step in self.program.steps(enter)
                  if step[0] == "set" and not step[3] and step[2] != 0
                  and step[1] in self.power_variable}
        powered = set(self.power_variable.values())
        if not listed or listed == powered:
            return None
        return [device["id"] for device in devices if device["id"] in listed]

    def _keys(self, screen: reading.Screen, devices) -> dict[str, list]:
        out = {}
        for code, instruction in screen.keys.items():
            key = self.by_code.get(code)
            if key:
                steps = self._project_steps(self.program.steps(instruction), devices)
                if steps:
                    out[key] = steps
        return out

    def _typed_numbers(self, enter) -> dict[int, str]:
        """{value: number}: the channel each number of the number entry an activity starts
        (`3F C0` t) selects on its favorites list (`75` value), as typing it would."""
        out = {}
        for step in self.program.steps(enter):
            if step[0] != "other" or step[1][0] != generate.SET_SETTING \
                    or step[1][1] >> 8 != 0xC0:
                continue
            table = step[1][1] & 0xFF
            for number, instruction in (self.config.number_entries[table]
                                        if table < len(self.config.number_entries) else []):
                for later in self.program.steps(instruction)[::-1]:
                    if later[0] == "other" and later[1][0] == 0x75:
                        out.setdefault(later[1][1], number)
                        break
        return out

    @property
    def buttons_stay(self) -> bool:
        """Whether every item on an activity's page is a screen button: in Afterglow's
        configurations, whose favorites are on Media's list or after the buttons as
        buttons too, and in the 659's and any with a favorites list (type 10), whose
        favorites are on that list. Logitech's software for the 688, 676 and 670 put
        favorites on the page, after its single commands."""
        if self.keypad is keys.H659 or any(s.kind == generate.FAVORITES
                                           for s in self.config.screens):
            return True
        from .backend import afterglow_built
        return afterglow_built(self.config.payload) is True

    @staticmethod
    def _dialled(steps: list, by_id: dict) -> str | None:
        """What `steps` key in, when they are one device's commands only: each the digit
        its Number key gives it, else its own name ("9", "."), all joined - or None."""
        if not steps or any(step[0] != "command" for step in steps) \
                or len({step[1] for step in steps}) != 1:
            return None
        device = by_id.get(steps[0][1]) or {}
        digit = {}
        for row in device.get("commands") or []:
            slots = row[4] if isinstance(row[4], list) else [row[4]]
            for slot in slots:
                if isinstance(slot, str) and slot.startswith("Number") and slot[6:].isdigit():
                    digit.setdefault(row[0], slot[6:])
        return "".join(digit.get(step[2]) or step[2] for step in steps)

    @classmethod
    def _sub_channel(cls, steps: list, by_id: dict) -> str | None:
        """The sub-channel a favourite dials, "9.1": one device's digits with a "." or "-"
        between them, which a build sends as the device's command of that name."""
        said = cls._dialled(steps, by_id)
        return said if said and re.fullmatch(r"\d+([.-]\d+)+", said) else None

    def _channels_after_buttons(self, soft: list, control, by_id: dict) -> list:
        """On a model without Media (the 670, the 620) a build puts an activity's
        favourites after its screen buttons (activities.py): the page's last items that
        only dial a channel on the control device come back as its channel favourites,
        taken off `soft`. The build is the same either way; one dialling with a confirm
        key or a prefix stays a screen button."""
        favourites = []
        while soft and isinstance(soft[-1], dict):
            steps = soft[-1]["macro"]
            said = self._dialled(steps, by_id) if steps[0][1] == control else None
            if not said or not re.fullmatch(r"\d+([.-]\d+)*", said):
                break
            favourites.insert(0, [soft.pop()["label"], "channel", said, None])
        return favourites

    def _channel(self, item: reading.Item) -> str | None:
        """The channel an item dials and does nothing else: a 659's favourite (its list of
        an activity's screen buttons, screen type 10), Logitech's way."""
        steps = self.program.followed(item.instruction)
        if any(step[0] in ("send", "wait", "mode") for step in steps):
            return None
        return self.program.dialled(steps)

    def _page(self, activity: dict, page: reading.Screen, devices: list[dict],
              enter: reading.Instruction = (0, 0)) -> None:
        by_id = {device["id"]: device for device in devices}
        bound = self._keys(page, devices)
        single = {key: steps[0] for key, steps in bound.items()
                  if len(steps) == 1 and steps[0][0] == "command"}
        volume = Counter(single[k][1] for k in activity_layouts.VOLUME_KEYS if k in single)
        others = Counter(step[1] for key, step in single.items()
                         if key not in activity_layouts.VOLUME_KEYS)
        control = others.most_common(1)[0][0] if others else None
        activity["volume"] = volume.most_common(1)[0][0] if volume else control
        # a page whose only routed keys are volume's: that device controls it too, which
        # routes the same keys when built again
        control = control or activity["volume"]
        activity["control"] = control

        def routed(key):
            did = activity["volume"] if key in activity_layouts.VOLUME_KEYS else control
            device = by_id.get(did)
            if device is None:
                return None
            command = activity_layouts._key_commands(device).get(key)
            return ["command", did, command] if command else None

        activity["bound_keys"] = [key for key, steps in bound.items()
                                  if steps == [routed(key)]]
        activity["hard_macros"] = {key: steps for key, steps in bound.items()
                                   if key not in activity["bound_keys"]}
        soft, favourites = [], []
        stay = self.buttons_stay
        for item in page.choices:
            steps = self._project_steps(self.program.steps(item.instruction), devices)
            channel = self._sub_channel(steps, by_id) if steps else self._channel(item)
            if channel and steps and item.label:
                favourites.append([item.label, "channel", channel, None])
                continue
            if channel and item.label:
                favourites.append([item.label, "channel", channel, None])
            if not steps or not item.label:
                continue
            if stay and not (len(steps) == 1 and steps[0][0] == "command"):
                soft.append({"label": item.label, "macro": steps})
            elif len(steps) == 1 and steps[0][0] == "command" and (stay or not favourites):
                soft.append([item.label, steps[0][1], steps[0][2]])
            elif len(steps) == 1 and steps[0][0] == "command":
                favourites.append([item.label, "command", steps[0][1:], None])
            else:
                favourites.append([item.label, "macro", steps, None])
        # favourites Media lists (type 10, the 659's and a generated configuration's) are
        # all its items; else, in Logitech's for the 688, 676 and 670, they are the
        # page's from the first that is no single command
        media = self.keypad.media
        shown = self.program.shown(page.keys.get(media, (0, 0))) if media is not None \
            else None
        if shown is not None:
            favourites = []
            typed = self._typed_numbers(enter)
            for item in self.config.screens[shown].choices:
                # an item sets the list's variable, whose handlers send it (generate.py);
                # a channel's number is the one a number entry selects it by
                followed = self.program.followed(item.instruction)
                steps = self._project_steps(followed, devices)
                channel = typed.get(item.value) if steps and \
                    all(step[0] == "command" for step in steps) else None
                channel = channel or (self._sub_channel(steps, by_id) if steps
                                      else self._channel(item))
                if channel and steps:
                    if item.label:
                        favourites.append([item.label, "channel", channel, None])
                    continue
                if channel and item.label:
                    favourites.append([item.label, "channel", channel, None])
                if not steps or not item.label:
                    continue
                if len(steps) == 1 and steps[0][0] == "command":
                    favourites.append([item.label, "command", steps[0][1:], None])
                else:
                    favourites.append([item.label, "macro", steps, None])
        if stay and media is None and not favourites:
            favourites = self._channels_after_buttons(soft, control, by_id)
        activity["soft_buttons"] = soft
        if favourites:
            activity["image_buttons"] = favourites
        # its Sound and Picture pages
        layouts = {}
        for kind, code in (("sound", self.keypad.sound), ("picture", self.keypad.picture)):
            shown = self.program.shown(page.keys.get(code, (0, 0)))
            if shown is None:
                continue
            screen = self.config.screens[shown]
            buttons = []
            for item in screen.choices:
                steps = self._project_steps(self.program.steps(item.instruction), devices)
                if len(steps) == 1 and steps[0][0] == "command" and item.label:
                    buttons.append([item.label, steps[0][1], steps[0][2]])
            layouts[kind] = {"keys": self._keys(screen, devices), "buttons": buttons}
        on = activity.get("power_on_devices") or []
        activity["display"] = next(
            (b["buttons"][0][1] for b in [layouts.get("picture")] if b and b["buttons"]),
            None) or (on[0] if on else control)
        activity["layouts"] = self._stored_layouts(activity, layouts, bound, devices)
        if not activity["layouts"]:
            del activity["layouts"]

    def _stored_layouts(self, activity, layouts, bound, devices) -> dict:
        """The layouts as a project stores them: only what differs from the defaults the
        build would otherwise take (activity_layouts.resolve)."""
        stored: dict[str, dict] = {}
        for kind in ("picture", "sound"):
            default = activity_layouts.default_device(activity, kind, devices)
            if kind not in layouts:
                if default is not None:
                    stored[kind] = {"device": None}
                continue
            seen = layouts[kind]
            # the layout's device is the one whose defaults leave the least to store:
            # the default device first, then those the page sends to
            senders = Counter(step[1] for steps in seen["keys"].values() for step in steps
                              if step[0] == "command")
            senders.update(button[1] for button in seen["buttons"])
            candidates = list(dict.fromkeys([default, *(d for d, _n in senders.most_common())]))
            best = None
            for did in candidates:
                entry = self._layout_entry(activity, kind, did, default, seen, bound,
                                           stored, devices)
                size = len(entry.get("hard_macros") or {}) + len(entry.get("soft_buttons") or [])
                if best is None or size < best[0]:
                    best = (size, entry)
            if best[1]:
                stored[kind] = best[1]
        return stored

    @staticmethod
    def _layout_entry(activity, kind, did, default, seen, bound, stored, devices) -> dict:
        entry: dict = {}
        if did != default:
            entry["device"] = did
        given = dict(activity, layouts=dict(stored, **{kind: entry}))
        device = next((d for d in devices if d["id"] == did), None)
        base = activity_layouts.default_keys(given, kind, device, devices)
        macros = {}
        for key, steps in seen["keys"].items():
            if key in base:
                if base[key] != steps:
                    macros[key] = steps
            elif steps != bound.get(key):
                macros[key] = steps
        for key in base:
            if key not in seen["keys"]:
                macros[key] = []
        if macros:
            entry["hard_macros"] = macros
        if not activity_layouts.same_buttons(seen["buttons"],
                                             activity_layouts.default_buttons(kind, device)):
            entry["soft_buttons"] = seen["buttons"]
        return entry


def _faces():
    """The faces a build of ours may draw in: the scaffold's, and each theme's the owner
    has (themes.py)."""
    from ... import themes
    yield generate.default_face()
    for name in themes.names(generate.SCAFFOLD):
        try:
            yield generate.look(themes.path(generate.SCAFFOLD, name)).face
        except (OSError, ValueError):
            continue


def _our_face(config: reading.Config):
    """The face the configuration's regular font was drawn from: of `_faces`, the one
    drawing most of its Latin-1 letters - each at its own code - as it does."""
    font = config.fonts[-1] if config.fonts else {}

    def matches(face) -> int:
        count = 0
        for code, columns in font.items():
            if 0x20 < code <= 0xFF and face.glyph(chr(code)) is not None:
                try:
                    count += bytes(generate.drawing.glyph_columns(face.glyph(chr(code)))) \
                        == bytes(columns)
                except (ValueError, IndexError):
                    continue
        return count
    faces = list(_faces())
    return faces[0] if len(faces) == 1 else max(faces, key=matches)


def _decode_labels(config: reading.Config) -> None:
    """Labels as the letters they draw: a build gives a letter beyond Latin-1 a spare code
    (generate.CodePage), which its regular font draws as that letter."""
    spare = set(generate.SPARE_CODES)
    font = config.fonts[-1] if config.fonts else {}
    used = [code for code in font if code in spare]
    if not used:
        return
    face = _our_face(config)
    wanted = {font[code]: code for code in used}
    # a letter in a spare code is none of Latin-1's, which keep their own codes. Letters
    # drawn alike (Cyrillic к and Latin ĸ, Cyrillic е and Greek ε) are told apart by the
    # rest: the alphabet most of the build's other letters are in, else the more common
    BLOCKS = ((0x100, 0x17F), (0x400, 0x4FF), (0x370, 0x3FF), (0x180, 0x24F))

    def block(point: int) -> int:
        return next((n for n, (low, high) in enumerate(BLOCKS) if low <= point <= high),
                    len(BLOCKS))
    alike: dict[int, list[int]] = {}
    for point in sorted((p for p in face.index if p > 0xFF), key=lambda p: (block(p), p)):
        try:
            columns = generate.drawing.glyph_columns(face.glyph(chr(point)))
        except (ValueError, IndexError):
            continue
        code = wanted.get(bytes(columns))
        if code is not None:
            alike.setdefault(code, []).append(point)
    sure = [{block(p) for p in points} for points in alike.values()]
    counts = Counter(next(iter(blocks)) for blocks in sure if len(blocks) == 1)
    table = {}
    for code, points in alike.items():
        table[code] = chr(min(points, key=lambda p: (-counts[block(p)], block(p), p)))
    for screen in config.screens:
        for item in screen.items:
            if item.label:
                item.label = item.label.translate(table)
    for weight, glyphs in enumerate(config.fonts):
        for code, char in table.items():
            if code in glyphs:
                glyphs[ord(char)] = glyphs.pop(code)


def _reading_fonts(config: reading.Config, languages) -> tuple[dict, dict]:
    """The bold and regular glyphs to read a picture with: the configuration's, and for
    one of ours the letters of every language's words, which its pictures may draw though
    no label does."""
    bold, regular = dict(config.fonts[0]), dict(config.fonts[-1])
    letters = {char for words in languages for message in catalogue.MESSAGES
               for char in words(message.context, **{name: "" for name in ("device",
                                                                         "input", "command")})
               if ord(char) > 0xFF}
    if not letters:
        return bold, regular
    face = _our_face(config)
    # in the bold the configuration has: ours, or the one our builds drew before it
    before = any(bold.get(code) == smeared(columns) != emboldened(chr(code), columns)
                 for code, columns in regular.items())
    for char in letters:
        try:
            columns = generate._columns(face, char, False)
            drawn = generate._columns(face, char, True)
        except (ValueError, IndexError):
            continue
        if columns is not None:
            regular.setdefault(ord(char), columns)
            bold.setdefault(ord(char), smeared(columns) if before else drawn)
    return bold, regular


def read_project(payload: bytes, keypad: keys.Keypad = keys.H688, library=None
                 ) -> tuple[dict, list[str]]:
    """The project a configuration holds, and notes on what it could not."""
    config = reading.read(payload)
    importer = Importer(config, keypad, library)
    devices = importer.devices()
    if not devices:
        raise Problem(say("import.no_devices"), "no Devices row and no IR bank")
    activities = importer.activities(devices)
    settings = importer.settings()
    language, unknown = drawn_language(config, importer.languages)
    if language:
        settings["locale"] = language
    if unknown:
        importer.notes.append(unknown)
    project = {"devices": devices, "activities": activities, "assets": [],
               "settings": settings}
    off = importer.off_list(devices)
    if off is not None:
        project["power_off_all"] = off
    return project, importer.notes
