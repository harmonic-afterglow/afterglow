"""A remote whose profile says so is identified before it learns a key.

libconcord learns from a Harmony 1000 in another way than from a 900, and knows which of
the two it is only once the remote was identified in the same session. The learn dialog
never asked: on the 1000's firmware in the emulator the learn then ran the 900's way,
which on a 1000 never ends, and Cancel did nothing.
"""
from __future__ import annotations

import pytest

from afterglow import concord, remotes


class _Remote:
    """A session that notes what it is asked."""

    def __init__(self):
        self.asked = []
        self.on_identified = lambda: self.asked.append("no more cancelling")

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def identity(self, _on_progress=None):
        self.asked.append("identity")
        if self.on_identified is not None:
            self.on_identified()

    def set_learning_mode(self, _mode, _timeout):
        self.asked.append("mode")
        return True

    def learn(self, _on_progress=None):
        self.asked.append("learn")
        return 38000, [900, 450] * 16 + [900, 20000]


def _learn(monkeypatch, **kwargs):
    from afterglow.gui.remote_ops import RemoteWorker
    session = _Remote()
    worker = RemoteWorker("learn", None, **kwargs)
    monkeypatch.setattr(worker, "_remote", lambda: session)
    done = []
    worker.done.connect(lambda ok, _text: done.append(ok))
    worker._learn()
    assert done == [True]
    return session.asked


def test_the_remote_is_identified_first_and_the_learn_can_still_be_cancelled(
        qapp_or_skip, monkeypatch):
    assert _learn(monkeypatch, identify=True) == ["identity", "mode", "learn"]


def test_any_other_remote_is_asked_nothing_more_than_before(qapp_or_skip, monkeypatch):
    assert _learn(monkeypatch, identify=False) == ["mode", "learn"]
    assert _learn(monkeypatch) == ["mode", "learn"]


@pytest.mark.parametrize("profile", remotes.load_all(), ids=lambda profile: profile.id)
def test_the_learn_button_does_as_the_remote_s_profile_says(qapp_or_skip, monkeypatch,
                                                            profile):
    from afterglow.qt.QtWidgets import QInputDialog

    from afterglow.gui import problem_box, remote_ops
    from afterglow.gui.device_commands import CommandsPage
    asked = []
    monkeypatch.setattr(concord, "available", lambda: True)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Menu", True))
    monkeypatch.setattr(problem_box, "show_text", lambda *a, **k: None)
    monkeypatch.setattr(remote_ops, "run_with_progress",
                        lambda *a, **k: asked.append(k["identify"]) or (False, "", None))
    CommandsPage({"commands": []}, remote=profile)._learn_command()
    assert asked == [profile.identify_to_learn]


def test_a_word_for_identify_to_learn_is_refused():
    with pytest.raises(ValueError, match="identify_to_learn"):
        remotes._infrared({"id": "x", "infrared": {"identify_to_learn": "yes"}})


def test_the_remotes_that_share_the_1000_s_way_in_are_identified_too():
    """With a 900 or 1100 project open and a 1000 plugged in, libconcord otherwise asked
    the 1000 as a 900, and the learn never ended."""
    assert {profile.id for profile in remotes.load_all() if profile.identify_to_learn} == {
        "harmony-900", "harmony-1000", "harmony-1100"}
