"""The Harmony 688's face: Galmuri Afterglow 7 squeezed into the 688's eight-pixel rows.

The 688 draws a font one byte a column, so a letter is eight pixels tall at most: six rows
above the baseline's, the baseline's, and one below. See afterglow-research/harmony-688.md.
"""
import importlib.util

from afterglow import bdf, paths

FACE = paths.scaffolds("harmony-688") / "fonts/galmuri/GalmuriAfterglow7-688.bdf.gz"


def _tool():
    spec = importlib.util.spec_from_file_location(
        "galmuri_afterglow", paths.root().parent.parent / "tools" / "galmuri_afterglow.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


def test_every_letter_a_translation_may_use_is_inside_the_688s_rows():
    tool = _tool()
    face = bdf.Bitmap.read(FACE)
    outside = "".join(char for char in tool.letters_688(face)
                      if tool.outside_688(tool.Glyph.of(face, char)))
    assert not outside, f"outside the 688's eight rows: {outside!r}"


def test_the_688s_face_is_built_from_its_drawings():
    """A letter changed in galmuri7-688.txt and not built, or the other way round, would
    draw on the remote unreviewed."""
    tool = _tool()
    regular = bdf.Bitmap.read(tool.FOLDER / "GalmuriAfterglow7.bdf.gz")
    face = bdf.Bitmap.read(FACE)
    drawn = tool.additions(regular, tool.SQUEEZED_688)
    assert drawn
    for char, glyph in drawn.items():
        assert tool.Glyph.of(face, char).pixels == glyph.pixels, char


def test_a_letter_already_inside_the_rows_is_galmuri_afterglow_7s_own():
    tool = _tool()
    regular = bdf.Bitmap.read(tool.FOLDER / "GalmuriAfterglow7.bdf.gz")
    face = bdf.Bitmap.read(FACE)
    for char in "AaHgyЖжΩω가テ":
        assert tool.Glyph.of(face, char).pixels == tool.Glyph.of(regular, char).pixels, char
