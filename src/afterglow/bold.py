"""The bold of a one-font screen's typeface: a glyph of eight rows drawn with strokes two
pixels wide.

The remotes with 84x48 one-colour screens (the 688 family) have one small typeface, and
their bold is made from it as a configuration is built. Drawing each column again one to
the right, the simple way, fills the one-pixel gaps of a small letter, and it reads as
another one: "No Menu" as "Mo Menu". `emboldened` keeps every gap open instead, and makes
the few letters with no room for it a pixel or two wider, as Logitech's own bold does.

A glyph is its columns, left to right, a byte each, the top row the least significant bit.
What a rule cannot draw is by hand, in `BY_HAND` and `ALIKE`: letters of the typeface the
builds share, Galmuri Afterglow 7 688 (SIL Open Font License; `tools/galmuri_afterglow.py`),
each named with the regular glyph it is for, so another typeface is never redrawn.
"""
from __future__ import annotations

import functools

ROWS = 8                     # a glyph's, a bit each
GAP = 1                      # the blank columns between two strokes, and two characters


def _runs(columns: bytes, row: int) -> list[tuple[int, int]]:
    """The inked runs of a row, each from its first column to the one past its last."""
    runs: list[tuple[int, int]] = []
    for x, column in enumerate(columns):
        if column >> row & 1:
            runs[-1:] = [(runs[-1][0], x + 1)] if runs and runs[-1][1] == x else [
                *runs[-1:], (x, x + 1)]
    return runs


def _stems(columns: bytes) -> set[int]:
    """The columns holding an upright stroke: inked without a break for more than half the
    glyph's height."""
    inked = 0
    for column in columns:
        inked |= column
    height = inked.bit_length() - (inked & -inked).bit_length() + 1
    return {x for x, column in enumerate(columns)
            if any(all(column >> row + n & 1 for n in range(height // 2 + 1))
                   for row in range(ROWS))}


@functools.lru_cache(maxsize=4096)
def emboldened(columns: bytes) -> bytes:
    """A glyph with strokes two columns wide, and every gap of the regular glyph still open:
    a letter whose gaps close is another letter.

    Each run of a row is drawn a column further, to the right, or to the left where that
    would close the gap after it. Where neither leaves the gaps open (N, M, W, m, K) the
    glyph is made wider instead: its upright strokes are drawn twice, and the runs without
    one grow where there is room."""
    if not any(columns):
        return columns
    grown = _grown(columns, set())
    if grown is None:
        stems = _stems(columns)
        wide = b"".join(bytes((column,)) * (2 if x in stems else 1)
                        for x, column in enumerate(columns))
        doubled = {x + sum(stem < x for stem in stems) for x in stems}
        grown = _grown(wide, doubled, partly=True)
    return grown


def _grown(columns: bytes, doubled: set[int], partly: bool = False) -> bytes | None:
    """`columns` with every run a column longer, a column added at the right where one needs
    it, or None when a run has no room. `partly` leaves such a run as it is. A run holding a
    doubled stroke is long enough already."""
    out = bytearray(columns + b"\0")
    for row in range(ROWS):
        end = -1                                      # past the run before, once grown
        runs = _runs(columns, row)
        for (first, last), after in zip(runs, [*(run[0] for run in runs[1:]), None]):
            if not doubled.isdisjoint(range(first, last)):
                pass
            elif after is None or after - last > GAP:
                out[last] |= 1 << row
                last += 1
            elif first - end > GAP:
                out[first - 1] |= 1 << row
            elif not partly:
                return None
            end = last
    return bytes(out if out[-1] else out[:-1])


def _rows(*lines: str) -> bytes:
    """A glyph written as its rows, `#` for ink, from the top."""
    return bytes(sum((line[x] == "#") << row for row, line in enumerate(lines))
                 for x in range(len(lines[0])))


# Characters of Galmuri Afterglow 7 688 that `emboldened` would draw as another one is, most
# with an accent standing right on the letter: a U and a U with a diaeresis. Each is given as
# the regular glyph it is for and the bold one.
_U = ("#..#", "#..#", "#..#", "#..#", "#..#", ".##.")
_BOWL = (".....", "##.##", "##.##", "##.##", ".###.")
BY_HAND = {
    "\u00dc": (_rows(".#.#", *_U), _rows("##.##", ".....", "##.##", *_BOWL[1:])),
    "\u00db": (_rows("..#.", ".#.#", *_U[1:]), _rows(".###.", "##.##", *_BOWL)),
    "\u016e": (_rows("..#.", ".#.#", *_U[1:]), _rows("..#..", ".#.#.", "..#..", *_BOWL[1:])),
    "\u016c": (_rows("#..#", ".##.", *_U[1:]), _rows("##.##", ".###.", *_BOWL)),
    "\u03b0": (_rows("..#.", *_U), _rows("..#..", "##.##", *_BOWL)),
    "\u03cb": (_rows(".#.#", "....", *_U[1:]), _rows(".#.#.", ".....", *_BOWL)),
    "\u21f8": (_rows(".......", "..#.#..", "..#..#.", "#######", "..#..#.", "..#.#.."),
               _rows("........", "..#.##..", "..#..##.", "########", "..#..##.", "..#.##..")),
    "\u029a": (_rows("....", "....", ".##.", "#..#", ".#.#", "#..#", ".##."),
               _rows(".....", ".....", ".###.", "##.##", ".#.##", "##.##", ".###.")),
}


# Pairs that come out alike in bold though they differ in the regular face: where they do, in
# the font in use, the first of the pair is drawn in the regular weight. In that face these
# are Korean syllables and kanji too dense for a second stroke; the last three can only
# happen in another one.
ALIKE = dict((
    "･• ≪《 \ue043◉ 垂重 榻櫑 荳菎 錙鎰 鵜鶸 꽐뫌 꽑뫍 꽒뫎 꽓뫏 꽔뫐 꽖뫒 꽟뫛 "
    "꽣뫟 꾅묁 꾆묂 꾈묄 꾊묆 꾋묇 꾌묈 꾎묊 꾗묓 꾛묗 꿘뭔 꿙뭕 꿚뭖 꿛뭗 꿜뭘 꿤뭠 꿥뭡 "
    "꿦뭢 꿩뭥 꿫뭧 꿯뭫 뀑뮍 뀒뮎 뀓뮏 뀔뮐 뀜뮘 뀝뮙 뀞뮚 뀟뮛 뀡뮝 뀣뮟 뀧뮣 끧믣 끰믬 "
    "끶믲 끸믴 끺믶 덏얯 덓얳 덛먿 덤멈 덩멍 덪멎 덬멐 덮멒 풔뤄 ÜU ÛŮ ŬÖ").split())


def glyph(char: str, columns: bytes, regular=None) -> bytes:
    """``char`` in bold, from its regular ``columns``: by hand where they are the shared
    typeface's, else by the rule. ``regular`` gives the font's regular columns of another
    character, or None: one that would then look like ``char`` keeps it in the regular
    weight."""
    by_hand = BY_HAND.get(char)
    if by_hand and by_hand[0] == columns:
        return by_hand[1]
    bold = emboldened(columns)
    twin = regular(ALIKE[char]) if regular and char in ALIKE else None
    return columns if twin and twin != columns and emboldened(twin) == bold else bold


def smeared(columns: bytes) -> bytes:
    """Each column drawn again one to the right: how builds drew bold before 24 December
    2026. Only to read their pictures back."""
    return bytes(a | b for a, b in zip(columns + b"\0", b"\0" + columns)) if any(columns) \
        else columns
