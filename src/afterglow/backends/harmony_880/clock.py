"""An 880's clock, and the screens that set it: a year, a month, a day of that month, an
hour and a minute, each a list to choose from that opens on the time it is.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

import datetime

from .linking import Node

FIRST_YEAR = 2000                # the year variable counts from here
YEARS_AHEAD = 6
HIGHEST = {"second": 59, "minute": 59, "hour": 23, "day": 30, "weekday": 6, "month": 11}


def stamp(when: datetime.datetime) -> dict:
    """A moment as the clock's variables and the build date count it: days and months from
    0, and the week from Sunday."""
    return {"second": when.second, "minute": when.minute, "hour": when.hour,
            "day": when.day - 1, "weekday": (when.weekday() + 1) % 7, "month": when.month - 1,
            "year": when.year - FIRST_YEAR}


def hour_text(hour: int, twelve: bool) -> str:
    return str(hour % 12 or 12) if twelve else f"{hour:02d}"


def program(pages, twelve: bool) -> Node:
    """The status bar's clock: the weekday, the hour and the minute, and AM or PM."""
    # the hour ends where the minute begins
    words, bar = pages.words, pages.layout["bar"]
    at = bar["clock"]

    def step(variable: str, texts: list[tuple], x: int, then: Node | None,
             ends: bool = False) -> Node:
        """A switch that draws one of ``texts`` from ``x``, or up to it, each going on at
        ``then``."""
        cases, ranges = [], []
        for low, high, text in texts:
            on = pages.drawing()
            on.text(text, x - ends * pages.fonts.width(text, "clock"), at["y"], "clock")
            node = on.end(then=then)
            if low == high:
                cases.append((low, node))
            else:
                ranges.append((low, high, node))
        on = pages.drawing()
        on.switch(variable, cases, ranges)
        return on.end(then=then)
    then = step("hour", [(0, 11, words("clock.am")), (12, 23, words("clock.pm"))], at["half"],
                None) if twelve else None
    then = step("minute", [(n, n, f"{n:02d}") for n in range(60)], at["minute"], then)
    then = step("hour", [(n, n, hour_text(n, twelve) + ":") for n in range(24)],
                at["minute"], then, ends=True)
    then = step("weekday", [(n, n, words(f"weekday.{n}")) for n in range(7)], at["weekday"], then)
    on = pages.drawing()
    on.region(pages.pictures["status-bar"], 0, 0, at["width"], bar["height"])
    return on.end(then=then)


def place(builder, year: int, twelve: bool) -> str:
    """Set Time's screens, last first; returns the first one's name. ``year`` is the one
    the image is built in: the list offers the one before it and the next few."""
    words = builder.words

    def screen(name: str, part: str, choices: list[tuple[str, int]], then, base: int = 0,
               after: tuple = ()) -> str:
        """One list. ``then`` is the screen each value leads to; ``base`` is the value of
        its first choice."""
        page = f"{len(builder.codes):04X}"           # which page a value is on, and where
        load = [f"load {part}", *([f"79:{0x10000 - base:04X}"] if base else [])]
        inside = [f"77:{page}", f"78:{page}", ["if entry s7 number", "00:0000"], "byte 0",
                  "shown entry", "over entry", "map highlight by entry"]
        rows = [("06", ["start tick-menu", [*load, f"77:{page}", "1F:F776"]]),
                ("07", "stop tick-menu"), (builder.key("Help"), "00:0000"),
                ("29", ["07:FFF7", ["1F:E700", "store entry", *load, f"77:{page}",
                                    ["if entry == number", [*load, "store entry", *load,
                                                            inside]]]])]
        cells = [(text, [["07:FFFF", f"set {part} {value}"], *after,
                         f"screen {then(value) if callable(then) else then}"])
                 for text, value in choices]
        builder.list_screen(name, words(f"time.{part}"), rows, cells, kind=1, words=True)
        return name
    minute = screen("time-minute", "minute", [(f"{n:02d}", n) for n in range(60)],
                    "options", after=("07:FFF9",))
    half = (lambda n: " " + words("clock.pm" if n > 11 else "clock.am")) if twelve \
        else lambda _n: ""
    hour = screen("time-hour", "hour", [(f"{hour_text(n, twelve)}:00{half(n)}", n)
                                        for n in range(24)], minute)
    days = {count: screen(f"time-day-{count}", "day", [(str(n + 1), n) for n in range(count)],
                          hour, after=("07:FFF8",)) for count in (28, 29, 30, 31)}
    lengths = {leap: [days[31], days[29 if leap else 28], *(
        days[30 if month in (3, 5, 8, 10) else 31] for month in range(2, 12))]
        for leap in (False, True)}
    months = {leap: screen(f"time-month-{'leap' if leap else 'plain'}", "month",
                           [(words(f"month.{n}"), n) for n in range(12)],
                           lengths[leap].__getitem__) for leap in (False, True)}
    first = year - 1 - FIRST_YEAR
    return screen("time-year", "year", [(str(FIRST_YEAR + n), n) for n in
                                        range(first, first + YEARS_AHEAD + 2)],
                  lambda n: months[(FIRST_YEAR + n) % 4 == 0], base=first)
