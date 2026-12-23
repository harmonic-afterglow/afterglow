"""The pictures and fonts an 880's screens are drawn with, from a scaffold's
`assets.json`: PNG files anyone can edit, stored as the display keeps them - five or six
bits a colour, and a pixel drawn or not.

Remotes with the same pictures and platform share them: a scaffold whose manifest says
``shares`` uses another's files, and a manifest may name another folder's files by path.

Format reference: docs/harmony_880/image.md, docs/harmony_one/drawing.md
"""
from __future__ import annotations

import functools
import json
import struct
from pathlib import Path

from ... import imaging, paths
from . import bitmap
from .linking import Node

MANIFEST = "assets.json"
SCHEMA = "afterglow-scaffold-assets/1"
MODES = {"raw": bitmap.RAW, "runs": bitmap.RUNS}
SOLID = 128                      # a pixel at least this covered is drawn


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
    """The pictures and fonts a scaffold draws with."""
    return _read(source(directory))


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
