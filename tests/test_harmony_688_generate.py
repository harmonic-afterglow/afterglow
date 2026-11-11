"""A Harmony 688 configuration built from nothing by backends/harmony_688/generate.py.

The comparisons with Logitech's own configurations run against configs/688/, which is not
in the repository: those tests skip without them.
"""
from datetime import datetime
from pathlib import Path

import pytest

from afterglow import ezhex, paths
from afterglow.backends.harmony_688 import bmbm, drawing, generate, preview
from conftest import CONFIGS_688

ROOT = Path(__file__).resolve().parents[1]
BUILT = datetime(2026, 11, 11, 21, 7, 45)
needs_configs = pytest.mark.skipif(not CONFIGS_688,
                                   reason="no Harmony 688 configurations in configs/688")


@pytest.fixture(scope="module")
def layout():
    return bmbm.read(generate.platform(BUILT))


def logitech(name):
    raw = (ROOT / name).read_bytes()
    _header, start, size, _checksum = ezhex._split(raw)
    return bmbm.read(raw[start:start + size])


def test_every_byte_of_a_built_configuration_is_in_a_structure_the_reader_knows(layout):
    covered = sum(block.end - block.start for block in bmbm.blocks_in_order(layout))
    assert covered == len(layout.payload)
    assert bmbm.write(layout) == layout.payload


def test_the_clock_starts_at_the_build_time_and_the_header_says_so_too(layout):
    table = layout.target(5 + 4 * bmbm.VARIABLES)
    starts = [layout.u16(layout.target(table + 8 + 3 * n)) for n in range(6)]
    assert starts == [45, 7, 21, 10, 10, 26]
    stamp = layout.target(5 + 4 * bmbm.TIMESTAMP)
    assert layout.payload[stamp:stamp + 10] == b"\xde\xad" + bytes(starts) + b"\xbe\xef"
    names = layout.target(5 + 4 * bmbm.NAME_TREE)
    assert b"Clock::Year_28\xef\xbe" in layout.payload[names:]


@needs_configs
@pytest.mark.parametrize("name", CONFIGS_688, ids=lambda name: Path(name).stem)
def test_the_off_pictures_are_the_ones_every_logitech_configuration_draws(layout, name):
    built = [drawing.decode_bitmap(bitmap, 0) for bitmap in generate.platform_pictures(layout)]
    theirs = [drawing.decode_bitmap(bitmap, 0)
              for bitmap in generate.platform_pictures(logitech(name))]
    assert built == theirs


@needs_configs
@pytest.mark.parametrize("name", CONFIGS_688, ids=lambda name: Path(name).stem)
def test_any_logitech_picture_encodes_to_the_same_pixels(name):
    config = logitech(name)
    for block in config.blocks.values():
        if block.kind == "bitmap":
            pages = drawing.decode_bitmap(config.payload, block.start)
            assert drawing.decode_bitmap(drawing.encode_bitmap(pages), 0) == pages


def test_a_picture_comes_back_from_its_png_as_it_was_drawn():
    png = (paths.scaffolds(generate.SCAFFOLD) / generate.OFF_PICTURE).read_bytes()
    pages = drawing.pages_from_png(png)
    assert len(pages) == 6
    assert drawing.pages_from_png(drawing.png_from_pages(pages)) == pages


def test_the_bold_font_is_the_regular_drawn_again_a_column_to_the_right(layout):
    fonts = layout.target(5 + 4 * bmbm.FONTS)
    bold, regular = (layout.target(fonts + 1 + 3 * n) for n in range(2))

    def glyph(font, char):
        at = layout.target(font + 2 + 3 * ord(char))
        return layout.payload[at + 1:at + 1 + layout.u8(at)]

    assert glyph(bold, "A") == drawing.emboldened(glyph(regular, "A"))
    assert len(glyph(bold, "A")) == len(glyph(regular, "A")) + 1
    assert glyph(bold, " ") == glyph(regular, " ")


def test_every_character_a_label_holds_is_in_both_fonts(layout):
    fonts = layout.target(5 + 4 * bmbm.FONTS)
    for block in layout.blocks.values():
        if block.kind != "string":
            continue
        for code in layout.payload[block.start:block.end - 1]:
            for n in range(2):
                assert layout.target(layout.target(fonts + 1 + 3 * n) + 2 + 3 * code)


def test_the_activities_list_is_drawn_centred_its_title_and_hint_on_the_first_two_rows(layout):
    pages = preview.render(layout, 2)
    for page in pages[:2]:
        inked = [x for x, column in enumerate(page) if column]
        assert abs(inked[0] - (drawing.WIDTH - 1 - inked[-1])) <= 1
    assert not any(any(page) for page in pages[2:])
