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


HID_STAGES = (8, concord.STAGE_INVALIDATE_FLASH, 10, 11, 12, 13, concord.STAGE_SET_TIME)


class HidLib(FakeLib):
    """A 600/650/One's update as libconcord reports it: the planned stages first, then
    each stage's callback before its work."""

    def __init__(self, fail_at, stages=HID_STAGES):
        super().__init__(fail_at)
        self.stages = stages

    def update_configuration(self, callback, _arg, _noreset):
        planned = (ctypes.c_uint32 * len(self.stages))(*self.stages)
        callback(concord.STAGE_NUM_STAGES, len(self.stages), 0, 0, 0, None, planned)
        if self.fail_at == concord.STAGE_NUM_STAGES:
            return 7
        for stage in self.stages:
            callback(stage, 0, 0, 1, 0, None, None)
            if stage == self.fail_at:
                return 7
        return 0


@pytest.mark.parametrize("fail_at", [concord.STAGE_NUM_STAGES, 8])
def test_a_write_that_stops_before_the_flash_says_nothing_changed(fail_at, monkeypatch,
                                                                 tmp_path):
    remote, config = _remote(None, monkeypatch, tmp_path)
    remote.lib = HidLib(fail_at)
    with pytest.raises(concord.RemoteError) as raised:
        remote._apply_config(config, reset=False)
    assert raised.value.operation == "write_unstarted"
    assert "Nothing on the remote was changed." in str(raised.value)
    assert "part-way" not in str(raised.value)


@pytest.mark.parametrize("fail_at", [concord.STAGE_INVALIDATE_FLASH, 10, 11, 12])
def test_a_write_that_stops_once_the_flash_is_reached_says_part_way(fail_at, monkeypatch,
                                                                   tmp_path):
    remote, config = _remote(None, monkeypatch, tmp_path)
    remote.lib = HidLib(fail_at)
    with pytest.raises(concord.RemoteError, match="Writing stopped part-way") as raised:
        remote._apply_config(config, reset=False)
    assert raised.value.operation == "write"


def test_a_900_s_write_is_never_said_to_have_changed_nothing(monkeypatch, tmp_path):
    """Its update is one call whose stages do not say when the flash is reached."""
    remote, config = _remote(None, monkeypatch, tmp_path)
    remote.lib = HidLib(8, stages=(8, 11, 13, concord.STAGE_SET_TIME))
    with pytest.raises(concord.RemoteError, match="Writing stopped part-way"):
        remote._apply_config(config, reset=False)


def test_verification_belongs_only_to_the_successful_update(monkeypatch, tmp_path):
    remote, config = _remote(None, monkeypatch, tmp_path)
    for stages, verified in [(HID_STAGES, True), ((8, 11, 13, 19), False)]:
        remote.lib = HidLib(None, stages=stages)
        remote._apply_config(config, reset=False)
        remote._callback(None)  # restart starts a new progress report
        assert remote.last_write_verified is verified
    remote.lib = HidLib(concord.STAGE_VERIFY_CONFIG)
    with pytest.raises(concord.RemoteError):
        remote._apply_config(config, reset=False)
    assert not remote.last_write_verified


@pytest.mark.parametrize("usb, restarts", [({}, 1), ({"restart_after_write": False}, 0)])
def test_a_remote_whose_profile_says_so_is_not_restarted_after_a_write(usb, restarts,
                                                                       monkeypatch, tmp_path):
    remote, config = _remote(None, monkeypatch, tmp_path)
    remote._usb, asked = usb, []
    monkeypatch.setattr(remote, "restart", lambda _progress: asked.append(1) or True)
    remote._apply_config(config)
    assert len(asked) == restarts
