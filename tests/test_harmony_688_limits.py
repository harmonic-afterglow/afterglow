"""Every count a Harmony 688 configuration holds is a clear error at build time, naming
what is over, where, the limit and what to do (generate.counts, refused by
afterglow.limits.check); at the limit a project builds. The maxima are the format's, and
on a 688: 251 activities, a 255-row device page, 255 devices, 120 database devices and a
200-step macro run (2026-12-14).
"""
from __future__ import annotations

import pytest

from afterglow import ir_signal, limits
from afterglow.backends.harmony_688 import bmbm, generate, importing, infrared
from test_harmony_688_generate import BUILT


def device(n: int, commands: int, keyed: int = 0, *, power=False, inputs=0, **more):
    names = [f"Cmd {k:03d}" for k in range(commands)]
    keys = ["VolumeUp", "VolumeDown", "VolumeMute", "ChannelUp", "ChannelDown"]
    d = {"schema": "afterglow-project-device/1", "id": str(n + 1), "label": f"Dev {n + 1}",
         "commands": [[c, c, "", "", keys[k] if k < keyed else None]
                      for k, c in enumerate(names)],
         "signals": {c: ir_signal.protocol_signal(
             "nec1", {"address": n % 256, "command": k % 256}, name=c)
             for k, c in enumerate(names)}, **more}
    if power:
        d["power_on_cmd"], d["power_off_cmd"] = names[0], names[1]
    else:
        d["always_on"] = True
    if inputs:
        d["inputs"] = [[f"In {k + 1}", names[2 + k]] for k in range(inputs)]
    return d


def activity(n: int, owner: dict, **more):
    return {"label": f"Act {n + 1}", "type": "VirtualTelevisionN", "display": owner["id"],
            "volume": owner["id"], "control": owner["id"], "power_on_devices": [],
            "enter": [], **more}


def refused(devices, activities=(), **kwargs) -> str:
    with pytest.raises(limits.TooMuch) as caught:
        generate.platform(BUILT, devices, activities=activities, **kwargs)
    return str(caught.value)


def builds(devices, activities=(), **kwargs) -> bytes:
    payload = generate.platform(BUILT, devices, activities=activities, **kwargs)
    bmbm.read(payload)
    return payload


def test_commands_on_one_device():
    builds([device(0, 255, 1)])
    message = refused([device(0, 256, 2)])
    assert message == ('Device "Dev 1" has 256 commands with IR; this remote holds at '
                       'most 255. Remove commands, or split the device in two.')


def test_rows_on_a_device_page():
    d = device(0, 10)
    d["screen_buttons"] = [[f"Cmd {k % 10:03d}", f"Row {k}"] for k in range(254)]
    builds([d])
    d["screen_buttons"].append(["Cmd 000", "Row 254"])
    message = refused([d])
    assert message.startswith('Device "Dev 1" has 255 commands on its page; this remote '
                              'holds at most 254. Put more of them on keys')


def test_devices():
    builds([device(n, 2) for n in range(255)])
    message = refused([device(n, 2) for n in range(256)])
    assert message == ("The project has 256 devices; this remote holds at most 255. "
                       "Remove devices.")


def test_activities():
    tv = device(0, 4)
    builds([tv], [activity(n, tv) for n in range(251)])
    message = refused([tv], [activity(n, tv) for n in range(252)])
    assert message == ("The project has 252 activities; this remote holds at most 251. "
                       "Remove activities.")


def test_memory_for_power_and_inputs():
    builds([device(n, 4, power=True, inputs=1) for n in range(29)])
    message = refused([device(n, 4, power=True, inputs=1) for n in range(30)])
    assert message.startswith("The project has 66 bytes of memory for power and inputs; "
                              "this remote holds at most 64.")
    assert "Mark some devices as always on" in message
    # the welcome takes a byte of it too
    refused([device(n, 4, power=True, inputs=1) for n in range(29)], welcome=True)


def test_screen_buttons_and_favorites_on_an_activity():
    tv = device(0, 4)

    def act(buttons, favorites):
        return activity(0, tv, soft_buttons=[[f"B {k}", "1", "Cmd 002"]
                                             for k in range(buttons)],
                        image_buttons=[[f"F {k}", "macro", [["command", "1", "Cmd 003"]]]
                                       for k in range(favorites)])
    builds([tv], [act(254, 254)])
    message = refused([tv], [act(255, 1)])
    assert message == ('Activity "Act 1" has 255 screen buttons; this remote holds at '
                       'most 254. Remove some.')
    message = refused([tv], [act(1, 255)])
    assert message == ('Activity "Act 1" has 255 favorites; this remote holds at most '
                       '254. Remove some.')


def test_the_wait_between_keys():
    builds([device(0, 4, press_interkey=25_500)])
    message = refused([device(0, 4, press_interkey=25_600)])
    assert message.startswith('Device "Dev 1" has 25,600 milliseconds of wait between '
                              'keys; this remote holds at most 25,500.')


def test_a_long_wait_is_several_and_reads_back_as_one():
    """A power-on delay or a macro's delay past the 25.5 s one wait holds was built as
    25.5 s; it is now waits in a row, read back as the one delay."""
    tv = device(0, 6, power=True, power_delay=60_000, press_interkey=1_000)
    tv["commands"][4][4] = "Play"
    timed = [["command", "1", "Cmd 004"], ["delay", "1", 60_000], ["command", "1", "Cmd 005"]]
    act = activity(0, tv, power_on_devices=["1"],
                   image_buttons=[["Timed", "macro", timed]])
    built = builds([tv], [act])
    read, notes = importing.read_project(built)
    assert notes == []
    assert read["devices"][0]["power_delay"] == 60_000
    macro = next(b for b in read["activities"][0]["image_buttons"] if b[0] == "Timed")
    assert [step[0] for step in macro[2]] == ["command", "delay", "command"]
    assert macro[2][1][2] == 60_000
    assert generate.platform(BUILT, read["devices"], activities=read["activities"]) == built


def test_a_channel_longer_than_six_digits_is_listed_but_not_typed():
    tv = device(0, 12)
    for n in range(10):
        tv["commands"][n][4] = f"Number{n}"
        tv["commands"][n][0] = tv["commands"][n][1] = f"{n}"
        tv["signals"][f"{n}"] = tv["signals"].pop(f"Cmd {n:03d}")
    act = activity(0, tv, channels=[["Long", "1234567", None], ["Short", "123", None]])
    skipped = []
    builds([tv], [act], skipped=skipped)
    assert any("1234567 has more than the 6 digits" in note for note in skipped)


def test_a_carrier_below_what_the_remote_makes():
    tv = device(0, 2)
    tv["signals"]["Cmd 001"] = ir_signal.waveform([500, -500] * 4, carrier_hz=1_000)
    with pytest.raises(ValueError, match="'Dev 1': its command 'Cmd 001' cannot be sent: "
                                         "its carrier, 1,000 Hz, is below the 1,526 Hz"):
        generate.platform(BUILT, [tv])
    assert infrared.LOWEST_CARRIER == 1526


def test_the_backend_lists_every_count_with_its_maximum():
    """backends.limits(profile, project): one afterglow.limits.Limit per place."""
    from afterglow import backends, remotes
    tv = device(0, 3, power=True)
    project = {"devices": [tv], "activities": [activity(0, tv)],
               "settings": {"remote": "harmony-688"}}
    rows = backends.limits(remotes.get("harmony-688"), project)
    assert rows and all(isinstance(row, limits.Limit) for row in rows)
    limits.check(rows)
    found = {(row.key, row.where): row for row in rows}
    assert found[("activities", "the project")][2:4] == (1, 251)
    assert found[("commands_per_device", 'device "Dev 1"')].used == 3
    assert found[("memory_for_power_and_inputs", "the project")].used == 7
    assert found[("favorites_per_activity", 'activity "Act 1"')].maximum == 254


def test_two_counts_over_are_listed_together():
    message = refused([device(0, 256, 2), device(1, 257, 3)])
    assert message == (
        "This project is more than the remote can hold:\n"
        '  - Device "Dev 2" has 257 commands with IR; this remote holds at most 255. '
        "Remove commands, or split the device in two.\n"
        '  - Device "Dev 1" has 256 commands with IR; this remote holds at most 255. '
        "Remove commands, or split the device in two.")


def test_the_space_bar_measures_a_688_build_against_its_flash_area():
    """The family's profile has the space bar's limits: the true one is the flash area up
    to the state journal, the safe one the largest build seen running on a 688."""
    from afterglow import remotes, space
    from afterglow.backends.harmony_688 import backend
    profile = remotes.get("harmony-688")
    payload = builds([device(0, 3)])
    report = space.judge(profile, payload)
    (reading,) = report.readings
    assert (reading.kind, reading.used, reading.safe, reading.true) == (
        "image", len(payload), 1_746_215, 1_835_008)
    assert report.zone == space.UNDER
    # past the true limit every write's check refuses it with the space bar's words
    with pytest.raises(space.TooBig):
        backend.validate_payload(payload + bytes(1_835_009 - len(payload)), profile)


def test_a_missing_device_or_command_is_said_in_the_house_words():
    from afterglow.problems import Problem
    tv = device(0, 3)
    with pytest.raises(Problem, match="A device that is no longer in the project"):
        generate.platform(BUILT, [tv], activities=[dict(activity(0, tv), display="99",
                                                        power_on_devices=["99"])])
    with pytest.raises(Problem, match="'Dev 1' has no command 'Gone' any more"):
        generate.platform(BUILT, [tv], activities=[dict(activity(0, tv),
                                                        enter=[["command", tv["id"], "Gone"]])])
