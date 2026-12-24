"""How much of each counted thing a project uses on its remote, against what the remote's
format can hold: the commands on a device, the steps in a macro, the characters in a font.

A backend says what it counts with an optional ``limits(project, profile)`` returning
`Limit` rows, one per place measured (each device, each activity, the whole project).
Nothing is checked while a project is edited. A build calls `check`, which refuses one
that is over anywhere, naming each place in the user's own words, as the size checks
do; the same rows give the "used / maximum" a remote's space display shows (the largest
`used` per key is the one that matters).

Remote-agnostic: the numbers and the wording of what each one counts are the backend's.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import NamedTuple

from .i18n import tr


class Limit(NamedTuple):
    key: str            # stable id of what is counted, e.g. "commands_per_device"
    label: str          # what is counted, in the user's words: "commands"
    used: int           # how many this place uses
    maximum: int        # the most the remote can hold
    where: str          # the place, by its label: 'device "AV Receiver"', "the project"
    advice: str = ""    # what to do when over: "Remove commands it does not need."


class TooMuch(ValueError):
    """A project over one or more of its remote's limits; the message lists them."""

    def __init__(self, rows: list[Limit]):
        self.rows = rows
        super().__init__(message(rows))


def over(rows) -> list[Limit]:
    """The rows past their maximum, the furthest over first within each key."""
    return sorted((row for row in rows if row.used > row.maximum),
                  key=lambda row: (row.key, row.maximum - row.used))


def message(rows) -> str:
    """Each row over its maximum, said plainly: what, where, how many, and what to do."""
    lines = []
    for row in over(rows):
        # tr: 'Device "TV" has 300 commands; this remote holds at most 255.' - {things} is
        # one of the counts said elsewhere, such as "commands"; word it so that all fit
        line = tr("{place} has {used} {things}; this remote holds at most {maximum}.",
                  place=_sentence_start(row.where), used=f"{row.used:,}", things=row.label,
                  maximum=f"{row.maximum:,}")
        lines.append(f"{line} {row.advice}".rstrip())
    if not lines:
        return ""
    if len(lines) == 1:
        return lines[0]
    return tr("This project is more than the remote can hold:") + "\n" + "\n".join(
        f"  - {line}" for line in lines)


def device(name) -> str:
    """The place a device is, as most backends say it."""
    return tr('Device "{name}"', name=name)


def _sentence_start(where: str) -> str:
    """The place as the start of a sentence: 'device "AVR"' -> 'Device "AVR"'."""
    return where[:1].upper() + where[1:]


def check(rows) -> None:
    """Refuse a build that is over any limit (TooMuch), or do nothing."""
    rows = list(rows or ())
    if over(rows):
        raise TooMuch(rows)


def most(rows) -> dict[str, Limit]:
    """Per key, the row closest to (or furthest past) its maximum: what a space display
    shows as used / maximum."""
    out: dict[str, Limit] = {}
    for row in rows or ():
        best = out.get(row.key)
        if best is None or row.used * best.maximum > best.used * row.maximum:
            out[row.key] = row
    return out


# rows the generator counts while a `recording()` is open (limits() of a backend)
_recorded: ContextVar[list | None] = ContextVar("afterglow_limits", default=None)


@contextmanager
def recording():
    """Collect every `count` a generator makes while this is open: a backend's limits()
    runs its own build under it, so the build's own checks are the only counting."""
    rows: list[Limit] = []
    token = _recorded.set(rows)
    try:
        yield rows
    finally:
        _recorded.reset(token)


def count(key: str, label: str, used: int, maximum: int, where: str,
          advice: str = "") -> None:
    """One count where a generator writes it: recorded for limits(), and refused
    (TooMuch) when over, so the build stops in plain words, not at the byte. Also where
    a build no one wants any more stops (cancel.py): every builder calls this as it goes,
    and stopping here is as safe as a count past its maximum."""
    from . import cancel
    cancel.checkpoint()
    row = Limit(key, label, int(used), int(maximum), where, advice)
    rows = _recorded.get()
    if rows is not None:
        rows.append(row)
    if row.used > row.maximum:
        raise TooMuch([row])


def measured(build) -> list[Limit]:
    """The rows `build()` counts, stopping at the first one over (whose row is the last)."""
    with recording() as rows:
        try:
            build()
        except TooMuch:
            pass
    return rows
