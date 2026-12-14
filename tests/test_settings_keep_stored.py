"""Saving the Remote Settings tab keeps a stored language or remote setting the tab does
not offer, instead of writing its first choice over it (#33)."""
from __future__ import annotations

import pytest

import projects


@pytest.fixture
def settings_tab(qapp_or_skip):
    from afterglow.gui.tabs import SettingsTab

    def make(project):
        tab = SettingsTab(project)
        tab.refresh()
        return tab
    return make


def test_a_language_the_tab_does_not_offer_is_kept(settings_tab):
    project = projects.project_for("harmony-one")
    project["settings"]["locale"] = "xx-not-here"
    tab = settings_tab(project)
    assert tab.locale.currentData() == "xx-not-here"
    assert "as the project has it" in tab.locale.currentText()
    tab.save()
    assert project["settings"]["locale"] == "xx-not-here"


def test_an_offered_language_and_no_language_are_as_before(settings_tab):
    project = projects.project_for("harmony-one")
    project["settings"].pop("locale", None)
    tab = settings_tab(project)
    count = tab.locale.count()
    assert tab.locale.currentData() == "enu"
    project["settings"]["locale"] = "enu"
    tab.refresh()
    assert tab.locale.count() == count and tab.locale.currentData() == "enu"


def test_a_remote_setting_the_tab_does_not_offer_is_kept(settings_tab):
    from afterglow import preferences, remotes
    from afterglow.qt.QtWidgets import QComboBox
    profile = remotes.get("harmony-900")
    combos = [key for key, definition in preferences.definitions(profile).items()
              if preferences.choices(definition)]
    if not combos:
        pytest.skip("the 900 has no setting with choices")
    key = combos[0]
    project = projects.project_for("harmony-900")
    project["settings"][key] = "a value no choice has"
    tab = settings_tab(project)
    assert isinstance(tab.prefs[key], QComboBox)
    tab.save()
    assert project["settings"][key] == "a value no choice has"
