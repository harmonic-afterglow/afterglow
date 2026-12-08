"""The Harmony 688's `BMBM` configuration, read and written by backends/harmony_688/bmbm.py.

Against real configurations under configs/688/ (a 688 of 2012, a 688 of 2016 and a 670 of
2025 here), which are not in the repository: the tests skip without them.
"""
import random
from pathlib import Path

import pytest

from afterglow import ezhex
from afterglow.backends.harmony_688 import bmbm
from conftest import CONFIGS_688

ROOT = Path(__file__).resolve().parents[1]
# raw data, where any three bytes may happen to spell an address
PIXELS_AND_TIMINGS = {"bitmap", "glyph", "frames", "string", "names"}
# every field known from the firmware, none of them a pointer: an event list is a count
# and (event, instruction) pairs, a variable its values and handlers
FIELDS_KNOWN = {"events", "mode", "variable", "number entry"}


@pytest.fixture(scope="module", params=CONFIGS_688, ids=lambda name: Path(name).stem)
def payload(request):
    raw = (ROOT / request.param).read_bytes()
    _header, start, size, _checksum = ezhex._split(raw)
    return raw[start:start + size]


pytestmark = pytest.mark.skipif(not CONFIGS_688, reason="no Harmony 688 configurations in configs/688")


def test_every_byte_is_in_one_block_and_writes_back_as_read(payload):
    layout = bmbm.read(payload)
    covered = sum(block.end - block.start for block in bmbm.blocks_in_order(layout))
    assert covered == len(payload)
    assert bmbm.write(layout) == payload


@pytest.mark.parametrize("seed", range(3))
def test_blocks_moved_anywhere_make_the_same_configuration(payload, seed):
    """Every pointer followed to where its target moved: a pointer filled in wrong would
    reach another block, or the wrong place in one, and read back differently."""
    layout = bmbm.read(payload)
    order = bmbm.blocks_in_order(layout)
    # the header and JHJH stay first, as the firmware looks for them there, GHGH last
    middle = random.Random(seed).sample(order[2:-1], len(order) - 3)
    moved = bmbm.write(layout, order[:2] + middle + order[-1:])
    assert moved != payload
    assert bmbm.canonical(bmbm.read(moved)) == bmbm.canonical(layout)


def _screen_cells(layout, at):
    """A screen's key table pointer and each item's instruction and three-byte fields."""
    count, size, flags = layout.u16(at), layout.u8(at + 3), layout.u8(at + 4)
    cells = [at + 9]
    for item in range(count):
        base = at + bmbm.SCREEN_HEAD + item * size
        cells += [base] + [base + offset for _bit, offset, width in bmbm.item_fields(flags)
                           if width == 3]
    return cells


def test_no_pointer_is_left_unknown(payload):
    """A pointer the reader does not know is copied as it is and moves nowhere, which the
    test above cannot see: so no three bytes outside the known pointers may spell the
    address of a block where a field could be - not in pixels and IR timings, nor across
    two fields of a structure whose every field is known, and in a routine or a screen
    only a whole three-byte cell."""
    layout = bmbm.read(payload)
    starts = {start for start in layout.blocks if start > bmbm.STRINGS_AT}
    known = {block.start + offset + n for block in layout.blocks.values()
             for offset in block.pointers for n in range(3)}
    found = []
    for block in bmbm.blocks_in_order(layout):
        if block.kind in PIXELS_AND_TIMINGS:
            continue
        if block.kind in FIELDS_KNOWN:
            continue
        cells = (range(block.start + 1, block.end, bmbm.INSTRUCTION) if block.kind == "routine"
                 else _screen_cells(layout, block.start) if block.kind == "screen"
                 else range(block.start, block.end - 2))
        for at in cells:
            if known & {at, at + 1, at + 2}:
                continue
            if layout.u24(at) - bmbm.BASE in starts:
                found.append(f"{block.kind}+{at - block.start:#x}")
    assert not found


def test_a_part_of_the_format_never_seen_used_is_refused(payload):
    layout = bmbm.read(payload)
    switches = layout.target(5 + 4 * bmbm.SWITCHES)
    changed = bytearray(payload)
    changed[switches] = 1
    with pytest.raises(bmbm.NotUnderstood):
        bmbm.read(bytes(changed))


def test_a_number_entry_of_the_unseen_kind_is_refused(payload):
    layout = bmbm.read(payload)
    records = [block.start for block in layout.blocks.values() if block.kind == "number entry"]
    if not records:
        pytest.skip("no number entry in this configuration")
    changed = bytearray(payload)
    changed[records[0]] |= 1
    with pytest.raises(bmbm.NotUnderstood):
        bmbm.read(bytes(changed))
