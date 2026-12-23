"""An 880's text: its fonts drawn from the scaffold's typeface, the codes its characters
get, and labels fitted to the room beside a key.

The screen draws text as glyph codes. A code is one character in every font of the image,
so codes are handed out as characters are first used, and a font has a glyph only for
those it draws. One byte holds a code, and zero ends a text.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from ... import bdf
from . import bitmap
from .linking import Node

MOST_CODES = 0xFF
FURTHER = 0x180                  # letters from here may be drawn as a plainer one is
# those plainer ones, letters before digits
PLAIN = "".join(filter(str.isalnum, map(chr, (
    *range(0x41, 0x7B), *range(0x30, 0x3A), *range(0xC0, FURTHER)))))
FIRST_CODES = "0l"               # an O is drawn like the one, a capital I may be like the other
# For each font height, the row a capital stands on, from the top, as Logitech's fonts of
# that height have it.
BASELINES = {8: 6, 11: 9, 13: 10, 14: 11, 15: 12}
SMALL, LARGE = 11, 15
CUT = ".."
# How wide Logitech's typeface for the names beside the keys draws each character, seven
# where nothing is said: it, and not the scaffold's narrower one, settles which name takes
# two lines, so that "Tune" stays over "Down".
_WIDTHS = {char: width for width, chars in {
    3: " !',.:Iil", 4: "()-j", 5: "*/frt", 6: "+0123456789<>EFac", 8: "CGKOQRZ",
    9: "AVXY", 10: "M", 11: "mw", 12: "W"}.items() for char in chars}
_HYPHENS = re.compile(r"(?<=-)(?=[^-])")
_SPACES = re.compile(r" ")
# where a command's name may be broken over two lines: before a capital or a number, or,
# where it has no such place, after its initials
_JOINTS = (re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Za-z])(?=[0-9])"),
           re.compile(r"(?<=[A-Z])(?=[A-Z][a-z])"))


def logitech_width(text: str) -> int:
    """How wide Logitech's builder would have drawn a name beside a key."""
    plain = (char for char in unicodedata.normalize("NFD", text)
             if not unicodedata.combining(char))
    return sum(_WIDTHS.get(char, 7) for char in plain)


def face(path: str) -> bdf.Bitmap:
    """A typeface, read again when its file has changed: a theme's is edited while the
    app runs."""
    return _face(path, Path(path).stat().st_mtime_ns)


@lru_cache(maxsize=16)
def _face(path: str, _changed: int) -> bdf.Bitmap:
    return bdf.Bitmap.read(Path(path))


class Fonts:
    """The image's fonts, by role, in the manifest's order."""

    def __init__(self, directory, manifest: dict):
        self.entries = manifest["fonts"]
        self.roles = {role: number for number, role in enumerate(self.entries)}
        # the first codes are always the same, so that a reader can tell a letter the
        # typeface draws like another from it (labels.py)
        self.codes: dict[str, int] = {char: code for code, char in enumerate(FIRST_CODES, 1)}
        self._glyphs: dict[str, dict[str, dict]] = {role: {} for role in self.entries}
        self._plain: dict[tuple, str] = {}       # each plain letter by its font and pixels
        self._used: dict[str, set[str]] = {role: set() for role in self.entries}
        self._faces = {kind: face(str(Path(directory) / name))
                       for kind, name in manifest["typeface"].items()}
        # behind a theme's typeface, the remote's own (artwork.look)
        self._behind = {kind: face(str(Path(directory) / name))
                        for kind, name in manifest.get("typeface_behind", {}).items()}

    def _typefaces(self, role: str) -> list[bdf.Bitmap]:
        height, bold = self.entries[role]["height"], self.entries[role]["look"]["bold"]
        kind = "small" if height <= SMALL else "large" if height >= LARGE \
            else "bold" if bold else "regular"
        return [faces[name] for faces in (self._faces, self._behind) if faces
                for name in (kind, "regular")]

    def glyph(self, role: str, char: str) -> dict:
        """``char`` in a role's font: its width, and its rows of colours. A role may have a
        space of its own width, as wide as Logitech's."""
        glyphs = self._glyphs[role]
        if char not in glyphs:
            entry = self.entries[role]
            found = next((made for made in (source.glyph(char)
                                            for source in self._typefaces(role)) if made), None)
            if found is None:
                raise ValueError(f"the remote's typeface has no character {char!r}")
            if char == " " and "space" in entry["look"]:
                found = {**found, "advance": entry["look"]["space"]}
            glyphs[char] = drawn(found, entry["height"], entry["look"]["colour"],
                                 entry["look"]["shadow"])
        return glyphs[char]

    def check(self, text: str, role: str) -> None:
        """Refuse a text the typeface cannot draw, naming the text and what it lacks."""
        lacks = []
        for char in dict.fromkeys(text):
            try:
                self.glyph(role, char)
            except ValueError:
                lacks.append(char)
        if lacks:
            raise ValueError(f"{text!r}: the remote's typeface has no "
                             f"{', '.join(map(repr, lacks))}")

    def width(self, text: str, role: str) -> int:
        self.check(text, role)
        return sum(self.glyph(role, char)["width"] for char in text)

    def write(self, text: str, role: str) -> str:
        """A text's glyph codes, as an instruction holds them."""
        out = bytearray()
        for char in text:
            self.glyph(role, char)
            if char not in self.codes:
                # a Cyrillic A is drawn as the Latin one is, which gets the code before
                # it even if nothing says it: so a reader can tell them apart (labels.py)
                plain = self._drawn_as(char) if ord(char) >= FURTHER else None
                if plain and plain not in self.codes:
                    self.codes[plain] = len(self.codes) + 1
                self.codes[char] = len(self.codes) + 1
            self._used[role].add(char)
            out.append(min(self.codes[char], MOST_CODES))
        return out.hex()

    def _drawn_as(self, char: str) -> str | None:
        """The plainer letter ``char`` is drawn as in some font, None for none."""
        if not self._plain:
            for role in self.roles:
                for plain in PLAIN:
                    try:
                        self._plain.setdefault((role, _pixels(self.glyph(role, plain))), plain)
                    except ValueError:
                        continue                 # not in the typeface
        return next((found for role in self.roles if (found := self._plain.get(
            (role, _pixels(self.glyph(role, char)))))), None)

    def nodes(self) -> list[Node]:
        """Every font with the glyphs its texts use, once every text is written."""
        by_code = {code: char for char, code in self.codes.items()}
        out = []
        for role, entry in self.entries.items():
            targets = []
            for code in range(1, min(len(by_code), MOST_CODES) + 1):
                char = by_code[code]
                if char not in self._used[role]:
                    targets.append(None)
                    continue
                made = self.glyph(role, char)
                body = bitmap.encode_glyph(made["rows"])
                targets.append(Node("glyph", {"width": body[0], "runs": body[1:]}))
            out.append(Node("font", {"height": entry["height"], "first": 1,
                                     "targets": targets}))
        return out

    # --- fitting

    def cut(self, text: str, role: str, room: int) -> str:
        """``text``, shortened with ".." until it fits."""
        if self.width(text, role) <= room:
            return text
        while len(text) > 1 and self.width(text.rstrip() + CUT, role) > room:
            text = text[:-1]
        return text.rstrip() + CUT

    def label(self, text: str, role: str, room: int, *, words: bool = False,
              right: bool = False) -> list[str]:
        """A label in one line, or two that fit ``room``: broken between its words, or a
        command's name where its words meet, as Logitech's pages write PowerToggle. What
        is wider than the room in Logitech's typeface is broken too, where theirs is. An
        import joins such a name again, so a space that belongs to the text is kept at the
        end of the line where it does not show. With ``words`` only spaces break."""
        text = " ".join(text.split())
        fits = self.width(text, role) <= room
        if fits and logitech_width(text) < room:
            return [text]
        spaced = " " in text
        places = (_SPACES,) if spaced else () if words else _JOINTS
        breaks = next(filter(None, ([(text[:at.start()], text[at.end():])
                                     for at in place.finditer(text)] for place in places)), None)
        if not breaks:
            return [text if fits else self.cut(text, role, room)]
        # as much on the first line as it holds
        first, second = next(
            (pair for pair in reversed(breaks) if self.width(pair[0], role) <= room
             and logitech_width(pair[0]) < room), breaks[0])
        marked = spaced and not words and " " not in first + second
        lines = [self.cut(first, role, room), self.cut(
            second, role, room - self.width(" ", role) * (marked and right))]
        if marked:
            lines = [lines[0], " " + lines[1]] if right else [lines[0] + " ", lines[1]]
        return lines

    def wrapped(self, text: str, role: str, room: int) -> list[str]:
        """``text`` in as many lines as it takes, its own line breaks kept. A word may
        also be broken after a hyphen it has."""
        out = []
        for line in text.split("\n"):
            self.check(line, role)
            current = ""
            for word, glue in ((part, "" if at else " ") for whole in line.split(" ")
                               for at, part in enumerate(_HYPHENS.split(whole))):
                longer = f"{current}{glue}{word}" if current else word
                if current and self.width(longer, role) > room:
                    out.append(self.cut(current, role, room))
                    current = word
                else:
                    current = longer
            out.append(self.cut(current, role, room))
        return out


def _pixels(glyph: dict) -> tuple:
    return tuple(map(tuple, glyph["rows"]))


def drawn(glyph: dict, height: int, colour, shadow) -> dict:
    """A typeface's glyph as a font ``height`` pixels tall has it: on the font's baseline,
    exactly its advance wide, each pixel's shadow down and to the right of it. What stands
    taller than the font gives up the rows it repeats."""
    baseline = BASELINES[height]
    rows = _squeezed(list(glyph["rows"]), glyph["y"] + glyph["height"] - baseline)
    top = baseline - (glyph["y"] + len(rows))
    width = max(1, glyph["advance"])
    cells = [(top + y, glyph["x"] + x) for y, row in enumerate(rows)
             for x, on in enumerate(row) if on]
    out = [[None] * width for _ in range(height)]
    for ink, down in ((shadow, 1), (colour, 0)):
        if ink is None:
            continue
        ink = bitmap.from_rgb565(bitmap.to_rgb565(tuple(ink)))
        for y, x in cells:
            if 0 <= y + down < height and 0 <= x + down < width:
                out[y + down][x + down] = ink
    return {"width": width, "rows": out}


def _squeezed(rows: list, over: int) -> list:
    """``rows`` with ``over`` fewer: a row that repeats the one above it goes first, from
    the middle of the letter, then a blank one."""
    while over > 0 and len(rows) > 1:
        twins = [index for index in range(1, len(rows)) if rows[index] == rows[index - 1]]
        blanks = [index for index, row in enumerate(rows) if not any(row)]
        gone = twins or blanks
        if not gone:
            break
        del rows[gone[len(gone) // 2]]
        over -= 1
    return rows
