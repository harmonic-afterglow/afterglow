"""An 890's or 895's configuration in the 880's form, for this backend's readers.

`as_arch8` lays the same structures out as the 880's container has them. What only
architecture 10 has goes where a reader of the 880's finds it: a part several drawings call
is written into each of them, and a line of letters at a place of its own into the drawing
that writes it. The image is for reading alone and never sent to a remote.

Two things the 880's form has are missing here and made up for:

- **The names of the variables.** Architecture 10 gives each a number instead, and the ones
  of a device all have that device's: with what they do, and the name on the device's own
  screen, that says what the 880's names say (`_named`).
- **The codes of a device behind the wireless extender.** An entry of the extender's table is
  a short list of the 880's own instructions, which the extender runs: "send command 27 of
  device 1", with the codes in its memory and not in this file. Such a device is laid out
  with commands that stand for them, and `read_project` says so of each.

Format reference: docs/harmony_880/arch10.md
"""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path

from ...i18n import tr, trn
from ... import ir_signal
from . import activity_index, arch10, container, gspm, importing, keys, reading, states
from .linking import CALL, Image, Node, link

# the 880's section by the kind of structure both have
SAME = {section: kind for section, kind in container.SECTIONS.items()
        if kind in arch10.SECTION_OF}
CALLS_WITHIN = 8                 # a part that calls a part: none does in the files seen


SEND_TO_EXTENDER = 0x6E
SENDS, WAITS = 0x7D, 0x7C
NATIVE = importing.NATIVE
# what stands for a code the extender has: a mark of its own length, and a space
STAND_IN_PERIOD, STAND_IN_US = 26316, 1000


def read_project(payload: bytes, keypad: keys.Keypad,
                 logos: Path | None = None) -> tuple[dict, list[str]]:
    """The project of an architecture 10 configuration, and the notes for its owner."""
    view = _View(arch10.read(payload))
    image = reading.Image(view.image({}), keypad)
    project, notes = importing.read_project(
        view.image(_named(image, view.devices_of())), keypad, logos)
    # neither remote has the assistant's screens, whatever the 880's reader makes of that
    project["settings"].pop("remote_assistant", None)
    return project, view.extender_said(project) + notes


def as_arch8(payload: bytes, names: dict[int, str] | None = None) -> bytes:
    """A whole architecture 10 image in the 880's form, its variables called ``names``."""
    return _View(arch10.read(payload)).image(names or {})


def _named(image: reading.Image, device_of: dict[int, int]) -> dict[int, str]:
    """The variables' names as the 880 has them. ``device_of`` is the number each variable
    has for its device: nothing for the platform's, 0 for one that is no device's."""
    entered: Counter = Counter()
    for context in image.contexts:
        for row in context["rows"]:
            if row["key_code"] == activity_index.ENTER:
                entered.update({step[1] for step in image.row(row)
                                if step[0] == reading.WRITE})
    out = {}
    runs = [variable for variable, device in device_of.items() if not device and entered[variable]]
    if runs:
        activity = max(runs, key=lambda variable: entered[variable])
        out[activity] = f"CurrentActivityState_{image.engine[activity]['limit'] + 1}"
    rows, title = image.device_rows(), {}
    for screen, lines in rows.items():
        for device, _count in image.sent_by(screen).most_common(1):
            title.setdefault(device, image.title(screen) or reading.join(lines, words=True))
    groups = defaultdict(list)
    for variable, device in device_of.items():
        if device:
            groups[device].append(variable)
    used: set[str] = set()
    for place, variables in enumerate(groups.values(), start=1):
        sends = Counter(device for variable in variables for device in
                        [states.variable_device(image.engine[variable], image)]
                        if device is not None)
        name = title.get(sends.most_common(1)[0][0]) if sends else None
        label = (name or f"Device {place}").replace(" ", "_")
        label = f"{label}_{place}" if label in used else label
        used.add(label)
        for variable, what in _parts(image, variables, entered).items():
            out[variable] = f"{label}_{what}_{image.engine[variable]['limit'] + 1}"
    return out


def _parts(image: reading.Image, variables: list[int], entered: Counter) -> dict[int, str]:
    """What each of one device's variables holds. Its power goes between off and on alone,
    and turning it on waits for the device; its input is what most activities set of the
    rest. On every 880, 885, 880 Pro, 785 and 720 held, which name theirs, this says what
    the name does but for one variable of one value."""
    def changes(variable):
        return image.engine[variable]["transitions"]

    def waits(variable):
        return any(step[0] == reading.WAIT for item in changes(variable) if item["to"] == 1
                   for step in image.atom(item["operand"], item["category"]))
    power = sorted((variable for variable in variables if image.engine[variable]["limit"] == 1
                    and {(item["from"], item["to"]) for item in changes(variable)}
                    <= {(0, 1), (1, 0)}),
                   key=lambda variable: (not waits(variable), -entered[variable], variable))[:1]
    rest = sorted((variable for variable in variables if variable not in power),
                  key=lambda variable: (-entered[variable], -len(changes(variable)), variable))
    return {**{variable: "Power" for variable in power},
            **{variable: "Input" if not place else f"State{place}"
               for place, variable in enumerate(rest)}}


def _instructions(block: container.Block):
    """The instructions a structure of architecture 10 has: what each works on, and which
    it is."""
    fields = block.fields
    for atom in fields.get("atoms", ()):
        yield atom
    for *_tag, low, high, opcode in fields["rows"] if block.kind.endswith("bindings") else ():
        yield low | high << 8, opcode
    for *_change, operand, opcode in fields.get("transitions", ()):
        yield operand, opcode
    if "instruction" in fields:
        yield fields["instruction"]
    for item in fields.get("instructions", ()):
        if item["opcode"] == "atom":
            yield item["operand"], item["category"]


class _View:
    def __init__(self, layout: container.Layout):
        self.layout = layout
        self.nodes: dict[tuple[int, str], Node] = {}
        self.lists: Node | None = None
        self.entries = [self._block(target - arch10.ENTRY_LEAD, "extender entry").fields
                        for target in layout.of("extender table")[0].fields["targets"]]
        # the extender's devices follow the ones the remote sends to itself
        table = layout.of("device table")[0].fields["targets"]
        behind: dict[int, set[int]] = defaultdict(set)
        self.unused: set[int] = set()
        sent = {operand for block in layout.blocks.values()
                for operand, opcode in _instructions(block) if opcode == SEND_TO_EXTENDER}
        for number, entry in enumerate(self.entries):
            for operand, opcode in entry["codes"]:
                if opcode == SENDS and number not in sent:
                    self.unused.add(operand)
                elif opcode in (SENDS, WAITS):
                    behind[operand >> 8].update([operand & 0xFF] if opcode == SENDS else [])
        self.unused -= {device << 8 | command for device, commands in behind.items()
                        for command in commands}
        self.behind = {device: (len(table) + place, sorted(commands))
                       for place, (device, commands) in enumerate(sorted(behind.items()))}
        self.made: dict[tuple, int] = {}

    def _block(self, start: int, kind: str) -> container.Block:
        block = self.layout.blocks.get((start, kind))
        if block is None:
            raise ValueError(f"the {kind} at {start:#x} does not read as one")
        return block

    def devices_of(self) -> dict[int, int]:
        """The number each variable has for its device, but for the platform's own."""
        table = self.layout.of("variables")[0].fields["targets"]
        numbers = [self._block(target, "variable").fields["id"] for target in table]
        return {variable: number for variable, number in enumerate(numbers) if number >= 0}

    def extender_said(self, project: dict) -> list[str]:
        """Give each command that stands for one of the extender's what it is, and say so."""
        own = {place: (device, commands) for device, (place, commands) in self.behind.items()}
        labels = []
        for device in project["devices"]:
            place = (device.get("native") or {}).get(NATIVE, {}).get("device_index")
            if place not in own:
                continue
            number, commands = own[place]
            labels.append(device["label"])
            for name, signal in device["signals"].items():
                command = signal["native"][NATIVE]["command_id"] & 0xFF
                device["signals"][name] = ir_signal.backend_opaque(
                    {NATIVE: {"extender": {"device": number, "command": commands[command]}}},
                    name=name)
            for timing in ("inter_device_delay", "hold_presilence", "press_interkey",
                           "hold_interkey"):
                device.pop(timing, None)
        if not self.entries:
            return []
        kept = sum(opcode not in (SENDS, WAITS) for entry in self.entries
                   for _operand, opcode in entry["codes"])
        out = [tr("{devices}: controlled through the wireless extender, which Afterglow cannot "
                  "send to yet - the codes are in the extender, not in this file. The names and the "
                  "keys are kept. To use such a device from Afterglow, give it infrared codes: "
                  "look them up or learn them",
                  devices=", ".join(labels) or tr("some devices"))]
        if self.unused:
            out.append(trn("{n} more command the extender has for them was left out: no key, "
                           "page or activity of this file uses it, so it does not say what it is",
                           "{n} more commands the extender has for them were left out: no key, "
                           "page or activity of this file uses them, so it does not say what "
                           "they are",
                           len(self.unused)))
        if kept:
            out.append(trn("{n} step that changes a power or an input the extender keeps was "
                           "left out: this file does not say what it sends",
                           "{n} steps that change a power or an input the extender keeps were "
                           "left out: this file does not say what they send",
                           kept))
        return out

    def image(self, names: dict[int, str]) -> bytes:
        self.nodes, self.made = {}, {}
        header = self.layout.of("header")[0]
        places = header.fields["sections"]
        sections = {section: self._node(places[arch10.SECTION_OF[kind]], kind)
                    for section, kind in SAME.items()}
        self.lists = sections[11]
        sections[5].fields["targets"] += [self._stand_ins(place, commands) for place, commands
                                          in self.behind.values()]
        sections[0] = named(names)
        sections[2] = Node("log area", {"records": 0, "start": 0, "end": 0})
        top = Node("header", {"constant": gspm.HEADER_CONSTANT, "sections": [
            sections.get(number) for number in range(gspm.SECTION_COUNT)]})
        every = self._node(header.start + arch10.HEADER_SIZE, "bindings")
        every.after = top
        top.fields["keys"] = every
        for node in list(self.nodes.values()):
            self._sent_on(node)
        return link(Image(), top)

    # --- the extender's commands

    def _stand_ins(self, place: int, commands: list[int]) -> Node:
        """A device behind the extender as the 880 has one, a code that is no other's in
        the place of each it knows."""
        return Node("command table", {"targets": [Node("command", {
            "lead": 0, "period": STAND_IN_PERIOD, "half": STAND_IN_PERIOD // 2, "groups": [[
                Node("waveform", {"words": [0x8000 | STAND_IN_US + number,
                                            STAND_IN_US + place, 0]}), None, None]]})
            for number in range(len(commands))]})

    def _sent_on(self, node: Node) -> None:
        """Whatever a structure sends to the extender, as what the extender does with it."""
        fields, kind = node.fields, node.kind
        if kind == "bindings":
            fields["rows"] = [(*tag, self._atom(atom)) for *tag, atom in fields["rows"]]
        elif kind == "actions":
            fields["atoms"] = [self._atom(atom) for atom in fields["atoms"]]
        elif kind == "timer":
            fields["instruction"] = self._atom(fields["instruction"])
        elif kind == "variable":
            fields["transitions"] = [(*pair, self._atom(atom))
                                     for *pair, atom in fields["transitions"]]
        elif kind == "program":
            for item in fields["instructions"]:
                if item["opcode"] == "atom":
                    item["operand"], item["category"] = self._atom(
                        (item["operand"], item["category"]))

    def _atom(self, atom: tuple[int, int]) -> tuple[int, int]:
        operand, opcode = atom
        if opcode != SEND_TO_EXTENDER or operand >= len(self.entries):
            return atom
        steps = []
        for value, what in self.entries[operand]["codes"]:
            if what == SENDS:
                place, commands = self.behind[value >> 8]
                steps.append(self._list(((place << 8 | commands.index(value & 0xFF), SENDS),
                                         (place << 8, WAITS))))
            elif what == WAITS:
                steps.append((self.behind[value >> 8][0] << 8 | value & 0xFF, WAITS))
        return steps[0] if len(steps) == 1 else self._list(tuple(steps)) if steps else (0, 0)

    def _list(self, atoms: tuple) -> tuple[int, int]:
        """A call to an action list that does ``atoms``."""
        if atoms not in self.made:
            self.made[atoms] = len(self.lists.fields["targets"])
            self.lists.fields["targets"].append(Node("actions", {"atoms": list(atoms)}))
        return self.made[atoms], CALL

    def _node(self, start: int | None, kind: str) -> Node | None:
        """The block at ``start`` as the 880 has it, with all it leads to."""
        if start is None:
            return None
        waiting = [self._made(start, kind)]
        first = waiting[0][0]
        while waiting:
            node, block = waiting.pop()
            if block is None:
                continue

            def to(target, what):
                if target is None:
                    return None
                made = self._made(target, what)
                waiting.append(made)
                return made[0]
            self._fill(node, block, to)
        return first

    def _made(self, start: int, kind: str) -> tuple[Node, container.Block | None]:
        """The node for a structure, and the structure if it is still to be filled in."""
        if (start, kind) in self.nodes:
            return self.nodes[(start, kind)], None
        block = self._block(start, kind)
        node = self.nodes[(start, kind)] = Node(kind, {})
        return node, block

    def _fill(self, node: Node, block: container.Block, to) -> None:
        fields, kind = dict(block.fields), block.kind
        leads_to = container.LEADS_TO.get(kind)
        if kind == "command table":
            fields["targets"] = [to(target - 7, "command") for target in fields["targets"]]
        elif leads_to:
            fields["targets"] = [to(target, leads_to) for target in fields["targets"]]
        if kind == "command":
            fields["groups"] = [[to(part, "waveform") for part in group]
                                for group in fields["groups"]]
        elif kind == "screen":
            keys = to(fields["bindings"], "bindings")
            fields["bindings"] = keys
            # a screen's own drawing stands behind its keys, and nothing points at it
            behind = block.fields["bindings"] \
                + self.layout.blocks[(block.fields["bindings"], "bindings")].size
            if (behind, "program") in self.layout.blocks:
                own = to(behind, "program")
                if own.after is None:
                    own.after = keys
                    fields["drawing"] = own
        elif kind == "page":
            fields["bindings"] = to(fields["bindings"], "bindings")
            fields["program"] = to(fields["program"], "program")
        elif kind == "bindings":
            fields["rows"] = [(*tag, (low | high << 8, opcode))
                              for *tag, low, high, opcode in fields["rows"]]
        elif kind == "value map":
            fields["cases"] = [(value, to(target, "program"))
                               for value, target in fields["cases"]]
            fields["ranges"] = [(low, high, to(target, "program"))
                                for low, high, target in fields["ranges"]]
        elif kind == "program":
            fields["instructions"] = [self._drawn(item, to) for item
                                      in self._whole(fields["instructions"])]
        elif kind == "variables":
            wide = sum(target.fields["width"] == 2 if target.fields else
                       self.layout.blocks[(place, "variable")].fields["width"] == 2
                       for target, place in zip(fields["targets"], block.fields["targets"]))
            narrow = len(fields["targets"]) - wide
            fields.update(narrow=narrow, wide=wide, again=narrow)
        elif kind == "variable":
            fields["transitions"] = [(source, target, (operand, opcode)) for
                                     _zero, source, target, operand, opcode
                                     in fields["transitions"]]
        elif kind == "parameters" and "places" in fields:
            fields = {"values": [place & 0xFFFF for place in fields["places"]]}
        node.fields.update(fields)

    def _whole(self, items: list[dict], within: int = CALLS_WITHIN) -> list[dict]:
        """A drawing's instructions with what it calls in their place."""
        out = []
        for item in items:
            if item["opcode"] == "call" and within:
                part = self.layout.blocks[(item["target"], "program")]
                out += self._whole(part.fields["instructions"], within - 1)
            elif item["opcode"] != "return":
                out.append(item)
        return out

    def _drawn(self, item: dict, to) -> dict:
        item = {name: value for name, value in item.items() if name != "offset"}
        kind = item["opcode"]
        if kind == "jump":
            item["target"] = to(item["target"], "program")
        elif kind in ("bitmap", "picture_region"):
            item["target"] = to(item["target"], "picture")
        elif kind == "text":
            glyphs = self.layout.blocks[(item["target"], "letters")].fields["glyphs"]
            item = {"opcode": "inline_text", "x": item["x"], "y": item["y"],
                    "glyphs": glyphs.hex()}
        elif kind == "switch":
            item["cases"] = [(value, to(target, "program")) for value, target in item["cases"]]
            item["ranges"] = [(low, high, to(target, "program"))
                              for low, high, target in item["ranges"]]
        return item


def named(names: dict[int, str]) -> Node:
    """The 880's name table with ``names`` of variables."""
    records = [(1, number, name.encode("cp1252", "replace").hex())
               for number, name in sorted(names.items())]
    size = 7 + sum(7 + len(raw) // 2 for _kind, _number, raw in records)
    return Node("names", {"records": records, "declared": size - 2})
