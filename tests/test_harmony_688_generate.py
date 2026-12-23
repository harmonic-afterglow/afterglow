"""A Harmony 688 configuration built from nothing by backends/harmony_688/generate.py.

The comparisons with Logitech's own configurations run against configs/688/, which is not
in the repository: those tests skip without them.
"""
from datetime import datetime
from pathlib import Path

import pytest

from afterglow import ezhex, paths
from afterglow.bold import glyph as emboldened, smeared
from afterglow.backends.harmony_688 import bmbm, drawing, generate, preview
from afterglow.problems import Problem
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
def test_the_off_screens_logo_is_the_one_every_logitech_configuration_draws(layout, name):
    """The Harmony logo, the Off screen's top four pages; the words under it are drawn
    in our own typeface, as the SST-768's are."""
    built = drawing.decode_bitmap(generate.platform_pictures(layout)[0], 0)
    from afterglow.backends.harmony_688 import keys
    header = (ROOT / name).read_bytes()[:2000].decode("latin-1")
    keypad = keys.SKINS[int(header.split("<SKIN>")[1].split("<")[0])]
    theirs = drawing.decode_bitmap(generate.platform_pictures(logitech(name), keypad)[0], 0)
    assert built[:4] == theirs[:4]


@needs_configs
@pytest.mark.parametrize("name", CONFIGS_688, ids=lambda name: Path(name).stem)
def test_any_logitech_picture_encodes_to_the_same_pixels(name):
    config = logitech(name)
    for block in config.blocks.values():
        if block.kind == "bitmap":
            pages = drawing.decode_bitmap(config.payload, block.start)
            assert drawing.decode_bitmap(drawing.encode_bitmap(pages), 0) == pages


def test_a_picture_comes_back_from_its_png_as_it_was_drawn():
    png = (paths.scaffolds(generate.SCAFFOLD) / generate.LOGO).read_bytes()
    pages = drawing.picture(png, drawing.WIDTH, generate.LOGO_ROWS)
    assert len(pages) == 4
    assert drawing.picture(drawing.png_from_pages(pages), drawing.WIDTH,
                           generate.LOGO_ROWS) == pages


def test_the_bold_font_is_the_regular_with_wider_strokes_and_every_gap_open(layout):
    fonts = layout.target(5 + 4 * bmbm.FONTS)
    bold, regular = (layout.target(fonts + 1 + 3 * n) for n in range(2))

    def glyph(font, char):
        at = layout.target(font + 2 + 3 * ord(char))
        return layout.payload[at + 1:at + 1 + layout.u8(at)]

    assert glyph(bold, "A") == emboldened("A", glyph(regular, "A"))
    assert len(glyph(bold, "A")) == len(glyph(regular, "A")) + 1
    assert glyph(bold, " ") == glyph(regular, " ")
    # "No Menu" read "Mo Menu": the gaps of an N drawn the simple way close
    assert glyph(bold, "N") != smeared(glyph(regular, "N"))
    assert len(glyph(bold, "N")) == len(glyph(regular, "N")) + 2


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
        [code for code in page if code not in (keys.MAP, keys.H688.sound, keys.H688.picture)]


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


def receiver():
    from afterglow import ir_signal
    names = {"PowerToggle": None, "VolumeUp": "VolumeUp", "VolumeDown": "VolumeDown",
             "Mute": "VolumeMute", "InputCd": None, "InputDvd": None}
    return {
        "schema": "afterglow-project-device/1", "id": "3", "label": "Receiver",
        "commands": [[name, name, "00", "", key] for name, key in names.items()],
        "signals": {name: ir_signal.protocol_signal("nec1", {"address": 122, "command": n},
                                                    name=name)
                    for n, name in enumerate(names)},
        "power_cmd": "PowerToggle", "power_delay": 3000, "press_interkey": 500,
        "inputs": [["Cd", "InputCd"], ["Dvd", "InputDvd"]],
    }


def watching():
    return {"label": "Watch", "type": "VirtualTelevisionN", "display": "1", "control": "1", "volume": "3",
            "power_on_devices": ["1", "3"],
            "enter": [["input", "3", "Dvd"], ["input", "1", "Tv"]],
            "hard_macros": {"NumberEnter": [["command", "1", "Sleep"]],
                            "Home": [["command", "1", "Sleep"]]}}


@pytest.fixture(scope="module")
def with_activity():
    skipped = []
    layout = bmbm.read(generate.platform(BUILT, [television(), receiver()],
                                         activities=[watching()], skipped=skipped))
    return layout, skipped


def modes(layout):
    table = layout.target(5 + 4 * bmbm.MODES)
    out = []
    for m in range(layout.u8(table)):
        at = layout.target(table + 1 + 3 * m)
        out.append({layout.u8(at + 1 + 4 * i): (layout.u8(at + 4 + 4 * i),
                                                 layout.u16(at + 2 + 4 * i))
                    for i in range(layout.u8(at))})
    return out


def test_an_activity_starts_its_devices_then_their_inputs_and_its_type_s_key_starts_it(
        with_activity):
    from afterglow.backends.harmony_688 import keys
    layout, skipped = with_activity
    mode = modes(layout)
    watch_tv = next(code for code, types in keys.ACTIVITY_KEYS if "VirtualTelevisionN" in types)
    assert mode[0][watch_tv] == (generate.SUB, generate.MODE << 8 | 4)
    start = routine(layout, mode[4][generate.ENTER][1])
    sets = [routine(layout, number)[0] for opcode, number in start[1:]]
    # power variables 6 (television) and 8 (receiver) to on, then inputs 9 and 7
    assert sets == [(0x86, 0), (0x88, 0), (0x89, 1), (0x87, 1)]
    assert keys.H688.help_let_go in mode[4]
    assert skipped == ["activity 'Watch': the 688 has no key 'Home' to bind"]


def test_an_activity_sends_volume_to_its_volume_device_and_the_rest_to_its_control(
        with_activity):
    from afterglow.backends.harmony_688 import keys
    layout, _skipped = with_activity
    code = {name: c for c, _b, name in keys.DEVICE_KEYS}
    reselect = routine(layout, modes(layout)[4][generate.RESELECT][1])
    page = key_table(layout, reselect[0][1])
    banks = {name: routine(layout, page[code[name]][1])[0][1] >> 8
             for name in ("VolumeUp", "Number1")}
    assert banks == {"VolumeUp": 1, "Number1": 0}


def test_an_input_is_sent_only_when_it_changes(with_activity):
    layout, _skipped = with_activity
    table = layout.target(5 + 4 * bmbm.VARIABLES)
    inputs = layout.target(table + 8 + 3 * 7)
    assert layout.u16(inputs + 7 + 1) == generate.OTHER



def long_start():
    return {**watching(), "enter": [*watching()["enter"], *[["command", "1", "Sleep"]] * 40]}


def test_a_long_routine_goes_on_in_another_so_the_interpreter_s_queue_never_overflows():
    from afterglow.backends.harmony_688 import limits
    layout = bmbm.read(generate.platform(BUILT, [television(), receiver()],
                                         activities=[long_start()], skipped=[]))
    lengths, number = [], modes(layout)[4][generate.ENTER][1]
    while True:
        steps = routine(layout, number)
        lengths.append(len(steps))
        if len(steps) < generate.LONGEST_ROUTINE:
            break
        assert steps[-1][0] == generate.CALL
        number = steps[-1][1]
    assert lengths[0] == generate.LONGEST_ROUTINE and len(lengths) > 2
    program = limits._Program(layout.payload)
    assert max(program.deepest([(n, generate.CALL)])
               for n in range(len(program.routines))) <= limits.QUEUE


def test_a_configuration_that_could_overflow_the_queue_is_refused(monkeypatch):
    monkeypatch.setattr(generate, "LONGEST_ROUTINE", 100)
    with pytest.raises(Problem, match="too long for the remote to run: it can line up 46 steps"):
        generate.platform(BUILT, [television(), receiver()], activities=[long_start()],
                          skipped=[])


def test_off_and_an_activity_switch_devices_off_in_the_projects_chosen_order():
    """A soundbar the TV turns off over HDMI-CEC needs its own Off first: the project's
    power_off_order orders the Off key's power-offs and those of an activity starting;
    devices it does not name follow in the project's order."""
    from afterglow.backends.harmony_688 import importing, reading
    dvd = {**television(), "id": "2", "label": "Player"}
    listen = {"label": "Listen", "type": "VirtualMusicServer", "display": "3",
              "control": "3", "volume": "3", "power_on_devices": ["3"]}

    def switched_off(off_order):
        config = reading.read(generate.platform(
            BUILT, [television(), dvd, receiver()], activities=[listen],
            off_order=off_order))
        program = importing.Program(config)
        device = {v.number: v.device for v in config.variables if v.role == "Power"}

        def offs(instruction):
            return [device[step[1]] for step in program.steps(instruction)
                    if step[0] == "set" and step[1] in device and step[2] == 1]
        start = next(mode[generate.ENTER] for mode in config.modes[generate.OFF_MODE + 1:]
                     if generate.ENTER in mode)
        return offs(config.modes[generate.OFF_MODE][generate.ENTER]), offs(start)

    assert switched_off(None) == (["Television", "Player", "Receiver"],
                                  ["Television", "Player"])
    assert switched_off(["3", "2"]) == (["Receiver", "Player", "Television"],
                                        ["Player", "Television"])


def test_power_and_input_commands_a_device_has_as_signals_alone_are_sent():
    """inputs_from_commands makes an input of a command picked for a device with none,
    which the device may hold as a signal only, no row of its commands: the build stopped
    with a KeyError for its routine. Its power commands likewise."""
    from afterglow import project_devices
    from afterglow.backends.harmony_688 import importing, reading
    avr = receiver()
    avr["commands"] = [row for row in avr["commands"]
                       if row[0] not in ("PowerToggle", "InputDvd", "InputCd")]
    avr["inputs"] = []
    project = {"devices": [avr], "activities": [
        {"label": "Play", "type": "VirtualDvd", "volume": "3", "control": "3",
         "power_on_devices": ["3"], "enter": [["input", "3", "InputDvd"]]}]}
    project_devices.inputs_from_commands(project)
    skipped = []
    config = reading.read(generate.platform(BUILT, project["devices"],
                                            activities=project["activities"],
                                            skipped=skipped))
    assert skipped == []
    program = importing.Program(config)
    power = next(v for v in config.variables if v.role == "Power")
    inputs = next(v for v in config.variables if v.role == "Input")
    assert [step[0] for h in power.handlers for step in program.steps(h.instruction)
            ].count("send") == 2
    assert [step[0] for h in inputs.handlers for step in program.steps(h.instruction)
            ].count("send") == 1


def test_a_configuration_larger_than_its_flash_area_is_refused_before_a_write():
    """Nothing in libconcord or the remote bounds a write: the area ends at the state
    journal (0x1E0000), 1,835,008 bytes, and libconcord's 1,966,080 runs past it."""
    from afterglow.backends.harmony_688 import backend, limits
    assert limits.CONFIG_BYTES == 1_835_008
    built = generate.platform(BUILT)
    assert backend.validate_payload(built)["size"] == len(built)
    limits.check_size(bytes(limits.CONFIG_BYTES))
    for payload in (built + bytes(limits.CONFIG_BYTES), bytes(limits.CONFIG_BYTES + 1)):
        with pytest.raises(ValueError, match="1,835,008"):
            backend.validate_payload(payload)
    with pytest.raises(ValueError, match="1,835,008"):
        limits.check(bytes(limits.CONFIG_BYTES + 1))


def test_an_input_reached_in_steps_is_left_out_with_a_note():
    """Logitech's database has inputs reached in steps (Input, then Right): the build
    stopped on one, comparing a list with the device's command names."""
    tv = television()
    tv["inputs"] = [["Hdmi 1", "InputHdmi1"], ["Tv", ["InputTv", "VolumeUp"]]]
    skipped = []
    layout = bmbm.read(generate.platform(BUILT, [tv], skipped=skipped))
    assert layout.payload
    assert any("'Tv' is reached in steps" in note for note in skipped)


def test_a_tab_in_a_command_name_is_a_space():
    """A database command named "Shift+Tab\\t" stopped a build."""
    assert generate.label("Shift+Tab\t") == b"Shift+Tab\0"
    assert generate.label("Two\tWords") == b"Two Words\0"
    assert generate.label("Kept  as is ") == b"Kept  as is \0"
    tv = television()
    tv["commands"].append(["Shift+Tab\t", "Shift+Tab\t", "00", "", None])
    tv["signals"]["Shift+Tab\t"] = tv["signals"]["Sleep"]
    assert bmbm.read(generate.platform(BUILT, [tv])).payload
