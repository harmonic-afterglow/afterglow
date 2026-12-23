"""Read what an 880's screens say.

Text is stored as glyph codes, and a household's characters are numbered as they are
first used, so code 40 is a T in one configuration and a Z in the next. The numbering is
the whole image's, though: a code is one character in every font. The shapes are
Logitech's own faces (glyph_shapes.py) or, in a build of ours, the scaffold's or a
theme's, and do not change, so a code is read by its glyph's shape in whichever font has one known.

Some faces draw an O and a 0 alike, and another font settles which code is which. Every
face draws a capital I as a small l; the order the codes were numbered in tells the two
apart. Where nothing does, the letters beside it do. A code nothing reads is a
question mark, counted, its text kept in ``unread``, never guessed.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache

from ... import paths
from . import artwork, bitmap, font_index, glyph_shapes, gspm, theming, typeset, ui_index

# A character no shape reads, plain so that a name holding one can still be typed over.
UNKNOWN = "?"
LOOK_ALIKES = ("Il", "0O")
OWN_CHARACTERS = theming.CHARACTERS


def fingerprint(glyph: dict) -> str:
    """A glyph's shape, as the table names it: its pixels, not their colours."""
    return glyph["shape"][:16]


@lru_cache(maxsize=1)
def logitech_shapes() -> dict[str, str]:
    """Each shape of Logitech's: its character, or characters where a face draws two
    alike."""
    return {shape: characters for characters, shapes in glyph_shapes.SHAPES.items()
            for shape in shapes.split()}


@lru_cache(maxsize=1)
def own_shapes() -> dict[str, list[str]]:
    """Each shape the scaffold's fonts draw, with every character it is."""
    own = defaultdict(list)
    folder = paths.scaffolds() / "harmony-880"
    fonts = typeset.Fonts(folder, artwork.manifest(folder))
    for role in fonts.roles:
        for char in OWN_CHARACTERS:
            try:
                body = bitmap.encode_glyph(fonts.glyph(role, char)["rows"])
            except ValueError:
                continue             # not in the typeface
            own[ui_index._glyph_shape(body, 0)["shape"][:16]].append(char)
    return dict(own)


@lru_cache(maxsize=1)
def known_shapes() -> dict[str, str]:
    """Logitech's shapes and those the scaffold's fonts draw."""
    return _with(logitech_shapes(), own_shapes())


def _with(known: dict[str, str], own: dict[str, list[str]],
          ours: bool = False) -> dict[str, str]:
    """``known`` and a typeface's own shapes, which in a build of ``ours`` are all there
    is to go by. Only there may a letter be of another alphabet than Latin, drawn as a
    plain one or not: a build's codes tell the two apart."""
    out = dict(known)
    for shape, characters in own.items():
        # letters a face draws alike are the plain one, which a text more likely has
        latin = [char for char in characters if not _further(char)]
        plain = [char for char in latin if char.isascii()] or latin[:1]
        if ours:
            out[shape] = "".join(sorted({*plain, *filter(_further, characters)}))
        elif plain:
            out[shape] = "".join(sorted({*out.get(shape, ""), *plain}))
    return out


def _drawn_with(drawn: list[str]) -> tuple[dict[str, str], bool]:
    """The table that reads an image's letters, and whether it is a build of ours: they
    are the scaffold's, or its in another weight, or an installed theme's."""
    def most(shapes) -> bool:
        return 2 * sum(shape in shapes for shape in drawn) > len(drawn)
    if most(own_shapes()):
        return _with(logitech_shapes(), own_shapes(), ours=True), True
    if drawn and not most(logitech_shapes()):
        own_faces = [theme for theme in theming.installed() if theme.own_typeface()]
        for theme in (None, *own_faces):
            shapes = theming.shapes(theme)
            if most(shapes):
                return _with(known_shapes(), shapes, ours=True), True
    return known_shapes(), False


class Text:
    """An image's text reader: each font's codes as the characters they may be."""

    def __init__(self, payload: bytes, table=None):
        drawn = [fingerprint(glyph) for font in font_index.fonts(payload)
                 for glyph in font["glyphs"].values()]
        found, self.ours = _drawn_with(drawn)
        table = found if table is None else table
        self.fonts: list[dict[int, str]] = []
        self.widths: list[dict[int, int]] = []
        for font in font_index.fonts(payload):
            read = {}
            self.widths.append({code: glyph["width"] for code, glyph in font["glyphs"].items()})
            for code, glyph in font["glyphs"].items():
                rows, _size = ui_index.glyph_mask(payload, glyph["pointer"] - gspm.BASE)
                read[code] = ("".join(sorted(table.get(fingerprint(glyph), "")))
                              if any(map(any, rows)) else " ")
            self.fonts.append(read)
        self.drawn = len(drawn)
        self.codes = _settled(self.fonts)
        if self.ours:
            self._tell_apart()
        self.unknown = 0
        self.unread: set[str] = set()

    def _tell_apart(self) -> None:
        """A build's codes begin with the look-alikes' own (typeset.FIRST_CODES): any
        other code that may be one of them is what looks like it. A letter of another
        alphabet comes after the plain one it is drawn as, which has a code even where
        no font has its glyph (typeset.Fonts.write)."""
        for code, plain in enumerate(typeset.FIRST_CODES, 1):
            pair = next(pair for pair in LOOK_ALIKES if plain in pair)
            for other, characters in self.codes.items():
                if other == code:
                    self.codes[other] = plain
                elif set(characters) & set(pair) and len(characters) > 1:
                    self.codes[other] = pair.replace(plain, "") + "".join(
                        filter(_further, characters))
        plains: set[str] = set()
        further: dict[int, list[str]] = {}
        for code in sorted(self.codes):
            characters = self.codes[code]
            plain = "".join(char for char in characters if not _further(char))
            unsaid = code - 1 > len(typeset.FIRST_CODES) and code - 1 not in self.codes
            others = list(filter(_further, characters))
            if others and (not plain or unsaid or plain in plains):
                further[code] = others
            elif others:
                self.codes[code] = plain
            plains.add(plain)
        # a Greek A and a Cyrillic one are alike too: the letters only one of them has tell
        alphabets = Counter(next(iter(only)) for others in further.values()
                            if len(only := set(map(_alphabet, others))) == 1)
        for code, others in further.items():
            self.codes[code] = max(others, key=lambda char: (
                alphabets[_alphabet(char)], _alphabet(char) == CYRILLIC))

    @classmethod
    def empty(cls) -> Text:
        """The text of an image whose fonts cannot be read: every code unknown."""
        text = cls.__new__(cls)
        text.fonts, text.codes, text.unknown, text.unread = [], {}, 0, set()
        text.widths = []
        text.ours, text.drawn = False, 0
        return text

    def width(self, codes: bytes, attribute: int | None) -> int:
        """How wide a text is drawn; 0 where its font is not known."""
        known = self.widths[attribute] if attribute is not None \
            and attribute < len(self.widths) else {}
        return sum(known.get(code, 0) for code in codes)

    def _read(self, code: int, attribute: int | None) -> str:
        found = self.codes.get(code, "")
        if len(found) != 1 and attribute is not None and attribute < len(self.fonts):
            return self.fonts[attribute].get(code, "") or found
        return found

    def decode(self, glyphs: bytes, attribute: int | None = None) -> str:
        """A line of glyph codes as text, drawn in font ``attribute``."""
        read = [self._read(code, attribute) for code in glyphs]
        out = ""
        for index, characters in enumerate(read):
            if len(characters) == 1:
                out += characters
            elif not characters:
                self.unknown += 1
                out += UNKNOWN
            else:
                out += _by_neighbours(characters, out,
                                      read[index + 1] if index + 1 < len(read) else "")
        if not all(read):
            self.unread.add(out)
        return out


CYRILLIC = 0x400 >> 8


def _further(char: str) -> bool:
    return ord(char) >= typeset.FURTHER


def _alphabet(char: str) -> int:
    return ord(char) >> 8             # Greek, Cyrillic, or more of the Latin


def _settled(fonts: list[dict[int, str]]) -> dict[int, str]:
    """What each code is, from every font that draws it: the one character they agree
    on, else the look-alikes it is one of."""
    seen: dict[int, set[str]] = defaultdict(set)
    for font in fonts:
        for code, characters in font.items():
            if characters.strip() or characters == " ":
                seen[code].add(characters)
    out = {}
    for code, readings in seen.items():
        single = {characters for characters in readings if len(characters) == 1}
        # a font has a blank where another has the letter: the letter is the code's
        single = single - {" "} or single
        out[code] = single.pop() if len(single) == 1 else "".join(sorted(min(
            readings - single, key=len, default="".join(single))))
    owners: dict[str, list[int]] = defaultdict(list)
    for code, characters in out.items():
        owners[characters].append(code)
    for pair in LOOK_ALIKES:
        left = [character for character in pair if not owners[character]]
        if len(owners[pair]) == 1 and len(left) == 1:
            out[owners[pair][0]] = left[0]
    # no face tells I from l. Codes are numbered as the image's texts first use them, and
    # the firmware's own screens come first and say "level" before they say "IR"
    alike = sorted(owners["Il"])
    if len(alike) == 2:
        out[alike[0]], out[alike[1]] = "l", "I"
    return out


def _by_neighbours(characters: str, before: str, following: str) -> str:
    """Which of look-alike ``characters`` a glyph is, from the text read before it and
    what the next glyph may be."""
    last = before[-1:]
    after = following if len(following) == 1 else ""
    digits = [character for character in characters if character.isdigit()]
    letters = [character for character in characters if character.isalpha()]
    beside = last.isalpha() or following.isalpha()
    if digits and (last.isdigit() or not beside or not following and last.islower()):
        return digits[0]
    upper = [character for character in letters if character.isupper()]
    lower = [character for character in letters if character.islower()]
    words = before.split()
    title_case = last == " " and bool(words) and words[-1][:1].isupper()
    capitals = len(before) >= 2 and before[-2:].isupper()
    if beside and upper and (not before or after.isupper() or title_case or capitals):
        return upper[0]
    return (lower or letters or list(characters))[0]


def screen_text(payload: bytes, program: int, text: Text, depth: int = 6) -> list[dict]:
    """What a page's program draws as text, in drawing order: ``{x, y, width, attribute,
    text}``,
    the program it jumps to followed. A switch is left out: what it draws depends on
    what the remote is doing."""
    out: list[dict] = []
    attribute = None
    for _level in range(depth):
        items = ui_index.drawing_program(payload, program)["instructions"]
        for item in items:
            if item["opcode"] == "attribute":
                attribute = item["value"]
            elif item["opcode"] in ("text", "inline_text"):
                codes = bytes.fromhex(item["glyphs"])
                out.append({"x": item["x"], "y": item["y"], "attribute": attribute,
                            "width": text.width(codes, attribute),
                            "text": text.decode(codes, attribute)})
        if not items or items[-1]["opcode"] != "jump":
            break
        program = items[-1]["target"]
    return out
