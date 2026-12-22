"""What a 600/650/665/700 image counts in a byte - the steps of one sequence, the
activities, the characters of a font - is refused when an .ezhex is built, naming the
place, the limit and what to do; never a raw "bytes must be in range(0, 256)". At the
limit it builds."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import pytest

import projects
from afterglow import backends, limits, remotes

ROOT = Path(__file__).resolve().parents[1]


def _build(project, tmp_path):
    from afterglow.build_service import ConfigBuildService
    project["settings"]["out_file"] = str(tmp_path / "a.ezhex")
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)


def _rows(project, key):
    profile = remotes.for_project(project)
    return [row for row in backends.limits(profile, project) if row.key == key]


def _macro(project, steps):
    watch = project["activities"][0]
    watch["soft_buttons"] = [{"label": "Long", "macro": [["command", "tv", "Menu"]] * steps}]
    return project


def _at(key, make, place):
    """The size that uses exactly the maximum at `place`, from a small one's count."""
    small = [row for row in _rows(make(10), key) if row.where == place]
    return 10 + small[0].maximum - small[0].used


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-700"])
def test_a_long_screen_button_is_refused_by_name(remote, tmp_path):
    place = 'Button "Long" on activity "Watch TV"'
    n = _at("steps_per_sequence", lambda k: _macro(projects.project_for(remote), k), place)
    _build(_macro(projects.project_for(remote), n), tmp_path)
    with pytest.raises(limits.TooMuch) as caught:
        _build(_macro(projects.project_for(remote), n + 1), tmp_path)
    text = str(caught.value)
    assert place in text and "at most 255" in text and "Split it" in text


def _start(project, steps):
    project["activities"][0]["enter"] = [["command", "tv", "Menu"]] * steps
    return project


def test_a_long_activity_start_is_refused_by_name(tmp_path):
    place = 'The start of activity "Watch TV"'
    n = _at("steps_per_sequence", lambda k: _start(projects.project_for("harmony-650"), k),
            place)
    _build(_start(projects.project_for("harmony-650"), n), tmp_path)
    with pytest.raises(limits.TooMuch, match=place):
        _build(_start(projects.project_for("harmony-650"), n + 1), tmp_path)


def _labels(project, count):
    """`count` labels of different Hangul syllables, on soft buttons."""
    watch = project["activities"][0]
    syllables = [chr(0xAC00 + k) for k in range(count)]
    watch["soft_buttons"] = [[syllables[k] + syllables[k + 1] if k + 1 < count
                              else syllables[k], "tv", "Menu"] for k in range(0, count, 2)]
    return project


def test_too_many_different_characters_is_refused_not_a_raw_error(tmp_path):
    project = _labels(projects.project_for("harmony-650"), 10)
    [font] = [row for row in _rows(project, "characters_per_font")
              if row.used == max(r.used for r in _rows(project, "characters_per_font"))][:1]
    n = 10 + font.maximum - font.used
    _build(_labels(projects.project_for("harmony-650"), n), tmp_path)
    with pytest.raises(limits.TooMuch, match=r"Font \d+ has \d+ different characters in its names; this remote holds at "
                       "most 255. Use fewer different letters"):
        _build(_labels(projects.project_for("harmony-650"), n + 1), tmp_path)


def _activities(project, count):
    base = project["activities"][2]
    project["activities"] = [dict(base, id=f"a{k}", label=f"A{k}") for k in range(count)]
    return project


def test_too_many_activities_is_refused_not_an_overflow(tmp_path):
    rows = _rows(_activities(projects.project_for("harmony-650"), 3), "activities")
    n = rows[0].maximum
    assert n == 249                    # the audit's probe: 249 built, 250 overflowed
    _build(_activities(projects.project_for("harmony-650"), n), tmp_path)
    with pytest.raises(limits.TooMuch, match=rf"The project has {n + 1} activities; this "
                       rf"remote holds at most {n}\. Remove activities\."):
        _build(_activities(projects.project_for("harmony-650"), n + 1), tmp_path)


def test_every_count_of_an_ordinary_project_is_within_its_limit():
    project = projects.project_for("harmony-650")
    rows = backends.limits(remotes.for_project(project), project)
    assert rows and not limits.over(rows)
    assert {"steps_per_sequence", "activities", "characters_per_font",
            "state_variables"} <= {row.key for row in rows}


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-700"])
def test_help_hold_never_spills_into_the_device_byte(remote, tmp_path):
    from afterglow import ezhex
    from afterglow.backends.harmony_650 import command_index, compose

    project = projects.project_for(remote)
    device = project["devices"][0]
    device["press_interkey"] = 25500
    _build(project, tmp_path)
    image = ezhex.read((tmp_path / "a.ezhex").read_bytes()).payload
    assert any((0x00ff, compose.DEVICE_ATOM) in obj["atoms"]
               for obj in command_index.objects(image))

    device["press_interkey"] = 25600
    with pytest.raises(limits.TooMuch) as error:
        _build(project, tmp_path)
    assert device["label"] in str(error.value)
    assert "Pause between commands" in str(error.value)
    assert "25,500" in str(error.value)
