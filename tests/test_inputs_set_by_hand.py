"""Inputs no command selects - a PC's, set by hand - are read from Logitech's shape on the
650/700 and the 5xx as the One's reader has read them since 2c66a08 (#17): a variable
whose every transition, from each input to each other, sends nothing."""
from __future__ import annotations

import importlib

import pytest


@pytest.mark.parametrize("backend", ["harmony_one", "harmony_650", "harmony_555"])
def test_a_variable_whose_every_transition_does_nothing_is_inputs_set_by_hand(backend):
    importing = importlib.import_module(f"afterglow.backends.{backend}.importing")
    # Logitech's own: a Media Center PC's seven inputs, 42 transitions between them,
    # each sending nothing
    record = {"limit": 6, "transitions": [
        {"from": a, "to": b, "operand": 0, "category": 0}
        for a in range(7) for b in range(7) if a != b]}
    states = {}
    importing._state(states, record, False, importing.Image.__new__(importing.Image))
    assert states["inputs"] == {"direct": [None] * 7}
