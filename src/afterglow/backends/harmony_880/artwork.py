"""The pictures and fonts an 880's screens are drawn with, from a scaffold's
`assets.json`: PNG files anyone can edit, stored as the display keeps them - five or six
bits a colour, and a pixel drawn or not.

Remotes with the same pictures and platform share them: a scaffold whose manifest says
``shares`` uses another's files, and one that says ``rest_from`` has only those that differ
and takes the rest from another's folder. A theme (themes.py) is laid over it: `look` gives
the scaffold's manifest with whatever the theme has of its own in its place.

Format reference: docs/harmony_880/image.md, docs/harmony_one/drawing.md
"""
from __future__ import annotations

import functools
import json
import struct
import zlib
from pathlib import Path

from ...i18n import tr
from ... import backend_notes, bdf, imaging, paths, themes
from . import bitmap
from .linking import Node

MANIFEST = "assets.json"
SCHEMA = "afterglow-scaffold-assets/1"
MODES = {"raw": bitmap.RAW, "runs": bitmap.RUNS}
SOLID = 128                      # a pixel at least this covered is drawn
TALLEST = 15                     # the highest of the scaffold's fonts


def source(directory) -> Path:
    """The scaffold whose files ``directory`` uses: itself, or the one it shares."""
    directory = Path(directory)
    shared = _read(directory).get("shares")
    return directory.parent / shared if shared else directory


def _read(directory: Path) -> dict:
    path = directory / MANIFEST
    try:
        manifest = json.loads(path.read_text("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc
    if manifest.get("schema") != SCHEMA:
        raise ValueError(f"{path} declares schema {manifest.get('schema')!r}, not {SCHEMA!r}")
    return manifest


def manifest(directory) -> dict:
    """The pictures and fonts a scaffold draws with, each file by its path from the
    scaffold's folder, `../harmony-880/...` for one another scaffold has (``rest_from``)."""
    folder = source(directory)
    found = _read(folder)
    rest, typefaces = found.get("rest_from"), found["typeface"]
    for entry, key in (*((entry, "file") for entry in found["pictures"].values()),
                       *((typefaces, kind) for kind in typefaces)) if rest else ():
        if not (folder / entry[key]).is_file():
            entry[key] = f"../{rest}/{entry[key]}"
    return found


def look(directory, theme=None) -> tuple[Path, dict, list[str]]:
    """What a build draws with: the scaffold's folder, its manifest with the theme's own
    files and colours in place of the scaffold's, and what the theme has that nothing is
    drawn with. ValueError, naming each file, when a build could not be drawn with it.

    A theme changes pictures, typefaces, and the colour, shadow and weight of texts. Sizes
    and places stay the remote's: the keys beside the screen are where they are."""
    folder, found = source(directory), manifest(directory)
    if theme is None:
        return folder, found, []
    names = _read(folder)                    # as a theme's own files are called
    theme, own = Path(theme), themes.manifest_of(Path(theme))
    if own.get("schema", SCHEMA) != SCHEMA:
        themes.refuse(theme, [backend_notes.for_another_kind(MANIFEST, own.get("schema"))])
    themes.refuse(theme, [backend_notes.has_to_be(MANIFEST, repr(kind), "{...}") for kind in found
                          if isinstance(found[kind], dict)
                          and not isinstance(own.get(kind, {}), dict)])
    wrong: list[str] = []
    files = themes.files(theme)
    used = set()

    def themed(kind: str, role: str, name: str) -> str | None:
        """The theme's file for ``role``: one it names itself, or the scaffold's name."""
        entry = own.get(kind, {}).get(role)
        named = (entry.get("file") if isinstance(entry, dict) else entry) or name
        used.update((str(named), name))
        path = files.get(str(named).casefold())
        if path is None and named != name:
            wrong.append(tr("{file} is not there, and {manifest} names it for {picture}",
                            file=named, manifest=MANIFEST, picture=repr(role)))
        return str(path) if path else None

    for role, entry in found["pictures"].items():
        path = themed("pictures", role, names["pictures"][role]["file"])
        if path:
            entry["file"] = path
            wrong += themes.picture_problem(Path(path), theme, entry["size"],
                                            solid=entry["mode"] == "raw")
    plain = dict(found["typeface"])
    for kind, name in plain.items():
        path = themed("typeface", kind, names["typeface"][kind])
        if path and Path(path).read_bytes() != (folder / name).read_bytes():
            found["typeface"][kind] = path
            wrong += _typeface_problem(Path(path), theme)
    # a letter the theme's typeface lacks is drawn in the remote's
    found["typeface_behind"] = plain
    for role, entry in found["fonts"].items():
        entry["look"].update(_text_look(own, role, wrong))
    _colours(found["layout"], own.get("layout"), "layout", wrong)
    themes.refuse(theme, wrong)
    notes = backend_notes.not_drawn_with(themes.unused(theme, used))
    notes += [said(role) for kind, said in (
                  ("pictures", lambda role: tr(
                      "the theme's {file} names picture {name}, which this remote does not have",
                      file=MANIFEST, name=repr(role))),
                  ("fonts", lambda role: tr(
                      "the theme's {file} names font {name}, which this remote does not have",
                      file=MANIFEST, name=repr(role))))
              for role in own.get(kind, {}) if role not in found[kind]]
    return folder, found, notes


def own_file(directory, theme: Path, role: str) -> Path | None:
    """The theme's own file for one picture, as `look` takes it."""
    folder = source(directory)
    name = _read(folder)["pictures"][role]["file"]          # as a theme's own is called
    entry = themes.manifest_of(theme).get("pictures", {}).get(role)
    named = (entry.get("file") if isinstance(entry, dict) else entry) or name
    return themes.replaced(theme, str(named),
                           folder / manifest(directory)["pictures"][role]["file"])


def _typeface_problem(path: Path, theme: Path) -> list[str]:
    try:
        face = bdf.Bitmap.read(path)
        for char in "AMgj0":
            face.glyph(char)
        tall = max((glyph["height"] for glyph in map(face.glyph, "AMgj0") if glyph), default=0)
    except (OSError, EOFError, ValueError, IndexError, zlib.error) as exc:
        return [tr("{file} cannot be read as a BDF font: {problem}",
                   file=path.relative_to(theme).as_posix(), problem=exc)]
    return [tr("{file} is {height} pixels tall, and the tallest text here is {tallest}",
               file=path.relative_to(theme).as_posix(), height=tall,
               tallest=TALLEST)] if tall > TALLEST else []


def _is_colour(value) -> bool:
    return isinstance(value, list) and len(value) == 3 and all(
        type(part) is int and 0 <= part <= 255 for part in value)


def _text_look(own: dict, role: str, wrong: list[str]) -> dict:
    """The colour, shadow, weight and space a theme gives a text, those that hold."""
    entry = own.get("fonts", {}).get(role)
    look = entry.get("look") if isinstance(entry, dict) else None
    out = {}
    is_colour = backend_notes.a_colour()
    for key, holds, said in (
            ("colour", _is_colour, is_colour),
            ("bold", lambda v: type(v) is bool, backend_notes.true_or_false()),
            ("shadow", lambda v: v is None or _is_colour(v), backend_notes.or_none(is_colour)),
            ("space", lambda v: type(v) is int and 1 <= v <= 16, backend_notes.pixels(1, 16))):
        if isinstance(look, dict) and key in look:
            if holds(look[key]):
                out[key] = look[key]
            else:
                wrong.append(backend_notes.text_has_to_be(MANIFEST, key, role, said))
    return out


def _colours(ours: dict, theirs, where: str, wrong: list[str]) -> None:
    """Take the theme's colours into the scaffold's layout, and nothing else of its."""
    for key, value in ours.items():
        own = theirs.get(key) if isinstance(theirs, dict) else None
        if own is None:
            continue
        if key == "colour" or key.endswith("_colour"):
            if _is_colour(own):
                ours[key] = own
            else:
                wrong.append(backend_notes.has_to_be(MANIFEST, f"{where}.{key}",
                                                     backend_notes.a_colour()))
        elif isinstance(value, dict):
            _colours(value, own, f"{where}.{key}", wrong)


def stored(rows: list[list], mode: int | None = None) -> bytes:
    """RGBA rows as the image keeps a picture."""
    return bitmap.encode([[None if pixel[3] < SOLID else pixel[:3] for pixel in row]
                          for row in rows], mode=mode)


@functools.lru_cache(maxsize=512)
def _file(path: str, _changed: int, mode: int | None) -> tuple[int, int, bytes]:
    try:
        image = imaging.decode(Path(path).read_bytes())
        return image["width"], image["height"], stored(image["rows"], mode)
    except ValueError as exc:
        raise ValueError(f"the picture {path} cannot be used: {exc}") from exc


def find(name, assets=None) -> Path | None:
    """An owner's picture: a path, one the project carries (its ``assets``), or a name in
    their logos folder."""
    carried = [Path(asset["source"]) for asset in assets or []
               if isinstance(asset, dict) and asset.get("source")
               and str(asset.get("name")) == str(name)]
    return next((path for path in (Path(str(name)), *carried, paths.logos_dir() / str(name))
                 if name and path.is_file()), None)


def fitted(rows: list[list], size: tuple[int, int], *, fill: bool = False) -> list[list]:
    """``rows`` scaled into ``size``, their proportions kept; with ``fill`` on black over
    the whole of it, as a picture behind a screen has to be."""
    width, height = size
    factor = min(width / len(rows[0]), height / len(rows))
    wide, high = (max(1, round(len(rows[0]) * factor)), max(1, round(len(rows) * factor)))
    if (wide, high) != (len(rows[0]), len(rows)):
        rows = imaging.scale(rows, wide, high)
    if not fill:
        return rows
    left, top = (width - wide) // 2, (height - high) // 2
    out = [[(0, 0, 0, 255)] * width for _ in range(height)]
    for y, row in enumerate(rows):
        for x, (red, green, blue, alpha) in enumerate(row):
            out[top + y][left + x] = (red * alpha // 255, green * alpha // 255,
                                      blue * alpha // 255, 255)
    return out


def picture_node(body: bytes) -> Node:
    mode, width, height = struct.unpack_from("<BHH", body)
    return Node("picture", {"mode": mode, "width": width, "height": height,
                            "pixels": body[bitmap.HEADER_SIZE:]})


class Pictures:
    """The scaffold's pictures as blocks, each made when it is first drawn; two that are
    the same are one."""

    def __init__(self, directory, entries: dict):
        self.directory, self.entries = Path(directory), entries
        self._nodes: dict[bytes, Node] = {}

    def __contains__(self, role: str) -> bool:
        return role in self.entries

    def size(self, role: str) -> tuple[int, int]:
        return tuple(self.entries[role]["size"])

    def __getitem__(self, role: str) -> Node:
        return self.node(self.body(role))

    def body(self, role: str) -> bytes:
        """A picture as the image stores it."""
        entry = self.entries[role]
        path = self.directory / entry["file"]
        if not path.is_file():
            raise FileNotFoundError(f"picture {role!r} names {path}, which does not exist")
        width, height, body = _file(str(path), path.stat().st_mtime_ns, MODES[entry["mode"]])
        if (width, height) != self.size(role):
            raise ValueError(f"picture {role!r} at {path} is {width}x{height}, but the "
                             "manifest says {}x{}".format(*self.size(role)))
        return body

    def owned(self, path: Path, size: tuple[int, int], *, fill: bool = False) -> Node:
        """The block of an owner's picture, brought to ``size``."""
        try:
            rows = imaging.decode(path.read_bytes())["rows"]
        except ValueError as exc:
            raise ValueError(f"the picture {path} cannot be used: {exc}") from exc
        return self.node(stored(fitted(rows, size, fill=fill),
                                bitmap.RAW if fill else None))

    def node(self, body: bytes) -> Node:
        """The block of a picture stored as ``body``."""
        if body not in self._nodes:
            self._nodes[body] = picture_node(body)
        return self._nodes[body]
