"""The Harmony 880 and its relatives: a configuration read whole, and read back as a
project (backends/harmony_880).

The images here are made up (harmony_880_image.py). Logitech's own are in configs/880/,
which is not in the repository: those tests skip without them.
"""
from __future__ import annotations

import struct

import pytest

import harmony_880_image as made
from afterglow import ezhex, importer, project_devices, remotes
from afterglow.backends.harmony_880 import (
    backend, container, gspm, importing, keys, labels, reading, ui_index)
from conftest import ROOT, donors_of

OURS = {"harmony-880": 15, "harmony-885": 17, "harmony-880-pro": 39, "harmony-785": 45,
        "harmony-720": 44, "harmony-890": 19, "harmony-895": 23}
# the remotes of the 880's own container, and of architecture 10's (test_harmony_880_arch10.py)
SKINS_8 = [skin for skin, keypad in keys.SKINS.items() if keypad.arch == 8]
OURS_8 = {remote: skin for remote, skin in OURS.items() if skin in SKINS_8}
ARCH_8 = sorted((ROOT / "configs" / "880").glob("*.ezhex"))
needs_configs = pytest.mark.skipif(not ARCH_8, reason="no arch-8 configurations in configs/880")


@pytest.fixture
def letters(monkeypatch):
    """The made-up image's letters, in place of Logitech's faces."""
    monkeypatch.setattr(labels, "known_shapes", lambda: made.letters(made.image()))


def read(skin=15, assistant=True, logos=None):
    return importing.read_project(made.image(skin, assistant), keys.SKINS[skin], logos)


def device(project, label):
    return next(entry for entry in project["devices"] if entry["label"] == label)


# --- the container

@pytest.mark.parametrize("skin", SKINS_8)
def test_every_byte_of_an_image_is_read_and_written_again(skin):
    payload = made.image(skin)
    layout = container.read(payload)
    assert (layout.unread, dict(layout.refused)) == ([], {})
    assert container.rewrite(layout) == payload
    assert layout.of("identity")[0].fields == {"skin": skin, "version": 13}


def test_the_build_date_counts_its_days_from_nought():
    # 2011-01-04 was a Tuesday: the month's day 3, January 0, and 2 with Sunday 0
    stamp = container.read(made.image()).of("build date")[0].fields
    assert (stamp["year"], stamp["month"], stamp["day"], stamp["weekday"]) == (11, 0, 3, 2)


def test_bytes_no_structure_owns_are_kept_and_counted():
    body = made.household()
    body.add("something", b"\xab\xcd\xef")
    payload = made.seal(body.bytes())
    layout = container.read(payload)
    assert layout.unread == [(body.at["something"], b"\xab\xcd\xef")]
    assert layout.report()["unread_bytes"] == 3
    assert container.rewrite(layout) == payload


def test_a_structure_that_does_not_decode_is_named_and_its_bytes_kept():
    body = made.household()
    data = bytearray(body.bytes())
    data[body.at["command 0 3"] + 7] = 9                # not a command record's class
    payload = made.seal(bytes(data))
    layout = container.read(payload)
    assert dict(layout.refused) == {"command": 1}
    assert layout.unread_bytes >= 21
    assert container.rewrite(layout) == payload


@pytest.mark.parametrize("at, said", [
    (0, "magic"), (8, "header constant"), (0x5F, "WLWL"), (0x200, "checksum"),
    (0x0C + 4 * 8, "section 8 is not empty")])
def test_a_damaged_image_is_refused(at, said):
    payload = bytearray(made.image())
    payload[at] ^= 0xFF
    if said.startswith("section"):
        payload = bytearray(made.seal(bytes(payload[:-gspm.TRAILER_SIZE])))
    with pytest.raises(ValueError, match=said):
        container.read(bytes(payload))


def test_sealing_a_body_gives_the_checksum_the_layout_document_describes():
    payload = made.image()
    assert gspm.seal(payload[:-gspm.TRAILER_SIZE]) == payload


# --- drawing

def test_opcode_three_copies_a_part_of_a_picture():
    program = bytes([3, 0, 12, 0, 12, 128, 148]) + made.u24(made.BASE + 0x20) + b"\0"
    items = ui_index.drawing_program(program + bytes(0x40), 0)["instructions"]
    assert items[0] == {"offset": 0, "opcode": "picture_region", "x": 0, "y": 12,
                        "source_x": 0, "source_y": 12, "width": 128, "height": 148,
                        "target": 0x20}
    assert items[1]["opcode"] == "end"


def test_the_ones_call_opcodes_are_not_this_remotes():
    read = ui_index.drawing_program(bytes([0x16, 0, 0, 0, 0]), 0)
    assert read["stopped"] not in ("end", "jump")


# --- letters

@pytest.mark.parametrize("before, characters, after, meant", [
    ("", "Il", "n", "I"), ("Leve", "Il", " ", "l"), ("HDM", "Il", " ", "I"),
    ("1", "0O", "0", "0"), ("B", "0O", "D", "O")])
def test_look_alike_letters_are_told_by_what_is_beside_them(before, characters, after, meant):
    assert labels._by_neighbours(characters, before, after) == meant


def test_the_first_numbered_of_two_look_alikes_is_the_small_l():
    # the firmware's own screens are numbered first, and say "level" before "IR"
    assert labels._settled([{4: "Il", 9: "Il", 5: "a"}]) == {4: "l", 9: "I", 5: "a"}


def test_no_shape_is_filed_under_two_characters():
    from afterglow.backends.harmony_880 import glyph_shapes
    listed = [shape for shapes in glyph_shapes.SHAPES.values() for shape in shapes.split()]
    assert len(listed) == len(set(listed))


def test_a_letter_nothing_reads_is_a_question_mark_and_is_said(letters, monkeypatch):
    table = {shape: character for shape, character in made.letters(made.image()).items()
             if character != "N"}
    monkeypatch.setattr(labels, "known_shapes", lambda: table)
    project, notes = read()
    assert "?etflix" in device(project, "TV")["signals"]
    assert any("shown as '?'" in note for note in notes)


# --- keys

def test_each_remote_has_its_own_keys():
    names = {skin: keypad.name for skin, keypad in keys.SKINS.items()}
    assert names == {15: "Harmony 880", 17: "Harmony 885", 39: "Harmony 880 Pro",
                     44: "Harmony 720", 45: "Harmony 785", 19: "Harmony 890",
                     23: "Harmony 895"}
    assert keys.SKINS[15].name_of(0x94) == "UpArrow"
    assert keys.SKINS[17].name_of(0x94) == "Red"
    assert keys.SKINS[39].name_of(0x94) == "VolumeMute"
    assert keys.SKINS[15].name_of(0x14) is None           # an event, not a key
    for keypad in keys.SKINS.values():
        assert len(set(keypad.scans.values())) == len(keypad.scans)
        assert not set(keypad.scans.values()) & set(keypad.screen_keys)


@pytest.mark.parametrize("remote", OURS)
def test_a_profile_offers_the_keys_its_remote_has(remote):
    profile = remotes.get(remote)
    keypad = keys.SKINS[profile.skin]
    assert profile.model == keypad.name
    assert set(profile.vocabulary["hard_keys"]) == set(keypad.command_keys)
    assert set(profile.vocabulary["hard_key_labels"]) == set(keypad.command_keys)


# --- the project

def test_devices_come_in_the_order_the_remote_lists_them(letters):
    project, _notes = read()
    assert [entry["label"] for entry in project["devices"]] == ["Amp", "TV"]
    for entry in project["devices"]:
        project_devices.validate(entry)


def test_a_command_is_named_by_its_button_its_key_or_not_at_all(letters):
    project, _notes = read()
    television = device(project, "TV")
    names = [row[0] for row in television["commands"]]
    # two lines of one label are one word where Logitech broke it; "no name" is on no key,
    # no button and in no state, and is not given a name it does not have
    assert {"HDMI 1", "Netflix", "PowerOn", "PowerOff", "ChannelUp", "Info",
            "Command 09"} <= set(names)
    assert set(names) == set(television["signals"])
    rows = {row[0]: row[4] for row in television["commands"]}
    assert rows["ChannelUp"] == ["ChannelUp"] and rows["Info"] == ["Info"]


def test_a_command_no_action_list_sends_is_counted(letters):
    _project, notes = read()
    assert "commands left out: 1 (command without object)" in notes


def test_power_inputs_and_delays_are_the_devices(letters):
    project, _notes = read()
    television, amplifier = device(project, "TV"), device(project, "Amp")
    assert (television["power_on_cmd"], television["power_off_cmd"]) == ("PowerOn", "PowerOff")
    # the wait in the list that turns it on; what follows each send; and an input's own
    assert (television["power_delay"], television["press_interkey"],
            television["input_delay"]) == (5000, 300, 700)
    assert [name for name, _command in television["inputs"]] == ["HDMI 1", "Input2"]
    assert amplifier["power_cmd"] == "PowerToggle"


@pytest.mark.parametrize("assistant", [True, False], ids=["assistant on", "assistant off"])
def test_an_activity_is_read_past_the_remote_assistants_note(letters, assistant):
    project, _notes = read(assistant=assistant)
    watch, listen = project["activities"]
    assert (watch["label"], listen["label"]) == ("Watch TV", "Listen")
    tv, amp = (device(project, label)["id"] for label in ("TV", "Amp"))
    assert watch["power_on_devices"] == [amp, tv] and listen["power_on_devices"] == [amp]
    assert watch["enter"] == [["input", tv, "Input2"]]
    assert watch["leave"] == [["command", tv, "Info"]]
    assert (watch["control"], watch["volume"]) == (tv, amp)
    both = [["command", tv, "Input2"], ["delay", tv, 1000], ["command", amp, "VolumeMute"]]
    assert watch["soft_buttons"] == [["Movies", tv, "Input2"], None, None,
                                     {"label": "Both", "macro": both},
                                     ["Netflix", tv, "Netflix"]]
    assert watch["hard_macros"]["Number5"] == both


def test_favourites_are_channels_with_their_logos(letters, tmp_path):
    project, notes = read(logos=tmp_path / "logos")
    news, pictured = project["activities"][0]["image_buttons"]
    assert news[:3] == ["News", "channel", "15"] and news[3] is None
    # a favourite that is a picture is named by its number, and its logo is saved
    assert pictured[:3] == ["Channel 51", "channel", "51"]
    assert [path.name for path in (tmp_path / "logos").iterdir()] == ["Channel-51.png"]
    assert not any("logo" in note for note in notes)


def test_the_880_pros_mute_is_another_key(letters):
    project, _notes = read(39)
    rows = {row[0]: row[4] for row in device(project, "Amp")["commands"]}
    assert rows["VolumeMute"] == ["VolumeMute"]
    assert "VolumeMute" in project["activities"][0]["bound_keys"]


# --- signals

def words_at(payload: bytes, at: int) -> list[int]:
    out = []
    while word := struct.unpack_from("<H", payload, at)[0]:
        out.append(word & 0x7FFF if word & 0x8000 else -word)
        at += 2
    return out


def joined(pulses: list[int]) -> list[int]:
    out = []
    for pulse in pulses:
        if out and (out[-1] > 0) == (pulse > 0):
            out[-1] += pulse
        else:
            out.append(pulse)
    return out[1:] if out and out[0] < 0 else out


def differences(payload: bytes, found: importing.Devices, project: dict) -> list[int]:
    """The commands whose signal in ``project`` plays anything but what the image's own
    records do, at any length of press. Read from the raw bytes, not with the reader.

    A sequence sends a copy of a command that does not repeat: that one is the command's
    too when it plays its press, and the command's own record plays all of it."""
    def u24(at):
        return int.from_bytes(payload[at:at + 3], "little")
    own = {entry["id"]: entry for entry in project["devices"]}
    table = struct.unpack_from("<I", payload, 0x0C + 4 * 5)[0] - made.BASE
    wrong, pressed, whole = [], {}, set()
    for index in range(payload[table]):
        group = u24(table + 1 + 3 * index) - made.BASE
        for ordinal in range(struct.unpack_from("<H", payload, group + 1)[0]):
            command = index << 8 | ordinal
            if command not in found.command:
                wrong.append(command)
                continue
            where, name = found.command[command]
            signal = own[where]["signals"][name]
            record = u24(group + 3 + 3 * ordinal) - made.BASE - 7
            groups = [signal, *([signal["alternate"]] if "alternate" in signal else [])]
            tapped = same = len(groups) == payload[record + 11] \
                and 1_000_000_000 // signal["carrier_hz"] == u24(record + 1)
            for number, one in enumerate(groups):
                press, hold, tail = (
                    words_at(payload, at - made.BASE) if at else []
                    for at in (u24(record + 12 + 9 * number + 3 * part) for part in range(3)))
                # the microsecond or so that ends a block, where the key is looked at
                press, hold = (block[:-1] if block and -200 < block[-1] < 0 else block
                               for block in (press, hold))
                pulses, parts = one["pulses_us"], one.get("sections") or {}
                first = parts.get("intro_pulses", len(pulses))
                again = first + parts.get("repeat_pulses", 0)
                for times in (0, 1, 3):
                    same &= joined(press + hold * times + tail) == joined(
                        pulses[:first] + pulses[first:again] * times + pulses[again:])
                tapped &= not hold and joined(press + tail) == joined(
                    pulses[:first] + pulses[again:])
            if same:
                whole.add((where, name))
            elif tapped:
                pressed[command] = (where, name)
            else:
                wrong.append(command)
    return sorted(wrong + [command for command, of in pressed.items() if of not in whole])


def test_every_command_plays_what_its_record_does(letters):
    payload = made.image()
    found = importing.Devices(importing.Image(payload, keys.SKINS[15]))
    project, _notes = read()
    # the one no action list sends is left out, and nothing else
    assert differences(payload, found, project) == [10]
    assert "alternate" in device(project, "TV")["signals"]["Info"]


def test_a_command_that_sends_nothing_is_said(letters, monkeypatch):
    silent = [("PowerToggle", [([-5000], None, None)]), *made.AMPLIFIER[1:]]
    monkeypatch.setattr(made, "DEVICES", [made.TELEVISION, silent])
    _project, notes = read()
    assert "1 command(s) that send nothing were left out" in notes


# --- the backend and its profiles

def unpacked(folder, skin=15):
    (folder / "payload.bin").write_bytes(made.image(skin))
    (folder / ".ezhex_header").write_bytes(made.header(skin))
    return folder


def test_a_file_of_a_board_or_flash_nobody_has_shown_opens_too():
    """Every configuration held of a model names one board, which says nothing about the
    remotes nobody has shown: a file is not refused for it, and the profile's check before
    a write covers it."""
    assert remotes.identify(made.header(15, "1.9.0")).id == "harmony-880"
    other_chip = made.header(39).replace(b"0x01:0x49", b"0x1F:0xC0")
    assert remotes.identify(other_chip).id == "harmony-880-pro"


@pytest.mark.parametrize("remote, skin", OURS_8.items())
def test_a_file_opens_as_its_own_remote(remote, skin, letters, tmp_path, monkeypatch):
    monkeypatch.setenv("AFTERGLOW_HOME", str(tmp_path / "home"))
    (tmp_path / "in").mkdir()
    result = importer.import_result(unpacked(tmp_path / "in", skin), name="made up")
    assert result.project["settings"]["remote"] == remote
    assert result.preservation["validation"]["unread_bytes"] == 0
    assert result.rejected == {"native_structures": 0, "native_bytes": 0}
    assert len(result.project["activities"]) == 2


def test_the_keys_are_those_of_the_skin_the_image_names_when_its_header_names_none():
    profile = remotes.get("harmony-880")
    layout = container.read(made.image(17))
    assert backend.keypad_for(layout, None, profile) is keys.SKINS[17]
    assert backend.keypad_for(layout, made.header(39), profile) is keys.SKINS[39]


@pytest.mark.parametrize("remote", OURS_8)
def test_they_are_experimental_and_say_where_their_builds_have_run(remote):
    profile = remotes.get(remote)
    assert profile.status == remotes.EXPERIMENTAL and profile.tried == remotes.EMULATOR
    assert "only in an emulator" in profile.notes and "none has been written" in profile.notes


@pytest.mark.parametrize("remote", OURS)
def test_a_code_looked_up_for_a_project_of_theirs_is_answered(remote, letters):
    """The IR sources ask every remote's backend whether it can hold a code; without an
    answer a look-up in an 880's project stopped with an error."""
    profile = remotes.get(remote)
    signals = device(read()[0], "TV")["signals"]
    assert all(backend.capability(signal, profile)["supported"]
               for signal in signals.values())
    unmodulated = {**signals["Info"], "carrier_hz": None}
    assert not backend.capability(unmodulated, profile)["supported"]


@pytest.mark.parametrize("skin", [37, 40, 47])
def test_relatives_no_configuration_was_read_of_are_not_offered(skin):
    """The Monster AV-100 and 882, and the 890 Pro: the same architectures, other remotes."""
    with pytest.raises(remotes.UnknownRemote):
        remotes.identify(made.header(skin))
    assert skin not in keys.SKINS


# --- real configurations

@needs_configs
@pytest.mark.parametrize("path", ARCH_8, ids=lambda path: path.stem)
def test_a_real_configuration_is_read_whole_and_written_again(path):
    payload = ezhex.read(path.read_bytes()).payload
    layout = container.read(payload)
    assert (layout.unread_bytes, dict(layout.refused)) == (0, {})
    assert container.rewrite(layout) == payload


def _real():
    return [(remote, path) for remote in OURS_8 for path in donors_of(remote)]


@needs_configs
@pytest.mark.parametrize("remote, path", _real() if ARCH_8 else [])
def test_a_real_configuration_imports_with_every_command_as_it_was(
        remote, path, tmp_path, monkeypatch):
    monkeypatch.setenv("AFTERGLOW_HOME", str(tmp_path))
    result = importer.import_file(path)
    project = result.project
    payload = ezhex.read(open(path, "rb").read()).payload
    found = importing.Devices(importing.Image(payload, keys.SKINS[OURS[remote]]))
    assert differences(payload, found, project) == []
    # software of 2008 put two things on a device's own screen that a project has no place for
    assert not any("could not be read" in note or "left out" in note
                   for note in result.warnings if ": its own screen has the " not in note)
    for entry in project["devices"]:
        project_devices.validate(entry)
        assert {row[0] for row in entry["commands"]} == set(entry["signals"])
        assert all(backend.capability(signal, remotes.get(remote))["supported"]
                   for signal in entry["signals"].values())
    for activity in project["activities"]:
        assert not activity["label"].endswith(":")      # the assistant's note, not its screen


@needs_configs
def test_every_key_a_real_configuration_binds_has_a_name():
    for remote in OURS:
        for path in donors_of(remote):
            payload = backend.in_arch8(ezhex.read(open(path, "rb").read()).payload)
            keypad = keys.SKINS[OURS[remote]]
            image = reading.Image(payload, keypad)
            bound = {row["key_code"] for context in image.contexts for row in context["rows"]}
            unnamed = {code for code in bound if code & 0x80 and code not in keypad.cells
                       and keypad.name_of(code) is None}
            assert not unnamed, path
