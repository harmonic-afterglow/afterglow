"""One pre-write check for every way of writing (afterglow.prewrite).

What each way does with what it finds stays its own - Flash asks about a board or flash
difference, Flash a Configuration File refuses unless forced, a file for no profile is
written only by the latter - but the checks are one: the same comparator, the same
validator, the same backup rule. The one new refusal: a file whose declared checksum
does not hold is damaged, and is written by no path, forced or not.
"""
from __future__ import annotations

import pytest

from afterglow import concord, ezhex, prewrite

H900 = {"arch": 15, "skin": 61, "software_type": 0, "flash": "0x01:0x49",
        "board": "0.1.15", "model": "Harmony 900", "can_write": True}


def _file(tmp_path, *, checksum="good", arch=15, skin=61, name="b.ezhex"):
    payload = b"PK\x03\x04" + bytes(32)
    declared = {"good": f"<CHECKSUM>{ezhex.checksum(payload)}</CHECKSUM>",
                "bad": f"<CHECKSUM>{ezhex.checksum(payload) + 1}</CHECKSUM>",
                "none": ""}[checksum]
    header = (f"<INFORMATION><INTENDEDVERSION><PROTOCOL>{arch}</PROTOCOL><SKIN>{skin}"
              f"</SKIN><FLASH>0x01:0x49</FLASH><BOARD>0.1.0</BOARD><SOFTWARETYPE>0"
              f"</SOFTWARETYPE></INTENDEDVERSION>{declared}</INFORMATION>\r\n").encode()
    path = tmp_path / name
    path.write_bytes(header + payload)
    return path


class _Remote(concord.Remote):
    """No library: a fixed identity, and applying runs only the file checks."""

    def __init__(self, identity):
        self._identity, self.applied = identity, []
        self.last_restart_error = None

    def identity(self, on_progress=None):
        return dict(self._identity)

    def _apply_config(self, path, on_progress=None, reset=True):
        concord._validate_payload(path)
        self.applied.append(path.name)


@pytest.fixture(autouse=True)
def _no_validator(monkeypatch):
    # the payload here is a stand-in; the backend's validator is not under test
    monkeypatch.setattr(prewrite, "validate", lambda plan: None)


@pytest.mark.parametrize("write", [
    lambda remote, path: remote.write_config(path),
    lambda remote, path: remote.check_write(path, H900),
    lambda remote, path: remote.flash_file(path),
    lambda remote, path: remote.flash_file(path, force=True),
    lambda remote, path: remote._apply_config(path),
], ids=["write_config", "check_write", "flash_file", "flash_file-forced", "apply"])
def test_a_damaged_file_is_written_by_no_path_forced_or_not(tmp_path, write):
    remote = _Remote(H900)
    with pytest.raises(concord.RemoteError, match="fails its own checksum"):
        write(remote, _file(tmp_path, checksum="bad"))
    assert remote.applied == []


def test_the_experimental_approval_refuses_a_damaged_file(tmp_path):
    with pytest.raises(concord.RemoteError, match="fails its own checksum"):
        _Remote(H900)._authorize_experimental_config(_file(tmp_path, checksum="bad"), H900)


@pytest.mark.parametrize("checksum", ["good", "none"])
def test_a_whole_file_or_one_that_declares_no_checksum_is_written(tmp_path, checksum):
    remote = _Remote(H900)
    remote.flash_file(_file(tmp_path, checksum=checksum))
    remote.write_config(_file(tmp_path, checksum=checksum, name="c.ezhex"))
    assert remote.applied == ["b.ezhex", "c.ezhex"]


def test_one_comparator_policy_decides_what_a_missing_field_means(tmp_path):
    path = _file(tmp_path)
    plan = prewrite.read(path)
    plan.wanted = {**plan.wanted, "board": None}
    remote = {**H900, "board": None}
    assert [d.field for d in prewrite.differences(plan, remote, prewrite.FLASH_FILE)] == [
        "board"]
    assert prewrite.differences(plan, remote, prewrite.WRITE) == []


def test_flash_a_file_still_writes_a_file_for_no_profile(tmp_path):
    thousand = {"arch": 11, "skin": 49, "software_type": 0, "flash": "0x01:0x49",
                "board": "0.1.0", "model": "Harmony 1000", "can_write": True}
    remote = _Remote(thousand)
    remote.flash_file(_file(tmp_path, arch=11, skin=49))
    assert remote.applied == ["b.ezhex"]
    with pytest.raises(concord.RemoteError, match="which Afterglow cannot write yet. Nothing was written"):
        remote.write_config(_file(tmp_path, arch=11, skin=49))


@pytest.mark.parametrize("identity, blocker", [
    ({"config_valid": True, "can_read": True}, None),
    ({"config_valid": False, "can_read": True}, "damaged"),
    ({"config_valid": True, "can_read": False}, "unreadable"),
])
def test_why_no_backup_can_be_taken(identity, blocker):
    assert prewrite.backup_blocker(identity) == blocker
