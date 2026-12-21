"""The Harmony 800 backend: images read as the 800's firmware reads them.

Format reference: docs/harmony_800/README.md
"""

from __future__ import annotations

import re
import struct
import zipfile

import pytest

from afterglow import ir_signal
from afterglow.backends.harmony_800 import (
    backend, geometry, gsgd, ir_lowering, key_test, lights, lists, structures)
from afterglow.backends.harmony_800 import generate


# builds whole images: deselect with -m "not slow" for a quick run
pytestmark = pytest.mark.slow


def _nec(address, command):
    pulses = [9000, -4500]
    for byte in (address, address ^ 0xFF, command, command ^ 0xFF):
        for bit in range(8):
            pulses += [560, -1690] if (byte >> bit) & 1 else [560, -560]
    return ir_signal.waveform(pulses + [560, -40000], carrier_hz=38000)


PROJECT = {"devices": [
    {"label": "Living Room TV", "type": "Television",
     "signals": {name: _nec(4, n) for n, name in enumerate(
         ["PowerToggle", "VolumeUp", "VolumeDown", "Mute", "ChannelUp", "ChannelDown",
          "InputNext", "Menu", "DirectionUp", "DirectionDown", "Select", "Exit", "Netflix"])},
     "commands": [["VolumeUp", "Volume Up", "", "", "VolumeUp"]]},
    {"label": "Blu-ray Disc Player", "type": "DvdCd",
     "signals": {"PowerToggle": _nec(0x0A, 1), "Play": _nec(0x0A, 2)}},
]}


@pytest.fixture(scope="module")
def image():
    return generate.build(PROJECT)["image"]


@pytest.fixture(scope="module")
def empty():
    return generate.build({"devices": []})["image"]


def _u24(image, offset):
    return int.from_bytes(image[offset:offset + 3], "little") - gsgd.BASE


def _rows(image, offset):
    """A list as FUN_08017f1c reads it."""
    if image[offset]:
        return [struct.unpack_from("<HHB", image, offset + 1 + 5 * j)
                for j in range(image[offset])]
    count, at = (image[offset + 1], offset + 2) if image[offset + 1] else \
        (image[offset + 2], offset + 3)
    return [struct.unpack_from("<HHB", image, at + 6 * j + 1) for j in range(count)]


def _screens(image):
    s6 = gsgd.sections(image)[6]
    out = []
    for k in range(struct.unpack_from("<H", image, s6)[0]):
        trailer = _u24(image, s6 + 3 + 3 * k)
        slot = _u24(image, trailer + 6)
        out.append({"list": _u24(image, trailer + 1), "template": image[slot],
                    "keys": _u24(image, slot + 1), "program": _u24(image, slot + 4)})
    return out


def _objects(image):
    s11 = gsgd.sections(image)[11]
    out = []
    for i in range(struct.unpack_from("<H", image, s11)[0]):
        at = _u24(image, s11 + 2 + 3 * i)
        out.append([struct.unpack_from("<HB", image, at + 1 + 3 * j) for j in range(image[at])])
    return out


def _entered(image, operand, opcode, objects, seen=None):
    """The screens an instruction can enter, through objects and through selecting a
    context (`1F FFxx`), which runs that context's tag 1."""
    seen = set() if seen is None else seen
    if opcode == lists.SCREEN:
        return {operand}
    if opcode == 0x1F and operand >> 8 == 0xFF and operand & 0xFF < 0xF0:
        s10 = gsgd.sections(image)[10]
        context = operand & 0xFF
        if context >= image[s10] or ("context", context) in seen:
            return set()
        seen.add(("context", context))
        rows = _rows(image, _u24(image, s10 + 1 + 3 * context))
        return set().union(set(), *(_entered(image, o, c, objects, seen)
                                    for tag, o, c in rows if tag == 0x01))
    if opcode != lists.OBJECT or operand in seen:
        return set()
    seen.add(operand)
    return set().union(*(_entered(image, o, c, objects, seen) for o, c in objects[operand]))


def test_an_image_is_what_the_firmware_accepts(image, empty):
    for built in (image, empty):
        assert gsgd.validate(built)["ok"]
        assert built[:4] == b"GSGD" and built[-4:] == b"OGSA"
        assert built[0x63:0x67] == b"CHJL"
        assert len(set(gsgd.sections(built))) == gsgd.SECTION_COUNT
        assert built[gsgd.sections(built)[8]] == 0            # no radio commands


def test_it_starts_on_the_hub_and_reaches_every_device(image):
    objects, screens = _objects(image), _screens(image)
    s9 = gsgd.sections(image)[9]
    assert image[s9] == 1
    operand, opcode = struct.unpack_from("<HB", image, s9 + 1)
    hub = 40
    assert hub in _entered(image, operand, opcode, objects)
    devices_softkey = [r for r in _rows(image, screens[hub]["keys"]) if r[0] == 0xC031]
    [(_tag, menu_object, _c)] = devices_softkey
    [menu] = _entered(image, menu_object, lists.OBJECT, objects)
    targets = set().union(*(_entered(image, o, c, objects)
                            for _t, o, c in _rows(image, screens[menu]["keys"])))
    assert len(targets & {s for s in range(len(screens))}) >= 3   # two devices and back
    # nothing past the last device page: the key test is only built when asked for
    assert not [r for r in _rows(image, screens[menu]["keys"]) if r[0] == 0xC02F]


def test_a_project_can_ask_for_the_key_and_light_test():
    """`settings.key_test`, set by hand to look at a remote's keys and lights: past the
    last device page, the light test - a page for each LED, a touch moving on - then the
    key test, which names every code it answers."""
    image = generate.build({**PROJECT, "settings": {"key_test": True}})["image"]
    objects, screens = _objects(image), _screens(image)
    devices_softkey = [r for r in _rows(image, screens[40]["keys"]) if r[0] == 0xC031]
    [(_tag, menu_object, _c)] = devices_softkey
    [menu] = _entered(image, menu_object, lists.OBJECT, objects)
    [(_tag, strip, _c)] = [r for r in _rows(image, screens[menu]["keys"]) if r[0] == 0xC02F]
    [light] = _entered(image, strip, lists.OBJECT, objects)
    page = light
    for led in key_test.LEDS:
        enter = [o for tag, o, c in _rows(image, screens[page]["list"]) if tag == 0x06]
        lit = [operand for operand, opcode in objects[enter[0]]
               if opcode == 0x3F and operand >> 8 == 0xC0 and operand & 0x0E]
        assert [(operand & 0xFF) >> 4 for operand in lit] == [led]
        [(_t, nxt, _c)] = [r for r in _rows(image, screens[page]["list"]) if r[0] == 0xC07F]
        [page] = _entered(image, nxt, lists.OBJECT, objects)
    test = page
    assert test == light + len(key_test.LEDS)
    answered = {tag for tag, _o, _c in _rows(image, screens[test]["list"])}
    assert {0xC000, 0xC02B, 0xC07E, 0xC400} <= answered
    assert len(_rows(image, screens[test]["list"])) <= 255
    assert len(screens) == light + key_test.screen_count()


def test_every_ir_send_names_a_command_whose_waveforms_are_the_ones_lowered(image):
    sections = gsgd.sections(image)
    s5 = sections[5]
    assert image[s5] == len(PROJECT["devices"])
    for index, device in enumerate(PROJECT["devices"]):
        table = _u24(image, s5 + 1 + 3 * index)
        names = sorted(device["signals"])
        assert struct.unpack_from("<H", image, table + 1)[0] == len(names)
        for ordinal, name in enumerate(names):
            record = _u24(image, table + 3 + 3 * ordinal) - 11
            lowered = ir_lowering.lower(device["signals"][name])
            press = _u24(image, record + 16)
            assert image[press:press + len(lowered.press_waveform)] == lowered.press_waveform
    sends = [(operand >> 8, operand & 0xFF) for atoms in _objects(image)
             for operand, opcode in atoms if opcode == lists.IR_SEND]
    assert sends
    for device, ordinal in sends:
        table = _u24(image, s5 + 1 + 3 * device)
        assert ordinal < struct.unpack_from("<H", image, table + 1)[0]


# Operand lengths of the 800's drawing VM (FUN_08013c1c).
def _walk(image, start, calls=0, ops=None):
    at = start
    for _ in range(4000):
        op = image[at]
        if ops is not None:
            ops.add(op)
        if op == 0x00:
            return
        if op == 0x17:
            return
        if op == 0x01:
            x, y, w, h, _c = struct.unpack_from("<5H", image, at + 1)
            assert x + w <= 240 and y + h <= 320, (hex(at), x, y, w, h)
            at += 11
        elif op in (0x02, 0x04):
            x, y = struct.unpack_from("<HH", image, at + 1)
            assert x < 240 and y < 320, (hex(at), x, y)
            if op == 0x02:
                picture = _u24(image, at + 5)
                _mode, width, height = struct.unpack_from("<BHH", image, picture)
                assert x + width <= 240 and y + height <= 320, (hex(at), x, y, width, height)
            at += 8
        elif op == 0x05:
            x, y = struct.unpack_from("<HH", image, at + 1)
            assert x < 240 and y < 320, (hex(at), x, y)
            at += 5
            while image[at]:
                at += 2 if image[at] & 0x80 else 1
            at += 1
        elif op == 0x10:
            at += 2
        elif op == 0x11:
            at += 4
        elif op == 0x12:
            cases = image[at + 2]
            ranges = image[at + 3 + 4 * cases]
            at += 4 + 4 * cases + 5 * ranges
        elif op == 0x14:
            return _walk(image, _u24(image, at + 1), calls, ops)
        elif op == 0x16:
            if calls < 2:
                _walk(image, _u24(image, at + 1), calls + 1, ops)
            at += 4
        else:
            raise AssertionError(f"opcode {op:#x} at {at:#x}")
    raise AssertionError(f"program at {start:#x} does not end")


def test_every_page_draws_inside_the_800s_display(image):
    for screen in _screens(image):
        _walk(image, screen["program"])


def _first_draw(image, at, depth=0):
    """The first thing a program puts on the display, following its calls."""
    while True:
        op = image[at]
        if op == 0x16 and depth < 3:
            first = _first_draw(image, _u24(image, at + 1), depth + 1)
            if first is not None:
                return first
            at += 4
        elif op == 0x10:
            at += 2
        elif op in (0x04, 0x05, 0x01, 0x02):
            return op, at
        elif op == 0x11:
            at += 4
        else:
            return None


def test_every_page_clears_the_display_with_a_picture(image):
    """The drawing VM's rectangle writes without selecting the LCD, so after any picture it
    draws nothing (harmony_800/drawing.md, "Drawing"): the screens this backend builds begin
    with the full-screen backdrop, as every Logitech image's do, and draw no rectangle."""
    for k, screen in enumerate(_screens(image)):
        ops = set()
        _walk(image, screen["program"], ops=ops)
        assert 0x01 not in ops, k
        first = _first_draw(image, screen["program"])
        if first is None:
            continue
        op, at = first
        assert op != 0x01, (k, hex(at))
        if op == 0x02:
            picture = _u24(image, at + 5)
            _mode, width, height = struct.unpack_from("<BHH", image, picture)
            assert struct.unpack_from("<HH", image, at + 1) == (0, 0) and (width, height) == (240, 320), k


def _firmware_checksum(image):
    """The checksum as the 800's firmware takes it (FUN_0800efd0 / FUN_0800f144): every
    byte before the stored checksum, an odd last one into the low lane."""
    end = struct.unpack_from("<I", image, 4)[0] - gsgd.BASE - 2
    value = 0x4321
    for offset in range(0, end - end % 2, 2):
        value ^= image[offset] | image[offset + 1] << 8
    if end % 2:
        value ^= image[end - 1]
    return value


def test_the_firmware_takes_the_checksum_an_image_stores(image, empty):
    for built in (image, empty):
        assert (len(built) - 6) % 2 == 0
        assert _firmware_checksum(built) == struct.unpack_from("<H", built, len(built) - 6)[0]
    # an odd length is the case the firmware reads differently from Concordance
    assert gsgd.checksum(b"\x01\x02\x03", 3) == (0x21 ^ 0x01 ^ 0x03, 0x43 ^ 0x02)


# What the 800's firmware posts as an event (harmony_800/lists-and-instructions.md, "Events"),
# the codes a mode or context answers, and 0x30, which Logitech's own image answers.
EVENTS_800 = set(range(0x17, 0x2F)) | {0x30, 0x31, 0x32, 0x33, 0x34, 0x01, 0x02, 0x05, 0x06, 0x07}


def _contexts(image):
    s10 = gsgd.sections(image)[10]
    return [_u24(image, s10 + 1 + 3 * c) for c in range(image[s10])]


def test_every_event_answered_is_one_the_800_posts(image):
    lists = [s["list"] for s in _screens(image)] + [s["keys"] for s in _screens(image)]
    for at in lists + _contexts(image):
        tags = [tag for tag, _o, _c in _rows(image, at)]
        assert len(tags) == len(set(tags)), hex(at)
        events = {tag for tag in tags if tag < 0x100}
        assert events <= EVENTS_800, sorted(map(hex, events - EVENTS_800))
    # the One's USB in is the 800's 0x2B; the One's 0x26 is a charger report there
    assert structures.tag(0x26) == 0x2B and structures.tag(0x0F) == 0x20


def test_lights_name_the_800s_channels(image):
    """Every light is an LED (0-6) or the backlight (7), which is only ever turned to the
    level the idle layer wakes it to or off when it times out."""
    found = []
    for atoms in _objects(image):
        found += [operand for operand, opcode in atoms
                   if opcode == 0x3F and 0xC000 <= operand <= 0xCFFF]
    assert found
    for operand in found:
        channel, level = (operand & 0xFF) >> 4, (operand >> 1) & 7
        assert operand >> 8 == 0xC0 and channel <= 7, hex(operand)
        if channel == 7:
            # a brightness, never 6 or 7: those turn the display, and a screen lit with
            # one woke from sleep dark (lights.backlight_level)
            assert level in (0, lights.BRIGHT), hex(operand)
    assert any((operand & 0xFF) >> 4 == 7 and (operand >> 1) & 7 == lights.BRIGHT
               for operand in found)


def test_the_ir_engine_is_answered_each_time_its_state_changes(image):
    """The 800's infrared engine posts 0x30 when its state changes and waits for it to be
    answered; unanswered, the first command was the only one sent
    (harmony_800/lists-and-instructions.md, "Events")."""
    answers = [(operand, category) for at in _contexts(image)
               for tag, operand, category in _rows(image, at) if tag == 0x30]
    assert (0xFFFA, 0x07) in answers
    assert structures.tag(structures.NATIVE | 0x30) == 0x30 and structures.tag(0x30) == 0x31


def test_lists_and_zones_speak_the_800s_dialect():
    assert structures.tag(0xB0) == 0xC030 and structures.tag(0x2E) == 0x2E
    assert structures.tag(0xC405) == 0xC405
    assert structures.key_register([]) == b"\x00\x00\x00"
    assert structures.key_register([(0xB0, 7, 0x7F)]) == b"\x01\x30\xc0\x07\x00\x7f"
    strip = geometry.touch_zone({"x": 765, "width": 492, "y": 1400, "height": 2000, "tag": 0x2E})
    assert (strip["x"], strip["width"], strip["y"], strip["height"]) == (0, 240, 505, 1011)
    zone = geometry.pixels(6, 38, 114, 50, 0x30)
    assert zone["x"] == 277
    assert abs(zone["y"] + zone["height"] - (2020 - 38 * 1790 / 320)) <= 1


def test_a_build_is_the_configuration_concordance_sends(tmp_path, image):
    path = backend.configuration_file(image, tmp_path / "harmony800.EZHex")
    with zipfile.ZipFile(path) as archive:
        assert sorted(archive.namelist()) == ["Description.xml", "Result.EzHex"]
        assert archive.read("Result.EzHex") == image
        xml = archive.read("Description.xml").decode()
    low, high = gsgd.checksum(image, len(image) - 6)
    assert f'SIZE="{len(image)}"' in xml and 'PATH="/cfg/usercfg"' in xml
    assert f'EXPECTEDVALUE="0x{(high << 8) | low:04x}"' in xml and "<SKIN>86</SKIN>" in xml
    assert backend.read_configuration_file(path) == image


def test_the_profile_builds_on_its_own_backend():
    from afterglow import remotes
    profile = remotes.get("harmony-800")
    assert profile.buildable and profile.backend == "harmony-800"
    profile.require_buildable()


def test_the_status_bar_draws_inside_the_display_too(image):
    s12 = gsgd.sections(image)[12]
    overlays = struct.unpack_from("<H", image, s12)[0]
    assert overlays
    for index in range(overlays):
        _walk(image, _u24(image, s12 + 2 + 3 * index))


WATCHING = {"devices": [
    {"id": "1", "label": "TV", "type": "Television",
     "signals": {name: _nec(4, n) for n, name in enumerate(
         ["PowerOn", "PowerOff", "InputHdmi1"] + [str(digit) for digit in range(10)])},
     # the digits on the number keys, as a catalogue device has them: off its pages
     "commands": [[str(digit), str(digit), "", "", f"Number{digit}"] for digit in range(10)]},
    {"id": "2", "label": "Console", "type": "GameConsole",
     "signals": {"PowerToggle": _nec(0x0A, 1), "A": _nec(0x0A, 2)}},
], "activities": [
    {"id": "1001", "label": "Play", "type": "VirtualGameConsole", "display": "1",
     "control": "2", "volume": "1", "soft_buttons": [["A", "2", "A"]]},
]}


def test_the_keypad_sends_the_digits_of_a_device_that_has_them():
    from afterglow.backends.harmony_800 import activities, devices
    lowered = devices.lowered_devices(WATCHING)
    [act] = activities.plan(WATCHING, lowered)["activities"]
    # the console has no digits, so the keypad is the display's, 1-9 then -, 0, Enter
    labels = [label for label, _steps in act["numbers"]]
    assert labels == ["1", "2", "3", "4", "5", "6", "7", "8", "9", "+", "0", "E"]
    # the TV has neither + nor Enter: those keys are drawn and send nothing
    assert [steps is None for _label, steps in act["numbers"]].count(True) == 2
    assert {steps[0][1] for _label, steps in act["numbers"] if steps} == {0}
    assert generate.build(WATCHING)["image"]


def test_the_keypad_fits_the_display_without_overlaps():
    from afterglow.backends.harmony_800 import pages
    boxes = [(x, y, x + pages.NUMPAD_WIDTH, y + pages.NUMPAD_HEIGHT)
             for x, y in pages.NUMPAD_POSITIONS]
    assert len(boxes) == 12
    for left, top, right, bottom in boxes:
        assert 0 <= left and right <= 240 and pages.HEADER_HEIGHT <= top
        assert bottom <= pages.SOFTKEY_BAR_TOP
    for index, a in enumerate(boxes):
        for b in boxes[index + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def test_a_paged_screen_draws_its_page_number_before_a_closing_switch():
    from afterglow.backends.harmony_800 import screens

    class Layout:
        def __init__(self):
            self.programs = []
            self.pending_programs = self.programs

        def template(self, zones):
            return 0

        def program_sizes(self, builds, prologue):
            return [0] * len(builds)

        def mode(self, header, flag, pages):
            return [[0, 1]]

    font = {"glyphs": {code: {"width": 6, "char": char}
                       for code, char in enumerate("0123456789/ pages", 1)}}
    fonts = [font] * 18
    words = type("Words", (), {"plural": lambda self, word, n: "pages"})()
    owned = screens.Screens(Layout(), fonts=fonts, words=words, roles={"backdrop"},
                            label=0, softkey_fonts={}, handlers=lambda kind: [])
    switch = {"opcode": "switch", "selector": 1, "cases": [], "ranges": []}
    owned.owned([], [], lambda picture, prologue: [switch, {"opcode": "end"}], "options",
                "pages", (0, 2))
    _at, program, _prologue = owned.layout.programs[-1]
    drawn = program(lambda role: 0, 0)
    assert drawn[-2:] == [dict(switch, native=True), {"opcode": "end", "native": True}]
    assert any(item["opcode"] == "inline_text" for item in drawn[:-2])


def test_a_device_with_digits_has_a_keypad_and_so_do_its_activities(monkeypatch):
    from afterglow.backends.harmony_800 import devices, keypad, keys
    # the TV's digits are on its number keys, so off its pages - and still its keypad's
    [tv, _console] = devices.lowered_devices(WATCHING)
    assert [label for label, command in keypad.digits(tv) if command] == \
        ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"]
    # a keypad screen for the TV and one for the activity that changes channels on it
    with_keypads = len(_screens(generate.build(WATCHING)["image"]))
    with monkeypatch.context() as patch:
        patch.setattr(keypad, "digits", lambda device: [])
        assert with_keypads == len(_screens(generate.build(WATCHING)["image"])) + 2
    # the 123 key opens them - bound once even where a device key had it
    assert keys.NUMBERS == 0x1B
    assert gsgd.validate(generate.build(WATCHING)["image"])["ok"]


def test_a_build_reads_back_as_the_project_it_was_built_from(tmp_path):
    import json
    from afterglow import remotes
    project = {**WATCHING, "settings": {"remote": "harmony-800", "out_file": "/tmp/x.EZHex"}}
    # as a read off the remote arrives: the image as the payload of an unpacked tree
    (tmp_path / "payload.bin").write_bytes(generate.build(project)["image"])
    result = backend.import_project(tmp_path, remotes.get("harmony-800"), {})
    expected = json.loads(json.dumps(project))
    assert result.project["devices"] == expected["devices"]
    assert result.project["activities"] == expected["activities"]
    # where it was written is the building machine's business, not the configuration's
    assert "out_file" not in result.project["settings"]


def test_a_configuration_afterglow_did_not_build_is_refused():
    from afterglow.backends.harmony_800 import mark
    image = bytearray(generate.build(WATCHING)["image"])
    trailer = len(image) - 6 - mark.TRAILER.size     # before the checksum and OGSA
    unmarked = bytearray(image)
    unmarked[trailer:trailer + 16] = bytes(16)
    with pytest.raises(mark.NotAfterglow, match="was not made by Afterglow but by Logitech"):
        mark.read(bytes(unmarked))
    damaged = bytearray(image)
    damaged[trailer - 1] ^= 0xFF                      # the project's last byte
    with pytest.raises(mark.NotAfterglow, match="is damaged, so it could not be opened"):
        mark.read(bytes(damaged))


def test_the_key_table_is_the_800s_and_keeps_clear_of_the_touch_zones():
    from afterglow import remotes
    from afterglow.backends.harmony_800 import keys, pages
    # one key per code, each a code the front panel sends (0x01-0x23)
    assert len(set(keys.SCANS.values())) == len(keys.SCANS) == 35
    assert all(0x01 <= scan <= 0x23 for scan in keys.SCANS.values())
    touch = {pages.FIRST_BUTTON_KEY, pages.PAGE_ACTIVITIES_KEY, pages.PAGE_DEVICES_KEY,
             pages.SIDE_PREV_KEY, pages.SIDE_NEXT_KEY, pages.MENU_OPTIONS_KEY,
             pages.MENU_DEVICES_KEY, pages.SOFTKEY_RIGHT_KEY}
    assert not touch & {keys.code(scan) for scan in keys.SCANS.values()}
    # the profile offers exactly the keys that send a device's commands
    assert sorted(remotes.get("harmony-800").hard_keys) == sorted(keys.COMMAND_KEYS)
    assert {"Off", "Activities", "Help", "Numbers", "Mouse"}.isdisjoint(keys.COMMAND_KEYS)


def test_a_digit_on_a_key_the_800_lacks_still_leaves_its_page_but_a_red_key_does_not():
    from afterglow.backends.harmony_800 import devices
    tv = WATCHING["devices"][0]
    project = {"devices": [{**tv, "signals": {**tv["signals"], "Red": tv["signals"]["1"]},
                            "commands": [*tv["commands"], ["Red", "Red", "", "", "Red"]]}],
               "activities": []}
    [tv] = devices.lowered_devices(project)
    shown = {command["name"]: not command.get("hidden") for command in tv["commands"]}
    assert shown.get("1") is False          # on the keypad
    assert shown.get("Red") is True         # the 800 has no Red key


def test_each_of_the_ones_zones_lights_the_800_led_in_its_place():
    from afterglow.backends.harmony_800 import idle
    for zone, led in ((0, 0), (1, 0), (2, 1), (3, 1), (4, 2), (5, 2), (6, 3), (7, 3)):
        assert idle.zone_light(zone, idle.KEY_LEVEL) == idle.light(led, idle.TOUCH_LEVEL)
        assert idle.zone_light(zone, 0) == idle.light(led, 0)


def test_the_checksum_folds_to_the_byte_at_a_time_sum_odd_ends_included():
    import random
    from afterglow.backends.harmony_800 import gsgd
    data = bytes(random.Random(8).randrange(256) for _ in range(4099))
    for end in (0, 1, 2, 3, 1000, 4097, 4099):
        low, high = gsgd.CHECKSUM_SEED
        for offset in range(0, end - end % 2, 2):
            low, high = low ^ data[offset], high ^ data[offset + 1]
        if end % 2:
            low ^= data[end - 1]
        assert gsgd.checksum(data, end) == (low, high)


def test_a_write_is_reported_section_by_section():
    """Built at the same moment: two builds a clock apart differ in their stamp, which
    once hid that the second project here was the first (WATCHING has one activity)."""
    stamp = (0, 0, 12, 0, 0, 2026)
    image = generate.build(WATCHING, stamp_fields=stamp)["image"]
    renamed = [{**activity, "label": "Renamed"} for activity in WATCHING["activities"]]
    other = generate.build({**WATCHING, "activities": renamed}, stamp_fields=stamp)["image"]
    same = backend.compare_payloads(image, image, None)
    assert same["changed"] == [] and same["unchanged"] == 20
    assert backend.compare_payloads(image, other, None)["changed"]


def test_the_800_is_offered_for_building_with_its_picture():
    from afterglow import remotes
    profile = remotes.get("harmony-800")
    assert profile.buildable and not profile.verified
    assert profile.can("ir_learning")
    assert profile.hard_key_art["svg"].is_file()
    assert set(profile.hard_key_art["keys"]) == set(profile.hard_keys)


def test_a_built_configuration_file_imports_and_passes_the_write_checks(tmp_path):
    """The file a build writes is Concordance's MH zip, not an .ezhex: the importer, Flash
    a Configuration File and the write path all read it (ezhex.read), and it states only
    its skin, which is what a write compares it by."""
    from afterglow import concord, ezhex, first_write, importer
    path = backend.configuration_file(generate.build(WATCHING)["image"],
                                      tmp_path / "built.EZHex")
    contents = ezhex.read(path.read_bytes())
    assert contents.declared == ezhex.checksum(contents.payload) and not contents.outside
    assert ezhex.stated(contents.header) == ("skin",)
    project = importer.import_file(path).project
    assert project["settings"]["remote"] == "harmony-800"
    assert [d["label"] for d in project["devices"]] == [d["label"] for d in WATCHING["devices"]]
    assert concord.file_mismatches(path, {"arch": 18, "skin": 86, "software_type": 0}) == []
    assert concord.file_mismatches(path, {"arch": 12, "skin": 54, "software_type": 0})
    first_write._artifact(path)


def test_a_damaged_image_in_its_zip_fails_its_own_checksum(tmp_path):
    from afterglow import ezhex, first_write
    path = backend.configuration_file(generate.build(WATCHING)["image"],
                                      tmp_path / "built.EZHex")
    damaged = tmp_path / "damaged.EZHex"
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(damaged, "w") as out:
        for name in source.namelist():
            data = bytearray(source.read(name))
            if name != ezhex.MH_DESCRIPTION:
                data[4000] ^= 0xFF
            out.writestr(name, bytes(data))
    assert ezhex.read(damaged.read_bytes()).declared is None
    with pytest.raises(first_write.FirstWriteError, match="checksum"):
        first_write._artifact(damaged)


def test_a_device_page_and_an_activity_keep_their_order_labels_and_gaps():
    """As on the One since 0.3.0-beta.4: a device's own page (screen_buttons) shows its
    buttons in its order under its labels, and a gap - None - is a place left empty, with
    nothing drawn and nothing bound."""
    import copy
    from afterglow.backends.harmony_800 import activities, devices, hub
    project = copy.deepcopy(WATCHING)
    tv = project["devices"][0]
    tv["screen_buttons"] = [["2", "Two"], None, ["1", "One"]]
    project["activities"][0]["soft_buttons"] = [None, *project["activities"][0]["soft_buttons"][:1]]
    lowered = devices.lowered_devices(project)
    assert lowered[0]["screen"] == [["2", "Two"], None, ["1", "One"]]
    frames = type("Frames", (), {"buttons": ["f"] * 6})()
    page = hub.device_pages(lowered, frames, {"f"}, {})[0][0]
    assert [None if b is None else (b["name"], b["label"]) for b in page] == \
        [("2", "Two"), None, ("1", "One")]
    assert activities._buttons(project["activities"][0])[0] is None
    assert gsgd.validate(generate.build(project)["image"])["ok"]
    assert backend.SCREEN_GAPS


def _property_table(image, number):
    """Section 16's property table ``number``, as FUN_080149d4 finds it."""
    s16 = gsgd.sections(image)[16]
    at = _u24(image, s16 + 1 + 3 * number)
    return list(struct.unpack_from(f"<{image[at]}H", image, at + 1))


def test_the_battery_levels_are_the_ones_so_a_charged_battery_reads_full(image):
    """The 800's factory table put full above 4.20 V, which a charged battery never
    reaches; the tester's read 4.13 V asleep and stayed a level short."""
    def level(millivolts, table, shown):
        for pair in range(8):
            low, high = table[2 * pair], table[2 * pair + 1]
            if millivolts <= low:
                return pair
            if millivolts <= high:
                return pair if shown <= pair else pair + 1
        return 8

    battery, cradle = _property_table(image, 6), _property_table(image, 7)
    assert battery[:14] == [3000, 3015, 3627, 3652, 3674, 3704, 3725, 3751, 3772, 3850,
                            3875, 3952, 4025, 4051]
    assert cradle[13] == 4170
    assert level(4130, battery, 0) == 7
    assert level(3960, battery, 0) == 6
    assert level(4190, cradle, 0) == 7


def test_a_toggling_command_is_written_with_both_of_its_states():
    """RC5 flips a bit on each press; the 800's firmware sends a mode-2 record's two
    pointer sets in turn (0x0800CE50, 0x08015540), as the One's does."""
    project = {"devices": [{"label": "Media Center", "type": "MediaCenterPC", "signals": {
        "PowerToggle": ir_signal.protocol_signal("rc5-13", {"code": 0x10C}),
        "Play": _nec(0x0A, 2)}}]}
    image = generate.build(project)["image"]
    table = _u24(image, gsgd.sections(image)[5] + 1)
    modes = {}
    for ordinal, name in enumerate(sorted(project["devices"][0]["signals"])):
        record = _u24(image, table + 3 + 3 * ordinal) - 11
        modes[name] = image[record + 15]
        if name == "PowerToggle":
            lowered = ir_lowering.lower(project["devices"][0]["signals"][name])
            first, second = _u24(image, record + 16), _u24(image, record + 25)
            assert image[first:first + len(lowered.press_waveform)] == lowered.press_waveform
            other = lowered.alternate[0]
            assert image[second:second + len(other)] == other != lowered.press_waveform
    assert modes == {"Play": 1, "PowerToggle": 2}


def test_a_devices_other_states_build_and_come_back(tmp_path):
    """A television's `Screen` and `TVInput` states, the inputs that set them and power
    off in two codes, as the One and the 650 and 700 build them, read back as the
    project said them."""
    from afterglow import remotes
    from test_harmony_one_import import _state_tv
    tv = _state_tv(_nec)
    (tmp_path / "payload.bin").write_bytes(generate.build({"devices": [tv]})["image"])
    [read] = backend.import_project(tmp_path, remotes.get("harmony-800"), {}).project["devices"]
    for field in ("power_off_steps", "inputs", "control_states"):
        assert read[field] == tv[field], field


def test_help_fixes_an_input_that_sets_the_devices_other_states():
    """Help's No for an input that only sets other states writes them, as the One's."""
    from test_harmony_one_import import _state_activity
    assert generate.build(_state_activity(_nec))["image"]


def test_a_menu_input_builds_and_comes_back(tmp_path):
    """Source, Up or Down, OK - a Soniq's menu inputs - as the One builds and reads them."""
    from afterglow import remotes
    from test_harmony_one_import import _menu_tv
    (tmp_path / "payload.bin").write_bytes(generate.build({"devices": [_menu_tv(_nec)]})["image"])
    [read] = backend.import_project(tmp_path, remotes.get("harmony-800"), {}).project["devices"]
    cycle = read["input_cycle"]
    def listed(value):          # a step, or a list of them: the format takes either
        return value if isinstance(value, list) else [value]
    assert (cycle["start"], listed(cycle["next"]), listed(cycle["previous"]),
            cycle["finish"], cycle["delay_ms"]) == (
        ["Source"], ["DirectionUp"], ["DirectionDown"], ["OK"], 1000)

def test_a_devices_inter_key_delay_holds_the_codes_help_sends(tmp_path):
    """The codes Help sends to fix a device held its inter-key delay, as the One's."""
    from afterglow import remotes
    from test_harmony_one_import import _interkey_project
    (tmp_path / "payload.bin").write_bytes(generate.build(_interkey_project(_nec))["image"])
    devices = backend.import_project(tmp_path, remotes.get("harmony-800"), {}).project["devices"]
    assert {device["label"]: device.get("press_interkey") for device in devices} == {
        "Soniq TV": 300, "Receiver": 0}

def test_the_remote_assistant_can_start_hidden():
    """It welcomes again after every write; a project can start it hidden instead."""
    from afterglow.backends.harmony_800 import activity_index
    project = {"devices": [{"id": "1", "label": "TV", "signals": {"Power": _nec(4, 1)}}],
               "activities": [{"id": "1001", "label": "Watch", "display": "1"}]}

    def starts(image):
        return [(record["initial"], record["limit"])
                for record in activity_index.engine_records(image)]
    fields = (0, 0, 12, 0, 0, 2026)
    shown = starts(generate.configuration(project, stamp_fields=fields))
    project["settings"] = {"remote_assistant": False}
    hidden = starts(generate.configuration(project, stamp_fields=fields))
    # one variable apart: the Assistant's, never shown (0) or hidden (3), of four states
    assert [(a, b) for a, b in zip(shown, hidden) if a != b] == [((0, 3), (3, 3))]


def test_an_activity_button_draws_its_icon_under_its_label():
    """The editors let a button carry an icon, and the 800 drew the label alone."""
    import json

    from afterglow import paths
    from afterglow.backends.harmony_800 import pictures
    project = {
        "devices": [{"id": "1", "label": "TV",
                     "signals": {"Red": _nec(4, 1), "Blue": _nec(4, 2)}}],
        "activities": [{"id": "1001", "label": "Watch", "display": "1", "control": "1",
                        "soft_buttons": [
                            {"label": "Rouge", "device": "1", "command": "Red",
                             "icon": "teletext_red_default"},
                            {"label": "Bleu", "device": "1", "command": "Blue",
                             "icon": "no-such-icon"}]}]}
    plain = dict(project, activities=[dict(project["activities"][0], soft_buttons=[
        {key: value for key, value in button.items() if key != "icon"}
        for button in project["activities"][0]["soft_buttons"]])])
    directory = paths.scaffolds("harmony-800")
    manifest = json.loads((directory / "assets.json").read_text())
    composed = {}
    role = pictures.button_picture(directory, manifest, composed, "teletext_red_default",
                                   0, [], "")
    red = composed[role]

    with_icon, without = generate.build(project), generate.build(plain)
    assert "activity 'Watch' button: no icon 'no-such-icon'; the label is drawn alone" in \
        with_icon["skipped"]
    # the frame with the red circle on it, which no plain build carries
    assert red in with_icon["image"] and red not in without["image"]


# the remote's own settings, built into the image (the One's, harmony_one/idle.md, options.md)
def test_the_screen_stays_lit_as_long_as_the_project_says():
    """The idle layer's off timer darkens the screen and the keys: 10 seconds unless the
    project's `backlight_timeout` says otherwise, 1 to 300. Run under emulation, a build at
    15 seconds turned the backlight off between 12 and 16 seconds after the last touch."""
    from afterglow.backends.harmony_800 import idle

    assert generate.preferences(PROJECT) == {"light": 10, "hours": 12, "sounds": True}
    assert generate.preferences({"settings": {"backlight_timeout": "60"}})["light"] == 60
    assert idle.build(None, light=60)["timers"][0]["duration"] == 60
    for wrong in ("0", "301", "ten"):
        with pytest.raises(ValueError):
            generate.preferences({"settings": {"backlight_timeout": wrong}})


def test_start_up_writes_the_screen_sounds_switch_s_own_flag_as_the_project_says():
    """Start-up writes the Screen Sounds switch's flag and the firmware setting, as the
    One's does since it was fixed there: flag 0 and F301, or flag 1 and F300 for an owner
    who turned the sounds off (`sound` "0"). The 800's wrote a variable past the flag,
    one of the idle machine's own, and dropped the project's `sound` setting."""
    from afterglow.backends.harmony_800 import idle, options

    flag = {"variable": 2}
    model = {"objects": [[]], "timers": [], "variables": [0, 0, 0], "modes": [],
             "blocks": [], "sounds": {"switch": {"group": 0, "variable": flag}}}
    for on in (True, False):
        carried = idle.attach(model, None, sounds_on=on)
        setup = carried["idle"]["startup"]["setup"][-1]
        assert carried["objects"][setup[0]["object"]] == [
            [0 if on else 1, {"write": flag}],
            [options.SOUNDS_ON if on else options.SOUNDS_OFF, idle.SETTING]]
    assert generate.preferences({"settings": {"sound": "0"}})["sounds"] is False
    assert generate.preferences({"settings": {"sound": "1"}})["sounds"] is True


def test_a_24_hour_clock_draws_00_to_23_and_has_no_time_of_day_picker():
    """`time_format: "Military"` builds the clock Logitech's European One has: the status
    bar's hour 00 to 23, an Hour picker of 00:00 to 23:00 whose minute sets the clock, and
    no Time of Day screen - so one screen fewer. Under emulation the Hour picker opened on
    21:00 at 21:30, and 01:00 then 30 set the clock to 01:30 and went back to Options."""
    from afterglow.backends.harmony_800 import mark, platform_text
    from afterglow.backends.harmony_800.catalogue import ENGLISH

    twelve = generate.build(PROJECT)["image"]
    project = {**PROJECT, "settings": {"time_format": "Military"}}
    image = generate.build(project)["image"]
    assert gsgd.validate(image)["ok"]
    assert len(_screens(image)) == len(_screens(twelve)) - 1
    assert platform_text.text({"key": "hour", "value": 0}, ENGLISH, 24) == "00:"
    assert platform_text.text({"key": "hour", "value": 21}, ENGLISH, 24) == "21:"
    assert platform_text.text({"key": "hour", "value": 0}, ENGLISH) == "12:"
    # the choice travels in the mark, so reading the image back keeps it
    assert mark.read(image)["project"]["settings"]["time_format"] == "Military"



# closer to Logitech's compiles (the One's, from Danny Bloe's harmony-explorations)
def _even_font(width=10):
    from string import printable
    return {"glyphs": {code: {"width": width, "char": char}
                       for code, char in enumerate(printable.strip() + " ", start=1)}}


def _text(lines, font):
    chars = {code: item["char"] for code, item in font["glyphs"].items()}
    return ["".join(chars[code] for code in line) for line in lines]


def test_a_pad_label_breaks_where_logitech_s_compiler_does():
    """Before a capital, digit or + after a lower case letter, and after a hyphen, as well
    as at spaces - so DirectionDown wraps as Direction over Down rather than where the
    line runs out. The 800's pads keep their own room and two lines."""
    from afterglow.backends.harmony_800 import pages

    font = _even_font()
    room = pages.FRAME_WIDTH - pages.LABEL_INSET
    assert _text(pages.fit_label("DirectionDown", font, room, pad=True), font) == [
        "Direction", "Down"]
    assert _text(pages.fit_label("DirectionDown", font, room), font) == ["DirectionD", "own"]
    assert _text(pages.fit_label("Wi-Fi Setup", font, room, pad=True), font) == [
        "Wi-Fi", "Setup"]
    # a label that fits draws exactly as before
    assert pages.fit_label("Input2", font, room, pad=True) == pages.fit_label(
        "Input2", font, room)


def test_off_s_help_with_no_device_to_ask_about_says_there_is_nothing_to_do():
    from afterglow.backends.harmony_800 import importing

    def texts(project):
        image = importing.Image(generate.build(project)["image"])
        return {item["text"] for screen in image.screens for slot in screen["slots"]
                for item in image.page_text(slot["program_offset"])}

    screen = {"id": "s", "label": "Screen", "type": "Projector",
              "signals": {"Menu": _nec(6, 1)}}
    def says_nothing_to_do(project):     # a glyph the reader cannot name reads as ?
        return any("Nothing to do" in text for text in texts(project))

    assert says_nothing_to_do({"devices": [screen], "activities": [
        {"id": "1", "label": "Watch", "type": "VirtualTelevisionN", "control": "s"}]})
    # WATCHING names no power commands, so it has nothing to ask either; a TV with a
    # power off command is asked about instead
    assert says_nothing_to_do(WATCHING)
    tv = {**WATCHING["devices"][0], "power_on_cmd": "PowerOn", "power_off_cmd": "PowerOff"}
    assert not says_nothing_to_do({**WATCHING, "devices": [tv, WATCHING["devices"][1]]})


def test_an_activity_s_page_arrows_take_the_direction_pad():
    """The 800's Page up and down keys are UpArrow and DownArrow; where the control device
    has no arrows of its own they send its DirectionUp and DirectionDown, as every
    activity of Logitech's One compiles binds them."""
    from afterglow.backends.harmony_800 import activities, devices, keys

    player = {"id": "p", "label": "Player", "type": "DvdCd", "signals": {
        name: _nec(7, n) for n, name in enumerate(["DirectionUp", "DirectionDown", "Play"])},
        "commands": [[name, name, "", "", name]
                     for name in ("DirectionUp", "DirectionDown", "Play")]}
    project = {"devices": [player], "activities": [
        {"id": "1", "label": "Watch", "type": "VirtualDvd", "control": "p"}]}
    bound = activities.plan(project, devices.lowered_devices(project))["activities"][0]["keys"]
    assert bound[keys.by_name("UpArrow")] == bound[keys.by_name("DirectionUp")]
    assert bound[keys.by_name("DownArrow")] == bound[keys.by_name("DirectionDown")]


def test_the_welcome_tour_follows_the_remote_assistant_once_after_a_write():
    """As Logitech's One (Danny Bloe's harmony-explorations): after the Remote Assistant's
    welcome and its devices-off note, the Tutorial's first page opens, on a Welcome_2
    variable the image starts at 0; `welcome: "never"` starts it at 1. Under emulation
    the first build opened "Welcome to your Harmony 800" after the second OK and the
    "never" build went back to Activities."""
    first = generate.build(WATCHING)["image"]
    never = generate.build({**WATCHING, "settings": {"welcome": "never"}})["image"]
    assert gsgd.validate(first)["ok"] and gsgd.validate(never)["ok"]
    assert b"Welcome_2" in first and b"Welcome_2" in never
    assert len(_screens(first)) == len(_screens(never))


def test_the_app_can_tell_one_of_our_builds_by_its_mark():
    """backend.afterglow_built, asked before a write to decide the welcome tour: our
    builds carry the mark; an image without it - Logitech's, the factory's - or nothing
    readable is not ours."""
    image = generate.build(WATCHING)["image"]
    assert backend.afterglow_built(image) is True
    unsigned = bytearray(image)
    at = unsigned.rindex(b"AGLW")
    unsigned[at:at + 4] = b"\0\0\0\0"
    assert backend.afterglow_built(bytes(unsigned)) is False
    assert backend.afterglow_built(b"") is False
    assert backend.afterglow_built(b"GSGD" + bytes(200)) is False


def test_a_build_in_cyrillic_reads_back_in_cyrillic():
    """A Cyrillic a, e and o are drawn like Latin ones: the word they are in says which
    script they are read in, every character a translation uses is a shape the reader
    knows, and "OK" does not read as "0K" (labels.py, as the One's). The 800 reads back the
    firmware's own screens' text, which is what this checks."""
    from afterglow.backends.harmony_800 import importing

    image = importing.Image(generate.build({**WATCHING, "settings": {"locale": "bg"}})["image"])
    drawn = {item["text"] for screen in image.screens for slot in screen["slots"]
             for item in image.page_text(slot["program_offset"])}
    # every letter reads (before this, 47 lines had Cyrillic letters it could not name);
    # the reader still takes one stray character before a line, in every language, which
    # reads as "?" and is all `unread` holds
    unread = sorted(line for line in image.text.unread if "?" in line[1:])
    assert not unread, unread
    mixed = [word for line in drawn for word in re.findall(r"\w+", line)
             if re.search("[\u0400-\u04ff]", word) and re.search("[A-Za-z]", word)]
    assert not mixed, mixed
    # a lone Cyrillic e after a Latin word, and a line that mixes both scripts
    assert any(line.endswith("USB \u0435 свързан") for line in drawn)
    assert any(line.endswith("Грешка в PLL") for line in drawn)
    assert any(line.endswith("Няма какво да се направи") for line in drawn)
    assert any(line.endswith("OK") and "0K" not in line for line in drawn)


def test_a_look_alike_is_read_in_the_script_of_its_word():
    from afterglow.backends.harmony_800 import labels

    # the Latin and Cyrillic "o" are one shape: a Cyrillic word keeps a Cyrillic o
    assert labels._in_script("o\u043e", "CYRILLIC") == "\u043e"
    assert labels._in_script("o\u043e", "LATIN") == "o"
    assert labels._scripts(["\u0434", "o\u043e", " ", "o\u043e", "k"]) == [
        "CYRILLIC", "CYRILLIC", "", "LATIN", "LATIN"]


def test_the_activities_key_on_the_menu_goes_to_its_first_page_when_nothing_runs():
    """Logitech's Activities key on the menu switches on CurrentActivityState: a running
    activity's screen, or with none the menu's first page. It used to switch only to a
    running activity, so on the menu's second page with nothing running the key did
    nothing (a tester's report on the One; the 800 had the same code). Under emulation:
    page 2, Activities, page 1; Play Xbox running, its page again."""
    from afterglow.backends.harmony_800 import importing

    acts = [{**WATCHING["activities"][0], "id": str(1001 + n), "label": f"Play {n}"}
            for n in range(4)]                          # four: the menu has two pages
    built = importing.Image(generate.build({**WATCHING, "activities": acts})["image"])
    image, screens = built.payload, _screens(built.payload)
    menu = 40
    # a hard key is answered in the screen's handler list, a touch in its key register
    [(_tag, operand, opcode)] = [row for row in _rows(image, screens[menu]["list"])
                                 if row[0] == 0xC017]
    assert opcode == 0x72
    targets = built.switch_targets(operand >> 8)
    assert targets[len(acts)] == [menu]                  # nothing running: page one
    assert all(targets[value] for value in range(len(acts)))
    # the second page answers the key the same way
    pages = [index for index, screen in enumerate(screens)
             if any(row[0] == 0xC017 and row[1] == operand for row in
                    _rows(image, screen["list"]))]
    assert len(pages) >= 2 and menu in pages


def test_an_opaque_logo_of_other_proportions_shows_no_button_beside_it(tmp_path,
                                                                     monkeypatch):
    """The One's fix (0bc8743) on the 800: a 75x44 logo is 72x42 in the 73x42 box, and
    the column left over showed the button down one side. An opaque logo's own edge
    colour fills the box."""
    from afterglow import imaging, paths
    from afterglow.backends.harmony_800 import assets, bitmap, pictures

    monkeypatch.setattr(paths, "logos_dir", lambda: tmp_path)
    white, black = (255, 255, 255, 255), (0, 0, 0, 255)
    (tmp_path / "wide.png").write_bytes(imaging.encode(
        [[black if 30 <= x < 45 and 15 <= y < 30 else white for x in range(75)]
         for y in range(44)]))
    directory = paths.scaffolds("harmony-800")
    drawn = {}
    role = pictures.favourite_picture(directory, assets.read_manifest(directory), drawn,
                                      "wide.png", 0, [], "test")
    rows = bitmap.decode(drawn[role], 0)["rows"]
    width, height = len(rows[0]), len(rows)
    left = (width - pictures.LOGO_BOX[0]) // 2
    top = (height - pictures.LOGO_BOX[1]) // 2
    box = [row[left:left + pictures.LOGO_BOX[0]]
           for row in rows[top:top + pictures.LOGO_BOX[1]]]
    background = box[0][0]
    for row in box:
        assert row[0] == row[-1] == background          # no button down either side
    assert any(pixel != background for row in box for pixel in row)   # the mark is there


def test_latin1_signs_in_a_name_come_back(tmp_path):
    """The signs a German keyboard types - ° § € µ ² ³ ´ - are drawn by the build and
    read back as themselves, not as "?" (the 650's 60106be, on the 800)."""
    import json

    from afterglow import remotes
    project = json.loads(json.dumps(PROJECT))
    project["devices"][0]["label"] = "TV 20° §3 €5 µ²³ ´"
    (tmp_path / "payload.bin").write_bytes(generate.build(project)["image"])
    [read, *_] = backend.import_project(tmp_path, remotes.get("harmony-800"), {}).project["devices"]
    assert read["label"] == "TV 20° §3 €5 µ²³ ´"


def test_the_translation_template_and_english_catalogue_are_in_step():
    """locale/harmony-800.pot is written from the catalogue (tools/harmony_800_pot.py),
    as the One's, 650's and 5xx's are, and checked alike: a word changed without
    rewriting it leaves translators a stale template."""
    from afterglow.backends.harmony_800 import catalogue
    pot = catalogue.LOCALE_DIR / f"{catalogue.DOMAIN}.pot"
    assert sorted(catalogue.LOCALE_DIR.glob("*.pot")) == [pot]
    assert pot.read_text("utf-8") == catalogue.template()
    shipped = (catalogue.LOCALE_DIR / "en.po").read_text("utf-8")
    assert catalogue.english_catalogue(shipped) == shipped



def test_a_device_with_no_page_is_built_in_its_command_list_order():
    """As the One's: a device with no page of its own lists its buttons in the order of
    its command list, while its commands' numbers stay in name order."""
    import copy
    from afterglow.backends.harmony_800 import devices, hub
    project = copy.deepcopy(PROJECT)
    names = ["Netflix", "Menu", "Exit", "InputNext", "Select", "PowerToggle"]
    project["devices"][0]["commands"] = [[name, name, "", "", None] for name in names]
    lowered = devices.lowered_devices(project)
    ids = [command["name"] for command in lowered[0]["commands"]]
    assert ids == sorted(ids)
    frames = type("Frames", (), {"buttons": ["f"] * 6})()
    pages = hub.device_pages(lowered, frames, {"f"}, {})[0]
    shown = [button["name"] for page in pages for button in page if button]
    # the ones it lists in its order, then those it does not list, by name
    listed = [name for name in names if name in shown]
    assert len(listed) > 2 and listed != sorted(listed)
    assert shown == listed + sorted(name for name in shown if name not in names)
    assert gsgd.validate(generate.build(project)["image"])["ok"]



def test_a_built_800_reads_back_and_builds_its_pages_in_the_same_order(tmp_path):
    """An 800 reads back the project it was built from, so a device's page - saved or
    not - is laid out again in the same order."""
    import copy
    from afterglow import importer
    from afterglow.backends.harmony_800 import devices, hub
    project = copy.deepcopy(PROJECT)
    project["devices"][0]["commands"] = [[name, name, "", "", None] for name in (
        "Netflix", "Menu", "Exit", "InputNext", "Select", "PowerToggle")]
    project["devices"][1]["screen_buttons"] = [["Play", "Play"], ["PowerToggle", "Power"]]
    path = backend.configuration_file(generate.build(project)["image"], tmp_path / "x.EZHex")
    again = importer.import_file(path).project
    frames = type("Frames", (), {"buttons": ["f"] * 6})()

    def pages(of):
        laid = hub.device_pages(devices.lowered_devices(of), frames, {"f"}, {})
        return {index: [[button and (button["name"], button.get("label")) for button in page]
                        for page in device] for index, device in laid.items()}
    assert pages(again) == pages(project)
    assert pages(project)[0][0][0][0] == "Netflix"


def test_keypads_keep_their_pages_device_list_and_physical_keys():
    """Follow both 123 round trips in the generated image, including a real key binding
    and a blocked key that must not fall through to the activity."""
    from copy import deepcopy
    from afterglow.backends.harmony_800 import keys

    project = deepcopy(WATCHING)
    tv = project["devices"][0]
    tv["signals"]["VolumeUp"] = _nec(4, 17)
    tv["commands"].append(["VolumeUp", "Volume Up", "", "", "VolumeUp"])
    image = generate.build(project)["image"]
    objects, screens = _objects(image), _screens(image)

    def bindings(which):
        return [{tag: (operand, opcode) for tag, operand, opcode in _rows(image, s[which])}
                for s in screens]

    hard, touch = bindings("list"), bindings("keys")

    def enters(row):
        return _entered(image, *row, objects)

    # Both keypads have all ten digits and a 123 binding back to their page.
    numbers = 0xC000 | keys.NUMBERS
    back, devices = 0xC02B, 0xC02C
    digits = {0xC030 + slot for slot in (*range(9), 10)}
    pads = [i for i in range(40, len(screens)) if digits <= touch[i].keys() and numbers in hard[i]]
    assert len(pads) == 2
    volume = 0xC000 | keys.SCANS["VolumeUp"]
    [activity] = [i for i in pads if volume not in hard[i]]
    [device] = [i for i in pads if volume in hard[i]]
    for pad in pads:
        [page] = enters(hard[pad][numbers])
        assert enters(touch[pad][back]) == {page}
        if pad == activity:
            [menu] = enters(touch[page][devices])
            assert enters(touch[pad][devices]) == {menu}
        else:
            assert enters(hard[page][numbers]) == {pad}
            # Both screens use the same state-dependent Devices switch.
            assert objects[touch[pad][devices][0]] == objects[touch[page][devices][0]]
            for name in keys.COMMAND_KEYS:
                tag = 0xC000 | keys.SCANS[name]
                assert hard[pad][tag] == hard[page][tag]
    assert hard[device][volume][1] == lists.OBJECT
    assert hard[device][0xC000 | keys.SCANS["VolumeDown"]] == (0, 0)
