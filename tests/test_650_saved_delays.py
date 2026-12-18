"""The 600/650/665/700 restore a delay saved on the remote (Help held, "advanced delay
fixing") at every start, from a store of six or eight slots a table. Logitech's restore
is one list inside an erase pair, in every one of their compiles: `07 FFF3` clears the
store's marks, each read marks its slot, `07 FFF2` erases each slot no read marked
(Danny Bloe, harmony-explorations state.md and compiler.md). Ours keeps its own keys,
which change with the project's delays, so without the pair an old slot stayed for ever.
Not yet run on a remote from our builds."""
from __future__ import annotations

import pytest

from afterglow import paths
from afterglow.backends.harmony_650 import catalogue, command_index, compose

import test_harmony_650


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-700"])
def test_the_restore_is_inside_logitech_s_erase_pair(remote):
    household = test_harmony_650._household()
    image = compose.Image(household, paths.scaffolds(remote), (0, 0, 12, 0, 0, 2026),
                          catalogue.for_project(household))
    payload = image.build()
    objects = [item["atoms"] for item in command_index.objects(payload)]
    lists = [atoms for atoms in objects if compose.MARK_SAVED_DELAYS in atoms]
    assert len(lists) == 1
    restore = lists[0]
    assert restore[0] == compose.MARK_SAVED_DELAYS
    assert restore[-1] == compose.SWEEP_SAVED_DELAYS
    calls = restore[1:-1]
    assert len(calls) == 2 * len(image.devices)           # power on and inter-device
    keys = image.delay_keys
    for k, (operand, category) in enumerate(calls):
        assert category == compose.OBJECT_ATOM
        load, read, keep, _next = objects[operand]
        assert load == (keys[k // 2], compose.LOAD_ACC)
        assert read == ((compose.RESTORE_POWER, compose.RESTORE_INTER)[k % 2], compose.RESTORE)
        assert keep[1] == 0x1F and keep[0] >> 8 == compose.STORE >> 8
    # nothing else erases or marks the store
    assert sum(atoms.count(compose.SWEEP_SAVED_DELAYS) for atoms in objects) == 1
