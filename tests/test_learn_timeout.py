"""A learn that hears nothing says so.

When no IR arrives in its ten seconds a Harmony 900 or 1100 answers with a timeout, which
libconcord before the fork's cddd810 reported as "Invalid data received from remote" - a
1100 owner learning a newer Samsung remote, whose keys go over Bluetooth, saw only that.
"""
from __future__ import annotations

import pytest

from afterglow import concord


class _Lib:
    def __init__(self, answer):
        self.answer = answer

    def learn_from_remote(self, *_args):
        return self.answer

    def lc_strerror(self, _err):
        return b"Invalid data received from remote"


def _remote(answer):
    remote = object.__new__(concord.Remote)
    remote.lib = _Lib(answer)
    remote.can_learn = True
    remote._callback = lambda _progress: None
    return remote


def test_nothing_heard_is_explained_with_what_to_try():
    with pytest.raises(concord.RemoteError) as raised:
        _remote(concord.LC_ERROR_IR_TIMEOUT).learn()
    assert str(raised.value) == concord.NOTHING_LEARNED
    assert "Bluetooth" in str(raised.value) and str(raised.value).isascii()


def test_a_garbled_signal_says_how_far_to_hold_the_remote():
    """Logitech's manuals give 5-10 cm between the remotes; libconcord's own words go
    to the details, for the log."""
    with pytest.raises(concord.RemoteError) as raised:
        _remote(concord.LC_ERROR_INVALID_DATA_FROM_REMOTE).learn()
    said = str(raised.value)
    assert said.startswith("The Harmony heard a signal but could not read it.")
    assert "Nothing was saved" in said and "5 to 10 cm" in said
    assert "Invalid data" not in said and "Invalid data" in raised.value.details


def test_a_cancelled_learn_is_no_failure():
    """libconcord stops a Harmony 1000's learn when asked to; it read as "Learning
    stopped part-way ... Unplug the Harmony"."""
    with pytest.raises(concord.Cancelled):
        _remote(concord.LC_ERROR_CANCELLED).learn()
    stopped = _remote(concord.LC_ERROR)
    stopped.cancelled = True
    with pytest.raises(concord.Cancelled):
        stopped.learn()


def test_any_other_failure_says_nothing_was_saved_and_keeps_libconcord_s_words():
    with pytest.raises(concord.RemoteError) as raised:
        _remote(concord.LC_ERROR).learn()
    assert "nothing was saved" in str(raised.value)
    assert "Invalid data received from remote" in raised.value.details
