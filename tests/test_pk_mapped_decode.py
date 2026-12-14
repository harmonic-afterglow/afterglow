"""A Code on any block the 900's builder generates for a library protocol comes back,
on import, as that protocol with its values.

The builder's NEC2 and NEC2-extended block (a data copy in its repeat) had no reading: a
900 build of a nec2 device imported as a structural code with no parameters, and the
rebuild wrote another block and another Code (afterglow-research/nec2-roundtrip-
2026-12-14/report.md). The import now frames the Code again with each protocol of that
block, plain before extended, and keeps only an exact match.
"""
from __future__ import annotations

import contextlib
import copy
import io
import zipfile

import pytest

import projects
from afterglow import ir_protocol, ir_signal
from conftest import ROOT

# A value for each parameter, well inside its range, and an extended address whose high
# byte is not the low one's complement (which would read as the plain protocol).
_VALUES = {"address": 0x5A, "command": 0x3C, "address_low": 0x21, "address_high": 0x43,
           "code": 0x2B}


def _parameters(protocol_id):
    spec = ir_protocol.catalog()[protocol_id]
    out = {}
    for name, field in spec["parameters"].items():
        out[name] = _VALUES.get(name, 1) % (1 << field.get("bits", 8))
    return out


# nec1-toshiba frames the very same Code on the very same block as nec1: the remote
# cannot tell them apart, and neither can a reading of what it holds
SAME_AS = {"nec1-toshiba": "nec1"}


@pytest.mark.parametrize("protocol_id", sorted(
    pid for pid, mapping in __import__(
        "afterglow.backends.harmony_pk.mappings", fromlist=["PROTOCOLS"]).PROTOCOLS.items()
    if mapping.get("emitter") and mapping.get("code_codec")))
def test_every_mapped_protocol_reads_back_as_itself(protocol_id):
    from afterglow.backends.harmony_pk import backend, ir_emit, mappings
    from afterglow.backends.harmony_pk.builder import codes
    parameters = _parameters(protocol_id)
    signal = ir_signal.protocol_signal(protocol_id, parameters)
    block = ir_emit.emit(protocol_id, mappings.PROTOCOLS[protocol_id])["id"]
    code = codes.portable_code(signal, 3)
    back = backend._decode_protocol_code(block, code, name="X")
    assert back is not None, f"{protocol_id} on block {block} was not read back"
    assert back["protocol"] == SAME_AS.get(protocol_id, protocol_id)
    assert back["parameters"] == parameters
    # and it frames the very same Code again
    assert codes.portable_code(back, 3) == code


def _built(project, path):
    from afterglow.build_service import ConfigBuildService
    project = copy.deepcopy(project)
    project["settings"]["out_file"] = str(path)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
    return path


def _imported(path):
    from afterglow import importer
    with contextlib.redirect_stdout(io.StringIO()):
        return importer.import_file(path).project


def _parts(path):
    from afterglow import ezhex
    with zipfile.ZipFile(io.BytesIO(ezhex.read(path.read_bytes()).payload)) as archive:
        return {name: archive.read(name) for name in archive.namelist()
                if name.endswith(("UserConfiguration.xml", "IrProto.bin"))}


def test_a_900_build_of_every_library_protocol_rebuilds_byte_for_byte(tmp_path):
    project = projects.project_for("harmony-900")
    signals = {f"P {pid}": ir_signal.protocol_signal(pid, _parameters(pid))
               for pid in sorted(ir_protocol.catalog())}
    tv = project["devices"][0]
    tv["signals"].update({name: dict(signal, name=name) for name, signal in signals.items()})
    tv["commands"] = list(tv["commands"]) + [[name, name, "", "", None] for name in signals]
    tv.pop("screen_buttons", None)
    first = _built(project, tmp_path / "first.ezhex")
    read = _imported(first)
    back = {name: signal for device in read["devices"]
            for name, signal in (device.get("signals") or {}).items() if name in signals}
    for name, signal in signals.items():
        assert back[name]["kind"] == "protocol", name
        assert back[name]["protocol"] == SAME_AS.get(signal["protocol"], signal["protocol"])
        assert back[name]["parameters"] == signal["parameters"], name
    read["settings"]["remote"] = "harmony-900"
    again = _built(read, tmp_path / "again.ezhex")
    before, after = _parts(first), _parts(again)
    assert set(before) == set(after) and len(before) == 2
    for name in before:
        assert before[name] == after[name], f"{name} differs after import and rebuild"
