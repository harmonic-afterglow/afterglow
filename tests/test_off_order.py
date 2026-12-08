"""The order the Off button switches devices off, chosen on the Activities tab.

A tester's TV switched their soundbar off over HDMI-CEC as it went off itself, and Off
then toggled the soundbar back on. Off went in the order of the Devices list, with no
other way to say it. `power_off_order` orders Off on every remote; which devices Off
switches off stays as it was.
"""
from __future__ import annotations

import copy
import importlib
import io
import re
import zipfile

import pytest

from afterglow import ezhex, project_devices
from test_harmony_one_activities import PROJECT


def _ordered(order=("amp", "tv")):
    project = copy.deepcopy(PROJECT)
    project["power_off_order"] = list(order)
    return project


def test_off_follows_the_order_chosen_and_the_rest_keep_theirs():
    project = {"power_off_order": ["c", "gone", "a"]}
    assert project_devices.in_off_order(project, ["a", "b", "c", "d"]) == ["c", "a", "b", "d"]
    assert project_devices.in_off_order({}, ["a", "b"]) == ["a", "b"]


@pytest.mark.parametrize("backend, remote", [
    ("harmony_one", "harmony-one"), ("harmony_650", "harmony-650"),
    ("harmony_800", "harmony-800"), ("harmony_555", "harmony-555")])
def test_each_remote_s_off_goes_in_the_order_chosen(backend, remote):
    from afterglow import remotes
    activities = importlib.import_module(f"afterglow.backends.{backend}.activities")
    devices = importlib.import_module(f"afterglow.backends.{backend}.devices")
    keys = importlib.import_module(f"afterglow.backends.{backend}.keys")
    # the 5xx's builder routes keys by the remote's own keypad
    extra = ([keys.Keypad.of(remotes.get(remote))] if hasattr(keys, "Keypad") else [])
    for order, first in ((None, "tv"), (("amp", "tv"), "amp")):
        project = _ordered(order) if order else copy.deepcopy(PROJECT)
        project["settings"] = {"remote": remote}
        specs = devices.lowered_devices(project, *extra)
        off = activities.plan(project, specs, *extra)["all_off"]["off"]
        ids = [project["devices"][index]["id"] for index in off]
        assert ids[0] == first, (backend, order)
        assert sorted(ids) == ["amp", "tv"]                 # the same devices either way


def test_the_900_s_off_goes_in_the_order_chosen(build):
    def off_ids(project):
        raw = build(project).read_bytes()
        _h, start, size, _c = ezhex._split(raw)
        xml = zipfile.ZipFile(io.BytesIO(raw[start:start + size])).read(
            "userconfig/UserConfiguration.xml").decode()
        off = re.search(r"<Type>PowerOff</Type>.*?<EnterActions>(.*?)</EnterActions>",
                        xml, re.S).group(1)
        return re.findall(r'name="DeviceId">([^<]+)<', off)
    plain = off_ids(copy.deepcopy(PROJECT))
    chosen = off_ids(_ordered(("amp", "tv")))
    assert sorted(plain) == sorted(chosen) and len(plain) == 2
    assert chosen == list(reversed(plain))


def test_removing_a_device_takes_it_out_of_the_order():
    project = _ordered(("amp", "tv"))
    project_devices.remove_device(project, "amp")
    assert project["power_off_order"] == ["tv"]


def test_the_off_button_dialog_keeps_an_order_or_none(qapp_or_skip):
    from afterglow.gui.off_order import OffOrderDialog
    project = copy.deepcopy(PROJECT)
    project["devices"].append({"id": "lamp", "label": "Lamp", "power_cmd": "Power",
                               "always_on": True})
    dialog = OffOrderDialog(project)
    assert dialog.order() == ["tv", "amp"]                  # Always on is not listed
    dialog.list.setCurrentRow(1)
    dialog._move(-1)
    assert dialog.apply() and project["power_off_order"] == ["amp", "tv"]
    again = OffOrderDialog(project)
    assert again.order() == ["amp", "tv"]
    again._reset()
    assert again.apply() and "power_off_order" not in project
