"""The project on screen is put on disk before the remote is written, and offered at the
next start when Afterglow ended without closing: a crash as a write finished lost a
project that had never been saved."""
from __future__ import annotations

import errno
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

import projects
from afterglow import paths, project_backups, remotes, work_folder

WRITABLE = [profile.id for profile in remotes.load_all() 
            if profile.buildable and not profile.write_off]
WRITING_OFF = [profile.id for profile in remotes.load_all() if profile.write_off]


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Folders of this test's own, for this process and those it starts."""
    for name, folder in (("AFTERGLOW_HOME", "docs"), ("XDG_DATA_HOME", "data"),
                         ("XDG_CACHE_HOME", "cache"), ("XDG_CONFIG_HOME", "config")):
        monkeypatch.setenv(name, str(tmp_path / folder))
    # `paths` keeps its first answers, so the folders are given to this process here
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path / "data" / "afterglow")
    monkeypatch.setattr(paths, "user_folder",
                        lambda kind: tmp_path / "docs" / paths.FOLDERS[kind])
    return tmp_path


@pytest.fixture
def make(qapp_or_skip, home, monkeypatch):
    """Windows whose Flash is confirmed and builds and writes nothing."""
    from afterglow.gui import app
    from afterglow.qt.QtCore import QSettings
    from afterglow.qt.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    QSettings("Afterglow", "Afterglow").remove(app.LAST_PROJECT_KEY)
    windows = []

    def window(project=None, dirty=True):
        win = app.MainWindow()
        monkeypatch.setattr(win, "_measure_space", lambda: None)
        monkeypatch.setattr(win.update_tab, "_confirm_experimental",
                            lambda _profile: home / "backup.ezhex")
        win.built = []
        monkeypatch.setattr(win.update_tab, "_build",
                            lambda *a, **k: win.built.append(copies(win)))
        if project is not None:
            win.project.clear()
            win.project.update(project)
            win._reload_tabs()
            win._dirty = dirty
        windows.append(win)
        return win
    yield window
    for win in windows:
        win._mark_clean()
        win.close()
    QSettings("Afterglow", "Afterglow").remove(app.LAST_PROJECT_KEY)


def copies(win):
    owner = win._project_path or win._kept_from
    return [p for p in project_backups.history(owner)
            if p.stem.endswith(project_backups.BEFORE_WRITE)]


def crash(win):
    """What the system does for a process that ends: its lock goes, its note stays."""
    note, lock = win._unsaved._note, win._unsaved._lock
    win._unsaved._note = win._unsaved._lock = None
    if lock is not None:
        work_folder.let_go(lock)
    return note


def answer(monkeypatch, *answers):
    from afterglow.gui.app import MainWindow
    asked, left = [], list(answers)

    def wants(_self, kept):
        asked.append(kept.copy)
        return left.pop(0)
    monkeypatch.setattr(MainWindow, "_wants_unsaved", wants)
    return asked


def household(remote="harmony-one"):
    return projects.project_for(remote)


# before the write
@pytest.mark.parametrize("remote", WRITABLE)
def test_every_remote_has_its_project_on_disk_before_anything_is_built_or_written(
        make, monkeypatch, remote):
    win = make(household(remote))
    monkeypatch.setattr(win.update_tab, "_ready_to_build", lambda: True)
    win.update_tab.flash()
    [[kept]] = win.built                       # there when the build began
    whole = json.loads(kept.read_text(encoding="utf-8"))
    whole.pop("saved_by")
    win.project.pop("saved_by", None)
    assert whole == json.loads(json.dumps(win.project))
    assert kept.parent == project_backups.folder_for(None)


@pytest.mark.parametrize("remote", WRITING_OFF)
def test_a_remote_afterglow_does_not_write_to_is_neither_built_for_nor_kept(
        make, monkeypatch, remote):
    win = make(household(remote))
    monkeypatch.setattr(win.update_tab, "_ready_to_build", lambda: True)
    win.update_tab.flash()
    assert win.built == [] and copies(win) == []


def test_a_saved_project_with_no_changes_needs_no_copy_and_is_not_offered(make, home):
    win = make(household())
    assert win._write_project(home / "living.json")
    win._project_path = str(home / "living.json")
    win.update_tab.flash()
    assert win.built == [[]]
    crash(win)
    assert project_backups.left_behind() == []


def test_flashing_again_unchanged_keeps_one_copy_and_changes_keep_the_last_few(make):
    win = make(household())
    win.update_tab.flash()
    win.update_tab.flash()
    assert len(copies(win)) == 1
    for number in range(8):
        win.project["devices"][0]["label"] = f"TV {number}"
        win.update_tab.flash()
    kept = [json.loads(p.read_text())["devices"][0]["label"] for p in copies(win)]
    assert kept == ["TV 3", "TV 4", "TV 5", "TV 6", "TV 7"]
    assert len(list(project_backups._notes())) == 1


def test_copies_made_before_writes_do_not_push_out_the_saved_versions(make, home):
    win = make(household())
    path = home / "living.json"
    for number in range(4):
        win.project["devices"][0]["label"] = f"Saved {number}"
        win._write_project(path)
    win._project_path = str(path)
    saved = [p for p in project_backups.history(path)]
    assert len(saved) == 3
    for number in range(8):
        win.project["devices"][0]["label"] = f"TV {number}"
        win.update_tab.flash()
    assert [p for p in project_backups.history(path) if p in saved] == saved
    assert len(copies(win)) == project_backups.KEEP_BEFORE_WRITE


@pytest.mark.parametrize("go_on", [True, False])
def test_a_full_disk_is_said_and_the_person_decides(make, monkeypatch, go_on):
    from afterglow.qt.QtWidgets import QMessageBox
    win = make(household())

    def full(_handle):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(project_backups.os, "fsync", full)
    said = []

    def shown(box):
        said.append(box.text())
        box.picked = next(b for b in box.buttons()
                          if ("Write" in b.text()) == go_on)
    monkeypatch.setattr(QMessageBox, "exec", shown)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: box.picked)
    win.update_tab.flash()
    [text] = said
    assert "The disk is full." in text and "Write to the remote anyway?" in text
    assert text.isascii()
    assert len(win.built) == go_on
    folder = project_backups.folder_for(None)
    assert list(folder.iterdir()) == [], "half a file was left"
    assert project_backups._notes() == []


def test_a_disk_that_fills_part_way_leaves_the_earlier_copy_whole(home, monkeypatch):
    target = home / "copy.json"
    project_backups.write_whole(target, '{"whole": 1}')
    monkeypatch.setattr(project_backups.os, "replace",
                        lambda *_a: (_ for _ in ()).throw(OSError(errno.ENOSPC, "full")))
    with pytest.raises(OSError):
        project_backups.write_whole(target, '{"whole": 2}')
    assert target.read_text() == '{"whole": 1}'
    assert list(home.glob("*.saving")) == []


def test_flashing_a_file_keeps_unsaved_work_and_leaves_a_saved_project_alone(
        make, monkeypatch):
    from afterglow.gui import flash_file
    asked = []
    monkeypatch.setattr(flash_file, "flash_file_dialog",
                        lambda _parent, _start, before_write: asked.append(before_write()))
    win = make(household())
    win.flash_file()
    assert asked == [True] and len(copies(win)) == 1
    blank = make()
    monkeypatch.setattr(blank, "keep_before_write", lambda: pytest.fail("nothing unsaved"))
    blank.flash_file()


# the next start
CHILD = """
import json, sys, time
from pathlib import Path
from afterglow.qt.QtWidgets import QApplication, QMessageBox
app = QApplication([])
from afterglow.gui.app import MainWindow
win = MainWindow()
win.project.clear()
win.project.update(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
win._reload_tabs()
win._mark_dirty()
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
tab = win.update_tab
tab._confirm_experimental = lambda _profile: Path("backup.ezhex")
tab._build = lambda _out, then, **_k: then()
def writing(*_a, **_k):
    print("writing", flush=True)
    time.sleep(120)
tab._run = writing
tab.flash()
"""


def test_an_afterglow_killed_during_the_write_has_its_project_offered_once(
        make, home, monkeypatch):
    """A real process, really killed: after the copy, before the end of the write."""
    project = household()
    (home / "in.json").write_text(json.dumps(project), encoding="utf-8")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
               PYTHONPATH=str(Path(paths.__file__).resolve().parent.parent))
    (home / "child.py").write_text(CHILD, encoding="utf-8")
    child = subprocess.Popen([sys.executable, str(home / "child.py"), str(home / "in.json")],
                             env=env, stdout=subprocess.PIPE, text=True)
    try:
        for line in child.stdout:
            if line.strip() == "writing":
                break
        else:
            pytest.fail("the child never reached the write")
        assert project_backups.left_behind() == [], "taken from a running Afterglow"
    finally:
        child.kill()
        child.wait()
    asked = answer(monkeypatch, True)
    win = make()
    assert win.offer_unsaved_project()
    assert len(asked) == 1
    assert [d["label"] for d in win.project["devices"]] == \
        [d["label"] for d in project["devices"]]
    assert win._dirty and win._project_path is None
    # it is this window's now: another start is not offered it, a crash offers it again
    assert project_backups.left_behind() == []
    crash(win)
    [again] = project_backups.left_behind()
    again.drop()


def test_declined_it_is_not_offered_again_and_stays_with_the_earlier_versions(
        make, monkeypatch):
    from afterglow.qt.QtWidgets import QFileDialog
    first = make(household())
    first.update_tab.flash()
    [kept] = copies(first)
    crash(first)
    asked = answer(monkeypatch, False)
    win = make()
    assert not win.offer_unsaved_project() and not win.offer_unsaved_project()
    assert asked == [kept] and kept.is_file()
    opened = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        lambda _p, _t, folder, _f: opened.append(folder) or (str(kept), ""))
    win.show_backups()                       # an Untitled window finds it
    assert opened == [str(kept.parent)]
    assert win.project["devices"] and win._dirty and win._project_path is None


def test_the_persons_own_file_is_never_written_over(make, home, monkeypatch):
    from afterglow.gui.app import LAST_PROJECT_KEY
    from afterglow.qt.QtCore import QSettings
    path = home / "living.json"
    first = make(household())
    first._write_project(path)
    first._project_path = str(path)
    before = path.read_bytes()
    first.project["devices"][0]["label"] = "Changed"
    first._mark_dirty()
    first.update_tab.flash()
    crash(first)
    answer(monkeypatch, True)
    win = make()
    assert win.offer_unsaved_project()
    assert win.project["devices"][0]["label"] == "Changed"
    assert win._project_path is None and path.read_bytes() == before
    # Save asks, starting at that file; the next start still reopens it, not the copy
    assert win._suggested_project_path() == path
    assert QSettings("Afterglow", "Afterglow").value(LAST_PROJECT_KEY) == str(path)
    win.update_tab.flash()                   # flashed again: still a version of that file
    assert copies(win)[-1].parent == project_backups.folder_for(path)
    assert path.read_bytes() == before


def _saves(win, home):
    assert win._write_project(home / "saved.json")


def _closes_without_saving(win, _home):
    win.close()


def _starts_another(win, _home):
    win.new_project()


@pytest.mark.parametrize("ending", [_saves, _closes_without_saving, _starts_another])
def test_saved_closed_or_given_up_there_is_nothing_to_offer(make, home, monkeypatch, ending):
    from afterglow.gui.app import MainWindow
    from afterglow.qt.QtWidgets import QMessageBox
    win = make(household())
    win.update_tab.flash()
    assert len(project_backups._notes()) == 1
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Discard)
    monkeypatch.setattr(MainWindow, "_choose_remote", lambda *a, **k: ("harmony-one", 54))
    ending(win, home)
    crash(win)
    assert project_backups.left_behind() == []
    assert not list(project_backups._notes_folder().iterdir())


def test_staying_at_the_closing_question_keeps_it_offered(make, monkeypatch):
    from afterglow.qt.QtWidgets import QMessageBox
    win = make(household())
    win.update_tab.flash()
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Cancel)
    win.close()
    crash(win)
    [left] = project_backups.left_behind()
    left.drop()


def test_two_windows_do_not_take_each_others_copy(make, monkeypatch):
    one, two = make(household()), make(household("harmony-900"))
    one.update_tab.flash()
    [first] = copies(one)
    asked = answer(monkeypatch, True)
    assert not two.offer_unsaved_project() and asked == []
    for number in range(8):                  # the same folder, past the few kept
        two.project["devices"][0]["label"] = f"TV {number}"
        two.update_tab.flash()
    assert first.is_file()
    two._unsaved.drop()                      # saved in the second window
    crash(one)
    # two starting at once: the first to look holds it until it is answered
    [left] = project_backups.left_behind()
    assert left.copy == first and project_backups.left_behind() == []
    left.release()
    [left] = project_backups.left_behind()
    left.drop()


def test_of_two_crashed_windows_the_newest_is_asked_first_and_the_rest_next_time(
        make, monkeypatch):
    kept = []
    for number, remote in enumerate(("harmony-one", "harmony-900")):
        win = make(household(remote))
        win.update_tab.flash()
        kept.append(max(copies(win), key=lambda p: p.stat().st_mtime_ns))
        os.utime(kept[-1], (1_700_000_000 + number, 1_700_000_000 + number))
        crash(win)
    asked = answer(monkeypatch, True, True)
    assert make().offer_unsaved_project() and asked == [kept[1]]
    assert make().offer_unsaved_project() and asked == [kept[1], kept[0]]


def _as_an_older_afterglow_wrote(project):
    """A command in the remote's own code, and a field since retired."""
    from test_native_codes_on_1100 import XBOX_360_OK, _device, _native
    project = json.loads(json.dumps(project))
    project.pop("saved_by", None)
    project["settings"]["remote"] = "harmony-1100"
    project["devices"] = [_device(OK=_native(XBOX_360_OK))]
    project["activities"] = [{"label": "Watch TV", "manual_startup": True}]
    return project


def test_an_older_project_is_kept_offered_and_brought_up_to_date(make, home, monkeypatch):
    """Opened from an older Afterglow's file, changed and flashed; then the copy itself in
    the older form, as when Afterglow was updated after the crash. Neither is written over."""
    path = home / "old.json"
    path.write_text(json.dumps(_as_an_older_afterglow_wrote(household("harmony-1100"))),
                    encoding="utf-8")
    first = make()
    first._load_project_file(path)           # converted, and saved so, as before
    before = path.read_bytes()
    first.project["devices"][0]["label"] = "Changed"
    first._mark_dirty()
    first.update_tab.flash()
    [kept] = copies(first)
    copy = json.loads(kept.read_text())
    assert copy["devices"][0]["signals"]["OK"]["kind"] == "protocol"
    crash(first)
    older = _as_an_older_afterglow_wrote(copy)
    older["devices"][0]["label"] = "Changed"
    kept.write_text(json.dumps(older), encoding="utf-8")
    was = kept.read_bytes()
    answer(monkeypatch, True)
    win = make()
    assert win.offer_unsaved_project()
    [device], [activity] = win.project["devices"], win.project["activities"]
    assert device["label"] == "Changed" and device["signals"]["OK"]["kind"] == "protocol"
    assert "manual_startup" not in activity and win._dirty
    assert path.read_bytes() == before and kept.read_bytes() == was


def test_a_note_whose_copy_is_gone_or_damaged_is_cleared_without_a_question(make):
    for damage in (lambda p: p.unlink(), lambda p: p.write_text('{"devices": [')):
        win = make(household())
        win.project["devices"][0]["label"] = repr(damage)
        win.update_tab.flash()
        kept = copies(win)[-1]
        crash(win)
        damage(kept)
        assert project_backups.left_behind() == [] and project_backups._notes() == []


def test_pictures_named_from_the_projects_own_folder_are_still_found(make, home):
    own = home / "Shared"
    (own / "assets").mkdir(parents=True)
    (own / "assets" / "logo.png").write_bytes(b"png")
    project = household()
    project["assets"] = [{"name": "logo.png", "source": "assets/logo.png"},
                         {"name": "gone.png", "source": "assets/gone.png"}]
    win = make(project)
    win._project_path = str(own / "project.json")
    win._dirty = True
    win.update_tab.flash()
    [kept] = copies(win)
    sources = [a["source"] for a in json.loads(kept.read_text())["assets"]]
    assert Path(sources[0]).read_bytes() == b"png" and sources[1] == "assets/gone.png"
    assert win.project["assets"][0]["source"] == "assets/logo.png"


def test_the_question_says_which_project_where_it_stays_and_is_plain_text(
        make, home, monkeypatch):
    from afterglow.qt.QtWidgets import QMessageBox
    win, said = make(household()), []

    def shown(box):
        said.append(box.text() + "\n" + box.informativeText())
        box.picked = next(b for b in box.buttons() if b.text() == "Do not open")
    monkeypatch.setattr(QMessageBox, "exec", shown)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: box.picked)
    for path in (None, home / "living.json"):
        win._project_path = str(path) if path else None
        win.update_tab.flash()
        folder = project_backups.folder_for(path)
        crash(win)
        assert not make().offer_unsaved_project()
        assert said[-1].isascii() and str(folder) in said[-1]
        assert ("never been saved" in said[-1]) == (path is None)
    assert str(home / "living.json") in said[-1] and "'living'" in said[-1]


def test_a_problem_report_does_not_carry_the_copy(make, home):
    import zipfile
    from afterglow import problem_report
    win = make(household())
    win.project["devices"][0]["label"] = "Only In The Copy"
    win.update_tab.flash()
    target = home / "report.zip"
    problem_report.write(target)
    with zipfile.ZipFile(target) as report:
        assert not any(b"Only In The Copy" in report.read(name)
                       for name in report.namelist())
