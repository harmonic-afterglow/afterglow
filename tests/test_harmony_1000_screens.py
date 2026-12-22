"""An activity's screens on a Harmony 1000 (backends/harmony_1000/activity_screens.py):
Transport, Numbers, favourite channels and the page of buttons, built and read back."""
import copy
import importlib.util
import struct
import zlib
from pathlib import Path

import pytest

from afterglow import imaging, paths, remotes
from afterglow.backends.harmony_1000 import (
    activities, activity_screens, capacity, config, devices, generate, importing,
    ssir_sequence)
from afterglow.backends.harmony_1000 import model as M

ROOT = Path(__file__).resolve().parent.parent
SCAFFOLD = ROOT / "src" / "afterglow" / "scaffolds" / "harmony-1000"
_spec = importlib.util.spec_from_file_location("tg", ROOT / "tests" /
                                               "test_harmony_1000_generate.py")
tg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tg)

PLAYER = ["PowerOn", "PowerOff", "Play", "Pause", "Stop", "Rewind", "FastForward", "Record",
          "SkipBack", "SkipForward", "Slow", "Menu", "Guide", "Info", "Exit",
          "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "Clear", "Enter", "Select"]


def project(kind="VirtualPvr", **more):
    box = tg.device("box", "Box", "Pvr", 9, PLAYER, {"Select": "Select"}, [])
    box["screen_buttons"] = [["Info", "Info"]]
    return {"devices": [box],
            "activities": [{"id": "a", "label": "Watch", "type": kind, "control": "box",
                            "display": "box", "power_on_devices": ["box"], **more}],
            "settings": {"locale": "en"}}


def build(chosen):
    data, skipped = generate.build(chosen, directory=SCAFFOLD)
    assert skipped == []
    return config.read(data)


def screens(configuration, label="Watch") -> dict:
    """{screen: its pages' items} of an activity, in the order the menu names them."""
    menu = configuration.menu(f"{label}_Default")
    held = menu.external[8].custom()[1:]
    made = {str(name): screen for name, screen in zip(held[::2], held[1::2])}
    names = [str(name) for name in menu.external[9].custom()[1:]]
    assert set(names) == set(made)
    return {name: [generate.items_of(page.external[5])
                   for page in generate.items_of(made[name].external[3])] for name in names}


def pictures(configuration, items) -> list:
    images = configuration.user_configuration().values()["m_imageStrings"].values()[
        "m_fileNames"].items
    out = []
    for item in items:
        value = item.values().get("m_BackgroundImage")
        if item.classname.endswith("ButtonImp") and value is not None \
                and value.external[0][:1] == b"\x01":
            out.append(str(images[int.from_bytes(value.external[0][1:5], "big")])
                       .rsplit("/", 1)[-1])
    return out


def back(chosen, logos=None):
    data, _ = generate.build(chosen, directory=SCAFFOLD)
    reader = importing.Reader(data, logos)
    read = reader.project()
    assert reader.notes == []
    return read


def test_an_activity_opens_on_the_screen_logitech_gave_its_type():
    """Watch TV on the number pad, a recorder or a player on Transport, anything else on
    its page of buttons, which is all it has."""
    assert list(screens(build(project("VirtualTelevisionN")))) == [
        "WatchTvDigital_Numpad", "WatchTvDigital_Transport", "WatchTvDigital_Pushlist"]
    assert next(iter(screens(build(project("VirtualPvr"))))) == "WatchPvr_Transport"
    assert list(screens(build(project("VirtualGeneric")))) == ["Generic_Pushlist"]


def test_the_menu_names_the_screen_it_opens_on_first():
    """The toolkit shows the first by name when the menu opens, whatever the menu says is
    current: a number pad named second opened as Transport."""
    chosen = project("VirtualPvr", properties={"ActivityStartPage": "Numbers"})
    configuration = build(chosen)
    assert next(iter(screens(configuration))) == "WatchPvr_Numpad"
    menu = configuration.menu("Watch_Default")
    held = menu.external[8].custom()[1:]
    assert next(str(name) for name, screen in zip(held[::2], held[1::2])
                if screen is menu.external[10]) == "WatchPvr_Numpad"


def test_transport_and_numbers_send_the_main_device_s_commands():
    configuration = build(project())
    shown = screens(configuration)
    [transport] = shown["WatchPvr_Transport"]
    drawn = pictures(configuration, transport)
    for picture in ("play_default (52x50).png", "pause_default (84x84).png",
                    "slowmotion_default (65x44).png", "rec_default (65x44).png",
                    "menuslot001_default (63x42).png"):
        assert picture in drawn
    [numbers] = shown["WatchPvr_Numpad"]
    drawn = pictures(configuration, numbers)
    assert [name for name in drawn if name[0].isdigit()] == [
        f"{n}_default (60x45).png" for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 0)]
    five = generate.items_of(configuration.menu("Watch_Default").external[10].external[3])
    assert five                                        # it opens on a page of its own
    sent = [tg.sends(item.values()["m_action"]) for item in numbers
            if item.classname.endswith("ButtonImp")]
    assert [(0, PLAYER.index("5"))] in sent


def test_a_transport_button_with_no_command_is_left_out_and_an_edge_place_dimmed():
    """As both of Logitech's configurations have them."""
    chosen = project("VirtualTelevisionN")
    box = chosen["devices"][0]
    for name in ("Record", "Guide"):
        box["commands"] = [row for row in box["commands"] if row[0] != name]
        del box["signals"][name]
    configuration = build(chosen)
    [transport] = screens(configuration)["WatchTvDigital_Transport"]
    drawn = pictures(configuration, transport)
    assert not any(name.startswith("rec_") for name in drawn)
    guide = next(item for item in transport if tg._text(item) == "Guide")
    assert guide.values()["m_enabled"] is False and guide.values()["m_action"] is None
    exit_ = next(item for item in transport if tg._text(item) == "Exit")
    assert exit_.values()["m_enabled"] is True


def test_the_dimmed_words_are_the_project_s_language():
    chosen = project("VirtualTelevisionN")
    chosen["settings"]["locale"] = "pt"
    box = chosen["devices"][0]
    box["commands"] = [row for row in box["commands"] if row[0] != "Exit"]
    del box["signals"]["Exit"]
    [transport] = screens(build(chosen))["WatchTvDigital_Transport"]
    assert "Sair" in [tg._text(item) for item in transport]


def test_an_activity_s_own_choice_for_a_place_comes_before_the_device_s():
    chosen = project(screen_groups=[["Transport", [
        {"slot": "Play", "label": "", "device": "box", "command": "Enter"},
        {"slot": "Stop", "blank": True},
        {"slot": "SideBarLeft2", "label": "A", "device": "box", "command": "Clear"}]]])
    configuration = build(chosen)
    [transport] = screens(configuration)["WatchPvr_Transport"]
    drawn = pictures(configuration, transport)
    assert "leftmenu_slot2_cablea_default (63x38).png" in drawn
    assert not any(name.startswith("stop_") for name in drawn)
    play = next(item for item in transport
                if pictures(configuration, [item]) == ["play_default (52x50).png"])
    assert tg.sends(play.values()["m_action"]) == [(0, PLAYER.index("Enter"))]


def test_every_screen_reads_back_and_builds_the_same_again():
    first = back(project("VirtualPvr", soft_buttons=[
        ["Clear", "box", "Clear"], None, {"label": "Night", "macro": [
            ["command", "box", "Info"], ["delay", "box", 700], ["command", "box", "Exit"]]}]))
    activity = first["activities"][0]
    groups = dict(activity["screen_groups"])
    assert list(groups) == ["Transport", "Numbers", "Misc"]
    assert activity["properties"] == {
        "ControlGroup_Transport": "True", "ControlGroup_Numbers": "True",
        "ControlGroup_Misc": "True", "ActivityStartPage": "Transport"}
    assert {entry["slot"]: entry["command"] for entry in groups["Transport"]} == {
        "Play": "Play", "Pause": "Pause", "Stop": "Stop", "Rewind": "Rewind",
        "FastForward": "FastForward", "SkipBack": "SkipBack", "SkipForward": "SkipForward",
        "Record": "Record", "FrameAdvance": "Slow", "SideBarRight1": "Menu",
        "SideBarRight2": "Guide", "SideBarRight3": "Info", "SideBarRight4": "Exit"}
    assert [(entry["label"], entry["position"]) for entry in groups["Misc"]
            if "slot" not in entry] == [("Clear", 0), ("Night", 2)]
    again = back(first)
    assert again["activities"] == first["activities"]


def test_a_command_only_a_picture_sends_is_named_by_what_it_shows():
    """A play button has no words on it, and the command it sends was numbered."""
    read = back(project())
    names = [row[0] for row in read["devices"][0]["commands"]]
    assert {"Play", "Slow", "Record", "7"} <= set(names)
    assert not any(name.startswith("Command") for name in names
                   if name not in ("Command 1", "Command 2"))


def test_a_command_with_no_words_keeps_its_name_from_one_import_to_the_next():
    """It was numbered by its place in the stored codes, which a build moves."""
    chosen = project("VirtualGeneric")
    first = back(chosen)
    numbered = [row[0] for row in first["devices"][0]["commands"]
                if row[0].startswith("Command")]
    assert numbered[0] == "Command 1" and len(numbered) > 3
    second = back(first)
    assert [row[0] for row in second["devices"][0]["commands"]] == [
        row[0] for row in first["devices"][0]["commands"]]
    # a code dropped from the front moves the rest: their own order names them still
    assert set(first["devices"][0]["signals"]) == set(second["devices"][0]["signals"])


def test_the_start_shows_a_notice_until_everything_is_sent():
    configuration = build(project())
    activity = tg._activity_object(configuration, "Watch")
    steps = [M.action(a) for a in M.action_list(activity.external[0])
             if M.is_a(a, "action.Action")]
    assert steps[0].operands[0] == "Watch_ActivityStarting"
    assert steps[-1].name == "Infrared.flush"
    said = {tg._text(item) for page in generate.pages(
        configuration.menu("Watch_ActivityStarting"))
        for item in generate.items_of(page.external[5])}
    assert "Watch" in said and any(text and text.startswith("Starting Activity...")
                                   for text in said)
    # its notice is the only thing drawn over the theme's own background
    assert configuration.problems() == []


# -- favourite channels --

def favourites(**more):
    return project("VirtualTelevisionN", image_buttons=[
        ["Seven", "channel", "7", None], ["News", "channel", "101", None],
        ["Late", "macro", [["command", "box", "Info"], ["delay", "box", 900],
                           ["command", "box", "Exit"]], None],
        ["Guide", "command", ["box", "Guide"], None]], channel_confirm="Enter", **more)


def favourite_items(configuration) -> list:
    pages = screens(configuration)["WatchTvDigital_Favorites"]
    return [[item for item in page if pictures(configuration, [item])
             == ["favourite_default (108x45).png"]] for page in pages]


def test_a_favourite_dials_digits_that_wait_for_themselves_then_confirms():
    """Both of Logitech's configurations hold a second set of digits for every device
    tuned by number: sent once, never held, each after its own silence."""
    configuration = build(favourites())
    [[_seven, news, _late, _guide]] = favourite_items(configuration)
    steps = [M.describe(a) for a in M.action_list(news.values()["m_action"])]
    stored = ssir_sequence.parse(configuration.get("data/SsIr.bin"))[0]
    # power on and off, the digits 7, 1 and 0, and Enter again
    frames = [ssir_sequence.first_frame(sequence) for sequence in stored]
    again = {PLAYER[frames.index(frame)]: number for number, frame in enumerate(frames)
             if number >= len(PLAYER)}
    assert {"PowerOn", "PowerOff", "7", "1", "0", "Enter"} <= set(again)
    one = again["1"]
    assert steps == [f"Infrared.send(0, {again[name]})" for name in ("1", "0", "1", "Enter")] \
        + ["Infrared.delay(0, 1)"]
    [variant] = stored[one].variants
    assert variant.segments()[0][0] == -500_000
    assert variant.repeat_at is None and variant.shared_repeat is None
    assert ssir_sequence.first_frame(stored[one]) == \
        ssir_sequence.first_frame(stored[PLAYER.index("1")])


def test_the_pause_between_digits_is_the_device_s_own():
    chosen = favourites()
    chosen["devices"][0]["press_interkey"] = 1000
    configuration = build(chosen)
    stored = ssir_sequence.parse(configuration.get("data/SsIr.bin"))[0]
    assert stored[-1].variants[0].segments()[0][0] == -1_000_000
    read = back(chosen)
    assert read["devices"][0]["press_interkey"] == 1000
    assert "press_interkey" not in back(favourites())["devices"][0]     # the usual


def test_favourites_read_back_as_channels_and_leave_no_second_digits():
    read = back(favourites())
    activity, box = read["activities"][0], read["devices"][0]
    assert activity["image_buttons"] == [
        ["Seven", "channel", "7", None], ["News", "channel", "101", None],
        ["Late", "macro", [["command", "box", "Info"], ["delay", "box", 900],
                           ["command", "box", "Exit"]], None],
        ["Guide", "command", ["box", "Guide"], None]]
    assert activity["channel_confirm"] == "Enter"
    assert activity["properties"]["ControlGroup_Favorites"] == "True"
    assert len(box["commands"]) == len(PLAYER)


def test_the_digit_missing_from_a_whole_second_set_is_known():
    """One device of Logitech's sends nine digits from its screens and has all ten to
    dial: the one left over is the tenth."""
    chosen = project("VirtualGeneric", soft_buttons=[
        [digit, "box", digit] for digit in "123456789"], image_buttons=[
        ["All", "channel", "0123456789", None]])
    data, _ = generate.build(chosen, directory=SCAFFOLD)
    made = config.read(data)
    [stored] = ssir_sequence.parse(made.get("data/SsIr.bin"))
    # the 0 of its own gone, as if the owner had no such command
    stored[PLAYER.index("0")] = stored[PLAYER.index("Enter")]
    made.put("data/SsIr.bin", ssir_sequence.build([stored]))
    read = importing.Reader(config.write(made)).project()
    assert "0" in read["devices"][0]["signals"]
    assert read["activities"][0]["image_buttons"] == [["All", "channel", "0123456789", None]]


def test_nine_favourites_take_two_pages_of_eight():
    chosen = project("VirtualTelevisionN", image_buttons=[
        [f"Channel {n}", "channel", str(n), None] for n in range(1, 10)])
    configuration = build(chosen)
    assert [len(page) for page in favourite_items(configuration)] == [8, 1]
    first = favourite_items(configuration)[0]
    places = [(p["x"], p["y"]) for p in
              (item.values()["m_location"].values() for item in first)]
    assert places[:3] == [(51, 31), (158, 31), (51, 77)] and len(set(places)) == 8


def _png(width, height, colour):
    raw = b"".join(b"\0" + bytes(colour) * width for _ in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + \
            struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(
        ">IIBBBBB", width, height, 8, 6, 0, 0, 0)) + chunk(
        b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


@pytest.fixture
def logos(tmp_path, monkeypatch):
    folder = tmp_path / "Logos"
    folder.mkdir()
    monkeypatch.setattr(paths, "logos_dir", lambda: folder)
    return folder


def test_a_logo_is_brought_to_size_stored_once_and_read_back(logos):
    (logos / "wide.png").write_bytes(_png(90, 20, (200, 0, 0, 255)))
    (logos / "copy.png").write_bytes(_png(90, 20, (200, 0, 0, 255)))
    chosen = project("VirtualTelevisionN", image_buttons=[
        ["One", "channel", "1", "wide.png"], ["Two", "channel", "2", "copy.png"]])
    configuration = build(chosen)
    [stored] = [name for name in configuration.names() if name.endswith("(36x32).png")]
    # the remote finds a picture by its file name alone, so the name is what is in it
    assert stored.startswith("image/") and "wide" not in stored
    rows = imaging.decode(configuration.get(stored))["rows"]
    assert (len(rows[0]), len(rows)) == activity_screens.LOGO_SIZE
    assert rows[0][0][3] == 0 and rows[16][18][:3] == (200, 0, 0)      # fitted, centred
    read = back(chosen, logos / "Imported" / "mine")
    assert [entry[3] for entry in read["activities"][0]["image_buttons"]] == [
        "Imported/mine/One.png", "Imported/mine/Two.png"]
    assert (logos / "Imported" / "mine" / "One.png").read_bytes() == configuration.get(stored)


def test_a_logo_that_is_gone_is_said_and_its_name_shown_alone(logos):
    chosen = project("VirtualTelevisionN", image_buttons=[
        ["One", "channel", "1", "gone.png"]])
    data, skipped = generate.build(chosen, directory=SCAFFOLD)
    assert len(skipped) == 1 and "gone.png" in skipped[0] and "'One'" in skipped[0]
    assert config.read(data).problems() == []


def test_dialled_digits_count_as_commands_of_their_device():
    profile = remotes.get("harmony-1000")

    def used(chosen):
        return next(row.used for row in capacity.counts(chosen, profile)
                    if row.key == "commands_per_device")
    # 7, 1 and 0, and the Enter that confirms them, are stored a second time
    more = used(favourites()) - used(project())
    stored = {name: ssir_sequence.parse(build(chosen).get("data/SsIr.bin"))[0]
              for name, chosen in (("plain", project()), ("channels", favourites()))}
    assert more == len(stored["channels"]) - len(stored["plain"]) >= 4
    assert used(favourites()) == len(stored["channels"])


# -- what an import used to leave out --

def by_hand():
    """A lamp and an air conditioner with no codes for power, and a player whose input is
    chosen by hand: what Logitech's software asked about without sending anything."""
    chosen = project("VirtualGeneric")
    lamp = tg.device("lamp", "Lamp", "Light", 3, ["Scene 1"], {}, [])
    for key in ("power_on_cmd", "power_off_cmd"):
        del lamp[key]
    chosen["devices"].append(lamp)
    chosen["devices"][0]["inputs"] = [["Tuner", "Info"], ["My DVD"]]
    chosen["activities"][0].update(power_on_devices=["lamp", "box"],
                                   enter=[["input", "box", "My DVD"]])
    return chosen


def test_a_device_switched_by_hand_keeps_its_state_and_its_help_step():
    configuration = build(by_hand())
    names = configuration.menus()
    states = {M.state_name(s) for s in
              configuration.user_configuration().values()["m_states"].items}
    assert "Lamp_Power" in states
    step = "Watch_Synchronize_Step1_Lamp_PowerOn"
    assert {f"{step}.Main", f"{step}.NowWorking"} <= set(names)
    assert dict(tg.menu_buttons(configuration, f"{step}.Main"))["No"] == [
        f"{step}.NowWorking"]
    assert any(name.endswith("_Lamp_PowerOff.Main") for name in names)      # Off's
    read = back(by_hand())
    assert read["activities"][0]["power_on_devices"] == ["lamp", "box"]
    assert read["power_off_all"] == ["box", "lamp"]
    assert not any(device.get("always_on") for device in read["devices"])


def test_an_input_chosen_by_hand_keeps_its_name():
    """An input with no code came back as one with no name, and its step was dropped."""
    read = back(by_hand())
    box = next(d for d in read["devices"] if d["label"] == "Box")
    assert ["My DVD"] in box["inputs"]
    assert read["activities"][0]["enter"] == [["input", "box", "My DVD"]]


def test_a_device_with_no_power_state_is_one_that_stays_on():
    chosen = by_hand()
    chosen["devices"][1]["always_on"] = True
    read = back(chosen)
    lamp = next(d for d in read["devices"] if d["label"] == "Lamp")
    assert lamp["always_on"] is True


def test_an_activity_s_device_list_starts_with_the_device_it_is_run_from():
    chosen = copy.deepcopy(tg.project("en"))
    chosen["activities"][0].update(control="amp", power_on_devices=["tv", "amp"])
    configuration = build(chosen)
    assert [text for text, _t in tg.menu_buttons(configuration, "SelectDevice_Watch TV")][
        :2] == ["Receiver", "Living Room TV"]


# -- the owner's own pictures --

def _behind(configuration, name) -> str:
    images = configuration.user_configuration().values()["m_imageStrings"].values()[
        "m_fileNames"].items
    shown = configuration.menu(name).external[6]
    return str(images[int.from_bytes(shown.external[0][1:5], "big")])


def test_the_owner_s_background_is_behind_every_screen(logos):
    """As in the one configuration we hold whose owner had one."""
    (logos / "mine.png").write_bytes(_png(320, 240, (10, 80, 40, 255)))
    chosen = project()
    chosen["settings"]["background_picture"] = "mine.png"
    configuration = build(chosen)
    [stored] = [name for name in configuration.names() if name.startswith("image/")
                and name.count("/") == 1 and name.endswith("(320x240).png")]
    stored = stored.removeprefix("image/")
    for name in (generate.LIST_SCREEN, "Watch_Default", "Watch_ActivityStarting",
                 "Device_Box_default", "SystemOptions_Root"):
        assert _behind(configuration, name) == stored, name
    read = back(chosen, logos / "Imported" / "mine")
    assert read["settings"]["background_picture"] == "Imported/mine/Background.png"


@pytest.mark.parametrize("count", [1, 2, 5])
def test_the_slideshow_goes_round_the_owner_s_pictures(logos, count):
    names = []
    for n in range(count):
        names.append(f"p{n}.png")
        (logos / names[-1]).write_bytes(_png(320, 240, (40 * n, 9, 9, 255)))
    chosen = project()
    chosen["settings"]["slideshow_pictures"] = names
    configuration = build(chosen)
    for place in ("Docked", "Settings"):
        shown = [name for name in configuration.menus()
                 if name.startswith(f"SlideShow_{place}")]
        assert sorted(shown) == [f"SlideShow_{place}{n}" for n in range(count)]
        assert len({_behind(configuration, name) for name in shown}) == count
        for n in range(count):
            enter = configuration.menu(f"SlideShow_{place}{n}").external[3]
            assert f"SlideShow_{place}{(n + 1) % count}" in M.strings(enter)
            counts_a_round = any(M.is_a(a, "action.Action")
                                 and M.action(a).name == "State.increment"
                                 for a in M.walk(enter))
            assert counts_a_round is (n == count - 1)
    read = back(chosen, logos / "Imported" / "mine")
    assert read["settings"]["slideshow_pictures"] == [
        f"Imported/mine/Slide-{n + 1}.png" for n in range(count)]


@pytest.mark.parametrize("own", [False, True])
def test_each_picture_of_the_slideshow_shows_for_the_seconds_chosen(logos, own):
    (logos / "p.png").write_bytes(_png(320, 240, (40, 9, 9, 255)))
    chosen = project()
    if own:
        chosen["settings"]["slideshow_pictures"] = ["p.png", "p.png"]

    def waits(configuration):
        return {generate.slide_delay(configuration.menu(name)).values()["m_delay"]
                for name in configuration.menus() if name.startswith("SlideShow_")}
    assert waits(build(chosen)) == {generate.SLIDE_MS} == {3000}
    assert "slideshow_seconds" not in back(chosen, logos / "Imported" / "mine")["settings"]
    chosen["settings"]["slideshow_seconds"] = 12
    assert waits(build(chosen)) == {12_000}
    read = back(chosen, logos / "Imported" / "mine")
    assert read["settings"]["slideshow_seconds"] == 12


def test_more_slides_than_the_remote_shows_are_said():
    chosen = project()
    chosen["settings"]["slideshow_pictures"] = [f"gone{n}.png" for n in range(9)]
    _data, skipped = generate.build(chosen, directory=SCAFFOLD)
    assert any("9 pictures" in note and "8" in note for note in skipped)
    assert sum("gone" in note for note in skipped) == 8


def test_the_owner_s_pictures_count_towards_what_the_remote_holds(logos):
    (logos / "mine.png").write_bytes(_png(320, 240, (10, 80, 40, 255)))
    profile = remotes.get("harmony-1000")

    def pixels(chosen):
        return capacity.pictures(generate.build(chosen, directory=SCAFFOLD)[0],
                                 profile)["used"]
    chosen = project()
    chosen["settings"]["background_picture"] = "mine.png"
    assert pixels(chosen) == pixels(project()) + 320 * 240


# -- how a device takes a channel number (its Power & inputs page) --

def test_a_device_that_takes_channel_numbers_has_its_digits_twice():
    """Every such device in the configurations we hold does, favourites or none."""
    chosen = project()
    before = ssir_sequence.parse(build(chosen).get("data/SsIr.bin"))
    chosen["devices"][0]["numeric"] = True
    chosen["devices"][0]["press_interkey"] = 1000
    after = ssir_sequence.parse(build(chosen).get("data/SsIr.bin"))
    assert len(after[0]) == len(before[0]) + 10
    read = back(chosen)
    assert read["devices"][0]["numeric"] is True
    assert read["devices"][0]["press_interkey"] == 1000
    assert "numeric" not in back(project())["devices"][0]
    [row] = [row for row in capacity.counts(chosen, remotes.get("harmony-1000"))
             if row.key == "commands_per_device"]
    assert row.used == len(after[0])


def test_a_favourite_is_dialled_as_its_device_takes_a_number():
    chosen = project(image_buttons=[["Seven", "channel", "7", None]])
    chosen["devices"][0]["numeric"] = {"fixed": 3, "finish": "Enter"}
    lowered, _skipped = devices.lower(chosen)
    planned, _off, _said = activities.plan(chosen, lowered, remotes.get("harmony-1000"))
    [(_label, _picture, run)] = planned[0].favourites
    box = lowered[0]
    zero, seven = box.singles["0"], box.singles["7"]
    assert run == [("send", 0, zero), ("send", 0, zero), ("send", 0, seven),
                   ("send", 0, box.singles["Enter"]), ("wait", 0, 1)]
    # the activity's own confirm key goes before the device's
    chosen["activities"][0]["channel_confirm"] = "Select"
    planned, _off, _said = activities.plan(chosen, lowered, remotes.get("harmony-1000"))
    assert planned[0].favourites[0][2][-2] == ("send", 0, box.singles["Select"])


def test_help_says_to_make_sure_of_a_device_that_is_always_on():
    """The 2010 configuration has a box with no power state: its Help names it once, with
    an OK, after the devices the activity switches on. One no activity uses is not asked
    about."""
    chosen = project()
    chosen["devices"][0]["always_on"] = True
    chosen["devices"] += [tg.device("tv", "TV", "Television", 4, PLAYER, {}, []),
                          {**tg.device("hub", "Hub", "Pvr", 5, PLAYER, {}, []),
                           "always_on": True}]
    chosen["activities"][0].update(display="tv", power_on_devices=["tv"])
    configuration = build(chosen)
    steps = [name for name in configuration.menus() if "_Synchronize_" in name
             and name.startswith("Watch") and name.endswith(".Main")]
    assert sorted(steps) == ["Watch_Synchronize_Step1_TV_PowerOn.Main",
                             "Watch_Synchronize_Step2_Box_PowerOn.Main"]
    menu = configuration.menu("Watch_Synchronize_Step2_Box_PowerOn.Main")
    words = " ".join(M.strings(menu))
    assert "Make sure Box is on." in words
    assert "Watch_Synchronize_Step2_Box_PowerOn.NowWorking" not in configuration.menus()


def test_a_player_on_no_key_of_the_remote_is_still_its_activity_s_main_device():
    """Its Play and Stop are on Transport; the volume keys alone say the amplifier."""
    chosen = project("VirtualDvd")
    chosen["devices"][0] = tg.device("bd", "Player", "DvdCd", 9,
                                     ["PowerOn", "PowerOff", "Play", "Stop", "Popcorn"], {}, [])
    chosen["devices"].append(tg.device(
        "amp", "Amp", "Receiver", 5, ["PowerOn", "PowerOff", "VolumeUp", "VolumeDown"],
        {"VolumeUp": "VolumeUp", "VolumeDown": "VolumeDown"}, []))
    chosen["activities"][0].update(control="bd", display="bd", volume="amp",
                                   power_on_devices=["bd", "amp"])
    read = back(chosen)
    names = {device["id"]: device["label"] for device in read["devices"]}
    assert names[read["activities"][0]["control"]] == "Player"
    assert names[read["activities"][0]["volume"]] == "Amp"
