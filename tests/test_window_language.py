"""Afterglow's own window in another language (afterglow/i18n.py, gui/language.py): how a
text finds its translation, which language the window opens in, and that a project is the
same whatever language it was edited in."""
from __future__ import annotations

import copy
import json
import re

import pytest

import projects
import pseudo_language
import window_pot
from afterglow import i18n, paths, po, project_devices
from afterglow.i18n import tr, translated, trc, trn


@pytest.fixture
def words():
    """Use a catalogue for one test: its text, or a made-up language's code."""
    def use(source):
        i18n.use(po.parse(pseudo_language.source(source)
                          if source in pseudo_language.LANGUAGES else source))
    yield use
    i18n.use(None)


@pytest.fixture
def own_folder(tmp_path, monkeypatch):
    """Documents/Afterglow/Translations of this test's own."""
    monkeypatch.setattr(paths, "app_dir", lambda: tmp_path)
    folder = tmp_path / i18n.OWN_FOLDER
    folder.mkdir()
    return folder


HEAD = ('msgid ""\nmsgstr ""\n"Plural-Forms: nplurals=3; plural=(n%10==1 && n%100!=11 ? 0 '
        ': n%10>=2 && n%10<=4 && (n%100<10 || n%100>=20) ? 1 : 2);\\n"\n\n')


# a text
def test_without_a_translation_the_english_stands():
    assert tr("Add Device") == "Add Device"
    assert tr("Remove '{device}'?", device="TV") == "Remove 'TV'?"
    assert [trn("{n} thing", "{n} things", n) for n in (0, 1, 2)] == \
        ["0 things", "1 thing", "2 things"]
    assert trn("{n} key(s)", 1) == "1 key(s)" and trn("{n} key(s)", 4) == "4 key(s)"


def test_a_text_takes_its_translation_with_the_values_where_the_language_wants_them(words):
    words(HEAD + 'msgid "{who} uses {what}"\nmsgstr "{what} is used by {who}"\n\n'
                 'msgctxt "a button"\nmsgid "Open"\nmsgstr "Press to open"\n\n'
                 'msgid "Open"\nmsgstr "Is open"\n')
    assert tr("{who} uses {what}", who="TV", what="HDMI") == "HDMI is used by TV"
    assert trc("a button", "Open") == "Press to open" and tr("Open") == "Is open"
    assert tr("Not there") == "Not there"


def test_a_language_with_three_forms_gets_the_right_one(words):
    words(HEAD + 'msgid "{n} key(s)"\nmsgid_plural "{n} key(s)"\nmsgstr[0] "{n} klavisha"\n'
                 'msgstr[1] "{n} klavishi"\nmsgstr[2] "{n} klavish"\n')
    assert [trn("{n} key(s)", n) for n in (1, 3, 5, 21)] == \
        ["1 klavisha", "3 klavishi", "5 klavish", "21 klavisha"]


@pytest.mark.parametrize("wrong", ["{devise} weg?", "{} weg?", "weg?", "{device weg?",
                                   "{device.__class__} weg?"])
def test_a_translation_with_the_wrong_placeholders_gives_the_english(words, wrong):
    words(HEAD + f'msgid "Remove {{device}}?"\nmsgstr "{wrong}"\n')
    assert tr("Remove {device}?", device="TV") == "Remove TV?"


def test_a_text_in_a_table_made_at_import_is_translated_when_it_is_shown(words):
    lost = project_devices.ROLE_LOST["volume"]
    assert translated(lost) == lost
    words("qpl")
    assert translated(lost) != lost and project_devices.ROLE_LOST["volume"] == lost


# the template and the catalogues
def test_the_template_is_in_step_with_the_source():
    template = i18n.LOCALE_DIR / f"{i18n.DOMAIN}.pot"
    assert template.read_text("utf-8") == window_pot.template(), \
        "run python3 tools/window_pot.py"


def test_a_mark_needs_its_text_written_out_and_carries_its_note():
    assert list(window_pot.marked('# tr: short,\n# please\nx = tr("Hi")', "x.py")) == [
        (None, "Hi", None, "short, please")]
    assert list(window_pot.marked('trn("{n} key(s)", 3); trc("a b", "c")', "x.py")) == [
        (None, "{n} key(s)", "{n} key(s)", ""), ("a b", "c", None, "")]
    for line in ("tr(name)", 'tr(f"Saved {name}")', 'tr("Saved " + name)'):
        with pytest.raises(window_pot.Unreadable):
            list(window_pot.marked(line, "x.py"))


def test_every_catalogue_here_keeps_the_placeholders():
    wanted = {(m.context, m.text): {i18n.fields(m.text), i18n.fields(m.plural or m.text)}
              for m in window_pot.messages()}
    for path in i18n.LOCALE_DIR.glob("*.po"):
        for key, forms in po.parse(path.read_text("utf-8")).messages.items():
            for form in filter(None, forms if key in wanted else []):
                assert i18n.fields(form) in wanted[key], f"{path.name}: {key[1]!r}"


# which language
def test_only_english_offers_nothing_to_choose(qapp_or_skip, own_folder, monkeypatch):
    from afterglow.gui.app import MainWindow
    monkeypatch.setattr(i18n, "LOCALE_DIR", own_folder / "none")

    def entries():
        window = MainWindow()
        found = [action.text() for menu in window.menuBar().actions()
                 for action in menu.menu().actions()]
        window.close()
        return found
    assert "Window Language..." not in entries()
    (own_folder / "bg.po").write_text(HEAD, "utf-8")        # a translator's own counts
    assert "Window Language..." in entries()


def test_the_systems_language_is_used_where_it_is_translated(own_folder, monkeypatch):
    monkeypatch.setattr(i18n, "LOCALE_DIR", own_folder / "none")
    assert i18n.best(["bg-BG", "en-US"]) == "en"
    for code in ("bg", "pt", "pt_BR"):
        (own_folder / f"{code}.po").write_text(HEAD, "utf-8")
    assert i18n.best(["bg-Cyrl-BG", "bg-BG", "en"]) == "bg"
    assert i18n.best(["pt-BR"]) == "pt_BR" and i18n.best(["pt-PT", "de"]) == "pt"
    assert i18n.best(["de-DE", "en-GB", "bg"]) == "en", "English read before Bulgarian"
    assert i18n.best(["C"]) == "en" and i18n.best([]) == "en"


def test_a_translators_own_file_goes_before_the_one_afterglow_has(own_folder, monkeypatch,
                                                                  tmp_path):
    shipped = tmp_path / "shipped"
    shipped.mkdir()
    monkeypatch.setattr(i18n, "LOCALE_DIR", shipped)
    for folder, word in ((shipped, "old"), (own_folder, "new")):
        (folder / "bg.po").write_text(HEAD + f'msgid "Edit"\nmsgstr "{word}"\n', "utf-8")
    (own_folder / "notes on this.po").write_text("x", "utf-8")
    assert list(i18n.translations()) == ["bg"]
    assert i18n.load("bg").get(None, "Edit") == "new"


def test_a_broken_catalogue_leaves_the_window_in_english(own_folder, qapp_or_skip):
    from afterglow.gui import language
    (own_folder / "bg.po").write_text('msgid "Edit\n', "utf-8")
    language.apply(qapp_or_skip, "bg")
    assert tr("Edit") == "Edit"
    language.apply(qapp_or_skip, "en")


def test_the_language_chosen_is_kept_and_takes_qts_own_buttons_along(
        own_folder, qapp_or_skip, monkeypatch):
    from afterglow.gui import language
    from afterglow.qt.QtWidgets import QDialogButtonBox, QMessageBox
    said = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(a[2]))
    monkeypatch.setattr(language, "system_language", lambda: "en")
    (own_folder / "bg.po").write_text(HEAD, "utf-8")

    def pick(code):
        def accept(dialog):
            dialog.languages.setCurrentIndex(dialog.languages.findData(code))
            return True
        monkeypatch.setattr(language.LanguageDialog, "exec", accept)
        language.language_dialog(None)
    pick("")
    assert language.current() == "en" and said == []
    pick("bg")
    assert language.chosen() == "bg" and "the next time you open it" in said[0]
    assert language.name_of("bg") in said[0] and language.name_of("bg") != "bg"

    def cancel():
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        return box.button(QDialogButtonBox.StandardButton.Cancel).text().replace("&", "")
    english = cancel()
    assert language.apply(qapp_or_skip) == "bg"
    try:
        if language._qts_words is not None:          # a Qt without its translations
            assert re.search("[\u0430-\u044f]", cancel()) and cancel() != english
    finally:
        language.apply(qapp_or_skip, "en")
    assert cancel() == english
    # its translation gone: the system's, not an empty window
    (own_folder / "bg.po").unlink()
    assert language.current() == "en"
    language.choose("")


# the Devices tab
def _shown(widget) -> set:
    import window_texts
    texts = window_texts.Texts()
    window_texts.walk(widget, texts)
    return {text for _where, _what, text in texts.seen}


@pytest.mark.parametrize("remote", ["harmony-one", "harmony-900", "harmony-650"])
def test_everything_on_the_devices_tab_is_translated(qapp_or_skip, words, remote):
    from afterglow.gui.off_order import OffOrderDialog
    from afterglow.gui.tabs import DevicesTab
    project = projects.project_for(remote)
    for device in project["devices"]:
        device.pop("mfr", None), device.pop("model", None)        # "Find model..." shows
    names = {device["label"] for device in project["devices"]}
    words("qpl")
    for widget in (DevicesTab(project, []), OffOrderDialog(project)):
        left = {text for text in _shown(widget) - names
                # a list between separators, each part whole; Qt's own buttons
                if not all(part.startswith("[") and part.endswith("]")
                           for part in text.split("  -  "))} - {"&OK", "OK", "&Cancel", "Cancel"}
        assert not left


def test_a_project_is_the_same_whatever_language_it_was_edited_in(
        qapp_or_skip, words, monkeypatch):
    from afterglow.gui import tabs
    from afterglow.qt.QtWidgets import QMessageBox
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or
                        QMessageBox.StandardButton.Yes)

    class Editor(tabs.DeviceEditor):
        def exec(self):
            self.accept()
            return bool(self.result_spec)
    monkeypatch.setattr(tabs, "DeviceEditor", Editor)
    # ids are random
    from afterglow.gui import widgets
    monkeypatch.setattr(widgets, "_new_id", lambda taken: f"new-{len(taken)}")

    def edited():
        project = copy.deepcopy(projects.project_for("harmony-900"))
        tab = tabs.DevicesTab(project, [])
        tab.duplicate_device(0)
        tab.delete_device(1)
        tab._moved(0, 1)
        return json.dumps(project, sort_keys=True)
    english = edited()
    for code in pseudo_language.LANGUAGES:
        words(code)
        assert edited() == english
    assert len(set(asked)) == 3 and asked[1].startswith("[")
