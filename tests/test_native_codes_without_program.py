"""A 900's Sony, JVC and RC5 Codes come in portable, and a remote that cannot send a
command leaves it out of its build, by name.

A 900 configuration's Sony 12 and 15 programs are byte for byte the ones Afterglow
generates, so the import recognised them as its own - and then had no reading for their
Codes and kept no copy of the program beside them. Every command of a Sony TV stayed a
900-only Code, and a tester's Harmony 650 build of it stopped at the first one with "an
opaque command has no portable IR meaning to lower", naming no device or command.
"""
from __future__ import annotations

import pytest

from afterglow import ir_signal, migrate, project_devices, remotes
from afterglow.backends.harmony_pk import backend, native_registry
from afterglow.backends.harmony_pk.builder import codes

SONY12, SONY15, SONY20 = "3901d2b466ef", "52c401f7b067", "b1ee16c5219b"
# a Sony TV's codes as a 900 configuration framed them
POWER = "0x0100F40103000100A90000"                 # Sony 12, 0xA90
VOLUME_UP = "0x0100F40103000100490000"
WIDE = "0x0000F40100000100BC4A00"                  # Sony 15 sent once per press


def _native(code, block, name):
    return ir_signal.backend_opaque(
        {"harmony-pk": {"format": "command-code", "code": code,
                        "protocol_block_id": block}},
        name=name, provenance={"kind": "imported-config"})


def _tv(**extra):
    signals = {"PowerToggle": _native(POWER, SONY12, "PowerToggle"),
               "VolumeUp": _native(VOLUME_UP, SONY12, "VolumeUp"),
               "Wide": _native(WIDE, SONY15, "Wide"), **extra}
    return {"schema": project_devices.SCHEMA, "id": "tv", "label": "Sony TV",
            "type": "Television", "mfr": "Sony", "model": "KDL",
            "power_cmd": "PowerToggle",
            "commands": [[name, name, "", "", None] for name in signals],
            "signals": signals}


def _project(device, remote="harmony-650"):
    return {"settings": {"remote": remote}, "devices": [device], "activities": []}


def test_a_sony_code_that_frames_back_exactly_is_that_protocol():
    device = _tv()
    # three read back exactly; the once-per-press Sony 15 is converted with Afterglow's
    # program of its block, then read as Sony 15 too (one more change)
    assert backend.promote_native_signals(device) == 4
    power = device["signals"]["PowerToggle"]
    assert (power["kind"], power["protocol"], power["parameters"]) == (
        "protocol", "sony12", {"code": 0xA90})
    # Logitech framed it once per press, which a Sony set ignores sent alone (a 650
    # favourite's "."): it is sent as Sony 15 is, repeated
    wide = device["signals"]["Wide"]
    assert (wide["kind"], wide["protocol"]) == ("protocol", "sony15")
    assert not device.get("portable_protocol_definitions")


@pytest.mark.parametrize("codec", ["sony12", "sony15", "sony20", "jvc16", "rc5-13"])
def test_every_one_value_family_reads_back_what_the_builder_frames(codec):
    block = next(block for block, name in native_registry.code_codecs().items()
                 if name == codec)
    for value in (0, 1, 0x55, 0x2A5):
        code = codes.encode_parameters(codec, {"code": value}, 1)
        decoded = backend._decode_protocol_code(block, code, name="x")
        assert decoded["protocol"] == codec and decoded["parameters"] == {"code": value}


def test_a_code_of_an_unknown_program_stays_as_it_was():
    device = _tv(Mystery=_native(POWER, "0123456789ab", "Mystery"))
    backend.promote_native_signals(device)
    assert device["signals"]["Mystery"]["kind"] == "backend-opaque"


def test_opening_the_project_makes_the_650_able_to_build_it():
    from afterglow.backends.harmony_650 import devices
    project = _project(_tv())
    project_devices.normalise_project(project)
    (spec,) = devices.lowered_devices(project)
    assert len(spec["commands"]) == 3


def test_a_command_the_remote_cannot_send_is_left_out_by_name():
    project = _project(_tv(Mystery=_native(POWER, "0123456789ab", "Mystery")))
    project_devices.normalise_project(project)
    built, lines = migrate.without_unsendable(project, remotes.for_project(project))
    assert "Mystery" not in built["devices"][0]["signals"]
    assert "Mystery" in project["devices"][0]["signals"], "the project is left as it was"
    assert len(lines) == 1 and "'Sony TV'" in lines[0] and "Mystery" in lines[0]


def test_a_power_command_it_cannot_send_stops_the_build_by_name():
    device = _tv(Mystery=_native(POWER, "0123456789ab", "Mystery"))
    device["power_cmd"] = "Mystery"
    project = _project(device)
    with pytest.raises(ValueError, match=r"cannot send Mystery for 'Sony TV'.*Find model"):
        migrate.without_unsendable(project, remotes.for_project(project))


def test_the_900_sends_its_own_codes_and_leaves_nothing_out():
    project = _project(_tv(Mystery=_native(POWER, "0123456789ab", "Mystery")),
                       remote="harmony-900")
    assert migrate.without_unsendable(project, remotes.for_project(project))[1] == []


def test_the_commands_page_marks_a_command_the_remote_cannot_send(qapp_or_skip):
    from afterglow.gui.device_commands import CommandsPage, UNSENDABLE_COLOUR
    device = _tv(Mystery=_native(POWER, "0123456789ab", "Mystery"))
    page = CommandsPage(device, remote=remotes.get("harmony-650"))
    rows = {page.table.item(row, 0).text(): row for row in range(page.table.rowCount())}
    marked = page.table.item(rows["Mystery"], 0)
    assert marked.foreground().color().name() == UNSENDABLE_COLOUR
    assert "cannot send" in marked.toolTip() and "Find model" in marked.toolTip()
    assert page.table.item(rows["Mystery"], 3).text() == "900 code"
    on_900 = CommandsPage(device, remote=remotes.get("harmony-900"))
    row = next(row for row in range(on_900.table.rowCount())
               if on_900.table.item(row, 0).text() == "Mystery")
    assert not on_900.table.item(row, 0).toolTip()
