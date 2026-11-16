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


# A television of the kind a project holds: Samsung32 commands, some bound to keys.
def television():
    from afterglow import ir_signal
    names = {"VolumeUp": "VolumeUp", "Mute": "VolumeMute", "PowerOn": None, "PowerOff": None,
             "InputHdmi1": None, "InputTv": None, "Sleep": None,
             **{str(n): f"Number{n}" for n in range(10)}}
    return {
        "schema": "afterglow-project-device/1", "id": "1", "label": "Television",
        "commands": [[name, name, "00", "", key] for name, key in names.items()],
        "signals": {name: ir_signal.protocol_signal("samsung32",
                                                    {"address": 7, "command": n}, name=name)
                    for n, name in enumerate(names)},
        "power_on_cmd": "PowerOn", "power_off_cmd": "PowerOff", "power_delay": 5000,
        "press_interkey": 250, "inputs": [["Hdmi 1", "InputHdmi1"], ["Tv", "InputTv"]],
    }


@pytest.fixture(scope="module")
def with_tv():
    return bmbm.read(generate.platform(BUILT, [television()]))


def routine(layout, number):
    at = layout.target(layout.target(5 + 4 * bmbm.ROUTINES) + 2 + 3 * number)
    return [(layout.u8(at + 3 + 3 * i), layout.u16(at + 1 + 3 * i)) for i in range(layout.u8(at))]


def key_table(layout, screen):
    at = layout.target(layout.target(layout.target(5 + 4 * bmbm.SCREENS) + 6 + 3 * screen) + 9)
    return {layout.u8(at + 1 + 4 * i): (layout.u8(at + 4 + 4 * i), layout.u16(at + 2 + 4 * i))
            for i in range(layout.u8(at))}


def test_a_device_page_sends_each_bound_command_from_its_key(with_tv):
    from afterglow.backends.harmony_688 import keys
    # the screens: three help questions, the Help one, the key map, the page
    page = key_table(with_tv, 5)
    volume_up = next(code for code, _b, name in keys.DEVICE_KEYS if name == "VolumeUp")
    opcode, number = page[volume_up]
    assert opcode == generate.CALL
    assert routine(with_tv, number)[0][0] == generate.IR_PRESS
    assert [code for code, *_rest in keys.DEVICE_KEYS if code in page] == \
        [code for code in page if code != keys.MAP]


def test_a_signal_is_the_press_after_50_ms_and_repeats_from_the_gap_that_ends_it(with_tv):
    from afterglow.backends.harmony_688 import infrared
    signal = infrared.lower(television()["signals"]["VolumeUp"])
    pulses = [((w & 0x8000) and 1 or -1) * (0x8000 - (w & 0x7FFF))
              for w in (int.from_bytes(signal.press[i:i + 2], "little")
                        for i in range(0, len(signal.press) - 2, 2))]
    assert pulses[:2] == [-32767, -17233] and pulses[2] > 0 and pulses[-1] > 0
    assert signal.flag == infrared.WHOLE_PRESS | infrared.HAS_HOLD and signal.period == 2632
    assert signal.hold[:2] == (0x8000 - 32767).to_bytes(2, "little")


def test_turning_the_device_on_waits_its_power_delay_in_tenths_of_a_second(with_tv):
    table = with_tv.target(5 + 4 * bmbm.VARIABLES)
    power = with_tv.target(table + 8 + 3 * 6)
    assert with_tv.u16(power) == 1                          # it starts off
    on_routine = with_tv.u16(power + 7 + 5)                 # first handler: 1 -> 0
    assert routine(with_tv, on_routine)[-1] == (generate.IR_END, 50)


def test_the_device_pages_and_questions_draw_without_an_unknown_layout(with_tv):
    for number in range(with_tv.u24(with_tv.target(5 + 4 * bmbm.SCREENS) + 3)):
        assert len(preview.render(with_tv, number, selected=0)) == 6


def test_a_question_breaks_a_word_at_a_time_continuing_with_a_space():
    from afterglow import bdf
    face = bdf.Bitmap.read(paths.scaffolds(generate.SCAFFOLD) / generate.FACE)
    lines = generate.wrapped(face, ["Is the", "Television", "off?"], bold=True)
    assert lines[0].startswith("Is the") and all(line.startswith(" ") for line in lines[1:])
    assert " ".join(line.strip() for line in lines) == "Is the Television off?"


def test_each_device_sends_from_its_own_bank_and_an_always_on_one_is_not_asked_about():
    always_on = {**television(), "id": "2", "label": "Box", "always_on": True,
                 "power_on_cmd": None, "power_off_cmd": None, "inputs": []}
    layout = bmbm.read(generate.platform(BUILT, [television(), always_on]))
    sends = {}
    table = layout.target(5 + 4 * bmbm.ROUTINES)
    for number in range(layout.u16(table)):
        for opcode, operand in routine(layout, number):
            if opcode == generate.IR_PRESS:
                sends.setdefault(operand >> 8, set()).add(operand & 0xFF)
    assert sorted(sends) == [0, 1] and sends[0] == sends[1]
    names = layout.payload[layout.target(5 + 4 * bmbm.NAME_TREE):]
    assert b"Television::Power_2" in names and b"Box::Power" not in names
    questions = [n for n in range(layout.u24(layout.target(5 + 4 * bmbm.SCREENS) + 3))
                 if layout.u8(layout.target(layout.target(5 + 4 * bmbm.SCREENS) + 6 + 3 * n)
                              + 2) == generate.QUESTION]
    assert len(questions) == 4                  # three about the television, and Help's


def test_a_short_repeat_frame_keeps_its_period_while_held():
    from afterglow import ir_signal
    from afterglow.backends.harmony_688 import infrared
    signal = ir_signal.protocol_signal("nec1", {"address": 4, "command": 8})
    lowered = infrared.lower(signal)
    words = [int.from_bytes(lowered.hold[i:i + 2], "little")
             for i in range(0, len(lowered.hold) - 2, 2)]
    played = sum(0x8000 - (w & 0x7FFF) for w in words)
    assert abs(played - 108_000) < 1_000
