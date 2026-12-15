"""A 900/1100 configuration's IR protocol blocks are read on import before anything knows
whether they are sound. One shorter than the usual leader slots (bytes 28-31) must not
stop the import with an IndexError: it is read without a leader, and one too short to
hold even its carrier is refused as a ValueError, which the importer already turns into
"this block could not be used" and goes on with the others."""
from __future__ import annotations

import pytest

from afterglow.backends.harmony_pk import irproto, protocol_json


def _block(size: int) -> bytes:
    block = bytearray(size)
    block[protocol_json.PERIOD_OFF:protocol_json.PERIOD_OFF + 4] = (26316).to_bytes(4, "little")
    return bytes(block)                         # element count 0: nothing points anywhere


@pytest.mark.parametrize("size", [9, 20, 29, 31])
def test_a_block_shorter_than_its_leader_slots_imports_without_a_leader(size):
    block = _block(size)
    position = irproto.PROTOCOL_BASE
    definition = protocol_json.extract_definition(block, block, position)
    assert definition["leader"] is None
    assert definition["size"] == size


def test_a_block_too_short_for_its_carrier_is_refused_as_a_value_error():
    with pytest.raises(ValueError, match="too short"):
        protocol_json.decode(b"\x00" * 5, block_id="x")
