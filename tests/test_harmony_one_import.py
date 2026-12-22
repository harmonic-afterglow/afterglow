"""Reading a Harmony One configuration back into a project.

A generated image is the test bed: what was put in is known, so what is read back can be
compared field by field. Logitech's own configurations are read the same way; the ones
the maintainer has are checked when present (configs/one/), and skipped otherwise.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from afterglow.backends.harmony_one import generate, labels, ui_index

from test_harmony_one_activities import PROJECT

# builds whole images: deselect with -m "not slow" for a quick run
pytestmark = pytest.mark.slow


ROOT = Path(__file__).resolve().parents[1]
ONE_CONFIGS = sorted((ROOT / "configs" / "one").glob("*.ezhex")) if (
    ROOT / "configs" / "one").is_dir() else []


@pytest.fixture(scope="module")
def built():
    return generate.build(PROJECT)


def _all_text(image) -> tuple[set[str], labels.Text]:
    text = labels.Text(image)
    out = set()
    for screen in ui_index.screen_slots(image):
        for slot in screen["slots"]:
            out |= {item["text"] for item in labels.screen_text(
                image, slot["program_offset"], text)}
    return out, text


def test_every_label_a_build_draws_reads_back_by_the_shape_of_its_glyphs(built):
    # Each font slot numbers its own characters from 1, so a code means nothing across
    # fonts; the glyphs' shapes are what say which character each is.
    drawn, text = _all_text(built["image"])
    assert text.unknown == 0
    for device in PROJECT["devices"]:
        assert device["label"] in drawn
        # a command on a key is not on the device's pages, as on Logitech's
        keyed = {entry[0] for entry in device.get("commands") or [] if entry[4]}
        assert {name for name in device["signals"]
                if len(name) < 9 and name not in keyed} <= drawn
    assert {"Watch TV", "Listen to Music"} <= drawn


def test_a_shape_two_characters_share_is_the_one_the_image_has_no_other_code_for():
    # Logitech's faces draw a capital I and a small l alike in some sizes; the image gives
    # each character one code, so the code another font reads as l leaves the other one I.
    fonts, shared = labels.read_fonts([{7: "l", 8: "Il"}, {7: "Il", 8: "Il"}])
    assert fonts == [{7: "l", 8: "I"}, {7: "l", 8: "I"}]
    assert shared == {7: "l"}
    # with nothing to tell them apart, it stays unread rather than guessed
    fonts, _shared = labels.read_fonts([{8: "Il"}])
    assert fonts == [{}]


@pytest.mark.parametrize("path", ONE_CONFIGS, ids=lambda path: path.name)
def test_a_logitech_configuration_s_text_reads_back_whatever_its_glyph_layout(path, tmp_path):
    from afterglow import ezhex

    ezhex.unpack(str(path), str(tmp_path))
    drawn, text = _all_text((tmp_path / "payload.bin").read_bytes())
    assert text.unknown == 0
    assert drawn


def _imported(image: bytes, tmp_path) -> dict:
    """Import an image as the app does: through its container and the backend."""
    from afterglow import ezhex, importer, payloads, remotes

    profile = remotes.get("harmony-one")
    source = tmp_path / "source"
    payloads.get(profile.payload).unpack(image, str(source))
    (source / ".ezhex_header").write_bytes(ezhex.header_for_profile(profile))
    return importer.import_result(source).project


def test_a_device_comes_back_with_its_names_power_inputs_and_keys(built, tmp_path):
    project = _imported(built["image"], tmp_path)
    tv, amp = project["devices"]
    assert (tv["label"], amp["label"]) == ("Living Room TV", "Receiver")
    # every command a page shows is named by its button; one on a key is on no page, as
    # on Logitech's, and is named by its key; held codes have no button
    keyed = {entry[0]: entry[4] for entry in PROJECT["devices"][0]["commands"] if entry[4]}
    source = {keyed.get(name, name) for name in PROJECT["devices"][0]["signals"]}
    assert source <= set(tv["signals"])
    assert (tv["power_on_cmd"], tv["power_off_cmd"], tv["power_delay"]) == (
        "PowerOn", "PowerOff", 3000)
    assert (amp["power_cmd"], amp["power_delay"]) == ("Power", 2000)
    assert [command for _name, command in tv["inputs"]] == ["InputHdmi1", "InputHdmi2"]
    assert [command for _name, command in amp["inputs"]] == ["InputCd", "InputTv"]
    # a device page's physical keys, as the project's hard slots
    slots = {entry[0]: entry[4] for entry in tv["commands"]}
    assert slots["VolumeUp"] == ["VolumeUp"]
    assert slots["VolumeMute"] == ["VolumeMute"]
    assert slots["Number1"] == ["Number1"]
    assert slots["PowerOn"] is None
    # and only what a page shows keeps a label
    labels = {entry[0]: entry[1] for entry in tv["commands"]}
    assert (labels["Guide"], labels["PowerOn"], labels["Number1"]) == ("", "PowerOn", "")


def test_an_activity_comes_back_with_what_it_turns_on_sets_binds_and_shows(built, tmp_path):
    project = _imported(built["image"], tmp_path)
    tv, amp = (device["id"] for device in project["devices"])
    watch, music = project["activities"]
    assert (watch["label"], music["label"]) == ("Watch TV", "Listen to Music")
    assert watch["power_on_devices"] == [tv, amp]
    # the inputs under the names they were sent with, as Help asks after them (these
    # came back as their commands, InputHdmi1 and InputTv, until 12-15)
    assert watch["enter"] == [["input", tv, "HDMI1"], ["input", amp, "TV"]]
    assert (watch["control"], watch["volume"]) == (tv, amp)
    # the keys the roles route, and the one bound on purpose
    assert {"VolumeUp", "Guide", "Info"} <= set(watch["bound_keys"])
    assert watch["hard_macros"] == {"Info": [["command", tv, "Number1"],
                                             ["command", tv, "Number2"]]}
    assert watch["soft_buttons"] == [
        ["Guide", tv, "Guide"],
        {"label": "Movie", "macro": [["command", tv, "Menu"], ["delay", tv, 500],
                                     ["command", tv, "Select"]]}]
    assert music["power_on_devices"] == [amp]
    assert music["enter"] == [["input", amp, "CD"]]         # "InputCd" until 12-15


def test_a_favourite_channel_comes_back_dialled_and_confirmed(tmp_path):
    from test_harmony_one_activities import AMP, FAVOURITES, TV

    project = {**FAVOURITES, "devices": [dict(TV, press_interkey=300), AMP]}
    imported = _imported(generate.build(project)["image"], tmp_path)
    watch = imported["activities"][0]
    assert watch["image_buttons"] == [["BBC One", "channel", "12", None],
                                      ["News", "channel", "2", None]]
    assert watch["channel_confirm"] == "Select"
    assert imported["devices"][0]["press_interkey"] == 300


def test_a_favourite_that_dials_with_a_separator_stays_a_favourite(tmp_path):
    """A favourite that dials "8", a separator, "3" is a macro, not a channel: it was read
    as one of the activity's own buttons, so a One with 23 favourites came back with 16
    and 7 extra buttons. Favourites have a screen of their own; all on it are favourites."""
    from test_harmony_one_activities import AMP, FAVOURITES, TV

    dial = [["command", "tv", "1"], ["command", "tv", "Menu"], ["command", "tv", "2"],
            ["command", "tv", "Select"]]
    activity = dict(FAVOURITES["activities"][0], image_buttons=[
        ["BBC One", "channel", "12", None], ["Sub", "macro", dial, None],
        ["News", "channel", "2", None]])
    project = {**FAVOURITES, "devices": [TV, AMP],
               "activities": [activity] + FAVOURITES["activities"][1:]}
    imported = _imported(generate.build(project)["image"], tmp_path)
    watch = imported["activities"][0]
    tv = imported["devices"][0]["id"]
    assert [entry[:2] for entry in watch["image_buttons"]] == [
        ["BBC One", "channel"], ["Sub", "macro"], ["News", "channel"]]
    assert [step[2] for step in watch["image_buttons"][1][2]] == [
        "Number1", "Menu", "Number2", "Select"]
    assert all(step[1] == tv for step in watch["image_buttons"][1][2])
    assert "Sub" not in str(watch["soft_buttons"])


def test_a_smart_tv_comes_back_with_its_input_delay_and_its_apps(tmp_path):
    from test_harmony_one_activities import STREAMING
    imported = _imported(generate.build(STREAMING)["image"], tmp_path)
    tv = imported["devices"][0]
    assert (tv["power_delay"], tv["input_delay"], tv["app_power_delay"]) == (3000, 1000, 8000)
    # under the name it was sent with (InputNetflix until 12-15)
    assert tv["online_inputs"] == ["Netflix"] == [name for name, *_ in tv["inputs"]
                                                  if name == "Netflix"]
    # each input a plain send again, the delay said once
    assert all(isinstance(entry[1], str) for entry in tv["inputs"])


LIVING_ROOM = Path(__file__).resolve().parents[2] / "new_donors" / "one-livingroom.ezhex"


@pytest.mark.skipif(not LIVING_ROOM.is_file(), reason="needs the living-room Harmony One configuration")
def test_logitech_s_apps_gate_and_input_delay_are_read_from_a_real_one():
    """The living room's Hisense: Logitech waits 45 s for its apps (a timer from power-on, and the
    Netflix input held behind it) and keeps its InputDelay, 1000, in each input's own
    command object, in tenths."""
    import contextlib
    import io
    from afterglow import importer
    with contextlib.redirect_stdout(io.StringIO()):
        project = importer.import_file(str(LIVING_ROOM)).project
    [tv] = [device for device in project["devices"] if device.get("online_inputs")]
    assert (tv["power_delay"], tv["input_delay"], tv["app_power_delay"]) == (8000, 1000, 45000)
    assert tv["online_inputs"] == ["Netflix"]


def _comparable(project: dict) -> dict:
    # a build numbers commands in name order, so a command renamed after its key moves
    return {
        "devices": [{key: sorted(device[key]) if key == "commands" else device.get(key)
                     for key in (
            "label", "commands", "power_cmd", "power_on_cmd", "power_off_cmd", "power_delay",
            "inputs", "input_cycle", "press_interkey", "input_delay", "online_inputs",
            "app_power_delay")} for device in project["devices"]],
        "activities": [{key: value for key, value in activity.items() if key != "id"}
                       for activity in project["activities"]],
    }


def test_a_project_read_back_builds_the_project_it_was_read_from(built, tmp_path):
    # What an import reads is what a build of it writes: reading that build back gives
    # the same project again.
    first = _imported(built["image"], tmp_path / "first")
    second = _imported(generate.build(first)["image"], tmp_path / "second")
    assert _comparable(second) == _comparable(first)


def test_a_favourite_s_logo_is_saved_and_composes_back_the_same(tmp_path):
    # A favourite with a logo and no name: its logo is saved to the owner's logos folder
    # and the project names it there, so building the import draws the same button.
    from afterglow import imaging, paths
    from afterglow.backends.harmony_one import importing
    from test_harmony_one_activities import FAVOURITES

    logo = tmp_path / "star.png"
    logo.write_bytes(imaging.encode(
        [[(255, 200, 0, 255) if (x - 15) ** 2 + (y - 15) ** 2 < 150 else (0, 0, 0, 0)
          for x in range(30)] for y in range(30)]))
    project = {**FAVOURITES, "activities": [dict(
        FAVOURITES["activities"][0], image_buttons=[["Star", "channel", "12", str(logo)]],
        channel_confirm="Select")] + FAVOURITES["activities"][1:]}
    first = generate.build(project)["image"]
    imported = _imported(first, tmp_path / "first")
    [[name, kind, number, image]] = imported["activities"][0]["image_buttons"]
    assert (kind, number) == ("channel", "12")
    assert (paths.logos_dir() / image).is_file()
    second = generate.build(imported)["image"]

    def drawn(image):
        reader = importing.Image(image)
        return [picture for screen in reader.screens for slot in screen["slots"]
                for picture in [importing.Activities(reader, [], {}, [])._logo(slot, 0)]
                if picture and any(item["text"] == "Watch TV"
                                   for item in reader.page_text(slot["program_offset"]))]
    assert drawn(second) and drawn(second)[0] == drawn(first)[0]


def test_an_opaque_logo_of_other_proportions_shows_no_button_beside_it(tmp_path,
                                                                     monkeypatch):
    # A 75x44 logo is 72x42 in the 73x42 box: the column left over showed the button, a
    # border down one side that no breathing room took away. An opaque logo's own edge
    # colour fills the box, as the favourite's dialog fills it.
    from afterglow import imaging, paths
    from afterglow.backends.harmony_one import assets, bitmap, pictures

    monkeypatch.setattr(paths, "logos_dir", lambda: tmp_path)
    white, black = (255, 255, 255, 255), (0, 0, 0, 255)
    (tmp_path / "wide.png").write_bytes(imaging.encode(
        [[black if 30 <= x < 45 and 15 <= y < 30 else white for x in range(75)]
         for y in range(44)]))
    directory = paths.scaffolds("harmony-one")
    drawn = {}
    role = pictures.favourite_picture(directory, assets.read_manifest(directory), drawn,
                                      "wide.png", 0, [], "test")
    rows = bitmap.decode(drawn[role], 0)["rows"]
    left, top = 4, 4                                    # the box, centred on the button
    box = [row[left:left + pictures.LOGO_BOX[0]]
           for row in rows[top:top + pictures.LOGO_BOX[1]]]
    background = box[0][0]
    assert background == rows[top + 20][left + 2]
    for row in box:
        assert row[0] == row[-1] == background          # no button down either side
    assert any(pixel != background for row in box for pixel in row)   # the mark is there


def test_a_held_step_comes_back_held_as_long(tmp_path):
    # A held step is a record of its own - the code repeated for the hold - which reads
    # back as its command held that long, not as a command of its own.
    project = {**PROJECT, "activities": [dict(PROJECT["activities"][0], soft_buttons=[
        {"label": "Quieter", "macro": [["command", "amp", "VolumeUp", "Press", 1500]]}])]}
    imported = _imported(generate.build(project)["image"], tmp_path)
    amp = imported["devices"][1]["id"]
    [button] = imported["activities"][0]["soft_buttons"]
    assert button == {"label": "Quieter", "macro": [["command", amp, "VolumeUp", "Press", 1500]]}
    assert not any(name.startswith("Command ") for name in imported["devices"][1]["signals"])


def test_an_input_chosen_in_several_steps_is_sent_and_read_back_whole(tmp_path):
    # Some devices choose an input in steps - wake, step there, confirm - which a project
    # gives as the input's sequence, as the other remotes' builders take it.
    from test_harmony_one_activities import AMP, TV

    amp = dict(AMP, inputs=[["CD", ["Power", {"delay_ms": 500}, "InputCd"]],
                            ["TV", "InputTv"]])
    project = {**PROJECT, "devices": [TV, amp]}
    imported = _imported(generate.build(project)["image"], tmp_path)
    # its name too, which the image keeps only in Help's question about it (help_inputs)
    # ("TV" came back as its command, InputTv, until 12-15)
    assert imported["devices"][1]["inputs"] == [
        ["CD", ["Power", {"delay_ms": 500}, "InputCd"]], ["TV", "InputTv"]]
    # and building the import sends the same sequence again
    again = _imported(generate.build(imported)["image"], tmp_path / "again")
    assert again["devices"][1]["inputs"] == imported["devices"][1]["inputs"]


def test_a_type_is_read_from_the_icon_its_menu_row_draws(built, tmp_path):
    project = _imported(built["image"], tmp_path)
    assert [device["type"] for device in project["devices"]] == ["Television", "Amplifier"]
    assert [activity["type"] for activity in project["activities"]] == [
        "VirtualTelevisionN", "VirtualCdMulti"]


def test_an_imported_one_is_learned_into_the_library_even_with_inputs_without_commands(
        tmp_path):
    # An input no command selects is `[name]` alone, which a project may hold; learning the
    # import into the library refused the whole configuration over it.
    from afterglow import library
    from test_harmony_one_activities import AMP, TV

    tv = dict(TV, inputs=[["HDMI1", "InputHdmi1"], ["Antenna"]])
    imported = _imported(generate.build({**PROJECT, "devices": [tv, AMP]})["image"], tmp_path)
    learned = library.learn(imported, tmp_path, library=tmp_path / "library")
    assert learned


def test_an_activity_s_display_is_the_device_it_switches_on_that_shows_a_picture(tmp_path):
    # the receiver is the control; the television is still what is watched
    project = {**PROJECT, "activities": [dict(PROJECT["activities"][0], control="amp")]}
    imported = _imported(generate.build(project)["image"], tmp_path)
    tv = imported["devices"][0]["id"]
    assert imported["activities"][0]["display"] == tv


def test_a_build_s_look_alikes_are_read_in_their_own_font_not_by_other_fonts_codes(tmp_path):
    # A build numbers each font's characters from 1, so a code another font reads alone
    # says nothing about this one: "One" in a title once read "ane", and "PwrOff" "Pwrwff".
    from test_harmony_one_activities import _nec

    names = ("PwrOff", "PwrOn", "Xbox360Guide", "View", "A", "B")
    project = {"devices": [{"id": "x", "label": "Xbox One", "type": "GameConsole",
                            "signals": {name: _nec(9, n) for n, name in enumerate(names)},
                            "commands": [[name, name, "", "", None] for name in names]}]}
    imported = _imported(generate.build(project)["image"], tmp_path)
    [device] = imported["devices"]
    assert device["label"] == "Xbox One"
    assert set(names) <= set(device["signals"])


ONE_PLUS = (Path(__file__).resolve().parents[2] / "new_donors" / "one-plus"
            / "logitech-harmony-one-plus-remote-2.ezhex")


@pytest.mark.skipif(not ONE_PLUS.is_file(), reason="needs a Harmony One+ configuration")
def test_an_activity_whose_icon_has_no_type_comes_in_as_custom_other():
    """The One+ draws a Netflix logo and a smart TV's apps for some activities; the One
    has no type for either, so they are Custom / Other - and its music icon is
    VirtualCdMulti."""
    import contextlib
    import io
    from afterglow import importer
    with contextlib.redirect_stdout(io.StringIO()):
        project = importer.import_file(str(ONE_PLUS)).project
    types = {activity["label"]: activity["type"] for activity in project["activities"]}
    assert types["Watch Netflix"] == types["Watch You Tube"] == "VirtualGeneric"
    assert types["Listen Radio"] == "VirtualCdMulti"
    assert all(types.values())


def test_a_device_whose_icon_is_unknown_comes_in_as_a_home_appliance(
        built, tmp_path, monkeypatch):
    """There is no "other" device type: an unknown one showed no icon in the device list
    and opened in the editor as a type it is not. It is a Home appliance, and the import
    says so."""
    from afterglow import importer, ezhex, payloads, remotes
    from afterglow.backends.harmony_one import importing

    real = importing.read_types
    monkeypatch.setattr(importing, "read_types", lambda image: {
        key: value for key, value in real(image).items() if key[0] != "device"})
    profile = remotes.get("harmony-one")
    source = tmp_path / "source"
    payloads.get(profile.payload).unpack(built["image"], str(source))
    (source / ".ezhex_header").write_bytes(ezhex.header_for_profile(profile))
    result = importer.import_result(source)
    assert {device["type"] for device in result.project["devices"]} == {"HomeAppliance"}
    assert any("Home appliances" in note for note in result.warnings)
    # an activity's display is still the device it was
    assert result.project["activities"][0]["display"] == result.project["devices"][0]["id"]


def test_a_favourites_logo_is_imported_without_the_button_behind_it():
    """Logitech draws the plain button, then the button again with the logo on it, and
    the import kept the button: a build then put the logo, button and all, on a button."""
    from afterglow.backends.harmony_one.importing import without_frame
    from afterglow.backends.harmony_one.pictures import LOGO_BOX
    width, height = LOGO_BOX[0] + 8, LOGO_BOX[1] + 8
    frame = [[(10, 120 + y, 160, 255)] * width for y in range(height)]
    red = (220, 30, 30, 255)
    # the logo in the middle, the button dithered a little everywhere else
    drawn = [[red if 30 <= x < 50 and 20 <= y < 30 else (12, 122 + y, 158, 255)
              for x in range(width)] for y in range(height)]
    # a blue-on-blue logo: inside its red ring a pixel the colour of the button
    drawn[25][40] = frame[25][40]
    drawn[0][0] = (0, 0, 0, 0)                          # the button's rounded corner
    clean = without_frame(drawn, frame)
    assert clean[24][40] == red
    assert clean[25][40] == frame[25][40]               # enclosed by the logo: kept
    assert clean[5][5] == (0, 0, 0, 0) and clean[40][70] == (0, 0, 0, 0)
    # on another button it is not ours to take out
    other = [[(200, 200, 200, 255)] * width for _ in range(height)]
    assert without_frame(drawn, other) == drawn
    assert without_frame(drawn, None) == drawn


def _state_tv(nec):
    names = ("PowerOn", "PowerOff", "Exit", "TV", "Netflix", "Apps", "VolumeUp")
    return {"id": "tv", "label": "TV", "type": "Television",
            "signals": {name: nec(7, n + 1) for n, name in enumerate(names)},
            "commands": [["VolumeUp", "", "", "", "VolumeUp"]],
            "power_on_cmd": "PowerOn", "power_off_cmd": "Exit", "power_delay": 3000,
            "power_off_steps": ["Exit", "PowerOff"],
            "control_states": [
                {"id": "Screen", "values": ["1", "2", "3"],
                 "select": {"1": {"steps": ["TV", {"delay_ms": 2000}]},
                            "2": {"steps": ["Netflix"]}, "3": {"steps": ["Apps"]}}},
                {"id": "TVInput", "values": ["1", "2", "3"], "next": ["TV"]}],
            "inputs": [["Input 1", [{"set": "Screen", "to": "1"}, {"set": "TVInput", "to": "1"}]],
                       ["Input 2", [{"set": "Screen", "to": "1"}, {"set": "TVInput", "to": "3"}]],
                       ["Input 3", [{"set": "Screen", "to": "2"}]]]}


def _menu_tv(nec):
    """A television whose inputs are a menu, as Logitech's database says a Soniq's are
    (`InputType` 4) and a 650's configuration writes them: Source opens it, Up and Down
    move through it, OK chooses, each code a second apart."""
    names = ("PowerToggle", "Source", "DirectionUp", "DirectionDown", "OK")
    return {"id": "tv", "label": "Soniq TV", "type": "Television",
            "signals": {name: nec(3, number) for number, name in enumerate(names)},
            "commands": [[name, name, "", "", None] for name in names],
            "power_cmd": "PowerToggle", "power_delay": 3000,
            "input_cycle": {"values": ["DTV", "AV", "HDMI 1", "HDMI 2", "Media"],
                            "start": ["Source"], "next": ["DirectionUp"],
                            "previous": ["DirectionDown"], "finish": ["OK"],
                            "delay_ms": 1000}}


def test_a_menu_input_builds_and_comes_back(tmp_path):
    """Its way in and out and both directions survive a build and an import."""
    from test_harmony_one_activities import _nec
    imported = _imported(generate.build({"devices": [_menu_tv(_nec)]})["image"], tmp_path)
    [read] = imported["devices"]
    cycle = read["input_cycle"]
    def listed(value):          # a step, or a list of them: the format takes either
        return value if isinstance(value, list) else [value]
    assert (cycle["start"], listed(cycle["next"]), listed(cycle["previous"]),
            cycle["finish"], cycle["delay_ms"], len(cycle["values"])) == (
        ["Source"], ["DirectionUp"], ["DirectionDown"], ["OK"], 1000, 5)

def _interkey_project(nec):
    """A television that needs 300 ms between codes and a receiver that takes them as
    fast as they come, both in an activity whose Help can resend their power."""
    tv = {**_menu_tv(nec), "press_interkey": 300}
    names = ("PowerOn", "PowerOff", "InputCd")
    amp = {"id": "amp", "label": "Receiver", "type": "Amplifier",
           "signals": {name: nec(9, number) for number, name in enumerate(names)},
           "commands": [[name, name, "", "", None] for name in names],
           "power_on_cmd": "PowerOn", "power_off_cmd": "PowerOff", "press_interkey": 0,
           "inputs": [["CD", "InputCd"]]}
    return {"devices": [tv, amp], "activities": [{
        "id": "1", "label": "Listen", "power_on_devices": ["tv", "amp"],
        "input": ["amp", "CD"], "volume": "amp", "control": "tv"}]}


def test_a_devices_inter_key_delay_holds_the_codes_help_sends(tmp_path):
    """MyHarmony's inter-key delay, 0 to 1000 ms, is how long each code Help's answers
    send to fix a device is held - Logitech's 650s and Ones alike; a build holds them so
    and an import reads it back."""
    from test_harmony_one_activities import _nec
    imported = _imported(generate.build(_interkey_project(_nec))["image"], tmp_path)
    assert {device["label"]: device.get("press_interkey")
            for device in imported["devices"]} == {"Soniq TV": 300, "Receiver": 0}

def test_a_devices_other_states_build_and_come_back(tmp_path):
    """Logitech's two-level input, as a Dutch Harmony 650's television has it: its input
    sets the device's `Screen` - a route to each value - and its `TVInput` - stepped
    through - and power goes off in two codes. The One writes them as variables of their
    own and reads them back as the project said them (corpus_provider's
    `control_states`), as the 650 and 700 do."""
    from test_harmony_one_activities import _nec
    tv = _state_tv(_nec)
    imported = _imported(generate.build({"devices": [tv]})["image"], tmp_path)
    [read] = imported["devices"]
    assert read["power_off_steps"] == ["Exit", "PowerOff"]
    assert read["inputs"] == [[name, steps] for name, steps in tv["inputs"]]
    assert read["control_states"] == tv["control_states"]


def _state_activity(nec):
    """The two-level television in an activity, so that Help asks about its input."""
    return {"devices": [_state_tv(nec)], "activities": [{
        "id": "1", "label": "Watch TV", "power_on_devices": ["tv"],
        "input": ["tv", "Input 2"], "display": "tv", "control": "tv"}]}


def test_help_fixes_an_input_that_sets_the_devices_other_states():
    """An input that only sets other states (a receiver's `InputType`, as a real One's
    imports) builds: Help's No writes those states' variables, as the 650's does. The
    build stopped with "too many values to unpack"."""
    from test_harmony_one_activities import _nec
    assert generate.build(_state_activity(_nec))["image"]


def test_a_logitech_favourite_dials_its_channel_through_the_number_sender():
    """Logitech's favourite writes a channel variable whose transition loads the number
    (`7A`) and hands it to the number sender (`1F F3`), which sends a digit from a table
    per place - the first digit of several from the first table, the last from the last,
    the rest the middle one - and then its last instruction, the confirm (Danny Bloe's
    harmony-explorations, config-format/state.md). The transition's own write of the
    variable's twin is silent and fires nothing."""
    from afterglow.backends.harmony_one import importing

    def send(command):
        return {"atoms": [(command, 0x7D), (0x0001, 0x7C)]}
    # objects 0-9 send digit commands 0x10-0x19 of the first table, 10-19 the middle
    # table's 0x20-0x29, 20-29 the last table's 0x30-0x39; 30 the confirm
    objects = ([send(0x10 + d) for d in range(10)] + [send(0x20 + d) for d in range(10)]
               + [send(0x30 + d) for d in range(10)] + [send(0x40)])
    # 31: the transition - load 101, dial, and silently write the twin variable 1
    objects.append({"atoms": [(101, 0x7A), (0xF300, 0x1F), (0xFFFF, 0x07), (5, 0x81)]})
    image = importing.Image.__new__(importing.Image)
    image.objects = objects
    image.number_senders = [{
        "flags": 0, "base": 0, "minimum": 0, "first": None, "prefix": None,
        "last": (30, 0x7F),
        "tables": [[(start + d, 0x7F) for d in range(10)] for start in (0, 10, 20)]}]
    image.engine = [{"transitions": [{"from": 0xFFFE, "to": 5, "operand": 31,
                                      "category": 0x7F}]},
                    {"transitions": [{"from": 0xFFFE, "to": 1, "operand": 0,
                                      "category": 0x7F}]}]
    image.channel_variables = {0}
    sends = [step[1] for step in image.atom(5, 0x80) if step[0] == importing.SEND]
    assert sends == [0x11, 0x20, 0x31, 0x40]


def test_a_pad_label_wraps_as_logitech_s_and_its_name_comes_back(tmp_path):
    """A pad's label is laid out by Logitech's rule - split before a capital after a lower
    case letter, and at spaces, lines to 72 pixels, at most three (Danny Bloe's
    harmony-explorations, compiler.md, "a pad's label") - and a name split so is read
    back without the space, one wrapped at a space with it."""
    from afterglow.backends.harmony_one import pages

    from test_harmony_one_activities import _device
    from test_harmony_one_generate import FONTS

    assert pages.pad_words("DirectionDown") == [("Direction", " "), ("Down", "")]
    assert pages.pad_words("Blu-ray Menu") == [("Blu-", " "), ("ray", ""), ("Menu", " ")]
    font = FONTS[0]
    widths, codes = pages.measure(font)

    def text(glyphs):
        names = {code: char for char, code in codes.items()}
        return "".join(names[code] for code in glyphs)
    lines = [text(line) for line in pages.pad_label("NetflixAppLaunchButton", font)]
    assert len(lines) <= pages.PAD_LINES and "".join(lines) == "NetflixAppLaunchButton"
    assert all(sum(widths[codes[c]] for c in line) <= pages.PAD_ROOM for line in lines)
    names = ["DirectionDown", "TV Power Toggle", "PreviousChannel", "SurroundToggle",
             "AVR Input Digital", "NetflixAppLaunchButton", "Vol +"]
    device = _device("tv", "Living Room TV", "Television", 4, {name: None for name in names})
    project = _imported(generate.build({"devices": [device]})["image"], tmp_path)
    assert sorted(entry[0] for entry in project["devices"][0]["commands"]) == sorted(names)


def test_the_remote_s_own_settings_come_back_as_they_were_built(tmp_path):
    settings = {"backlight_timeout": "45", "time_format": "Military",
                "remote_assistant": False, "locale": "fr", "sound": "0"}
    project = _imported(generate.build(dict(PROJECT, settings=settings))["image"], tmp_path)
    assert {key: project["settings"].get(key) for key in settings} == settings


def test_a_build_in_cyrillic_reads_back_in_cyrillic_and_its_language_with_it(tmp_path):
    # a Cyrillic a, e and o are Latin ones' shapes: the word they are in says which
    image = generate.build(dict(PROJECT, settings={"locale": "bg"}))["image"]
    drawn, text = _all_text(image)
    assert text.unknown == 0
    assert '"Help" ви задава' in drawn and "OK" in drawn
    assert _imported(image, tmp_path)["settings"]["locale"] == "bg"


def test_logitech_s_backlight_and_clock_are_read_from_a_real_one():
    if not LIVING_ROOM.is_file():
        pytest.skip("the maintainer's household configuration is not here")
    import contextlib
    import io
    from afterglow import importer
    with contextlib.redirect_stdout(io.StringIO()):
        settings = importer.import_file(str(LIVING_ROOM)).project["settings"]
    # every Logitech compile: lit for 10 seconds, a twelve-hour clock with its AM and PM;
    # its owner left the screen sounds on, which needs no setting
    assert (settings["backlight_timeout"], settings["time_format"]) == ("10", "Civilian")
    assert "sound" not in settings


def test_what_a_project_cannot_say_is_named_in_the_notes_not_dropped_unseen(tmp_path):
    assert not [note for note in _import_warnings(generate.build(PROJECT)["image"], tmp_path)
                if note.startswith("left out")]
    if not LIVING_ROOM.is_file():
        pytest.skip("the maintainer's household configuration is not here")
    import contextlib
    import io
    from afterglow import importer
    with contextlib.redirect_stdout(io.StringIO()):
        warnings = importer.import_file(str(LIVING_ROOM)).warnings
    # its writes to "TV_+_AVR_Channel_3" are favourites dialling, which come across as
    # the favourites: nothing it does is left out
    assert not [note for note in warnings if note.startswith("left out")]


def _import_warnings(image: bytes, tmp_path) -> tuple[str, ...]:
    from afterglow import ezhex, importer, payloads, remotes

    profile = remotes.get("harmony-one")
    source = tmp_path / "warned"
    payloads.get(profile.payload).unpack(image, str(source))
    (source / ".ezhex_header").write_bytes(ezhex.header_for_profile(profile))
    return importer.import_result(source).warnings


LOOKS = {
    "Ocean": lambda r, g, b: (b, g, r),
    "Ember": lambda r, g, b: (min(255, r + 70), g, max(0, b - 60)),
    "Mono": lambda r, g, b: ((r * 3 + g * 6 + b) // 10,) * 3,
}


def _theme(tmp_path, name) -> Path:
    """The scaffold with every picture recoloured: a theme as someone makes one."""
    import json
    import shutil
    from afterglow import imaging, paths

    target = tmp_path / name
    shutil.copytree(paths.scaffolds("harmony-one"), target)
    look = LOOKS[name]
    for item in json.loads((target / "assets.json").read_text())["pictures"].values():
        path = target / item["file"]
        rows = imaging.decode(path.read_bytes())["rows"]
        path.write_bytes(imaging.encode([[(*look(*pixel[:3]), pixel[3]) for pixel in row]
                                         for row in rows]))
    return target


# How far a picture blended onto a read-back frame may be from the original's: the image
# keeps red and blue in steps of 8, so a frame read back is the stored one, and a row
# icon blended onto it rounds up to a step either way of one blended onto the original.
# Every picture drawn as itself comes back exact.
DEPTH_ROUNDING = 16


@pytest.mark.parametrize("look", sorted(LOOKS))
def test_a_configuration_in_a_theme_of_its_own_comes_back_with_that_theme(look, tmp_path):
    from afterglow import themes
    from afterglow.backends.harmony_one import theme_reading

    themed = bytes(generate.build(PROJECT, directory=_theme(tmp_path, look))["image"])
    project = _imported(themed, tmp_path)
    read = themes.path("harmony-one", project["settings"]["theme"])
    # built in the theme read back, it draws what it drew
    again = bytes(generate.build(PROJECT, directory=read)["image"])
    drawn = [theme_reading._rows(themed, target)
             for _where, target in theme_reading._draws(themed)]
    redrawn = [theme_reading._rows(again, target)
               for _where, target in theme_reading._draws(again)]
    assert len(drawn) == len(redrawn)
    for before, after in zip(drawn, redrawn):
        assert all(a[3] == b[3] and max(abs(a[i] - b[i]) for i in range(3)) <= DEPTH_ROUNDING
                   for row_a, row_b in zip(before, after) for a, b in zip(row_a, row_b))


def test_a_configuration_in_the_default_look_names_no_theme(built, tmp_path):
    assert "theme" not in _imported(built["image"], tmp_path)["settings"]


def test_latin1_signs_in_a_name_come_back(tmp_path):
    """The signs a German keyboard types - ° § € µ ² ³ ´ - are drawn by the build and
    read back as themselves, not as "?" (the 650's 60106be, on the One)."""
    import json
    project = json.loads(json.dumps(PROJECT))
    project["devices"][0]["label"] = "TV 20° §3 €5 µ²³ ´"
    imported = _imported(generate.build(project)["image"], tmp_path)
    assert imported["devices"][0]["label"] == "TV 20° §3 €5 µ²³ ´"


def test_a_logitech_label_split_after_a_hyphen_reads_back_as_one_word():
    """Logitech's compiler splits a word after a single hyphen as well as before a
    capital (pages.pad_words), so "InputMd/Cd-" over "r" is the name InputMd/Cd-r; a
    hyphen standing alone, or a line ending at a space, still joins with one."""
    from types import SimpleNamespace
    from afterglow.backends.harmony_one import importing
    image = object.__new__(importing.Image)
    image.text = SimpleNamespace(logitech=True)

    def joined(*lines):
        return image.join([{"text": line} for line in lines])
    assert joined("InputMd/Cd-", "r") == "InputMd/Cd-r"
    assert joined("Input", "Hdmi1") == "InputHdmi1"
    assert joined("Input -", "TV") == "Input - TV"
    assert joined("Wide--", "dash") == "Wide-- dash"
    assert joined("Top", "menu") == "Top menu"


def test_a_device_label_with_two_spaces_keeps_its_pages(tmp_path):
    """A device whose label had two spaces in a row came back with no page names, key
    bindings or screen buttons: its state variables keep both spaces, the page title the
    glyph reader sees has one, and the two were compared as they were."""
    from afterglow.backends.harmony_one import importing
    assert importing._same_title("Living Room TV", "Living  Room_TV")
    assert not importing._same_title("Living Room", "Living  Room TV")
    project = json.loads(json.dumps(PROJECT))
    project["devices"][0]["label"] = "Living  Room TV"
    plain = _imported(generate.build(PROJECT)["image"], tmp_path / "plain")
    spaced = _imported(generate.build(project)["image"], tmp_path / "spaced")
    assert spaced["devices"][0]["signals"].keys() == plain["devices"][0]["signals"].keys()
    for field in ("screen_buttons", "inputs"):
        assert spaced["devices"][0].get(field) == plain["devices"][0].get(field), field
    assert [row[4] for row in spaced["devices"][0]["commands"]] == \
        [row[4] for row in plain["devices"][0]["commands"]]


def test_icon_only_command_does_not_turn_the_page_into_favourites(tmp_path):
    watch = dict(PROJECT["activities"][0], soft_buttons=[
        ["", "tv", "Guide", "teletext_red_default"], ["Menu", "tv", "Menu"]])
    project = dict(PROJECT, activities=[watch])
    imported = _imported(generate.build(project)["image"], tmp_path)
    activity = imported["activities"][0]
    tv = imported["devices"][0]["id"]
    assert activity["soft_buttons"] == [
        ["", tv, "Guide", "teletext_red_default"], ["Menu", tv, "Menu"]]
    assert not activity.get("image_buttons")


def _keypad_project(**activity) -> dict:
    tv = dict(PROJECT["devices"][0])
    signals, commands = dict(tv["signals"]), [list(row) for row in tv["commands"]]
    named = {row[4] for row in commands}
    for digit in range(10):
        name = f"Number{digit}"
        signals.setdefault(name, signals["Menu"])
        if name not in named:
            commands.append([name, "", "", "", name])
    tv.update(signals=signals, commands=commands)
    return dict(PROJECT, devices=[tv, *PROJECT["devices"][1:]],
                activities=[dict(PROJECT["activities"][0], **activity)])


KEYPAD = [[str(digit), "tv", f"Number{digit}"] for digit in (*range(1, 10), 0)]


def test_a_keypad_on_an_activity_s_pages_stays_buttons(tmp_path):
    project = _keypad_project(soft_buttons=[["Menu", "tv", "Menu"], *KEYPAD])
    activity = _imported(generate.build(project)["image"], tmp_path)["activities"][0]
    assert [button[0] for button in activity["soft_buttons"]] == \
        ["Menu", *(button[0] for button in KEYPAD)]
    assert not activity.get("image_buttons")


def test_favourites_and_a_keypad_come_back_as_the_two_sets_they_are(tmp_path):
    # the second page of favourites dials nothing, and the buttons hold digits and a button
    # with a name of its own that sends one
    favourites = [[f"Station {number}", "channel", str(number), None] for number in range(11, 17)]
    favourites.append(["Guide", "command", ["tv", "Guide"], None])
    project = _keypad_project(soft_buttons=[*KEYPAD, ["One", "tv", "Number1"]],
                              image_buttons=favourites)
    activity = _imported(generate.build(project)["image"], tmp_path)["activities"][0]
    assert [button[0] for button in activity["soft_buttons"]] == \
        [*(button[0] for button in KEYPAD), "One"]
    assert [(item[0], item[1]) for item in activity["image_buttons"]] == \
        [(item[0], item[1]) for item in favourites]
