"""A 5xx keeps a device's pause between commands as Logitech's 5xx files do: a second
record of each code that a sequence sends - a step, a favourite's digit, a power or input
change, Help - leading with the device's pause, where the record its keys send leads with
50 ms (afterglow-research/555-digit-pause-2026-12-15.md). Number steps ignored the pause
and favourites honoured it only past the send's own 100 ms gate."""
from __future__ import annotations

import collections

import projects
from afterglow.backends.harmony_555 import command_index, devices, generate


def _leads(project) -> list[collections.Counter]:
    image = generate.build(project, stamp_fields=(0, 0, 12, 0, 0, 2026))
    image = image["image"] if isinstance(image, dict) else image
    return [collections.Counter(command["waveforms"]["press"]["entry_us"] // 1000
                                for command in device["commands"])
            for device in command_index.inspect(bytes(image))["devices"]]


def test_a_device_with_no_pause_named_gets_logitechs_commonest():
    assert devices.sequence_lead_ms({}) == 500
    assert devices.sequence_lead_ms({"press_interkey": 300}) == 300
    assert devices.sequence_lead_ms({"press_interkey": 0}) == 50     # never under a key's


def test_codes_a_sequence_sends_get_a_record_leading_with_the_pause():
    project = projects.project_for("harmony-555")
    project["devices"][0]["press_interkey"] = 300
    leads = _leads(project)
    assert 300 in leads[0] and 50 in leads[0]        # its keys' records, and its sequences'
    project["devices"][0]["press_interkey"] = 50     # a pause no longer than a key's lead-in
    assert set(_leads(project)[0]) == {50}


def test_a_favourites_digits_have_no_wait_between_them():
    """Favourites wrote a wait between digits where Number steps wrote none; both now
    space the digits by the records they send."""
    from afterglow.backends.harmony_555 import activities, keys
    project = projects.project_for("harmony-555")
    tv = project["devices"][0]
    tv["press_interkey"] = 800
    activity = project["activities"][0]
    activity["image_buttons"] = [["Radio", "channel", "702", None]]
    lowered = devices.lowered_devices(project, keys.Keypad())
    planned = activities.plan(project, lowered, keys.Keypad())
    radio = [button[1] for act in planned["activities"]
             for button in act.get("buttons") or [] if button and button[0] == "Radio"]
    assert radio and len(radio[0]) == 3
    assert [step[0] for step in radio[0]] == ["send"] * 3


def test_the_pause_comes_back_from_the_records_lead_in(tmp_path):
    """The import read a device's pause from how long Help held its codes; Logitech keeps
    it as the lead-in of the copies sequences send, which is what it now reads."""
    import contextlib
    import io

    from afterglow import ezhex, importer, payloads, remotes
    project = projects.project_for("harmony-555")
    project["devices"][0]["press_interkey"] = 700
    image = generate.build(project, stamp_fields=(0, 0, 12, 0, 0, 2026))
    image = image["image"] if isinstance(image, dict) else image
    profile = remotes.get("harmony-555")
    source = tmp_path / "source"
    payloads.get(profile.payload).unpack(bytes(image), str(source))
    (source / ".ezhex_header").write_bytes(ezhex.header_for_profile(profile))
    with contextlib.redirect_stdout(io.StringIO()):
        back = importer.import_result(source).project
    assert back["devices"][0]["press_interkey"] == 700
