"""Flashing any configuration file: refused for another remote unless forced."""

from __future__ import annotations

import pytest

from afterglow import concord

H900 = {"arch": 15, "skin": 61, "software_type": 0, "flash": "0x01:0x49",
        "board": "0.1.15", "model": "Harmony 900", "can_write": True}
ONE = {"arch": 12, "skin": 54, "software_type": 0, "flash": "0x1f:0xc8",
       "board": "0.5.3", "model": "Harmony One", "can_write": True}


def _file(tmp_path, arch=15, skin=61, flash="0x01:0x49", board="0.1.0", name="b.ezhex"):
    header = (f"<INFORMATION><INTENDEDVERSION><PROTOCOL>{arch}</PROTOCOL><SKIN>{skin}"
              f"</SKIN><FLASH>{flash}</FLASH><BOARD>{board}</BOARD><SOFTWARETYPE>0"
              f"</SOFTWARETYPE></INTENDEDVERSION></INFORMATION>\r\n").encode()
    path = tmp_path / name
    path.write_bytes(header + b"PK\x03\x04" + bytes(32))
    return path


def test_a_backup_of_the_same_remote_matches(tmp_path):
    # Dumps say 0.1.0 while a live 900 reports its micro revision.
    assert concord.file_mismatches(_file(tmp_path), H900) == []


def test_a_remote_without_a_profile_matches_its_own_backup(tmp_path):
    # The flash id's case differs between file headers and the live remote.
    backup = _file(tmp_path, arch=12, skin=54, flash="0x1F:0xC8", board="0.5.0")
    assert concord.file_mismatches(backup, ONE) == []


def test_another_model_is_named(tmp_path):
    problems = concord.file_mismatches(_file(tmp_path), ONE)
    assert any(problem.startswith("remote family:") for problem in problems)
    assert any(problem.startswith("model: the file is for a Harmony 900, the remote is a "
                                  "Harmony One") for problem in problems), problems


def test_a_file_without_a_header_is_refused(tmp_path):
    path = tmp_path / "x.ezhex"
    path.write_bytes(b"PK\x03\x04" + bytes(32))
    assert concord.file_mismatches(path, H900) == ["it is not a Harmony configuration file"]


class _Remote(concord.Remote):
    """A Remote with no library: identity is fixed and applying records the call."""

    def __init__(self, identity):
        self._identity, self.applied = identity, []
        self.last_restart_error = None

    def identity(self, on_progress=None):
        return dict(self._identity)

    def _apply_config(self, path, on_progress=None, reset=True):
        self.applied.append(path.name)


def test_flash_refuses_another_remote_and_writes_nothing(tmp_path):
    remote = _Remote(ONE)
    with pytest.raises(concord.RemoteError) as raised:
        remote.flash_file(_file(tmp_path), force=False)
    assert remote.applied == []
    # the model by name; the raw values (0x01:0x49...) only in the details
    assert str(raised.value).startswith(
        "'b.ezhex' is a configuration for a Harmony 900, not for this Harmony One")
    assert "0x" not in str(raised.value) and "memory chip" not in str(raised.value)
    assert "remote family:" in raised.value.details


def test_another_version_of_the_same_remote_is_said_without_raw_values(tmp_path):
    remote = _Remote(ONE)
    path = _file(tmp_path, arch=12, skin=54, flash="0x01:0x49", board="0.5.0")
    with pytest.raises(concord.RemoteError) as raised:
        remote.flash_file(path, force=False)
    assert str(raised.value).startswith("'b.ezhex' was made for another version of the "
                                        "Harmony One")
    assert "0x01" not in str(raised.value) and "0x01:0x49" in raised.value.details


def test_force_writes_it_anyway(tmp_path):
    remote = _Remote(ONE)
    remote.flash_file(_file(tmp_path), force=True)
    assert remote.applied == ["b.ezhex"]


def test_flash_writes_a_matching_backup(tmp_path):
    remote = _Remote(H900)
    remote.flash_file(_file(tmp_path))
    assert remote.applied == ["b.ezhex"]


def test_force_does_not_bypass_a_remote_that_cannot_be_written(tmp_path):
    remote = _Remote({**H900, "can_write": False})
    with pytest.raises(concord.RemoteError, match="cannot write configurations to the"):
        remote.flash_file(_file(tmp_path), force=True)
    assert remote.applied == []


class _Library:
    """libconcord as far as `_apply_config` uses it: the file parses as `kind`."""

    def __init__(self, kind):
        self.kind, self.written = kind, False

    def read_and_parse_file(self, _path, kind):
        kind._obj.value = self.kind
        return 0

    def update_configuration(self, *_args):
        self.written = True
        return 0

    def delete_opfile_obj(self):
        pass


class _LibraryRemote(concord.Remote):
    """A Remote whose own `_apply_config` runs, over `_Library`."""

    def __init__(self, identity):
        self._identity = identity
        self.last_restart_error = None

    def identity(self, on_progress=None):
        return dict(self._identity)


@pytest.mark.parametrize("forced", [False, True])
def test_force_never_writes_a_file_that_is_not_a_configuration(tmp_path, forced):
    """Force is for a configuration made for another remote. A firmware image or a
    learned-IR file written into the configuration region leaves the remote unable to
    start, so that check stays whatever Force says."""
    firmware = tmp_path / "firmware.ezhex"
    firmware.write_bytes(bytes(64))
    remote = _LibraryRemote(H900)
    remote.lib = _Library(kind=concord.LC_FILE_TYPE_CONFIGURATION + 1)
    with pytest.raises(concord.RemoteError, match="nothing was written"):
        remote.flash_file(firmware, force=forced)
    assert not remote.lib.written


def test_a_5xx_file_past_its_configuration_region_is_never_written(tmp_path, monkeypatch):
    """libconcord erases as much flash as the file is long. A 5xx file past the
    configuration region erases what follows it, so the remote's limit (its profile's
    "space", prewrite.fits) is checked on the way to the remote, not only at build."""
    from afterglow import ezhex, remotes
    from afterglow.backends.harmony_555 import gspm

    monkeypatch.setattr(gspm, "validate", lambda _payload: {})   # well formed otherwise
    profile = remotes.get("harmony-555")
    payload = gspm.MAGIC + bytes(327_680)
    path = tmp_path / "big.ezhex"
    path.write_bytes(ezhex.header_for_profile(profile, bds=len(payload),
                                              cks=ezhex.checksum(payload)) + payload)
    remote = _LibraryRemote({"arch": 9, "skin": 48, "flash": "0xFF:0x12",
                             "model": "Harmony 555", "can_write": True})
    remote.lib = _Library(kind=concord.LC_FILE_TYPE_CONFIGURATION)
    with pytest.raises(concord.RemoteError, match="does not fit on the remote"):
        remote.flash_file(path, force=True)
    assert not remote.lib.written


@pytest.mark.parametrize("ok, message", [
    (True, "The configuration was written and verified."),
    (False, "The remote stopped answering."),
])
def test_flashing_a_file_ends_by_saying_how_it_went(qapp_or_skip, tmp_path, monkeypatch,
                                                    ok, message, problem_boxes):
    """The progress window closing on its own, with nothing after it, reads as a crash:
    the end of a write is always a message, success or failure."""
    from afterglow.qt.QtWidgets import QMessageBox

    from afterglow.gui import flash_file, remote_ops, usb_driver
    path = _file(tmp_path)
    monkeypatch.setattr(flash_file.FlashFileDialog, "exec", lambda self: True)
    monkeypatch.setattr(flash_file.FlashFileDialog, "chosen", lambda self: (path, False))
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    monkeypatch.setattr(usb_driver, "offer_before_operation", lambda parent, **_k: None)

    def write(worker):
        worker._on_progress("Writing", 50, 100)
        worker._on_progress("Writing", 100, 100)
        worker.done.emit(ok, message)
    monkeypatch.setattr(remote_ops.RemoteWorker, "_flash", write)
    said = []
    monkeypatch.setattr(QMessageBox, "information",
                        staticmethod(lambda parent, title, text: said.append(("info", text))))

    def warning(_parent, _title, text, *_args, **_kwargs):
        if text == message:                  # the outcome; anything else is the question
            said.append(("error", text))
        return QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(warning))

    flash_file.flash_file_dialog(None, tmp_path)
    said += [("error", shown.full) for shown in problem_boxes]
    assert said == [("info" if ok else "error", message)]
    # closing the progress dialog emits canceled; it must not bring itself back as
    # "Cancelling..." over the outcome
    from afterglow.qt.QtWidgets import QApplication, QProgressDialog
    QApplication.processEvents()
    assert not [w for w in QApplication.topLevelWidgets()
                if isinstance(w, QProgressDialog) and w.isVisible()]


def test_a_configuration_shows_whatever_case_its_extension_has():
    """Logitech's software saves `.EZHex`; matching is case-sensitive on Linux and macOS,
    so a backup made by it did not show in the dialog at all."""
    from fnmatch import fnmatchcase

    from afterglow.gui.constants import EZHEX_OPEN_FILTER, EZHEX_PATTERNS
    patterns = EZHEX_PATTERNS.split()
    for name in ("mine.ezhex", "backup.EZHex", "OLD.EZHEX", "renamed.Ezhex"):
        assert any(fnmatchcase(name, p) for p in patterns), name
    assert EZHEX_OPEN_FILTER.endswith("All files (*)")
