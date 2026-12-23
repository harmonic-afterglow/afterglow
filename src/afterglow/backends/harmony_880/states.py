"""An 880's devices' power, inputs and other states, read from its state variables.

Section 0 names them - `<Label>_Power_2`, `<Label>_Input_<values>`,
`<Label>_<State>_<values>` - and section 14 holds what changing each one sends. A
variable is a device's when its transitions send to that device, or when it is named as
one that is.

Format reference: docs/harmony_880/image.md, "State variables"
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from . import container
from .reading import ANY, CHANGED, OBJECT, SEND, SET, WAIT, WRITE, Image, same_name

POWER_NAME = re.compile(r"^(?P<label>.+)_Power_2$")
INPUT_NAME = re.compile(r"^(?P<label>.+)_Input_(?P<count>\d+)$")
STATE_NAME = re.compile(r"^(?P<label>.+)_(?P<state>[A-Za-z][A-Za-z0-9/]*)_(?P<count>\d+)$")
# what a command waits after it where its device asks for nothing longer
PLAIN_DELAY_MS = 100
NOT_STATES = ("Power", "Input", "Channel", "DiscreteChannel")


def variable_device(record: dict, image: Image) -> int | None:
    """The device a state variable drives: the one its transitions send to."""
    devices = {step[1] >> 8 for item in record["transitions"] if item["category"] == OBJECT
               for step in image.steps(item["operand"]) if step[0] == SEND}
    return devices.pop() if len(devices) == 1 else None


def device_variables(image: Image, titles: dict[int, str]) -> tuple[dict, dict, dict]:
    """The devices' variables: ``{variable: (device, kind)}``, ``kind`` "power",
    "input" or "state:<name>"; each device's label as its variables spell it, by device;
    and what is left, ``{variable: name}``, of devices nothing tells. ``titles`` are the
    devices' names on their own screens."""
    named = {}
    for variable, record in enumerate(image.engine):
        name = image.names.get(record["property_id"], "")
        for kind, pattern in (("power", POWER_NAME), ("input", INPUT_NAME)):
            match = pattern.match(name)
            if match:
                named[variable] = (match["label"], kind)
    devices: dict[str, int] = {}
    for variable, (label, _kind) in named.items():
        device = variable_device(image.engine[variable], image)
        if device is not None:
            devices.setdefault(label, device)
    # one that sends nothing - a set-top box left on - is the device whose own screen has
    # its name, when that is one device only
    for label, _kind in named.values():
        found = [device for device, title in titles.items() if same_name(title, label)]
        if label not in devices and len(found) == 1 and found[0] not in devices.values():
            devices[label] = found[0]
    found = {variable: (devices[label], kind) for variable, (label, kind) in named.items()
             if label in devices}
    left = {variable: image.names[image.engine[variable]["property_id"]]
            for variable, (label, _kind) in named.items() if label not in devices}
    for variable, record in enumerate(image.engine):
        name = image.names.get(record["property_id"], "")
        match = STATE_NAME.match(name)
        if match and match["label"] in devices and match["state"] not in NOT_STATES \
                and variable not in found:
            found[variable] = (devices[match["label"]], f"state:{match['state']}")
    return found, {device: label for label, device in reversed(devices.items())}, left


def read_states(image: Image, variables: dict[int, tuple[int, str]]) -> dict[int, dict]:
    """Each device's ``power``, ``inputs`` and other states (``control``), by device,
    with every command as its id."""
    out: dict[int, dict] = defaultdict(dict)
    others = {variable: kind.partition(":")[2] for variable, (_device, kind)
              in variables.items() if kind.startswith("state:")}
    inputs_of = {device: variable for variable, (device, kind) in variables.items()
                 if kind == "input"}
    choosing = defaultdict(list)
    for variable, (device, kind) in variables.items():
        if kind != "power":
            choosing[device].append(image.engine[variable])
    delays = {device: _input_delay(records, image) for device, records in choosing.items()}
    for variable, (device, kind) in sorted(variables.items()):
        record, delay = image.engine[variable], delays.get(device) or PLAIN_DELAY_MS
        if kind == "power":
            power = _power(record, image, others, inputs_of.get(device))
            if power:
                out[device]["power"] = power
        elif kind == "input":
            inputs = _inputs(record, image, others, delay)
            if inputs:
                out[device]["inputs"] = inputs
        else:
            state = _control(record, image, others, delay)
            if state is None:
                out[device].setdefault("unread", []).append(others[variable])
            else:
                out[device].setdefault("control", []).append({"id": others[variable], **state})
    for device, delay in delays.items():
        if delay:
            out[device]["input_delay_ms"] = delay
    return dict(out)


def switched_off(image: Image, variables: dict[int, tuple[int, str]]) -> list[int]:
    """The devices Off switches off, in its order: the longest list of power writes a
    value map runs. An activity's own list of them is no map's."""
    power = {variable: device for variable, (device, kind) in variables.items()
             if kind == "power"}
    try:
        layout = container.read(image.payload)
    except (ValueError, IndexError, KeyError):
        return []
    longest: list[int] = []
    for case in layout.of("value map"):
        for *_value, target in case.fields["cases"]:
            steps = [step for item in layout.blocks[target, "program"].fields["instructions"]
                     if item["opcode"] == "atom"
                     for step in image.atom(item["operand"], item["category"])]
            if steps and all(step[0] == WRITE and step[1] in power and step[2] == 0
                             for step in steps) and len(steps) > len(longest):
                longest = [power[step[1]] for step in steps]
    return list(dict.fromkeys(longest))


def _sequence(image: Image, item: dict, others: dict,
              delay: int | None = None) -> list[tuple]:
    """What a transition does: ``(SEND, command)``, ``(WAIT, ms)`` and ``(SET, state,
    value)``, a write to another of the device's states. What a code waits beyond
    ``delay``, the device's own after such a code, is a wait of its own."""
    out = []
    for step in image.atom(item["operand"], item["category"]):
        if step[0] == SEND:
            out.append((SEND, step[1]))
            if delay is not None and step[2] > delay:
                out.append((WAIT, step[2] - delay))
        elif step[0] == WAIT:
            out.append((WAIT, step[2]))
        elif step[0] == WRITE and step[1] in others:
            out.append((SET, others[step[1]], step[2]))
    return out


def _pairs(record: dict, image: Image, others: dict,
           delay: int | None = None) -> dict[tuple[int, int], list[tuple]]:
    return {(item["from"], item["to"]): _sequence(image, item, others, delay)
            for item in record["transitions"]}


def _power(record: dict, image: Image, others: dict, chosen: int | None) -> dict | None:
    """The commands that turn a device on and off, how long it takes to come on - the wait
    in the list that turns it on - and the states and the input it always comes on in.
    ``chosen`` is the variable that holds its input."""
    pairs = _pairs(record, image, others)
    on, off = ([step[1] for step in pairs.get(pair, []) if step[0] == SEND]
               for pair in ((0, 1), (1, 0)))
    if not on or not off:
        return None
    # what each of its sends waits after it is the device's delay between keys
    out = {"on": on[0], "off": off[0], "on_steps": len(on),
           "interkey_ms": next(step[2] for step in image.atom(
               *next((item["operand"], item["category"]) for item in record["transitions"]
                     if (item["from"], item["to"]) == (0, 1))) if step[0] == SEND),
           "delay_ms": sum(step[1] for step in pairs[(0, 1)] if step[0] == WAIT)}
    if len(off) > 1:
        out["off_steps"] = off
        between = [step[1] for step in pairs[(1, 0)] if step[0] == WAIT]
        out["off_gap_ms"] = between[0] if between else 0
    comes_on = {step[1]: step[2] for step in pairs[(0, 1)] if step[0] == SET}
    if comes_on:
        out["comes_on"] = comes_on
    turned_on = next(item for item in record["transitions"]
                     if (item["from"], item["to"]) == (0, 1))
    for step in image.atom(turned_on["operand"], turned_on["category"]):
        if step[0] == WRITE and step[1] == chosen:
            out["input"] = step[2]
    return out


def _inputs(record: dict, image: Image, others: dict, delay: int) -> dict | None:
    count = record["limit"] + 1
    pairs = _pairs(record, image, others, delay)
    direct = {to: steps for (source, to), steps in pairs.items()
              if source in ANY and 0 <= to < count}
    if not direct:
        stepping = _stepping(pairs, count) if pairs else None
        if stepping:
            return stepping
        # inputs no command selects: set by hand, and Help asks for each by its name
        return {"direct": [None] * count, "on_change": []} if not any(pairs.values()) else None
    chosen = []
    for value in range(count):
        steps = direct.get(value)
        chosen.append(None if not steps else steps[0][1]
                      if len(steps) == 1 and steps[0][0] == SEND else steps)
    return {"direct": chosen, "on_change": _on_change(pairs)}


def _on_change(pairs: dict) -> list[int]:
    """The values that send only when the device had another: choosing one again would
    step past it, as a television's list key does while its list is open."""
    return sorted(to for (source, to), steps in pairs.items() if source == CHANGED and steps)


def _input_delay(records: list[dict], image: Image) -> int:
    """What a device waits after each code that chooses an input: the wait most of them
    have, when it is longer than any code's."""
    delays = Counter(step[2] for record in records for item in record["transitions"]
                     for step in image.atom(item["operand"], item["category"])
                     if step[0] == SEND)
    waited = delays.most_common(1)[0][0] if delays else 0
    return waited if waited > PLAIN_DELAY_MS else 0


def _stepping(pairs: dict, count: int) -> dict | None:
    """Inputs reached one after another: "next" as often as it takes, or "previous"
    where that way round is shorter, between a "start" and a "finish" - an input menu
    opened and confirmed. The plainest reading that fits every transition: no start or
    finish, then one, then more."""
    codes = {pair: [step[1] for step in steps if step[0] == SEND]
             for pair, steps in pairs.items() if pair[0] != pair[1]}
    if not codes or not all(codes.values()):
        return None
    any_codes = next(iter(codes.values()))
    for around in range(min(map(len, codes.values()))):
        for begin in range(around + 1):
            end = around - begin
            start, finish = any_codes[:begin], any_codes[len(any_codes) - end:]
            ahead, behind = Counter(), Counter()
            for (source, target), sequence in codes.items():
                middle = sequence[begin:len(sequence) - end]
                if sequence[:begin] != start or sequence[len(sequence) - end:] != finish \
                        or len(set(middle)) != 1:
                    break
                if len(middle) == (target - source) % count:
                    ahead[middle[0]] += 1
                elif len(middle) == (source - target) % count:
                    behind[middle[0]] += 1
                else:
                    break
            else:
                if not ahead:
                    continue
                forward = ahead.most_common(1)[0][0]
                out = {"next": forward, "count": count}
                backward = [code for code in behind if code != forward]
                if backward:
                    out["previous"] = backward[0]
                if start:
                    out["start"] = start
                if finish:
                    out["finish"] = finish
                return out
    return None


def _control(record: dict, image: Image, others: dict, delay: int) -> dict | None:
    """One of a device's other states: ``{"count", "select": {value: steps}}`` when a
    value is reached from any other, or ``{"count", "next": steps}`` when values are
    stepped through, with the ``start`` and ``finish`` every change opens and closes
    with. None when its transitions are neither."""
    count = record["limit"] + 1
    pairs = _pairs(record, image, others, delay)
    direct = {to: steps for (source, to), steps in pairs.items()
              if source in ANY and 0 <= to < count}
    if direct:
        return {"count": count, "on_change": _on_change(pairs),
                "select": {value: steps for value, steps in sorted(direct.items()) if steps}}
    if not pairs:
        return {"count": count}
    # what staying at a value sends is what every change opens and closes with
    around, first = pairs.get((0, 0), []), pairs.get((0, 1), [])
    for begin in range(len(around), -1, -1):
        start, finish = around[:begin], around[begin:]
        unit = first[begin:len(first) - len(finish)]
        if unit and all(steps == start + unit * ((target - source) % count) + finish
                        for (source, target), steps in pairs.items()):
            return {"count": count, "next": unit, **({"start": start} if start else {}),
                    **({"finish": finish} if finish else {})}
    return None
