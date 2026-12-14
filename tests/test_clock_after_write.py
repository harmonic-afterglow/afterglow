"""libconcord's update ends by setting the remote's clock and returns that step's error as
its own. An error there comes after the configuration is written and verified: it must not
read as a failed flash, the outcome the split-off restart exists to prevent."""
from __future__ import annotations

import ctypes

import pytest

from afterglow import concord


class FakeLib:
    def __init__(self, fail_at):
        self.fail_at = fail_at

    def read_and_parse_file(self, _path, kind):
        ctypes.cast(kind, ctypes.POINTER(ctypes.c_int))[0] = \
            concord.LC_FILE_TYPE_CONFIGURATION
        return 0

    def update_configuration(self, callback, _arg, _noreset):
        for stage in (11, 12, 13, concord.STAGE_SET_TIME):
            callback(stage, 0, 0, 1, 0, None, None)
            if stage == self.fail_at:
                return 7
        return 0

    def lc_strerror(self, _error):
        return b"Error talking to the remote"

    def delete_opfile_obj(self):
        pass


def _remote(fail_at, monkeypatch, tmp_path):
    monkeypatch.setattr(concord, "_validate_payload", lambda _path: None)
    remote = object.__new__(concord.Remote)
    remote.lib = FakeLib(fail_at)
    config = tmp_path / "x.ezhex"
    config.write_bytes(b"x")
    return remote, config


def test_the_clock_failing_after_the_write_is_no_failed_flash(monkeypatch, tmp_path):
    remote, config = _remote(concord.STAGE_SET_TIME, monkeypatch, tmp_path)
    remote._apply_config(config, reset=False)
    assert remote.last_clock_error == "Error talking to the remote"


def test_an_error_while_writing_is_still_a_failed_flash(monkeypatch, tmp_path):
    remote, config = _remote(12, monkeypatch, tmp_path)
    with pytest.raises(concord.RemoteError, match="Writing stopped part-way"):
        remote._apply_config(config, reset=False)


class TooLargeLib(FakeLib):
    """A fork build with config-size-stop: the size is refused before anything is sent."""

    def update_configuration(self, callback, _arg, _noreset):
        self.asked = True
        return concord.LC_ERROR_CONFIG_TOO_LARGE


def test_a_configuration_too_large_says_nothing_was_written(monkeypatch, tmp_path):
    remote, config = _remote(None, monkeypatch, tmp_path)
    remote.lib = TooLargeLib(None)
    restarts = []
    remote.restart = lambda *_a: restarts.append(1)
    with pytest.raises(concord.RemoteError) as raised:
        remote._apply_config(config, reset=True)
    text = str(raised.value)
    assert "'x.ezhex' is too large for this remote" in text
    assert "nothing was written" in text
    assert "keeps the configuration it has now" in text
    assert "space bar" in text
    assert text.isascii()
    # refused before the write: no restart follows, and no clock error is reported
    assert restarts == []
    assert remote.last_clock_error is None
