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


def _labels_of(count: int) -> list[str]:
    """Two-letter command names using ``count`` different characters the font has."""
    from afterglow import paths
    from afterglow.backends.harmony_555 import generate
    face = generate.Image({}, paths.scaffolds("harmony-555"), (48, 27, 21, 27, 9, 2020)).face
    pool = [chr(c) for c in [*range(0x41, 0x5B), *range(0x61, 0x7B), *range(0x410, 0x450),
                             *range(0x391, 0x3CA)] if face.has(chr(c))][:count]
    assert len(pool) == count
    return [pool[k] + pool[k + 1] for k in range(0, count - 1, 2)]


def test_more_characters_in_one_font_than_one_byte_codes_reach_is_refused():
    from test_harmony_5xx import _device as named_device
    with pytest.raises(ValueError, match=r"different characters in one font; a 5xx draws "
                                         r"at most 127"):
        _built(_project([named_device("Many", 0x20, _labels_of(160))]))


def test_a_font_within_one_byte_codes_builds():
    from test_harmony_5xx import _device as named_device
    _built(_project([named_device("Some", 0x20, _labels_of(60))]))


def test_a_command_record_the_reader_cannot_read_is_said_by_device(tmp_path):
    from afterglow import payloads
    from afterglow.backends.harmony_555 import command_index
    from test_harmony_5xx import _device as named_device

    image = bytearray(_built(_project([named_device("Amp", 0x20, ["Mute", "VolumeUp"])])))
    record = command_index.inspect(bytes(image))["devices"][0]["commands"][0]["record_offset"]
    image[record + 11] = 7                       # a class no 5xx record has: unreadable
    from afterglow.backends.harmony_555 import gspm
    source = tmp_path / "built"
    payloads.get("blob").unpack(gspm.seal(bytes(image)), str(source))
    result = backend.import_project(str(source), remotes.get("harmony-555"), {})
    assert "Amp: 1 of its 2 commands could not be read and are missing" in result.warnings
