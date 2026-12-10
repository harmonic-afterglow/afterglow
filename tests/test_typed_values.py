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
