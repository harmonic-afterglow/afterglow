"""The Harmony 880 and its relatives: a project built into a configuration, offline
(backends/harmony_880/generate.py), and the firmware's rules a build is held against
(rules.py). A build is read back with the importer, which was made for Logitech's own.
"""
from __future__ import annotations

import copy
import datetime
import functools
import itertools
import json
import sys

import pytest

import projects
from afterglow import backends, ezhex, imaging, ir_signal, limits, remotes
from afterglow.backends.harmony_880 import (
    arch10, arch10_reading, artwork, backend, container, generate, importing, keys, reading, rules,
    typeset, wiring)
from afterglow.build_service import find_scaffold
from conftest import ROOT, donors_of

OURS = {"harmony-880": 15, "harmony-885": 17, "harmony-880-pro": 39, "harmony-785": 45,
        "harmony-720": 44, "harmony-890": 19, "harmony-895": 23}
ARCH_10 = ("harmony-890", "harmony-895")
WHEN = datetime.datetime(2026, 12, 22, 12, 34)
ON_FOLDER = ROOT / "src" / "afterglow" / "scaffolds"
ARCH_8 = sorted((ROOT / "configs" / "880").glob("*.ezhex"))
THEIRS = ARCH_8 + sorted((ROOT / "configs" / "890").glob("*.ezhex"))
sys.path.insert(0, str(ROOT / "tools"))
needs_configs = pytest.mark.skipif(not ARCH_8, reason="no arch-8 configurations in configs/880")


def household(remote="harmony-880", **settings) -> dict:
    project = projects.project_for(remote)
    project["settings"] = {"remote": remote, **settings}
    return project


def made(project) -> dict:
    remote = project["settings"]["remote"]
    return generate.build(project, find_scaffold(remote), OURS[remote], when=WHEN)


@functools.lru_cache(maxsize=1)
def plain() -> bytes:
    """The household's image, for the tests that change nothing in the project."""
    return made(household())["image"]


def back(project, logos=None) -> tuple[dict, list[str]]:
    return read(made(project)["image"], project["settings"]["remote"], logos)


def read(payload, remote, logos=None) -> tuple[dict, list[str]]:
    reader = arch10_reading if arch10.is_one(payload) else importing
    return reader.read_project(payload, keys.SKINS[OURS[remote]], logos)


def image_of(project) -> reading.Image:
    return reading.Image(backend.in_arch8(made(project)["image"]),
                         keys.SKINS[OURS[project["settings"]["remote"]]])


def titles(image) -> list:
    return [image.title(screen) for screen in range(len(image.screens))]


# --- the image

@pytest.mark.parametrize("remote", OURS)
def test_every_byte_of_a_build_belongs_to_a_structure(remote):
    payload = made(household(remote))["image"]
    layout = backend.read_layout(payload)
    assert (layout.unread_bytes, dict(layout.refused)) == (0, {})
    form = arch10 if remote in ARCH_10 else container
    assert form.rewrite(layout) == payload
    assert layout.of("identity")[0].fields["skin"] == OURS[remote]


def test_the_same_project_builds_the_same_image_twice():
    assert made(household())["image"] == made(household())["image"]


@pytest.mark.parametrize("remote", OURS)
def test_a_build_with_nothing_in_it_still_follows_the_rules(remote):
    project = {"devices": [], "activities": [], "settings": {"remote": remote}}
    assert rules.broken(made(project)["image"]) == []


def test_the_types_come_back_from_the_pictures_in_the_menus():
    project = household()
    found, notes = back(project)
    assert [entry["type"] for entry in found["devices"]] == [
        entry["type"] for entry in project["devices"]]
    assert [entry["type"] for entry in found["activities"]] == [
        entry["type"] for entry in project["activities"]]
    # a television's picture is also a monitor's
    assert len(notes) == 1 and notes[0].endswith("check their type: Living Room TV")


def test_a_type_that_shares_its_picture_is_said_when_it_comes_back():
    project = household()
    project["devices"][0]["type"] = "Monitor"
    _found, notes = back(project)
    assert any("check their type" in note and "Living Room TV" in note for note in notes)


@pytest.mark.parametrize("columns", ["1", "2"])
def test_the_menus_have_the_columns_that_were_chosen(columns):
    found, _notes = back(household(menu_columns=columns))
    assert found["settings"]["menu_columns"] == columns
    assert [entry["label"] for entry in found["devices"]] == [
        "Living Room TV", "AV Receiver", "Blu-ray Player"]


def test_the_settings_of_the_remote_come_back():
    chosen = {"backlight_timeout": "7", "tilt": "off", "time_format": "Military",
              "remote_assistant": False, "menu_icons": "off", "menu_columns": "1"}
    found, _notes = back(household(**chosen))
    assert found["settings"] == {**chosen, "locale": "enu"}


def test_an_empty_place_on_a_page_stays_empty():
    project = household()
    project["activities"][0]["soft_buttons"][1:1] = [None, None]
    found, _notes = back(project)
    buttons = found["activities"][0]["soft_buttons"]
    assert [button and (button["label"] if isinstance(button, dict) else button[0])
            for button in buttons] == ["Guide", None, None, "Movie Night"]


def test_a_device_kept_on_is_never_switched():
    project = household()
    project["devices"][1]["always_on"] = True
    found, _notes = back(project)
    assert [bool(entry.get("always_on")) for entry in found["devices"]] == [
        False, True, False]


def test_a_name_with_an_accent_is_drawn_and_read():
    project = household()
    project["devices"][2]["label"] = "Lecteur \u00e9t\u00e9"
    found, _notes = back(project)
    assert found["devices"][2]["label"] == "Lecteur \u00e9t\u00e9"


# --- what is sent

def commands(project, device: int) -> list[dict]:
    """The fields of every command record of a device, whose pointer leads seven bytes in."""
    layout = container.read(made(project)["image"])
    table = layout.blocks[(layout.blocks[(0, "header")].fields["sections"][5],
                           "device table")]
    group = layout.blocks[(table.fields["targets"][device], "command table")]
    return [layout.blocks[(target - 7, "command")].fields
            for target in group.fields["targets"]]


def test_a_power_command_is_sent_once_however_long_its_key_is_held():
    project = household()
    project["activities"][0]["hard_macros"]["Menu"] = [["command", "amp", "PowerToggle"]]
    project["devices"][1]["commands"] = [
        row for row in project["devices"][1]["commands"] if row[0] == "PowerToggle"]
    project["devices"][1]["inputs"] = []
    for activity in project["activities"]:
        activity["enter"] = [step for step in activity["enter"] if step[1] != "amp"]
        activity.pop("image_buttons", None)
    image = image_of(project)
    # every record the key, the page and the power state send has no part for a held key
    assert all(hold is None for fields in commands(project, 1)
               for _press, hold, _tail in fields["groups"])
    assert len(image.contexts) > rules.PLATFORM_CONTEXTS


def test_a_command_from_a_key_repeats_and_one_in_a_sequence_does_not():
    records = [fields["groups"][0] for fields in commands(household(), 2)]
    assert {hold is None for _press, hold, _tail in records} == {True, False}


def test_a_long_sequence_waits_between_its_codes_and_fits_the_queue():
    project = household()
    long = [step for _time in range(30) for step in (
        ["command", "tv", "Menu"], ["delay", "tv", 1500])]
    project["activities"][0]["hard_macros"]["Exit"] = long
    found, _notes = back(project)
    assert found["activities"][0]["hard_macros"]["Exit"] == [
        [step[0], found["devices"][0]["id"], *step[2:]] for step in long]


# --- pictures

def picture(path, colour, size=(128, 160)):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(imaging.encode([[(*colour, 255)] * size[0]] * size[1]))
    return path.name


@pytest.fixture
def logos(tmp_path, monkeypatch):
    from afterglow import paths
    monkeypatch.setattr(paths, "logos_dir", lambda: tmp_path / "Logos")
    (tmp_path / "Logos").mkdir()
    return tmp_path / "Logos"


def colour_of(path) -> tuple:
    return imaging.decode(path.read_bytes())["rows"][80][64][:3]


@pytest.mark.parametrize("count", [1, 2, 3, 8])
def test_the_owners_pictures_go_there_and_back(count, logos):
    colours = [(8 * number, 0, 248) for number in range(count)]
    project = household(
        background_picture=picture(logos / "mine.png", (248, 0, 0)),
        slideshow_pictures=[picture(logos / f"s{number}.png", colour)
                            for number, colour in enumerate(colours)])
    found, _notes = back(project, logos / "Imported")
    settings = found["settings"]
    assert colour_of(logos / settings["background_picture"]) == (255, 0, 0)
    seen = [colour_of(logos / name) for name in settings["slideshow_pictures"]]
    assert len(seen) == count and all(blue == 255 for _red, _green, blue in seen)
    assert [red for red, _green, _blue in seen] == sorted(red for red, _g, _b in seen)


def test_a_picture_that_is_gone_is_said_and_the_remotes_own_is_used(logos):
    built = made(household(background_picture="gone.png"))
    assert any("gone.png" in note for note in built["skipped"])


def test_a_favourite_is_drawn_by_its_logo_or_its_name(logos):
    project = household()
    project["activities"][0]["image_buttons"][0][3] = picture(
        logos / "one.png", (0, 252, 0), (64, 32))
    found, _notes = back(project, logos / "Imported")
    first, second = found["activities"][0]["image_buttons"]
    assert first[1:3] == ["channel", "101"] and first[3]
    assert second == ["News", "channel", "231", None]


# --- words

def test_letters_the_typeface_draws_alike_come_back_as_they_were():
    project = household()
    names = ["2Off", "20", "O", "OK", "Il", "Band 0O"]
    project["activities"][0]["soft_buttons"] = [[name, "bd", "Popcorn"] for name in names]
    found, _notes = back(project)
    assert [button[0] for button in found["activities"][0]["soft_buttons"]] == names


@pytest.mark.parametrize("before", [[], ["Guide"]], ids=["left", "right"])
def test_a_label_of_two_long_words_stays_in_its_own_column(before):
    project = household()
    labels = [*before, "Volgende voorinst..", *["Guide"] * (1 - len(before))]
    project["activities"][0]["soft_buttons"] = [[name, "bd", "Popcorn"] for name in labels]
    found, _notes = back(project)
    first, second = (button[0] for button in found["activities"][0]["soft_buttons"])
    assert "Guide" in (first, second)
    assert (second if before else first).startswith("Volgende voorins")


def test_an_input_is_named_by_help_though_its_devices_name_is_long():
    project = household()
    project["devices"][1]["label"] = "AV-ontvanger-Woonkamer"
    project["devices"][1]["inputs"] = [["CBL/SAT", "InputCd"], ["TV", "InputTv"]]
    project["activities"][2]["enter"] = [["input", "amp", "CBL/SAT"]]
    found, _notes = back(project)
    assert found["devices"][1]["inputs"][0][0] == "CBL/SAT"


def test_a_state_an_activity_sets_beside_the_input_comes_back_and_help_asks_for_it():
    project = household()
    project["devices"][0]["control_states"] = [
        {"id": "InputType", "values": ["Tuner", "Digital"], "select": {
            "Tuner": {"steps": ["InputHdmi2"]},
            "Digital": {"steps": ["InputHdmi1", {"set": "List", "to": "First"}]}}},
        {"id": "List", "values": ["First", "Second"], "next": ["InputHdmi1"]},
        {"id": "Tint", "values": ["Warm", "Cold"], "next": ["Mute"]}]
    project["devices"][0]["inputs"] = [
        ["One", [{"set": "InputType", "to": "Tuner"}]],
        ["Two", [{"set": "InputType", "to": "Digital"}]]]
    tv = project["devices"][0]["id"]
    project["activities"][0]["enter"] = [["input", tv, "Two"], ["state", tv, "Tint", "Cold"],
                                         ["state", tv, "Tint", "Green"]]
    built = made(project)
    assert any("has no state Tint=Green" in note for note in built["skipped"])
    found, _notes = importing.read_project(built["image"], keys.SKINS[15])
    enter = [step[:1] + step[2:] for step in found["activities"][0]["enter"]
             if step[0] in ("input", "state")]
    # Help names the input by the value its state has
    assert enter == [["input", "Digital"], ["state", "Tint", "Cold"]]
    image = reading.Image(built["image"], keys.SKINS[15])
    asked = " ".join(item["text"] for screen in image.screens for slot in screen["slots"]
                     for item in image.page_text(slot["program_offset"]))
    # the state the activity sets, and the one its input does, but not the input's own list
    assert "Tint set to Cold" in asked and "InputType set to Digital" in asked
    assert "List set to" not in asked


def test_a_long_question_of_help_is_cut_where_it_is_seen_to_be():
    project = household()
    project["devices"][0]["label"] = "The Television " * 6
    image = image_of(project)
    asked = [item["text"] for screen in image.screens for slot in screen["slots"]
             for item in image.page_text(slot["program_offset"])]
    assert any(text.endswith("..") for text in asked)


def test_a_language_with_no_translation_is_built_in_english_and_said():
    built = made(household(locale="deu"))
    assert any("no translation" in note for note in built["skipped"])
    assert not made(household(locale="enu"))["skipped"]


def test_the_template_and_the_english_catalogue_are_the_modules_own():
    from afterglow.backends.harmony_880 import catalogue
    assert (catalogue.LOCALE_DIR / f"{catalogue.DOMAIN}.pot").read_text("utf-8") \
        == catalogue.template()
    english = (catalogue.LOCALE_DIR / "en.po").read_text("utf-8")
    assert catalogue.english_catalogue(english) == english


def test_the_layout_marks_a_favourites_name_that_will_be_cut():
    profile = remotes.get("harmony-880")
    short, none, long = backends.drawn_labels(
        profile, household(), "favourites", ["News", None, "Internationalisation Channel"])
    assert short == {"lines": ["News"], "cut": False}
    assert none is None
    assert long["cut"]


# --- the scaffold

def test_the_remotes_with_one_screen_draw_one_set_of_pictures():
    for remote in OURS:
        manifest = json.loads((ON_FOLDER / remote / "assets.json").read_text())
        assert (ON_FOLDER / remote / "NOTICE.md").is_file()
        if remote in ("harmony-885", "harmony-880-pro"):
            assert manifest["shares"] == "harmony-880"
    assert json.loads((ON_FOLDER / "harmony-895" / "assets.json").read_text())["shares"] \
        == "harmony-890"


def test_the_890_has_its_own_marks_for_sending_and_the_880s_other_pictures():
    ours, theirs = (artwork.manifest(ON_FOLDER / remote)["pictures"]
                    for remote in ("harmony-890", "harmony-880"))
    own = {role for role, entry in ours.items() if not entry["file"].startswith("../")}
    assert own == {"status/radio-sending", "status/signal-sending"}
    assert ours.keys() - theirs.keys() == {"status/radio-sending", "status/radio-idle"}
    assert theirs.keys() - ours.keys() == {"note", "note-yes", "note-no"}


def test_the_785_has_its_own_frames_and_slides_and_the_880s_other_pictures():
    folder = ON_FOLDER / "harmony-785"
    ours, theirs = (artwork.manifest(ON_FOLDER / remote)["pictures"]
                    for remote in ("harmony-785", "harmony-880"))
    assert ours.keys() == theirs.keys()
    own = {role for role, entry in ours.items() if not entry["file"].startswith("../")}
    assert own == {"frame-left", "frame-right", "frame-wide", "slide-1", "slide-2", "slide-3"}
    assert all((folder / entry["file"]).is_file() for entry in ours.values())


def test_a_785s_pages_hold_six_buttons_three_rows_high():
    image = image_of(household("harmony-785"))
    pages = [image.page_buttons(slot) for screen in image.screens for slot in screen["slots"]]
    assert {cell for page in pages for cell, _entry, _lines in page} == set(range(6))
    assert not {row["key_code"] for context in image.contexts for row in context["rows"]
                if row["key_code"] & 0x80 and row["key_code"] not in image.keypad.cells
                and image.keypad.name_of(row["key_code"]) is None}


def test_without_a_media_key_a_button_opens_the_favourites_and_their_last_leads_back(logos):
    project = household("harmony-785")
    activity = next(entry for entry in project["activities"] if entry.get("image_buttons"))
    image = image_of(project)
    texts = [[reading.join(lines, words=True) for slot in screen["slots"]
              for _cell, _entry, lines in image.page_buttons(slot)] for screen in image.screens]
    assert any(row[-1:] == ["Favorite Channels"] for row in texts)
    assert any(row[-1:] == ["Exit"] and len(row) == len(activity["image_buttons"]) + 1
               for row in texts)
    again, _notes = back(project, logos)
    found = next(entry for entry in again["activities"] if entry["label"] == activity["label"])
    assert len(found["image_buttons"]) == len(activity["image_buttons"])
    assert "Favorite Channels" not in str(found.get("soft_buttons"))


@pytest.mark.parametrize("remote", ["harmony-880", "harmony-785"])
def test_a_logo_of_any_size_comes_back_from_a_favourites_cell(remote, logos):
    logos.mkdir(parents=True, exist_ok=True)
    for size in ((64, 32), (30, 20)):
        (logos / "news.png").write_bytes(imaging.encode(
            [[(200, 10, 10, 255)] * size[0]] * size[1]))
        project = household(remote)
        activity = next(entry for entry in project["activities"] if entry.get("image_buttons"))
        activity["image_buttons"] = [["News", "channel", "15", str(logos / "news.png")]]
        again, _notes = back(project, logos / f"again-{size[0]}")
        found = next(entry["image_buttons"] for entry in again["activities"]
                     if entry.get("image_buttons"))
        assert found[0][3]


def test_the_input_a_television_comes_on_at_is_noted_without_sending_it():
    """Else the first activity that wants another could find it chosen already."""
    project = household()
    television = next(entry for entry in project["devices"] if len(entry.get("inputs") or ()) > 1)
    television["input_after_power_on"] = television["inputs"][1][0]
    again, _notes = back(project)
    found = next(entry for entry in again["devices"] if entry["label"] == television["label"])
    assert found["input_after_power_on"] == found["inputs"][1][0]
    assert found["inputs"] == next(entry for entry in back(household())[0]["devices"]
                                   if entry["label"] == television["label"])["inputs"]


@pytest.mark.parametrize("lines, name", (
    (["LAMP", "ON/OFF"], "LAMP ON/OFF"), (["Power", "Toggle"], "PowerToggle"),
    (["DVD", "Recorder"], "DVDRecorder")))
def test_two_words_in_capitals_keep_their_space(lines, name):
    assert reading.join(lines) == name


def test_arrows_in_a_label_are_drawn_and_read_back():
    project = household()
    activity = project["activities"][0]
    activity["soft_buttons"][0][0] = "TV \u25b2"
    again, _notes = back(project)
    assert again["activities"][0]["soft_buttons"][0][0] == "TV \u25b2"


def test_every_type_a_project_can_have_is_in_the_notices_groups():
    """A type with no picture is one the notice says has none."""
    folder = ON_FOLDER / "harmony-880"
    notice = (folder / "NOTICE.md").read_text("utf-8")
    known = remotes.get("harmony-880").vocabulary
    kinds = {"devices": known["device_types"],
             "activities": [value for _label, value in known["activity_types"]]}
    for kind, types in kinds.items():
        for name in types:
            assert name in notice, name
            drawn = (folder / "images" / "icons" / kind / f"{name}.png").is_file()
            assert drawn != (name in ("VirtualTeletext", "VirtualGeneric")), name


def test_keys_a_remote_has_besides_the_880s_are_in_every_row_for_any_key():
    source = wiring.load(ON_FOLDER / "harmony-880")
    more = wiring.with_keys(source, ["9d", "bc"], "bd")
    rows = [row for context in more["contexts"] for row in context["rows"]
            if "bd" in str(row[0]).split()]
    assert rows and all("bc" in row[0].split() for row in rows)


# --- the firmware's rules

def broken(change) -> list[str]:
    """What the rules say of a build after ``change`` was made to its layout."""
    layout = container.read(plain())
    change(layout)
    return rules.broken(container.rewrite(layout))


def lists_of(layout) -> list:
    return [block for block in layout.of("actions") if block.fields["atoms"]]


def set_first(layout, atom) -> None:
    """Put ``atom`` in place of the first instruction of a list that nothing copies."""
    header = layout.blocks[(0, "header")].fields["sections"]
    table = layout.blocks[(header[11], "action table")].fields["targets"]
    block = layout.blocks[(table[-1], "actions")]
    block.fields["atoms"] = [atom, *block.fields["atoms"][1:]]


@pytest.mark.parametrize("atom, said", [
    ((0xFFFE, 0x7F), "names action list 65534"), ((0x0FFF, 0x7E), "names screen 4095"),
    ((0x0063, 0xFF), "names variable 127"), ((0x6300, 0x7D), "names device 99"),
    ((0x00FF, 0x7D), "sends command 255 of device 0"), ((0x0065, 0x7C), "waits 101 tenths"),
    ((0xFFC8, 0x1F), "names context 200"), ((0xEBC8, 0x1F), "names timer 200"),
    ((0xC800, 0x72), "names value map 200"), ((0x0FFF, 0x73), "names program 4095"),
    ((0x0000, 0x6F), "the firmware has not"), ((0xFF00, 0x07), "the firmware has not"),
    ((0xC000, 0x3F), "the firmware has not"), ((0x6000, 0x0F), "the firmware has not"),
    ((0x0100, 0x1F), "the firmware has not"),
], ids=lambda value: value if isinstance(value, str) else f"{value[1]:02X}-{value[0]:04X}")
def test_an_instruction_that_leads_nowhere_is_refused(atom, said):
    problems = broken(lambda layout: set_first(layout, atom))
    assert any(said in problem for problem in problems), problems


def test_a_list_that_runs_itself_is_refused():
    def change(layout):
        header = layout.blocks[(0, "header")].fields["sections"]
        table = layout.blocks[(header[11], "action table")].fields["targets"]
        set_first(layout, (len(table) - 1, rules.CALL))
    assert any("runs itself" in problem for problem in broken(change))


def test_variables_past_the_memory_there_is_are_refused(monkeypatch):
    image = plain()
    monkeypatch.setattr(rules, "VARIABLE_BYTES", 20)
    assert any("bytes of memory" in problem for problem in rules.broken(image))
    # a build says it of the project before that
    with pytest.raises(limits.TooMuch, match="Remove devices"):
        made(household())


def test_a_list_past_the_queue_is_refused(monkeypatch):
    image = plain()
    monkeypatch.setattr(rules, "QUEUE", 3)
    assert any("places in the queue" in problem for problem in rules.broken(image))


def test_a_transmitter_event_left_unanswered_is_refused():
    def change(layout):
        for block in layout.of("bindings"):
            rows = block.fields["rows"]
            block.fields["rows"] = [
                (*row[:-3], 0, 0, 0) if row[-4] == rules.SEND_EVENT else row for row in rows]
    assert any("holds the transmitter" in problem for problem in broken(change))


def test_an_image_past_the_flash_there_is_is_refused(monkeypatch):
    monkeypatch.setattr(rules.Check, "most_bytes", 1000)
    with pytest.raises(rules.Refused, match="the remote holds 1,000"):
        made(household())


def test_a_refusal_lists_what_is_wrong_and_counts_the_rest():
    said = str(rules.Refused([f"thing {number}" for number in range(12)]))
    assert "thing 7" in said and "thing 8" not in said and "and 4 more" in said


# --- behind the backend contract

def test_more_devices_than_were_ever_seen_are_refused():
    project = household()
    project["devices"] = [{**copy.deepcopy(project["devices"][0]), "id": f"d{number}",
                           "label": f"TV {number}"} for number in range(17)]
    project["activities"], project["power_off_all"] = [], None
    with pytest.raises(limits.TooMuch, match="17 devices"):
        made(project)
    rows = limits.most(backend.limits(project, remotes.get("harmony-880")))
    assert (rows["devices"].used, rows["devices"].maximum) == (17, 16)


@pytest.mark.parametrize("remote", OURS)
def test_a_build_is_a_file_of_its_own_remote(remote, tmp_path):
    profile = remotes.get(remote)
    context = backends.BuildContext(root=tmp_path, log=lambda _line: None,
                                    find_scaffold=find_scaffold)
    built = backend.build_project(household(remote, out_file="mine"), profile, context)
    assert built.artifact == tmp_path / "mine.EZHex"
    found = ezhex.read(built.artifact.read_bytes())
    assert remotes.identify(found.header).id == remote
    assert backend.space_used(found.payload) == {"image": built.metadata["size"]}
    assert backend.afterglow_built(found.payload) is True


def test_what_a_write_would_change_is_said_by_section():
    one, two = (made(household(backlight_timeout=seconds))["image"] for seconds in "57")
    same, other = (backend.compare_payloads(one, image, None) for image in (one, two))
    assert same["changed"] == [] and other["changed"]
    assert same["unchanged"] == len(other["changed"]) + other["unchanged"]


def _blocks_of(project, name="Ending"):
    """The words of a built command's press, repeat and ending, for each of its records."""
    built = made(project)["image"]
    layout, skin = container.read(built), OURS[project["settings"]["remote"]]
    shown, _notes = importing.read_project(built, keys.SKINS[skin])
    assert any(name in device["signals"] for device in shown["devices"])
    return [[layout.blocks[(part, "waveform")].fields["words"] if part else None
             for part in group]
            for block in layout.of("command") for group in block.fields["groups"]]


@pytest.mark.parametrize("repeats", (0, 2))
def test_a_code_sent_once_has_its_ending(repeats):
    """The firmware sends an ending only after a repeat, so a code with none would stop
    before it [seen in the application running in an emulator]."""
    ending = [777, -30000]
    project = {"devices": [{
        "id": "d", "label": "TV", "type": "Television", "commands": [["Ending", "Ending"]],
        "signals": {"Ending": {
            "schema": "afterglow-ir-signal/1", "kind": "waveform", "name": "Ending",
            "carrier_hz": 38000, "pulses_us": [9000, -4500, *[600, -20000] * (repeats // 2),
                                               *ending],
            "sections": {"intro_pulses": 2, "repeat_pulses": repeats,
                         "release_pulses": len(ending)}}}}],
        "activities": [{"id": "0", "label": "Watch", "type": "VirtualTelevisionN",
                        "enter": [["command", "d", "Ending"]]}],
        "settings": {"remote": "harmony-880"}}
    mark = 0x8000 | 777
    once = [group for group in _blocks_of(project) if group[1] is None]
    assert once and all(mark in press and end is None for press, _repeat, end in once)
    held = [group for group in _blocks_of(project) if group[1] is not None]
    assert bool(held) == bool(repeats)
    assert all(mark not in press and mark in end for press, _repeat, end in held)


def test_the_cable_coming_out_leaves_a_note_of_the_assistants_where_it_is():
    """With Off running, the map that brings an activity's screen back has nothing to run,
    as in Logitech's."""
    image = image_of(household(assistant=True))
    count = len(household()["activities"])
    cases = [[value for value, _target in block.fields["cases"]]
             for block in container.read(image.payload).of("value map")]
    assert list(range(count)) in cases


@pytest.mark.parametrize("name", ("Amp Input", "AmpInputSource", "Viera Cast"))
def test_a_name_that_fits_one_line_is_two_words_when_it_takes_two(name):
    widths = {"Amp": 26, "Input": 30, "AmpInput": 56, "Source": 38, "Viera": 30, "Cast": 26}
    first, second = name.split() if " " in name else ("AmpInput", "Source")
    items = [{"x": 3, "y": y, "text": text, "width": widths[text]}
             for y, text in ((29, first), (42, second))]
    assert reading.join(reading.cell_lines(items, (0,), 32)) == name


@pytest.mark.parametrize("name,lines", (
    ("TuneDown", ["Tune", "Down"]), ("Amp Input", ["Amp ", "Input"]),
    ("NextInput", ["NextInput"]), ("Watch TV", ["Watch TV"]), ("InputTape1", ["InputTape", "1"]),
    ("MouseLDown", ["Mouse", "LDown"]), ("Watch a DVD", ["Watch a", "DVD"]),
    ("Homeroom", ["Homeroom"])))
def test_a_name_takes_two_lines_where_logitechs_builder_gave_it_two(name, lines):
    """The scaffold's typeface is narrower, and would draw some of these on one."""
    folder = find_scaffold("harmony-880")
    manifest = artwork.manifest(folder)
    room = manifest["layout"]["cell"]["room"]
    fonts = typeset.Fonts(artwork.source(folder), manifest)
    assert fonts.label(name, "label", room) == lines


def test_a_broken_name_is_read_back_as_it_was():
    items = [{"x": 3, "y": y, "text": text, "width": 28}
             for y, text in ((29, "Tune"), (42, "Down"))]
    assert reading.join(reading.cell_lines(items, (0,), 32, ours=True)) == "TuneDown"


def test_the_weekdays_stay_in_the_language_they_were_in():
    from afterglow.backends.harmony_880 import remote_settings
    project = household(locale="nld")
    assert "zo" in remote_settings.clock_words(image_of(project))
    assert back(project)[0]["settings"]["locale"] == "nld"
    assert "Sun" in remote_settings.clock_words(image_of(household(locale="dan")))


def test_names_beside_the_keys_keep_logitechs_space_and_distance():
    folder = find_scaffold("harmony-880")
    fonts = typeset.Fonts(artwork.source(folder), artwork.manifest(folder))
    cell = artwork.manifest(folder)["layout"]["cell"]
    assert fonts.width(" ", "label") == 3
    # the right column's longest name begins 4 pixels after the left one's ends
    assert cell["right"] - cell["room"] - (cell["margin"] + cell["room"]) == 4


def test_the_line_below_a_right_hand_icon_starts_where_logitechs_does():
    from harmony_880_render import Screens
    built = plain()
    image, drawn = image_of(household()), Screens(built)
    menu = next(screen for screen in range(len(image.screens))
                if image.title(screen) == "Choose an Activity")
    assert len(image.page_buttons(image.screens[menu]["slots"][0])) > 1
    under = drawn.page(menu, 0)[55]
    line = under[70]
    assert [x for x in range(128) if under[x] == line] == [*range(61), *range(64, 128)]


@pytest.mark.parametrize("remote", OURS)
def test_every_key_of_the_remote_is_on_its_drawing(remote):
    profile = remotes.get(remote)
    art = profile.hard_key_art
    assert art["svg"].is_file() and set(art["keys"]) == set(profile.hard_keys)
    assert not set(art["unassignable"]) & set(profile.hard_keys)


# --- real configurations

@needs_configs
@pytest.mark.parametrize("path", THEIRS, ids=lambda path: path.stem)
def test_logitechs_own_configurations_follow_the_rules(path):
    payload = arch10.without_padding(ezhex.read(path.read_bytes()).payload)
    assert rules.broken(payload) == []
    assert backend.afterglow_built(payload) is False


def _real():
    return [(remote, path) for remote in OURS for path in donors_of(remote)]


@needs_configs
@pytest.mark.parametrize("remote, path", _real() if ARCH_8 else [])
def test_a_real_configuration_is_built_again_with_all_it_does(
        remote, path, logos):
    """What came in comes back from the build: every device and activity, power, inputs,
    keys, buttons, favourites and settings."""
    first, _notes = read(arch10.without_padding(ezhex.read(open(path, "rb").read()).payload),
                         remote, logos / "Imported")
    first["settings"]["remote"] = remote
    if any(ir_signal.through_extender(signal) for device in first["devices"]
           for signal in device["signals"].values()):
        pytest.skip("its devices are behind a wireless extender, which no build reaches")
    built = made(first)
    # only English has its words so far
    assert [note for note in built["skipped"] if "no translation" not in note] == []
    second, _notes = read(built["image"], remote, logos / "Again")

    def counted(project):
        # a name that was cut on the screen it was read from may be cut again at a letter
        # less, and a run of spaces in one that takes two lines is one space
        return [
            [(" ".join(entry["label"].replace(" ..", "..").split()),
              entry.get("power_delay"), len(entry.get("inputs") or []),
              bool(entry.get("always_on")), entry["type"]) for entry in project["devices"]],
            [(" ".join(entry["label"].split()), entry["type"], len(entry.get("enter") or []),
              len(entry.get("leave") or []), len(entry.get("soft_buttons") or []),
              len(entry.get("image_buttons") or []), len(entry.get("power_on_devices") or []))
             for entry in project["activities"]],
            {key: value for key, value in project["settings"].items()
             if key not in ("remote", "background_picture", "slideshow_pictures")}]
    if "locale" not in first["settings"]:       # a language whose weekdays nobody knows
        assert second["settings"].pop("locale") == "enu"
    assert counted(second) == counted(first)


def _status_marks(payload, marks) -> dict:
    """What the first drawing programs show for every value of the variables they turn on:
    the battery, the USB mark and the sign of a command being sent, and an 890's of the
    radio."""
    from harmony_880_render import Screens
    drawn = Screens(payload)

    def turns(program):
        for item in drawn.blocks[(program, "program")].fields["instructions"]:
            if item["opcode"] == "switch":
                yield item["selector"]
                for *_value, target in (*item["cases"], *item["ranges"]):
                    yield from turns(target)
    out = {}
    for program in drawn.programs[:5]:
        variables = tuple(sorted(set(turns(program))))
        if variables in marks:
            for values in itertools.product(*(range(8) for _ in variables)):
                rows = [[None] * 128 for _ in range(160)]
                drawn.values.update(zip(variables, values))
                drawn.run(program, rows)
                out[variables, values] = rows[:14]
    return out


@needs_configs
@pytest.mark.parametrize("remote", OURS)
def test_the_status_bar_shows_what_logitechs_does_for_every_value(remote):
    """The two pictures of the sending sign were once taken for each other: a remote at
    rest showed that it was sending [seen in the application running in an emulator]."""
    marks = {(15,), (16,), (17,), (0, 9, 14)} if remote in ARCH_10 else {(16,), (17,), (0, 9, 15)}
    theirs = {}
    for path in donors_of(remote):
        theirs.update(_status_marks(ezhex.read(open(path, "rb").read()).payload, marks))
    ours = _status_marks(made(household(remote))["image"], marks)
    assert {variables for variables, _values in ours} == marks
    assert [key for key, rows in ours.items() if rows != theirs[key]] == []


def test_words_and_plain_grounds_have_the_colours_logitech_gave_them():
    """A colour's high byte comes first: the other way round, yellow is magenta."""
    from harmony_880_render import Screens
    drawn = Screens(made(household(assistant=True))["image"])
    grounds = [drawn.page(screen)[0][0] for screen in range(len(drawn.screens))]
    assert (0, 0, 255) in grounds and (24, 227, 0) not in grounds
    words = {pixel for screen in range(len(drawn.screens)) for row in drawn.page(screen)[20:45]
             for pixel in row}
    assert (255, 222, 0) in words and (230, 28, 246) not in words
