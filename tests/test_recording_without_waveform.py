"""A 900 or 1100 command whose code names a recording its file does not have.

The importer kept such a command as read, `0xFFFFnn00`; a build numbers its own
recordings, so the index would play another command's. It is noted on import, called
unsendable by name, and refused by the build should it ever reach one.
"""
from __future__ import annotations

import contextlib
import io
import re

import pytest

from afterglow import ezhex, ir_signal, remotes
from afterglow.backends.harmony_pk import backend, ir_compile


def _lost(code="0xFFFF0500"):
    return ir_signal.backend_opaque({"harmony-pk": {"format": "ssir-command", "code": code}},
                                    name="Lost")


@pytest.mark.parametrize("remote", ["harmony-900", "harmony-1100"])
def test_it_is_unsendable_and_says_why(remote):
    answer = backend.capability(_lost(), remotes.get(remote))
    assert not answer["supported"]
    assert "recording 5 of the configuration it was read from" in answer["reason"]


def test_the_build_refuses_it_by_name_should_it_get_that_far():
    spec = {"id": "1", "label": "TV", "commands": [["Lost", "Lost", "", "", None]],
            "signals": {"Lost": _lost()}}
    with pytest.raises(ValueError, match="TV: command 'Lost' names recording 5"):
        ir_compile.prepare_devices([spec], remotes.get("harmony-900"))


def test_an_import_says_which_command_names_a_missing_recording(build, tmp_path):
    from afterglow.backends.harmony_pk import importer
    wave = ir_signal.waveform([9000, -4500, 560, -560, 560, -40000], carrier_hz=38000)
    tv = {"schema": "afterglow-project-device/1", "id": "1", "label": "TV",
          "type": "Television", "mfr": "", "model": "",
          "commands": [["Rec", "Rec", "", "", None]], "signals": {"Rec": dict(wave)}}
    out = build({"devices": [tv], "activities": []})
    tree = tmp_path / "tree"
    with contextlib.redirect_stdout(io.StringIO()):
        ezhex.unpack(str(out), str(tree))
    xml = tree / "userconfig" / "UserConfiguration.xml"
    text = xml.read_text(encoding="utf-8")
    assert "0xFFFF0000" in text
    xml.write_text(text.replace("0xFFFF0000", "0xFFFF0500"), encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()):
        project, notes = importer._import_with_notes(str(tree))
    assert any(re.search(r"TV: Rec names recording 5", note) for note in notes)
    assert project["devices"][0]["signals"]["Rec"]["kind"] == "backend-opaque"
