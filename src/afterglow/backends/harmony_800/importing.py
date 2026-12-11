"""A Harmony 800 image read back: its objects, screens, text and switch tables, for
checking what a build wrote, and the power and input fields a device's state declares.

A project is never read back from an 800's image here: the image carries the project it
was built from (mark.py), which is what an import of one reads. The reader of the image
itself stays for the tests that look at what a build drew and wired.

Format reference: docs/harmony_one/reading.md
"""

from __future__ import annotations

import struct

from . import activity_index, command_index, gspm, labels, named_index, ui_index

SEND, WAIT, WRITE, MODE, CONTEXT, SWITCH = "send", "wait", "write", "mode", "context", "switch"
OBJECT, COMMAND, DEVICE_OR_WAIT, ENTER_MODE = 0x7F, 0x7D, 0x7C, 0x7E
TESTS = (0x70, 0x71)


class Image:
    """One image's parts, read once: its objects, variables, screens and text."""

    def __init__(self, payload: bytes):
        self.payload = payload
        # A part that cannot be read is read as having nothing in it, and named: the
        # rest of the image still says what it can.
        self.unreadable: list[str] = []

        def part(name, read, empty):
            try:
                return read(payload)
            except (ValueError, IndexError, KeyError, struct.error) as exc:
                self.unreadable.append(f"{name}: {exc}")
                return empty
        self.objects = part("objects", command_index.objects, [])
        self.engine = part("state variables", activity_index.engine_records, [])
        records = part("names", lambda data: named_index.inspect(data)["records"], [])
        self.names = {record["id"]: record["name"] for record in records
                      if record.get("type") == 1 and record.get("name")}
        self.screens = part("screens", ui_index.screen_slots, [])
        self.text = part("text", labels.Text, None) or labels.Text.empty()
        self.groups = part("switch tables", switch_tables, [])
        self.templates = part("touch templates", ui_index.touch_templates, {})
        self.contexts = part("contexts", activity_index.contexts, [])

    def steps(self, index: int, depth: int = 12) -> list[tuple]:
        """What running object ``index`` always does, its nested objects followed:
        ``(send, command id, repeats)``, ``(wait, device, ms)``, ``(write, variable,
        value)``, ``(mode, ordinal)``, ``(context, ordinal)``, ``(switch, operand)``.
        An instruction a test guards is left out."""
        if depth < 0 or not 0 <= index < len(self.objects):
            return []
        atoms = self.objects[index]["atoms"]
        # a command object: the command, and its device with a repeat count
        if any(opcode == COMMAND for _operand, opcode in atoms):
            command = next(operand for operand, opcode in atoms if opcode == COMMAND)
            repeats = next((operand & 0xFF for operand, opcode in atoms
                            if opcode == DEVICE_OR_WAIT), 1)
            return [(SEND, command, repeats)]
        out = []
        guarded = False
        for operand, opcode in atoms:
            # a test decides whether the next instruction runs: what it guards is not
            # something the object always does
            if guarded:
                guarded = False
                continue
            if opcode in TESTS:
                guarded = True
                continue
            out += self.atom(operand, opcode, depth)
        return out

    def row(self, entry: dict) -> list[tuple]:
        """What a key register's or a context's row does: its own instruction, which is
        most often an object to run."""
        return self.atom(entry["operand"], entry["category"])

    def atom(self, operand: int, opcode: int, depth: int = 12) -> list[tuple]:
        if opcode == OBJECT:
            return self.steps(operand, depth - 1)
        if opcode == DEVICE_OR_WAIT:
            return [(WAIT, operand >> 8, (operand & 0xFF) * 100)]
        if opcode >= 0x80:
            return [(WRITE, opcode & 0x7F, operand)]
        if opcode == ENTER_MODE:
            return [(MODE, operand)]
        if opcode == 0x1F and operand >> 8 == 0xFF:
            return [(CONTEXT, operand & 0xFF)]
        if opcode == 0x72:
            return [(SWITCH, operand)]
        return []

    def switch_targets(self, group: int) -> dict[int, list[int]]:
        """What a section-15 switch table opens for each value it switches on: the screens
        its case's drawing block enters, by value."""
        out = {}
        for value, block in self.groups[group]["cases"] if group < len(self.groups) else ():
            try:
                instructions = ui_index.drawing_program(self.payload, block)["instructions"]
            except ValueError:
                continue
            out[value] = [item["operand"] for item in instructions
                          if item["opcode"] == "atom" and item["category"] == ENTER_MODE]
        return out

    def page_text(self, program: int) -> list[dict]:
        try:
            return labels.screen_text(self.payload, program, self.text)
        except ValueError:
            return []

    def join(self, lines: list[str]) -> str:
        """A label's lines as the name they were split from."""
        out = ""
        for line in lines:
            if not out:
                out = line
            elif (self.text.logitech and out[-1:].isalnum() and line[:1].isupper()
                  and " " not in line):
                out += line
            else:
                out += " " + line
        return out


def switch_tables(payload: bytes) -> list[dict]:
    """Section 15's switch tables: ``{cases: [(value, block)], ranges: [(low, high,
    block)]}``, in table order, as a `0x72` instruction numbers them."""
    start, end = gspm.section_ranges(payload)[15]
    count = payload[start]
    out = []
    for index in range(count):
        at = int.from_bytes(payload[start + 1 + 3 * index:start + 4 + 3 * index],
                            "little") - gspm.BASE
        if not 0 <= at < len(payload) - 2:
            out.append({"cases": [], "ranges": []})
            continue
        cases, cursor = [], at + 2
        for _case in range(payload[at + 1]):
            value = struct.unpack_from("<H", payload, cursor)[0]
            block = int.from_bytes(payload[cursor + 2:cursor + 5], "little") - gspm.BASE
            cases.append((value, block))
            cursor += 5
        ranges = []
        for _range in range(payload[cursor]):
            low, high = struct.unpack_from("<HH", payload, cursor + 1)
            block = int.from_bytes(payload[cursor + 5:cursor + 8], "little") - gspm.BASE
            ranges.append((low, high, block))
            cursor += 7
        out.append({"cases": cases, "ranges": ranges})
    return out


def _kept(names: dict[int, str], command: int, missing: list | None) -> bool:
    """Whether a command a power or input transition sends has a name. The reader leaves
    some records out - a silent press, a record it cannot read, one shared with another
    device - and indexing them raised KeyError, which failed the whole import; the step
    is left out instead, and counted in ``missing`` for a note."""
    if command in names:
        return True
    if missing is not None:
        missing.append(command)
    return False


def _state_fields(state: dict, names: dict[int, str], missing: list | None = None) -> dict:
    """A device's power and inputs in the project's fields (generate.device_states reads
    them back). A command the reader left out is left out here too (``_kept``)."""
    out = {}
    if state.get("interkey_ms") is not None:
        out["press_interkey"] = state["interkey_ms"]
    power = state.get("power")
    if power:
        if power["on"] == power["off"]:
            if _kept(names, power["on"], missing):
                out["power_cmd"] = names[power["on"]]
        else:
            if _kept(names, power["on"], missing):
                out["power_on_cmd"] = names[power["on"]]
            if _kept(names, power["off"], missing):
                out["power_off_cmd"] = names[power["off"]]
        out["power_delay"] = power["delay_ms"]
        if power.get("off_steps"):
            out["power_off_steps"] = [names[command] for command in power["off_steps"]
                                      if _kept(names, command, missing)]
    inputs = state.get("inputs")
    if inputs and "direct" in inputs:
        out["inputs"] = []
        for value, chosen in enumerate(inputs["direct"]):
            if chosen is None:
                out["inputs"].append([f"Input {value + 1}"])
            elif isinstance(chosen, list):
                # a sequence, as the project's inputs take one: commands, waits and the
                # device's other states set
                out["inputs"].append([f"Input {value + 1}",
                                      _project_steps(chosen, names, missing)])
            elif not _kept(names, chosen, missing):
                out["inputs"].append([f"Input {value + 1}"])
            else:
                out["inputs"].append([names[chosen].removesuffix(" (press)"), names[chosen]])
        if inputs.get("delay_ms"):
            out["input_delay"] = inputs["delay_ms"]
        if inputs.get("online"):
            out["online_inputs"] = [out["inputs"][value][0] for value in inputs["online"]]
            out["app_power_delay"] = inputs["app_delay_ms"]
    elif inputs and _kept(names, inputs["next"], missing):
        out["input_cycle"] = {"next": names[inputs["next"]], "delay_ms": inputs["delay_ms"],
                              "values": [f"Input {value + 1}"
                                         for value in range(inputs["count"])]}
        if inputs.get("previous") is not None and _kept(names, inputs["previous"], missing):
            out["input_cycle"]["previous"] = names[inputs["previous"]]
        for key in ("start", "finish"):
            if inputs.get(key):
                out["input_cycle"][key] = [names[code] for code in inputs[key]
                                           if _kept(names, code, missing)]
    # the device's other states, as Logitech's database declares them (corpus_provider,
    # `_archive_states`): values, a route to each, or the steps to the next
    control = []
    for other in state.get("control") or []:
        entry = {"id": other["id"],
                 "values": [str(value + 1) for value in range(other["count"])]}
        if other.get("select"):
            entry["select"] = {str(value + 1): {"steps": _project_steps(steps, names, missing)}
                               for value, steps in sorted(other["select"].items())}
        if other.get("next"):
            entry["next"] = _project_steps(other["next"], names, missing)
        control.append(entry)
    if control:
        out["control_states"] = control
    return out


def _project_steps(steps, names: dict[int, str], missing: list | None = None) -> list:
    """Steps as a project's device-local ones: a command's name, ``{"delay_ms"}``, and
    ``{"set", "to"}`` for another of the device's states, its values named 1 upwards."""
    out = []
    for step in steps:
        if step[0] == SEND:
            if _kept(names, step[1], missing):
                out.append(names[step[1]])
        elif step[0] == WAIT:
            out.append({"delay_ms": step[1]})
        else:
            out.append({"set": step[1], "to": str(step[2] + 1)})
    return out


# --- activities

