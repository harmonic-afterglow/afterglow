"""What stands between an 880 and a configuration it cannot run, and what is said when a
write goes wrong. The remote erases its old configuration first, and its application runs
whatever is well formed; its safe mode takes a new one, and answers a read with packets
libconcord takes for another remote's.
Format reference: docs/harmony_880/image.md (When a write goes wrong)
"""
from __future__ import annotations

import time
import types
from pathlib import Path

import pytest

from afterglow import concord, ezhex, prewrite, remotes
from afterglow.backends.harmony_880 import backend, container, rules
from afterglow.gui import remote_ops
from test_harmony_880 import OURS_8 as OURS
from test_harmony_880_build import broken, household, made, plain, set_first

PROFILE = remotes.get("harmony-880")
APP, BOOT = 0, 3                          # the software a remote says it is running
INVALIDATE, WRITE, VERIFY, SET_TIME = 9, 11, concord.STAGE_VERIFY_CONFIG, \
    concord.STAGE_SET_TIME


def file_of(payload: bytes) -> bytes:
    return ezhex.header_for_profile(PROFILE, len(payload), ezhex.checksum(payload)) + payload


def wrapped(tmp_path, payload=None) -> Path:
    path = tmp_path / "new.ezhex"
    path.write_bytes(file_of(payload or plain()))
    return path


# --- what is refused before a write

def test_an_opening_list_that_switches_the_remote_off_is_refused():
    def change(layout):
        header = layout.blocks[(0, "header")].fields["sections"]
        layout.blocks[(header[9], container.SECTIONS[9])].fields["atoms"] = [rules.POWER_DOWN]
    assert "the list it opens with switches the remote off" in broken(change)


def test_a_letter_that_is_not_the_size_it_says_is_refused():
    def change(layout):
        glyph = next(block for block in layout.of("glyph") if block.fields["width"] > 1)
        glyph.fields["width"] -= 1
    assert any("the letter at" in problem and "not the size it says" in problem
               for problem in broken(change))


def test_a_variable_that_counts_past_its_changes_is_refused():
    def change(layout):
        layout.of("variable")[-1].fields["after_count"] = 1
    assert any("more changes than it lists" in problem for problem in broken(change))


def test_a_file_whose_keys_are_all_overwritten_is_answered_at_once():
    """Each of its thousands of rows breaks a rule, and the check took minutes over them."""
    def change(layout):
        for block in layout.of("bindings"):
            block.fields["rows"] = [(0xFF,) * len(row) for row in block.fields["rows"]]
    started = time.monotonic()
    assert len(broken(change)) > 100
    assert time.monotonic() - started < 20


def test_a_configuration_of_another_of_the_three_is_refused():
    with pytest.raises(ValueError, match="for skin 17, and the Harmony 880 is skin 15"):
        backend.validate_payload(made(household("harmony-885"))["image"], PROFILE)


def test_the_refusal_says_that_nothing_was_written(tmp_path):
    layout = container.read(plain())
    set_first(layout, (0xFFFE, rules.CALL))
    path = wrapped(tmp_path, container.rewrite(layout))
    with pytest.raises(prewrite.Refused, match="so nothing was written") as raised:
        prewrite.file_checks(path)
    assert "names action list 65534" in raised.value.details
    prewrite.file_checks(wrapped(tmp_path))                   # and a good one passes


def test_a_file_for_a_board_nobody_has_shown_is_checked_like_any_other(tmp_path):
    layout = container.read(plain())
    set_first(layout, (0xFFFE, rules.CALL))
    path = wrapped(tmp_path, container.rewrite(layout))
    path.write_bytes(path.read_bytes().replace(b"1.8.0", b"1.9.0"))
    with pytest.raises(prewrite.Refused):
        prewrite.file_checks(path)


# --- the remote, as libconcord shows it

class _Library:
    """libconcord with an 880: what a write does, and which calls came."""

    def __init__(self, fail_at=None, error=4, resets=0, clock=0):
        self.fail_at, self.error, self.resets, self.clock = fail_at, error, resets, clock
        self.calls = []

    def read_and_parse_file(self, _path, kind):
        kind._obj.value = concord.LC_FILE_TYPE_CONFIGURATION
        return 0

    def update_configuration(self, callback, _arg, _no_reset):
        self.calls.append("write")
        for stage in (INVALIDATE, WRITE, VERIFY, SET_TIME):
            callback(stage, 0, 1, 2, 0, None, None)
            if stage == self.fail_at:
                return self.error
        return 0

    def reset_remote(self, _callback, _arg):
        self.calls.append("restart")
        return self.resets

    def set_time(self, _callback, _arg):
        self.calls.append("clock")
        return self.clock

    def delete_opfile_obj(self):
        pass

    def lc_strerror(self, error):
        return b"error %d" % error


class _Remote(concord.Remote):
    """Afterglow's own remote on that library; only the identity's fields are made up."""

    def __init__(self, library, software=APP, board="1.8.0", held=None):
        self.lib, self.software, self.board, self.held = library, software, board, held
        self.last_restart_error = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def identity(self, on_progress=None):
        found = {"arch": 8, "skin": 15, "flash": PROFILE.flash, "board": self.board,
                 "software_type": self.software, "firmware": "4.4", "mfg": "Logitech",
                 "model": "Harmony 880", "can_write": True, "can_read": True,
                 "config_valid": True, "config_used": 1, "config_total": 2}
        found["safe_mode"] = concord._in_safe_mode(found)
        self._read_as(found)
        return found

    def save_config(self, path, _on_progress=None):
        Path(path).write_bytes(file_of(self.held or plain()))


def run(monkeypatch, tmp_path, remote, operation="write", **settings) -> types.SimpleNamespace:
    """What the worker said while it worked, and how it ended."""
    monkeypatch.setattr(remote_ops.concord, "Remote", lambda: remote)
    said = types.SimpleNamespace(warnings=[], done=[], asked=[])
    settings.setdefault("path", str(wrapped(tmp_path)))
    if operation == "write":
        settings.setdefault("backup", str(tmp_path / "before.ezhex"))
    worker = remote_ops.RemoteWorker(operation, None, **settings)
    worker.warning.connect(said.warnings.append)
    worker.done.connect(lambda ok, text: said.done.append((ok, text)))
    worker.unconfirmed.connect(lambda what, kind: said.asked.append((what, kind)))
    worker.run()
    return said


def test_the_clock_is_set_after_the_restart(qapp_or_skip, monkeypatch, tmp_path):
    library = _Library()
    said = run(monkeypatch, tmp_path, _Remote(library))
    assert library.calls == ["write", "restart", "clock"]
    assert said.done == [(True, "The configuration was written and verified.")]
    assert said.warnings == []


@pytest.mark.parametrize("library, why", [
    (_Library(clock=10), "error 10"), (_Library(resets=11), "not seen after its restart")])
def test_a_clock_left_unset_is_said_and_is_no_failed_write(
        qapp_or_skip, monkeypatch, tmp_path, library, why):
    said = run(monkeypatch, tmp_path, _Remote(library))
    assert said.done[0][0] is True
    assert any(why in line and "clock" in line for line in said.warnings)


def test_after_a_restart_nothing_saw_the_way_into_safe_mode_is_said(
        qapp_or_skip, monkeypatch, tmp_path):
    said = run(monkeypatch, tmp_path, _Remote(_Library(resets=11)))
    assert PROFILE.not_answering in said.done[0][1]


def test_in_safe_mode_nothing_is_read_and_a_write_is_called_unchecked(
        qapp_or_skip, monkeypatch, tmp_path):
    library = _Library(VERIFY, concord.LC_ERROR_VERIFY)
    said = run(monkeypatch, tmp_path, _Remote(library, BOOT))
    assert not (tmp_path / "before.ezhex").exists()
    assert library.calls == ["write", "restart", "clock"]
    [(ok, text)] = said.done
    assert ok and "could not be checked" in text and "verified" not in text
    assert said.warnings[0] == remote_ops.SAFE_MODE_UNREAD_NOTE
    assert "No backup was taken" in said.warnings[1]


def test_in_safe_mode_a_write_that_stops_is_still_a_failure(
        qapp_or_skip, monkeypatch, tmp_path):
    said = run(monkeypatch, tmp_path, _Remote(_Library(WRITE), BOOT))
    assert said.done[0][0] is False and "did not reach the remote whole" in said.done[0][1]


def test_a_check_that_fails_outside_safe_mode_is_a_failed_write(
        qapp_or_skip, monkeypatch, tmp_path):
    library = _Library(VERIFY, concord.LC_ERROR_VERIFY)
    said = run(monkeypatch, tmp_path, _Remote(library))
    assert said.done[0][0] is False and library.calls == ["write"]


def test_reading_in_safe_mode_is_refused(qapp_or_skip, monkeypatch, tmp_path):
    said = run(monkeypatch, tmp_path, _Remote(_Library(), BOOT), "read",
               path=str(tmp_path / "read.ezhex"))
    assert said.done[0][0] is False and "cannot be read or backed up" in said.done[0][1]
    assert not (tmp_path / "read.ezhex").exists()


def test_a_half_written_configuration_is_never_named_as_the_way_back(
        qapp_or_skip, monkeypatch, tmp_path):
    """The remote says how long the configuration is that never arrived whole, so it is
    read, saved and sealed like a whole one."""
    half = plain()[:len(plain()) // 2].ljust(len(plain()), b"\xff")
    said = run(monkeypatch, tmp_path, _Remote(_Library(WRITE), held=half))
    assert any("cannot be put back" in line for line in said.warnings)
    assert "before.ezhex" not in said.done[0][1]
    said = run(monkeypatch, tmp_path, _Remote(_Library(WRITE)))
    assert "before.ezhex" in said.done[0][1] and said.warnings == []


def test_a_board_nobody_has_shown_is_asked_about_first(qapp_or_skip, monkeypatch, tmp_path):
    library = _Library()
    said = run(monkeypatch, tmp_path, _Remote(library, board="1.9.0"))
    assert library.calls == [] and said.asked[0][1] == "revision"
    assert not (tmp_path / "before.ezhex").exists()
    run(monkeypatch, tmp_path, _Remote(library, board="1.9.0"), accept_unconfirmed=True)
    assert library.calls == ["write", "restart", "clock"]


# --- the profiles' advice

@pytest.mark.parametrize("remote", OURS)
def test_the_advice_says_how_to_reach_safe_mode_and_that_nobody_has_tried(remote):
    profile = remotes.get(remote)
    backup = Path("/home/x/Backups/a.ezhex")
    library = _Remote(None)
    for stage in (concord.STAGE_FINALIZE_UPDATE, WRITE):
        library._last_stage = stage
        said = remote_ops._write_stopped(library, {"skin": OURS[remote]}, backup)
        assert "'a.ezhex'" in said and str(backup.parent) in said
        assert "{" not in said and said.isascii()
        assert "hold the Off key" in said and "Safe Mode Requested!" in said
        assert "have not been tried on a real remote" in said
    assert "hold the Off key" in profile.not_answering and profile.not_answering.isascii()
    assert "have not been tried on a real remote" in profile.not_answering


def test_a_profile_says_where_its_builds_have_run_or_fails_to_load():
    assert remotes._tried({"tried": "emulator"}) == remotes.EMULATOR
    with pytest.raises(ValueError, match="tried is"):
        remotes._tried({"id": "x", "tried": "a simulator"})


def test_the_question_before_a_write_says_no_real_remote_has_run_one(
        qapp_or_skip, monkeypatch):
    from afterglow.gui import tabs
    from afterglow.qt.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box.informativeText()))
    for profile in (PROFILE, remotes.get("harmony-650")):
        assert tabs.UpdateTab._confirm_experimental(None, profile) is None
    assert "on a real Harmony 880 yet, only in an emulator" in shown[0]
    assert PROFILE.not_answering in shown[0]
    assert "only a few remotes" in shown[1] and "emulator" not in shown[1]
