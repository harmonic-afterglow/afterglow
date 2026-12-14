"""A Sony code a Harmony 900 framed once per press sends as Sony does, repeated.

A tester's Sony TV, read from a 900, kept its "." as the one frame the 900 had for it,
and a Harmony 650 favourite "9.1" sent that frame once: a Sony set ignores a code sent
only once, so the dot did nothing, though the "." key - repeating while held - worked.
"""
from __future__ import annotations

import copy

from afterglow import ir_protocol, project_devices
from afterglow.backends.harmony_pk import backend

# the definition and signal as the 900 import kept them (shape only: no owner's data)
DEFINITION = {
    "schema": "afterglow-ir-protocol/1", "id": "structural-760f2a1d429e",
    "name": "Structurally imported carrier protocol",
    "modulation": {"kind": "carrier", "carrier_hz": 40000}, "parameters": {},
    "bursts": {"element-0-before": [2400], "element-0-symbol-0": [-600, 600],
               "element-0-symbol-1": [-600, 1200]},
    "alphabets": {"element-0-alphabet": {"bits_per_symbol": 1, "symbols": {
        "0": "element-0-symbol-0", "1": "element-0-symbol-1"}}},
    "frames": {"element-0": {"segments": [
        {"burst": "element-0-before"},
        {"field": "payload", "bits": 15, "order": "msb", "alphabet": "element-0-alphabet"}],
        "parameters": {"payload": {"bits": 15}}, "minimum_period_us": 45000}},
    "transmission": {"press": [{"frame": "element-0", "arguments": {"payload": 23785}}],
                     "hold": [{"frame": "element-0", "arguments": {"payload": 23785}}],
                     "release": []}}
DOT = {"schema": "afterglow-ir-signal/1", "kind": "protocol",
       "protocol": "structural-760f2a1d429e", "parameters": {}, "name": ".",
       "transmission": DEFINITION["transmission"],
       "provenance": {"kind": "structural-native-import", "backend": "harmony-pk"}}


def _device(definition=DEFINITION):
    return {"schema": "afterglow-project-device/1", "id": "tv", "label": "TV",
            "type": "Television", "commands": [[".", ".", "", "", None]],
            "signals": {".": copy.deepcopy(DOT)},
            "portable_protocol_definitions": {definition["id"]: copy.deepcopy(definition)}}


def _frames(signal, library=None):
    press, _ = ir_protocol.render_transmission(signal, phase="press", library=library)
    return sum(1 for pulse in press["pulses_us"] if pulse >= 2000)


def test_the_code_is_read_as_sony_15_and_sent_three_times():
    device = _device()
    assert _frames(device["signals"]["."], {**ir_protocol.catalog(), **{
        DEFINITION["id"]: DEFINITION}}) == 1
    assert backend.sony_codes_repeated(device) == 1
    dot = device["signals"]["."]
    assert (dot["protocol"], dot["parameters"]) == ("sony15", {"code": 23785})
    assert _frames(dot) == 3
    # the definition nothing uses any more goes with it
    assert "portable_protocol_definitions" not in device


def test_opening_a_project_repeats_it():
    project = {"settings": {"remote": "harmony-650"}, "devices": [_device()],
               "activities": []}
    project = project_devices.normalise_project(project)
    assert project["devices"][0]["signals"]["."]["protocol"] == "sony15"


def test_a_frame_that_is_not_sony_is_left_as_it_was():
    other = copy.deepcopy(DEFINITION)
    other["bursts"]["element-0-before"] = [3000]
    device = _device(other)
    assert backend.sony_codes_repeated(device) == 0
    assert device["signals"]["."] == DOT
    # nor one whose 40 kHz is another carrier
    other = copy.deepcopy(DEFINITION)
    other["modulation"]["carrier_hz"] = 38000
    assert backend.sony_codes_repeated(_device(other)) == 0


def _no_protocols_installed(monkeypatch, tmp_path):
    """A computer a shared project is opened on: no protocol library at all."""
    empty = tmp_path / "no-protocols"
    empty.mkdir()
    monkeypatch.setattr(ir_protocol, "LIBRARY", empty)


def test_opening_a_project_with_no_protocols_installed_keeps_the_code(
        monkeypatch, tmp_path):
    # A shared bundle reopened elsewhere: the Sony check ran against the empty library
    # and stopped the open with "no IR protocol definitions are installed, so 'sony12'
    # cannot be resolved". With no Sony protocol to name, the code stays as it was.
    _no_protocols_installed(monkeypatch, tmp_path)
    other = copy.deepcopy(DEFINITION)
    other["bursts"]["element-0-before"] = [3000]
    project = {"settings": {"remote": "harmony-900"}, "devices": [_device(other)],
               "activities": []}
    project = project_devices.normalise_project(project)
    assert project["devices"][0]["signals"]["."] == DOT
    # nor is a Sony frame renamed to a protocol nothing here could resolve
    device = _device()
    assert backend.sony_codes_repeated(device) == 0
    assert device["signals"]["."] == DOT


def test_a_sony_protocol_the_device_carries_is_used_with_none_installed(
        monkeypatch, tmp_path):
    # a bundle carries every protocol its devices use, Sony 15 included
    sony15 = ir_protocol.catalog()["sony15"]
    _no_protocols_installed(monkeypatch, tmp_path)
    device = _device()
    device["portable_protocol_definitions"]["sony15"] = sony15
    assert backend.sony_codes_repeated(device) == 1
    assert device["signals"]["."]["protocol"] == "sony15"
    assert list(device["portable_protocol_definitions"]) == ["sony15"]
    assert _frames(device["signals"]["."], {"sony15": sony15}) == 3
