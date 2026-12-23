"""Earlier versions of a project, kept on every save.

Most people keep one project and save over it, so a deleted activity or a bad edit
saved once was gone for good. Before a save overwrites the file, the version on disk
is copied to `Documents/Afterglow/Backups/<project>/`, newest last; the last KEEP are
kept. A backup that cannot be made never stops the save it protects.

The project on screen is kept there too just before a write to the remote, saved or not
(`keep_before_write`): a crash when a write finished took a project that had never been
saved with it. The last KEEP_BEFORE_WRITE of those are kept beside the saved versions,
neither pushing the other out. When it holds changes that are in no saved file, `Unsaved`
notes that beside the settings until they are saved or given up; a note whose Afterglow
is gone is what the next start offers (`left_behind`).
"""
from __future__ import annotations

from datetime import datetime
import contextlib
import copy
import errno
import json
import logging
import os
from pathlib import Path
import shutil
import time
import uuid

from . import paths, work_folder

KEEP = 20
KEEP_BEFORE_WRITE = 5
BEFORE_WRITE = "-before-write"
NEVER_SAVED = "Never saved"
LOG = logging.getLogger("afterglow")


def name_of(project_path) -> str:
    """A project saved as `<folder>/project.json` (an opened shareable project) is
    named by its folder, as the window title names it."""
    path = Path(project_path)
    return path.parent.name if path.name == "project.json" else path.stem


def write_whole(path, text: str) -> None:
    """Write `text` to `path`, whole or not at all: beside it first, then moved over it,
    so a crash or a full disk part-way leaves what was there, not half of the new one."""
    target = Path(path)
    temporary = target.with_name(target.name + ".saving")
    try:
        with open(temporary, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            try:
                os.fsync(handle.fileno())     # on the disk before the move: a power cut
            except OSError as exc:            # after it must not leave an empty file
                if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
                    raise                     # those two: this disk has no such call
        os.replace(temporary, target)
    except BaseException:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


def folder_for(project_path) -> Path:
    """`<project> (<where it is>)`: the name, and a short mark of the folder it is saved
    in, so `a/living.json` and `b/living.json` keep their own histories rather than
    pruning each other's. Backups made before that are left in `<project>/`. Projects
    with no file yet (None) share one folder."""
    import hashlib
    if not project_path:
        return paths.user_folder("backups") / NEVER_SAVED
    path = Path(project_path)
    where = hashlib.sha256(str(path.resolve().parent).encode("utf-8")).hexdigest()[:6]
    return paths.user_folder("backups") / f"{name_of(path)} ({where})"


def history(project_path) -> list[Path]:
    """This project's backups, oldest first: its saved versions, and what was on screen
    before a write."""
    folder = folder_for(project_path)
    return sorted(folder.glob("*.json")) if folder.is_dir() else []


def _split(project_path) -> tuple[list[Path], list[Path]]:
    """`history` as (saved versions, copies made before a write)."""
    saved, before_write = [], []
    for path in history(project_path):
        (before_write if path.stem.endswith(BEFORE_WRITE) else saved).append(path)
    return saved, before_write


def _new_name(folder: Path, name: str, ending: str = "") -> Path:
    # The clock alone does not make a name unique: on Windows it moves in steps of
    # about 15 ms, and two saves inside one step named the same backup. A count after
    # the stamp keeps them apart and in order - counting on from the highest, since
    # pruning frees the low numbers and reusing one would sort a new backup first.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    counts = [p.stem.removesuffix(BEFORE_WRITE).rsplit("-", 1)[1]
              for p in folder.glob(f"{name}-{stamp}-*.json")]
    taken = [int(count) for count in counts if count.isdigit()]
    return folder / f"{name}-{stamp}-{max(taken, default=-1) + 1:02d}{ending}.json"


def _prune(project_path) -> None:
    """Remove what is past the last few, but never a copy an Afterglow - this one,
    another window, one that crashed - still has noted as unsaved work."""
    saved, before_write = _split(project_path)
    noted = {Path(note["copy"]) for note in map(_read_note, _notes()) if note}
    for old in saved[:-KEEP] + [p for p in before_write[:-KEEP_BEFORE_WRITE]
                                if p not in noted]:
        old.unlink(missing_ok=True)
    for part in folder_for(project_path).glob("*.json.saving"):  # cut off by a crash
        if time.time() - part.stat().st_mtime > STRAY_SECONDS:
            part.unlink(missing_ok=True)


def back_up(project_path) -> Path | None:
    """Copy the project file as it is now, before it is overwritten. None when there is
    nothing to keep: no file yet, or the same as the newest backup."""
    source = Path(project_path)
    try:
        if not source.is_file() or not source.stat().st_size:
            return None
        current = source.read_bytes()
        earlier = _split(source)[0]
        if earlier and earlier[-1].read_bytes() == current:
            return None
        folder = folder_for(source)
        folder.mkdir(parents=True, exist_ok=True)
        target = _new_name(folder, name_of(source))
        shutil.copyfile(source, target)
        _prune(source)
        return target
    except OSError as exc:
        LOG.warning("could not back up %s before saving: %s", source, exc)
        return None


# the project on screen, before a write
def _as_kept(project: dict, project_path) -> dict:
    """`project` as a file of its own holds it: marked with this version, as a save marks
    it, and with the pictures it names from its own folder named whole, since the copy is
    in another one."""
    from . import recording_repair
    kept = copy.deepcopy(project)
    recording_repair.stamp(kept)
    if project_path:
        base = Path(project_path).parent
        for asset in kept.get("assets") or []:
            source = isinstance(asset, dict) and asset.get("source")
            if source and not Path(source).is_absolute() and (base / source).is_file():
                asset["source"] = str((base / source).resolve())
    return kept


def _saved_as_is(kept: dict, project_path) -> bool:
    """Whether the project's own file holds what `kept`, a copy of it, does."""
    try:
        saved = json.loads(Path(project_path).read_text(encoding="utf-8"))
        return _as_kept(saved, project_path) == kept
    except (OSError, ValueError, AttributeError, TypeError):
        return False                       # none, not readable or not a project: keep it


def keep_before_write(project: dict, project_path, name: str) -> Path | None:
    """Put the project on screen on disk, whole, before the remote is written; the copy,
    or None when its own file already holds just that. Raises when it cannot be kept.
    `name`: what a project with no file yet is called."""
    text = json.dumps(_as_kept(project, project_path), indent=2)
    if project_path and _saved_as_is(json.loads(text), project_path):
        return None
    folder = folder_for(project_path)
    earlier = _split(project_path)[1]
    if earlier:
        with contextlib.suppress(OSError, ValueError):
            if earlier[-1].read_text(encoding="utf-8") == text:
                return earlier[-1]         # flashed again as it was
    folder.mkdir(parents=True, exist_ok=True)
    target = _new_name(folder, name_of(project_path) if project_path else name,
                       BEFORE_WRITE)
    write_whole(target, text)
    try:
        _prune(project_path)
    except OSError as exc:
        LOG.info("could not clear old copies in %s: %s", folder, exc)
    return target


# what the next start offers
STRAY_SECONDS = 60


def _notes_folder() -> Path:
    return paths.data_dir() / "unsaved"


def _notes() -> list[Path]:
    folder = _notes_folder()
    return sorted(folder.glob("*.json")) if folder.is_dir() else []


def _read_note(path: Path) -> dict | None:
    try:
        note = json.loads(path.read_text(encoding="utf-8"))
        return note if isinstance(note, dict) and isinstance(note.get("copy"), str) else None
    except (OSError, ValueError):
        return None


class Unsaved:
    """One window's note that a copy holds changes no saved file has. A lock beside the
    note is held for as long as the note is this window's, so another Afterglow can tell
    a running one's from one left by a crash."""

    def __init__(self):
        self._note = self._lock = None

    def note(self, kept: Path, project_path) -> None:
        """Note `kept`, in place of what was noted before. Never raises: without a note
        the copy is still there, only not offered."""
        try:
            folder = _notes_folder()
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{os.getpid()}-{uuid.uuid4().hex[:8]}.json"
            lock = work_folder.hold(path.with_suffix(".lock"))
            if lock is None:
                LOG.warning("no lock in %s: an unsaved project is not offered after a "
                            "crash", folder)
                return
            try:
                write_whole(path, json.dumps({"copy": str(kept), "project": (
                    str(project_path) if project_path else None)}))
            except BaseException:
                _forget(path, lock)
                raise
            self.drop()                        # the one before, now that this one is there
            self._note, self._lock = path, lock
        except OSError as exc:
            LOG.warning("an unsaved project is not offered after a crash: %s", exc)

    def drop(self) -> None:
        """Saved, given up or closed: nothing to offer. The copy itself stays."""
        note, lock = self._note, self._lock
        self._note = self._lock = None
        if note is not None:
            _forget(note, lock)


class LeftBehind:
    """A copy whose Afterglow ended without closing. Held until `drop` or `release`, so
    two that start together do not both offer it."""

    def __init__(self, note: Path, lock, copy_path: Path, project_path: str | None):
        self._note, self._lock = note, lock
        self.copy = copy_path
        self.project_path = project_path

    @property
    def kept_at(self) -> datetime:
        return datetime.fromtimestamp(self.copy.stat().st_mtime)

    def drop(self) -> None:
        """Answered: not offered again."""
        _forget(self._note, self._lock)

    def release(self) -> None:
        """Not asked about yet: the next start offers it."""
        work_folder.let_go(self._lock)


def _forget(note: Path, lock) -> None:
    try:
        note.unlink(missing_ok=True)
    except OSError as exc:
        LOG.warning("could not remove %s: %s", note, exc)
    work_folder.let_go(lock)
    with contextlib.suppress(OSError):
        note.with_suffix(".lock").unlink()


def _worth_offering(note: dict | None) -> bool:
    if note is None:
        return False
    try:
        kept = json.loads(Path(note["copy"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False                       # gone, or not whole
    return not (note.get("project") and _saved_as_is(kept, note["project"]))


def left_behind() -> list[LeftBehind]:
    """The copies noted by an Afterglow that is no longer running, newest first, without
    those their own file has caught up with. Never raises."""
    found = []
    try:
        for path in _notes():
            lock = work_folder.hold(path.with_suffix(".lock"))
            if lock is None:
                continue                   # its Afterglow is running
            note = _read_note(path)        # read under the lock: it may just have gone
            if _worth_offering(note):
                found.append(LeftBehind(path, lock, Path(note["copy"]), note.get("project")))
            else:
                _forget(path, lock)
        for path in _notes_folder().glob("*.lock"):    # a crash before the note was made
            if not path.with_suffix(".json").exists() \
                    and time.time() - path.stat().st_mtime > STRAY_SECONDS:
                lock = work_folder.hold(path)
                if lock is not None:
                    _forget(path.with_suffix(".json"), lock)
    except OSError as exc:
        LOG.warning("looking for an unsaved project: %s", exc)
    return sorted(found, key=lambda left: left.kept_at, reverse=True)
