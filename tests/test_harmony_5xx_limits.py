"""What a 5xx cannot hold is refused by name, before anything is written."""
from __future__ import annotations

import pytest

from afterglow import ir_signal, remotes
from afterglow.backends.harmony_555 import backend

from test_harmony_5xx import _built, _project


def _many_blocks(count: int) -> dict:
    """A recording whose every mark and space differ: ``count`` distinct pulse blocks."""
    pulses = []
    for k in range(count):
        pulses += [500 + 20 * k, -(600 + 20 * k)]
    return ir_signal.waveform(pulses + [500, -40000], carrier_hz=38000)


def _device(signal) -> dict:
    return {"schema": "afterglow-project-device/1", "id": "d", "label": "Odd Box",
            "type": "Television", "commands": [["Odd", "Odd", "", "", None]],
            "signals": {"Odd": signal}}


def test_a_code_of_more_pulse_blocks_than_a_table_holds_is_refused_by_name():
    # a body names its symbols with one byte each, from one table of at most 255
    signal = _many_blocks(300)
    said = backend.capability(signal, remotes.get("harmony-555"))
    assert not said["supported"] and "255" in said["reason"]
    with pytest.raises(ValueError, match=r"Odd Box: Odd: .*at most 255"):
        _built(_project([_device(signal)]))


def test_a_code_well_inside_the_limit_still_builds():
    signal = _many_blocks(200)
    assert backend.capability(signal, remotes.get("harmony-555"))["supported"]
    _built(_project([_device(signal)]))


def test_a_character_the_typeface_lacks_is_refused_with_where_it_is_written():
    from test_harmony_5xx import _device as named_device
    with pytest.raises(ValueError, match=r"cannot draw 'ༀ', used in 'TV ༀ'"):
        _built(_project([named_device("TV ༀ", 0x20, ["PowerOn", "VolumeUp"])]))
