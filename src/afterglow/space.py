"""How much of the remote a built configuration takes, against the remote's own limits.

Each remote's profile (`library/remotes/<id>/profile.json`, "space") lists the measures
that can fill it, each with two limits:

- the **true** limit: where the configuration stops fitting at all (the end of the flash
  area, or the memory a 900 runs out of) - past it nothing is written or saved;
- the **safe** limit: the size known to work, 97% of the true one unless the profile says
  otherwise - up to it nothing is said; between it and the true limit a Flash or an Export
  asks first.

A measure may have a safe limit and no true one (the 1100's memory, found in an emulator
and not yet on a real remote): past it Flash and Export only ask, never refuse.

A remote whose profile has no "space" gets no bar and no warning. The size the remote
reports of itself is never used: it is wrong for several of them (space-bar facts, 2026-12-12).

What is measured is the built configuration, never the project file. Each backend counts
its own (`space_used(payload, profile)`), since only it knows what its payload holds:

- ``image``: bytes the configuration takes in the remote's flash (One, 650/700, 800, 5xx);
- ``memory``: the 900's and 1100's count of what their screen program builds while
  loading the configuration (harmony_pk/ui_memory.py);
- ``zip``: the file as it is sent; the 900 and 1100 hold it whole in working memory while
  it is written;
- ``unpacked``: the files the 900 and 1100 keep, each rounded up as their storage stores it.

The text here is what an owner reads, so it is plain words and plain ASCII.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .i18n import later, tr, translated

SAFE_SHARE = 0.97
KINDS = ("image", "memory", "zip", "unpacked")
NEAR = 0.9                      # the bar turns amber from here, as a cue only

UNDER, OVER_SAFE, OVER_TRUE = "under", "over safe", "over true"
BASES = ("", "emulator")       # where a safe limit was found, if not on a real remote

LABELS = {
    "image": later("Space on the remote"),
    "memory": later("Memory the remote needs to load it"),
    "zip": later("Size of the file sent to the remote"),
    "unpacked": later("Space its files take on the remote"),
}

# the same inside a sentence
NAMED = {
    "image": later("space on the remote"),
    "memory": later("memory the remote needs to load it"),
    "zip": later("size of the file sent to the remote"),
    "unpacked": later("space its files take on the remote"),
}

# What makes each measure smaller - one sentence, said after the amount to remove.
HINTS = {
    "image": later("Pictures, such as favourite logos and icons, usually take the most space, "
                   "then commands."),
    "memory": later("Every device, activity, favourite and screen button adds to it: remove the "
                    "ones you do not use."),
    "zip": later("Pictures take this space: remove logos or backgrounds you do not use."),
    "unpacked": later("Pictures take this space: remove logos or backgrounds you do not use."),
}

# Why a configuration past the true limit cannot be written.
REASONS = {
    "image": later("Writing it would overwrite other parts of the remote's memory."),
    "memory": later("The remote would run out of memory while loading it and stay on a white "
                    "screen."),
    "zip": later("The remote holds the whole file in its working memory while it is written, and "
                 "it would run out."),
    "unpacked": later("Its files would not fit in the remote's storage."),
}


@dataclass(frozen=True)
class Reading:
    """One measure of one built configuration."""

    kind: str
    used: int
    safe: int
    true: int | None             # None: no known limit past the safe one, warn only
    estimated: bool = False      # the true limit is predicted, not tested on a remote
    basis: str = ""              # "emulator": the safe limit was found in one
    unit: str = ""               # what a count counts, said beside its numbers
    reason: str = ""             # why past the true limit cannot be written, where the
    #                              remote's own differs from REASONS
    edge: int | None = None      # where the remote stopped working in use when measured
    #                              (in an emulator for the 1100): warned about more
    #                              strongly past it, never refused

    @property
    def share(self) -> float:
        """Used against the safe limit: 1.0 is a full bar."""
        return self.used / self.safe

    @property
    def zone(self) -> str:
        if self.true is not None and self.used > self.true:
            return OVER_TRUE
        if self.used > self.safe:
            return OVER_SAFE
        return UNDER

    @property
    def counted(self) -> bool:
        """A count (the 900's memory), shown as a percentage, not bytes."""
        return self.kind == "memory"


@dataclass(frozen=True)
class Report:
    readings: tuple

    @property
    def fullest(self) -> Reading:
        return max(self.readings, key=lambda r: r.share)

    @property
    def zone(self) -> str:
        zones = {r.zone for r in self.readings}
        for zone in (OVER_TRUE, OVER_SAFE):
            if zone in zones:
                return zone
        return UNDER

    def over(self, zone: str) -> tuple:
        return tuple(r for r in self.readings if r.zone == zone)


class TooBig(ValueError):
    """A build past its remote's true limit: refused by the build itself, so every way of
    building (the window, tools, tests) stops with the same words. Carries the report for
    the window's dialog and the space bar."""

    def __init__(self, report: "Report", model: str):
        self.report, self.model = report, model
        super().__init__(refusal_line(report, model))


def measures(profile) -> list[dict]:
    return list((getattr(profile, "space", None) or {}).get("measures") or ())


def judge(profile, payload: bytes) -> Report | None:
    """The built payload against the profile's limits; None when the profile has none."""
    wanted = measures(profile)
    if not wanted:
        return None
    from . import backends
    counter = getattr(backends.for_profile(profile), "space_used", None)
    if counter is None:
        raise LookupError(f"{profile.id} has space limits but its backend cannot "
                          "measure a configuration")
    used = counter(payload, profile)
    return Report(tuple(
        Reading(m["id"], int(used[m["id"]]), m["safe"], m.get("true"),
                bool(m.get("estimated")), m.get("basis", ""), m.get("unit", ""),
                m.get("reason", ""), m.get("edge"))
        for m in wanted))


def limit_rows(rows) -> list[dict]:
    """The counts a build made (limits.Limit rows, limits.py), one per kind of thing
    counted - the place closest to its maximum - as {"name", "used", "maximum"} for the
    Limits marker: 'Device "TV": commands', 250, 255. The place comes first, as the
    limits message says it ("Font 2 has 300 different characters in its names"), and a
    label's explanation in brackets is left to that message."""
    from . import limits
    return [{"name": f"{row.where[:1].upper()}{row.where[1:]}: "
                     f"{row.label.split(' (')[0]}",
             "used": row.used, "maximum": row.maximum}
            for row in limits.most(rows or ()).values() if row.maximum]


def judge_file(profile, path) -> Report | None:
    from pathlib import Path

    from . import ezhex
    if not measures(profile):          # no limits: the file is not even read
        return None
    return judge(profile, ezhex.read(Path(path).read_bytes()).payload)


# --- words --------------------------------------------------------------------------

def size(n: int, like: int | None = None, limit: int | None = None) -> str:
    """A size as an owner reads it, the one way every place writes one - the bar, its
    tooltip and popup, the window's heading and its parts, and the dialogs: KB under a
    megabyte (rounded up, at least 1), else MB, to two decimals under 10 MB and one from
    there. `like`, the size it is said beside ("X of Y"), so both take the same decimals.

    A size that is not the limit it is read against (`limit`, else `like`) never reads
    the same as it: rounding made 11,987 KB free of a 12 MB safe size "12.0 MB", the
    whole limit. Such a size is said in whole KB instead, rounded away from the limit."""
    text = _size(n, like)
    against = like if limit is None else limit
    if against is not None and n != against and text == _size(against, like):
        kb = n / 1000
        text = f"{math.floor(kb) if n < against else math.ceil(kb):,} KB"
    return text


def _size(n: int, like: int | None) -> str:
    if n < 1_000_000:
        return f"{max(1, math.ceil(n / 1000)):,} KB"
    return f"{n / 1_000_000:.{1 if (like or n) >= 10_000_000 else 2}f} MB"


def percent(reading: Reading, n: int | None = None) -> int:
    return math.floor(100 * (reading.used if n is None else n) / reading.safe)


def share_shown(reading: Reading) -> str:
    """A count's percentage of its safe limit, as every place says it - the bar, its
    tooltip and popup, the window's heading and the warning. One rule:

    - past the safe limit, rounded up, as "Over by N%" is (needed): an overrun is never
      said smaller than it is;
    - under it, to the nearest whole percent, but never 100 while it is under;
    - under 10%, to one decimal, so the heading agrees with the parts listed under it
      (2,286 of 40,000 is 5.7%, the parts' 5.7%, not 5%), and never 0.0 when there is
      something.
    """
    if reading.used > reading.safe:
        return str(needed(reading))
    exact = 100 * reading.used / reading.safe
    if exact < 10:
        return f"{max(0.1, math.floor(exact * 10 + 0.5) / 10):.1f}" if reading.used else "0"
    return str(min(99 if reading.used < reading.safe else 100, math.floor(exact + 0.5)))


def needed(reading: Reading) -> int:
    """A count past its safe limit as a percentage, rounded as "Over by N%" is, so the
    two always add up to 100 + N."""
    return 100 + max(1, math.ceil(100 * (reading.used - reading.safe) / reading.safe))


def amount(reading: Reading, n: int) -> str:
    """`n` in the reading's own unit: bytes, or percent of the safe limit for a count."""
    if reading.counted:
        return f"{max(1, math.ceil(100 * n / reading.safe))}%"
    return size(n)


def removal(reading: Reading, n: int) -> str:
    """How much to take out, never more than all of it: a size as itself; a count in its
    unit with its share of this configuration ("934,483 entries in its configuration
    file (96% of it)"), or that share alone where the count has no unit. A share of the
    safe limit read "remove at least 2337%" on a big 1100."""
    if not reading.counted:
        return size(n)
    # rounded up, so "at least" stays true without an "about" beside it
    share = min(100, max(1, math.ceil(100 * n / reading.used)))
    if not reading.unit:
        return tr("{percent}% of it", percent=share)
    # tr: how much to remove: "934,483 entries in its configuration file (96% of it)"
    return tr("{count} {things} ({percent}% of it)", count=f"{n:,}",
              things=translated(reading.unit), percent=share)


def estimated(limit: str) -> str:
    """A limit that is worked out, not met: "12.0 MB (estimated)"."""
    return tr("{limit} (estimated)", limit=limit)


def bar_text(reading: Reading) -> str:
    """The text inside the bar: nothing about the true limit."""
    if reading.used > reading.safe:
        # tr: inside the space bar, which is short: past the safe size by {amount}
        return tr("Over by {amount}", amount=amount(reading, reading.used - reading.safe))
    if reading.counted:
        # tr: inside the space bar, which is short
        return tr("Memory {percent}%", percent=share_shown(reading))
    return of_safe(reading)


def of_safe(reading: Reading) -> str:
    """A size against its safe limit as the bar and the window's heading both write it.
    Each number takes the unit its own value needs: under a megabyte in KB (rounded up,
    at least 1), so an 11 KB file is never "0.0 of 12.0 MB"; from a megabyte in MB
    ("1.20 of 1.72 MB", the unit said once when both are)."""
    safe_kb = reading.safe < 1_000_000                 # the 5xx: everything in KB
    if safe_kb:
        return tr("{used} of {safe}", used=math.ceil(reading.used / 1000),
                  safe=f"{math.ceil(reading.safe / 1000)} KB")
    used, safe = size(reading.used, like=reading.safe), size(reading.safe)
    if used.endswith(" MB"):
        used = used[:-3]                     # "1.20 of 1.72 MB": the unit said once
    # tr: inside the space bar, which is short: "1.20 of 1.72 MB"
    return tr("{used} of {safe}", used=used, safe=safe)


def _counts(r: Reading) -> str:
    """A count's own numbers, after its percentage, where the profile says what it counts."""
    return tr("({used} of {safe} {things})", used=f"{r.used:,}", safe=f"{r.safe:,}",
              things=translated(r.unit)) if r.unit else ""


def bar_tooltip(report: Report, model: str) -> str:
    lines = [tr("How much of the {model} this configuration takes, measured on the "
                "configuration as it would be built now.", model=model)]
    for r in sorted(report.readings, key=lambda r: -r.share):
        label = translated(LABELS[r.kind])
        if r.counted:
            lines.append(" ".join(filter(None, (
                tr("{measure}: {percent}% of what is known to be safe", measure=label,
                   percent=share_shown(r)), _counts(r)))))
        else:
            # tr: {size} is "1.20 of 1.72 MB"
            lines.append(tr("{measure}: {size} known to be safe", measure=label,
                            size=of_safe(r)))
    return "\n".join([*lines, tr("Click for details.")])


def _numbers(r: Reading, model: str) -> str:
    if r.counted:
        percent = share_shown(r)
        if r.unit:
            return tr("Safe for a {model}: up to 100%. This configuration: {percent}% {counts}.",
                      model=model, percent=percent, counts=_counts(r))
        return tr("Safe for a {model}: up to 100%. This configuration: {percent}%.",
                  model=model, percent=percent)
    return tr("Safe size for a {model}: {safe}. This configuration: {used}.", model=model,
              safe=size(r.safe), used=size(r.used))


def past_edge(r: Reading) -> bool:
    return r.edge is not None and r.used > r.edge


def _past_edge_said(r: Reading, model: str) -> str:
    """Past the measured edge of a remote's memory in use: what happened there."""
    memory, emulator = r.kind == "memory", r.basis == "emulator"
    past = tr("That happens from about {percent}% of the safe size, and this configuration is "
              "past it.", percent=percent(r, r.edge))
    if emulator:                        # the emulator said once, with what it is not
        said = tr("In an emulator running the remote's own software, a {model} this full "
                  "starts, but its buttons stop working and no activity can be started.",
                  model=model) if memory else \
            tr("In an emulator running the remote's own software, a {model} this full does "
               "not work.", model=model)
        return f"{said} {past} " + tr(
            "It has not been tried on a real {model} yet, so Afterglow warns but does not stop "
            "you.", model=model)
    said = tr("When it was tried, a {model} this full starts, but its buttons stop working and "
              "no activity can be started.", model=model) if memory else \
        tr("When it was tried, a {model} this full does not work.", model=model)
    return f"{said} {past} " + tr("Afterglow warns but does not stop you.")


def _still_fits(r: Reading, model: str) -> str:
    if past_edge(r):
        return _past_edge_said(r, model)
    if r.true is None:
        if r.basis == "emulator":
            return tr("It may still load. The safe size was found in an emulator running the "
                      "remote's own software, not yet on a real {model}, and no hard limit is "
                      "known, so Afterglow warns but does not stop you.", model=model)
        return tr("It may still load. The safe size is the most known to work, and no hard "
                  "limit is known, so Afterglow warns but does not stop you.")
    if r.kind == "memory":
        if r.estimated and r.basis == "emulator":
            return tr("It may still load: in an emulator running the remote's own software a "
                      "{model} worked up to about {percent}% of the safe size. Nobody has "
                      "tested one this full on a real remote.", model=model,
                      percent=percent(r, r.true))
        if r.estimated:
            return tr("It may still load, but the {model}'s limit is estimated: nobody has "
                      "tested it on a real remote.", model=model)
        return tr("It may still load - the {model} runs out at about {percent}% - but nobody "
                  "has tested one this close to it.", model=model, percent=percent(r, r.true))
    return tr("It still fits - the remote's limit is {limit} - but nobody has tested a "
              "configuration this close to it on a real remote.", limit=size(r.true))


def warning(report: Report, model: str) -> tuple[str, str, str]:
    """Between the safe and the true limit: (title, heading, body)."""
    over = sorted(report.over(OVER_SAFE), key=lambda r: -r.share)
    first = over[0]
    excess = amount(first, first.used - first.safe)
    if past_edge(first):
        heading = (tr("This configuration is past where the {model} stopped working in an "
                      "emulator.", model=model) if first.basis == "emulator" else
                   tr("This configuration is past where the {model} stopped working in use.",
                      model=model))
    elif first.counted:
        heading = tr("This configuration needs {percent} more of the remote's memory than is "
                     "known to be safe.", percent=excess)
    else:
        heading = tr("This configuration is {size} over the size known to be safe for this "
                     "remote.", size=excess)
    parts = [f"{_numbers(first, model)} {_still_fits(first, model)}"]
    parts.append((tr("What could happen: the remote starts, but you cannot use it.")
                  if past_edge(first) else
                  tr("What could happen: the remote may not start the configuration properly."))
                 + " " + tr(
                     "If so, write back the copy of its previous configuration (Read from Remote "
                     "saves one; Afterglow saves one before writing to an experimental remote)."))
    for r in over:
        remove = removal(r, r.used - r.safe)
        parts.append((tr("To get under the safe size, remove at least {amount} ({measure}).",
                         amount=remove, measure=translated(NAMED[r.kind])) if len(over) > 1 else
                      tr("To get under the safe size, remove at least {amount}.", amount=remove))
                     + " " + translated(HINTS[r.kind]))
    parts[-1] += " " + tr("Click the space bar at the bottom of the window to see each measure.")
    return tr("Over the safe size"), heading, "\n\n".join(parts)


def _why(r: Reading) -> str:
    """Why a configuration past this measure's true limit cannot be written."""
    return translated(r.reason or REASONS[r.kind])


def refusal(report: Report, model: str, action: str) -> tuple[str, str, str]:
    """Past the true limit: (title, heading, body). `action` is "flashed" or "saved"."""
    over = sorted(report.over(OVER_TRUE), key=lambda r: -r.used / r.true)
    heading = (tr("This configuration does not fit on the remote, so it was not flashed.")
               if action == "flashed" else
               tr("This configuration does not fit on the remote, so it was not saved."))
    parts = []
    for r in over:
        limit = f"{percent(r, r.true)}%" if r.counted else size(r.true)
        if r.estimated:
            limit = estimated(limit)
        if r.counted:
            said = tr("It needs {percent}% of the memory known to be safe, as the space bar "
                      "shows, and the {model} runs out at about {limit}.", percent=needed(r),
                      model=model, limit=limit)
        else:
            said = tr("{measure}: {used}, over the safe size of {safe} as the space bar shows, "
                      "and over the remote's limit of {limit}.",
                      measure=translated(LABELS[r.kind]), used=size(r.used), safe=size(r.safe),
                      limit=limit)
        parts.append(f"{said} {_why(r)}")
        parts.append(tr("Remove at least {fits} to make it fit, or {safe} to get back under the "
                        "safe size.", fits=removal(r, r.used - r.true),
                        safe=removal(r, r.used - r.safe)) + " " + translated(HINTS[r.kind]))
    return tr("Too big for the remote"), heading, "\n\n".join(parts)


def count_refusal(said: str, model: str, action: str) -> tuple[str, str, str]:
    """Over a count limit (limits.TooMuch, whose message `said` lists what and where):
    (title, heading, body), as `refusal` says a size. `action` is "flashed" or "saved"."""
    return (tr("Too much for the remote"),
            tr("This configuration has more than the {model} can hold, so it was not flashed.",
               model=model) if action == "flashed" else
            tr("This configuration has more than the {model} can hold, so it was not saved.",
               model=model), said)


def refusal_line(report: Report, model: str) -> str:
    """The refusal in one line, for a write that has no dialog to show (prewrite)."""
    over = report.over(OVER_TRUE)
    if not over:
        return ""
    parts = []
    for r in over:
        # tr: one of a list, after "This configuration does not fit on the remote:"
        said = tr("{measure} is {amount} past the {model}'s limit",
                  measure=translated(NAMED[r.kind]), amount=amount(r, r.used - r.true),
                  model=model)
        parts.append(estimated(said) if r.estimated else said)
    return (tr("This configuration does not fit on the remote: {reasons}.",
               reasons="; ".join(parts)) + " "
            + tr("Remove at least {amounts} and build it again.",
                 amounts="; ".join(removal(r, r.used - r.true) for r in over))
            + " " + translated(HINTS[over[0].kind]))
