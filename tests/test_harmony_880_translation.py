"""The words of the Harmony 880's family in another language: a catalogue put in its
locale folder is offered and built with, what it has no room for or no letter for is said,
and the configuration reads back as its project, in its language and its alphabet."""
import re

import pytest

from afterglow import backends, po, remotes
from afterglow.backends.harmony_880 import catalogue, labels, typeset
from test_harmony_880_build import back, household, image_of, made, titles

REMOTES = ("harmony-880", "harmony-885", "harmony-880-pro", "harmony-785", "harmony-720",
           "harmony-890", "harmony-895")
ACCENTS = str.maketrans("aeiouAEIOU", "\u00e1\u00e9\u00ed\u00f3\u00fa\u00c1\u00c9\u00cd\u00d3\u00da")
# Cyrillic, much of it drawn exactly as the Latin letter it stands for
CYRILLIC = str.maketrans(
    "ABCEHKMOPTXaceopxyknmtdlrsiu",
    "\u0410\u0412\u0421\u0415\u041d\u041a\u041c\u041e\u0420\u0422\u0425\u0430\u0441\u0435"
    "\u043e\u0440\u0445\u0443\u043a\u043f\u043c\u0442\u0434\u043b\u0433\u0437\u0438\u0446")


def in_letters(table):
    """English in other letters, the fields of each message left alone."""
    return lambda message: [re.sub(r"\{\w+\}|[^{}]+", lambda part: part[0] if part[0][0] == "{"
                                   else part[0].translate(table), message.text)]


@pytest.fixture
def translate(tmp_path, monkeypatch):
    """Put a language's catalogue in the locale folder: what it says for each message."""
    (tmp_path / "en.po").write_bytes((catalogue.LOCALE_DIR / "en.po").read_bytes())
    monkeypatch.setattr(catalogue, "LOCALE_DIR", tmp_path)

    def put(code, answers):
        if isinstance(answers, dict):
            said = answers
            answers = lambda message: [said.get(message.context, "")]        # noqa: E731
        (tmp_path / f"{code}.po").write_text(
            po.template(catalogue.MESSAGES, catalogue.DOMAIN, answers, code), "utf-8")
    return put


@pytest.mark.parametrize("remote", REMOTES)
def test_every_word_drawn_that_is_not_a_projects_is_the_catalogues(translate, monkeypatch,
                                                                   remote):
    translate("xx", lambda message: [re.sub(r"\{\w+\}|[A-Za-z]", lambda part: part[0] if
                                            len(part[0]) > 1 else "\u0436", message.text)])
    drawn, write = set(), typeset.Fonts.write
    monkeypatch.setattr(typeset.Fonts, "write", lambda self, text, role: (
        drawn.add(text), write(self, text, role))[1])
    project = household(remote, locale="xx")
    made(project)
    words = set()

    def names(value):
        if isinstance(value, dict):
            for key, inner in value.items():
                words.update(re.findall("[A-Za-z]+", str(key)))
                names(inner)
        elif isinstance(value, (list, tuple)):
            for inner in value:
                names(inner)
        elif isinstance(value, str):
            words.update(re.findall("[A-Za-z]+", value))
    names({key: value for key, value in project.items() if key != "settings"})
    known = "".join(sorted(words))
    left = {part for text in drawn for part in re.findall("[A-Za-z]+", text)}
    assert left and {part for part in left if part not in known} == set()
    assert any("\u0436" in text for text in drawn)


@pytest.mark.parametrize("remote", REMOTES)
def test_a_catalogue_in_the_folder_is_a_language_of_the_remote(translate, remote):
    profile = remotes.get(remote)
    assert backends.translations(profile) == ()
    translate("fr", {"devices.title": "Appareils"})
    assert backends.translations(profile) == ("fr",)
    for asked in ("fr", "fr_CA", "fr-CA", "fra"):        # the last as a 900's project has it
        assert "Appareils" in titles(image_of(household(remote, locale=asked)))
        assert not made(household(remote, locale=asked))["skipped"]
    assert "Choose an Activity" in titles(image_of(household(remote, locale="fr")))


@pytest.mark.parametrize("remote, table", [
    ("harmony-880", ACCENTS), ("harmony-880", CYRILLIC), ("harmony-785", CYRILLIC),
    ("harmony-720", ACCENTS), ("harmony-890", CYRILLIC), ("harmony-895", ACCENTS)],
    ids=["accents", "cyrillic", "785 cyrillic", "720 accents", "890 cyrillic", "895 accents"])
def test_a_translated_build_reads_back_as_the_english_one_does(translate, remote, table):
    translate("xx", in_letters(table))
    english, notes = back(household(remote, locale="enu"))
    read, translated_notes = back(household(remote, locale="xx"))
    assert read["settings"].pop("locale") == "xx" and english["settings"].pop("locale") == "enu"
    assert read == english and translated_notes == notes


def test_names_in_another_alphabet_read_back_even_where_the_letters_look_alike():
    project = household()
    names = ["\u0422\u0412 TV TB", "\u0422\u0435\u043b\u0435\u0432\u0438\u0437\u043e\u0440",
             "\u03a4\u03b7\u03bb\u03b5\u03cc\u03c1\u03b1\u03c3\u03b7"]
    for name in names:
        project["devices"][0]["label"] = name
        assert back(project)[0]["devices"][0]["label"] == name
    # one alone, with nothing beside it to tell it by
    project["devices"][0]["label"] = "\u0421\u0410\u0422"
    assert back(project)[0]["devices"][0]["label"] == "\u0421\u0410\u0422"


def test_latin_letters_are_numbered_as_they_were():
    fonts = image_of(household()).text
    assert fonts.ours and all(ord(char) < typeset.FURTHER for char in "".join(
        fonts.codes.values()))
    assert set(labels.known_shapes().values()).isdisjoint({"A\u0410", "\u0410"})


def test_what_a_translation_has_no_room_for_is_named_with_its_width(translate):
    translate("fr", {"weekday.0": "dimanche", "weekday.1": "lun", "month.6": "Juillet",
                     "time.month": "R\u00e9gler l'heure : le mois",
                     "options.assistant-on": "D\u00e9sactiver l'assistant de votre "
                                             "t\u00e9l\u00e9commande"})
    said = made(household(locale="fr"))["skipped"]
    assert [line.split(":")[0] for line in said] == [
        "fr.po, time.month", "fr.po, weekday.0", "fr.po, options.assistant-on"]
    assert "'dimanche' is 38 pixels wide and has room for 23" in said[1]


def test_the_button_only_a_785_and_a_720_draw_is_measured_only_there(translate):
    translate("fr", {"favourites.button":
                     "Cha\u00eenes de t\u00e9l\u00e9vision pr\u00e9f\u00e9r\u00e9es"})
    for remote in REMOTES:
        said = [line for line in made(household(remote, locale="fr"))["skipped"]
                if line.startswith("fr.po, favourites.button")]
        assert len(said) == (remote in ("harmony-785", "harmony-720")), remote


def test_a_character_the_typeface_lacks_is_refused_with_its_text(translate):
    project = household()
    project["devices"][0]["label"] = "TV \U0001f4fa"
    with pytest.raises(ValueError, match="'TV \U0001f4fa' uses characters this remote "
                                         "cannot show: \U0001f4fa"):
        made(project)
    translate("xx", {"devices.title": "\U0001f4fa"})
    with pytest.raises(ValueError, match="cannot show: \U0001f4fa"):
        made(household(locale="xx"))


def test_weekdays_stay_logitechs_where_a_translation_has_none(translate):
    from afterglow.backends.harmony_880 import remote_settings
    translate("de", {"devices.title": "Ger\u00e4te"})
    assert "Mo" in remote_settings.clock_words(image_of(household(locale="deu")))
    assert back(household(locale="deu"))[0]["settings"]["locale"] == "de"
