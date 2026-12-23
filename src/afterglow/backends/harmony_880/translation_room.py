"""Which words of a translation do not fit where the remote draws them.

The build draws them all the same, cut short or over what stands beside them, so its log
names each: a translator can shorten it (locale/README.md). A text with a name put in it
is not looked at, since what it needs is up to the name. The places are the scaffold's
`layout`; one with no place for the Remote Assistant's notes has no assistant, and its words
are not looked at either.
"""
from __future__ import annotations

from .catalogue import Words
from .pages import WIDTH
from .typeset import CUT

TITLES = ("activities.title", "devices.title", "off.title", "off.help-title", "options.title",
          "time.year", "time.month", "time.day", "time.hour", "time.minute")
CELLS = ("activities.options", *(f"month.{number}" for number in range(12)))
ROWS = ("options.slides", "options.time", "options.done")
ASSISTANT_ROWS = ("options.assistant-on", "options.assistant-off")
NOTES = ("assistant.welcome", "assistant.off", "assistant.ready", "assistant.help",
         "assistant.hide", "assistant.hidden")
MOST_ROW_LINES, MOST_NOTE_LINES = 2, 7


def notes(words, fonts, layout: dict, cells: tuple = ()) -> list[str]:
    """A line for each of ``words`` that is too long, none for English. ``cells`` are
    messages this remote draws beside a key and others do not."""
    if words.language == "en":
        return []
    out, english = [], Words()

    def say(key: str, what: str) -> None:
        if words(key) != english(key):       # what is not translated is not its translator's
            out.append(f"{words.language}.po, {key}: {words(key)!r} {what}")

    for key, role, room in _single_lines(fonts, layout):
        width = fonts.width(words(key), role)
        if width > room:
            say(key, f"is {width} pixels wide and has room for {room}")
    for key in (*CELLS, *cells):
        lines = fonts.label(words(key), "label", layout["cell"]["room"], words=True)
        if any(line.endswith(CUT) for line in lines):
            say(key, "is cut")
    wrapped = [(ROWS, "label", layout["row"]["room"], MOST_ROW_LINES)]
    if "note" in layout:
        wrapped = [(ASSISTANT_ROWS, "label", layout["row"]["room"], MOST_ROW_LINES), *wrapped,
                   (NOTES, "note", WIDTH - 2 * layout["note"]["margin"], MOST_NOTE_LINES)]
    for keys, role, room, most in wrapped:
        for key in keys:
            lines = fonts.wrapped(words(key), role, room)
            if len(lines) > most or any(line.endswith(CUT) for line in lines):
                say(key, f"takes more than the {most} lines it has room for")
    return out


def _single_lines(fonts, layout: dict) -> list[tuple[str, str, int]]:
    """What is drawn in one line: its message, its font and its room."""
    bar, note, answer = layout["bar"], layout.get("note"), layout["answer"]
    clock, right = bar["clock"], layout["cell"]["right"]
    before_the_hour = clock["minute"] - fonts.width("22:", "clock") - clock["weekday"]
    return [
        *((key, "title", right - bar["title"][0]) for key in TITLES),
        *((f"weekday.{day}", "clock", before_the_hour) for day in range(7)),
        *((key, "clock", clock["width"] - clock["half"]) for key in ("clock.am", "clock.pm")),
        ("page.of", "counter", layout["footer"]["of"][1]),
        *([("assistant.heading", "heading", WIDTH - 2 * note["margin"]),
           *((key, "note", note["go_on"][0] - note["margin"])
             for key in ("assistant.fine", "assistant.ok"))] if note else ()),
        ("answer.yes", "answer", answer["yes"][1]), ("answer.no", "answer", answer["no"][1]),
        ("answer.ok", "answer", answer["only"][1]),
    ]
