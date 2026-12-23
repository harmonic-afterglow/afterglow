"""The Find your device page: Next goes on with the choice made now, never with a model
picked before it, whatever order the database answers in. The pages behind it change only
when another choice is made, and work the owner did on them is asked about first."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from afterglow import ir_signal


def _model(name, **more):
    signal = ir_signal.protocol_signal("nec1", {"address": 1, "command": 2})
    return {"schema": "afterglow-project-device/1", "id": "", "label": f"Sony {name}",
            "type": "Television", "mfr": "Sony", "model": name,
            "commands": [["Up", "Up", "", "", None]], "signals": {"Up": signal}, **more}


class _Catalogue:
    """An online catalogue: "Good" and "Other" have codes, "Bare" none, "Broken" fails."""

    def manufacturers(self, limit=0):
        return [SimpleNamespace(name="Sony"), SimpleNamespace(name="Yamaha")]

    def manufacturer(self, name):
        for entry in self.manufacturers():
            if entry.name.casefold() == name.strip().casefold():
                return entry
        raise LookupError(name)

    def models(self, manufacturer, query="", limit=0):
        return [SimpleNamespace(name=name, manufacturer="Sony", global_device_id=at)
                for at, name in enumerate(("Good", "Other", "Bare", "Broken"))]

    def materialize(self, model):
        from afterglow.corpus_provider import NoCodes
        if model.name == "Bare":
            raise NoCodes("no codes", {"mfr": "Sony", "model": "Bare", "commands": []})
        if model.name == "Broken":
            raise OSError("the network is unreachable")
        extra = {"power_delay": 9000, "properties": {"NumDiscs": "5"}} \
            if model.name == "Good" else {}
        return {"template": _model(model.name, **extra), "commands": [],
                "counts": {"supported": 1, "source": 1}}


@pytest.fixture()
def wizard(qapp_or_skip, monkeypatch):
    from afterglow import corpus_provider, device_json
    from afterglow.gui import background
    from afterglow.gui.device_wizard import DeviceWizard
    from afterglow.gui.source_settings import SourcePreferences
    monkeypatch.setattr(corpus_provider, "online_logitech_catalog", lambda **_k: _Catalogue())
    monkeypatch.setattr(device_json, "to_project_device",
                        lambda spec, device_id="", **_k: dict(spec))
    monkeypatch.setattr(background, "call", lambda _parent, _message, work, **_k: work())
    made = DeviceWizard([_model("Local")], project={"devices": [], "settings": {}},
                        source_preferences=SourcePreferences(
                            local_devices=True, logitech_online=True,
                            flipper_irdb_online=False, irdb_online=False))
    _source(made, "logitech_online")
    return made


def _source(wizard, mode):
    page = wizard.page_search
    page.search_type.setCurrentIndex(page.search_type.findData(mode))
    page._mfr_box.setText("Sony")
    page._model_box.setText("oo")


def _pick(wizard, name):
    wizard.page_search._model_box.setText(name)
    wizard.page_search._on_model_chosen(name)


def _learn(wizard):
    page = wizard.page_search
    page.search_type.setCurrentIndex(page.search_type.findData("learn"))


@pytest.mark.parametrize("second", ["Bare", "Broken"])
def test_next_does_not_go_on_with_the_model_before_one_that_brings_nothing(wizard, second):
    _pick(wizard, "Good")
    assert wizard.page_search.isComplete() and wizard._loaded_tpl["model"] == "Good"
    _pick(wizard, second)
    assert not wizard.page_search.isComplete()
    assert not wizard.page_search._status_lbl.isHidden()        # why is still said


@pytest.mark.parametrize("box", ["_mfr_box", "_model_box"])
def test_typing_another_search_turns_next_off(wizard, box):
    _pick(wizard, "Good")
    getattr(wizard.page_search, box).edit.setText("Yam")
    assert not wizard.page_search.isComplete()
    assert wizard.page_search._status_lbl.isHidden()            # "Good ... click Next"


@pytest.mark.parametrize("source", ["all", "device"])
def test_another_source_turns_next_off(wizard, source):
    _pick(wizard, "Good")
    _source(wizard, source)
    assert not wizard.page_search.isComplete()


def test_learning_an_unlisted_device_after_a_model_starts_empty(wizard):
    _pick(wizard, "Good")
    page = wizard.page_search
    _learn(wizard)
    assert page.isComplete()                 # nothing to pick when learning
    assert wizard._loaded_tpl is None and wizard.page_cmds.get_commands() == []
    assert wizard.page_identity.label_edit.text() == ""


def test_a_model_after_another_has_nothing_of_the_first(wizard):
    """A model that says no waits of its own took the ones the model before it had."""
    fresh = wizard.page_timing.values()
    _pick(wizard, "Good")
    assert wizard.page_timing.values()["power_delay"] == 9000
    _pick(wizard, "Other")
    assert wizard.page_search.isComplete() and wizard._loaded_tpl["model"] == "Other"
    assert wizard.page_timing.values() == fresh
    assert wizard.page_props.values() == {}


def _answers_during(monkeypatch, name, meanwhile):
    """While the database is asked for ``name``'s commands, ``meanwhile()`` happens: the
    window still answers until the progress dialog shows."""
    from afterglow.gui import background

    def call(_parent, message, work, **_k):
        if name in message:
            monkeypatch.setattr(background, "call", lambda _p, _m, again, **_o: again())
            meanwhile()
        return work()
    monkeypatch.setattr(background, "call", call)


@pytest.mark.parametrize("first", ["Good", "Bare", "Broken"])
def test_an_answer_for_a_model_no_longer_wanted_is_dropped(wizard, monkeypatch, first):
    _answers_during(monkeypatch, first, lambda: _pick(wizard, "Other"))
    _pick(wizard, first)
    assert wizard.page_search.isComplete() and wizard._loaded_tpl["model"] == "Other"
    assert "Other" in wizard.page_search._status_lbl.text()


def test_an_answer_after_the_search_moved_on_picks_nothing(wizard, monkeypatch):
    _answers_during(monkeypatch, "Good",
                    lambda: wizard.page_search._model_box.edit.setText("Ot"))
    _pick(wizard, "Good")
    assert not wizard.page_search.isComplete() and wizard._loaded_tpl is None


def test_a_late_manufacturer_does_not_replace_the_one_typed_since(wizard, monkeypatch):
    page = wizard.page_search
    page._mfr_box.setText("")
    _answers_during(monkeypatch, "Sony", lambda: page._mfr_box.setText("Yamaha"))
    page._mfr_box.setText("Sony")
    assert page._matched_mfr == "Yamaha"


def test_a_catalogue_that_opens_late_does_not_replace_the_source_picked_since(
        wizard, monkeypatch):
    page = wizard.page_search
    _source(wizard, "device")
    _answers_during(monkeypatch, "catalogue", lambda: _source(wizard, "device"))
    page.search_type.setCurrentIndex(page.search_type.findData("logitech_online"))
    assert page.search_type.currentData() == "device"
    assert page._archive is None and page._mfr_box._choices == ["Sony"]


def test_another_source_looks_up_what_was_typed_already(wizard):
    page = wizard.page_search
    _source(wizard, "device")
    page.search_type.setCurrentIndex(page.search_type.findData("logitech_online"))
    assert (page._mfr_box.text(), page._model_box.text()) == ("Sony", "oo")
    assert page._matched_mfr == "Sony" and not page._model_section.isHidden()
    assert "Good" in page._model_box._choices
    page._on_model_chosen("Good")
    assert page.isComplete() and wizard._loaded_tpl["model"] == "Good"


def test_another_source_without_the_manufacturer_typed_offers_no_models(wizard):
    page = wizard.page_search
    _source(wizard, "device")
    page._mfr_box.setText("Nobody")
    page.search_type.setCurrentIndex(page.search_type.findData("logitech_online"))
    assert page._matched_mfr is None and page._model_section.isHidden()


@pytest.mark.parametrize("then", ["Good", "Broken", None])
def test_learn_its_commands_goes_with_the_model_it_was_offered_for(wizard, then):
    """The button stayed when another model was picked, and still took the one without
    codes to learning."""
    page = wizard.page_search
    _pick(wizard, "Bare")
    assert not page._learn_instead_btn.isHidden()
    if then:
        _pick(wizard, then)
    else:
        page._mfr_box.edit.setText("Yam")
    assert page._learn_instead_btn.isHidden()
    page._learn_listed_model()                      # and there is nothing left to learn
    assert page.search_type.currentData() == "logitech_online"
    assert (wizard._loaded_tpl or {}).get("model") == ("Good" if then == "Good" else None)
    assert page.isComplete() == (then == "Good")


def test_learn_its_commands_takes_the_model_it_names(wizard):
    page = wizard.page_search
    _pick(wizard, "Good")
    _pick(wizard, "Bare")
    page._learn_instead_btn.click()
    assert page.search_type.currentData() == "learn" and page.isComplete()
    assert page._learn_instead_btn.isHidden()
    assert wizard._loaded_tpl["model"] == "Bare"
    assert wizard.page_identity.model_edit.text() == "Bare"
    assert wizard.page_cmds.get_commands() == []


# - the owner's own work ------------------------------------------------------------
MINE = ir_signal.protocol_signal("nec1", {"address": 9, "command": 9})


def _work(dialog, codes=("Mine",)):
    """What an owner does on the later pages: codes, a name and a wait."""
    for name in codes:
        dialog.page_cmds._put_code(name, dict(MINE, name=name), "learned", "")
    dialog.page_identity.label_edit.setText("Den TV")
    dialog.page_identity.label_edit.setModified(True)           # as typing does
    dialog.page_timing.pwr_delay.setValue(4321)


def _mine(dialog):
    return ("Mine" in dialog.page_cmds.learned_captures(),
            dialog.page_identity.label_edit.text(), dialog.page_timing.pwr_delay.value())


KEPT = (True, "Den TV", 4321)


@pytest.fixture()
def asked(monkeypatch):
    """The questions asked, each answered with ``asked.answer``: "keep" unless changed."""
    from afterglow.gui import device_own_work

    class Box(device_own_work.QMessageBox):
        def exec(self):
            texts = {button.text(): button for button in self.buttons()}
            asked.append(self.text() + "\n" + self.informativeText())
            keep = texts.pop("Keep my changes")
            assert self.defaultButton() is keep and self.escapeButton() is keep
            asked.buttons.append(list(texts))
            self._clicked = keep if asked.answer == "keep" else next(iter(texts.values()))

        def clickedButton(self):
            return self._clicked

    class Asked(list):
        answer = "keep"
        buttons: list = []
    asked = Asked()
    asked.buttons = []
    monkeypatch.setattr(device_own_work, "QMessageBox", Box)
    return asked


def _begin(wizard, path):
    """A model with codes, one listed without any, or a device no source has."""
    if path == "unlisted":
        _learn(wizard)
    else:
        _pick(wizard, path)
    if path == "Bare":
        wizard.page_search._learn_instead_btn.click()


@pytest.mark.parametrize("path", ["Good", "Bare", "unlisted"])
@pytest.mark.parametrize("how", ["_mfr_box", "_model_box", "source", "Broken"])
def test_looking_for_another_model_loses_no_work(wizard, asked, path, how):
    _begin(wizard, path)
    _work(wizard)
    page = wizard.page_search
    if how == "source" or path != "Good":
        _source(wizard, "logitech_online" if how == "Broken" else "device")
    if how == "Broken":
        page._mfr_box.setText("")
        page._mfr_box.setText("Sony")
        _pick(wizard, "Broken")
    elif how != "source":
        getattr(page, how).edit.setText("Y")
    assert _mine(wizard) == KEPT and not asked and not page.isComplete()


def _again(wizard):
    page = wizard.page_search
    _source(wizard, "logitech_online")
    page._mfr_box.setText("")
    page._mfr_box.setText("Sony")


@pytest.mark.parametrize("path", ["Good", "Bare", "unlisted"])
def test_the_same_choice_made_again_brings_everything_back(wizard, asked, path):
    _begin(wizard, path)
    _work(wizard)
    _source(wizard, "device")
    _again(wizard)
    _begin(wizard, path)
    assert wizard.page_search.isComplete() and _mine(wizard) == KEPT and not asked
    assert (wizard._loaded_tpl or {}).get("model") == (None if path == "unlisted" else path)


@pytest.mark.parametrize("path", ["Good", "Bare", "unlisted"])
def test_another_model_asks_before_it_replaces_work_and_keeps_it_unless_told(
        wizard, asked, path):
    _begin(wizard, path)
    before = wizard._loaded_tpl
    _work(wizard)
    _again(wizard)
    _pick(wizard, "Other")
    assert len(asked) == 1 and "1 code you brought in (Mine)" in asked[0]
    assert "its timing" in asked[0] and "Sony Other" in asked[0] and asked[0].isascii()
    assert asked.buttons == [["Use Sony Other"]]
    page = wizard.page_search
    assert _mine(wizard) == KEPT and wizard._loaded_tpl is before
    # and Next goes on with what was kept, on the path it was made on
    assert page.isComplete() and "kept" in page._status_lbl.text()
    assert (page.search_type.currentData() == "learn") == (path != "Good")
    asked.answer = "replace"
    _again(wizard)
    _pick(wizard, "Other")
    assert len(asked) == 2 and wizard._loaded_tpl["model"] == "Other" and page.isComplete()
    assert _mine(wizard) == (False, "Den TV", 1500)          # a name typed stays


def test_an_unlisted_device_after_work_on_a_model_asks_once(wizard, asked):
    _pick(wizard, "Good")
    _work(wizard)
    _learn(wizard)
    assert len(asked) == 1 and wizard.page_search.search_type.currentData() != "learn"
    assert _mine(wizard) == KEPT and wizard.page_search.isComplete()
    asked.answer = "replace"
    _learn(wizard)
    assert len(asked) == 2 and wizard.page_cmds.get_commands() == []
    assert wizard._loaded_tpl is None and wizard.page_search.isComplete()


def test_learning_a_listed_model_after_work_asks_once(wizard, asked):
    _pick(wizard, "Good")
    _work(wizard)
    _pick(wizard, "Bare")
    asked.answer = "replace"
    wizard.page_search._learn_instead_btn.click()
    assert len(asked) == 1 and wizard._loaded_tpl["model"] == "Bare"


@pytest.mark.parametrize("what", ["name", "nothing"])
def test_a_name_alone_or_nothing_is_not_asked_about(wizard, asked, what):
    _pick(wizard, "Good")
    if what == "name":
        wizard.page_identity.label_edit.setText("Den TV")
        wizard.page_identity.label_edit.setModified(True)
    _pick(wizard, "Other")
    assert not asked and wizard._loaded_tpl["model"] == "Other"
    assert wizard.page_identity.label_edit.text() == ("Den TV" if what == "name"
                                                      else "Sony Other")


def test_the_question_names_a_few_codes_and_counts_all(wizard, asked):
    _learn(wizard)
    _work(wizard, codes=[f"Key{n}" for n in range(7)])
    _again(wizard)
    _pick(wizard, "Good")
    assert "7 codes you brought in (Key0, Key1, Key2, Key3, Key4, ...)" in asked[0]


# - Change model in the editor -------------------------------------------------------
def _device():
    return _model("Old", id="7", label="Living room", power_cmd="Up", always_on=None,
                  press_interkey=300, properties={"NumDiscs": "3"},
                  inputs=[["HDMI 1", "Up"], ["Tape"]], numeric={"fixed": 2},
                  screen_buttons=[["Up", "Go up"]], unknown_field={"kept": 1})


@pytest.fixture()
def editor(wizard):
    return _editor(_device(), "harmony-650")


def _editor(device, remote):
    import copy

    from afterglow.gui.device_editor import DeviceEditor
    from afterglow.gui.source_settings import SourcePreferences
    made = DeviceEditor([_model("Local")], existing=device,
                        project={"devices": [copy.deepcopy(device)], "activities": [],
                                 "settings": {"remote": remote}},
                        source_preferences=SourcePreferences(
                            local_devices=True, logitech_online=True,
                            flipper_irdb_online=False, irdb_online=False))
    _again(made)
    return made


def _saved(editor):
    editor.accept()
    return editor.result_spec


def _give_up(editor, how):
    if how == "learn":
        _learn(editor)
    else:
        _pick(editor, how)


@pytest.mark.parametrize("how", ["Bare", "Broken", "learn"])
def test_a_change_given_up_leaves_the_device_as_it_was(editor, asked, how):
    """A model with codes and then one without: the first was saved."""
    editor.page_identity.label_edit.setText("Den TV")
    _pick(editor, "Good")
    for section in editor.section_names():
        editor.show_section(section)
    assert editor._loaded_tpl["model"] == "Good"
    _give_up(editor, how)
    if how != "learn":
        assert "keeps the model it had" in editor.page_search._status_lbl.text()
    assert editor._loaded_tpl is None and not asked
    assert _saved(editor) == dict(_device(), label="Den TV")
    assert not (editor.renames() or editor.removed_commands() or editor.input_renames()
                or editor.removed_inputs())
    editor.page_cmds.table.item(0, 0).setText("Top")            # and it can be edited on
    assert editor.renames() == {"Up": "Top"}
    assert _saved(editor)["inputs"][0] == ["HDMI 1", "Top"]


@pytest.mark.parametrize("how", ["Bare", "Broken", "learn"])
def test_with_no_change_to_give_up_edits_stay(editor, asked, how):
    _work(editor)
    _give_up(editor, how)
    assert _mine(editor) == KEPT and not asked
    assert _saved(editor)["power_delay"] == 4321


def test_a_model_picked_asks_before_it_replaces_edits(editor, asked):
    _work(editor)
    _pick(editor, "Good")
    assert len(asked) == 1 and "(Mine)" in asked[0] and "its timing" in asked[0]
    assert _mine(editor) == KEPT and editor._loaded_tpl is None
    assert "left as it is" in editor.page_search._status_lbl.text()
    asked.answer = "replace"
    _pick(editor, "Good")
    assert asked.buttons[1] == ["Change to Sony Good"]
    assert editor._loaded_tpl["model"] == "Good" and _mine(editor) == (False, "Den TV", 9000)


@pytest.mark.parametrize("how", ["Bare", "Broken", "learn"])
def test_giving_up_a_model_worked_on_asks_first(editor, asked, how):
    _pick(editor, "Good")
    _work(editor)
    _give_up(editor, how)
    assert len(asked) == 1 and _mine(editor) == KEPT
    assert "still being changed to Sony Good" in editor.page_search._status_lbl.text()
    assert _saved(editor)["model"] == "Good"


def test_the_editor_says_which_model_a_save_would_write(editor, asked):
    """Typing keeps the change, and Save is always there."""
    page = editor.page_search
    _pick(editor, "Good")
    _work(editor)
    page._model_box.edit.setText("O")
    assert "still being changed to Sony Good" in page._status_lbl.text()
    _source(editor, "device")
    assert "still being changed to Sony Good" in page._status_lbl.text()
    assert not page._status_lbl.isHidden() and _mine(editor) == KEPT
    _again(editor)
    _pick(editor, "Good")                       # the same one again changes nothing
    assert _mine(editor) == KEPT and not asked


def test_a_look_at_every_page_is_not_a_change(editor, asked):
    for section in editor.section_names() * 2:
        editor.show_section(section)
    _pick(editor, "Good")
    for section in editor.section_names() * 2:
        editor.show_section(section)
    _pick(editor, "Other")
    assert not asked and editor._loaded_tpl["model"] == "Other"


def _arrange(editor, how):
    page = editor.layout_pages["sound"]
    editor.show_section("sound")
    if how == "buttons":
        page.commands.item(0).setSelected(True)
        page._add()
    else:
        page.opens_box.click()


@pytest.mark.parametrize("how", ["buttons", "switched off or on"])
def test_a_sound_page_arranged_by_hand_is_asked_about(wizard, asked, how):
    """The 688 family's own Sound and Picture pages are the owner's work like the rest."""
    editor = _editor(_device(), "harmony-688")
    _arrange(editor, how)
    made = _saved(editor)
    assert "layouts" in made or "layout_buttons" in made
    _pick(editor, "Good")
    assert len(asked) == 1 and "- its Sound or Picture page\n" in asked[0]
    assert "timing" not in asked[0] and _saved(editor) == made
    asked.answer = "replace"
    _pick(editor, "Good")
    made = _saved(editor)
    assert made["model"] == "Good" and not {"layouts", "layout_buttons"} & set(made)


@pytest.mark.parametrize("how", ["Bare", "Broken", "learn"])
def test_a_change_given_up_brings_the_sound_page_back(wizard, asked, how):
    device = dict(_device(), layouts=["sound"], layout_buttons={"sound": [["Louder", "Up"]]})
    editor = _editor(device, "harmony-688")
    _pick(editor, "Good")
    for section in editor.section_names():
        editor.show_section(section)
    _give_up(editor, how)
    assert _saved(editor) == device and not asked
