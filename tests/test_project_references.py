"""The one walk over a project's references (project_references), against the
sentinel's household: it finds every use of every name the household has, and no
other."""
from __future__ import annotations

import pytest

from afterglow import project_references as refs
from test_reference_sentinel import COMMANDS, DEVICES, INPUTS, _by_id, _definitions, \
    household, occurrences


def _named(project, kind, device, name=None):
    return [ref for ref in refs.walk(project) if ref.names(kind, device, name)]


@pytest.mark.parametrize("did, name, _place", COMMANDS)
def test_every_use_of_a_command_is_found(did, name, _place):
    project = household()
    uses = occurrences(project, name) - _definitions(_by_id(project, did), name)
    assert len(_named(project, refs.COMMAND, did, name)) == uses


@pytest.mark.parametrize("did, name, _place", INPUTS)
def test_every_use_of_an_input_is_found(did, name, _place):
    project = household()
    defined = sum(entry[0] == name for entry in _by_id(project, did)["inputs"])
    assert len(_named(project, refs.INPUT, did, name)) == occurrences(project, name) - defined


@pytest.mark.parametrize("did", DEVICES)
def test_every_use_of_a_device_is_found(did):
    project = household()
    # every occurrence but its own id; a carried state's DeviceId is a use
    assert len(_named(project, refs.DEVICE, did)) == occurrences(project, did) - 1


def test_the_household_has_nothing_dangling_and_a_removed_command_would():
    project = household()
    assert refs.dangling(project) == []
    tv = _by_id(project, "dTV")
    tv["commands"] = [row for row in tv["commands"] if row[0] != "tvFavCmd"]
    [left] = refs.dangling(project)
    assert left.name == "tvFavCmd" and "favourite 'Fav'" in left.where


def test_a_name_is_compared_in_one_form():
    assert refs.canonical(7) == refs.canonical("7") == "7"
    assert refs.canonical("Café") == refs.canonical("Café")
    assert refs.canonical("Play") != refs.canonical("play")
    assert refs.canonical(None) is None


def test_a_rename_moves_a_chain_once():
    project = household()
    tv = _by_id(project, "dTV")
    moved = refs.rename(project, refs.COMMAND, "dTV",
                        {"tvEnterCmd": "tvLeaveCmd", "tvLeaveCmd": "Gone"})
    assert moved == 2
    watch = project["activities"][0]
    assert watch["enter"][0] == ["command", "dTV", "tvLeaveCmd"]
    assert watch["leave"][0] == ["command", "dTV", "Gone"]
    assert tv["power_on_cmd"] == "tvPowerOn"


def test_a_removed_macro_step_takes_an_emptied_button_with_it():
    project = household()
    refs.remove(project, refs.COMMAND, "dTV", ["tvButtonMacroCmd"])
    # the macro kept its delay step; with that gone too, the button's place is empty
    watch = project["activities"][0]
    assert watch["soft_buttons"][2]["macro"] == [["delay", "dTV", 200]]
    refs.remove(project, refs.DEVICE, "dTV")
    assert "soft_buttons" not in watch or not any(watch["soft_buttons"])


def test_each_reference_moves_its_own_place():
    """Three places of one activity - its input, a favourite, the key after a favourite -
    once moved whichever of them was walked last."""
    project = {"devices": [{"id": "7", "commands": [["A", "A"], ["B", "B"]],
                            "inputs": [["One", "A"], ["Two", "B"]]}],
               "activities": [{"id": "1", "label": "Watch", "input": ["7", "One"],
                               "image_buttons": [["Fav", "command", ["7", "A"], None]],
                               "channel_confirm": ["7", "B"]}]}
    refs.rename(project, refs.COMMAND, "7", {"A": "A2"})
    refs.rename(project, refs.INPUT, "7", {"One": "Uno"})
    [activity] = project["activities"]
    assert activity["image_buttons"] == [["Fav", "command", ["7", "A2"], None]]
    assert activity["channel_confirm"] == ["7", "B"]
    assert activity["input"] == ["7", "Uno"]
