"""Reading the text a Harmony One image draws, whatever its glyph codes are.

An image's text is glyph codes, and which character a code stands for is the image's own
business: Logitech's builder numbered each configuration's repertoire its own way (four
layouts are established, glyph_codec.py, and others exist), and this backend numbers
each font slot from 1. What does not change is what a glyph looks like. So a code is
read by its shape: the fingerprint of its pixels against the shapes Logitech's
configurations are known to draw (platform/glyph-shapes.json, written by
tools/harmony_one_glyph_shapes.py) and the shapes this scaffold's own fonts draw.

Logitech's codes are image-wide, one character each, which settles what shape alone does
not: a code read the same in every font that can read it is read so in the rest, and a
shape some face draws for two characters - a capital I and a small l - is the one of them
no other code of the image already stands for. The image's established layout, when it
has one, comes last. A character still unknown is read as "?" - which builds - and
counted, its text kept in ``unread``, never guessed.

This backend's own fonts give every character its own code in each slot, so elimination
does not apply to them, and Galmuri draws a capital O and a zero alike. A shape still
drawing two characters is read by its neighbours: a zero among digits, a letter among
letters, a capital starting a word. Those reads are counted too (``inferred``).

A letter with an accent no known configuration draws - the living room's Finnish ä and ö - is the
image's own unaccented letter with a mark above it: a glyph whose pixels are exactly a
letter the image has read, with ink only above that letter's own, is that letter with the
mark its extra ink makes - two dots, a ring, or a stroke leaning one way or the other.

Format reference: docs/harmony_650_700/gspm.md, docs/harmony_one/README.md
"""

from __future__ import annotations

import json
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from . import drawing, font_index, glyph_codec, ui_index

SHAPES_FILE = "platform/glyph-shapes.json"
SHAPES_SCHEMA = "afterglow-arch14-glyph-shapes/1"
# A character no shape reads: a plain question mark, which every font draws and every
# remote builds, so a name with one can still be sent to the remote as it is and put
# right later. Which texts have one is kept (`Text.unread`), since a "?" may be real.
UNKNOWN = "?"
# What this backend's own fonts are asked to draw, to know their shapes: printable ASCII,
# Latin-1's signs (° § µ ² ³, with the euro what a German keyboard types), Latin-1's
# and Latin Extended-A's letters - a Polish 600's ł and ś - and the quotes and dashes
# Logitech's translations use. Not the signs these fonts draw as another character: the
# no-break space (a space), the soft hyphen (a hyphen) and the cedilla (a comma in the
# small faces), which would make that character ambiguous where it is read today.
LATIN1_SIGNS = "".join(chr(code) for code in range(0xA1, 0xC0) if code not in (0xAD, 0xB8))
OWN_CHARACTERS = ("".join(chr(code) for code in range(0x20, 0x7F)) + LATIN1_SIGNS
                  + "".join(chr(code) for code in range(0xC0, 0x180))
                  + "\u2013\u2014\u2018\u2019\u201c\u201d\u201e\u20ac")


@lru_cache(maxsize=1)
def _translated_characters() -> frozenset[str]:
    """Every character the translations here draw - French's narrow no-break space,
    Bulgarian's Cyrillic - so this scaffold's fonts are asked their shapes too, and a
    translated build reads back."""
    from ... import po
    from .catalogue import LOCALE_DIR

    out = set()
    for path in LOCALE_DIR.glob("*.po"):
        for forms in po.parse(path.read_text("utf-8")).messages.values():
            out.update(character for form in forms for character in form
                       if character.isprintable() or character == "\u202f")
    return frozenset(out)


def shape(body: bytes) -> str:
    """A glyph's fingerprint, as font_index records it: its pixels, not their colours."""
    return ui_index._glyph_shape(body, 0)["shape"]


@lru_cache(maxsize=4)
def logitech_shapes(directory: str | None = None) -> dict[str, str]:
    """The shapes Logitech's configurations are known to draw (platform/glyph-shapes.json)."""

    directory = Path(_default_scaffold() if directory is None else directory)
    path = directory / SHAPES_FILE
    if not path.is_file():
        return {}
    data = json.loads(path.read_text("utf-8"))
    if data.get("schema") != SHAPES_SCHEMA:
        raise ValueError(f"{path} declares {data.get('schema')!r}, not {SHAPES_SCHEMA!r}")
    return dict(data["shapes"])


@lru_cache(maxsize=4)
def known_shapes(directory: str | None = None) -> dict[str, str]:
    """Every shape whose character is known - the characters, when a face draws more
    than one alike: Logitech's, then this scaffold's fonts'."""
    from . import assets

    directory = Path(_default_scaffold() if directory is None else directory)
    out = dict(logitech_shapes(str(directory)))
    try:
        loaded = assets.load(directory, set(OWN_CHARACTERS) | _translated_characters())
    except (FileNotFoundError, ValueError):
        return out
    own = defaultdict(set)
    for font in loaded["fonts"].values():
        for item in font["glyphs"].values():
            if item.get("char"):
                own[shape(item["body"])].add(item["char"])
    for fingerprint, characters in own.items():
        # a face too small for accents draws Ś as it draws S: that shape is the S, for
        # the remote shows it so - and an S that could be Ś is not taken for a look-alike
        plain = {character for character in characters
                 if unicodedata.normalize("NFD", character)[0] not in characters
                 or unicodedata.normalize("NFD", character)[0] == character}
        characters = plain | set(out.get(fingerprint, ""))
        if " " in characters:
            # a blank as wide as a space is one: the narrow no-break space is read only
            # where a face draws it a blank of its own
            characters.discard("\u202f")
        out[fingerprint] = "".join(sorted(characters))
    return out


class Text:
    """The text of one image, read font by font. ``decode(glyphs, attribute)`` reads a
    stored glyph string drawn in the font of that attribute."""

    def __init__(self, payload: bytes, shapes: dict[str, str] | None = None):
        shapes = known_shapes() if shapes is None else shapes
        fonts = font_index.fonts(payload)
        # Whose image it is: Logitech's builder or this one, by whose shapes it draws.
        # They wrap a long label differently, so reading one back depends on it.
        logitech = logitech_shapes()
        drawn = [glyph["shape"] for font in fonts for glyph in font["glyphs"].values()]
        self.logitech = bool(drawn) and sum(item in logitech for item in drawn) * 2 > len(drawn)
        self.candidates = [{code: shapes[glyph["shape"]] for code, glyph in font["glyphs"].items()
                            if glyph["shape"] in shapes} for font in fonts]
        # Logitech numbers characters across the whole image, so a code read alone in one
        # font settles it in all; a build numbers each font's from 1, so it settles nothing.
        self.fonts, self.shared = read_fonts(self.candidates, image_wide=self.logitech)
        for font, read in zip(fonts, self.fonts):
            _read_accents(payload, font, read)
        layout = glyph_codec.inspect(payload) if self.logitech else {"error": "per font"}
        self.layout = {} if layout.get("error") else dict(layout["code_to_character"])
        # The layout is chosen by the repertoire's size alone, and households number
        # their own characters as they first use them: a 665 with 77 codes need not be
        # the donor's 77. Kept only where the codes its shapes read mostly agree with it -
        # otherwise its guess for a shape no table knows is a wrong letter (a triangle
        # read as "Q"), where "?" would be the honest answer.
        read = {code: character for font in self.fonts for code, character in font.items()
                if len(character) == 1}
        checked = [code for code in self.layout if code in read]
        if checked and sum(self.layout[code] != read[code] for code in checked) * 2 > len(
                checked):
            self.layout = {}
        self.unknown = 0
        self.unread: set[str] = set()
        self.inferred = 0

    @classmethod
    def empty(cls) -> Text:
        """The text of an image whose fonts cannot be read: every code unknown."""
        text = cls.__new__(cls)
        text.candidates, text.fonts, text.shared, text.layout = [], [], {}, {}
        text.logitech, text.unknown, text.inferred = False, 0, 0
        text.unread = set()
        return text

    def _read(self, code: int, attribute: int | None) -> str:
        """A character, or the characters it may be, or "" when nothing reads it."""
        if attribute is not None and 0 <= attribute < len(self.fonts):
            found = self.fonts[attribute].get(code)
            if found is not None:
                return found
        shaped = (self.candidates[attribute].get(code, "")
                  if attribute is not None and 0 <= attribute < len(self.candidates) else "")
        found = self.shared.get(code) or self.layout.get(code)
        # the layout's guess counts only as one of what the glyph's shape may be: a shape
        # that is an I or an l is never a g, whatever the guess (a 700's "problem")
        if found is not None and found != glyph_codec.WIDE_BLANK and (
                not shaped or found in shaped):
            return found
        return shaped

    def decode(self, glyphs: bytes, attribute: int | None) -> str:
        read = [self._read(code, attribute) for code in drawing.glyph_codes(bytes(glyphs))]
        # a Cyrillic a is a Latin a's shape: the word's own script says which
        read = [_in_script(characters, script)
                for characters, script in zip(read, _scripts(read))]
        out = []
        for index, characters in enumerate(read):
            if len(characters) == 1:
                out.append(characters)
            elif not characters:
                self.unknown += 1
                out.append(UNKNOWN)
            else:
                self.inferred += 1
                out.append(_by_neighbours(characters, "".join(out),
                                          read[index + 1] if index + 1 < len(read) else ""))
        text = "".join(out)
        if any(not characters for characters in read):
            self.unread.add(text)
        return text


def _script(character: str) -> str:
    """A letter's script, as Unicode names it: LATIN, CYRILLIC, GREEK."""
    return unicodedata.name(character, "").split(" ", 1)[0]


def _in_script(characters: str, script: str) -> str:
    """The characters a glyph may be that are not a letter of another script."""
    if len(characters) < 2 or not script:
        return characters
    return "".join(character for character in characters
                   if not character.isalpha() or _script(character) == script) or characters


def _scripts(read: list[str]) -> list[str]:
    """The script each glyph's word is in, by the letters in it that read one way only -
    the line's when the word has none; "" when nothing says."""
    def majority(characters):
        found = Counter(_script(c) for c in characters if len(c) == 1 and c.isalpha())
        return found.most_common(1)[0][0] if found else ""
    line = majority(read)
    out, word = [], []
    for characters in read + [" "]:
        if characters == " ":
            out += [majority(word) or line] * len(word) + [""]
            word = []
        else:
            word.append(characters)
    return out[:len(read)]


def _by_neighbours(characters: str, text: str, following: str) -> str:
    """Which of look-alike ``characters`` a glyph is, from the ``text`` read before it
    and what the next glyph may be."""
    before = text[-1:]
    after = following if len(following) == 1 else ""
    # the word before this one's: Title Case - "Bad Image" - goes on in capitals
    words = text.split()
    title_case = before == " " and bool(words) and words[-1][:1].isupper()
    # a run of capitals goes on in capitals - "HDMI", whose I a bold face draws as an l
    capitals = len(text) >= 2 and text[-1].isupper() and text[-2].isupper()
    digits = [character for character in characters if character.isdigit()]
    # among digits - "360" - or with no letter beside it, a look-alike is a digit
    # a letter whichever script it is - K or Cyrillic K - is a letter all the same
    letter_after = after.isalpha() or (bool(following) and following.isalpha())
    if digits and (before.isdigit() or not (before.isalpha() or letter_after)):
        return digits[0]
    # ending a name after a lowercase letter - "Sirius0", "Hdmi1" - it is a digit
    if digits and not following and before.islower():
        return digits[0]
    letters = [character for character in characters if character.isalpha()] or list(characters)
    if before.isalpha() or after.isalpha():
        upper = [character for character in letters if character.isupper()]
        lower = [character for character in letters if character.islower()]
        # a capital starts a text - "Is the TV on?", "InputDock" - or comes before another
        # capital - "IPTV"; within a text a word goes on in lower case - "Ready to learn"
        if upper and (not before or after.isupper() or title_case or capitals):
            return upper[0]
        if lower:
            return lower[0]
    return letters[0]


# Characters some of Logitech's faces draw alike, a plain bar in a size: a capital I and
# a lowercase l, on a 665 and a Dutch 650.
LOOK_ALIKES = ({"I", "l"},)


def _by_order(table: dict[int, str]) -> dict[int, str]:
    """One font of this builder's, read: it numbers a font's characters in code point
    order (assets.load), so a shape several characters share - O and 0 are drawn alike -
    is the one that falls between the characters of the codes either side of it."""
    read = {code: characters for code, characters in table.items() if len(characters) == 1}
    known = sorted(read)
    for code, characters in table.items():
        if len(characters) == 1:
            continue
        below = [read[other] for other in known if other < code]
        above = [read[other] for other in known if other > code]
        fits = [character for character in characters
                if (not below or character > below[-1]) and (not above or character < above[0])]
        if len(fits) == 1:
            read[code] = fits[0]
    return read


def _untangle(candidates: list[dict[int, str]]) -> list[dict[int, str]]:
    """Logitech numbers each character once across an image, so two codes read as one of
    a look-alike pair are the pair between them: each may be either, and its neighbours
    say which (``decode``)."""
    owners: dict[str, set[int]] = defaultdict(set)
    for table in candidates:
        for code, characters in table.items():
            if len(characters) == 1:
                owners[characters].add(code)
    tangled = {}
    for pair in LOOK_ALIKES:
        codes = set().union(*(owners.get(character, set()) for character in pair))
        if any(len(owners.get(character, set())) > 1 for character in pair):
            tangled.update({code: "".join(sorted(pair)) for code in codes})
    if not tangled:
        return candidates
    return [{code: tangled.get(code, characters) if set(characters) <= set(
                tangled.get(code, characters)) else characters
             for code, characters in table.items()} for table in candidates]


def read_fonts(candidates: list[dict[int, str]], *, image_wide: bool = True
               ) -> tuple[list[dict[int, str]], dict[int, str]]:
    """Each font's codes as characters, from the characters each code's shape may be.
    The second result is what a code is in every font that can read it alone. Only where
    codes are ``image_wide`` does one font's reading settle another's look-alikes; where
    each font numbers its own, a look-alike is left to its neighbours (``decode``)."""
    if not image_wide:
        return [_by_order(table) for table in candidates], {}
    candidates = _untangle(candidates)
    votes: dict[int, Counter] = defaultdict(Counter)
    for table in candidates:
        for code, characters in table.items():
            if len(characters) == 1:
                votes[code][characters] += 1
    shared = {code: next(iter(counter)) for code, counter in votes.items()
              if len(counter) == 1}
    claimed = set(shared.values())
    fonts = []
    for table in candidates:
        read = {}
        for code, characters in table.items():
            if len(characters) == 1:
                read[code] = characters
            elif code in shared and shared[code] in characters:
                read[code] = shared[code]
            else:
                left = [character for character in characters if character not in claimed]
                if len(left) == 1:
                    read[code] = left[0]
        fonts.append(read)
    return fonts, shared


# The combining marks a letter's extra ink is read as.
DIAERESIS, RING, ACUTE, GRAVE, CIRCUMFLEX = "\u0308", "\u030a", "\u0301", "\u0300", "\u0302"


def _read_accents(payload: bytes, font: dict, read: dict[int, str]):
    """Add to ``read`` each glyph of ``font`` that is a letter it has read with a mark
    above: the same pixels from the letter's own top row down, and ink above it only."""
    masks = {}

    def mask(code):
        if code not in masks:
            masks[code] = ui_index.glyph_mask(payload, font["glyphs"][code]["offset"])[0]
        return masks[code]
    bases = [(code, character) for code, character in read.items()
             if character.isalpha() and len(character) == 1]
    for code in font["glyphs"]:
        if code in read:
            continue
        found = set()
        for base_code, character in bases:
            accented = _accented(mask(code), mask(base_code), character)
            if accented:
                found.add(accented)
        if len(found) == 1:
            read[code] = found.pop()


def _accented(glyph: list[bytes], base: list[bytes], character: str) -> str | None:
    if len(glyph) != len(base) or len(glyph[0]) != len(base[0]):
        return None
    inked = [row for row, line in enumerate(base) if any(line)]
    if not inked or glyph[inked[0]:] != base[inked[0]:]:
        return None
    mark = [line for line in glyph[:inked[0]] if any(line)]
    kind = _mark(mark)
    if kind is None:
        return None
    composed = unicodedata.normalize("NFC", character + kind)
    return composed if len(composed) == 1 else None


def _mark(rows: list[bytes]) -> str | None:
    """Which accent a patch of ink above a letter is."""
    if not rows:
        return None
    # two dots: two separate runs of ink along the top, however their shadows touch
    top_runs = sum(1 for x, value in enumerate(rows[0]) if value and (x == 0 or not rows[0][x - 1]))
    if top_runs == 2:
        return DIAERESIS
    ink = {(x, y) for y, line in enumerate(rows) for x, value in enumerate(line) if value}
    components = []
    while ink:
        stack, part = [ink.pop()], set()
        while stack:
            x, y = stack.pop()
            part.add((x, y))
            # pixels touching at a corner are one mark: Logitech draws a dot with its
            # shadow, diagonally
            for neighbour in ((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                if neighbour in ink:
                    ink.remove(neighbour)
                    stack.append(neighbour)
        components.append(part)
    if len(components) == 2:
        left, right = sorted(components, key=lambda part: min(x for x, _y in part))
        if max(x for x, _y in left) < min(x for x, _y in right):
            return DIAERESIS
        return None
    if len(components) != 1:
        return None
    [part] = components
    xs = [x for x, _y in part]
    ys = [y for _x, y in part]
    width, height = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    # a ring encloses a gap no ink reaches from outside it
    inside = {(x, y) for x in range(min(xs), max(xs) + 1) for y in range(min(ys), max(ys) + 1)}
    outside = {cell for cell in inside - part
               if cell[0] in (min(xs), max(xs)) or cell[1] in (min(ys), max(ys))}
    stack = list(outside)
    while stack:
        x, y = stack.pop()
        for neighbour in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if neighbour in inside and neighbour not in part and neighbour not in outside:
                outside.add(neighbour)
                stack.append(neighbour)
    if inside - part - outside:
        return RING
    if height < 2:
        return None
    top = sum(x for x, y in part if y == min(ys)) / sum(1 for _x, y in part if y == min(ys))
    bottom = sum(x for x, y in part if y == max(ys)) / sum(1 for _x, y in part if y == max(ys))
    if width >= 3 and abs(top - (min(xs) + max(xs)) / 2) < 1 and bottom != top:
        return CIRCUMFLEX
    if top > bottom:
        return ACUTE
    if top < bottom:
        return GRAVE
    return None


def screen_text(payload: bytes, program: int, text: Text, *, depth: int = 6) -> list[dict]:
    """What a page program draws as text, in drawing order: ``{x, y, attribute, text}``.

    Calls are followed, as the remote runs them - a page's title is drawn by the
    prologue it calls - and the font attribute carries across them as the drawing VM's
    does. A switch is not followed: what it draws depends on state, such as the
    "Current Activity" softkey."""
    out: list[dict] = []
    state = {"attribute": None}

    def walk(offset, level):
        if level > depth:
            return
        for item in ui_index.drawing_program(payload, offset)["instructions"]:
            opcode = item["opcode"]
            if opcode == "attribute":
                state["attribute"] = item["value"]
            elif opcode in ("text", "inline_text"):
                out.append({"x": item["x"], "y": item["y"], "attribute": state["attribute"],
                            "text": text.decode(bytes.fromhex(item["glyphs"]),
                                                state["attribute"])})
            elif opcode == "call":
                walk(item["target"], level + 1)
            elif opcode == "jump":
                walk(item["target"], level + 1)
                return
    walk(program, 0)
    return out


def _default_scaffold():
    from .scaffold import default_directory
    return default_directory()
