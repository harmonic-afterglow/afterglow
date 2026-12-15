"""A build that stops says why in the person's words (docs/error-messages.md): the
thing by its label, what to do, and never a format's or a different remote's name.
These pin the key facts, not every word."""
from __future__ import annotations

import pytest

from afterglow import migrate, problems, project_devices, remotes


@pytest.mark.parametrize("reason, plain", [
    ("an opaque command from another remote has no meaning to lower",
     "in another remote's own format"),
    ("protocol 'x' is unmodulated; this remote's command records require a carrier",
     "without a carrier"),
    ("protocol 'rc6' keeps sender state other than a toggle that changes with each press",
     "changes with every press"),
    ("mark 70000 us exceeds the measured 15-bit field", "longer than this remote can hold"),
    ("something nobody has written a phrase for", "cannot send this kind of code"),
])
def test_a_command_left_out_is_given_a_plain_reason(reason, plain):
    said = migrate.plain_reason(reason)
    assert plain in said
    assert "Harmony One" not in said and "opaque" not in said and "lower" not in said


def test_the_shared_lowering_code_names_no_one_remote():
    from pathlib import Path
    source = Path(migrate.__file__).parent / "backends" / "_gspm" / "shared"
    for name in ("ir_lowering.py", "structures.py"):
        code = (source / name).read_text()
        raised = [line for line in code.splitlines()
                  if "Harmony One" in line and '"""' not in line
                  and ("raise" in line or line.strip().startswith(('"', 'f"')))]
        assert raised == [], name


def test_a_read_only_remote_is_a_limit_of_afterglow_not_of_the_project():
    from dataclasses import replace
    profile = replace(remotes.get("harmony-one"), status=remotes.READ_ONLY)
    assert not profile.buildable
    with pytest.raises(remotes.NotBuildable) as raised:
        profile.require_buildable()
    said = problems.explain(raised.value, "build")
    assert said.full.startswith(f"Afterglow cannot build for the {profile.model} yet")
    assert "limit of Afterglow" in said.full
    assert "experimental" not in said.full and "skin" not in said.full
    assert not said.fault


def test_a_delay_that_is_not_a_number_is_named_as_the_editor_names_it():
    with pytest.raises(problems.Problem) as raised:
        project_devices._milliseconds({"id": "tv", "label": "TV", "press_interkey": "500ms"})
    said = str(raised.value)
    assert "'Pause between commands'" in said and "press_interkey" not in said
    assert said.startswith("Device 'TV'")


def test_a_name_with_a_character_the_one_cannot_show_is_named_with_it(monkeypatch):
    from afterglow.backends.harmony_one import pages
    codes = {c: n for n, c in enumerate("Kjken")}
    monkeypatch.setattr(pages, "measure", lambda _font: ({n: 5 for n in codes.values()},
                                                         codes))
    with pytest.raises(problems.Problem) as raised:
        pages.fit_label("Kj\u00f8kken", {}, 100)
    said = str(raised.value)
    assert said.startswith("The name 'Kj\u00f8kken' uses characters this remote cannot show")
    assert "\u00f8" in said and "Rename" in said


def test_a_vital_command_the_target_cannot_send_names_device_and_remote():
    class Target:
        model = "Harmony 650"
    project = {"devices": [{"id": "tv", "label": "Sony TV", "power_cmd": "Power",
                            "signals": {"Power": {"kind": "backend-opaque"}},
                            "commands": [["Power", "Power", "", "", None]]}]}
    original = migrate.unsendable
    migrate.unsendable = lambda _p, _t: [(project["devices"][0], [(
        "Power", "an opaque command from another remote has no meaning to lower")])]
    try:
        with pytest.raises(problems.Problem) as raised:
            migrate.without_unsendable(project, Target())
    finally:
        migrate.unsendable = original
    said = str(raised.value)
    assert said.startswith("The Harmony 650 cannot send Power for 'Sony TV'")
    assert "another remote's own format" in said and "Find model" in said
    assert "opaque" not in said


def test_the_1100_s_unplayable_commands_are_listed_with_plain_reasons():
    from afterglow.backends.harmony_pk import backend
    assert backend._unplayable(None, ValueError("it has no signal")) == \
        "no code was saved for it"
    assert "another remote's own format" in backend._unplayable(
        {"kind": "backend-opaque"}, ValueError("a backend-opaque signal has nothing"))
    assert "does not know" in backend._unplayable({"kind": "protocol"}, LookupError("x"))


def test_a_build_failure_in_the_flash_log_says_nothing_was_sent(qapp_or_skip, monkeypatch):
    from afterglow.gui import busy, problem_box, tabs
    problem_boxes = []
    monkeypatch.setattr(problem_box, "show", lambda _p, _t, said: problem_boxes.append(said))
    monkeypatch.setattr(busy, "give", lambda _owner: None)

    class Tab:
        log = []
        log_box = type("Box", (), {"append": lambda self, text: Tab.log.append(text)})()

        def _busy(self, _on):
            pass
    tab = Tab()
    tabs.UpdateTab._on_failure(tab, problems.explain(KeyError("."), "build"))
    text = "\n".join(Tab.log)
    assert "\nThe configuration was not built - nothing was sent to the remote." in text
    assert "FAILED" not in text
    assert "fault in Afterglow" in text and "Details: KeyError: '.'" in text
    assert len(problem_boxes) == 1 and problem_boxes[0].fault
    Tab.log.clear()
    tabs.UpdateTab._on_failure(tab, problems.explain(
        problems.Problem("Device 'TV' has 300 commands."), "build"))
    assert "build did not complete" not in "\n".join(Tab.log)
    assert len(problem_boxes) == 1          # a project problem stays in the log


def test_a_name_with_an_apostrophe_keeps_single_quotes_in_where_it_is_used():
    from afterglow import project_references as refs
    project = {"devices": [], "activities": [
        {"id": "a", "label": "Mum's TV", "display": "gone", "enter": []}]}
    wheres = {ref.where for ref in refs.walk(project)}
    assert "activity 'Mum's TV', display" in wheres
    assert not any('"' in where for where in wheres)


def test_a_command_left_out_of_a_build_is_one_whole_sentence(monkeypatch):
    from afterglow import migrate, remotes
    project = {"settings": {"remote": "harmony-900"}, "activities": [],
               "devices": [{"id": "tv", "label": "Mum's TV", "commands": [["Mystery", "M"]],
                            "signals": {"Mystery": {}}}]}
    monkeypatch.setattr(migrate, "unsendable", lambda project, target: [
        (project["devices"][0], [("Mystery", "not this remote's")])])
    monkeypatch.setattr(migrate, "_capability", lambda target: object())
    monkeypatch.setattr(migrate, "_vital", lambda device, names: [])
    _out, lines = migrate.without_unsendable(project, remotes.get("harmony-900"))
    assert lines[0].startswith("Mystery on 'Mum's TV' was left out of this build: the "
                               "Harmony 900 cannot send it")
    assert lines[0].endswith("add the device again with Find model.")
