"""Reading, writing and checking the remote say what happened in the person's words
(docs/error-messages.md): what is safe, what to do, and libconcord's own words only in
the details. These pin the key facts; libconcord's codes are in test_problems.py."""
from __future__ import annotations

import sys

import pytest

from afterglow import concord, problems, remotes


def test_an_identity_field_is_said_as_the_person_knows_it():
    assert concord.FIELD_WORDS["skin"] == "model"
    assert concord.FIELD_WORDS["board"] == "circuit board version"
    known = next(skin for skin, entry in remotes.models().items()
                 if entry.get("model") and not str(entry["model"]).isdigit())
    assert concord._field_value("skin", known).startswith("a Harmony") or \
        concord._field_value("skin", known).startswith("a ")
    assert concord._field_value("board", "0.0.15") == "0.0.15"


def test_a_packaged_afterglow_without_its_libconcord_is_a_fault_to_reinstall(monkeypatch):
    monkeypatch.setattr(concord, "LIBRARY_NAMES", ())
    monkeypatch.setattr(concord, "_bundled_candidates", lambda: [])
    monkeypatch.delenv("AFTERGLOW_LIBCONCORD", raising=False)
    monkeypatch.setattr(concord.ctypes.util, "find_library", lambda _name: None)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    with pytest.raises(concord.NotAvailable) as raised:
        concord._load()
    said = problems.explain(raised.value, "identify")
    assert said.fault and "Reinstalling Afterglow should fix this" in said.full
    assert "libconcord" not in said.full and "libconcord" in said.details


def test_from_source_the_missing_library_still_says_how_to_build_it(monkeypatch):
    monkeypatch.setattr(concord, "LIBRARY_NAMES", ())
    monkeypatch.setattr(concord, "_bundled_candidates", lambda: [])
    monkeypatch.delenv("AFTERGLOW_LIBCONCORD", raising=False)
    monkeypatch.setattr(concord.ctypes.util, "find_library", lambda _name: None)
    monkeypatch.delattr(sys, "frozen", raising=False)
    with pytest.raises(concord.NotAvailable) as raised:
        concord._load()
    assert str(raised.value).startswith("Afterglow cannot reach the remote")
    assert "Concordance" in str(raised.value)


def test_an_incomplete_backup_says_what_to_do(tmp_path):
    from afterglow.gui import remote_ops
    path = tmp_path / "backup.ezhex"
    path.write_bytes(b"<INFORMATION><BINARYDATASIZE>100</BINARYDATASIZE></INFORMATION>\n"
                     + bytes(10))
    with pytest.raises(problems.Problem) as raised:
        remote_ops._check_backup(path)
    assert "incomplete" in str(raised.value) and "plug it back in" in str(raised.value)


def test_a_backup_that_failed_says_nothing_was_written_in_one_message():
    """No message of another operation glued after it: each is whole on its own."""
    read = problems.say("write.no_backup_read")
    saved = problems.say("write.no_backup_saved", folder="/home/x/Backups",
                         why="The disk is full.")
    for said in (read, saved):
        assert "nothing was written - the remote is unchanged" in said
    assert "Reading the remote" not in read and "plug it back in" in read
    assert "in /home/x/Backups, so nothing was written" in saved


def test_a_write_stopped_part_way_names_the_backup_in_one_message():
    said = problems.say("remote.write_stopped_backup", backup="'Harmony One 12-15.ezhex'",
                        folder="/home/x/Backups")
    assert "write the backup Afterglow saved just before, 'Harmony One 12-15.ezhex', with " \
        "Settings > Flash a Configuration File" in said
    assert "The backup Afterglow saved just before:" not in said


def test_the_temporary_folder_message_says_what_to_set():
    with pytest.raises(concord.RemoteError) as raised:
        original = concord._staging_dirs
        concord._staging_dirs = lambda: iter(())
        try:
            with concord.staged_file("x"):
                pass
        finally:
            concord._staging_dirs = original
    said = str(raised.value)
    assert said.startswith("Afterglow could not find a folder for temporary files")
    assert "TMP" in said and "Nothing was changed" in said
