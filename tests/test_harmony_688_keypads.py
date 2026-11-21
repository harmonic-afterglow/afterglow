"""The 688's, 676's, 675's and 670's keypads: each its own codes for the same keys.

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
PLATFORM_KEYS = {*generate.NAVIGATION, generate.OFF_KEY, generate.MORE_KEY,
                 generate.ACTIVITIES_KEY, keys.HELP, keys.DEVICES}


@pytest.mark.parametrize("keypad", keys.KEYPADS.values(), ids=lambda k: k.name)
def test_every_key_of_a_keypad_raises_a_code_of_its_own(keypad):
    codes = [code for code, _b, _k in keypad.device_keys]
    activity = [code for code, _types in keypad.activity_keys]
    every = [*codes, *activity, keypad.light,
             *(code for code in (keypad.sound, keypad.picture) if code is not None)]
    assert len(set(every)) == len(every)
    assert not set(every) & PLATFORM_KEYS
    assert all(0x80 <= code < 0xC0 for code in every)


@pytest.mark.parametrize("keypad", [keys.H676, keys.H675, keys.H670], ids=lambda k: k.name)
def test_a_configuration_for_a_670_675_or_676_uses_its_keypad(keypad):
    layout = bmbm.read(generate.platform(BUILT, [television(), receiver()],
                                         activities=[watching()], keypad=keypad))
    mode = modes(layout)
    assert mode[0][keypad.light] == (generate.SUB, generate.BACKLIGHT << 8 | 0x80)
    assert mode[0][keypad.light + generate.HELD] == (generate.SUB, generate.BACKLIGHT << 8 | 30)
    assert keys.H688.light not in mode[0]
    assert mode[0][0x82] == (generate.SUB, generate.MODE << 8 | 4)     # Watch TV
    # the television's page: its Mute and Volume Up from this keypad's keys
    page = next(n for n in range(64) if keys.MAP in key_table(layout, n)
                and len(key_table(layout, n)) > 2)
    bound = set(key_table(layout, page)) - {keys.MAP, keypad.sound, keypad.picture}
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


@pytest.mark.parametrize("keypad", [keys.H688, keys.H676, keys.H670], ids=lambda k: k.name)
def test_media_lists_an_activitys_favorites_on_a_remote_with_the_key(keypad):
    """Media - Logitech's "media listings" key - shows the activity's favorites on a page
    drawn as Sound's and Picture's: its title, the activity's name, then the favorites
    beside the screen keys; the 670 has no Media key, and its favorites stay on the
    activity's page alone."""
    from afterglow.backends.harmony_688 import reading
    from test_harmony_688_generate import BUILT, receiver, television, watching
    # two digits each: a one-digit channel sends one command, which on the 670's page
    # reads back as a screen button - drawn the same, so it builds the same
    activity = {**watching(), "channels": [["One", "11", None], ["Two", "12", None]]}
    built = generate.platform(BUILT, [television(), receiver()], activities=[activity],
                              keypad=keypad)
    config = reading.read(built)
    lists = [[item.label for item in screen.items] for screen in config.screens
             if screen.items and screen.items[0].label == "Favorites"
             and screen.kind == generate.PAGE]
    page = next([item.label for item in screen.items] for screen in config.screens
                if screen.items and screen.items[0].label == activity["label"]
                and screen.kind == generate.PAGE)
    if keypad.media is None:
        assert lists == []
        assert page[-2:] == ["One", "Two"]                # on the page, as before
    else:
        assert lists == [["Favorites", f"({activity['label']})", "One", "Two"]]
        assert "One" not in page                          # on Media's page alone
        assert any(keypad.media in mode for mode in config.modes)
    # and import finds them wherever they are
    from afterglow.backends.harmony_688 import importing
    read, _notes = importing.read_project(built, keypad)
    assert [f[0] for f in read["activities"][0]["image_buttons"]] == ["One", "Two"]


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
