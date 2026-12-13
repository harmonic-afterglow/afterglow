"""The 688's, 676's, 675's, 670's and 659's keypads: each its own codes for the same keys.

The comparisons with Logitech's own configurations run against configs/688/, which is not
in the repository; without it they are skipped.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from afterglow import ezhex
from afterglow.backends.harmony_688 import activities, bmbm, generate, keys
from conftest import CONFIGS_688
from test_harmony_688_generate import BUILT, key_table, modes, television, watching, receiver

ROOT = Path(__file__).resolve().parents[1]


def platform_keys(keypad):
    return {*keypad.screen_keys, keypad.off, keypad.more, keypad.activities, keypad.help,
            keypad.devices}


@pytest.mark.parametrize("keypad", keys.KEYPADS.values(), ids=lambda k: k.name)
def test_every_key_of_a_keypad_raises_a_code_of_its_own(keypad):
    codes = [code for code, _b, _k in keypad.device_keys]
    activity = [code for code, _types in keypad.activity_keys]
    every = [*codes, *activity, keypad.light,
             *(code for code in (keypad.sound, keypad.picture) if code is not None)]
    assert len(set(every)) == len(every)
    platform = platform_keys(keypad)
    assert len(platform) == 11 and not set(every) & platform
    assert all(0x80 <= code < 0xC0 for code in [*every, *platform])


@pytest.mark.parametrize("keypad", [keys.H676, keys.H675, keys.H670, keys.H659],
                         ids=lambda k: k.name)
def test_a_configuration_for_a_670_675_676_or_659_uses_its_keypad(keypad):
    layout = bmbm.read(generate.platform(BUILT, [television(), receiver()],
                                         activities=[watching()], keypad=keypad))
    mode = modes(layout)
    assert mode[0][keypad.light] == (generate.SUB, generate.BACKLIGHT << 8 | 0x80)
    assert mode[0][keypad.light + generate.HELD] == (generate.SUB, generate.BACKLIGHT << 8 | 30)
    assert keys.H688.light not in mode[0]
    watch_tv = next(code for code, types in keypad.activity_keys
                    if "VirtualTelevisionN" in types)
    assert mode[0][watch_tv] == (generate.SUB, generate.MODE << 8 | 4)
    # the platform keys are this keypad's: Off, the screen keys, Help and Devices
    assert mode[0][keypad.off] == (generate.SUB, generate.MODE << 8 | generate.OFF_MODE)
    assert {keypad.more, keypad.activities, *keypad.screen_keys} <= mode[0].keys()
    if keypad.off != keys.H688.off:
        assert not {keys.H688.off, *keys.H688.screen_keys} & mode[0].keys()
    assert keypad.devices in mode[generate.OFF_MODE]
    # the television's page: its Mute and Volume Up from this keypad's keys
    page = next(n for n in range(64) if keypad.map in key_table(layout, n)
                and len(key_table(layout, n)) > 2)
    bound = set(key_table(layout, page)) - {keypad.map, keypad.sound, keypad.picture}
    assert keypad.code("VolumeMute") in bound and keypad.code("VolumeUp") in bound
    assert bound <= {code for code, _b, _k in keypad.device_keys}


def payload(name):
    raw = (ROOT / name).read_bytes()
    _header, start, size, _checksum = ezhex._split(raw)
    return raw[start:start + size]


def skin(name):
    header = (ROOT / name).read_bytes()[:2000].decode("latin-1")
    return int(header.split("<SKIN>")[1].split("<")[0])


@pytest.mark.skipif(not CONFIGS_688, reason="no Harmony 688 configurations in configs/688")
@pytest.mark.parametrize("name", CONFIGS_688, ids=lambda name: Path(name).stem)
def test_every_key_logitech_bound_is_on_the_keypad_of_its_skin(name):
    """Every key a Logitech device or activity page runs something from is a key of the
    keypad its skin has, and its Glow key is the keypad's."""
    keypad = keys.SKINS[skin(name)]
    b = payload(name)
    layout = bmbm.read(b)
    on_keypad = {code for code, _b, _k in keypad.device_keys} | {keypad.sound, keypad.picture}
    table = layout.target(5 + 4 * bmbm.SCREENS)
    for number in range(layout.u24(table + 3)):
        at = layout.target(table + 6 + 3 * number)
        if b[at + 2] != generate.PAGE:
            continue
        sent = {code for code, (opcode, _n) in key_table(layout, number).items()
                if opcode == generate.CALL}
        assert sent <= on_keypad, f"screen {number}: {sorted(map(hex, sent - on_keypad))}"
    assert modes(layout)[0][keypad.light] == (generate.SUB, generate.BACKLIGHT << 8 | 0x80)


def test_favourites_are_more_of_the_activitys_screen_buttons():
    """The 688 has no favourites screen: each favourite is an item of the activity's
    page, after its screen buttons, a channel dialling the control device's digits."""
    project = {"devices": [television(), receiver()],
               "activities": [{**watching(),
                               "soft_buttons": [["Sleep", "1", "Sleep"]],
                               "image_buttons": [["BNT 1", "channel", "26", "bnt1.png"],
                                                 ["Off", "command", ["1", "Sleep"], None]],
                               "channel_confirm": ["1", "Sleep"]}]}
    devices = [generate._device_plan(d) for d in project["devices"]]
    page = activities.plan(project, devices)["activities"][0]["page"]
    assert page == [("Sleep", [("send", 0, "Sleep")]),
                    ("BNT 1", [("send", 0, "2"), ("send", 0, "6"), ("send", 0, "Sleep")]),
                    ("Off", [("send", 0, "Sleep")])]
    bmbm.read(generate.platform(BUILT, project["devices"], activities=project["activities"]))


def test_a_channel_is_dialled_as_the_control_devices_numeric_block_says():
    """With no confirm key named, the device's own numeric block - Logitech's, as the
    900 reads it - pads the number and names the key that finishes it."""
    tv = {**television(), "numeric": {"fixed": 3, "finish": {
        "target": "Device", "operation": "SendCommand",
        "params": [["DeviceId", "1"], ["Command", "Sleep"], ["Modifier", "Press"]]}}}
    project = {"devices": [tv, receiver()],
               "activities": [{**watching(),
                               "image_buttons": [["BNT 1", "channel", "26", None]]}]}
    devices = [generate._device_plan(d) for d in project["devices"]]
    page = activities.plan(project, devices)["activities"][0]["page"]
    assert page == [("BNT 1", [("send", 0, "0"), ("send", 0, "2"), ("send", 0, "6"),
                               ("send", 0, "Sleep")])]



def test_a_sub_channel_is_dialled_with_its_dot_and_skipped_without_one():
    """An ATSC sub-channel's "9.1" was dialled 9, 1 - channel 91. The "." is the control
    device's command of that name, as the 900 dials it; its number is not padded, and
    a device with no such command has the favourite skipped, with a note."""
    from afterglow import ir_signal
    tv = {**television(), "numeric": {"fixed": 3}}
    tv["commands"].append([".", ".", "00", "", None])
    tv["signals"]["."] = ir_signal.protocol_signal(
        "samsung32", {"address": 7, "command": 60}, name=".")
    favourites = {**watching(), "channels": [["PBS", "9.1", None], ["NBC", "4", None]]}
    project = {"devices": [tv, receiver()], "activities": [favourites]}
    devices = [generate._device_plan(d) for d in project["devices"]]
    planned = activities.plan(project, devices)
    act = planned["activities"][0]
    assert act["page"] == [("PBS", [("send", 0, "9"), ("send", 0, "."), ("send", 0, "1")]),
                           ("NBC", [("send", 0, "0"), ("send", 0, "0"), ("send", 0, "4")])]
    # typing 91 on the keypad is not PBS's channel
    assert act["channels"] == [None, "4"]
    assert not [note for note in planned["skipped"] if "favourite" in note]
    bmbm.read(generate.platform(BUILT, project["devices"], activities=project["activities"]))

    project["devices"][0] = {**television(), "numeric": {"fixed": 3}}
    devices = [generate._device_plan(d) for d in project["devices"]]
    planned = activities.plan(project, devices)
    assert [label for label, _steps in planned["activities"][0]["page"]] == ["NBC"]
    assert [note for note in planned["skipped"] if "favourite" in note] == [
        "activity 'Watch' favourite 'PBS': 'Television' has no '.' command to dial 9.1"]

def test_the_welcome_is_logitechs_help_until_hidden():
    """With the welcome, Off and each activity show Logitech's help pictures first, by
    the variable Logitech named, and Yes to hiding it sets that variable to 2."""
    plain = generate.platform(BUILT, [television(), receiver()], activities=[watching()])
    built = generate.platform(BUILT, [television(), receiver()], activities=[watching()],
                              welcome=True)
    assert b"TrainingWheel" not in plain and b"TrainingWheel" in built
    layout = bmbm.read(built)
    mode = modes(layout)
    assert mode[0] == modes(bmbm.read(plain))[0]


def test_the_backend_reads_the_projects_remote_settings():
    from afterglow.backends.harmony_688 import backend
    assert backend.build_options({}) == {"welcome": False}
    assert backend.build_options({"backlight_timeout": "30", "backlight_keys": "flow",
                                  "welcome": "always"}) == {
        "backlight": 30, "backlight_keys": generate.FLOW_KEYS, "welcome": True}


def test_afterglows_builds_are_told_from_logitechs():
    from afterglow.backends.harmony_688 import backend
    assert backend.afterglow_built(generate.platform(BUILT, [television()])) is True


@pytest.mark.skipif(not CONFIGS_688, reason="no Harmony 688 configurations in configs/688")
@pytest.mark.parametrize("name", CONFIGS_688, ids=lambda name: Path(name).stem)
def test_logitechs_configurations_are_not_ours(name):
    from afterglow.backends.harmony_688 import backend
    assert backend.afterglow_built(payload(name)) is False


@pytest.mark.parametrize("keypad", [keys.H688, keys.H676, keys.H670], ids=lambda k: k.name)
def test_sound_and_picture_switch_a_page_to_its_mode_pages_and_back(keypad):
    """As Logitech's did: a TV has a Sound and a Picture Mode page, an AV receiver a Sound
    one alone; each keeps the page's keys, lists the device's sound or picture commands,
    and its own key goes back. An activity has both, with its own keys."""
    tv = {**television(), "type": "Television"}
    tv["commands"] = [*tv["commands"], ["PipSwap", "PipSwap", "00", "", None]]
    tv["signals"] = {**tv["signals"], "PipSwap": tv["signals"]["Sleep"]}
    amp = {**receiver(), "type": "Receiver"}
    plans = [generate._device_plan(d, keypad=keypad) for d in (tv, amp)]
    assert plans[0]["modes"] == {"sound": [], "picture": [("PipSwap", "PipSwap")]}
    assert plans[1]["modes"] == {"sound": []}

    layout = bmbm.read(generate.platform(BUILT, [tv, amp], activities=[watching()],
                                         keypad=keypad))
    count = layout.u24(layout.target(5 + 4 * bmbm.SCREENS) + 3)
    tables = {n: key_table(layout, n) for n in range(count)}

    def shown(table, code):
        opcode, number = table.get(code, (None, None))
        return number if opcode == generate.SHOW else None
    def titled(n):                                      # a mode page's second title line
        return layout.u8(layout.target(layout.target(5 + 4 * bmbm.SCREENS) + 6 + 3 * n) + 8)
    pages = [n for n, t in tables.items() if shown(t, keypad.sound) is not None
             and not titled(n)
             and shown(tables[shown(t, keypad.sound)], keypad.sound) == n]
    assert len(pages) == 2                               # the TV's and the receiver's
    tv_page, amp_page = pages
    sound, picture = shown(tables[tv_page], keypad.sound), shown(tables[tv_page], keypad.picture)
    assert shown(tables[picture], keypad.picture) == tv_page
    assert shown(tables[sound], keypad.picture) == picture
    for mode in (sound, picture):
        same = {c: v for c, v in tables[mode].items() if c not in (keypad.sound, keypad.picture)}
        assert same == {c: v for c, v in tables[tv_page].items()
                        if c not in (keypad.sound, keypad.picture)}
    assert keypad.picture not in tables[shown(tables[amp_page], keypad.sound)]


@pytest.mark.parametrize("keypad", [keys.H688, keys.H676, keys.H670, keys.H659],
                         ids=lambda k: k.name)
def test_media_lists_an_activitys_favorites_on_a_remote_with_the_key(keypad):
    """Media lists the activity's favorites as the 659's Media key lists Logitech's
    favourite channels: a list of screen type 10, "Fav. Channels:" and the favorites;
    picking one sets the list's variable, whose handler sets the channel picked, whose
    handler sends it and selects it; shown, the list selects the channel picked; Up and
    Down both turn its pages; a number entry the activity starts and stops selects a
    channel typed. The 670 has no Media key, and its favorites stay on the page."""
    from afterglow.backends.harmony_688 import importing, preview, reading
    from test_harmony_688_generate import BUILT, receiver, television, watching
    # two digits each: a one-digit channel sends one command, which on the 670's page
    # reads back as a screen button - drawn the same, so it builds the same
    activity = {**watching(), "channels": [["One", "11", None], ["Two", "12", None]]}
    built = generate.platform(BUILT, [television(), receiver()], activities=[activity],
                              keypad=keypad)
    config = reading.read(built)
    lists = [screen for screen in config.screens if screen.kind == generate.FAVORITES]
    page = next([item.label for item in screen.items] for screen in config.screens
                if screen.items and screen.items[0].label == activity["label"]
                and screen.kind == generate.PAGE)
    if keypad.media is None:
        assert lists == [] and config.number_entries == []
        assert page[-2:] == ["One", "Two"]                # on the page, as before
    else:
        [favorites] = lists
        assert [item.label for item in favorites.items] == ["Fav. Channels:", "One", "Two"]
        assert (favorites.flags, favorites.top, favorites.bottom) == (0xD3, 1, 0)
        layout = bmbm.read(built)
        at = layout.target(layout.target(5 + 4 * bmbm.SCREENS) + 6 + 3 * favorites.number)
        assert [layout.u16(at + bmbm.SCREEN_HEAD + 8 * i + 6) for i in range(3)] \
            == [0xFFFF, 0, 1]
        up, down = keypad.code("DirectionUp"), keypad.code("DirectionDown")
        assert favorites.keys[up] == favorites.keys[down] == (generate.NAVIGATE, 0xFFA1)
        assert keypad.media in favorites.keys                    # Media again goes back
        assert "One" not in page                                 # on Media's list alone
        program = importing.Program(config)
        # Two: the list's variable, then the channel picked, then its digits and select 1
        steps = program.followed(favorites.items[2].instruction)
        surf, channel = [step[1] for step in steps if step[0] == "set"]
        names = {v.number: v.name for v in config.variables}
        assert names[surf].endswith("::SurfFavoriteChannels_Channel_2")
        assert names[channel].endswith("::Channel_2")
        assert [step[0] for step in steps].count("send") == 2
        assert steps[-1] == ("other", (0x75, 1))
        # shown, it selects the channel picked: B := it, then 75 with B
        assert program.steps(favorites.shown) == [("other", (0x1F, 0xEF00 | channel)),
                                                  ("other", (0x1F, 0xF775))]
        # typing 12 selects Two quietly; the activity starts and stops its number entry
        [[(_number, run)]] = [[pair for pair in config.number_entries[0] if pair[0] == "12"]]
        assert program.steps(run) == [("set", channel, 1, True), ("other", (0x75, 1))]
        mode = modes(layout)[generate.FIRST_ACTIVITY_MODE]
        assert mode[2] == (generate.SET_SETTING, 0xC100)
        assert ("other", (generate.SET_SETTING, 0xC000)) in program.steps(mode[1])
        digit = favorites.keys[keypad.code("Number1")]
        assert program.steps(digit)[-1] == ("other", (0x74, 1))
        # drawn from the left: the heading on page 0, One under it, Two on pages 2-3
        pages = preview.render(layout, favorites.number, selected=1)
        assert all(any(pages[n][:2]) for n in (0, 1))
        assert pages[2][0] & 0xF8 == 0xF8 and pages[4] == [0] * preview.WIDTH
        # and it reads back as the channels it was built from, building the same again
        read, notes = importing.read_project(built, keypad)
        assert notes == []
        assert read["activities"][0]["image_buttons"] == [["One", "channel", "11"],
                                                          ["Two", "channel", "12"]]
        assert generate.platform(BUILT, read["devices"], activities=read["activities"],
                                 keypad=keypad) == built
    if keypad.media is None:
        # on the page they are its buttons, and come back as buttons there, building
        # the same again
        read, notes = importing.read_project(built, keypad)
        assert notes == [] and "image_buttons" not in read["activities"][0]
        assert [b["label"] for b in read["activities"][0]["soft_buttons"]
                if isinstance(b, dict)] == ["One", "Two"]
        assert generate.platform(BUILT, read["devices"], activities=read["activities"],
                                 keypad=keypad) == built


def test_favorites_with_no_room_to_remember_are_listed_all_the_same():
    """Each activity's list takes two of the variables' 64 bytes; one they do not fit
    is listed all the same, each favorite sending itself, and the build says so."""
    from afterglow.backends.harmony_688 import importing, reading
    from test_harmony_688_generate import BUILT, receiver, television, watching
    acts = [{**watching(), "id": str(n + 1), "label": f"Watch {n}",
             "channels": [["One", "11", None], ["Two", "12", None]]} for n in range(30)]
    skipped = []
    built = generate.platform(BUILT, [television(), receiver()], activities=acts,
                              keypad=keys.H688, skipped=skipped)
    short = [note for note in skipped if "no room" in note]
    assert short and len(short) < 30
    config = reading.read(built)
    lists = [s for s in config.screens if s.kind == generate.FAVORITES]
    assert len(lists) == 30
    read, _notes = importing.read_project(built, keys.H688)
    assert all(a["image_buttons"] == [["One", "channel", "11"], ["Two", "channel", "12"]]
               for a in read["activities"])


def _colourful():
    """A television with its teletext colours on the colour keys and a picture setting,
    which would have a Picture Mode page on a remote with the key."""
    tv = {**television(), "type": "Television"}
    colours = ("Red", "Green", "Yellow", "Blue")
    tv["commands"] = [*tv["commands"], ["PipSwap", "PipSwap", "00", "", None],
                      *([c, c, "00", "", c] for c in colours)]
    tv["signals"] = {**tv["signals"], **{c: tv["signals"]["Sleep"]
                                         for c in ("PipSwap", *colours)}}
    return tv, colours


def test_the_675_is_the_676_printed_otherwise():
    """The same board: each key the 676's key in its place - Exit and Info where Sound
    and Picture are, Menu and Guide where Exit and Info are, the colour keys where Menu,
    Guide, A and B are - and no Sound, Picture or Page keys."""
    h675, h676 = keys.H675, keys.H676
    assert keys.SKINS[16] is h675
    assert (h675.code("Exit"), h675.code("Info")) == (h676.sound, h676.picture)
    assert (h675.code("Menu"), h675.code("Guide")) == (h676.code("Exit"), h676.code("Info"))
    assert [h675.code(c) for c in ("Red", "Blue", "Green", "Yellow")] == [
        h676.code(k) for k in ("Menu", "Guide", "PageUp", "PageDown")]
    assert h675.button("PrevChannel") == "Back"
    assert h675.sound is h675.picture is None
    assert not {"PageUp", "PageDown"} & h675.key_names
    assert (h675.light, h675.activity_keys, h675.media) == (
        h676.light, h676.activity_keys, h676.media)


def test_a_675s_colour_keys_send_and_read_back_and_it_has_no_mode_pages():
    from afterglow.backends.harmony_688 import importing
    tv, colours = _colourful()
    plan = generate._device_plan(tv, keypad=keys.H675)
    assert plan["modes"] == {}
    assert dict(plan["keys"]).keys() >= set(colours)
    built = generate.platform(BUILT, [tv], activities=[], keypad=keys.H675)
    layout = bmbm.read(built)
    count = layout.u24(layout.target(5 + 4 * bmbm.SCREENS) + 3)
    page = next(n for n in range(count) if keys.MAP in key_table(layout, n)
                and len(key_table(layout, n)) > 2)
    assert {keys.H675.code(c) for c in colours} <= set(key_table(layout, page))
    read, _notes = importing.read_project(built, keys.H675)
    bound = {row[0]: row[4] for row in read["devices"][0]["commands"]}
    assert all(bound[c] == c for c in colours)
    assert "layouts" not in read["devices"][0]
    # a 676 has no colour keys: the same television builds there without them
    on_676 = generate._device_plan(tv, keypad=keys.H676)
    assert not set(colours) & dict(on_676["keys"]).keys()
    assert on_676["modes"] == {"sound": [], "picture": [("PipSwap", "PipSwap")]}


def test_a_675_activity_has_no_sound_or_picture_page():
    tv, _colours = _colourful()
    project = {"devices": [tv, receiver()], "activities": [watching()]}
    devices = [generate._device_plan(d, keypad=keys.H675) for d in project["devices"]]
    assert activities.plan(project, devices, keys.H675)["activities"][0]["layouts"] == {}
    assert activities.plan(project, [generate._device_plan(d) for d in project["devices"]]
                           )["activities"][0]["layouts"]
    bmbm.read(generate.platform(BUILT, project["devices"], activities=project["activities"],
                                keypad=keys.H675))


# The 670 as a key probe of one read it (2026-12-13): every key the remote has.
H670_PROBED = {
    "DirectionUp": 0x8F, "DirectionDown": 0x95, "DirectionLeft": 0x90,
    "DirectionRight": 0x8C, "Select": 0x96, "Exit": 0x89, "Info": 0xA5, "Menu": 0x8A,
    "Guide": 0xB8, "VolumeUp": 0xAE, "VolumeDown": 0x9C, "VolumeMute": 0xB3,
    "ChannelUp": 0xAF, "ChannelDown": 0xB6, "PrevChannel": 0x9B,
    **{f"Number{n}": code for n, code in enumerate(
        (0xA9, 0xA2, 0xA1, 0xB0, 0xA8, 0xA7, 0x9E, 0xA0, 0x9A, 0xA4))},
    "Play": 0x92, "Pause": 0xBC, "Rewind": 0xB4, "FastForward": 0x98, "Stop": 0xB9,
    "Record": 0xBA, "SkipBack": 0xBB, "SkipForward": 0xBF, "PageUp": 0x86,
    "PageDown": 0x83, "NumberPlus": 0xA6, "NumberEnter": 0xAA,
}


def test_the_670s_keypad_is_every_key_its_probe_read():
    h670 = keys.H670
    assert {k: c for c, _b, k in h670.device_keys} == H670_PROBED
    assert (h670.off, h670.help, h670.devices, h670.activities, h670.more) == \
        (0xBE, 0xBD, 0xAC, 0x8E, 0x99)
    assert h670.screen_keys == (0xB7, 0xAB, 0xB1, 0x8D, 0x93, 0x94)
    assert (h670.light, h670.sound, h670.picture, h670.media) == (0xAD, 0x84, 0x9F, None)
    movie, tv, music = (next(code for code, types in h670.activity_keys if kind[0] in types)
                        for kind in (keys.DVD, keys.TV, keys.MUSIC))
    assert (movie, tv, music) == (0x81, 0x82, 0x88)
    # the 620 is the same keypad, its + printed Clear
    assert {k: c for c, _b, k in keys.H620.device_keys} == H670_PROBED
    assert keys.H620.button("NumberPlus") == "Clear"
    # + and E are the same codes on every keypad that has them at A6 and AA
    assert keys.H676.code("NumberPlus") == keys.H688.code("NumberPlus") == 0xA6
    assert keys.H676.code("NumberEnter") == keys.H688.code("NumberEnter") == 0xAA
