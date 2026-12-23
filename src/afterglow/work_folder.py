"""One folder for what this process builds only to measure and split it, removed with it.

The space bar's measure, the build it keeps for "What takes the space", and the window's
own breakdowns used to be loose in the system temp folder (afterglow-space-*,
afterglow-measured-*, afterglow-detail-*), removed only when the process ended normally:
a crash, a kill or a SIGTERM left them there, a few MB each.

Now each running Afterglow has one folder, `<cache>/work/<pid>-<random>/`, holding a
lock file it keeps locked for as long as it runs. The operating system lets go of that
lock when the process ends however it ends, so at start-up `sweep` removes every folder
whose lock it can take (its process is gone) and keeps every folder whose lock is held
(another Afterglow is running and using it), and any folder made or written to in the
last minute, whose lock may not be taken yet. A normal exit removes its own folder.

Nothing here may stop Afterglow starting: the sweep logs what it could not look at or
remove and carries on, and if the cache cannot hold the folder a private one in the
system temp folder is used instead.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

from .applog import LOG

LOCK = "in-use.lock"
# a folder made (or written to) this recently is live whatever its lock says: between
# making the folder and locking its file there is a moment when the file exists unlocked,
# and a second Afterglow sweeping then must not take it for a dead one
YOUNG_SECONDS = 60
# what older versions left loose in the system temp folder; no owner can be told, so
# removed only once older than any measure lasts
LEGACY = ("afterglow-measured-", "afterglow-space-", "afterglow-detail-")
LEGACY_SECONDS = 24 * 3600
# the folder used when the cache cannot hold one, loose in the system temp folder; swept
# like the work root's folders (lock and age), not like the loose files above
FALLBACK = "afterglow-work-"

_mine: dict = {"path": None, "handle": None}
_guard = threading.Lock()


def root() -> Path:
    from . import paths
    return paths.cache_dir() / "work"


def _lock(handle) -> bool:
    """Take the lock on an open file without waiting; False if another process has it."""
    try:
        if sys.platform == "win32":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(handle) -> None:
    """Let go of the lock, before the file is closed: Windows wants the region unlocked
    before the handle closes, or the file may still be held while the folder goes."""
    try:
        if sys.platform == "win32":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


def hold(path):
    """Open the lock file at `path` (made if it is not there) and take its lock for as
    long as the handle stays open; None if another process has it. The system lets go of
    it when the process ends however it ends. Raises if the file cannot be opened."""
    handle = open(path, "a+b")
    if sys.platform == "win32":
        handle.write(b"\0")
        handle.flush()
    if _lock(handle):
        return handle
    handle.close()
    return None


def let_go(handle) -> None:
    """Unlock and close what `hold` gave, so that the file can be removed."""
    _unlock(handle)
    handle.close()


def folder() -> Path:
    """This process's folder, made (and locked) the first time it is asked for."""
    with _guard:
        if _mine["path"] is not None and _mine["path"].is_dir():
            return _mine["path"]
        try:
            base = root()
            base.mkdir(parents=True, exist_ok=True)
            path = Path(tempfile.mkdtemp(prefix=f"{os.getpid()}-", dir=base))
        except OSError as exc:
            # the cache cannot hold it: a private folder of this process's own (mkdtemp
            # makes it readable by this user alone), still removed at a normal exit
            LOG.warning("work folder: %s unusable (%s); using the system temp folder",
                        root(), exc)
            path = Path(tempfile.mkdtemp(prefix=f"{FALLBACK}{os.getpid()}-"))
        handle = None
        try:
            handle = hold(path / LOCK)
        except OSError as exc:
            LOG.warning("work folder: no lock in %s (%s)", path, exc)
        _mine.update(path=path, handle=handle)
        return path


def mkdtemp(prefix: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=prefix, dir=folder()))


def mkstemp(prefix: str, suffix: str = "") -> Path:
    handle, name = tempfile.mkstemp(prefix=prefix, suffix=suffix, dir=folder())
    os.close(handle)
    return Path(name)


def _in_use(path: Path) -> bool:
    if time.time() - path.stat().st_mtime < YOUNG_SECONDS:
        return True                        # just made: its lock may not be taken yet
    lock = path / LOCK
    if not lock.is_file():
        return False
    try:
        with open(lock, "r+b") as handle:
            if not _lock(handle):
                return True
            _unlock(handle)                # taken here: its process is gone; let go
            return False                   # before closing, so the removal can delete it
    except OSError:
        return True                        # cannot even open it: leave it alone


def sweep() -> list[Path]:
    """Remove the folders of processes that are no longer running (and old loose ones
    from earlier versions); the folders removed. Never raises."""
    removed: list[Path] = []
    try:
        _sweep_work(removed)
    except Exception as exc:          # noqa: BLE001 - must never stop the start
        LOG.warning("work folder: sweep stopped: %s", exc)
    try:
        _sweep_legacy(removed)
    except Exception as exc:          # noqa: BLE001 - likewise
        LOG.warning("work folder: old temp files not swept: %s", exc)
    return removed


def _sweep_work(removed: list[Path]) -> None:
    base = root()
    try:
        if not base.is_dir():
            return
        entries = list(base.iterdir())
    except OSError as exc:
        LOG.warning("work folder: cannot read %s: %s", base, exc)
        return
    for path in entries:
        try:
            # a link is not a folder this app made: left alone, and never followed
            if path.is_symlink() or not path.is_dir() or path == _mine["path"] \
                    or _in_use(path):
                continue
            shutil.rmtree(path, ignore_errors=True)
            if path.exists():
                LOG.info("work folder: could not remove all of %s", path)
            else:
                removed.append(path)
        except OSError as exc:
            LOG.info("work folder: skipped %s: %s", path, exc)


def _sweep_legacy(removed: list[Path]) -> None:
    now = time.time()
    for path in Path(tempfile.gettempdir()).glob("afterglow-*"):
        try:
            if path.name.startswith(FALLBACK):
                # a fallback folder of a process killed while it used one: the same
                # rules as the work root's (a link left alone, live while locked or young)
                if path.is_symlink() or not path.is_dir() or path == _mine["path"] \
                        or _in_use(path):
                    continue
                shutil.rmtree(path, ignore_errors=True)
                if path.exists():
                    LOG.info("work folder: could not remove all of %s", path)
                else:
                    removed.append(path)
                continue
            if not path.name.startswith(LEGACY):
                continue
            # lstat: a link named like ours is judged (and removed) as the link itself
            if now - path.lstat().st_mtime <= LEGACY_SECONDS:
                continue
            # another user's are not ours to remove (and /tmp's sticky bit refuses it)
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
            removed.append(path)
        except OSError as exc:
            LOG.info("work folder: skipped %s: %s", path, exc)


def remove_mine() -> None:
    """At a normal exit: this process's folder goes."""
    with _guard:
        path, handle = _mine["path"], _mine["handle"]
        _mine.update(path=None, handle=None)
    if handle is not None:
        _unlock(handle)                    # unlocked, closed, then removed: Windows
        handle.close()                     # will not delete a locked or open file
    if path is not None:
        shutil.rmtree(path, ignore_errors=True)


import atexit  # noqa: E402

atexit.register(remove_mine)
