"""Every develop remote's counts are data: `backends.limits(profile, project)` gives
each as used / maximum, and a build over any of them is refused naming the place, the
limit and what to do (limits.TooMuch) - never a raw byte error or a format's own words
("section 15 counts at most 255 entries"). At the limit it builds."""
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


def _rows(project):
    return backends.limits(remotes.for_project(project), project)


@pytest.mark.parametrize("remote", ["harmony-900", "harmony-1100", "harmony-one",
                                    "harmony-800", "harmony-650", "harmony-700",
                                    "harmony-555"])
def test_an_ordinary_project_has_counts_and_is_within_them(remote):
    project = projects.project_for(remote)
    rows = _rows(project)
    assert not limits.over(rows)
    keys = {row.key for row in rows}
    if remote not in ("harmony-900", "harmony-1100"):
        assert {"commands_per_device", "state_variables"} <= keys
    assert all(row.maximum > 0 and row.where for row in rows)


def _activities(remote, count):
    project = projects.project_for(remote)
    base = project["activities"][2]
    project["activities"] = [dict(base, id=f"{100 + k}", label=f"A{k}")
                             for k in range(count)]
    return project


def test_the_ones_activity_tables_are_refused_in_plain_words(tmp_path):
    # the audit's probe: 246 activities build, 247 passed section 15's byte
    _build(_activities("harmony-one", 246), tmp_path)
    with pytest.raises(limits.TooMuch, match=r"The project has \d+ switch tables \(about "
                       r"two an activity\); this remote holds at most 255\. Remove "
                       r"activities\."):
        _build(_activities("harmony-one", 247), tmp_path)


def test_the_800s_activity_tables_are_refused_in_plain_words(tmp_path):
    # numbered in a byte where a switch names them: before, a raw struct.error at 250
    _build(_activities("harmony-800", 246), tmp_path)
    with pytest.raises(limits.TooMuch, match=r"The project has 256 switch tables"):
        _build(_activities("harmony-800", 247), tmp_path)


def test_a_table_past_its_64_kib_window_is_said_in_plain_words():
    from afterglow.backends.harmony_800 import structures
    with pytest.raises(limits.TooMuch, match=r"bytes in one of the remote's tables .*at "
                       r"most 65,536\. Remove activities or screen buttons\."):
        structures._align_window(bytearray(), 0x10001)


def _plain_devices(count):
    """`count` devices of one command each, no power or inputs: only their number counts."""
    project = projects.project_for("harmony-555")
    tv = project["devices"][0]
    project["devices"] = [{
        "schema": "afterglow-project-device/1", "id": f"x{k}", "label": f"Box {k}",
        "type": "Television", "signals": {"Menu": tv["signals"]["Menu"]},
        "commands": [["Menu", "Menu", "", "", None]]} for k in range(count)]
    for act in project["activities"]:
        for key in ("display", "volume", "control"):
            act[key] = "x0"
        act["power_on_devices"], act["power_off_devices"] = ["x0"], []
        act["enter"], act["leave"] = [], []
        act["soft_buttons"], act["image_buttons"] = [], []
        act.pop("hard_macros", None)
    project["power_off_all"] = []
    return project


def test_a_5xx_with_more_devices_than_a_byte_counts_is_refused(tmp_path):
    rows = limits.most(_rows(_plain_devices(255)))
    assert rows["devices"].used == 255 and not limits.over(list(rows.values()))
    with pytest.raises(limits.TooMuch, match=r"The project has 256 devices; this remote "
                       r"holds at most 255\. Remove devices\."):
        _build(_plain_devices(256), tmp_path)


def test_a_650_with_very_many_devices_is_refused_not_a_struct_error(tmp_path):
    project = projects.project_for("harmony-650")
    sig = project["devices"][0]["signals"]["Menu"]
    for k in range(120):
        project["devices"].append({
            "schema": "afterglow-project-device/1", "id": f"x{k}", "label": f"Box {k}",
            "type": "Television", "signals": {"On": sig, "Off": sig, "A": sig, "B": sig},
            "commands": [[c, c, "", "", None] for c in ("On", "Off", "A", "B")],
            "power_on_cmd": "On", "power_off_cmd": "Off", "inputs": [["A", "A"], ["B", "B"]]})
    with pytest.raises(limits.TooMuch, match=r"state variables .*at most 128\. Use fewer "
                       r"devices\."):
        _build(project, tmp_path)


def test_the_one_s_and_800_s_size_is_judged_by_their_profiles_saying_by_how_much():
    # the size limit is the profile's ("space", space.py), no longer the builders'
    from afterglow import remotes, space
    profile = remotes.get("harmony-one")
    report = space.judge(profile, b"GSPM" + bytes(3_735_552 - 4 + 1))
    assert report.zone == space.OVER_TRUE
    assert "1 KB past" in space.refusal_line(report, profile.model)



def test_the_800_s_size_is_its_image_without_the_erased_flash_after_it(tmp_path):
    """The 800's payload is its whole partition; what counts is up to the end of what was
    written (gsgd.trimmed), and the refusal says by how much, as the One's does."""
    from dataclasses import replace

    from afterglow import ezhex, space
    profile = remotes.get("harmony-800")
    _build(projects.project_for("harmony-800"), tmp_path)
    payload = ezhex.read((tmp_path / "a.ezhex").read_bytes()).payload
    used = backends.for_profile(profile).space_used(payload, profile)["image"]
    assert used == len(payload)
    # as a whole-partition read gives it back: the same size
    read_back = payload + b"\xff" * 2_000_000
    assert backends.for_profile(profile).space_used(read_back, profile)["image"] == used
    assert space.judge(profile, payload).zone == space.UNDER
    small = replace(profile, space={"measures": [{"id": "image", "true": used - 1024,
                                                     "safe": used - 2048}]})
    report = space.judge(small, read_back)
    assert report.zone == space.OVER_TRUE
    assert "2 KB past the Harmony 800's limit" in space.refusal_line(report, profile.model)


def test_a_limit_is_said_as_a_sentence_with_grouped_numbers():
    """The place starts the sentence with a capital, whatever case the backend gave it,
    and big numbers are grouped as the size messages group them."""
    row = limits.Limit("table_bytes", "bytes", 65_600, 65_536, 'device "AVR"',
                       "Remove commands it does not need.")
    said = limits.message([row])
    assert said.startswith('Device "AVR" has 65,600 bytes')
    assert "at most 65,536." in said
    assert said.endswith("Remove commands it does not need.")
