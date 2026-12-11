"""The Harmony 1100 sends the frames a press must repeat.

A Sony device whose database entry says a press is at least five frames, and a protocol
whose tap must send its repeat frame twice (hold_minimum), were sent with neither on
the 1100: its lowering returned before the press minimum was applied, and its rendering
never read the hold minimum (second sweep, harmony-pk). Older builds rendered presses
without them; render_history keeps that rendering, so a project read back from one is
still recognised and rendered afresh."""
from __future__ import annotations

from afterglow import ir_protocol, ir_signal
from afterglow.backends.harmony_pk import render_history, ssir_sequence


def _signal():
    signal = ir_signal.protocol_signal("nec1", {"address": 4, "command": 0x41})
    signal["transmission"] = {"press": [{"frame": "press"}], "hold": [{"frame": "repeat"}],
                              "release": [], "hold_minimum": 2}
    return signal


def test_a_press_carries_its_hold_minimum():
    library = ir_protocol.catalog()
    _carrier, [(press, hold)] = ssir_sequence._renders(_signal(), library)
    alone, _ = ir_protocol.render_transmission(_signal(), phase="press")
    assert press == list(alone["pulses_us"]) + list(hold) * 2


def test_a_recording_of_either_rendering_is_known_by_its_generation():
    library = ir_protocol.catalog()
    _carrier, [(press, _hold)] = ssir_sequence._renders(_signal(), library)
    now = ir_signal.waveform(press, carrier_hz=38000)
    assert render_history.rendered_by(now, _signal(), library).id == \
        "1100-render-hold-minimum"
    alone, _ = ir_protocol.render_transmission(_signal(), phase="press")
    before = ir_signal.waveform(list(alone["pulses_us"]), carrier_hz=38000)
    # with no release, the older generations rendered it alike: the first of them
    older = render_history.rendered_by(before, _signal(), library)
    assert older is not None and not older.hold_minimum
