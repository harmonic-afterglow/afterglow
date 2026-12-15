"""What the space bar and its window build go in one folder per process (work_folder.py),
removed at a normal exit and, if the process was killed, at the next start."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[1] / "src")


def _child(tmp_path, code: str, wait: bool = False):
    env = dict(os.environ, XDG_CACHE_HOME=str(tmp_path / "cache"), PYTHONPATH=SRC)
    script = ("import sys, time\n"
              "from afterglow import work_folder\n"
              "path = work_folder.folder()\n"
              "(path / 'measured-x.ezhex').write_bytes(b'built')\n"
              "print(path, flush=True)\n" + code)
    process = subprocess.Popen([sys.executable, "-c", script], env=env, cwd=tmp_path,
                               stdout=subprocess.PIPE, text=True)
    path = Path(process.stdout.readline().strip())
    if wait:
        process.wait(30)
    return process, path


def _root(tmp_path, monkeypatch):
    from afterglow import work_folder
    monkeypatch.setattr(work_folder, "root", lambda: tmp_path / "cache" / "afterglow" / "work")
    return work_folder


def test_a_normal_exit_leaves_nothing(tmp_path):
    process, path = _child(tmp_path, "", wait=True)
    assert process.returncode == 0 and not path.exists()


def test_a_killed_process_s_folder_is_removed_at_the_next_start(tmp_path, monkeypatch):
    process, path = _child(tmp_path, "time.sleep(60)\n")
    assert path.is_dir()
    process.kill()
    process.wait(30)
    assert path.is_dir()                       # nothing ran to remove it
    work_folder = _root(tmp_path, monkeypatch)
    assert work_folder.sweep() == []           # a minute's grace for a folder just made
    old = time.time() - work_folder.YOUNG_SECONDS - 5
    os.utime(path, (old, old))
    assert path in work_folder.sweep() and not path.exists()


def test_a_running_afterglow_s_folder_is_kept(tmp_path, monkeypatch):
    process, path = _child(tmp_path, "time.sleep(60)\n")
    try:
        work_folder = _root(tmp_path, monkeypatch)
        assert work_folder.sweep() == []
        assert (path / "measured-x.ezhex").read_bytes() == b"built"
    finally:
        process.kill()
        process.wait(30)


def test_a_folder_being_made_this_moment_is_kept(tmp_path, monkeypatch):
    work_folder = _root(tmp_path, monkeypatch)
    fresh = work_folder.root() / "123-new"
    fresh.mkdir(parents=True)                  # its lock file not written yet
    assert work_folder.sweep() == [] and fresh.is_dir()
    old = time.time() - work_folder.YOUNG_SECONDS - 5
    os.utime(fresh, (old, old))
    assert work_folder.sweep() == [fresh]


def test_old_loose_files_of_earlier_versions_go_once_they_are_a_day_old(tmp_path,
                                                                         monkeypatch):
    import tempfile
    work_folder = _root(tmp_path, monkeypatch)
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    stale = tmp_path / "afterglow-space-abc"
    stale.mkdir()
    recent = tmp_path / "afterglow-measured-def.ezhex"
    recent.write_bytes(b"x")
    other = tmp_path / "afterglow-share-ghi"
    other.mkdir()
    old = time.time() - work_folder.LEGACY_SECONDS - 5
    for path in (stale, other):
        os.utime(path, (old, old))
    assert work_folder.sweep() == [stale]
    assert recent.exists() and other.exists()


def _dead(work_folder, name: str) -> Path:
    """A folder left by a process that has gone: an unlocked lock file, made long ago."""
    path = work_folder.root() / name
    path.mkdir(parents=True)
    (path / work_folder.LOCK).write_bytes(b"")
    old = time.time() - 3600
    os.utime(path, (old, old))
    return path


_chmod = __import__("pytest").mark.skipif(
    sys.platform == "win32" or getattr(os, "geteuid", lambda: 1)() == 0,
    reason="permissions do not refuse here")


@_chmod
def test_an_unreadable_work_folder_does_not_stop_the_start(tmp_path, monkeypatch):
    work_folder = _root(tmp_path, monkeypatch)
    _dead(work_folder, "1-dead")
    os.chmod(work_folder.root(), 0)
    try:
        assert work_folder.sweep() == []
    finally:
        os.chmod(work_folder.root(), 0o700)


@_chmod
def test_an_unreadable_entry_is_skipped_and_the_rest_swept(tmp_path, monkeypatch):
    work_folder = _root(tmp_path, monkeypatch)
    closed = _dead(work_folder, "1-closed")
    dead = _dead(work_folder, "2-dead")
    os.chmod(closed, 0)
    try:
        assert work_folder.sweep() == [dead]
        assert closed.exists() and not dead.exists()
    finally:
        os.chmod(closed, 0o700)


def test_a_work_folder_that_is_a_file_does_not_stop_the_start(tmp_path, monkeypatch):
    work_folder = _root(tmp_path, monkeypatch)
    work_folder.root().parent.mkdir(parents=True)
    work_folder.root().write_text("not a folder")
    assert work_folder.sweep() == []


def test_an_unusable_cache_falls_back_to_a_private_temp_folder(tmp_path, monkeypatch):
    import tempfile
    work_folder = _root(tmp_path, monkeypatch)
    work_folder.root().parent.mkdir(parents=True)
    work_folder.root().write_text("not a folder")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "systmp"))
    (tmp_path / "systmp").mkdir()
    monkeypatch.setattr(work_folder, "_mine", {"path": None, "handle": None})
    path = work_folder.folder()
    try:
        assert path.parent == tmp_path / "systmp" and path.name.startswith("afterglow-work-")
        if sys.platform != "win32":
            assert path.stat().st_mode & 0o077 == 0
        assert work_folder.mkstemp("measured-").parent == path
    finally:
        work_folder.remove_mine()
    assert not path.exists()


def test_a_new_folder_whose_lock_is_not_taken_yet_is_kept(tmp_path, monkeypatch):
    """Between making its folder and locking the file, an Afterglow starting has an
    unlocked lock file; one sweeping at that moment must not remove it."""
    work_folder = _root(tmp_path, monkeypatch)
    starting = work_folder.root() / "1-starting"
    starting.mkdir(parents=True)
    (starting / work_folder.LOCK).write_bytes(b"")     # made, not locked yet
    assert work_folder.sweep() == [] and starting.is_dir()
    old = time.time() - work_folder.YOUNG_SECONDS - 5
    os.utime(starting, (old, old))
    assert work_folder.sweep() == [starting]


def test_a_lock_is_let_go_before_its_file_is_closed(tmp_path, monkeypatch):
    """Windows wants the region unlocked before the handle closes, or the folder may not
    go: both the sweep and a normal exit unlock first."""
    work_folder = _root(tmp_path, monkeypatch)
    order: list[str] = []
    real_unlock = work_folder._unlock

    def unlock(handle):
        order.append("unlock")
        real_unlock(handle)
        closing = handle.close

        def close():
            order.append("close")
            closing()
        handle.close = close
    monkeypatch.setattr(work_folder, "_unlock", unlock)
    dead = _dead(work_folder, "1-dead")
    assert work_folder.sweep() == [dead]
    assert order[:2] == ["unlock", "close"]
    order.clear()
    monkeypatch.setattr(work_folder, "_mine", {"path": None, "handle": None})
    path = work_folder.folder()
    work_folder.remove_mine()
    assert order == ["unlock", "close"] and not path.exists()


def _symlink(link: Path, target: Path) -> bool:
    """A link to `target`, aged two days where a link's own time can be set (not on
    Windows); whether it was aged."""
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        __import__("pytest").skip("no symbolic links here")
    if os.utime not in os.supports_follow_symlinks:
        return False
    old = time.time() - 2 * 86400
    os.utime(link, (old, old), follow_symlinks=False)
    return True


def test_a_link_in_the_work_folder_is_left_and_not_followed(tmp_path, monkeypatch):
    work_folder = _root(tmp_path, monkeypatch)
    work_folder.root().mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("x")
    old = time.time() - 2 * 86400
    os.utime(outside, (old, old))
    _symlink(work_folder.root() / "999-link", outside)
    assert work_folder.sweep() == []
    assert (work_folder.root() / "999-link").is_symlink() and (outside / "keep.txt").exists()


def test_a_dead_folder_s_link_goes_but_not_what_it_points_to(tmp_path, monkeypatch):
    work_folder = _root(tmp_path, monkeypatch)
    dead = _dead(work_folder, "998-dead")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("x")
    _symlink(dead / "link", outside)
    old = time.time() - 3600
    os.utime(dead, (old, old))
    assert work_folder.sweep() == [dead]
    assert not dead.exists() and (outside / "keep.txt").exists()


def test_an_old_link_named_like_an_earlier_temp_file_goes_as_the_link(tmp_path,
                                                                       monkeypatch):
    import tempfile
    work_folder = _root(tmp_path, monkeypatch)
    systmp = tmp_path / "systmp"
    systmp.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(systmp))
    target = tmp_path / "target"
    target.mkdir()
    (target / "keep.txt").write_text("x")
    link = systmp / "afterglow-space-link"
    if not _symlink(link, target):
        # its own time cannot be set here: every loose file counts as old instead
        monkeypatch.setattr(work_folder, "LEGACY_SECONDS", -1)
    assert work_folder.sweep() == [link]
    assert not link.is_symlink() and (target / "keep.txt").exists()


@_chmod
def test_a_lock_file_that_cannot_be_opened_keeps_its_folder(tmp_path, monkeypatch):
    work_folder = _root(tmp_path, monkeypatch)
    locked = _dead(work_folder, "997-unreadable")
    os.chmod(locked / work_folder.LOCK, 0)
    old = time.time() - 3600
    os.utime(locked, (old, old))
    try:
        assert work_folder.sweep() == [] and locked.is_dir()
    finally:
        os.chmod(locked / work_folder.LOCK, 0o600)


def _fallback_child(tmp_path, code: str):
    """An Afterglow whose cache cannot hold its folder, so it uses the temp folder."""
    cache = tmp_path / "cache"
    cache.write_text("not a folder")               # the cache root is a file
    systmp = tmp_path / "systmp"
    systmp.mkdir(exist_ok=True)
    env = dict(os.environ, XDG_CACHE_HOME=str(cache), TMPDIR=str(systmp),
               TEMP=str(systmp), TMP=str(systmp), PYTHONPATH=SRC)
    script = ("import sys, time\n"
              "from afterglow import work_folder\n"
              "print(work_folder.folder(), flush=True)\n" + code)
    process = subprocess.Popen([sys.executable, "-c", script], env=env, cwd=tmp_path,
                               stdout=subprocess.PIPE, text=True)
    return process, Path(process.stdout.readline().strip()), systmp


def test_a_killed_process_s_fallback_folder_goes_at_the_next_start(tmp_path,
                                                                   monkeypatch):
    import tempfile
    process, path, systmp = _fallback_child(tmp_path, "time.sleep(60)\n")
    try:
        assert path.parent == systmp and path.name.startswith("afterglow-work-")
        work_folder = _root(tmp_path, monkeypatch)
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(systmp))
        old = time.time() - work_folder.YOUNG_SECONDS - 5
        os.utime(path, (old, old))
        assert work_folder.sweep() == [] and path.is_dir()     # running: locked
    finally:
        process.kill()
        process.wait(30)
    os.utime(path, (old, old))
    assert work_folder.sweep() == [path] and not path.exists()


def test_a_new_fallback_folder_is_kept_and_a_link_left(tmp_path, monkeypatch):
    import tempfile
    work_folder = _root(tmp_path, monkeypatch)
    systmp = tmp_path / "systmp"
    systmp.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(systmp))
    young = systmp / "afterglow-work-1-young"
    young.mkdir()
    (young / work_folder.LOCK).write_bytes(b"")
    target = tmp_path / "target"
    target.mkdir()
    old = time.time() - 2 * 86400
    os.utime(target, (old, old))
    link = systmp / "afterglow-work-2-link"
    _symlink(link, target)
    assert work_folder.sweep() == []
    assert young.is_dir() and link.is_symlink() and target.is_dir()
