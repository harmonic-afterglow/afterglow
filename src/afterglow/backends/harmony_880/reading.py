"""One 880 configuration's parts, read once: its objects, variables, screens and text,
and what running each of them does.

Everything is followed through to what it does on the remote: send a command, wait
before a device's next send, write a variable, show a screen, start an activity. A part
that cannot be read is read as having nothing in it, and named in ``unreadable``.

Format reference: docs/harmony_880/image.md, docs/harmony_one/README.md
"""
from __future__ import annotations

import re
import struct
from collections import Counter
from functools import cached_property

from . import (
    activity_index, bitmap, command_index, gspm, keys, labels, named_index, type_icons,
    ui_index)

SEND, WAIT, WRITE, MODE, CONTEXT, SET = "send", "wait", "write", "mode", "context", "set"
OBJECT, COMMAND, DEVICE_OR_WAIT, ENTER_MODE = 0x7F, 0x7D, 0x7C, 0x7E
# a number into the accumulator or a byte register, and the `1F` bands that hand each to
# the number sender
LOAD_NUMBER, DIAL, DIAL_BYTE, SELECT_CONTEXT = 0x7A, 0xF3, 0xF5, 0xFF
PLATFORM_CONTEXTS = 7            # the first ones, the same in every configuration
SILENT = (0xFFFF, 0x07)          # the next write fires no transition
TESTS = (0x70, 0x71)
# a transition from any value, and one from any other value than the new one
CHANGED = 0xFFFD
ANY = (activity_index.ANY_STATE, CHANGED)

# A page is a title over its cells, two columns of rows (keys.Keypad), each label beside
# the key that presses it. A row's one line, or the two lines of a longer label, sit in its
# height; how far down depends on the label face.
TITLE_XY = (3, 10)
CELLS_TOP, RIGHT_COLUMN_X, CELLS_BOTTOM = 20, 64, 148

SCREEN_SIZE = (128, 160)

ONE_LINE = 58                    # the widest name on one line of a cell, in any file seen
CUT = ".."
# a name written as one word, with a capital inside it: "InputAux", "InputHdmi"
ONE_WORD = re.compile(r"[A-Z][a-z0-9]*[A-Z][A-Za-z0-9]*")


def number_senders(payload: bytes) -> list[dict]:
    """Section 17: how a favourite's number becomes digit codes, one record per device
    that takes a number (docs/harmony_880/image.md, "Number senders"), as Danny Bloe's
    harmony-explorations has it. A zero instruction is none."""
    start, end = gspm.section_ranges(payload)[17]
    count = payload[start]
    if start + 1 + 3 * count > end:
        raise ValueError("section 17's pointers run past its end")

    def instruction(at):
        operand, opcode = struct.unpack_from("<HB", payload, at)
        return None if not (operand or opcode) else (operand, opcode)

    def pointer(at):
        return int.from_bytes(payload[at:at + 3], "little") - gspm.BASE
    out = []
    for index in range(count):
        at = pointer(start + 1 + 3 * index)
        if not 0 <= at <= len(payload) - 23:
            raise ValueError(f"number sender {index} lies outside the image")
        tables = []
        for field in (14, 17, 20):
            table = pointer(at + field)
            if not 0 <= table <= len(payload) - 30:
                raise ValueError(f"number sender {index}'s digit table lies outside the image")
            tables.append([instruction(table + 3 * digit) for digit in range(10)])
        out.append({"flags": payload[at], "base": int.from_bytes(payload[at + 1:at + 4], "little"),
                    "minimum": payload[at + 4], "first": instruction(at + 5),
                    "last": instruction(at + 8), "prefix": instruction(at + 11),
                    "tables": tables})
    return out


def join(lines: list[str], words: bool = False) -> str:
    """A label's lines as the name they were split from. Logitech's builder breaks a long
    command name where its words meet, without a space: "Power" over "Toggle" is
    PowerToggle, "InputAux" over "2" InputAux2; two words all in capitals were two, "LAMP"
    over "ON/OFF". With ``words`` - a device's or an
    activity's name - each line is words: "Listen" over "to CD" is "Listen to CD". A build
    of ours keeps a space that belongs to a name at the end of a line (typeset.py)."""
    spaced = any(line.strip() and line != line.strip() for line in lines)
    words = words or spaced and len(lines) > 1
    lines = [line.strip() for line in lines if line.strip()]
    if words:
        return " ".join(lines)
    out = ""
    for line in lines:
        run_on = " " not in out + line and out[-1:].isalnum() and (
            line[:1].isupper() and not (out.isupper() and line[1:].isupper())
            or line.isdigit() and ONE_WORD.fullmatch(out))
        out += line if not out or run_on else " " + line
    return out


def cell_lines(items: list[dict], cells, height: int, ours: bool = False) -> list[str]:
    """The text a page of rows of ``height`` draws in any of ``cells``, top line first. A
    name is broken where it is too wide for one line, so two lines that would have fitted
    in one had a space between them: it is kept at the end of the first (``join``). In a
    build of ours the lines say it themselves."""
    found = [item for item in items if CELLS_TOP <= item["y"] < CELLS_BOTTOM
             and 2 * ((item["y"] - CELLS_TOP) // height)
             + (item["x"] >= RIGHT_COLUMN_X) in cells]
    found.sort(key=lambda item: item["y"])
    lines = [item["text"] for item in found]
    if not ours and len(lines) == 2 and 0 < sum(item["width"] for item in found) <= ONE_LINE:
        lines[0] += " "
    return lines


def two_labels(items: list[dict], cell: int, height: int) -> bool:
    """Whether the two cells of ``cell``'s row have a label each, not one across: then a
    line of the one is as high as a line of the other."""
    lines = [{item["y"] for item in items if cell_lines([item], (place,), height)}
             for place in (cell, cell ^ 1)]
    return bool(lines[0] & lines[1])


def same_name(shown: str, name: str) -> bool:
    """Whether ``shown``, perhaps cut short with ".." to fit, is ``name``. A name read
    from a variable has "_" where the household's had a space."""
    shown, name = (" ".join(text.replace("_", " ").split()) for text in (shown, name))
    if not shown.endswith(CUT):
        return shown == name
    return len(shown) > len(CUT) and name.startswith(shown.removesuffix(CUT))


class Image:
    """One configuration's parts and its remote's ``keypad`` (keys.SKINS)."""

    def __init__(self, payload: bytes, keypad: keys.Keypad):
        self.payload, self.keypad = payload, keypad
        self.unreadable: list[str] = []

        def part(name, read, empty):
            try:
                return read(payload)
            except (ValueError, IndexError, KeyError, struct.error) as exc:
                self.unreadable.append(f"{name}: {exc}")
                return empty
        self.objects = part("action lists", command_index.objects, [])
        self.engine = part("state variables", activity_index.engine_records, [])
        records = part("names", lambda data: named_index.inspect(data)["records"], [])
        # one with an accented letter is in the one-byte code of the remote's own text
        self.names = {record["id"]: record["name"]
                      or bytes.fromhex(record["raw_name"]).decode("cp1252", "replace")
                      for record in records if record.get("type") == 1}
        self.screens = part("screens", ui_index.screen_slots, [])
        self.text = part("text", labels.Text, None) or labels.Text.empty()
        self.contexts = part("contexts", activity_index.contexts, [])
        self.number_senders = part("number senders", number_senders, [])
        self._texts: dict[int, list[dict]] = {}
        # the variable that holds which activity runs
        self.activity = next((variable for variable, record in enumerate(self.engine)
                              if self.names.get(record["property_id"], "")
                              .startswith("CurrentActivityState")), None)
        # The variables a favourite writes: writing one dials its channel, which its
        # transitions do through the number sender or digit by digit. Neither is a state
        # a project says.
        self.channel_variables = {
            index for index, record in enumerate(self.engine)
            if re.search(r"_(Discrete)?Channel_\d+$",
                         self.names.get(record["property_id"], ""))
            or any(item["category"] == OBJECT and self._dials(item["operand"])
                   for item in record["transitions"])}

    # --- what an object does

    def steps(self, index: int, depth: int = 12) -> list[tuple]:
        """What running object ``index`` always does, its nested objects followed:
        ``(SEND, command id, ms)``, the time its device then waits, ``(WAIT, device,
        ms)``, ``(WRITE, variable, value)``, ``(MODE, screen)``, ``(CONTEXT, ordinal)``.
        An instruction a test guards is left out."""
        if depth < 0 or not 0 <= index < len(self.objects):
            return []
        atoms = self.objects[index]["atoms"]
        # a command's object: the command, and what its device waits after it
        command = next((operand for operand, opcode in atoms if opcode == COMMAND), None)
        if command is not None:
            return [(SEND, command, 100 * next((operand & 0xFF for operand, opcode in atoms
                                                if opcode == DEVICE_OR_WAIT), 0))]
        out: list[tuple] = []
        number, silent, guarded = 0, False, False
        for operand, opcode in atoms:
            if guarded or opcode in TESTS:
                guarded = not guarded
                continue
            if (operand, opcode) == SILENT:
                silent = True
                continue
            if opcode == LOAD_NUMBER:
                number = operand
            if opcode == 0x1F and operand >> 8 in (DIAL, DIAL_BYTE):
                out += self.dial(number, operand & 0xFF, depth)
            elif silent and opcode >= 0x80:      # a silent write fires no transition
                out.append((WRITE, opcode & 0x7F, operand))
            else:
                out += self.atom(operand, opcode, depth)
            silent = False
        return out

    def atom(self, operand: int, opcode: int, depth: int = 12) -> list[tuple]:
        """What one instruction does."""
        if opcode == OBJECT:
            return self.steps(operand, depth - 1)
        if opcode == DEVICE_OR_WAIT:
            return [(WAIT, operand >> 8, (operand & 0xFF) * 100)]
        if opcode == ENTER_MODE:
            return [(MODE, operand)]
        if opcode == 0x1F and operand >> 8 == SELECT_CONTEXT:
            return [(CONTEXT, operand & 0xFF)]
        if opcode < 0x80:
            return []
        variable, out = opcode & 0x7F, [(WRITE, opcode & 0x7F, operand)]
        if variable in self.channel_variables and variable < len(self.engine):
            # a favourite's channel: writing the variable dials it
            for item in self.engine[variable]["transitions"]:
                if item["to"] == operand and item["category"] == OBJECT:
                    return out + self.steps(item["operand"], depth - 1)
        return out

    def row(self, entry: dict) -> list[tuple]:
        """What a key does, where a page or a context binds it."""
        return self.atom(entry["operand"], entry["category"])

    def _dials(self, index: int, depth: int = 6) -> bool:
        """Whether object ``index`` runs the number sender, itself or in what it calls."""
        if depth < 0 or not 0 <= index < len(self.objects):
            return False
        return any((opcode == 0x1F and operand >> 8 in (DIAL, DIAL_BYTE))
                   or (opcode == OBJECT and self._dials(operand, depth - 1))
                   for operand, opcode in self.objects[index]["atoms"])

    def dial(self, value: int, record: int, depth: int = 12) -> list[tuple]:
        """What the number sender sends for ``value`` with record ``record``: the first
        instruction, the prefix once the number is long enough, a digit table per place
        - the first digit of several the first table, the last the last, the rest the
        middle one - and the last instruction."""
        if not 0 <= record < len(self.number_senders):
            return []
        sender = self.number_senders[record]
        number = value + sender["base"]
        digits = str(number).zfill(sender["minimum"])
        flags = sender["flags"]
        atoms = [sender["first"]]
        if number >= (100 if flags & 4 else 10 if flags & 2 else 10000):
            atoms.append(sender["prefix"])
        for place, digit in enumerate(digits):
            table = 2 if place == len(digits) - 1 else 0 if place == 0 else 1
            atoms.append(sender["tables"][table][int(digit)])
        atoms.append(sender["last"])
        return [step for atom in atoms if atom is not None for step in self.atom(*atom, depth)]

    def screens_shown(self, entry: dict) -> list[int]:
        """Every screen a key's action may open, in order: what a test guards counts too,
        whichever way it falls."""
        out, seen = [], set()

        def follow(operand, opcode):
            if opcode == ENTER_MODE and operand < len(self.screens):
                out.append(operand)
            elif opcode == OBJECT and operand < len(self.objects) and operand not in seen:
                seen.add(operand)
                for atom in self.objects[operand]["atoms"]:
                    follow(*atom)
        follow(entry["operand"], entry["category"])
        return list(dict.fromkeys(out))

    # --- what a page shows

    def page_text(self, program: int) -> list[dict]:
        """The text a page's program draws, in drawing order (labels.screen_text)."""
        if program not in self._texts:
            try:
                self._texts[program] = labels.screen_text(self.payload, program, self.text)
            except ValueError as exc:
                self.unreadable.append(f"a page at {program:#x}: {exc}")
                self._texts[program] = []
        return self._texts[program]

    def pictures(self, slot: dict) -> list[tuple[int, int, int]]:
        """The pictures a page's own program draws, in order: ``(x, y, offset)``."""
        try:
            items = ui_index.drawing_program(self.payload, slot["program_offset"])
        except ValueError:
            return []
        return [(item["x"], item["y"], item["target"]) for item in items["instructions"]
                if item["opcode"] == "bitmap"]

    def logo(self, slot: dict, cell: int) -> list[list[tuple]] | None:
        """The picture a favourite's cell shows in place of a name, as rows of RGBA
        pixels: drawn in the cell before the line that parts it from the next."""
        room = self.keypad.row_height
        left, top = cell % 2 * RIGHT_COLUMN_X, CELLS_TOP + 4 + cell // 2 * room
        drawn = [offset for x, y, offset in self.pictures(slot)
                 if left <= x < left + RIGHT_COLUMN_X and top <= y < top + room]
        if len(drawn) < 2:
            return None
        try:
            rows = bitmap.decode(self.payload, drawn[0])["rows"]
        except ValueError:
            return None
        return [[(0, 0, 0, 0) if pixel is None else (*pixel, 255) for pixel in row]
                for row in rows]

    def picture_size(self, offset: int) -> tuple[int, int]:
        return struct.unpack_from("<HH", self.payload, offset + 1)

    def picture(self, offset: int) -> tuple[bytes, list[list]]:
        """A picture as it is stored, and its rows of colours."""
        read = bitmap.decode(self.payload, offset)
        return self.payload[offset:offset + read["size"]], read["rows"]

    def icon(self, slot: dict, cell: int) -> str | None:
        """The picture behind a cell's name, by its sum (type_icons.py); None for a cell
        with only the line below it."""
        room = self.keypad.row_height
        left, top = cell % 2 * RIGHT_COLUMN_X, CELLS_TOP + cell // 2 * room
        for x, y, offset in self.pictures(slot):
            width, height = self.picture_size(offset)
            if not (top <= y < top + room and height <= room):
                continue
            if x != left and not left <= x < x + width <= left + RIGHT_COLUMN_X:
                continue
            body, rows = self.picture(offset)
            if sum(any(pixel is not None for pixel in row) for row in rows) \
                    > type_icons.LINE_ROWS:
                return type_icons.digest(body)
        return None

    def title(self, screen: int) -> str | None:
        """A screen's title: what its first page draws at the title's place."""
        for slot in self.screens[screen]["slots"][:1]:
            for item in self.page_text(slot["program_offset"]):
                if (item["x"], item["y"]) == TITLE_XY and item["text"]:
                    return item["text"]
        return None

    def buttons(self, screen: int) -> list[tuple[int, dict, list[str]]]:
        """A screen's buttons, page by page and cell by cell: ``(cell, entry, the
        label's lines)`` each. A row across the page, which both its keys press, is one
        button."""
        return [button for slot in self.screens[screen]["slots"]
                for button in self.page_buttons(slot)]

    def places(self, screen: int) -> list[tuple[dict, list[str]] | None]:
        """A screen's buttons in their places, ``(entry, the label's lines)`` each, with
        None for one the owner left empty. A screen with a row across it has no place to
        leave: its buttons only follow one another."""
        slots = self.screens[screen]["slots"]
        cells = self.keypad.cells
        pages = [self.page_buttons(slot) for slot in slots]
        keyed = sum(entry["key_code"] in cells for slot in slots
                    for entry in slot["entries"])
        across = keyed != sum(map(len, pages))
        out: list = []
        for page, buttons in enumerate(pages):
            for cell, entry, lines in buttons:
                if not across:
                    out += [None] * (page * len(cells) + cell - len(out))
                out.append((entry, lines))
        return out

    def page_buttons(self, slot: dict) -> list[tuple[int, dict, list[str]]]:
        """One page's buttons, as ``buttons`` gives them."""
        out = []
        items = self.page_text(slot["program_offset"])
        cells, height = self.keypad.cells, self.keypad.row_height
        placed = {cells[entry["key_code"]]: entry for entry in slot["entries"]
                  if entry["key_code"] in cells}
        for cell, entry in sorted(placed.items()):
            beside = placed.get(cell ^ 1)
            spans = beside is not None and self.row(entry) == self.row(beside) \
                and not two_labels(items, cell, height)
            if spans and cell & 1:
                continue
            out.append((cell, entry, cell_lines(items, (cell, cell ^ 1) if spans
                                                else (cell,), height, self.text.ours)))
        return out

    def shown_by(self, entry: dict) -> int | None:
        """The screen a key opens, when it opens one and sends nothing."""
        steps = self.row(entry)
        modes = [step[1] for step in steps if step[0] == MODE]
        if len(modes) != 1 or any(step[0] == SEND for step in steps):
            return None
        return modes[0] if 0 <= modes[0] < len(self.screens) else None

    # --- the devices' own screens

    @cached_property
    def off(self) -> dict | None:
        """Off's context: the one after the platform's that starts no activity."""
        return next((context for context in self.contexts
                     if context["ordinal"] >= PLATFORM_CONTEXTS and not any(
                         step[0] == WRITE and step[1] == self.activity
                         for row in context["rows"] for step in self.row(row))), None)

    def device_rows(self) -> dict[int, list[str]]:
        """Each device's own screen and its row's label, by screen, in the order of the
        Devices list with the most rows, Off's before an activity's. Logitech draws a list
        for each activity, with the devices it uses first, one for Off, whose context
        starts no activity, and one nothing opens; the Devices key opens them all."""
        lists: list[dict[int, list[str]]] = []
        opened = dict.fromkeys(
            self.shown_by(row) for entries in (
                *(context["rows"] for context in sorted(
                    self.contexts, key=lambda context: context is not self.off)),
                *(screen["header_entries"] for screen in self.screens))
            for row in entries if row["key_code"] == self.keypad.by_name("Device"))
        for screen in opened:
            if screen is not None:
                rows = {}
                for _cell, entry, lines in self.buttons(screen):
                    target = self.shown_by(entry)
                    if target is not None:
                        rows.setdefault(target, lines)
                lists.append(rows)
        out = dict(max(lists, key=len, default={}))
        for rows in lists:
            for target, lines in rows.items():
                out.setdefault(target, lines)
        return out

    def sent_by(self, screen: int) -> Counter:
        """How many of a screen's keys and buttons send to each device."""
        entries = self.screens[screen]["header_entries"] + [
            entry for slot in self.screens[screen]["slots"] for entry in slot["entries"]]
        return Counter(device for entry in entries for device in
                       {step[1] >> 8 for step in self.row(entry) if step[0] == SEND})

    def device_count(self) -> int:
        """How many devices section 5 holds commands of."""
        return self.payload[gspm.section_ranges(self.payload)[5][0]]
