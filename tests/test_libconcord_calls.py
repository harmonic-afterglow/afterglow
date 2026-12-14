"""Each session's calls into libconcord are in the log: what was asked, with what, and
what came back - never a file's contents or a folder, and a wait for the remote one line.
The trace says what libconcord did; this says what it was asked."""
from __future__ import annotations

import pytest

from afterglow import concord


class _Library:
    def __init__(self):
        self.present = 0

    def init_concord(self):
        return 0

    def deinit_concord(self):
        return 0

    def lc_remote_present(self):
        self.present += 1
        return int(self.present > 3)

    def read_and_parse_file(self, path, kind):
        return 0

    def get_identity(self, callback, arg):
        raise OSError("gone")

    def lc_get_trace(self):
        return b"init_concord: connected\n"

    def lc_clear_trace(self):
        pass


def _remote(library):
    remote = object.__new__(concord.Remote)
    remote.calls = concord.CallLog()
    remote.lib = concord._LibraryThread(library, remote.calls)
    remote._open = False
    return remote


def test_a_session_logs_each_call_its_arguments_and_its_answer(caplog):
    caplog.set_level("INFO", logger="afterglow.libconcord")
    library = _Library()
    remote = _remote(library)
    with remote:
        for _ in range(4):
            remote.lib.lc_remote_present()
        remote.lib.read_and_parse_file(b"/home/someone/Documents/Afterglow/tv.ezhex", 1)
        with pytest.raises(OSError):
            remote.lib.get_identity(lambda *a: None, None)
    [calls] = [r.getMessage() for r in caplog.records if "libconcord calls" in r.getMessage()]
    assert calls.startswith("libconcord calls, session:")
    assert "    init_concord() -> 0" in calls
    assert "    lc_remote_present() -> 0 (x3)\n    lc_remote_present() -> 1" in calls
    assert "    read_and_parse_file('tv.ezhex', 1) -> 0" in calls
    assert "someone" not in calls and "Documents" not in calls
    assert "    get_identity(<callback>, None) -> raised OSError" in calls
    assert calls.endswith("    deinit_concord() -> 0")
    assert "lc_get_trace" not in calls and "lc_clear_trace" not in calls
    # the trace still comes last, as it did
    assert caplog.records[-1].getMessage().startswith("libconcord, session:")


def test_contents_are_never_logged():
    assert concord._shown(bytes(range(200))) == "<200 bytes>"
    assert concord._shown(b"C:\\Users\\someone\\dump.ezhex") == "'dump.ezhex'"
    assert concord._shown("Harmony 900") == "'Harmony 900'"
    assert concord._shown(object()) == "<object>"


def test_a_long_session_keeps_its_first_calls_and_says_it_left_some_out():
    calls = concord.CallLog()
    for n in range(concord.CALLS_LIMIT + 50):
        calls.add("get_skin", (n,), n)
    lines = calls.text().split("\n")
    assert len(lines) == concord.CALLS_LIMIT + 1
    assert lines[-1] == "... (more calls left out)"
