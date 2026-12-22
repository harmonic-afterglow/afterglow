"""An 880's Help and its Remote Assistant.

Help sends again what an activity's start sent, and asks whether that fixed it. If not, it
asks after each device and input in turn; No sends that one's command and asks again. A
command that would undo itself when it is sent twice - a power toggle, a step to the next
input - goes out only after a No, never unasked.

The assistant's notes follow an activity's start and Off. The first of each is the longer;
the last asks whether to hide them all, which the options undo.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..help_inputs import NUMBERED
from . import keys

YES, NO = keys.code(0x08), keys.code(0x2C)
HELP = f"{keys.code(0x03):02x}"
ACTIVITIES = f"{keys.code(0x01):02x}"
YES_KEY, NO_KEY = f"{YES:02x}", f"{NO:02x}"
# the log's record of a question answered: the event's number, and that it was closed
HIDDEN_LOG = ["0F:FFE0", "7A:0002", "0F:FFE2", "7A:0000", "0F:FFE2", "byte 0", "0F:FFE1",
              "0F:FFE0"]


@dataclass
class Question:
    """One thing Help asks after. ``sends`` is what puts it right, none for a thing only a
    person can do; ``safe`` says sending it again does no harm."""
    text: str
    again: str = ""
    sends: list = field(default_factory=list)
    safe: bool = False


def questions(builder, activity) -> list[Question]:
    """What Help asks in an activity: each device it needs is on, each input is chosen."""
    words, out = builder.words, []
    for index in activity.needs:
        device = builder.devices[index]
        out.append(_power(builder, device, "on") if device.power else
                   Question(words("help.ensure-on", device=device.label)))
    own: dict[int, dict[str, int]] = {}
    for step in activity.enter:
        if step[0] == "state":
            own.setdefault(step[1], {})[step[2]] = step[3]
    for index, value in activity.inputs:
        device = builder.devices[index]
        said = {"device": device.label, "input": device.inputs["names"][value]}
        route = (device.inputs.get("direct") or {value: None})[value]
        sends, safe = builder.input_steps(device, value)
        if route and any(step[0] == "set" for step in route):
            out += _states(builder, device, route, own.pop(index, {}))
        elif sends:
            out.append(Question(words("help.input", **said), words("help.now-input", **said),
                                sends, safe))
        elif len(device.inputs["names"]) > 1 or named(said["input"]):
            out.append(Question(words("help.ensure-input", **said)))
    for index, states in own.items():
        out += _states(builder, builder.devices[index], [], states)
    return out


def named(name: str) -> bool:
    """Whether a name says something, and is not the number an import gives an input or a
    state's value it knows no name of."""
    return not NUMBERED.fullmatch(name) and not name.isdigit()


def _states(builder, device, route, activity: dict[str, int]) -> list[Question]:
    """What Help asks of an input that sets others of the device's states: each state it
    sets, with the value it should have. Those the ``activity`` sets itself come first, and
    then only what the input sets directly, as in Logitech's. One the device can only step
    through is sent one step, after a No."""
    words, own = builder.words, {state["id"]: state for state in device.states}
    final: dict[str, int] = dict(activity)

    def follow(steps):
        for step in steps:
            if step[0] == "set":
                if not activity:
                    follow([inner for inner in (own[step[1]].get("select") or {}).get(
                        step[2], ()) if inner[0] == "set"])
                if step[1] not in activity:
                    final[step[1]] = step[2]
    follow(route)
    out = []
    for ident, value in final.items():
        state = own[ident]
        said = {"device": device.label, "state": state["label"], "value": state["names"][value]}
        steps = (state.get("select") or {}).get(value)
        sent = steps if steps is not None else [
            step for part in ("start", "next", "finish") for step in state.get(part) or ()]
        sent = [step for step in sent if step[0] != "set"]
        if sent:
            out.append(Question(words("help.state", **said), words("help.now-state", **said),
                                builder.sender.steps(device, sent), steps is not None))
    return out


def off_questions(builder) -> list[Question]:
    return [_power(builder, builder.devices[index], "off") for index in builder.off]


def _power(builder, device, which: str) -> Question:
    power, words = device.power, builder.words
    steps = device.power_off if which == "off" else [("send", power["on"])]
    return Question(
        words(f"help.{which}", device=device.label),
        words(f"help.now-{which}", device=device.label),
        builder.sender.steps(device, steps, device.gap), safe=device.resend(which))


def place(builder, name: str, title: str, home, asked: list[Question]) -> object:
    """The screens that ask ``asked``, named after ``name``; returns the step that opens
    the first. ``home`` is the step that leaves Help."""
    words = builder.words
    fixed = words("help.fixed")

    def screen(which: str, text: str, yes, no=None, sends=()) -> None:
        rows = [("06", [*sends, "start tick-help"]), ("07", "stop tick-help"), (HELP, home)]
        on = builder.page(builder.pictures["help"], title)
        builder.pages.question(on, text, words("answer.ok") if no is None else None)
        answers = [(YES_KEY, yes)] + ([(NO_KEY, no)] if no is not None else [])
        builder.screen(f"{name}:{which}", rows, [(answers, on)])
    for number, question in enumerate(asked):
        last = number + 1 == len(asked)
        onward = home if last else f"screen {name}:{number + 1}"
        own = f"screen {name}:{number}"
        if not question.sends:
            screen(str(number), question.text, onward)
            continue
        screen(str(number), question.text, onward, [*question.sends, f"{own}-now"],
               question.sends if question.safe else ())
        screen(f"{number}-now", question.again, f"{own}-fixed",
               [*question.sends, f"{own}-again"])
        screen(f"{number}-again", question.text, f"{own}-fixed",
               [*question.sends, f"{own}-now"])
        screen(f"{number}-fixed", fixed, home, onward)
    resent = [step for question in asked if question.safe for step in question.sends]
    if resent:
        screen("first", fixed, home, f"screen {name}:0", resent)
        return f"screen {name}:first"
    return f"screen {name}:0" if asked else home


# --- the assistant


def _note(builder, name: str, title: str, text: str, go_on: str | None, rows: list,
          answers: list, timer: str = "tick-note") -> None:
    also = "00/" if any("/" in key for key, _steps in rows) else ""
    entered = [step for key, step in rows if key == "06"]
    rows = [(f"{also}06", [*entered, f"start {timer}"]), (f"{also}07", f"stop {timer}"),
            *(row for row in rows if row[0] != "06")]
    on = builder.page(builder.pictures["note"], title)
    builder.pages.note(on, builder.words(text), go_on)
    builder.screen(name, rows, [(answers, on)])


def _hiding(builder, name: str, title: str, home) -> str:
    """The question whether to hide the notes, and what is said after Yes."""
    words = builder.words
    _note(builder, f"{name}:hidden", title, "assistant.hidden", words("assistant.ok"), [],
          [(NO_KEY, home)])
    _note(builder, f"{name}:hide", title, "assistant.hide", None, [],
          [(YES_KEY, ["set assistant 3", HIDDEN_LOG, f"screen {name}:hidden"]),
           (NO_KEY, home)], "tick-ask")
    return f"screen {name}:hide"


def off_notes(builder) -> None:
    """The welcome, and the notes after Off; the wiring's `assistant-start` opens them."""
    words, title, home = builder.words, builder.words("off.title"), "map activities by location"
    fine, ok = words("assistant.fine"), words("assistant.ok")
    _note(builder, "note-welcome", title, "assistant.welcome", ok,
          [(f"01/{ACTIVITIES}", "set assistant 1")],
          [(NO_KEY, ["set assistant 1", "screen note-first-off"])])
    _note(builder, "note-first-off", title, "assistant.off", fine, [], [(NO_KEY, home)])
    _note(builder, "note-off", title, "assistant.off", fine, [],
          [(NO_KEY, _hiding(builder, "note-off", title, home))])


def activity_notes(builder, name: str, title: str, home: str) -> list:
    """The notes after an activity's start, and the steps that choose among them by how
    much of the assistant was seen; ``home`` opens the activity's own screen."""
    words = builder.words
    fine, seen = words("assistant.fine"), [("06", "set assistant 2")]
    _note(builder, f"{name}:help", title, "assistant.help", fine, seen, [(NO_KEY, home)])
    _note(builder, f"{name}:ready", title, "assistant.ready", words("assistant.ok"), seen,
          [(NO_KEY, f"screen {name}:help")])
    _note(builder, f"{name}:again", title, "assistant.help", fine, [],
          [(NO_KEY, _hiding(builder, name, title, home))])
    steps = ["byte 3", ["if assistant == byte", home]]
    for value, which in ((2, "again"), (1, "ready"), (0, "help")):
        steps = [f"byte {value}", ["either assistant == byte", f"screen {name}:{which}",
                                   steps]]
    return steps
