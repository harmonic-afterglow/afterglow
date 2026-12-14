"""Every count a Harmony 688 configuration holds is a clear error at build time, naming
what is over, where, the limit and what to do (generate.counts / check_counts); at the
limit a project builds. The maxima are the format's, and on a 688: 251 activities, a
255-row device page, 120 devices and a 200-step macro run (2026-12-14).
"""
from __future__ import annotations

import pytest

from afterglow import ir_signal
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
    with pytest.raises(ValueError) as caught:
        generate.platform(BUILT, devices, activities=activities, **kwargs)
    message = str(caught.value)
    assert message.startswith("This project does not fit a Harmony 688")
    return message


def builds(devices, activities=(), **kwargs) -> bytes:
    payload = generate.platform(BUILT, devices, activities=activities, **kwargs)
    bmbm.read(payload)
    return payload


def test_commands_on_one_device():
    builds([device(0, 255, 1)])
    message = refused([device(0, 256, 2)])
    assert "'Dev 1': the number of commands with IR is 256; a Harmony 688 holds 255" \
        in message and "split the device in two" in message


def test_rows_on_a_device_page():
    d = device(0, 10)
    d["screen_buttons"] = [[f"Cmd {k % 10:03d}", f"Row {k}"] for k in range(254)]
    builds([d])
    d["screen_buttons"].append(["Cmd 000", "Row 254"])
    message = refused([d])
    assert "'Dev 1': the number of commands on its page is 255; a Harmony 688 holds 254" \
        in message and "Put more of them on keys" in message


def test_devices():
    builds([device(n, 2) for n in range(255)])
    message = refused([device(n, 2) for n in range(256)])
    assert "the number of devices is 256; a Harmony 688 holds 255. Remove devices." in message


def test_activities():
    tv = device(0, 4)
    builds([tv], [activity(n, tv) for n in range(251)])
    message = refused([tv], [activity(n, tv) for n in range(252)])
    assert "the number of activities is 252; a Harmony 688 holds 251. Remove activities." \
        in message


def test_memory_for_power_and_inputs():
    builds([device(n, 4, power=True, inputs=1) for n in range(29)])
    message = refused([device(n, 4, power=True, inputs=1) for n in range(30)])
    assert "the memory for devices' power and inputs (bytes) is 66; a Harmony 688 holds 64" \
        in message and "Mark some devices as always on" in message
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
    assert "activity 'Act 1': the number of screen buttons is 255; a Harmony 688 holds " \
        "254" in message
    message = refused([tv], [act(1, 255)])
    assert "activity 'Act 1': the number of favorites is 255; a Harmony 688 holds 254" \
        in message


def test_the_wait_between_keys():
    builds([device(0, 4, press_interkey=25_500)])
    message = refused([device(0, 4, press_interkey=25_600)])
    assert "'Dev 1': the wait between keys (ms) is 25,600; a Harmony 688 holds 25,500" \
        in message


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
    from afterglow import remotes
    from afterglow.backends.harmony_688 import backend
    tv = device(0, 3, power=True)
    project = {"devices": [tv], "activities": [activity(0, tv)],
               "settings": {"remote": "harmony-688"}}
    found = {(f["key"], f["where"]): f for f in backend.project_limits(project,
                                                                 remotes.get("harmony-688"))}
    assert found[("activities", "")]["used"] == 1
    assert found[("activities", "")]["maximum"] == 251
    assert found[("commands", "'Dev 1'")]["used"] == 3
    assert found[("memory", "")]["used"] == 7
