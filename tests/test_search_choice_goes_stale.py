"""The Find your device page: Next, and the pages behind it, belong to the model picked
now. A model picked before another one, another search or another source is gone from
all of them, whatever order the database answers in."""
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


def _nothing_carried(wizard):
    identity = wizard.page_identity
    return (not wizard.page_search.isComplete() and wizard._loaded_tpl is None
            and wizard.page_cmds.get_commands() == []
            and (identity.label_edit.text(), identity.mfr_edit.text(),
                 identity.model_edit.text()) == ("", "", ""))


@pytest.mark.parametrize("second", ["Bare", "Broken"])
def test_a_model_that_brings_nothing_takes_the_one_before_it_away(wizard, second):
    _pick(wizard, "Good")
    assert wizard.page_search.isComplete() and wizard._loaded_tpl["model"] == "Good"
    _pick(wizard, second)
    assert _nothing_carried(wizard)
    assert not wizard.page_search._status_lbl.isHidden()        # why is still said


@pytest.mark.parametrize("box", ["_mfr_box", "_model_box"])
def test_typing_another_search_takes_the_model_away(wizard, box):
    _pick(wizard, "Good")
    getattr(wizard.page_search, box).edit.setText("Yam")
    assert _nothing_carried(wizard)
    assert wizard.page_search._status_lbl.isHidden()            # "Good ... click Next"


@pytest.mark.parametrize("source", ["all", "device"])
def test_another_source_takes_the_model_away(wizard, source):
    _pick(wizard, "Good")
    _source(wizard, source)
    assert _nothing_carried(wizard)


def test_learning_an_unlisted_device_after_a_model_starts_empty(wizard):
    _pick(wizard, "Good")
    page = wizard.page_search
    page.search_type.setCurrentIndex(page.search_type.findData("learn"))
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
    assert _nothing_carried(wizard)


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
