"""A favourite's logo found through the project's `assets`, on the One and the 800.

An imported 900 project names each favourite's logo by its bare file name and says in
`assets` where the importer saved it (Logos/Imported/<configuration>/). The 900's
builder reads `assets`; the One's and the 800's looked only for a path or a name in
the logos folder itself, so moving that project to either drew every favourite as its
name, with a warning in the build log and nothing in the review.
"""
from __future__ import annotations

import shutil

import pytest

from afterglow import ir_signal

def _logo(tmp_path):
    from pathlib import Path

    import afterglow
    source = Path(afterglow.__file__).parent / "icons" / "buttons" / "cbox_circle_default.png"
    kept = tmp_path / "Imported" / "Living room"
    kept.mkdir(parents=True)
    shutil.copy(source, kept / "17004768.png")
    return kept / "17004768.png"


def _nec(address: int, command: int):
    pulses = [9000, -4500]
    for byte in (address, ~address & 0xFF, command, ~command & 0xFF):
        for bit in range(8):
            pulses += [560, -1690] if (byte >> bit) & 1 else [560, -560]
    return ir_signal.waveform(pulses + [560, -40000], carrier_hz=38000)


@pytest.mark.parametrize("remote", ["harmony_one", "harmony_800"])
def test_a_logo_the_project_carries_is_found(tmp_path, remote):
    import importlib
    pictures = importlib.import_module(f"afterglow.backends.{remote}.pictures")
    logo = _logo(tmp_path)
    assets = [{"name": "17004768.png", "source": str(logo)}]
    assert pictures.logo_file("17004768.png", assets) == logo
    assert pictures.logo_file("17004768.png", []) is None
    assert pictures.logo_file("other.png", assets) is None


@pytest.mark.parametrize("remote", ["harmony_one", "harmony_800"])
def test_a_moved_900_project_s_favourites_keep_their_logos(tmp_path, remote):
    import importlib
    generate = importlib.import_module(f"afterglow.backends.{remote}.generate")
    logo = _logo(tmp_path)
    project = {
        "devices": [{"id": "1", "label": "TV",
                     "commands": [[f"Number{digit}", str(digit), "", "", [f"Number{digit}"]]
                                  for digit in range(10)],
                     "signals": {f"Number{digit}": _nec(4, digit) for digit in range(10)}}],
        "activities": [{"id": "1001", "label": "Watch", "display": "1", "control": "1",
                        "image_buttons": [["BBC One", "channel", "101", "17004768.png"]]}],
        "assets": [{"name": "17004768.png", "source": str(logo)}]}
    built = generate.build(project)
    assert not any("no logo" in note for note in built["skipped"])
    without = generate.build(dict(project, assets=[]))
    assert any("no logo '17004768.png'" in note for note in without["skipped"])
