"""What the 900's and 1100's files number in a byte - one device's recordings, the
protocols, the 1100's tables of recorded sequences - is refused when an .ezhex is built,
naming the device or the project, the limit and what to do; never "SsIr command indexes
are limited to one byte" or a raw "byte must be in range(0, 256)". At the limit it
builds, and limits() reports the same counts."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import pytest

import projects
from afterglow import backends, ir_signal, limits, remotes

ROOT = Path(__file__).resolve().parents[1]


def _build(project, tmp_path):
    from afterglow.build_service import ConfigBuildService
    project["settings"]["out_file"] = str(tmp_path / "a.ezhex")
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)


def _recorded(k: int) -> dict:
    bits = [((k >> b) & 1) for b in range(10)]
    pulses = [9000, -4500] + [x for bit in bits for x in (560, -1690 if bit else -560)]
    return ir_signal.waveform(pulses + [560, -40000], carrier_hz=38000)


def _with_recordings(remote, count):
    project = projects.project_for(remote)
    names = [f"Rec {k}" for k in range(count)]
    project["devices"].append({
        "schema": "afterglow-project-device/1", "id": "rec", "label": "Learned Box",
        "type": "Television", "signals": {n: _recorded(k) for k, n in enumerate(names)},
        "commands": [[n, n, "", "", None] for n in names]})
    return project


def test_one_device_with_too_many_recordings_is_refused_by_name(tmp_path):
    # the household has one recording of its own: 255 more fill the file's 256
    _build(_with_recordings("harmony-900", 255), tmp_path)
    with pytest.raises(limits.TooMuch, match=r'The project \(from "Rec 255" on device '
                       r'"Learned Box"\) has 257 different recorded codes'):
        _build(_with_recordings("harmony-900", 256), tmp_path)
    with pytest.raises(limits.TooMuch) as caught:
        _build(_with_recordings("harmony-900", 257), tmp_path)
    text = str(caught.value)
    assert 'Device "Learned Box" has 257 recorded commands' in text
    assert "at most 256" in text and "database codes" in text


def test_limits_reports_the_recordings_a_build_counts():
    project = _with_recordings("harmony-900", 20)
    rows = limits.most(backends.limits(remotes.for_project(project), project))
    assert rows["recordings_per_device"].used == 20
    # and the household's own one
    assert rows["recordings"].used == 21 and rows["recordings"].maximum == 256


def _small_devices(remote, count):
    project = projects.project_for(remote)
    tv = project["devices"][0]
    for k in range(count - len(project["devices"])):
        project["devices"].append({
            "schema": "afterglow-project-device/1", "id": f"x{k}", "label": f"Box {k}",
            "type": "Television", "signals": {"Menu": tv["signals"]["Menu"]},
            "commands": [["Menu", "Menu", "", "", None]]})
    return project


def test_too_many_1100_sequence_tables_is_refused_not_a_raw_error(tmp_path, monkeypatch):
    # 255 devices are far past the 1100's (estimated) memory limit, which the build
    # refuses too (space.py); this is about the count of tables, so that check is left out
    from afterglow import build_service
    monkeypatch.setattr(build_service, "fits", lambda *_args: None)
    _build(_small_devices("harmony-1100", 255), tmp_path)
    with pytest.raises(limits.TooMuch, match=r"The project has 256 tables of recorded "
                       r"sequences .*; this remote holds at most 255\. Use fewer devices"):
        _build(_small_devices("harmony-1100", 256), tmp_path)


def test_too_many_protocols_is_refused_in_plain_words():
    from afterglow.backends.harmony_pk.builder import protocols
    specs = [{"_command_block_ids": {f"c{k}": f"block-{k}"}} for k in range(257)]
    with pytest.raises(limits.TooMuch, match="The project has 257 different IR protocols; "
                       "this remote holds at most 256"):
        protocols.resolve(specs)
