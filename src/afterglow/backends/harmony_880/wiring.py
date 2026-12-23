"""The 880's platform: what its own screens, timers, contexts and variables do, compiled
from the scaffold's `platform/wiring.json` into an image under construction.

The file holds what every one of Logitech's configurations has alike, in short steps a
person can read and change; `Wiring.do` turns them into the instructions the firmware
runs. A step is one of

    OO:XXXX                     an instruction as it is: opcode and operand
    screen NAME, context NAME   show a screen, run a context's start
    start TIMER, stop TIMER
    byte N                      the byte register, which the next test compares with
    if VAR == byte              the next step only if it holds, and nothing after it if not
    either VAR == byte          the next step if it holds, the one after it if not
    set VAR N                   write a variable
    load, store, over, keep, shown VAR      the number register and a variable
    count VAR                   write a variable one more than it is
    map MAP by VAR              run what MAP has for the variable's value
    draw PROGRAM, run LIST

and a list within a list is a list of its own: a test that fails ends the innermost.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

import json
from pathlib import Path

from .linking import (BANDS, CONTEXT, DRAW, MAP, SHOW, START, STOP, Image, Number, Pair)

COMPARE = {"==": 0, "!=": 1, "<": 2, ">": 3, "<=": 4, ">=": 5, "s6": 6, "s7": 7}
AGAINST = {"number": 0x70, "byte": 0x71}
EITHER = 0x80                    # in a test's high byte: a second step for when it fails
LOAD_BYTE = 0xFB
REGISTER = {"load": 0xEF, "store": 0xED, "over": 0xEE, "keep": 0xEC, "shown": 0xF0,
            "count": 0xF2}


def load(directory) -> dict:
    """A scaffold's wiring."""
    return json.loads((Path(directory) / "platform" / "wiring.json").read_text("utf-8"))


def with_keys(wiring: dict, codes, five: str) -> dict:
    """``wiring`` for a remote with keys, among ``codes``, that the wiring does not name:
    every row for any key at all - one that names Number5's, ``five``, which nothing of the
    platform's is on alone - is for those too."""
    named = set()

    def name(entry):
        for part in entry.values() if isinstance(entry, dict) else entry:
            if isinstance(part, (dict, list)):
                name(part)
        if isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str):
            named.update(tag[-2:] for tag in entry[0].split())
    parts = ("every_screen", "contexts", "screens")
    for part in parts:
        name(wiring[part])
    more = [code for code in codes if code not in named]

    def widened(entry):
        if isinstance(entry, dict):
            return {name: widened(part) for name, part in entry.items()}
        if not isinstance(entry, list):
            return entry
        if len(entry) == 2 and isinstance(entry[0], str):
            tags = entry[0].split()
            any_key = next((tag for tag in tags if tag.endswith(five)), None)
            if any_key:
                return [" ".join([*tags, *(any_key[:-2] + code for code in more)]), entry[1]]
        return [widened(part) for part in entry]
    return {**wiring, **{part: widened(wiring[part]) for part in parts}}


def with_slides(wiring: dict, count: int) -> dict:
    """``wiring`` with ``count`` slides in each of its slide shows. Each slide starts the
    timer that shows the next, and the last, which has a step of its own, the first's."""
    out = {**wiring, "screens": {}, "timers": {}}
    shows = {name.removesuffix("-1") for name in wiring["screens"] if name.endswith("slide-1")}
    last = {show: sum(name.rpartition("-")[0] == show for name in wiring["screens"])
            for show in shows}

    def renamed(entry, old: str, new: str):
        if isinstance(entry, str):
            verb, _space, name = entry.partition(" ")
            return f"{verb} {new}" if name == old else entry
        return [renamed(part, old, new) for part in entry] if isinstance(entry, list) else entry
    for part in ("screens", "timers"):
        for name, entry in wiring[part].items():
            show, _dash, _number = name.rpartition("-")
            if show not in shows:
                out[part][name] = entry
            elif name.endswith("-1"):
                for number in range(1, count + 1):
                    if part == "timers":
                        made = renamed(entry, name, f"{show}-{number}")
                    elif number < count:
                        made = renamed(entry, f"{show}-2", f"{show}-{number + 1}")
                    else:
                        made = wiring[part][f"{show}-{last[show]}"]
                    out[part][f"{show}-{number}"] = made
    return out


class Wiring:
    """``wiring`` compiled into ``image``. ``without`` names steps this build leaves out;
    ``instead`` gives a named list other steps than the scaffold's."""

    def __init__(self, image: Image, wiring: dict, without=(), instead: dict | None = None):
        self.image, self.wiring, self.without = image, wiring, frozenset(without)
        self.lists = {**wiring["lists"], **(instead or {})}

    def do(self, steps) -> tuple:
        """The one instruction that runs ``steps``: a step, or a list of them."""
        if isinstance(steps, str):
            steps = [steps]
        return self.image.do([self._one(step) for step in steps
                              if not (isinstance(step, str) and step in self.without)])

    def _one(self, step) -> tuple:
        if not isinstance(step, str):
            # an instruction already made, or a list of its own
            return step if isinstance(step, tuple) else self.do(step)
        verb, _space, rest = step.partition(" ")
        if verb == "run":
            return self.do(self.lists[rest])
        return instruction(step)

    def rows(self, rows, wide: bool = False) -> list[tuple]:
        """A list of keys as the image holds it: each key's code, or its two tags where
        the list is wide, and what it does."""
        out = []
        for keys, steps in rows:
            action = self.do(steps)
            for key in keys.split():
                tag = tuple(int(part, 16) for part in key.split("/"))
                if len(tag) != 1 + wide:
                    raise ValueError(f"the wiring's key {key} is in a list of another width")
                out.append((*tag, action))
        return out


def instruction(step: str) -> tuple:
    """One step as an instruction: its operand and its opcode."""
    words = step.split()
    verb = words[0]
    if len(words) == 1 and ":" in verb:
        opcode, _colon, operand = verb.partition(":")
        return int(operand, 16), int(opcode, 16)
    if len(words) == 2:
        name = words[1]
        if verb == "screen":
            return Number("screen", name), SHOW
        if verb == "context":
            return Number("context", name, CONTEXT), BANDS
        if verb in ("start", "stop"):
            return Number("timer", name, START if verb == "start" else STOP), BANDS
        if verb == "byte":
            return LOAD_BYTE << 8 | int(name), BANDS
        if verb == "draw":
            return Number("program", name), DRAW
        if verb in REGISTER:
            return Number("variable", name, REGISTER[verb]), BANDS
    if len(words) == 3 and verb == "set":
        return int(words[2]), Number("variable", words[1])
    if len(words) == 4 and verb in ("if", "either") and words[2] in COMPARE \
            and words[3] in AGAINST:
        high = COMPARE[words[2]] | (EITHER if verb == "either" else 0)
        return Number("variable", words[1], high), AGAINST[words[3]]
    if len(words) == 4 and verb == "map" and words[2] == "by":
        return Pair(Number("map", words[1]), Number("variable", words[3])), MAP
    raise ValueError(f"the wiring's step {step!r} is not understood")
