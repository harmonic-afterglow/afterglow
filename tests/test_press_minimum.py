"""A device's fewest frames a press sends (Logitech's `pressMinRepeats`): a Sony receiver
ignored the one frame Sony 15-bit's own press sends (a tester's STR-K750P, 2026-11)."""
from __future__ import annotations

import contextlib
import io
import zipfile

import pytest

from afterglow import ezhex, ir_signal, project_devices
from afterglow.corpus_provider import _archive_timing


def test_the_archive_s_press_minimum_comes_with_the_device():
    assert _archive_timing({"interKeyDelay": 100, "pressMinRepeats": 3})["press_minimum"] == 3
    assert "press_minimum" not in _archive_timing({"pressMinRepeats": 1})


def _frames_sent(build, minimum: int | None, signal=None, carried=None) -> int:
    from afterglow.backends.harmony_pk import irproto, ir_vm

    signal = signal or ir_signal.protocol_signal("sony15", {"code": 0x5D30})
    device = {"schema": project_devices.SCHEMA, "id": "40009001", "label": "Receiver",
              "type": "Receiver", "commands": [["PowerOn", "PowerOn", "", "", None]],
              "signals": {"PowerOn": signal},
              **({"press_minimum": minimum} if minimum else {}),
              **({"portable_protocol_definitions": carried} if carried else {})}
    out = build({"devices": [device], "activities": [], "assets": []},
                name=f"minimum-{minimum}.ezhex")
    raw = out.read_bytes()
    _header, start, size, _checksum = ezhex._split(raw)
    archive = zipfile.ZipFile(io.BytesIO(raw[start:start + size]))
    table = out.with_suffix(".IrProto.bin")
    table.write_bytes(archive.read("userconfig/IrProto.bin"))
    payload = irproto.read_payload(str(table))
    config = archive.read("userconfig/UserConfiguration.xml").decode()
    code = config.split("<Name>PowerOn</Name>", 1)[1].split("<Code>", 1)[1].split("<", 1)[0]
    pulses = ir_vm.simulate_transmission(payload, code).pulses_us
    return sum(1 for pulse in pulses if pulse >= 2000)


def test_a_press_sends_at_least_the_device_s_minimum_of_frames(build):
    with contextlib.redirect_stdout(io.StringIO()):
        assert _frames_sent(build, None) == 3          # the library's Sony press
        assert _frames_sent(build, 5) == 5


def test_a_900_raises_a_database_device_s_own_protocol_too(build):
    """Logitech's own 900 files send a database device's own protocol at its minimum:
    13 of 14 such devices with a minimum of 3 and a one-frame press (2026-12-12)."""
    from afterglow import ir_protocol
    sony = ir_protocol.protocol("sony15")
    hold = sony["transmission"]["hold"]
    own = {**sony, "id": "logitech-test-sony",
           "transmission": {**sony["transmission"], "press": list(hold)}}
    signal = ir_signal.protocol_signal("logitech-test-sony", {"code": 0x5D30})
    carried = {"logitech-test-sony": own}
    with contextlib.redirect_stdout(io.StringIO()):
        assert _frames_sent(build, None, signal, carried) == 1
        assert _frames_sent(build, 3, signal, carried) == 3


# -- the One, 650, 700 and 5xx: as Logitech's own files for them send a press


def _gspm_frames(remote: str, signal: dict, minimum: int | None, tmp_path,
                 carried: dict | None = None) -> int:
    from pathlib import Path

    import projects
    from afterglow import importer, ir_recognise
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for(remote, None)
    device = {"schema": project_devices.SCHEMA, "id": "rx", "label": "Receiver",
              "type": "Amplifier", "commands": [["Mute", "Mute", "", "", None]],
              "signals": {"Mute": signal}, "power_cmd": "Mute",
              **({"press_minimum": minimum} if minimum else {}),
              **({"portable_protocol_definitions": carried} if carried else {})}
    project["devices"], project["activities"] = [device], []
    out = tmp_path / f"{remote}-{minimum}.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(Path(__file__).resolve().parents[1], lambda _m: None).build(project)
        back = importer.import_file(out).project
    [read] = back["devices"]
    sent = read["signals"]["Mute"]
    intro = sent["pulses_us"][:(sent.get("sections") or {}).get("intro_pulses",
                                                                 len(sent["pulses_us"]))]
    return len(ir_recognise.split_frames(intro))



@pytest.mark.parametrize("remote", ["harmony-650", "harmony-555"])
def test_a_samsung_press_is_its_frame_sent_the_device_s_minimum(remote, tmp_path):
    """Logitech's own files for these remotes send a Samsung device whose minimum is 3
    as three whole frames (16 of 16 such devices in the corpus, 2026-12-11)."""
    signal = ir_signal.protocol_signal("samsung32", {"address": 7, "command": 2})
    assert _gspm_frames(remote, signal, None, tmp_path) == 1
    assert _gspm_frames(remote, signal, 3, tmp_path) == 3


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-555"])
def test_a_database_device_s_own_protocol_is_raised_too(remote, tmp_path):
    """A database device's commands use the protocols it carries (Logitech's own);
    those count as the installed ones do."""
    from afterglow import ir_protocol
    own = {**ir_protocol.protocol("rc5-13"), "id": "logitech-test-rc5"}
    signal = ir_signal.protocol_signal("logitech-test-rc5", {"code": 0x40D})
    carried = {"logitech-test-rc5": own}
    assert _gspm_frames(remote, signal, None, tmp_path, carried) == 1
    assert _gspm_frames(remote, signal, 3, tmp_path, carried) == 3
