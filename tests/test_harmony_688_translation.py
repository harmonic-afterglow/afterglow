"""The Harmony 688's words come from one catalogue, so they can be translated: the template
and English catalogue are in step with it, a translated build draws its words, letters
beyond Latin-1 included, and reads back as the project it was built from."""
from __future__ import annotations

from datetime import datetime

import pytest

from afterglow import po
from afterglow.backends.harmony_688 import (backend, bmbm, catalogue, generate, importing,
                                            reading)
from test_harmony_688_generate import BUILT, receiver, television, watching
from test_harmony_688_import import project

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


def test_a_translated_off_screen_is_drawn_from_its_words(swapped):
    english = generate.platform_pictures(bmbm.read(generate.platform(BUILT)))
    translated = generate.platform_pictures(bmbm.read(generate.platform(BUILT,
                                                                        words=swapped)))
    assert translated != english


def test_a_device_name_in_another_alphabet_builds():
    tv = {**television(), "label": "Телевизор"}
    built = generate.platform(BUILT, [tv])
    read, _notes = importing.read_project(built)
    assert read["devices"][0]["label"] == tv["label"]


def test_the_backend_offers_each_translation(swapped):
    assert backend.translations() == ["xx"]
