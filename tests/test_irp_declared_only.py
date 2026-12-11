"""A source's value for a name the protocol defines itself does not replace that
definition, and an out-of-range value is a refused row, not an exception (#30)."""
from __future__ import annotations

from afterglow import irp, public_ir_sources


def test_an_irdb_d_does_not_replace_zenith5s_bit_count():
    _entry, values = irp.resolve("irdb", "Zenith5", {"D": 3, "S": 0, "F": 7})
    assert "D" not in values
    five, _ = public_ir_sources._by_irp("irdb", "Zenith5", {"D": 5, "S": 0, "F": 7}, {})
    three, _ = public_ir_sources._by_irp("irdb", "Zenith5", {"D": 3, "S": 0, "F": 7}, {})
    assert five is not None and three is not None
    assert three["protocol"] == five["protocol"]


def test_a_huge_value_is_not_an_exception():
    for row in ({"D": 2**80, "S": 0, "F": 7}, {"D": 1, "S": None, "F": 2**80}):
        for name in ("Zenith5", "NEC1"):
            signal, why = public_ir_sources._by_irp("irdb", name, row, {})
            assert signal is not None or isinstance(why, str)
