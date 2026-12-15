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
    # the wording is limits.py's since the count limits became data (2026-12-14)
    with pytest.raises(ValueError, match=r'Command "Odd" of device "Odd Box" has \d+ '
                       r"different pulse blocks .*at most 255"):
        _built(_project([_device(signal)]))


def test_a_code_well_inside_the_limit_still_builds():
    signal = _many_blocks(200)
    assert backend.capability(signal, remotes.get("harmony-555"))["supported"]
    _built(_project([_device(signal)]))


def test_a_character_the_typeface_lacks_is_refused_with_where_it_is_written():
    from test_harmony_5xx import _device as named_device
    with pytest.raises(ValueError, match=r"The names 'TV ༀ', .* use characters this "
                                         r"remote cannot show: ༀ"):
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
    # the wording is limits.py's since the count limits became data (2026-12-14)
    with pytest.raises(ValueError, match=r"Font \d+ has \d+ different characters in its names; this remote holds at "
                                         r"most 127\. Use fewer different letters"):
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


def test_a_logitech_5xx_image_is_never_read_through_the_ones_code_tables(monkeypatch):
    """A 5xx numbers its own characters. Reading an unknown glyph through a Harmony One
    code table chosen by slot count gave a real 510 "jaraoke" and "+ump" for "?araoke"
    and "?ump", so the import did not say a letter was unread."""
    from afterglow.backends.harmony_555 import labels
    from test_harmony_5xx import _device as named_device

    image = _built(_project([named_device("Karaoke", 0x20, ["Jump", "Quick"])]))
    drawn = {glyph["shape"] for font in labels.font_index.fonts(image)
             for glyph in font["glyphs"].values()}
    monkeypatch.setattr(labels, "logitech_shapes", lambda: drawn)   # read as Logitech's

    def refuse(_payload):
        raise AssertionError("a 5xx image was read through the One's code tables")
    monkeypatch.setattr(labels.glyph_codec, "inspect", refuse)
    text = labels.Text(image, shapes={})                 # no shape known: all unread
    assert text.logitech and text.layout == {}


def test_a_real_510s_unknown_letters_read_as_unknown(tmp_path):
    from conftest import donors_of
    from afterglow import importer
    found = [path for path in donors_of("harmony-510") if "my-remote_510" in path
             and "2nd" not in path]
    if not found:
        pytest.skip("the real 510 configuration is not here")
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        names = [row[0] for device in importer.import_file(found[0]).project["devices"]
                 for row in device["commands"]]
    assert not {"jaraoke", "+ump", "JuickMemo"} & set(names)
