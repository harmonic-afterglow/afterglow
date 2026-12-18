"""Learning on the 688 family: a key learned through the 688, kept and built.

The 688 learns through libconcord's HID learn, as the One does (firmware command 0x70,
capture reports 0x90). The captures here are two learns of one key on a real 688:
OK/Select of a Samsung TV remote. A remote with no learning modes listens for
libconcord's fixed five seconds, so one Learn press asks it again until the person has
had the ten seconds a 900 gives.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from afterglow import concord, remotes
from afterglow.backends.harmony_688 import generate, importing, infrared
from afterglow.gui.device_wizard import common_capture, learned_signal

from test_harmony_688_generate import receiver, television

WHEN = datetime(2026, 12, 18)


def _captures():
    data = json.loads((Path(__file__).parent / "fixtures" /
                       "688-learned-samsung-select.json").read_text())
    return [concord.learned_capture(c["carrier_hz"], [abs(p) for p in c["pulses_us"]],
                                    "Select")
            for c in data["captures"]]


def _round_trip(signal):
    tv = television()
    tv["commands"].append(["Select", "Select", "00", "", None])
    tv["signals"]["Select"] = signal
    built = generate.platform(WHEN, [tv, receiver()])
    read, notes = importing.read_project(built)
    again = generate.platform(WHEN, read["devices"], activities=read["activities"])
    return read["devices"][0]["signals"]["Select"], notes, again == built


def test_the_688_family_offers_learning():
    assert remotes.get("harmony-688").can("ir_learning")


def test_two_learns_of_a_samsung_key_agree_and_are_kept_as_its_protocol():
    first, second = _captures()
    common = common_capture(first, second)
    assert common is not None, "two learns of one key are the same code"
    kept = learned_signal(common)
    assert kept["kind"] == "protocol" and kept["protocol"] == "samsung32"
    assert kept["parameters"] == {"address": 7, "command": 0x68}


@pytest.mark.slow
def test_a_learned_key_builds_into_a_688_and_reads_back_as_itself():
    kept = learned_signal(common_capture(*_captures()))
    got, notes, identical = _round_trip(kept)
    assert notes == [] and identical
    assert (got["kind"], got["protocol"], got["parameters"]) == \
        ("protocol", "samsung32", {"address": 7, "command": 0x68})
    # a protocol repeats while the key is held
    lowered = infrared.lower(kept)
    assert lowered.press and lowered.hold


@pytest.mark.slow
@pytest.mark.parametrize("which", [0, 1])
def test_a_raw_capture_reads_back_pulse_for_pulse_and_sends_once(which):
    """A waveform no protocol renders back is built as it was captured, press only: a
    known limit (afterglow-research/harmony-688.md)."""
    capture = _captures()[which]
    got, notes, identical = _round_trip(capture)
    assert notes == [] and identical and got["kind"] == "waveform"
    # the space that ends the capture is padding, not kept
    assert got["pulses_us"] == capture["pulses_us"][:-1]
    assert infrared.lower(capture).hold is None


class _Remote:
    """A remote whose learns answer in turn from `answers`: an exception or a capture."""

    def __init__(self, answers, modes=False):
        self.answers = list(answers)
        self.modes = modes
        self.learns = 0

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def set_learning_mode(self, *_a):
        return self.modes

    def learn(self, *_a):
        self.learns += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _learn(monkeypatch, remote):
    from afterglow.gui import remote_ops
    monkeypatch.setattr(remote_ops.concord, "Remote", lambda: remote)
    worker = remote_ops.RemoteWorker("learn", None, name="Select")
    said, got = {}, {}
    worker.done.connect(lambda ok, text: said.update(ok=ok, text=text))
    worker.result.connect(lambda capture: got.update(capture=capture))
    worker.run()
    return said, got.get("capture")


NOTHING = concord.RemoteError(concord.NOTHING_LEARNED)
CAPTURE = (38118, [4486, 4505, 570, 1660, 570, 46859])


def test_a_key_pressed_in_the_second_five_seconds_is_learned(qapp_or_skip, monkeypatch):
    remote = _Remote([NOTHING, CAPTURE])
    said, capture = _learn(monkeypatch, remote)
    assert said["ok"] is True and capture["carrier_hz"] == 38118
    assert remote.learns == 2


def test_nothing_in_ten_seconds_says_nothing_was_received(qapp_or_skip, monkeypatch):
    remote = _Remote([NOTHING, NOTHING, CAPTURE])
    said, capture = _learn(monkeypatch, remote)
    assert said == {"ok": False, "text": concord.NOTHING_LEARNED} and capture is None
    assert remote.learns == 2, "a Learn press listens ten seconds, not longer"
    assert "Unplug" not in said["text"]


def test_a_remote_with_learning_modes_is_asked_once(qapp_or_skip, monkeypatch):
    """A 900 or 1100 listens as long as it is asked to: no second attempt."""
    remote = _Remote([NOTHING, CAPTURE], modes=True)
    said, _capture = _learn(monkeypatch, remote)
    assert said["ok"] is False and remote.learns == 1


def test_any_other_failure_is_not_retried(qapp_or_skip, monkeypatch):
    remote = _Remote([concord.RemoteError("Learning stopped part-way"), CAPTURE])
    said, _capture = _learn(monkeypatch, remote)
    assert said["ok"] is False and remote.learns == 1
