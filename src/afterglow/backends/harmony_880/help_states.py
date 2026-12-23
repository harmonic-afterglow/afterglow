"""The names of a device's other states and their values, read back from the remote's Help.

A configuration numbers a state's values: a television's InputType 2 is "HDMI1" nowhere
but in Help's question, "Is the TV Input Type set to HDMI1?", which is also how the state
is called on the screen. Following an activity's Help finds the question about each state
the activity's inputs set. An input that only sets such states takes its name from them.

Format reference: docs/harmony_880/image.md, "State variables"
"""
from __future__ import annotations

import re

from .. import help_inputs
from . import catalogue, keys
from .reading import CUT, WRITE

# as Logitech's software asks it in German and Dutch, beside the catalogue's own words in
# English and every translation; each with the device, the state and the value
QUESTIONS = (
    "Ist {device} {state} auf {value} gesetzt?",
    "Ist {device} {state} jetzt auf {value} gesetzt?",
    "Is de modus {state} van uw {device} ingesteld op {value}?",
    "Is de modus {state} van uw {device} nu ingesteld op {value}?")
HELP_KEY, ENTERED, ANSWER_KEYS = keys.code(0x03), 0x06, (keys.code(0x08), keys.code(0x2C))
# the state that says which of a device's lists its input is in; each list has its own
KIND = "InputType"


def _pattern(template: str, device: str, state: str) -> re.Pattern:
    """A question about one state of one device; a name may be broken over lines
    anywhere, and a long state's cut short."""
    def loose(name):
        return r"\s*".join(re.escape(char) for char in name if not char.isspace())
    cuts = "|".join(loose(state[:length]) + re.escape(CUT) for length in range(4, len(state)))
    said = {"{device}": loose(device), "{state}": f"(?P<state>{loose(state)}|{cuts})" if cuts
            else f"(?P<state>{loose(state)})", "{value}": r"(?P<value>.+?)"}
    return re.compile(r"^.*?" + "".join(
        said.get(part) or r"\s*".join(map(re.escape, part.split(" ")))
        for part in re.split(r"(\{\w+\})", template)))


def after(device: dict, steps: list) -> dict[str, str]:
    """The value each state has once ``steps`` have run, those a value's own steps set
    included."""
    out: dict[str, str] = {}
    own = {state["id"]: state for state in device.get("control_states") or []}
    for step in steps:
        if isinstance(step, dict) and "set" in step:
            route = (own.get(step["set"], {}).get("select") or {}).get(step["to"]) or {}
            out.update(after(device, route.get("steps") or []))
            out[step["set"]] = step["to"]
    return out


def apply(reader) -> None:
    """Name the states and values the activities' Help asks about, and the inputs that
    set them. ``reader`` is importing.Activities."""
    found: dict[tuple[int, str, str], str] = {}
    questions = (*catalogue.wordings("help.state", "help.now-state"), *QUESTIONS)
    for ordinal in reader.starts():
        hooks = reader.hooks(reader.contexts[ordinal])
        wanted = []
        for step in hooks.get(0x01, []):
            device, kind = reader.variables.get(step[1], (None, "")) if step[0] == WRITE \
                else (None, "")
            named = [(step[0], step[2], step[3]) for step in reader.macro([step])
                     if step[0] == "state"]
            wanted += [(device, state, value, [
                _pattern(question, reader.devices[device]["label"], state)
                for question in questions]) for _kind, state, value in named]
            inputs = (reader.devices.get(device) or {}).get("inputs") or []
            if kind != "input" or step[2] >= len(inputs) or len(inputs[step[2]]) < 2 \
                    or not isinstance(inputs[step[2]][1], list):
                continue
            own = reader.devices[device]
            wanted += [(device, state, value, [
                _pattern(question, own["label"], state) for question in questions])
                for state, value in after(own, inputs[step[2]][1]).items()]
        if not wanted:
            continue
        for text in help_inputs.screens(reader, hooks, help_key=HELP_KEY, entered=ENTERED,
                                        answers=ANSWER_KEYS):
            for device, state, value, patterns in wanted:
                match = next((m for m in (p.match(text) for p in patterns) if m), None)
                if match:
                    found.setdefault((device, state, value), match["value"].strip())
                    if not match["state"].endswith(CUT):
                        _state(reader.devices[device], state)["label"] = match["state"]
    for (device, state, value), name in found.items():
        _rename(reader.devices[device], state, value, name)
    for device in {device for device, _state_, _value in found}:
        _name_inputs(reader.devices[device])


def _state(device: dict, ident: str) -> dict:
    return next(state for state in device["control_states"] if state["id"] == ident)


def _rename(device: dict, ident: str, value: str, name: str) -> None:
    """Call one value of a state ``name``, wherever the device's steps set it."""
    state = _state(device, ident)
    if name in state["values"]:
        return
    state["values"] = [name if own == value else own for own in state["values"]]
    if state.get("after_power_on") == value:
        state["after_power_on"] = name
    if state.get("select"):
        state["select"] = {name if own == value else own: route
                           for own, route in state["select"].items()}
    sequences = [entry[1] for entry in device.get("inputs") or []
                 if len(entry) > 1 and isinstance(entry[1], list)]
    for other in device["control_states"]:
        sequences += [route["steps"] for route in (other.get("select") or {}).values()]
        sequences += [other[part] for part in ("start", "next", "finish") if other.get(part)]
    for steps in sequences:
        for step in steps:
            if isinstance(step, dict) and step.get("set") == ident and step["to"] == value:
                step["to"] = name


def _name_inputs(device: dict) -> None:
    """An input known by its number that only sets states takes the name of the value it
    sets: in the list its kind has, else of its kind."""
    named = {state["id"]: {value for value in state["values"] if not value.isdigit()}
             for state in device["control_states"]}
    names = {}
    for place, entry in enumerate(device["inputs"]):
        steps = entry[1] if len(entry) > 1 and isinstance(entry[1], list) else []
        if not help_inputs.NUMBERED.fullmatch(entry[0]) or not steps \
                or not all(isinstance(step, dict) and "set" in step for step in steps):
            continue
        sets = {step["set"]: step["to"] for step in steps if step["set"].endswith("Input")
                or step["set"] == KIND}
        lists = [ident for ident in sets if ident != KIND] or [KIND]
        value = sets.get(lists[-1])
        if value in named.get(lists[-1], ()):
            names[place] = value
    taken = [entry[0] for entry in device["inputs"]] + list(names.values())
    for place, name in names.items():
        if taken.count(name) == 1:
            device["inputs"][place][0] = name
