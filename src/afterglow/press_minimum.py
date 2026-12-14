"""A device's `press_minimum`: the fewest frames a press sends, as Logitech's database
gives it (`pressMinRepeats`, corpus_provider._archive_timing).

A command whose press is its hold frame sent fewer times than that is sent that many
times: the hold frame repeated, which every builder lowers as it lowers the protocol's
own press. Logitech's own configurations do this on every remote: a 900 sends Sony
20-bit three times where its device says 3, and a One, 650, 700 or 5xx stores Sony
presses of three frames, as their devices' minimum says. A Sony receiver sent the
protocol's one frame ignored it (a tester's STR-K750P, 2026-11). It raises a press,
never lowers one; a press that is not its hold frame repeated (NEC's frame and ditto)
is left as it is.
"""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy

from . import ir_protocol


def _expanded(occurrences: list[dict]) -> list[dict]:
    return [{key: value for key, value in item.items() if key != "count"}
            for item in occurrences for _ in range(item.get("count", 1))]


# Protocols whose press is one frame and whose hold is another (a short repeat), and
# whose press Logitech's own One, 650, 700 and 5xx files send whole that many times:
# samsung32 at a minimum of 3 is three alike full frames in all 16 such devices in
# the corpus (2026-12-11). NEC1, extended NEC and JVC are not here: Logitech's files
# differ device by device for them (nec-ext at 3 sends 2 or 3 frames, nec1 none more).
PRESS_FRAME_REPEATED = frozenset({"samsung32"})


def raise_presses(devices: list[dict], library=None, *, gspm: bool = False) -> None:
    """Raise, in place, the press of each of ``devices``' commands to its device's
    minimum. With ``gspm``, as Logitech's One, 650, 700 and 5xx files do: a database
    device's own protocols count too, and a `PRESS_FRAME_REPEATED` protocol's press
    frame is sent that many times. The 900 and 1100 repeat the hold frame; their
    ``library`` already holds each device's own protocols (backends/v1.py merges them
    in), so those are raised there too, as Logitech's 900 files raise them."""
    library = library if isinstance(library, Mapping) else ir_protocol.catalog(library)
    for device in devices:
        minimum = device.get("press_minimum")
        if not isinstance(minimum, int) or isinstance(minimum, bool) or minimum < 2:
            continue
        # a database device's commands use the protocols it carries (Logitech's own,
        # `portable_protocol_definitions`), as the GSPM builds lower them
        known = {**library, **(device.get("portable_protocol_definitions") or {})} \
            if gspm else library
        for signal in (device.get("signals") or {}).values():
            if signal.get("kind") != "protocol" or signal["protocol"] not in known:
                continue
            sequence = signal.get("transmission") or known[signal["protocol"]].get(
                "transmission") or {}
            press, hold = _expanded(sequence.get("press") or []), _expanded(
                sequence.get("hold") or [])
            if gspm and signal["protocol"] in PRESS_FRAME_REPEATED and len(press) == 1 \
                    and minimum > 1:
                signal["transmission"] = {**sequence, "press": press * minimum}
                continue
            if (not hold or len(press) % len(hold)
                    or press != hold * (len(press) // len(hold))
                    or len(press) // len(hold) >= minimum):
                continue
            signal["transmission"] = {**sequence, "press": hold * minimum}


def applied(project: dict, library=None) -> dict:
    """``project`` with its devices' presses raised to their minimums; the project
    itself is left as it is."""
    devices = deepcopy(project.get("devices") or [])
    raise_presses(devices, library, gspm=True)
    return {**project, "devices": devices}
