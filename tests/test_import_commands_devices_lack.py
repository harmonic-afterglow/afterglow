"""A 900 or 1100 configuration whose keys or steps send a device a command it does not
have. Older Afterglow builds bound the number keys to "Number0".."Number9" on devices
whose own are "0".."9"; imported as it was, such a project would not build. A number key
is pointed at the device's own digit; anything else naming a missing command is left out
by the rule of its place and said in Import Complete, steps first.

The configurations here are built from the synthetic household and then edited the way
those builds wrote them - no real configuration is used.
"""
from __future__ import annotations

import contextlib
import io
import json
import re

import projects
from conftest import ROOT

TV = "40009001"          # the household's television, as the 900 builder numbers it


def _tree(tmp_path):
    from afterglow import ezhex
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for("harmony-900")
    out = tmp_path / "built.ezhex"
    project["settings"]["out_file"] = str(out)
    tree = tmp_path / "tree"
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        ezhex.unpack(str(out), str(tree))
    return tree


def _edit(tree, change):
    xml = tree / "userconfig" / "UserConfiguration.xml"
    text = xml.read_text(encoding="utf-8")
    first = re.search(r"<Activity>.*?</Activity>", text, re.S)
    xml.write_text(text[:first.start()] + change(first.group(0)) + text[first.end():],
                   encoding="utf-8")


def _key(activity, slot, command):
    return re.sub(rf'(<Button name="{slot}"><Label />)<ActionId>[^<]*</ActionId>',
                  rf"\1<ActionId>{TV}_{command}_Hold</ActionId>", activity, count=1)


def _import(tree):
    from afterglow import importer
    with contextlib.redirect_stdout(io.StringIO()):
        return importer.import_result(str(tree))


def _built_buttons(project, tmp_path):
    """{key: ActionId} of the first activity, as the project builds."""
    from afterglow import ezhex
    from afterglow.build_service import ConfigBuildService
    out = tmp_path / "again.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        ezhex.unpack(str(out), str(tmp_path / "again"))
    text = (tmp_path / "again" / "userconfig" / "UserConfiguration.xml").read_text()
    first = re.search(r"<Activity>.*?</Activity>", text, re.S).group(0)
    return dict(re.findall(r'<Button name="(\w+)"><Label /><ActionId>([^<]*)</ActionId>',
                           first))


def test_a_number_key_bound_to_number0_sends_the_device_s_own_0(tmp_path):
    tree = _tree(tmp_path)
    _edit(tree, lambda a: _key(a, "Number0", "Number0"))
    result = _import(tree)
    assert not any("Number0" in note for note in result.warnings), result.warnings
    buttons = _built_buttons(result.project, tmp_path)      # it builds again
    assert buttons["Number0"] == f"{TV}_0_Hold"


def test_a_key_sending_a_missing_command_is_left_to_the_activity_s_routing(tmp_path):
    tree = _tree(tmp_path)
    _edit(tree, lambda a: _key(a, "Menu", "NoSuchCommand"))
    result = _import(tree)
    said = [note for note in result.warnings if "NoSuchCommand" in note]
    assert len(said) == 1 and "Menu key" in said[0] and "left out" in said[0]
    assert "usually do" in said[0] and said[0].isascii() and " - " in said[0]
    activity = result.project["activities"][0]
    assert "Menu" not in (activity.get("hard_macros") or {})
    buttons = _built_buttons(result.project, tmp_path)
    assert buttons["Menu"] == f"{TV}_Menu_Hold"             # the television's own Menu


def test_a_step_sending_a_missing_command_is_said_first(tmp_path):
    from afterglow.backends.harmony_pk.builder.actions import _a_send
    tree = _tree(tmp_path)
    step = _a_send(TV, "NoSuchStep")
    _edit(tree, lambda a: _key(a, "Menu", "NoSuchCommand").replace(
        "<EnterActions>", "<EnterActions>" + step, 1))
    result = _import(tree)
    assert result.warnings[0].startswith("A step was left out: ")
    assert "NoSuchStep" in result.warnings[0]
    assert any("NoSuchCommand" in note for note in result.warnings[1:])
    enter = json.dumps(result.project["activities"][0].get("enter"))
    assert "NoSuchStep" not in enter
    _built_buttons(result.project, tmp_path)                 # it builds


def test_a_configuration_with_nothing_missing_imports_as_before(tmp_path, monkeypatch):
    from afterglow.backends.harmony_pk import importer
    tree = _tree(tmp_path)
    mended = _import(tree)
    monkeypatch.setattr(importer._HarmonyPkImport, "_mend_commands_devices_lack",
                        lambda self: None)
    plain = _import(tree)
    assert json.dumps(mended.project, sort_keys=True) == json.dumps(plain.project,
                                                                    sort_keys=True)
    assert mended.warnings == plain.warnings == ()
