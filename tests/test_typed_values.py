"""Address and command cells in the command editor show hexadecimal. What was typed was
stored as text and read as decimal by every renderer but the 900's, so "20" sent 0x14
from a One, 650, 800 or 5xx and 0x20 from a 900."""
from __future__ import annotations

import pytest

from afterglow import device_json, ir_protocol, ir_signal, project_devices
from afterglow.backends.harmony_pk.builder import codes


def _signals():
    return {"Power": ir_signal.protocol_signal("nec1", {"address": 4, "command": 8})}


def test_an_edited_cell_is_stored_as_the_number_it_shows():
    updated = device_json.update_signal_fields(_signals(), [["Power", "Power", "07", "20"]])
    assert updated["Power"]["parameters"] == {"address": 0x07, "command": 0x20}


def test_an_untouched_cell_keeps_its_value():
    updated = device_json.update_signal_fields(_signals(), [["Power", "Power", "04", "08"]])
    assert updated["Power"]["parameters"] == {"address": 4, "command": 8}


def test_a_cell_that_is_no_hexadecimal_number_is_named():
    with pytest.raises(ValueError, match="Power's command 'zz'"):
        device_json.update_signal_fields(_signals(), [["Power", "Power", "04", "zz"]])


def test_the_900_and_the_portable_renderer_send_the_same_command():
    signal = device_json.update_signal_fields(
        _signals(), [["Power", "Power", "04", "20"]])["Power"]
    meant = ir_signal.protocol_signal("nec1", {"address": 4, "command": 0x20})
    assert ir_protocol.render(signal) == ir_protocol.render(meant)
    # the 900 frames the command byte bit-reversed: 0x20 -> 0x04, complement 0xFB
    assert codes.portable_code(signal, 0)[-14:-6] == "20DF04FB"


def test_an_older_project_s_typed_text_is_read_as_the_editor_showed_it():
    signal = ir_signal.protocol_signal("nec1", {"address": 4, "command": 8})
    signal["parameters"] = {"address": "7A", "command": "20"}
    project = {"devices": [{"signals": {"Power": signal}}]}
    assert project_devices.typed_values_as_numbers(project) == 2
    assert signal["parameters"] == {"address": 0x7A, "command": 0x20}
    assert project_devices.typed_values_as_numbers(project) == 0      # once


# Every way a device enters a project turns typed text into numbers, and a signal that
# still carries text is refused, so no renderer reads it in either base.

def _typed(parameters):
    return {"schema": ir_signal.SCHEMA, "kind": "protocol", "protocol": "nec1",
            "parameters": dict(parameters)}


def test_a_signal_with_typed_text_is_refused_by_name():
    with pytest.raises(ValueError, match="command must be numbers"):
        ir_signal.validate(_typed({"address": 4, "command": "20"}))
    # the Logitech archive's "0x" text reads the same in either base
    ir_signal.validate(_typed({"address": 4, "command": "0x20"}))


def test_a_device_from_a_library_an_older_build_saved_comes_in_as_numbers():
    source = {"schema": device_json.PORTABLE_SCHEMA, "manufacturer": "Test",
              "model": "Saved", "type": "Television",
              "commands": [{"name": "Power", "label": "Power",
                            "signal": _typed({"address": "07", "command": "20"})}]}
    device = device_json.to_project_device(source, "1")
    assert device["signals"]["Power"]["parameters"] == {"address": 7, "command": 0x20}


def test_an_old_900_library_record_s_cells_are_read_as_hex():
    legacy = {"schema": "harmony-ir-device/1", "manufacturer": "Test", "model": "TV",
              "type": "Television", "encoding": {"codec": "nec"},
              "commands": [["Power", "Power", "07", "20", None]]}
    device = device_json.to_project_device(legacy, "1")
    assert device["signals"]["Power"]["parameters"] == {"address": 7, "command": 0x20}


def test_a_project_s_typed_device_is_converted_not_taken_for_an_old_record():
    device = {"schema": project_devices.SCHEMA, "id": "1", "label": "TV",
              "type": "Television", "commands": [["Power", "Power", "", "", None]],
              "signals": {"Power": _typed({"address": "07", "command": "20"})}}
    project = project_devices.normalise_project(
        {"settings": {"remote": "harmony-one"}, "devices": [device], "activities": []})
    assert project["devices"][0]["signals"]["Power"]["parameters"] == {
        "address": 7, "command": 0x20}


def test_a_signal_made_in_code_from_typed_text_is_numbers():
    signal = ir_signal.protocol_signal("nec1", {"address": "7A", "command": "1F"})
    assert signal["parameters"] == {"address": 0x7A, "command": 0x1F}


def test_an_old_record_with_necext_addr_is_nec_extended_whatever_its_codec():
    """The first builder sent NEC-extended whenever a record had `necext_addr`; an old
    900 project's Apple TV said codec "nec" with E5 87 and empty address cells, and was
    migrated as NEC with an address of "" - refused since typed text became numbers."""
    legacy = {"label": "Apple TV", "codec": "nec", "protocol": "a7b8a0e6c639",
              "necext_addr": ["E5", "87"], "type": "MediaCenterPC",
              "commands": [["PowerOn", "Power On", "", "2C", None]]}
    device = device_json.to_project_device(legacy, "1")
    signal = device["signals"]["PowerOn"]
    assert signal["protocol"] == "nec-ext"
    assert signal["parameters"] == {"address_low": 0xE5, "address_high": 0x87,
                                    "command": 0x2C}


def test_an_old_row_with_no_code_at_all_is_refused_by_name_not_made_up():
    legacy = {"label": "Lamp", "codec": "nec", "type": "Misc",
              "commands": [["PowerOn", "Power On", "", "", None]]}
    with pytest.raises(ValueError, match="Lamp: command 'PowerOn' has no code"):
        device_json.to_project_device(legacy, "1")
