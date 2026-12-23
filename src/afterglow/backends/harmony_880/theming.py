"""The themes on this computer, as a configuration read back is held against them.

An import knows a build of ours by the scaffold's letters, icons and pictures. One built
with a theme has the theme's: its letters are read by its typeface, its icons stand for
the types they stand for in the scaffold, its background and slides are the theme's and not
the owner's own pictures, and the project it is read into names the theme again. A theme
that is not on this computer is not known: then its background comes back as the
owner's picture, and names in a typeface of its own as question marks.

Format reference: docs/harmony_880/image.md, "Themes"
"""
from __future__ import annotations

import functools
import hashlib
import struct
from dataclasses import dataclass
from pathlib import Path

from ... import paths, themes
from . import artwork, bitmap, container, font_index, glyph_shapes, gspm, typeset, ui_index

BACKEND = "harmony-880"
# what a typeface is asked to draw, to know its shapes: ASCII, Latin-1, the letters and
# quotes of the languages the remote's texts may come in, Greek, Cyrillic and Vietnamese
# too, and whatever else Logitech's texts are known to hold, such as arrows
CHARACTERS = "".join(dict.fromkeys((*map(chr, (
    *range(0x21, 0x7F), *range(0xA1, 0xAD), *range(0xAE, 0x180),
    0x2013, 0x2018, 0x2019, 0x201C, 0x201D, 0x201E, 0x20AC,
    0x1A0, 0x1A1, 0x1AF, 0x1B0, *range(0x218, 0x21C), *range(0x386, 0x3CF),
    *range(0x400, 0x460), 0x490, 0x491, *range(0x1EA0, 0x1EFA))),
    *"".join(glyph_shapes.SHAPES))))
SHADOW = [0, 0, 0]               # any: a letter's shape is known without its colours


@dataclass(frozen=True)
class Installed:
    """A theme of a remote of this backend, laid over its scaffold."""
    remote: str
    name: str
    source: Path
    manifest: dict

    def pictures(self) -> artwork.Pictures:
        return artwork.Pictures(self.source, self.manifest["pictures"])

    def own_typeface(self) -> bool:
        return self.manifest["typeface"] != self.manifest["typeface_behind"]


def digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()[:16]


def installed(remote: str | None = None) -> list[Installed]:
    """The themes that can be drawn with, of one remote or of all this backend builds."""
    out = []
    for profile in themes.themed_remotes():
        if profile.backend != BACKEND or remote not in (None, profile.id):
            continue
        for name in themes.names(profile.id):
            found = _laid_over(profile.id, name, _changed(themes.folder(profile.id) / name))
            if found is not None:
                out.append(found)
    return out


def _changed(folder: Path) -> tuple:
    try:
        return tuple((name, path.stat().st_mtime_ns, path.stat().st_size)
                     for name, path in themes.files(folder).items())
    except OSError:
        return ()


@functools.lru_cache(maxsize=32)
def _laid_over(remote: str, name: str, _files: tuple) -> Installed | None:
    from ...build_service import find_scaffold
    folder, scaffold = themes.path(remote, name), find_scaffold(remote)
    if folder is None or scaffold is None:
        return None
    try:
        source, manifest, _unused = artwork.look(scaffold, folder)
    except (OSError, ValueError):            # a build with it says what is wrong
        return None
    return Installed(remote, name, source, manifest)


def shapes(theme: Installed | None) -> dict[str, list[str]]:
    """Each letter shape a theme's typeface draws, or with None the scaffold's in any
    weight, with a shadow or without, and every character it is."""
    source, manifest = (theme.source, theme.manifest) if theme else _scaffold()
    return _shapes(str(source), tuple(manifest["typeface"].items()),
                   tuple(manifest.get("typeface_behind", {}).items()))


def _scaffold() -> tuple[Path, dict]:
    folder = paths.scaffolds() / BACKEND
    return folder, artwork.manifest(folder)


@functools.lru_cache(maxsize=8)
def _shapes(source: str, faces: tuple, behind: tuple) -> dict:
    out: dict[str, list[str]] = {}
    looks = {f"{height} {bold} {bool(shadow)}": {
        "height": height, "look": {"colour": [255, 255, 255], "shadow": shadow, "bold": bold}}
        for height in typeset.BASELINES for bold in (False, True) for shadow in (None, SHADOW)
        # the small and the large typeface have one weight
        if typeset.SMALL < height < typeset.LARGE or not bold}
    fonts = typeset.Fonts(source, {"fonts": looks, "typeface": dict(faces),
                                   "typeface_behind": dict(behind)})
    for role in fonts.roles:
        for char in CHARACTERS:
            try:
                body = bitmap.encode_glyph(fonts.glyph(role, char)["rows"])
            except ValueError:
                continue                     # not in the typeface
            shape = ui_index._glyph_shape(body, 0)["shape"][:16]
            if char not in out.setdefault(shape, []):
                out[shape].append(char)
    return out


def icons(mark: str) -> list[str]:
    """What the icon with this sum is in the themes: `devices/Television`."""
    return [role.removeprefix("icons/") for theme in installed()
            for role, own in _marks(theme).items()
            if own == mark and role.startswith("icons/")]


def backdrops(size: tuple[int, int]) -> set[str]:
    """The sums of the themes' pictures of a whole screen."""
    return {mark for theme in installed() for role, mark in _marks(theme).items()
            if theme.pictures().size(role) == size}


def _marks(theme: Installed) -> dict[str, str]:
    """The sum of each picture the theme has of its own."""
    plain, own = artwork.manifest(theme.source)["pictures"], theme.manifest["pictures"]
    ours, theirs = artwork.Pictures(theme.source, plain), theme.pictures()
    return {role: digest(theirs.body(role)) for role in own
            if own[role]["file"] != plain[role]["file"]
            and theirs.body(role) != ours.body(role)}


def recognised(payload: bytes, layout: container.Layout, remote: str) -> str | None:
    """The theme of ``remote`` a build was made with, None for none that is here: its texts
    have the theme's colours, its status bar is the theme's, and something in it is the
    theme's alone."""
    themes_here = installed(remote)
    if not themes_here:
        return None
    drawn = {digest(body) for body in _pictures(payload, layout)}
    inks, letters = _letters(payload)
    best, most = None, 0
    for theme in themes_here:
        looks = theme.manifest["fonts"]
        plain = artwork.manifest(theme.source)["fonts"]
        if len(inks) != len(looks) or any(
                not found <= _ink(looks[role]) for role, found in zip(looks, inks)):
            continue
        marks = _marks(theme)
        if digest(theme.pictures().body("status-bar")) not in drawn:
            continue
        told = 0
        if theme.own_typeface():
            own = shapes(theme)
            if 2 * sum(shape in own for shape in letters) <= len(letters):
                continue
            told = 1
        told += sum(mark in drawn for mark in marks.values()) + sum(
            _ink(looks[role]) != _ink(plain[role]) and bool(found)
            for role, found in zip(looks, inks))
        if told > most:
            best, most = theme.name, told
    return best


def _pictures(payload: bytes, layout: container.Layout):
    for (start, kind), _block in layout.blocks.items():
        if kind == "picture":
            yield payload[start:start + bitmap.decode(payload, start)["size"]]


def _ink(entry: dict) -> set[int]:
    return {bitmap.to_rgb565(tuple(entry["look"][key])) for key in ("colour", "shadow")
            if entry["look"][key] is not None}


def _letters(payload: bytes) -> tuple[list[set[int]], list[str]]:
    """The colours each font's letters are drawn in, and every letter's shape."""
    out, letters = [], []
    for font in font_index.fonts(payload):
        inks: set[int] = set()
        for glyph in font["glyphs"].values():
            letters.append(glyph["shape"][:16])
            try:
                rows = bitmap.decode_glyph(payload, glyph["pointer"] - gspm.BASE)["rows"]
            except (ValueError, struct.error):
                continue
            inks |= {bitmap.to_rgb565(pixel) for row in rows for pixel in row
                     if pixel is not None}
        out.append(inks)
    return out, letters
