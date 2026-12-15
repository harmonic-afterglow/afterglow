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
        as_library_twin(device, library)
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


def as_library_twin(device: dict, library=None) -> None:
    """Build, in place, each of ``device``'s IRP-typed codes as the library protocol that
    sends the very same frame more times a press, where there is one.

    A Sony 12, 15 or 20 code typed by its IRP name compiles to one frame a press - the
    IRP's own - while the library's Sony sends three, as Sony's remotes do and Sony
    receivers need: a tester's STR-K750P ignored a single frame (2026-11), and Logitech's
    900 files send Sony three times where the device's minimum says so. Imported back,
    the same code is read as the library's Sony, so a first build and its rebuild sent
    1 and 3 frames a tap (afterglow-research/nec2-roundtrip-2026-12-14/report.md). Built
    as that library protocol, the first build sends what the rebuild sends. Only an IRP
    code whose press is its one hold frame is changed, and only to a protocol that
    renders the same frame exactly (`library_twin`); the project keeps the code as it
    was typed - this runs on a build's own copy."""
    from . import ir_signal, irp_portable
    known = {**(library if isinstance(library, Mapping) else ir_protocol.catalog(library)),
             **(device.get("portable_protocol_definitions") or {})}
    for signal in (device.get("signals") or {}).values():
        if signal.get("kind") != "protocol" or not irp_portable.is_compiled(
                signal.get("protocol")) or signal["protocol"] not in known:
            continue
        sequence = signal.get("transmission") or known[signal["protocol"]].get(
            "transmission") or {}
        press, hold = _expanded(sequence.get("press") or []), _expanded(
            sequence.get("hold") or [])
        if len(hold) != 1 or press != hold:
            continue
        twin = library_twin(signal, known)
        if twin is not None:
            name, provenance = signal.get("name"), signal.get("provenance")
            signal.clear()
            signal.update(ir_signal.protocol_signal(
                twin[0], twin[1], name=name,
                **({"provenance": provenance} if provenance else {})))


def _repeats(spec: dict) -> int:
    """How many times a protocol's press sends its one hold frame; 0 if it is not that."""
    sequence = spec.get("transmission") or {}
    press, hold = _expanded(sequence.get("press") or []), _expanded(
        sequence.get("hold") or [])
    if len(hold) != 1 or not press or press != hold * len(press):
        return 0
    return len(press)


def _hold_frame(signal: dict, library) -> tuple | None:
    try:
        rendered, _state = ir_protocol.render_transmission(
            {**signal, "transmission": None} if "transmission" in signal else signal,
            phase="hold", library=library)
    except (LookupError, ValueError, KeyError):
        return None
    return rendered.get("carrier_hz"), tuple(rendered.get("pulses_us") or ())


def library_twin(signal: dict, known) -> tuple[str, dict, int] | None:
    """(library protocol, its parameters, how many frames its press sends) for the one
    whose hold frame is ``signal``'s exactly, among the library's protocols that send
    that frame more than once a press; None if there is none.

    Its parameters are found bit by bit: each one bit of each parameter, rendered alone,
    changes some of the frame's durations, and the signal's frame says which way each
    went (the last space, which fills the frame to its period, aside). Whatever is found
    is then rendered whole and kept only if every duration and the carrier match."""
    from . import ir_signal
    target = _hold_frame(signal, known)
    if not target or not target[1]:
        return None
    shipped = ir_protocol.catalog()
    for protocol_id, spec in sorted(shipped.items()):
        repeats = _repeats(spec)
        if repeats < 2:
            continue
        fields = spec.get("parameters") or {}

        def frame(values):
            return _hold_frame(ir_signal.protocol_signal(protocol_id, values), shipped)
        zero = {name: 0 for name in fields}
        base = frame(zero)
        if not base or base[0] != target[0] or len(base[1]) != len(target[1]):
            continue
        values, ok = dict(zero), True
        for name, field in fields.items():
            for bit in range(int(field.get("bits", 8))):
                probe = frame({**zero, name: 1 << bit})
                if not probe or len(probe[1]) != len(base[1]):
                    ok = False
                    break
                # the frame's last space fills up to its period, so every bit moves it:
                # it is left to the whole frame's check below
                moved = [at for at, (a, b) in enumerate(zip(base[1][:-1], probe[1][:-1]))
                         if a != b]
                if all(target[1][at] == probe[1][at] for at in moved) and moved:
                    values[name] |= 1 << bit
                elif not all(target[1][at] == base[1][at] for at in moved):
                    ok = False
                    break
            if not ok:
                break
        if ok and frame(values) == target:
            return protocol_id, values, repeats
    return None
