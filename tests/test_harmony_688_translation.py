"""The Harmony 688's words come from one catalogue, so they can be translated: the template
and English catalogue are in step with it, a translated build draws its words, letters
beyond Latin-1 included, and reads back as the project it was built from."""
from __future__ import annotations

from datetime import datetime

import pytest

from afterglow import po
from afterglow.bold import smeared
from afterglow.backends.harmony_688 import (backend, bmbm, drawing, catalogue, generate, importing,
                                            keys, reading)
from test_harmony_688_generate import BUILT, receiver, television, watching
from test_harmony_688_import import CONFIGS_688, needs_configs, project
from test_harmony_688_keypads import payload, skin

# Cyrillic а and е for Latin a and e: another alphabet, the same widths
SWAP = str.maketrans({"a": "а", "e": "е"})


def test_the_template_and_english_catalogue_are_in_step():
    """Run tools/harmony_688_pot.py after changing a word."""
    pot = catalogue.LOCALE_DIR / f"{catalogue.DOMAIN}.pot"
    assert sorted(catalogue.LOCALE_DIR.glob("*.pot")) == [pot]
    assert pot.read_text("utf-8") == catalogue.template()
    shipped = (catalogue.LOCALE_DIR / "en.po").read_text("utf-8")
    assert catalogue.english_catalogue(shipped) == shipped


def test_english_draws_what_it_drew_before_there_was_a_catalogue():
    """The words are the English ones, and the Off screen's pictures Logitech's."""
    built = generate.platform(BUILT, [television(), receiver()], activities=[watching()],
                              welcome=True)
    assert generate.platform(BUILT, [television(), receiver()], activities=[watching()],
                             welcome=True, words=catalogue.load("en")) == built
    for words in (b"Choose Activity:", b'("Next" for more)', b"Yes", b"(Sound Mode)"):
        assert words in built


@pytest.fixture
def swapped(tmp_path, monkeypatch):
    """A language, "xx", whose every a and e is Cyrillic."""
    def answers(message):
        return [message.text.translate(SWAP)]
    (tmp_path / "xx.po").write_text(
        po.template(catalogue.MESSAGES, catalogue.DOMAIN, answers, "xx"), "utf-8")
    monkeypatch.setattr(catalogue, "LOCALE_DIR", tmp_path)
    return catalogue.load("xx")


def test_a_translated_build_draws_its_words_and_reads_back_as_its_project(swapped):
    devices, activities = project()
    built = generate.platform(BUILT, devices, activities=activities, welcome=True,
                              words=swapped)
    assert b"Choose Activity:" not in built
    config = reading.read(built)
    labels = {item.label for screen in config.screens for item in screen.items
              if item.label}
    importing._decode_labels(config)
    decoded = {item.label for screen in config.screens for item in screen.items
               if item.label}
    assert "Choos\u0435 Activity:" in decoded      # its е Cyrillic, its A Latin
    assert labels != decoded
    read, notes = importing.read_project(built)
    assert notes == []
    # inputs named as the translated Help asks, commands as the translated key maps say
    tv = read["devices"][0]
    assert tv["inputs"][1] == ["Tv", "InputTv"]
    assert {row[0] for row in tv["commands"] if row[4]} >= {"Mute", "VolumeUp"}
    seconds, minutes, hours, day, month, year = config.clock
    when = datetime(2000 + year, month + 1, day + 1, hours, minutes, seconds)
    again = generate.platform(when, read["devices"], activities=read["activities"],
                              words=swapped, **backend.build_options(read["settings"]))
    assert again == built


def test_the_off_screen_is_drawn_from_its_words_in_every_language():
    """English too, in our typeface, under the logo; a translation in its own words."""
    english = generate.platform_pictures(bmbm.read(generate.platform(BUILT)))
    translated = generate.platform_pictures(bmbm.read(generate.platform(
        BUILT, words=catalogue.load("bg"))))
    for theirs, ours in zip(translated, english):
        assert theirs != ours
    logo = [drawing.decode_bitmap(picture, 0)[:4] for picture in (english[0], translated[0])]
    assert logo[0] == logo[1]


def test_a_device_name_in_another_alphabet_builds():
    tv = {**television(), "label": "Телевизор"}
    built = generate.platform(BUILT, [tv])
    read, _notes = importing.read_project(built)
    assert read["devices"][0]["label"] == tv["label"]


def test_the_backend_offers_each_translation(swapped):
    assert backend.translations() == ["xx"]


def test_a_question_breaks_as_logitech_breaks_it():
    """A device's name at its spaces, a word that does not fit at its own hyphen or a
    soft hyphen (as Logitech's German One breaks "Home Entertainment-/Anlage"), and a word
    wider than a line where it stops fitting."""
    face = generate.bdf.Bitmap.read(generate.Path(generate.paths.scaffolds(
        generate.SCAFFOLD)) / generate.FACE)

    def asked(device):
        return generate.wrapped_lines(
            face, catalogue.ENGLISH.tokens("help.now-off", device=device), bold=True)
    # as Logitech's 688 configurations draw it
    assert asked("Digital Music Server") == ["Now is the", " Digital Music", " Server off?"]
    assert asked("AV Receiver-Room 1") == ["Now is the AV", " Receiver-Room", " 1 off?"]
    assert generate.wrapped(face, ["Is", "the", "Receiver-Living-Room", "off?"], True) == [
        "Is the Receiver-", "Living-Room", " off?"]
    soft = "Wohn\u00adzimmer\u00adfernseher"
    lines = generate.wrapped(face, ["Ist", "der", soft, "aus?"], True)
    assert lines[0].endswith("-") and "\u00ad" not in "".join(lines)
    assert "".join(lines).replace("-", "") == "Ist der Wohnzimmerfernseher aus?"
    assert generate.wrapped(face, ["Ist", "der", "Fernseher", "aus?"], True) == [
        "Ist der", " Fernseher aus?"]
    lines = asked("W" * 20)
    assert lines == ["Now is the", " " + "W" * 10, "W" * 10, " off?"]
    assert all(generate._width(face, line, True) <= 84 for line in lines)


def test_a_cut_that_would_take_a_fifth_line_runs_past_the_edge_instead():
    face = generate.bdf.Bitmap.read(generate.Path(generate.paths.scaffolds(
        generate.SCAFFOLD)) / generate.FACE)
    tv = {**television(), "label": "W" * 30}
    built = generate.platform(BUILT, [tv])
    read, _notes = importing.read_project(built)
    assert read["devices"][0]["label"] == tv["label"]
    assert len(generate.wrapped_lines(face, catalogue.ENGLISH.tokens(
        "help.is-input", device="W" * 30, input="Hdmi 1"), bold=True)) > 4


def test_a_soft_hyphen_in_a_translated_question_reads_back(tmp_path, monkeypatch):
    def answers(message):
        if message.context in ("help.is-input", "help.now-input"):
            return ["Steht {device} auf Eingangs\u00adkanal {input}?"]
        return [""]
    (tmp_path / "de.po").write_text(
        po.template(catalogue.MESSAGES, catalogue.DOMAIN, answers, "de"), "utf-8")
    monkeypatch.setattr(catalogue, "LOCALE_DIR", tmp_path)
    words = catalogue.load("de")
    devices, activities = project()
    built = generate.platform(BUILT, devices, activities=activities, words=words)
    asked = {tuple(screen.lines) for screen in reading.read(built).screens
             if screen.kind == generate.QUESTION}
    assert ("Steht Receiver", " auf Eingangs-", "kanal Dvd?", "") in asked
    config = reading.read(built)
    importing._decode_labels(config)
    said = importing.Importer(config, generate.keys.H688)._input_names()
    assert "Dvd" in said.values()          # read from the question, not guessed
    read, notes = importing.read_project(built)
    assert notes == []
    english, _ = importing.read_project(generate.platform(BUILT, devices,
                                                          activities=activities))
    assert [d["inputs"] for d in read["devices"]] == [d["inputs"] for d in english["devices"]]


def test_bulgarian_fits_and_reads_back_in_cyrillic(caplog):
    """Every Bulgarian word fits its place - none falls back to English - and a build
    reads back with its letters Cyrillic, к not the Latin ĸ drawn alike."""
    words = catalogue.load("bg")
    devices, activities = project()
    with caplog.at_level("WARNING", logger="afterglow"):
        built = generate.platform(BUILT, devices, activities=activities, welcome=True,
                                  words=words)
    assert not [r for r in caplog.records if "English used" in r.getMessage()]
    config = reading.read(built)
    importing._decode_labels(config)
    labels = {item.label for screen in config.screens for item in screen.items
              if item.label}
    assert {"Дейности:", "Звук", "Картина"} <= labels
    assert not any("ĸ" in label for label in labels)
    read, notes = importing.read_project(built)
    assert notes == []


@pytest.mark.parametrize("keypad", keys.KEYPADS.values(), ids=lambda keypad: keypad.name)
@pytest.mark.parametrize("code", ["en", *catalogue.translations()])
@pytest.mark.parametrize("bare", [False, True], ids=["whole", "one device"])
def test_the_language_a_build_was_made_in_comes_back(keypad, code, bare):
    devices, activities = ([television()], []) if bare else project()
    built = generate.platform(BUILT, devices, activities=activities, keypad=keypad,
                              words=catalogue.load(code))
    read, notes = importing.read_project(built, keypad)
    assert read["settings"].get("locale") == (None if code == "en" else code)
    assert notes == []


def _languages(folder, monkeypatch, **said):
    """Only these translations: {code: {message: its words}}, the rest of each English."""
    for path in folder.glob("*.po"):
        path.unlink()
    for code, words in said.items():
        (folder / f"{code}.po").write_text(po.template(
            catalogue.MESSAGES, catalogue.DOMAIN,
            lambda message: [words.get(message.context, "")], code), "utf-8")
    monkeypatch.setattr(catalogue, "LOCALE_DIR", folder)


DANISH = {"answer.yes": "Ja", "answer.no": "Nej", "activities.title": "V\u00e6lg aktivitet:",
          "activities.more": '("Next" for flere)', "help.fixed": "L\u00f8ste det\n problemet?",
          "help.is-off": "Er {device} slukket?", "help.now-off": "Er {device} slukket nu?"}
SWEDISH = {"answer.yes": "Ja", "answer.no": "Nej", "activities.title": "V\u00e4lj aktivitet:",
           "activities.more": '("Next" f\u00f6r fler)', "help.fixed": "L\u00f6ste det\n problemet?",
           "help.is-off": "\u00c4r {device} av?", "help.now-off": "\u00c4r {device} av nu?"}


def _read_in(words):
    built = generate.platform(BUILT, project()[0], activities=project()[1], words=words)
    return lambda: importing.read_project(built)


def test_a_language_there_is_no_translation_for_is_said_and_not_guessed(tmp_path, monkeypatch):
    """As a configuration of Logitech's in another language: not its neighbour's, whose Yes
    and No are the same words, and not English without a word."""
    _languages(tmp_path, monkeypatch, sv=SWEDISH)
    read = _read_in(catalogue.load("sv"))
    assert read()[0]["settings"]["locale"] == "sv" and read()[1] == []
    for others in ({}, {"da": DANISH}):
        _languages(tmp_path, monkeypatch, **others)
        found, notes = read()
        assert "locale" not in found["settings"]
        assert [note for note in notes if "no translation for" in note and "English" in note]


def test_two_translations_that_say_the_same_are_not_chosen_between(tmp_path, monkeypatch):
    _languages(tmp_path, monkeypatch, da=DANISH, da_DK=DANISH)
    found, notes = _read_in(catalogue.load("da"))()
    assert "locale" not in found["settings"]
    assert [note for note in notes if "da, da_DK" in note and "Remote Settings" in note]


def test_a_translation_with_only_a_few_words_is_known_by_them(tmp_path, monkeypatch):
    _languages(tmp_path, monkeypatch, da={key: DANISH[key] for key in ("answer.yes", "answer.no")})
    found, notes = _read_in(catalogue.load("da"))()
    assert found["settings"]["locale"] == "da" and notes == []


@needs_configs
@pytest.mark.parametrize("name", CONFIGS_688, ids=lambda name: name.rpartition("/")[2])
def test_logitechs_english_configurations_are_read_as_english(name):
    found, notes = importing.read_project(payload(name), keys.SKINS[skin(name)])
    assert "locale" not in found["settings"]
    assert not [note for note in notes if "own words" in note]


@pytest.mark.parametrize("language", ["en", *catalogue.translations()])
def test_every_bold_word_of_the_remotes_own_fits_its_screen(language):
    """Bold letters are up to three columns wider than the regular ones: a heading a
    translation makes too wide would be drawn in English instead."""
    face, words = generate.default_face(), catalogue.load(language)
    for key in ("activities.title", "favorites.title", "favorites.channels",
                "page.sound-mode", "page.picture-mode", "layout.sound", "layout.picture",
                "keymap.button", "keymap.action", "keymap.exit"):
        assert generate._width(face, words(key), True) <= drawing.WIDTH, key
    for key in ("answer.yes", "answer.no"):
        assert generate._width(face, words(key), True) <= 40, key
    for key in ("help.is-off", "help.now-off", "help.is-on", "help.now-on", "help.is-input",
                "help.now-input", "help.fixed", "tour.hide"):
        fields = {name: value for name, value in (("device", "Kitchen TV"), ("input", "HDMI 1"))
                  if f"{{{name}}}" in catalogue._ENGLISH[key].text}
        lines = generate.wrapped_lines(face, words.tokens(key, **fields), bold=True)
        assert len(lines) <= 4 and all(
            generate._width(face, line, True) <= drawing.WIDTH for line in lines), key


@pytest.mark.parametrize("keypad", keys.SKINS.values(), ids=lambda keypad: keypad.name)
@pytest.mark.parametrize("language", ["en", *catalogue.translations()])
def test_a_configuration_built_with_the_earlier_bold_reads_the_same(
        keypad, language, monkeypatch):
    """Builds before 24 December 2026 drew bold by doubling every column: their key maps,
    whose "Button:" says a picture names a command, are still read, in Cyrillic too."""
    def built():
        return generate.platform(BUILT, [television(), receiver()], activities=[watching()],
                                 keypad=keypad, words=catalogue.load(language))
    now = built()
    monkeypatch.setattr(generate, "emboldened", lambda _char, columns, _regular: smeared(columns))
    before = built()
    assert before != now
    read, notes = importing.read_project(before, keypad)
    assert (read, notes) == importing.read_project(now, keypad)
    # every word of a key map, bold ones too, is one the fonts it is read with explain
    for built in (before, now):
        config = reading.read(built)
        bold, regular = importing._reading_fonts(config, catalogue.every_language())
        page = config.screens[importing.Importer(config, keypad).program.shown(next(
            screen.keys[keypad.map] for screen in config.screens
            if (screen.keys.get(keypad.map) or (0, 0))[0] == generate.SHOW))]
        for item in page.items:
            if item.bitmap:
                said = [reading.text_in(item.bitmap, row, font)
                        for row, font in ((0, bold), (1, regular), (2, bold), (3, regular))]
                assert all(said) and "?" not in "".join(said), said


def test_a_question_too_long_for_four_lines_is_built_and_read_back():
    """It stopped the build. Wider bold letters would have made it stop for more names."""
    tv = {**television(), "label": "Marantz Denon Bedroom Server and Player of the Kitchen"}
    built = generate.platform(BUILT, [tv])
    read, _notes = importing.read_project(built)
    assert read["devices"][0]["label"] == tv["label"]
