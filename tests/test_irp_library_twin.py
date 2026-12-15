"""A code typed by its IRP name sends as many frames a press as the library protocol that
sends the very same frame.

A Sony 12, 15 or 20 code typed as "Sony12" compiled to the IRP's one frame a press, and
a 900 sent it once a tap; imported back, the same code reads as the library's Sony,
which sends three - so the first build and its rebuild differed, and a Sony receiver
ignores a single frame (press_minimum.py; afterglow-research/nec2-roundtrip-2026-12-14).
"""
from __future__ import annotations

import contextlib
import copy
import io
import zipfile

import pytest

import projects
from afterglow import ir_protocol, irp_portable, press_minimum, public_ir_sources
from conftest import ROOT

SONY = [("Sony12", {"D": 1, "F": 21}, "sony12"), ("Sony15", {"D": 77, "F": 21}, "sony15"),
        ("Sony20", {"D": 26, "S": 5, "F": 121}, "sony20")]


@pytest.mark.parametrize("name, values, twin", SONY)
def test_an_irp_sony_code_is_found_as_the_library_s_sony(name, values, twin):
    signal = public_ir_sources.typed_signal(name, values)
    known = {**ir_protocol.catalog(), **irp_portable.definitions_for([signal])}
    found = press_minimum.library_twin(signal, known)
    assert found is not None and found[0] == twin and found[2] == 3


@pytest.mark.parametrize("name, values", [("NEC1", {"D": 4, "F": 8}),
                                          ("RC5", {"D": 0, "F": 12}),
                                          ("JVC", {"D": 3, "F": 23})])
def test_a_code_whose_library_twin_sends_one_frame_is_left_as_it_is(name, values):
    signal = public_ir_sources.typed_signal(name, values)
    device = {"signals": {"x": signal},
              "portable_protocol_definitions": irp_portable.definitions_for([signal])}
    before = copy.deepcopy(signal)
    press_minimum.as_library_twin(device)
    assert signal == before


def _frames_per_tap(path, command):
    """How many Sony frames (a 2.4 ms leader at 40 kHz) one tap sends, by the 900's
    carrier VM as ported (ir_vm)."""
    import re
    import tempfile
    from pathlib import Path

    from afterglow import ezhex
    from afterglow.backends.harmony_pk import ir_vm, irproto
    archive = zipfile.ZipFile(io.BytesIO(ezhex.read(path.read_bytes()).payload))
    xml = archive.read("userconfig/UserConfiguration.xml").decode()
    block = re.search(rf"<Name>{re.escape(command)}</Name>.*?<Code>(0x[0-9A-Fa-f]+)</Code>",
                      xml, re.S)
    proto = Path(tempfile.mkdtemp()) / "IrProto.bin"
    proto.write_bytes(archive.read("userconfig/IrProto.bin"))
    sim = ir_vm.simulate_transmission(irproto.read_payload(str(proto)), block.group(1),
                                      held_replays=0)
    return sum(1 for mark in sim.pulses_us[0::2] if 2200 <= mark <= 2700)


def test_a_900_sends_an_irp_sony_code_three_times_a_tap_as_its_rebuild_does(tmp_path):
    from afterglow import importer
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for("harmony-900")
    tv = project["devices"][0]
    signals = {f"S{name}": dict(public_ir_sources.typed_signal(name, values),
                                name=f"S{name}") for name, values, _twin in SONY}
    tv["signals"].update(signals)
    tv["commands"] = list(tv["commands"]) + [[n, n, "", "", None] for n in signals]
    tv["portable_protocol_definitions"] = {
        **(tv.get("portable_protocol_definitions") or {}),
        **irp_portable.definitions_for(signals.values())}
    tv.pop("screen_buttons", None)

    def built(source, name):
        source = copy.deepcopy(source)
        source["settings"]["out_file"] = str(tmp_path / name)
        with contextlib.redirect_stdout(io.StringIO()):
            ConfigBuildService(ROOT, lambda _m: None).build(source)
        return tmp_path / name

    first = built(project, "first.ezhex")
    with contextlib.redirect_stdout(io.StringIO()):
        read = importer.import_file(first).project
    read["settings"]["remote"] = "harmony-900"
    again = built(read, "again.ezhex")
    for command in signals:
        assert _frames_per_tap(first, command) == 3, command
        assert _frames_per_tap(again, command) == 3, command


def test_an_irp_code_recorded_on_the_900_is_said_as_expected_not_as_a_fault(capsys):
    from afterglow.backends.harmony_pk import ir_compile
    ir_compile._report_frozen([("Fan", "Speed", "irp-dyson-0123456789")], "Harmony 900")
    out = capsys.readouterr().out
    assert "Fan / Speed" in out and "nothing needs" in out
    assert "bug" not in out.lower() and "ERROR" not in out and out.isascii()
