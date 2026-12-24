"""Themes: a remote's look, kept in `Documents/Afterglow/Themes/<remote>/<name>/`.

A theme is a folder laid out like the remote's scaffold - its pictures, fonts and colours
- so making one is copying a folder and changing files. Which remotes take themes is the
remote's profile's to say (`interface.settings` lists "theme"); nothing here names one.

Each such remote's folder is given an `Example`: the shipped scaffold, copied in so there
is something to copy and change. It is a starting point, not a choice: it draws exactly
what the default does, so it is never offered, and it is put back if it goes missing - or
replaced when the scaffold has changed since, so a copy made from it has every picture the
default draws. Changes made to `Example` itself are therefore not kept. A
project names its theme by folder name, so a project moved to another computer finds the
theme of that name there.

A scaffold's manifest may narrow the example to the files a theme can change
(`theme_files`, files and folders in the scaffold), where the rest of the scaffold is the
platform a build takes from the scaffold whatever the theme; a scaffold derived from
another names the one its example comes from (`theme_from`, a scaffold beside it); and one
that has only the files that differ names the one with the others (`rest_from`).

What a theme may hold is each backend's to say; how it is refused is said here, so that
every remote says it alike (`refuse`, `unused`).
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from .i18n import tr, trn
from . import paths

EXAMPLE = "Example"
# A folder is a theme when it has the scaffold's asset manifest.
MANIFEST = "assets.json"
# In an example: which scaffold it was copied from, as its fingerprint.
STAMP = ".afterglow-example"
MOST_SAID = 8                    # problems of a theme named one by one


def themed_remotes() -> list:
    """Every remote whose profile offers a theme."""
    from . import remotes

    return [profile for profile in remotes.load_all()
            if "theme" in profile.settings_fields]


def folder(remote_id: str) -> Path:
    """Where a remote's themes are kept."""
    return paths.user_folder("themes") / remote_id


def names(remote_id: str) -> list[str]:
    """The themes a project for this remote may choose, by name - not the example."""
    root = folder(remote_id)
    if not root.is_dir():
        return []
    return sorted(item.name for item in root.iterdir()
                  if item.is_dir() and item.name != EXAMPLE and (item / MANIFEST).is_file())


def path(remote_id: str, name: str) -> Path | None:
    """The folder of a theme by name, or None when there is no such theme."""
    if not name or name == EXAMPLE or Path(name).name != name:
        return None
    candidate = folder(remote_id) / name
    return candidate if (candidate / MANIFEST).is_file() else None


def scaffold_folders(scaffold: Path) -> list[Path]:
    """Where a scaffold's files are: its own folder, then the one its manifest takes the
    rest from, if any."""
    try:
        rest = json.loads((scaffold / MANIFEST).read_text("utf-8")).get("rest_from")
    except (OSError, ValueError, AttributeError):
        rest = None
    return [scaffold, *([scaffold.parent / Path(rest).name] if rest else [])]


def held(folders: list[Path], name: str) -> Path:
    """The file ``name`` in the first of ``folders`` that has it, else its place there."""
    return next((folder / name for folder in folders if (folder / name).is_file()),
                folders[0] / name)


def fingerprint(scaffold: Path, files=None) -> str:
    """Every file of a scaffold - or those of `files` it has - by path and contents."""
    digest = hashlib.sha256()
    folders = scaffold_folders(scaffold)
    items = ([(item.relative_to(scaffold).as_posix(), item)
              for item in sorted(scaffold.rglob("*"))] if files is None
             else [(name, held(folders, name)) for name in sorted(files)])
    for name, item in items:
        if item.is_file() and "__pycache__" not in item.parts and item.name != STAMP:
            digest.update(name.encode() + b"\0")
            digest.update(hashlib.sha256(item.read_bytes()).digest())
    return digest.hexdigest()


def example_source(scaffold: Path) -> tuple[Path, list | None]:
    """The folder a remote's example is copied from and the files copied (None: all of
    it), as the scaffold's manifest says (`theme_from`, `theme_files`)."""
    for _ in range(4):                       # a chain of derivations, never a loop
        try:
            manifest = json.loads((scaffold / MANIFEST).read_text("utf-8"))
        except (OSError, ValueError):
            return scaffold, None
        source = manifest.get("theme_from")
        if not source:
            files = manifest.get("theme_files")
            return scaffold, (None if files is None
                              else sorted({MANIFEST, *_listed(scaffold, files)}))
        scaffold = scaffold.parent / Path(source).name
    return scaffold, None


def _listed(scaffold: Path, names) -> list[str]:
    """The files `theme_files` names: each file, and every file in each folder but those
    after a `!`. Of names that differ only in their capitals, one file where Windows and
    macOS keep it, the last."""
    found: dict[str, str] = {}
    folders = scaffold_folders(scaffold)
    for name in names:
        if name.startswith("!"):
            found.pop(name[1:].casefold(), None)
        elif any((folder / name).is_dir() for folder in folders):
            found.update((name.casefold(), name) for name in sorted({
                path.relative_to(folder).as_posix() for folder in folders
                for path in (folder / name).rglob("*") if path.is_file()}))
        else:
            found[name.casefold()] = name
    return list(found.values())


def seed_examples() -> list[str]:
    """Copy each themed remote's scaffold in as its `Example` where it is missing, and
    again where the scaffold has changed since it was copied. An Example its owner has
    edited is kept, renamed `Example (yours, <date>)`, never deleted: people start from
    it, and editing it in place used to lose the work at the next update."""
    import datetime
    from .build_service import find_scaffold

    notes = []
    for profile in themed_remotes():
        scaffold = find_scaffold(profile.id)
        if scaffold is None:
            continue
        target = folder(profile.id) / EXAMPLE
        source, files = example_source(Path(scaffold))
        wanted = fingerprint(source, files)
        stamp = target / STAMP
        present = (target / MANIFEST).is_file()
        try:
            if present and stamp.is_file() and stamp.read_text("utf-8").strip() == wanted:
                continue
            kept = None
            if target.exists():
                edited = not stamp.is_file() or \
                    fingerprint(target, files) != stamp.read_text("utf-8").strip()
                if edited:
                    day = datetime.date.today().isoformat()
                    kept = target.with_name(f"{EXAMPLE} (yours, {day})")
                    n = 2
                    while kept.exists():
                        kept, n = target.with_name(f"{EXAMPLE} (yours, {day}) {n}"), n + 1
                    target.rename(kept)
                else:
                    shutil.rmtree(target)
            if files is None:
                shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                folders = scaffold_folders(source)
                for name in files:
                    (target / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(held(folders, name), target / name)
            stamp.write_text(wanted + "\n", "utf-8")
        except OSError as exc:
            notes.append(tr("could not copy the example theme to {folder}: {reason}",
                            folder=target, reason=exc))
            continue
        note = tr("updated the example theme in {folder}", folder=target) if present else \
            tr("copied the example theme in {folder}", folder=target)
        if kept:
            note += "; " + tr("your changes to it are kept in {folder}", folder=kept)
        notes.append(note)
    return notes


def build_folder(settings: dict, remote_id: str, context) -> Path | None:
    """The theme a project's settings name (`theme_folder`) for a build: a theme's name in
    the owner's Themes folder, or a folder of its own, taken from the project's folder
    when relative; None when the project names none, and the build draws the scaffold.
    Not `theme`, which the Harmony 900 already uses for a preference of its own."""
    theme = settings.get("theme_folder")
    if not theme:
        return None
    directory = context.find_theme(remote_id, theme) or Path(theme)
    if not directory.is_absolute():
        directory = Path(context.root) / directory
    if not (directory / MANIFEST).is_file():
        from .problems import Problem, say
        raise Problem(say("build.theme_gone", theme=theme))
    return directory


def manifest_of(folder: Path) -> dict:
    """What a theme's `assets.json` says; ValueError, naming the theme, when it is not one."""
    try:
        found = json.loads((folder / MANIFEST).read_text("utf-8"))
    except (OSError, ValueError) as exc:
        refuse(folder, [tr("{file} cannot be read: {reason}", file=MANIFEST, reason=exc)])
    if not isinstance(found, dict):
        refuse(folder, [tr("{file} is a list or a word where it should be {braces}",
                           file=MANIFEST, braces="{...}")])
    return found


def refuse(folder: Path, problems: list[str]) -> None:
    """Stop a build whose theme it cannot draw, every problem said by its file's name.
    Nothing happens where there is none."""
    if not problems:
        return
    said = problems[:MOST_SAID]
    if len(problems) > MOST_SAID:
        said.append(trn("and {n} more", len(problems) - MOST_SAID))
    from .problems import Problem, say
    raise Problem(say("build.theme_unusable", theme=folder.name,
                      problems="; ".join(said)))


def picture_problem(path: Path, folder: Path, size, *, solid: bool = False) -> list[str]:
    """What keeps a theme's PNG from standing in for a picture of ``size``, if anything:
    another size, a file that is no picture, or, for one that is ``solid`` because
    nothing is behind it, pixels less than half covered."""
    import struct
    import zlib

    from . import imaging

    name, (width, height) = path.relative_to(folder).as_posix(), size
    try:
        data = path.read_bytes()
        found = struct.unpack(">II", data[16:24]) if data[:8] == imaging.SIGNATURE else None
        if found not in (None, (width, height)):
            return [tr("{file} is {size} pixels, and has to be {wanted}", file=name,
                       size=f"{found[0]}x{found[1]}", wanted=f"{width}x{height}")]
        rows = imaging.decode(data)["rows"]
    except (OSError, ValueError, IndexError, struct.error, zlib.error) as exc:
        return [tr("{file} cannot be read as a PNG picture: {reason}", file=name, reason=exc)]
    if solid and any(pixel[3] < 128 for row in rows for pixel in row):
        return [tr("{file} has transparent pixels, and there is nothing behind it to show",
                   file=name)]
    return []


def files(folder: Path) -> dict[str, Path]:
    """A theme's files by their path in it, in small letters: a theme made on a computer
    that takes `Background.png` for `background.png` works on one that does not."""
    return {path.relative_to(folder).as_posix().casefold(): path
            for path in sorted(folder.rglob("*")) if path.is_file()}


def replaced(folder: Path, name: str, stands: Path) -> Path | None:
    """A theme's own file for ``name``, None where it has none or has the scaffold's
    (``stands``) as it was, as a theme copied from the example does."""
    path = files(folder).get(name.casefold())
    return path if path and path.read_bytes() != stands.read_bytes() else None


def unused(folder: Path, used) -> list[str]:
    """The files of a theme that no part of the remote is drawn with, the texts that go
    with it aside: a picture under a mistyped name would otherwise just not show."""
    known = {str(name).casefold() for name in used} | {MANIFEST, STAMP}
    return sorted(path.relative_to(folder).as_posix() for name, path in files(folder).items()
                  if name not in known and not name.endswith((".md", ".txt"))
                  and not name.rpartition("/")[2].startswith((".", "thumbs.db")))
