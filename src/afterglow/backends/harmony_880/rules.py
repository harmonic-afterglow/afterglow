"""The firmware's rules for an 880's image, held against a whole one before a build is
handed out and before any file is written to a remote.

The application checks a configuration's cookie, markers and checksum and then runs it: a
wrong one that is well formed still runs, or hangs before it answers on USB. So what the
firmware takes for granted is checked here instead - that every number an instruction holds
is a place that exists, that no list of instructions overruns the queue it is run from, that
the variables fit their block of memory, and that the event that holds the transmitter is
answered.

Every one of Logitech's own configurations held here passes. What the firmware does was
read in it by Danny Bloemendaal's harmony-explorations (MIT licence).

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

from . import arch10, container, gspm

FLASH_END = 0x1D0000             # the write stops before it; the log is behind
MOST_BYTES = FLASH_END - gspm.BASE
VARIABLE_BYTES = 64
FIRMWARE_VARIABLES, FIRMWARE_SCREENS, FIRMWARE_PROGRAMS = 18, 34, 4
PLATFORM_CONTEXTS = 7
QUEUE = 40                       # instructions the action queue holds
MOST_WAIT = 100                  # one wait instruction's tenths of a second
PARAMETER_LENGTHS = {0: 1, 1: 6, 2: 1, 4: 6, 5: 14, 6: 14, 7: 1, 8: 2}
EVERY_FROM = (0xFFFE, 0xFFFD)
SEND_EVENT = 0x2D                # the transmitter waits until this event is answered
ACKNOWLEDGE = (0xFFFA, 0x07)
ALWAYS_THERE = 1                 # the context whose keys work on every screen
EMPTY_SECTIONS = (8, 19)
SCREEN = (128, 160)

SEND, WAIT, SHOW, CALL, DRAW, MAP = 0x7D, 0x7C, 0x7E, 0x7F, 0x73, 0x72
TESTS = (0x70, 0x71)
RUNS, NEXT_ROW = 1, 0x80         # a picture in runs, and the run that ends a row
STORE = 0x80
# the bands of an instruction whose operand's high byte says what it does
BANDS = {0x3F: (0xF0, 0xE0, 0xD0), 0x0F: (0xF0, 0xE0, 0xD0, 0xC0, 0xB0, 0xA0, 0x80, 0x70)}
POWER_DOWN = (0xFFF6, 0x07)
CONTEXT, START, STOP = 0xFF, 0xEB, 0xEA
VARIABLE_BANDS = (0xEC, 0xED, 0xEE, 0xEF, 0xF0, 0xF1, 0xF2)
PAGE = 0xF7                      # shows the page the accumulator holds, with its low byte 0x76
KNOWN_1F = {*range(0xE7, 0xF7), CONTEXT, 0xFE, 0xFD, 0xFC, 0xFB}


class Refused(ValueError):
    """An image the firmware's rules do not allow; the message lists what breaks them."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        more = len(problems) - 8
        super().__init__("the configuration breaks the remote's rules:\n"
                         + "\n".join(f"  - {problem}" for problem in problems[:8])
                         + (f"\n  - and {more} more" if more > 0 else ""))


def check(payload: bytes) -> None:
    """Refuse an image that breaks a rule, or do nothing."""
    problems = broken(payload)
    if problems:
        raise Refused(problems)


def broken(payload: bytes) -> list[str]:
    """Every rule an image breaks, said plainly."""
    if arch10.is_one(payload):
        from . import arch10_rules
        return arch10_rules.Check(payload).run()
    return Check(payload).run()


class Check:
    """One image held against the rules. What differs in another architecture's remotes is
    named here, for arch10_rules.py to say."""

    most_bytes = MOST_BYTES
    # the least of each: the firmware knows the first ones by number
    least = (("screens", 6, FIRMWARE_SCREENS), ("programs", 12, FIRMWARE_PROGRAMS),
             ("contexts", 10, PLATFORM_CONTEXTS + 1), ("variables", 14, FIRMWARE_VARIABLES + 1))
    parameter_lengths = PARAMETER_LENGTHS
    lowest_control = 0xF6        # `07`: 0xFF down to here, in the operand's low byte
    # what sends waits until its event is answered
    acknowledged = {SEND_EVENT: ACKNOWLEDGE}

    def __init__(self, payload: bytes):
        self.payload, self.layout = payload, container.read(payload)
        self.problems: dict[str, None] = {}      # each said once, in the order found
        self.tables = {section: self._targets(section) for section in container.SECTIONS}
        self.lists = self.tables[11]
        self._peaks: dict[tuple[int, int], int] = {}
        self._around: set[tuple[int, int]] = set()

    def _targets(self, section: int) -> list:
        block = self._section(section)
        return list(block.fields.get("targets") or ()) if block else []

    def _section(self, section: int):
        header = self.layout.blocks.get((0, "header"))
        at = header.fields["sections"][section] if header else None
        return self.layout.blocks.get((at, container.SECTIONS[section])) if at else None

    def _at(self, offset, kind: str) -> dict:
        block = self.layout.blocks.get((offset, kind))
        return block.fields if block else {}

    def say(self, problem: str) -> None:
        self.problems[problem] = None

    # ---

    def run(self) -> list[str]:
        if len(self.payload) > self.most_bytes:
            self.say(f"it is {len(self.payload):,} bytes and the remote holds "
                     f"{self.most_bytes:,}")
        for kind, count in sorted(self.layout.refused.items()):
            self.say(f"{count} {kind} structure(s) do not read as one")
        if self.layout.unread:
            self.say(f"{self.layout.unread_bytes} byte(s) belong to no structure")
        self._sections()
        self._variables()
        for number, target in enumerate(self.lists):
            for atom in self._at(target, "actions").get("atoms", ()):
                self._instruction(atom, f"action list {number}")
        for section, kind in ((13, "timer"), (17, "number sender")):
            for number, target in enumerate(self.tables[section]):
                fields = self._at(target, kind)
                for atom in ([fields["instruction"]] if "instruction" in fields
                             else fields.get("instructions", ())):
                    self._instruction(atom, f"{kind} {number}")
        for number, target in enumerate(self.tables[10]):
            rows = self._keys(target, f"context {number}")
            self._answers(rows, f"context {number}", must=number == ALWAYS_THERE)
        self._keys(container.HEADER_SIZE, "the keys of every screen")
        for number, target in enumerate(self.tables[6]):
            self._screen(number, target)
        self._programs()
        self._queue()
        self._commands()
        return list(self.problems)

    def _sections(self) -> None:
        for section, kind in container.SECTIONS.items():
            if section not in EMPTY_SECTIONS and self._section(section) is None:
                self.say(f"it has no {kind}")
        self._opening()
        for name, section, least in self.least:
            if len(self.tables[section]) < least:
                self.say(f"it has {len(self.tables[section])} {name}; the firmware uses {least}")
        parameters = [self._at(target, "parameters").get("values", ())
                      for target in self.tables[16]]
        for number, length in self.parameter_lengths.items():
            if number >= len(parameters) or len(parameters[number]) != length:
                self.say(f"parameter group {number} does not hold {length} value(s)")
        events = self._section(4)
        if events:
            for screen in (events.fields["fallback"], *(row[1] for row in events.fields["rows"])):
                self._place(6, screen, "the event map", "screen")

    def _opening(self) -> None:
        opening = self._section(9)
        if opening and len(opening.fields["atoms"]) != 1:
            self.say("the list it opens with is not one instruction")
        elif opening and self._runs(opening.fields["atoms"][0], POWER_DOWN):
            self.say("the list it opens with switches the remote off")

    def _memory(self, taken: int) -> None:
        if taken > VARIABLE_BYTES:
            self.say(f"its variables take {taken} bytes of memory and the remote has "
                     f"{VARIABLE_BYTES}")

    def _variables(self) -> None:
        block = self._section(14)
        if block is None:
            return
        narrow = block.fields["narrow"]
        self._memory(narrow + 2 * block.fields["wide"])
        for number, target in enumerate(self.tables[14]):
            fields, where = self._at(target, "variable"), f"variable {number}"
            if not fields:
                continue
            most = self._most_held(number, narrow)
            if not fields["first"] <= most or not fields["highest"] <= most:
                self.say(f"{where} holds more than its memory")
            if fields["after_count"]:              # the count's high byte: it runs away
                self.say(f"{where} says it has more changes than it lists")
            for _zero, source, to, operand, opcode in fields["transitions"]:
                if to not in (*range(fields["highest"] + 1), *EVERY_FROM) \
                        or source not in (*range(fields["highest"] + 1), *EVERY_FROM):
                    self.say(f"{where} changes from {source} to {to}, which it never does")
                self._instruction((operand, opcode), where)

    def _most_held(self, number: int, narrow: int) -> int:
        """The most a variable's memory holds: the last one's has two bytes."""
        return 0xFF if number < narrow else 0xFFFF

    # --- instructions

    def _place(self, section: int, number: int, where: str, what: str) -> None:
        if not 0 <= number < len(self.tables[section]) or self.tables[section][number] is None:
            self.say(f"{where} names {what} {number}, and there is none")

    def _instruction(self, atom: tuple[int, int], where: str) -> None:
        operand, opcode = atom
        high, low = operand >> 8, operand & 0xFF
        if opcode >= STORE:
            self._place(14, opcode - STORE, where, "variable")
        elif opcode == CALL:
            self._place(11, operand, where, "action list")
        elif opcode == SHOW:
            self._place(6, operand, where, "screen")
        elif opcode == DRAW:
            self._place(12, operand, where, "program")
        elif opcode == MAP:
            self._place(15, high, where, "value map")
            self._place(14, low, where, "variable")
        elif opcode in TESTS:
            self._place(14, low, where, "variable")
        elif opcode in (SEND, WAIT):
            self._place(5, high, where, "device")
            if opcode == WAIT and low > MOST_WAIT:
                self.say(f"{where} waits {low} tenths of a second at once")
            table = self._at(self.tables[5][high], "command table") \
                if opcode == SEND and high < len(self.tables[5]) else None
            if table is not None and low >= len(table.get("targets", ())):
                self.say(f"{where} sends command {low} of device {high}, and there is none")
        elif opcode == 0x1F:
            if high not in KNOWN_1F and operand != PAGE << 8 | 0x76:
                self.say(f"{where} has an instruction 1F {operand:04X} the firmware has not")
            elif high == CONTEXT:
                self._place(10, low, where, "context")
            elif high in (START, STOP):
                self._place(13, low, where, "timer")
            elif high in VARIABLE_BANDS:
                self._place(14, low, where, "variable")
            elif high in (0xF3, 0xF4):
                self._place(17, low, where, "number sender")
        elif opcode in BANDS:
            if high & 0xF0 not in BANDS[opcode]:
                self.say(f"{where} has an instruction {opcode:02X} {operand:04X} the firmware "
                         "has not")
        elif opcode == 0x07:
            if low < self.lowest_control:
                self.say(f"{where} has an instruction 07 {operand:04X} the firmware has not")
        elif not (opcode == 0 and operand == 0) and not 0x74 <= opcode <= 0x7B:
            self.say(f"{where} has an instruction {opcode:02X} the firmware has not")

    def _keys(self, offset, where: str) -> list[tuple]:
        """A list of keys, checked; its rows as ``(tags, instruction)``."""
        rows = [(tuple(tag), (low | high << 8, opcode)) for *tag, low, high, opcode
                in self._at(offset, "bindings").get("rows", ())]
        for tags, atom in rows:
            self._instruction(atom, f"{where}, key {'/'.join(f'{tag:02X}' for tag in tags)}")
        if len({tags for tags, _atom in rows}) != len(rows):
            self.say(f"{where} binds one key twice")
        return rows

    def _answers(self, rows: list[tuple], where: str, must: bool = False) -> None:
        """What binds the transmitter's event has to answer it; the context that is always
        there has to, for the screens that do not bind it."""
        for event, answer in self.acknowledged.items():
            bound = [atom for tags, atom in rows if tags[-1] == event]
            if (bound or must) and not any(self._runs(atom, answer) for atom in bound):
                self.say(f"{where} does not answer the event that holds the transmitter")

    # --- screens

    def _screen(self, number: int, offset) -> None:
        fields, where = self._at(offset, "screen"), f"screen {number}"
        if not fields:
            self.say(f"{where} is missing")
            return
        rows = self._keys(fields["bindings"], where)
        if not fields["targets"]:
            self.say(f"{where} has no page")
        self._answers(rows, where)
        for page, target in enumerate(fields["targets"]):
            self._keys(self._at(target, "page").get("bindings"), f"{where} page {page}")

    def _runs(self, atom: tuple[int, int], wanted: tuple[int, int], depth: int = 8) -> bool:
        """Whether an instruction comes to ``wanted``, through lists and programs."""
        if atom == wanted:
            return True
        operand, opcode = atom
        if not depth:
            return False
        if opcode == CALL and operand < len(self.lists):
            return any(self._runs(step, wanted, depth - 1) for step
                       in self._at(self.lists[operand], "actions").get("atoms", ()))
        if opcode == DRAW and operand < len(self.tables[12]):
            return self._draws(self.tables[12][operand], wanted, depth - 1)
        return False

    def _draws(self, offset, wanted, depth: int) -> bool:
        for item in self._at(offset, "program").get("instructions", ()):
            targets = [item["target"]] if item["opcode"] == "jump" else [
                row[-1] for row in (*item["cases"], *item["ranges"])] \
                if item["opcode"] == "switch" else ()
            if item["opcode"] == "atom" and self._runs(
                    (item["operand"], item["category"]), wanted, depth):
                return True
            if depth and any(self._draws(target, wanted, depth - 1) for target in targets):
                return True
        return False

    def _programs(self) -> None:
        """What every drawing program draws: inside the screen, and with letters its font
        has."""
        fonts = [self._at(target, "font") for target in self.tables[7]]
        starts = self._program_starts()
        for start in sorted(starts):
            where = f"the drawing at {start:#x}"
            for item in self._at(start, "program").get("instructions", ()):
                kind = item["opcode"]
                if kind == "atom":
                    self._instruction((item["operand"], item["category"]), where)
                elif kind == "switch":
                    self._place(14, item["selector"], where, "variable")
                elif kind == "attribute" and item["value"] >= len(fonts):
                    self.say(f"{where} writes in font {item['value']}, and there is none")
                elif kind in ("rectangle", "invert", "picture_region", "bitmap"):
                    size = self._at(item["target"], "picture") if kind == "bitmap" else item
                    if size and (item["x"] + size["width"] > SCREEN[0]
                                 or item["y"] + size["height"] > SCREEN[1]):
                        self.say(f"{where} draws past the edge of the screen")
        self._letters(fonts)
        for font in fonts:
            for target in font.get("targets", ()):
                glyph = self._at(target, "glyph") if target is not None else None
                if glyph:
                    self._covers(glyph["runs"], glyph["width"], font["height"],
                                 f"the letter at {target:#x}")
        for (start, kind), block in self.layout.blocks.items():
            if kind == "picture" and block.fields["mode"] == RUNS:
                self._covers(block.fields["pixels"], block.fields["width"],
                             block.fields["height"], f"the picture at {start:#x}")

    def _covers(self, runs: bytes, width: int, height: int, what: str) -> None:
        """A run-coded drawing is as many full rows as it is high: the firmware draws what
        the runs say, wherever they lead."""
        rows, across, at = 0, 0, 0
        while runs[at]:
            run, at = runs[at], at + 1
            if run == NEXT_ROW:
                if across != width:
                    break
                rows, across = rows + 1, 0
            else:
                across += run & 0x7F
                at += 0 if run & 0x80 else 2 * run
        if runs[at] or across != width or rows + 1 != height:
            self.say(f"{what} is not the size it says")

    def _program_starts(self) -> set[int]:
        return {start for start, kind in self.layout.blocks if kind == "program"}

    def _letters(self, fonts: list[dict]) -> None:
        """Every text is in glyphs its font has. A program its jump or switch leads to goes
        on in the font it was entered with."""
        entered = {(target, None) for (_start, kind), block in self.layout.blocks.items()
                   if kind == "page" for target in (block.fields["program"],)}
        entered |= {(target, None) for target in self.tables[12] if target is not None}
        waiting, seen = list(entered), set()
        while waiting:
            start, font = state = waiting.pop()
            if state in seen:
                continue
            seen.add(state)
            for item in self._at(start, "program").get("instructions", ()):
                if item["opcode"] == "attribute":
                    font = item["value"]
                elif item["opcode"] == "inline_text" and font is not None and font < len(fonts):
                    have = fonts[font].get("targets", ())
                    first = fonts[font].get("first", 0)
                    for code in bytes.fromhex(item["glyphs"]):
                        if not 0 <= code - first < len(have) or have[code - first] is None:
                            self.say(f"the drawing at {start:#x} writes letter {code}, which "
                                     f"font {font} has not")
                elif item["opcode"] == "jump":
                    waiting.append((item["target"], font))
                elif item["opcode"] == "switch":
                    waiting += [(row[-1], font) for row in (*item["cases"], *item["ranges"])]

    # --- the queue

    def _queue(self) -> None:
        """How full running each list makes the action queue: all of a list goes to its
        head at once, and what an instruction of it runs goes in front of the rest."""
        for number in range(len(self.lists)):
            peak = self._peak((number, CALL), ())
            if peak > QUEUE:
                self.say(f"action list {number} needs {peak} places in the queue, which has "
                         f"{QUEUE}")

    def _peak(self, atom: tuple[int, int], running: tuple) -> int:
        """The most places an instruction takes, itself or what it runs. A variable set to
        the value it has does nothing, so two that follow each other come to an end; a list
        that runs itself with none set on the way does not."""
        operand, opcode = atom
        if opcode != CALL and opcode < STORE:
            return 1
        if atom in self._peaks:
            return self._peaks[atom]
        if atom in running:
            chain = running[running.index(atom):]
            if all(step[1] == CALL for step in chain):
                self.say(f"action list {operand} runs itself")
            self._around.add(atom)
            return 1
        within = (*running, atom)
        if opcode == CALL:
            most = self._peak_of_list(operand, within)
        else:
            fields = self._at(self.tables[14][opcode - STORE], "variable") \
                if opcode - STORE < len(self.tables[14]) else {}
            most = max((self._peak((low, high), within) for _zero, _from, to, low, high
                        in fields.get("transitions", ()) if to == operand), default=1)
        self._around.discard(atom)
        if not self._around:                # what was cut short holds for this chain only
            self._peaks[atom] = most
        return most

    def _peak_of_list(self, number: int, running: tuple) -> int:
        atoms = [atom for atom in self._at(self.lists[number], "actions").get("atoms", ())
                 if atom != (0, 0)] if number < len(self.lists) else []
        most = len(atoms)
        for place, atom in enumerate(atoms):
            most = max(most, len(atoms) - place - 1 + self._peak(atom, running))
        return most

    # --- infrared

    def _commands(self) -> None:
        for (start, kind), block in self.layout.blocks.items():
            if kind != "command":
                continue
            fields = block.fields
            if not fields["period"] or fields["half"] != fields["period"] // 2:
                self.say(f"the command at {start:#x} has no carrier")
            for press, _hold, _release in fields["groups"]:
                words = self._at(press, "waveform").get("words", ()) if press else ()
                if not any(word & 0x8000 for word in words):
                    self.say(f"the command at {start:#x} sends nothing")
                elif words[-2] & 0x8000:
                    self.say(f"the command at {start:#x} ends on a mark: what follows it is "
                             "sent only when it repeats")
