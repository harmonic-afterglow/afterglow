"""A remote whose profile turns writing off (`write_off`): it is built for and exported, and
no way of writing reaches it - Flash, Flash a Configuration File with or without Force, or
the first-write tool."""
from __future__ import annotations

import dataclasses

import pytest

from afterglow import concord, ezhex, prewrite, remotes
from afterglow.backends.harmony_880 import backend
from test_flash_file import _file, _Library, _LibraryRemote, ONE
from test_harmony_880_build import household, made

OFF = [profile for profile in remotes.load_all() if profile.write_off]
WAYS = {"write_config": lambda remote, path: remote.write_config(path),
        "check_write": lambda remote, path: remote.check_write(path, remote.identity()),
        "flash_file": lambda remote, path: remote.flash_file(path),
        "forced": lambda remote, path: remote.flash_file(path, force=True),
        "apply": lambda remote, path: remote._apply_config(path)}


def identity(profile, **other) -> dict:
    return {"arch": profile.arch, "skin": profile.skin, "flash": profile.flash,
            "board": profile.board, "software_type": 0, "model": profile.model,
            "firmware": "1.0", "can_write": True, "can_read": True, **other}


def attached(who: dict) -> _LibraryRemote:
    remote = _LibraryRemote(who)
    remote.lib = _Library(kind=concord.LC_FILE_TYPE_CONFIGURATION)
    return remote


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """A whole, good file for an 890."""
    profile = remotes.get("harmony-890")
    payload = made(household(profile.id))["image"]
    path = tmp_path_factory.mktemp("off") / "good.ezhex"
    path.write_bytes(ezhex.header_for_profile(profile, len(payload), ezhex.checksum(payload))
                     + payload)
    assert backend.validate_payload(payload, profile)
    return path


def test_the_remotes_it_is_off_for():
    assert [profile.id for profile in OFF] == ["harmony-890", "harmony-895"]
    for profile in OFF:
        assert profile.buildable and profile.write_off.isascii()
        assert profile.to_json()["write_off"] == profile.write_off


@pytest.mark.parametrize("way", WAYS)
def test_a_good_file_for_it_is_written_no_way_at_all(built, way):
    remote = attached(identity(remotes.get("harmony-890")))
    with pytest.raises(concord.RemoteError, match="does not write to the Harmony 890 yet: .*"
                                                  "Nothing was written"):
        WAYS[way](remote, built)
    assert not remote.lib.written


@pytest.mark.parametrize("profile", OFF, ids=lambda profile: profile.id)
@pytest.mark.parametrize("other", [{}, {"board": "9.9.9"}, {"software_type": 3}],
                         ids=["as known", "another board", "another software"])
def test_another_remotes_file_is_not_forced_onto_it(tmp_path, profile, other):
    remote = attached(identity(profile, **other))
    with pytest.raises(concord.RemoteError, match="does not write to the"):
        remote.flash_file(_file(tmp_path), force=True)
    assert not remote.lib.written


def test_its_file_is_not_forced_onto_another_remote(built):
    remote = attached(ONE)
    with pytest.raises(concord.RemoteError, match="does not write to the Harmony 890 yet"):
        remote.flash_file(built, force=True)
    assert not remote.lib.written


def test_the_first_write_tool_is_refused_too(built):
    profile = remotes.get("harmony-890")
    remote = attached(identity(profile))
    with pytest.raises((concord.RemoteError, remotes.NotWritable)):
        remote._authorize_experimental_config(built, identity(profile))


def test_with_writing_on_the_same_file_passes_the_same_checks(built, monkeypatch):
    """What refuses it is the setting and nothing else."""
    on = [dataclasses.replace(profile, write_off="") for profile in remotes.load_all()]
    monkeypatch.setattr(remotes, "load_all", lambda *_a, **_k: on)
    monkeypatch.setattr(remotes, "get", lambda name: next(p for p in on if p.id == name))
    prewrite.file_checks(built)


@pytest.mark.parametrize("value", [True, "", "no full stop"])
def test_it_is_a_sentence_that_says_why_or_the_library_does_not_load(value):
    with pytest.raises(ValueError, match="write_off is the sentence"):
        remotes._write_off({"id": "x", "write_off": value})
    assert remotes._write_off({"id": "x"}) == ""


# --- the window

@pytest.fixture
def window(qapp_or_skip, monkeypatch):
    from afterglow import concord as library
    from afterglow.gui import tabs
    from afterglow.gui.app import MainWindow
    from afterglow.qt.QtWidgets import QMessageBox
    said = []
    monkeypatch.setattr(QMessageBox, "information",
                        lambda _parent, _title, text, *a, **k: said.append(text))
    monkeypatch.setattr(library, "available", lambda: True)
    window = MainWindow()
    said.clear()
    monkeypatch.setattr(tabs, "project_remote", lambda _project: remotes.get("harmony-890"))
    window.update_tab.refresh()
    window.said = said
    yield window
    window.close()


def test_flash_is_off_with_the_reason_and_export_is_not(window, monkeypatch):
    tab, built = window.update_tab, []
    reason = remotes.get("harmony-890").write_off
    assert not tab.flash_btn.isEnabled() and tab.read_btn.isEnabled()
    assert reason in tab.flash_btn.toolTip() and reason in tab.write_off.text()
    assert not tab.write_off.isHidden() and "Export" in tab.write_off.text()
    monkeypatch.setattr(tab, "_ready_to_build", lambda: True)
    monkeypatch.setattr(tab, "_confirm_experimental",
                        lambda _profile: pytest.fail("offered to write"))
    monkeypatch.setattr(tab, "_build", lambda *a, **k: built.append(a))
    tab.flash()
    assert not built and reason in window.said[0]
    assert tab.can_build()


def test_flash_stays_off_after_a_build_and_comes_back_with_another_remote(window, monkeypatch):
    from afterglow.gui import tabs
    tab = window.update_tab
    tab._busy(True)
    assert not tab.read_btn.isEnabled()
    tab.refresh()
    assert not tab.flash_btn.isEnabled()
    tab._busy(False)
    assert tab.read_btn.isEnabled() and not tab.flash_btn.isEnabled()
    monkeypatch.setattr(tabs, "project_remote", lambda _project: remotes.get("harmony-880"))
    tab._busy(True)
    tab.refresh()
    assert not tab.flash_btn.isEnabled()          # not while the remote is in use
    tab._busy(False)
    assert tab.flash_btn.isEnabled() and tab.write_off.isHidden()
