"""The bold a one-font screen's typeface is drawn in (afterglow/bold.py): every letter still
itself, its gaps open."""
import pytest

from afterglow import bdf, bold, paths
from afterglow.backends.harmony_688.drawing import glyph_columns

FACE = paths.scaffolds("harmony-688") / "fonts/galmuri/GalmuriAfterglow7-688.bdf.gz"


@pytest.fixture(scope="module")
def regular():
    """The shared typeface's characters, by their regular columns."""
    font, out = bdf.Bitmap.read(FACE), {}
    for code in font.index:
        try:
            out[chr(code)] = glyph_columns(font.glyph(chr(code)))
        except (ValueError, IndexError):
            continue
    return out


@pytest.fixture(scope="module")
def drawn(regular):
    return {char: bold.glyph(char, columns, regular.get) for char, columns in regular.items()}


def _picture(columns):
    return ["".join("#" if column >> row & 1 else "." for column in columns)
            for row in range(bold.ROWS)]


def _gaps(columns):
    """How many blank stretches stand between ink in each row."""
    return [len(line.strip(".").replace(".", " ").split()) for line in _picture(columns)]


def test_every_gap_of_a_letter_stays_open_in_bold(regular, drawn):
    assert {"N", "\u00dc", "\u03c9", "\u0416", "\ub2d8"} <= set(drawn)
    assert [char for char in drawn if char not in bold.BY_HAND
            and _gaps(drawn[char]) != _gaps(regular[char])] == []


def test_no_two_characters_share_a_drawing_they_do_not_share_in_the_regular_face(
        regular, drawn):
    alike = {}
    for char, columns in drawn.items():
        alike.setdefault(columns, {})[regular[char]] = char
    assert [list(same.values()) for same in alike.values() if len(same) > 1] == []


def test_a_letter_with_no_room_is_drawn_wider(regular, drawn):
    assert _picture(drawn["N"])[:7] == [
        "##..##", "###.##", "###.##", "##.###", "##.###", "##..##", "##..##"]
    assert {char: len(drawn[char]) for char in "HNMWmw"} == {
        "H": 5, "N": 6, "M": 7, "W": 7, "m": 8, "w": 7}
    assert drawn[" "] == regular[" "]


def test_no_and_menu_are_not_mo_and_menu(regular, drawn):
    """What the simple bold made of them: an N as solid at the top as an M."""
    def tops(glyphs):
        return [line.count("..") for line in _picture(glyphs)[:7]]
    old = bold.smeared(regular["N"])
    assert _gaps(old) != _gaps(regular["N"])
    assert tops(drawn["N"]) != tops(old) and drawn["N"] != drawn["M"]


def test_the_letters_drawn_by_hand_are_for_the_shared_typeface(regular, drawn):
    for char, (plain, by_hand) in bold.BY_HAND.items():
        assert regular[char] == plain and drawn[char] == by_hand, char


def test_letters_alike_in_another_typefaces_bold_are_told_apart():
    # a U and a U with a diaeresis whose dots meet once each is two pixels wide
    letters = {"U": bytes((7, 4, 4, 7)), "\u00dc": bytes((6, 5, 4, 7))}
    assert bold.emboldened(letters["U"]) == bold.emboldened(letters["\u00dc"])
    drawn = {char: bold.glyph(char, columns, letters.get) for char, columns in letters.items()}
    assert drawn["U"] == bold.emboldened(letters["U"])
    # its own drawing in the regular weight, not the shared typeface's by hand
    assert drawn["\u00dc"] == letters["\u00dc"]
