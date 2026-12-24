"""A project's devices as an 880 holds them: each command's infrared records, and each
device's power, input and other states with what changing them sends.

A command is up to two records, as Logitech's are. One repeats while its key is held. One
is sent once, with a silence in front that keeps it off the code before - the device's
delay between devices - and is what every sequence sends, and what a command that must not
repeat sends from its key.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ...i18n import tr
from ... import ir_protocol, limits
from . import ir_lowering
from .linking import Image, Node, Number

SEND, WAIT = 0x7D, 0x7C
NATIVE = "harmony-880"           # as a signal read from one of these remotes says
SHORTEST = 1                     # a code's length in milliseconds with no repeat in it
SILENT = (0xFFFF, 0x07)          # the next write fires no transition
# what the device editor shows for a device that does not say (gui/device_timing.py)
POWER_DELAY, INTER_DEVICE_DELAY = 1500, 500
HELD_LEAD_IN = 50                # the silence before a code that repeats, in milliseconds
PLAIN_WAIT = 100                 # what a code waits when its device does not say
LONGEST_WAIT = 100               # one wait instruction's most tenths of a second
FROM_ANY = 0xFFFE
FROM_OTHER = 0xFFFD              # any value but the new one: choosing it again sends nothing
MOST_COMMANDS = 0x100


def protocol_library(project: dict, library=None):
    """The protocols a project's devices are lowered with: whatever is installed, and
    each catalogue device's own (`portable_protocol_definitions`)."""
    inline: dict = {}
    for device in project.get("devices") or []:
        for name, definition in (device.get("portable_protocol_definitions") or {}).items():
            if inline.setdefault(name, definition) != definition:
                raise ValueError(f"two devices define protocol {name!r} differently")
    if not inline:
        return library
    installed = dict(library) if isinstance(library, dict) else ir_protocol.catalog(library)
    for name, definition in inline.items():
        if installed.get(name, definition) != definition:
            raise ValueError(f"a device's protocol {name!r} conflicts with the installed "
                             "definition")
    return {**installed, **inline}


@dataclass
class Device:
    """One device as the build knows it: its lowered commands are made as they are used."""
    index: int
    spec: dict
    label: str
    power: dict | None = None
    inputs: dict | None = None
    states: list[dict] = field(default_factory=list)
    records: list[Node] = field(default_factory=list)
    variables: dict = field(default_factory=dict)

    @property
    def lead_in(self) -> int:
        delay = self.spec.get("inter_device_delay")
        return INTER_DEVICE_DELAY if delay is None else delay

    @property
    def gap(self) -> int:
        """The device's delay between keys, in milliseconds."""
        wait = self.spec.get("press_interkey")
        return PLAIN_WAIT if wait is None else int(wait)

    @property
    def held_lead_in(self) -> int:
        lead_in = self.spec.get("hold_presilence")
        return HELD_LEAD_IN if lead_in is None else int(lead_in)

    @property
    def held_gap(self) -> int:
        """What a code that repeats while its key is held is followed by."""
        wait = self.spec.get("hold_interkey")
        return PLAIN_WAIT if wait is None else int(wait)

    @property
    def input_wait(self) -> int | None:
        """What each code that chooses an input is followed by; None for the shortest."""
        cycle = self.spec.get("input_cycle") or {}
        return int(self.spec.get("input_delay") or cycle.get("delay_ms") or 0) or None

    @property
    def power_off(self) -> list[tuple]:
        """The steps that turn the device off."""
        out = []
        for name in self.power["off_steps"] or [self.power["off"]]:
            if out and self.power["off_gap_ms"]:
                out.append(("wait", self.power["off_gap_ms"]))
            out.append(("send", name))
        return out

    def resend(self, which: str) -> bool:
        """Whether sending its power command - "on" or "off" - once more does no harm: not
        a toggle's, nor one of several steps, nor one the project's `power_not_resent`
        names."""
        return self.power["on"] != self.power["off"] and not self.power["off_steps"] \
            and which not in (self.spec.get("power_not_resent") or ())

    @property
    def switching(self) -> set[str]:
        """The commands that turn the device on or off or choose its input: sent once,
        however long the key is held, or a toggle would undo itself."""
        names = {self.power["on"], self.power["off"], *self.power["off_steps"]} \
            if self.power else set()
        for steps in (self.inputs or {}).get("direct") or ():
            names.update(step[1] for step in steps or () if step[0] == "send")
        return names

    def keys(self) -> dict[str, list[str]]:
        """The hard keys each command is on."""
        out = {}
        for entry in self.spec.get("commands") or []:
            slots = entry[4] if len(entry) > 4 else None
            out[entry[0]] = [slots] if isinstance(slots, str) else list(slots or ())
        return out


class Sender:
    """Makes the records of the commands an image sends, each once, and the action lists
    that send them."""

    def __init__(self, image: Image, devices: list[Device], library=None):
        self.image, self.devices, self.library = image, devices, library
        self._made: dict[tuple, int] = {}
        self._repeats: set[int] = set()
        self._waveforms: dict[bytes, Node] = {}

    def known(self, device: int, name: str) -> bool:
        return name in self.devices[device].spec["signals"]

    def _waveform(self, body: bytes | None) -> Node | None:
        if body is None:
            return None
        if body not in self._waveforms:
            words = [int.from_bytes(body[at:at + 2], "little") for at in range(0, len(body), 2)]
            self._waveforms[body] = Node("waveform", {"words": words})
        return self._waveforms[body]

    def record(self, device: int, name: str, once: bool, held_ms: int | None = None) -> int:
        """The number of a command's record, made the first time it is asked for."""
        own = self.devices[device]
        signal = own.spec["signals"][name]
        key = (device, name, once, held_ms)
        if key in self._made:
            return self._made[key]
        lowered = ir_lowering.lower(signal, library=self.library, held_ms=held_ms,
                                    entry_us=own.held_lead_in * 1000 or None)
        if lowered.hold_waveform is None:
            once = True
        if (device, name, once, held_ms) in self._made:
            self._made[key] = self._made[(device, name, once, held_ms)]
            return self._made[key]
        if once:
            # the ending goes out only after a repeat, which a code sent once has none of:
            # it belongs to the code itself, but for one Logitech's own file left without
            if lowered.release_waveform is not None and NATIVE not in signal.get("native", {}):
                lasts = held_ms or SHORTEST
            else:
                lasts = held_ms
            lowered = ir_lowering.lower(signal, library=self.library, held_ms=lasts,
                                        entry_us=own.lead_in * 1000 or None)
        groups = []
        for press, hold, release in (
                (lowered.press_waveform, lowered.hold_waveform, lowered.release_waveform),
                *([lowered.alternate] if lowered.alternate else [])):
            groups.append([self._waveform(part) for part in
                           (press, None if once else hold, release)])
        number = own.index << 8 | len(own.records)
        limits.count("commands_per_device",
                     tr("commands (one sent from a key and in a sequence counts twice)"),
                     len(own.records) + 1, MOST_COMMANDS, limits.device(own.label),
                     tr("Remove commands it does not need."))
        own.records.append(Node("command", {
            "lead": 0, "period": lowered.carrier_period_ns,
            "half": lowered.carrier_half_period_ns, "groups": groups}))
        if not once:
            self._repeats.add(number)
        self._made[key] = self._made[(device, name, once, held_ms)] = number
        return number

    def send(self, device: int, name: str, *, key: bool = False,
             held_ms: int | None = None, wait_ms: int | None = None) -> tuple:
        """The instruction that sends a command: from a key, which may repeat it, or as a
        step of a sequence. Its device then waits ``wait_ms`` before its next code, by
        default its own delay between keys."""
        own = self.devices[device]
        number = self.record(device, name, not key or name in own.switching, held_ms)
        if wait_ms is None:
            wait_ms = own.held_gap if number in self._repeats else own.gap
        tenths = round(wait_ms / 100)
        first = min(tenths, LONGEST_WAIT)
        return self.image.call([(number, SEND), (device << 8 | first, WAIT),
                                *self.wait(device, (tenths - first) * 100)])

    def wait(self, device: int, milliseconds: int) -> list[tuple]:
        """A wait before a device's next code."""
        tenths, out = round(milliseconds / 100), []
        while tenths > 0:
            out.append((device << 8 | min(LONGEST_WAIT, tenths), WAIT))
            tenths -= LONGEST_WAIT
        return out

    def steps(self, device: Device, steps, wait_ms: int | None = None,
              silent: bool = False) -> list[tuple]:
        """A device's own steps (`_states`) as instructions. ``silent`` when what they set
        has come about by itself, and sends nothing."""
        out = []
        for step in steps:
            if step[0] == "send":
                out.append(self.send(device.index, step[1], wait_ms=wait_ms))
            elif step[0] == "wait":
                out += self.wait(device.index, step[1])
            else:
                kind = "input" if step[0] == "input" else f"state:{step[1]}"
                out += [SILENT] * silent
                out.append((step[-1], Number("variable", device.variables[kind])))
        return out


def read(project: dict) -> list[Device]:
    """The project's devices, their power, inputs and other states checked."""
    out = []
    for index, spec in enumerate(project.get("devices") or []):
        device = Device(index, {**spec, "signals": spec.get("signals") or {}},
                        spec.get("label") or f"Device {index + 1}")
        _states(device)
        out.append(device)
    return out


def _states(device: Device) -> None:
    """A project device's power, inputs and control states, in the project's own fields:
    `power_on_cmd` and `power_off_cmd` or a toggle `power_cmd`, `inputs` as ``[name,
    command or steps]``, `input_cycle` for inputs reached one after another."""
    spec = device.spec
    numbers = {state["id"]: {name: number for number, name in enumerate(state["values"])}
               for state in spec.get("control_states") or []
               if state.get("id") and state.get("values")}

    def command(name):
        if name not in spec["signals"]:
            raise ValueError(f"device {device.label!r} names {name!r}, which is not one of "
                             "its commands")
        return name

    def steps(sequence, where):
        out = []
        for step in sequence if isinstance(sequence, list) else [sequence]:
            if step is None:
                continue
            if isinstance(step, str):
                out.append(("send", command(step)))
            elif "delay_ms" in step:
                out.append(("wait", int(step["delay_ms"])))
            elif "command" in step:
                if step.get("hold_ms"):
                    raise ValueError(f"device {device.label!r} holds {step['command']!r} in "
                                     f"{where}, which this remote cannot do")
                out.append(("send", command(step["command"])))
            elif "set" in step:
                if step.get("to") not in numbers.get(step["set"], {}):
                    raise ValueError(f"device {device.label!r} sets {step['set']}="
                                     f"{step.get('to')!r} in {where}, which it does not have")
                out.append(("set", step["set"], numbers[step["set"]][step["to"]]))
        return out

    on, off = (spec.get(field) or spec.get("power_cmd")
               for field in ("power_on_cmd", "power_off_cmd"))
    if on and off:
        delay = spec.get("power_delay")
        off_steps = [command(name) for name in spec.get("power_off_steps") or ()]
        device.power = {"on": command(on), "off": command(off),
                        "delay_ms": POWER_DELAY if delay is None else delay,
                        "off_steps": off_steps if len(off_steps) > 1 else [],
                        "off_gap_ms": int(spec.get("power_off_step_delay") or 0)}
    for state in spec.get("control_states") or []:
        if state.get("id") not in numbers:
            continue
        values = numbers[state["id"]]
        read_state = {"id": state["id"], "label": state.get("label") or state["id"],
                      "names": list(state["values"]), "count": len(values)}
        if state.get("after_power_on") in values:
            read_state["after_power_on"] = values[state["after_power_on"]]
        if state.get("select"):
            read_state["select"] = {
                values[name]: steps(route.get("steps") or [], f"{state['id']}={name}")
                for name, route in state["select"].items() if name in values}
            read_state["on_change"] = {values[name] for name, route in state["select"].items()
                                       if name in values and route.get("on_change")}
        for part in ("start", "next", "finish"):
            if state.get(part):
                read_state[part] = steps(state[part], state["id"])
        device.states.append(read_state)
    cycle = spec.get("input_cycle") or {}
    if spec.get("inputs"):
        device.inputs = {
            "names": [entry[0] for entry in spec["inputs"]],
            "direct": [steps(entry[1], "an input") if len(entry) > 1 and entry[1] else None
                       for entry in spec["inputs"]],
            "on_change": {number for number, entry in enumerate(spec["inputs"])
                          if entry[0] in (spec.get("inputs_on_change") or ())}}
        if spec.get("input_after_power_on") in device.inputs["names"]:
            device.inputs["after_power_on"] = device.inputs["names"].index(
                spec["input_after_power_on"])
    elif cycle.get("next") and cycle.get("values"):
        device.inputs = {"names": list(cycle["values"]), **{
            part: steps(cycle[part], f"its input cycle's {part}")
            for part in ("next", "previous", "start", "finish") if cycle.get(part)}}


def variables(device: Device) -> list[tuple[str, str, int]]:
    """A device's state variables: the kind, the name Logitech's software gives it, and
    how many values it has."""
    label, out = device.label.replace(" ", "_"), []
    if device.power:
        out.append(("power", f"{label}_Power_2", 2))
    if device.inputs:
        count = len(device.inputs["names"])
        out.append(("input", f"{label}_Input_{count}", count))
    for state in device.states:
        out.append((f"state:{state['id']}", f"{label}_{state['id']}_{state['count']}",
                    state["count"]))
    return out


def transitions(device: Device, kind: str, sender: Sender) -> list[tuple]:
    """What changing one of a device's variables sends: ``(from, to, instruction)``."""
    do = sender.image.do
    if kind == "power":
        if device.spec.get("always_on"):
            return []            # the variable stays, as in Logitech's; nothing is sent
        power, gap = device.power, device.gap
        off = device.power_off
        comes_on = [("set", state["id"], state["after_power_on"]) for state in device.states
                    if "after_power_on" in state]
        if "after_power_on" in (device.inputs or {}):
            comes_on.append(("input", device.inputs["after_power_on"]))
        return [(1, 0, do(sender.steps(device, off, gap))),
                (0, 1, do([*sender.steps(device, [("send", power["on"])], gap),
                           *sender.wait(device.index, power["delay_ms"]),
                           *sender.steps(device, comes_on, silent=True)]))]
    if kind == "input":
        return _inputs(device, sender)
    state = next(state for state in device.states if f"state:{state['id']}" == kind)
    delay = device.input_wait
    if state.get("select"):
        return [(FROM_OTHER if value in state["on_change"] else FROM_ANY, value,
                 do(sender.steps(device, steps, delay, silent=True)))
                for value, steps in sorted(state["select"].items())]
    if not state.get("next"):
        return []
    start, step, finish = (sender.steps(device, state.get(part) or [], delay)
                           for part in ("start", "next", "finish"))
    count = state["count"]
    return [(source, target, do([*start, *step * ((target - source) % count), *finish]))
            for source in range(count) for target in range(count)
            if source != target or start or finish]


def _inputs(device: Device, sender: Sender) -> list[tuple]:
    inputs, do, delay = device.inputs, sender.image.do, device.input_wait
    if "direct" in inputs:
        return [(FROM_OTHER if value in inputs["on_change"] else FROM_ANY, value,
                 do(sender.steps(device, steps, delay)))
                for value, steps in enumerate(inputs["direct"]) if steps]
    count = len(inputs["names"])
    start, step, back, finish = (
        sender.steps(device, inputs.get(part) or [], delay)
        for part in ("start", "next", "previous", "finish"))
    out = []
    for source in range(count):
        for target in range(count):
            if source == target:
                continue
            ahead, behind = (target - source) % count, (source - target) % count
            middle = back * behind if back and behind < ahead else step * ahead
            out.append((source, target, do([*start, *middle, *finish])))
    return out
