"""A power or input transition that sends a command the reader left out - a silent press,
a record it could not read, one shared with another device - failed the whole import of
a Harmony One, 650/700, 800 or 5xx with KeyError. The step is left out and noted, as
activities already did."""
from __future__ import annotations

import importlib

import pytest

BACKENDS = ["harmony_one", "harmony_800", "harmony_650", "harmony_555"]


@pytest.mark.parametrize("backend", BACKENDS)
def test_power_and_inputs_skip_what_was_not_read(backend):
    importing = importlib.import_module(f"afterglow.backends.{backend}.importing")
    names = {1: "PowerOn", 3: "InputHdmi1"}            # 2, 4 and 9 were not read
    state = {"power": {"on": 1, "off": 2, "delay_ms": 500, "off_steps": [9]},
             "inputs": {"direct": [3, 4, [[importing.SEND, 3], [importing.SEND, 9]]],
                        "delay_ms": 100}}
    missing = []
    out = importing._state_fields(state, names, missing)
    assert out["power_on_cmd"] == "PowerOn" and "power_off_cmd" not in out
    assert out["power_off_steps"] == []
    assert out["inputs"] == [["InputHdmi1", "InputHdmi1"], ["Input 2"],
                             ["Input 3", ["InputHdmi1"]]]
    assert sorted(missing) == [2, 4, 9, 9]


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_input_cycle_whose_next_command_was_not_read_is_left_out(backend):
    importing = importlib.import_module(f"afterglow.backends.{backend}.importing")
    missing = []
    out = importing._state_fields(
        {"inputs": {"next": 7, "delay_ms": 0, "count": 3}}, {1: "PowerToggle"}, missing)
    assert "input_cycle" not in out and missing == [7]
