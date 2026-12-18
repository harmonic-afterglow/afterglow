"""The 600/650/665/700 action queue holds 40 instructions and drops what does not fit, and
running a list puts all of it at the head of the queue at once (Danny Bloe's reading of
the firmware, harmony-explorations' queue.ts and actions.md). A list longer than any of
Logitech's (14) is built as a chain of lists of at most 8, called in order, as the One's
builder does; the original keeps its number, and an import reads the chain back as the
sequence it was."""
from __future__ import annotations

import contextlib
import io
import struct
from pathlib import Path

import pytest

import projects
from afterglow import importer
from afterglow.backends.harmony_650 import compose

ROOT = Path(__file__).resolve().parents[1]
CALL = compose.OBJECT_ATOM


def _body(atoms):
    return compose.object_body(atoms)


def _atoms(body):
    return [struct.unpack_from("<HB", body, 1 + 3 * k) for k in range(body[0])]


def _flat(bodies, index, originals=1):
    """What running object `index` sends to the queue, the chain's calls followed (its
    parts come after the `originals` objects there were)."""
    out = []
    for operand, category in _atoms(bodies[index]):
        if category == CALL and originals <= operand < len(bodies):
            out.extend(_flat(bodies, operand, originals))
        else:
            out.append((operand, category))
    return out


def test_a_list_of_logitech_s_length_is_left_alone():
    bodies = [_body([(k, 0x7D) for k in range(compose.CHAIN_PAST)])]
    assert compose.chained_objects(bodies) == bodies


def test_a_long_list_keeps_its_number_and_its_order():
    atoms = [(k, 0x7D) for k in range(40)]
    bodies = compose.chained_objects([_body([(9, 0x1F)]), _body(atoms)])
    assert bodies[0] == _body([(9, 0x1F)])
    assert all(body[0] <= compose.CHAIN_ATOMS for body in bodies)
    assert [category for _o, category in _atoms(bodies[1])] == [CALL] * 5
    assert _flat(bodies, 1, originals=2) == atoms


def test_a_very_long_list_becomes_a_tree_no_wider_than_a_part():
    atoms = [(k, 0x7D) for k in range(255)]
    bodies = compose.chained_objects([_body(atoms)])
    assert all(body[0] <= compose.CHAIN_ATOMS for body in bodies)
    assert _flat(bodies, 0) == atoms


@pytest.mark.parametrize("held, follows", [
    ((0x0105, 0x71), 1),            # a test and the one instruction it decides
    ((0x8105, 0x71), 2),            # a two-armed test and both its arms
    ((0x0C05, 0x70), 1),
    (compose.DEFER, 1),             # "wait until sent" and what it holds back
    ((0xFFFF, 0x07), 1),            # a silent mark and the write it silences
])
def test_nothing_is_cut_from_the_instruction_it_acts_on(held, follows):
    for at in range(compose.CHAIN_ATOMS - 3, compose.CHAIN_ATOMS + 1):
        atoms = [(k, 0x7D) for k in range(at)] + [held] + [
            (0x100 + k, 0x7D) for k in range(20)]
        bodies = compose.chained_objects([_body(atoms)])
        assert _flat(bodies, 0) == atoms
        part = next(_atoms(body) for body in bodies[1:] if held in _atoms(body))
        place = part.index(held)
        assert len(part) > place + follows, (held, at)


def _project(steps):
    project = projects.project_for("harmony-650")
    sends = [("tv", "Menu"), ("amp", "VolumeUp"), ("bd", "Play"), ("tv", "Guide")]
    macro = [["command", *sends[k % len(sends)]] for k in range(steps)]
    project["activities"][0]["soft_buttons"] = [{"label": "Long", "macro": macro}]
    return project, macro


@pytest.mark.parametrize("steps", [40, 120])
def test_a_long_sequence_round_trips(steps, tmp_path):
    from afterglow.build_service import ConfigBuildService
    project, macro = _project(steps)
    out = tmp_path / "long.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        back = importer.import_file(out).project
    labels = {d["id"]: d["label"] for d in project["devices"]}
    want = [[labels[device], command] for _c, device, command in macro]
    watch = next(a for a in back["activities"] if a["label"] == "Watch TV")
    long = next(b for b in watch["soft_buttons"]
                if isinstance(b, dict) and b.get("label") == "Long")
    ids = {d["id"]: d["label"] for d in back["devices"]}
    assert [[ids[step[1]], step[2]] for step in long["macro"]] == want


def test_the_sample_household_is_not_changed_by_chaining(monkeypatch):
    """Nothing in an ordinary project is longer than Logitech's lists."""
    from afterglow import paths
    from afterglow.backends.harmony_650 import catalogue
    import test_harmony_650

    def image():
        household = test_harmony_650._household()
        return compose.Image(household, paths.scaffolds("harmony-650"),
                             (0, 0, 12, 0, 0, 2026),
                             catalogue.for_project(household)).build()
    chained = image()
    monkeypatch.setattr(compose, "CHAIN_PAST", 10_000)
    assert image() == chained
