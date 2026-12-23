"""A Harmony 688, 676 or 670 configuration read back as a project (backends/harmony_688/
importing.py): one of ours builds again byte for byte, and Logitech's read as the devices
and activities they show.

The Logitech configurations are in configs/688/, which is not in the repository: those
tests skip without them.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from afterglow import ir_signal, project_devices
from afterglow.backends.harmony_688 import generate, importing, infrared, keys, reading
from afterglow.problems import Problem
from conftest import CONFIGS_688
from test_harmony_688_generate import BUILT, receiver, television, watching
from test_harmony_688_keypads import payload, skin

needs_configs = pytest.mark.skipif(not CONFIGS_688,
                                   reason="no Harmony 688 configurations in configs/688")


def project():
    tv = television()
    tv["commands"].append(["PictureMode", "PictureMode", "00", "", None])
    tv["signals"]["PictureMode"] = ir_signal.protocol_signal(
        "samsung32", {"address": 7, "command": 40}, name="PictureMode")
    activity = {**watching(), "soft_buttons": [["Sleep", "1", "Sleep"]],
                "image_buttons": [["BNT 1", "macro", [["command", "1", "2"],
                                                      ["command", "1", "6"]]]],
                "layouts": {"sound": {"hard_macros": {"Select": [["command", "3", "Mute"]]}}}}
    listen = {"label": "Listen", "type": "VirtualMusicServer", "display": "3",
              "control": "3", "volume": "3", "power_on_devices": ["3"],
              "enter": [["input", "3", "Cd"], ["delay", "3", 1500],
                        ["command", "3", "VolumeUp"]]}
    return [tv, receiver()], [activity, listen]


def rebuilt(built: bytes, keypad: keys.Keypad) -> bytes:
    read, notes = importing.read_project(built, keypad)
    assert notes == []
    for device in read["devices"]:
        project_devices.validate(device)
    seconds, minutes, hours, day, month, year = reading.read(built).clock
    when = datetime(2000 + year, month + 1, day + 1, hours, minutes, seconds)
    from afterglow.backends.harmony_688 import backend
    return generate.platform(when, read["devices"], activities=read["activities"],
                             keypad=keypad, **backend.build_options(read["settings"]))


@pytest.mark.parametrize("keypad", keys.KEYPADS.values(), ids=lambda k: k.name)
@pytest.mark.parametrize("welcome", [False, True], ids=["plain", "welcome"])
def test_one_of_our_configurations_reads_back_to_a_project_that_builds_it_again(
        keypad, welcome):
    devices, activities = project()
    built = generate.platform(BUILT, devices, activities=activities, keypad=keypad,
                              backlight=30, backlight_keys=generate.FLOW_KEYS,
                              welcome=welcome)
    assert rebuilt(built, keypad) == built


@pytest.fixture(scope="module")
def read_back():
    devices, activities = project()
    built = generate.platform(BUILT, devices, activities=activities, welcome=True)
    return importing.read_project(built)[0]


def test_a_command_on_a_key_is_named_by_the_key_map_picture_that_says_what_it_sends(
        read_back):
    tv = read_back["devices"][0]
    keyed = {row[0]: row[4] for row in tv["commands"] if row[4]}
    # "Mute" is the command's name; the key it is on is VolumeMute
    assert keyed["Mute"] == "VolumeMute" and keyed["0"] == "Number0"
    assert tv["label"] == "Television" and tv["power_on_cmd"] == "PowerOn"
    assert tv["power_delay"] == 5000 and tv["press_interkey"] == 200


def test_an_input_is_named_as_the_activitys_help_asks_after_it(read_back):
    tv, amp = read_back["devices"]
    # an input no activity asks after is named as its command is
    assert tv["inputs"] == [["InputHdmi1", "InputHdmi1"], ["Tv", "InputTv"]]
    assert amp["inputs"] == [["Cd", "InputCd"], ["Dvd", "InputDvd"]]
    # neither has a type, so both have Sound and Picture pages, as a build gives them
    assert "layouts" not in amp and "layouts" not in tv


def test_an_activity_comes_back_with_its_devices_inputs_keys_buttons_and_layouts(read_back):
    # the devices are numbered as the Devices list shows them: the receiver is 2
    watch, listen = read_back["activities"]
    assert watch["type"] == "VirtualTelevisionN" and listen["type"] == "VirtualMusicServer"
    assert watch["power_on_devices"] == ["1", "2"]
    assert watch["enter"] == [["input", "2", "Dvd"], ["input", "1", "Tv"]]
    assert watch["hard_macros"] == {"NumberEnter": [["command", "1", "Sleep"]]}
    assert watch["soft_buttons"] == [["Sleep", "1", "Sleep"]]
    assert watch["image_buttons"] == [["BNT 1", "macro", [["command", "1", "2"],
                                                          ["command", "1", "6"]], None]]
    assert watch["layouts"]["sound"]["hard_macros"] == {"Select": [["command", "2", "Mute"]]}
    assert listen["enter"] == [["input", "2", "Cd"], ["delay", "2", 1500],
                               ["command", "2", "VolumeUp"]]
    assert read_back["settings"]["welcome"] == "always"


def test_a_signal_comes_back_as_its_protocol_when_that_renders_it_again(read_back):
    signal = read_back["devices"][0]["signals"]["VolumeUp"]
    assert signal["kind"] == "protocol" and signal["protocol"] == "samsung32"
    assert signal["parameters"] == {"address": 7, "command": 0}


def test_a_recording_keeps_the_frame_it_repeats_while_held():
    press, repeat = [9000, -4500, 560, -40000], [9000, -2250, 560, -96000]
    recording = ir_signal.waveform(press + repeat, carrier_hz=38000,
                                   sections={"intro_pulses": 4, "repeat_pulses": 4})
    lowered = infrared.lower(recording)
    assert lowered.hold is not None
    stored = reading.Signal(lowered.flag, lowered.period, lowered.period // 2,
                            [int.from_bytes(lowered.press[i:i + 2], "little")
                             for i in range(0, len(lowered.press) - 2, 2)],
                            [int.from_bytes(lowered.hold[i:i + 2], "little")
                             for i in range(0, len(lowered.hold) - 2, 2)])
    back = importing.portable(stored, "x", library={})
    assert back["pulses_us"] == press + repeat and back["sections"] == recording["sections"]


def test_logitechs_I_and_l_are_one_glyph_told_apart_by_the_letter_before():
    font = {ord("I"): b"\x7f", ord("l"): b"\x7f", ord("D"): b"\x7f\x41\x3e",
            ord("a"): b"\x20\x54\x78", ord("y"): b"\x0c\x50\x3c", ord(" "): b"\0\0"}

    def drawn(glyphs):
        row = []
        for glyph in glyphs:
            row += list(glyph) + [0]
        return [row + [0] * 4] + [[0] * (len(row) + 4)] * 5

    shared = font[ord("I")]
    assert reading.text_in(drawn([font[ord("D")], font[ord("a")], shared, font[ord("y")]]),
                           0, font) == "Daly"
    assert reading.text_in(drawn([shared, font[ord("a")]]), 0, font) == "Ia"


@needs_configs
@pytest.mark.parametrize("name", CONFIGS_688, ids=lambda name: Path(name).stem)
def test_a_logitech_configuration_reads_as_the_devices_and_activities_it_shows(name):
    keypad = keys.SKINS[skin(name)]
    read, _notes = importing.read_project(payload(name), keypad)
    assert read["devices"]
    for device in read["devices"]:
        project_devices.validate(device)
        keyed = [row for row in device["commands"] if row[4]]
        assert keyed and all(not row[0].endswith("?") for row in device["commands"])
    # and it builds for the remote it came off
    generate.platform(BUILT, read["devices"], activities=read["activities"], keypad=keypad)


def test_a_command_from_logitechs_database_is_one_the_remote_can_send():
    """The database lookup asks the backend whether each command can be sent."""
    from afterglow import remotes
    from afterglow.backends.harmony_688 import backend
    profile = remotes.get("harmony-688")
    sony = {"schema": "afterglow-ir-signal/1", "kind": "protocol", "protocol": "sony12",
            "parameters": {"code": 1872}}
    assert backend.capability(sony, profile)["supported"]
    opaque = {"schema": "afterglow-ir-signal/1", "kind": "backend-opaque",
              "backend": "harmony-pk", "payload_hex": "00"}
    assert not backend.capability(opaque, profile)["supported"]


H659 = [name for name in CONFIGS_688 if skin(name) == 9]


@pytest.mark.skipif(not H659, reason="no Harmony 659 configuration in configs/688")
def test_a_659s_media_list_reads_as_channel_favourites_and_builds_back():
    """The 659's Media list (screen type 10) picks a channel by setting a variable whose
    handler sets the channel, whose handler dials it through a digit table; its activity
    keys are its own, a recorder's activity on Watch a Movie."""
    read, _notes = importing.read_project(payload(H659[0]), keys.H659)
    by_name = {activity["label"]: activity for activity in read["activities"]}
    assert by_name["Watch TV"]["image_buttons"] == [["CBC", "channel", "4", None],
                                                   ["TVO", "channel", "24", None]]
    assert by_name["Watch TV"]["type"] == "VirtualTelevisionN"
    assert by_name["Watch PVR"]["type"] == "VirtualPvr"
    assert by_name["Listen to Radio"]["type"] == "VirtualMusicServer"
    # a macro on a page stays one of its buttons, in its place: the 659 lists its
    # favorites on Media, so nothing on a page is one
    assert by_name["Surround TV"]["soft_buttons"][2:] == [
        {"label": "Cable", "macro": [["command", "1", "Input 2"], ["command", "5", "2"]]},
        {"label": "HDTV", "macro": [["command", "1", "Input 1"], ["command", "5", "TV"]]}]
    assert "image_buttons" not in by_name["Surround TV"]
    assert [b if isinstance(b, list) else b["label"]
            for b in by_name["Watch a DVD"]["soft_buttons"]][4:6] == ["SndOnly",
                                                                      ["USB", "3", "USB"]]
    built = generate.platform(BUILT, read["devices"], activities=read["activities"],
                              keypad=keys.H659)
    again, notes = importing.read_project(built, keys.H659)
    assert notes == []
    for before, after in zip(read["activities"], again["activities"]):
        # a key a layout leaves empty stays empty: Surround TV's Select on its Picture page
        assert before.get("layouts") == after.get("layouts")
        assert set(before["bound_keys"]) == set(after["bound_keys"])


@pytest.mark.parametrize("keypad", [keys.H670, keys.H688], ids=lambda k: k.name)
def test_a_command_named_with_look_alike_letters_reads_back_under_its_own_name(keypad):
    """Our face draws O and 0 alike, I and l, and Latin letters and their Cyrillic twins:
    a key map's "OK" was read "0K", so a command named OK on the OK key came back as
    Select. The characters beside a shape tell which it is."""
    tv = television()
    extra = {"OK": "Select", "Play": "Play", "TV 0": "ChannelUp", "Info": "Info"}
    for n, (name, key) in enumerate(extra.items()):
        tv["commands"].append([name, name, "00", "", key])
        tv["signals"][name] = ir_signal.protocol_signal(
            "samsung32", {"address": 7, "command": 40 + n}, name=name)
    read, _notes = importing.read_project(
        generate.platform(BUILT, [tv], keypad=keypad), keypad)
    named = {row[4]: row[0] for row in read["devices"][0]["commands"] if row[4]}
    assert {key: named[key] for key in extra.values()} == {v: k for k, v in extra.items()}


def test_look_alike_shapes_are_told_apart_by_their_neighbours():
    read = [["0", "O"], ["K", "К"]]
    assert reading._told_apart(read) == "OK"
    assert reading._told_apart([["1"], ["0", "O"]]) == "10"
    assert reading._told_apart([["P", "Р"], ["I", "l"], ["a", "а"], ["y", "у"]]) == "Play"
    assert reading._told_apart([["I", "l"], ["R"]]) == "IR"
    assert reading._told_apart([["P"], ["I", "l"], ["P"]]) == "PIP"


@pytest.mark.parametrize("keypad", [keys.H688, keys.H659], ids=lambda k: k.name)
def test_a_sub_channel_favourite_reads_back_as_its_channel(keypad):
    """"9.1" is built as the device's 9, its "." command and 1: it reads back as the
    channel, not a macro of three commands."""
    tv = television()
    tv["commands"].append([".", ".", "00", "", None])
    tv["signals"]["."] = ir_signal.protocol_signal(
        "samsung32", {"address": 7, "command": 60}, name=".")
    activity = {**watching(), "hard_macros": {},
                "channels": [["PBS", "9.1", None], ["NBC", "4", None]]}
    read, notes = importing.read_project(
        generate.platform(BUILT, [tv, receiver()], activities=[activity], keypad=keypad),
        keypad)
    assert notes == []
    assert read["activities"][0]["image_buttons"] == [["PBS", "channel", "9.1", None],
                                                      ["NBC", "channel", "4", None]]


def test_a_device_page_arranged_on_its_screen_page_builds_and_reads_back_as_arranged():
    """The Screen page's buttons, in its order and under its texts: a command a key sends
    shown too, one shown twice, a gap closed up as a list has none. An import keeps the
    page as it was; a command only the page shows is named by its text, as on Logitech's,
    and the project builds the same configuration again."""
    tv = television()
    tv["screen_buttons"] = [["Sleep", "Timer"], None, ["Mute", ""], ["PowerOn", "On"],
                            ["Sleep", "Timer 2"]]
    built = generate.platform(BUILT, [tv, receiver()])
    read, notes = importing.read_project(built)
    assert notes == []
    assert read["devices"][0]["screen_buttons"] == [
        ["Timer", "Timer"], ["Mute", "Mute"], ["On", "On"], ["Timer", "Timer 2"]]
    assert rebuilt(built, keys.H688) == built


def test_a_devices_own_sound_and_picture_rows_build_and_read_back_row_for_row():
    """A device keeping its own Sound and Picture rows (layout_buttons) is built with
    them, a command no other page sends included, and an import reads them back as laid
    out, naming that command by its row; the project builds the same again."""
    from afterglow import ir_signal
    tv = television()
    tv["commands"].append(["Cinema", "Cinema", "00", "", None])
    tv["signals"]["Cinema"] = ir_signal.protocol_signal(
        "samsung32", {"address": 7, "command": 60}, name="Cinema")
    tv["screen_buttons"] = [["Sleep", ""]]
    tv["layout_buttons"] = {"sound": [["Hall", "Cinema"], ["Mute", "Mute"]], "picture": []}
    built = generate.platform(BUILT, [tv, receiver()])
    read, notes = importing.read_project(built)
    assert notes == []
    device = read["devices"][0]
    assert device["layout_buttons"] == {"sound": [["Hall", "Hall"], ["Mute", "Mute"]],
                                        "picture": []}
    assert device["signals"]["Hall"]["protocol"] == "samsung32"
    assert device["signals"]["Hall"]["parameters"]["command"] == 60
    assert rebuilt(built, keys.H688) == built


@needs_configs
@pytest.mark.parametrize("name", CONFIGS_688, ids=lambda name: Path(name).stem)
def test_a_logitech_devices_sound_and_picture_pages_come_back_row_for_row(name):
    """Logitech gave each device's Sound and Picture pages rows of their own (the 659's
    receiver: Straight, Hall, Jazz...); an import keeps them, under the commands they
    send, and a build of it gives them back row for row."""
    keypad = keys.SKINS[skin(name)]
    read, _notes = importing.read_project(payload(name), keypad)
    assert any("layout_buttons" in device for device in read["devices"])
    built = generate.platform(BUILT, read["devices"], activities=read["activities"],
                              keypad=keypad)
    again, _notes = importing.read_project(built, keypad)
    for first, second in zip(read["devices"], again["devices"], strict=True):
        assert second.get("layout_buttons") == first.get("layout_buttons")
        for rows in (first.get("layout_buttons") or {}).values():
            for _label, command in rows:
                assert second["signals"][command] == first["signals"][command]


@needs_configs
def test_the_659s_receiver_names_the_sound_modes_only_its_sound_page_sends():
    """They came in as "Signal 3" to "Signal 13", and a build left its Sound page empty."""
    name = next((n for n in CONFIGS_688 if Path(n).stem == "h659-2026"), None)
    if name is None:
        pytest.skip("no h659-2026 configuration")
    read, _notes = importing.read_project(payload(name), keys.SKINS[skin(name)])
    receiver_ = next(d for d in read["devices"] if d["label"] == "AV Receiver")
    sound = receiver_["layout_buttons"]["sound"]
    assert [label for label, _command in sound][:5] == [
        "SurMode", "Straight", "Pure", "Stereo", "Hall"]
    assert not any(row[0].startswith("Signal ") for row in receiver_["commands"]
                   if any(row[0] == command for _label, command in sound))


def test_keys_that_sent_other_commands_on_a_mode_page_are_named():
    """A build gives a Sound or Picture page the device page's keys."""
    keypad = keys.H688
    devices, activities = project()
    config = reading.read(generate.platform(BUILT, devices, activities=activities,
                                            keypad=keypad))
    importer = importing.Importer(config, keypad)
    label, number = importer._device_rows()[0]
    page = config.screens[number]
    sound = config.screens[importer.program.shown(page.keys[keypad.sound])]
    code = {name: code for code, _button, name in keypad.device_keys}
    one, other = [name for name in code
                  if len(importer._sends(sound.keys.get(code[name], (0, 0)))) == 1][:2]
    sound.keys[code[one]] = sound.keys[code[other]]
    devices = importer.devices()
    said, = importer.notes
    button = next(button for _c, button, name in keypad.device_keys if name == one)
    assert said.startswith(f"{label!r}: these keys sent other commands on its Sound page")
    assert f": {button} (" in said and said.isascii()
    assert importer.signal_name[(0, importer._sends(sound.keys[code[one]])[0][2])] in \
        [row[0] for row in devices[0]["commands"]]


@pytest.mark.parametrize("name, told", [
    ("h659-2026.ezhex", {"Sound": ("Up (", "Down (")}),
    ("h676-2026.ezhex", {"Sound": ("OK (",), "Picture": ("OK (",)}),
])
def test_logitechs_mode_pages_with_keys_of_their_own_are_noted(name, told):
    name = f"configs/688/{name}"
    if name not in CONFIGS_688:
        pytest.skip(f"no {name}")
    _project, notes = importing.read_project(payload(name), keys.SKINS[skin(name)])
    notes = [note for note in notes if "these keys sent other commands" in note]
    for page, buttons in told.items():
        note = next(note for note in notes if f"on its {page} page" in note)
        assert all(button in note for button in buttons)
        assert note.count(" (") == len(buttons)


def test_a_configuration_without_devices_is_refused_in_plain_words():
    with pytest.raises(Problem, match="holds no devices, so there is nothing to import"):
        importing.read_project(generate.platform(BUILT, []), keys.H688)


def test_a_device_with_no_page_of_its_own_shows_each_command_no_key_sends():
    read, _notes = importing.read_project(generate.platform(BUILT, [television()]))
    assert [name for name, _text in read["devices"][0]["screen_buttons"]] == \
        ["PowerOn", "PowerOff", "InputHdmi1", "InputTv", "Sleep"]


def _device(n, label, interkey, **more):
    names = {"Play": "Play", "Pause": "Pause", "Stop": "Stop"}
    return {"schema": "afterglow-project-device/1", "id": str(n), "label": label,
            "commands": [[name, name, "00", "", key] for name, key in names.items()],
            "signals": {name: ir_signal.protocol_signal(
                "nec1", {"address": 10 + n, "command": c}, name=name)
                for c, name in enumerate(names)},
            "press_interkey": interkey, **more}


def _key_waits(built: bytes) -> dict[int, set]:
    """{bank: the waits its key routines end with, None for none}."""
    out: dict[int, set] = {}
    for body in reading.read(built).routines:
        if body and body[0][0] == generate.IR_PRESS and (
                len(body) == 1 or (len(body) == 2 and body[1][0] == generate.IR_END)):
            wait = body[1][1] & 0xFF if len(body) == 2 else None
            out.setdefault(body[0][1] >> 8, set()).add(wait)
    return out


def test_a_key_waits_its_devices_gap_up_to_half_a_second_as_logitechs_did():
    """A key's command waits its device's gap between keys; a gap over half a second
    (Logitech's 1 s and 10 s devices) sends keys with no wait; no gap is a tenth. Each
    comes back from the build, and the build of what came back is the same."""
    devices = [_device(1, "PVR", 200), _device(2, "Box", None),
               _device(3, "Mini System", 10000, power_cmd="Stop", power_delay=10000),
               _device(4, "Slow", 2000)]
    built = generate.platform(BUILT, devices)
    waits = _key_waits(built)
    assert waits[0] == {2} and waits[1] == {1} and waits[3] == {None}
    assert None in waits[2] and 100 in waits[2]       # keys bare; its power off waits 10 s
    read, notes = importing.read_project(built)
    assert notes == []
    delays = [device.get("press_interkey") for device in read["devices"]]
    # a gap over half a second sent in no sequence is in no wait: it comes back as the
    # shortest Logitech sent keys bare with, which builds the same
    assert delays == [200, None, 10000, generate.BARE_KEY_GAP * 100]
    assert generate.platform(BUILT, read["devices"]) == built


@needs_configs
@pytest.mark.parametrize("name", CONFIGS_688, ids=lambda name: Path(name).stem)
def test_a_logitech_configuration_keeps_its_devices_delays_through_a_build(name):
    """The 620's PVR (200 ms, on its keys alone) lost its gap in a build of its import."""
    keypad = keys.SKINS[skin(name)]
    read, _notes = importing.read_project(payload(name), keypad)
    built = generate.platform(BUILT, read["devices"], activities=read["activities"],
                              keypad=keypad)
    again, _notes = importing.read_project(built, keypad)
    delays = [(d.get("press_interkey"), d.get("power_delay")) for d in read["devices"]]
    assert [(d.get("press_interkey"), d.get("power_delay"))
            for d in again["devices"]] == delays
    assert generate.platform(BUILT, again["devices"], activities=again["activities"],
                             keypad=keypad) == built


def test_a_long_macro_chained_over_many_routines_reads_back():
    """A 200-step macro is 13 routines, each calling the next: the import took more
    than 16 calls deep for a routine calling itself."""
    tv = television()
    steps = [["command", "1", str(k % 10)] for k in range(200)]
    activity = {**watching(), "image_buttons": [["Long", "macro", steps]],
                "enter": steps[:100]}
    built = generate.platform(BUILT, [tv, receiver()], activities=[activity])
    read, notes = importing.read_project(built)
    assert notes == []
    macro = next(button for button in read["activities"][0]["image_buttons"]
                 if button[0] == "Long")
    assert [step[2] for step in macro[2]] == [step[2] for step in steps]
    assert generate.platform(BUILT, read["devices"], activities=read["activities"]) == built


def test_a_toggle_and_what_an_activity_or_off_leaves_alone_come_back():
    """A device switched by one command both ways reads back as its power_cmd; a device
    an activity leaves as it is, as power_leave_devices; an Off that leaves one on, as
    power_off_all - and each builds the same again. A page routing only volume keys is
    controlled by the volume device."""
    tv, amp = television(), receiver()
    listening = {"label": "Listen", "type": "VirtualMusicServer", "volume": "3",
                 "control": "3", "power_on_devices": ["3"], "power_leave_devices": ["1"]}
    project = {"devices": [tv, amp], "activities": [watching(), listening],
               "power_off_all": ["3"]}
    built = generate.platform(BUILT, project["devices"], activities=project["activities"],
                              off_all=project["power_off_all"])
    read, _notes = importing.read_project(built)
    by_label = {device["label"]: device for device in read["devices"]}
    assert by_label["Receiver"]["power_cmd"] == "PowerToggle"
    assert "power_on_cmd" not in by_label["Receiver"]
    ids = {device["label"]: device["id"] for device in read["devices"]}
    listen = next(a for a in read["activities"] if a["label"] == "Listen")
    assert listen["power_leave_devices"] == [ids[tv["label"]]]
    assert listen["control"] == listen["volume"] == ids["Receiver"]
    assert "power_leave_devices" not in read["activities"][0]
    assert read["power_off_all"] == [ids["Receiver"]]
    again = generate.platform(BUILT, read["devices"], activities=read["activities"],
                              off_all=read["power_off_all"])
    assert again == built
    # without a list, Off switches off every device with power, and none is written
    plain, _notes = importing.read_project(generate.platform(BUILT, [tv, amp],
                                                             activities=[watching()]))
    assert "power_off_all" not in plain


def _exit_of(built: bytes, activity: int = 0):
    config = reading.read(built)
    return config, config.modes[generate.FIRST_ACTIVITY_MODE + activity][generate.EXIT]


def test_a_command_on_leaving_goes_on_the_exit_event_and_comes_back():
    """One command sent as an activity is left is the mode's exit event calling that
    command's send routine - what Logitech's 620 and 659 do there, and what a 688 ran on
    every way out of an activity (its key, Off, the Activities list). It reads back as
    the activity's leave step and builds the same again."""
    skipped: list[str] = []
    leaving = dict(watching(), leave=[["command", "1", "Sleep"]])
    built = generate.platform(BUILT, [television(), receiver()], activities=[leaving],
                              skipped=skipped)
    assert not [line for line in skipped if "leaving" in line]
    config, exit_ = _exit_of(built)
    assert exit_[0] == generate.CALL
    program = importing.Program(config)
    assert [step[0] for step in program.steps(exit_)] == ["send"]
    read, _notes = importing.read_project(built)
    assert read["activities"][0]["leave"] == [["command", read["devices"][0]["id"], "Sleep"]]
    assert generate.platform(BUILT, read["devices"], activities=read["activities"]) == built
    # an activity with nothing to send on leaving keeps an empty exit event
    plain = generate.platform(BUILT, [television(), receiver()], activities=[watching()])
    assert _exit_of(plain)[1] == (0, 0)
    assert "leave" not in importing.read_project(plain)[0]["activities"][0]


def test_steps_on_leaving_beyond_one_command_are_noted_as_left_out():
    """Only one IR command on leaving was seen in Logitech's files and tried on a 688: a
    delay, an input or a second command is left out with a note, not written on a guess."""
    skipped: list[str] = []
    leaving = dict(watching(), leave=[["command", "1", "Sleep"], ["delay", "1", 500],
                                      ["input", "3", "Cd"]])
    built = generate.platform(BUILT, [television(), receiver()], activities=[leaving],
                              skipped=skipped)
    assert any("on leaving it sends only 'Television' 'Sleep'; the other 2 steps are left "
               "out" in line
               for line in skipped)
    read, _notes = importing.read_project(built)
    assert [step[2] for step in read["activities"][0]["leave"]] == ["Sleep"]
    skipped = []
    only_input = dict(watching(), leave=[["input", "3", "Cd"]])
    built = generate.platform(BUILT, [television(), receiver()], activities=[only_input],
                              skipped=skipped)
    assert any("its steps on leaving are left out" in line for line in skipped)
    assert _exit_of(built)[1] == (0, 0)


def test_a_command_on_leaving_an_activity_with_typed_channels_also_stops_the_entry():
    """An activity whose favourites take a typed channel number stops that entry on its
    exit event; a command on leaving joins it there in a routine of its own."""
    tv = television()
    leaving = dict(watching(), channels=[["One", "1", None], ["Two", "22", None]],
                   leave=[["command", "1", "Sleep"]])
    built = generate.platform(BUILT, [tv, receiver()], activities=[leaving])
    config, exit_ = _exit_of(built)
    assert exit_[0] == generate.CALL
    body = config.routines[exit_[1]]
    assert body[0][0] == generate.SET_SETTING and body[0][1] >> 8 == 0xC1
    assert [step[0] for step in importing.Program(config).steps(exit_)] == ["other", "send"]
    read, _notes = importing.read_project(built)
    assert [step[2] for step in read["activities"][0]["leave"]] == ["Sleep"]
    assert generate.platform(BUILT, read["devices"], activities=read["activities"]) == built


H620 = [name for name in CONFIGS_688 if Path(name).stem.startswith("h620")]


@pytest.mark.skipif(not (H620 and H659), reason="no Harmony 620 and 659 configurations")
def test_logitechs_commands_on_leaving_come_in_and_build_back():
    """Logitech's 620 sends Stop on leaving its DVD and CD activities, one by a call and
    one by a bare IR instruction; its 659, on leaving DVD, VCR and CD. Each comes in as
    the activity's leave step and survives a rebuild."""
    for name, keypad, wanted in ((H620[0], keys.SKINS[skin(H620[0])],
                                  {"Watch a DVD", "Listen to CDs"}),
                                 (H659[0], keys.H659,
                                  {"Watch a DVD", "Play VCR", "Listen to CDs"})):
        read, _notes = importing.read_project(payload(name), keypad)
        leaving = {a["label"]: a["leave"] for a in read["activities"] if a.get("leave")}
        assert set(leaving) == wanted
        assert all([step[0] for step in steps] == ["command"] and steps[0][2] == "Stop"
                   for steps in leaving.values())
        skipped: list[str] = []
        built = generate.platform(BUILT, read["devices"], activities=read["activities"],
                                  keypad=keypad, skipped=skipped)
        assert not [line for line in skipped if "leaving" in line]
        again, _notes = importing.read_project(built, keypad)
        assert {a["label"]: a.get("leave") for a in again["activities"] if a.get("leave")} \
            == leaving

def test_an_imported_688_project_names_its_own_remote(tmp_path):
    """A file off a 688 keeps its skin in the project, though it is the profile's
    default, so the window calls the remote "Harmony 688", not the family's name."""
    import contextlib
    import io

    from afterglow import ezhex, importer, remotes
    profile = remotes.get("harmony-688")
    payload = generate.platform(BUILT, [television(), receiver()], activities=[watching()])
    path = tmp_path / "off-a-688.ezhex"
    path.write_bytes(ezhex.header_for_profile(profile, len(payload), ezhex.checksum(payload))
                     + payload)
    with contextlib.redirect_stdout(io.StringIO()):
        project = importer.import_file(str(path)).project
    assert project["settings"]["skin"] == 10
    assert remotes.model_name(profile, project["settings"]["skin"]) == "Harmony 688"


def _buttons_of(built: bytes) -> list:
    read, _notes = importing.read_project(built)
    return read["activities"][0].get("soft_buttons") or []


def test_a_screen_button_running_a_macro_builds_with_its_waits_and_comes_back():
    """A screen button that runs a macro - two commands with a wait between - builds, and
    reads back as the same steps."""
    skipped: list[str] = []
    act = dict(watching(), soft_buttons=[{"label": "Both", "macro": [
        ["command", "1", "Sleep"], ["delay", "1", 500], ["command", "3", "Mute"]]}])
    built = generate.platform(BUILT, [television(), receiver()], activities=[act],
                              skipped=skipped)
    assert not [line for line in skipped if "Both" in line]
    [button] = _buttons_of(built)
    assert button["label"] == "Both"
    assert [step[0] for step in button["macro"]] == ["command", "delay", "command"]


def test_a_screen_button_with_a_channel_step_dials_the_channel():
    """A macro's Channel step stopped the build with "index out of range": the 688 had no
    way to send it, left the button with no steps, and then asked for its first. It is
    dialled the way a channel favourite is."""
    skipped: list[str] = []
    act = dict(watching(), soft_buttons=[{"label": "News", "macro": [["number", "1", "42"]]}])
    built = generate.platform(BUILT, [television(), receiver()], activities=[act],
                              skipped=skipped)
    assert not [line for line in skipped if "News" in line]
    [button] = _buttons_of(built)
    assert [step[2] for step in button["macro"]] == ["4", "2"]


def test_a_screen_button_with_nothing_the_remote_can_send_is_left_off_with_a_note():
    """A button whose every step is one the 688 cannot do, or that has none, is left off
    its page with a note; the build goes on."""
    for macro in ([["state", "1", "power", "on"]], [], [["number", "1", "4.1"]]):
        skipped: list[str] = []
        act = dict(watching(), soft_buttons=[
            {"label": "Odd", "macro": macro},
            {"label": "Fine", "macro": [["command", "1", "Sleep"], ["command", "3", "Mute"]]}])
        built = generate.platform(BUILT, [television(), receiver()], activities=[act],
                                  skipped=skipped)
        assert [button["label"] for button in _buttons_of(built)] == ["Fine"]
        assert any("'Odd': it is left off the screen" in line for line in skipped), macro


def test_a_key_running_a_macro_with_a_channel_and_a_wait_builds():
    skipped: list[str] = []
    act = dict(watching(), hard_macros={"NumberEnter": [
        ["number", "1", "7"], ["delay", "1", 300], ["command", "3", "Mute"]]})
    built = generate.platform(BUILT, [television(), receiver()], activities=[act],
                              skipped=skipped)
    read, _notes = importing.read_project(built)
    steps = read["activities"][0]["hard_macros"]["NumberEnter"]
    assert [step[0] for step in steps] == ["command", "delay", "command"]
