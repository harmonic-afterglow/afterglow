"""A 5xx activity longer than the remote's action queue (40 instructions) is built as a
chain, and one that fits is left as it is: Logitech's own 5xx objects reach 14 atoms."""
from __future__ import annotations

import pytest

from afterglow.backends.harmony_555 import generate, importing

from test_harmony_5xx import _built, _household, _imported


def _long(steps: int) -> dict:
    project = _household()
    player = project["devices"][1]["id"]
    names = ["Play", "Stop", "Menu"]
    project["activities"][1]["enter"] = [
        ["command", player, names[n % 3]] for n in range(steps)]
    return project


@pytest.mark.parametrize("steps", [41, 60, 120])
def test_a_sequence_past_the_queue_is_chained_and_reads_back_whole(steps, tmp_path):
    project = _long(steps)
    image = _built(project)
    read = importing.Image(image)
    assert not read.unreadable
    assert max(len(item["atoms"]) for item in read.objects) <= generate.QUEUE_ATOMS
    back = _imported(image, tmp_path)
    enter = back["activities"][1]["enter"]
    assert [step[2] for step in enter] == [step[2] for step in project["activities"][1]["enter"]]


@pytest.mark.parametrize("steps", [1, 14, 30])
def test_a_sequence_that_fits_the_queue_is_built_as_before(steps, monkeypatch):
    project = _long(steps)
    chained = _built(project)
    monkeypatch.setattr(generate, "QUEUE_ATOMS", 10 ** 6)
    assert _built(project) == chained
