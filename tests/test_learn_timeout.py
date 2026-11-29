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


def test_any_other_failure_still_names_libconcord_s_error():
    with pytest.raises(concord.RemoteError, match="learning an IR code: Invalid data"):
        _remote(concord.LC_ERROR).learn()
