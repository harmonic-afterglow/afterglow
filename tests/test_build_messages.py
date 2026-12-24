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
        code = (source / name).read_text(encoding="utf-8")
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


@pytest.mark.parametrize("value", ["500ms", -1, float("inf"), "NaN", "1.5"])
def test_a_delay_that_is_not_a_number_is_named_as_the_editor_names_it(value):
    with pytest.raises(problems.Problem) as raised:
        project_devices._milliseconds({"id": "tv", "label": "TV", "press_interkey": value})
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

        def _say(self, line, _kind=None):
            Tab.log.append(line)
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


# A name a remote cannot draw: too wide for its screen, or with a character its fonts
# lack. One test per remote per message, so a merge that drops one is seen.

def test_a_pad_label_with_a_character_the_one_cannot_show_is_named_with_it(monkeypatch):
    from afterglow.backends.harmony_one import pages
    codes = {c: n for n, c in enumerate("Kjken")}
    monkeypatch.setattr(pages, "measure", lambda _font: ({n: 5 for n in codes.values()},
                                                         codes))
    with pytest.raises(problems.Problem) as raised:
        pages.pad_label("Kjøkken", {})
    assert str(raised.value) == ("The name 'Kjøkken' uses characters this remote "
                                 "cannot show: ø. Rename it without them.")


def test_a_name_with_a_character_the_800_cannot_show_is_named_with_it(monkeypatch):
    from afterglow.backends.harmony_800 import pages
    codes = {c: n for n, c in enumerate("Kjken")}
    monkeypatch.setattr(pages, "measure", lambda _font: ({n: 5 for n in codes.values()},
                                                         codes))
    with pytest.raises(problems.Problem) as raised:
        pages.fit_label("Kjøkken", {}, 100)
    assert str(raised.value).startswith("The name 'Kjøkken' uses characters this "
                                        "remote cannot show: ø.")


def _650_fonts():
    from afterglow.backends.harmony_650 import compose
    codes = {c: n for n, c in enumerate("TV Guide")}
    return compose.Fonts(records=[{"codes": codes, "widths": {n: 6 for n in codes.values()},
                                   "height": 10, "look": ""}], roles={})


def test_a_name_with_a_character_the_650_cannot_show_is_named_with_it():
    with pytest.raises(problems.Problem) as raised:
        _650_fonts().label("TV é", 0)
    assert str(raised.value) == ("The name 'TV é' uses characters this remote "
                                 "cannot show: é. Rename it without them.")


def test_a_name_too_wide_for_the_650_s_screen_says_to_shorten_it():
    with pytest.raises(problems.Problem) as raised:
        _650_fonts().label("TV", 0, room=5)            # two letters of 6 px; nothing to cut
    said = raised.value
    assert str(said) == ("The name 'TV' is too wide for the remote's screen. Use a "
                         "shorter name.")
    assert "12 pixels" in said.details and not said.fault


class _555Face:
    """A typeface of 6-pixel letters that has only the letters given."""

    def __init__(self, letters):
        self.letters = letters

    def has(self, character):
        return character in self.letters

    def width(self, text):
        return 6 * len(text)


def _555_image(letters="TV Guide"):
    from afterglow.backends.harmony_555 import generate
    image = generate.Image.__new__(generate.Image)
    image.face, image.english_words = _555Face(letters), {}
    return image


def test_a_name_too_wide_for_the_555_s_screen_says_to_shorten_it():
    from afterglow.backends.harmony_555 import generate
    text = "W" * (generate.WIDTH // 6 + 1)
    page = {"lines": [{"text": text, "align": "centre", "x": 0, "y": 20,
                       "attribute": 0}]}
    with pytest.raises(problems.Problem) as raised:
        _555_image(letters="W").lines(page)
    assert str(raised.value) == (f"The name '{text}' is too wide for the remote's screen. "
                                 "Use a shorter name.")
    assert "wider than the screen" in raised.value.details


def _555_line(text):
    return {"text": text, "attribute": 0}


def test_a_name_with_a_character_the_555_cannot_show_is_named_with_it():
    with pytest.raises(problems.Problem) as raised:
        _555_image()._codes([[[_555_line("TV é")]]])
    assert str(raised.value) == ("The name 'TV é' uses characters this remote "
                                 "cannot show: é. Rename it without them.")


def test_names_with_a_character_the_555_cannot_show_are_named_together():
    with pytest.raises(problems.Problem) as raised:
        _555_image()._codes([[[_555_line("TV é"), _555_line("Guide é")]]])
    assert str(raised.value) == ("The names 'Guide é', 'TV é' use characters this "
                                 "remote cannot show: é. Rename them without those "
                                 "characters.")


def test_the_timing_page_names_each_field_as_a_refusal_does():
    """One list of names (project_devices.FIELD_NAMES): the page's help covers exactly
    those fields."""
    from afterglow.gui import device_timing
    assert set(device_timing.TIMING_HELP) == set(project_devices.FIELD_NAMES)
    assert set(project_devices.FIELD_NAMES) == set(project_devices.MILLISECOND_FIELDS)
