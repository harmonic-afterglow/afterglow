"""An activity's power plan can be set, and editing one never changes it unasked."""
from __future__ import annotations

DEVICES = [{"id": str(i), "label": name} for i, name in
           enumerate(["TV", "Receiver", "Player", "Subwoofer", "Lamp"], start=1)]


def test_a_new_activity_follows_its_roles(qapp_or_skip):
    from afterglow.gui.activity_power import ActivityPowerPage, apply_plan
    page = ActivityPowerPage(DEVICES, {})
    page.set_participating(["1", "2", "3"])
    assert page.get_plan() is None
    spec = {"power_on_devices": ["x"], "power_off_devices": ["y"]}
    apply_plan(spec, page.get_plan())
    assert "power_on_devices" not in spec and "power_off_devices" not in spec


def test_the_page_promises_only_the_start_order_the_remote_keeps(qapp_or_skip):
    """The 1000 starts the first device first and the others in Off's order, though the
    page said "from the top down" for every remote."""
    from afterglow import remotes
    from afterglow.gui.activity_wizard import ActivityWizard
    said = {}
    for profile in remotes.load_all():
        if "power" not in profile.interface["activity_pages"]:
            continue
        page = ActivityWizard(DEVICES, existing={"id": "1", "label": "TV"},
                              remote=profile.id).power_page
        first_only = profile.start_order == "first"
        assert ("from the top down" in page.note.text()) is not first_only, profile.id
        assert ("power-off order" in page.note.text()) is first_only, profile.id
        assert ("in the order they start" in page.subTitle()) is not first_only, profile.id
        said[profile.id] = first_only
    assert said["harmony-1000"] and not all(said.values())


def test_an_unknown_start_order_is_refused():
    import pytest

    from afterglow import remotes
    interface = dict(next(iter(remotes.load_all())).interface, start_order="last")
    with pytest.raises(ValueError, match="start_order"):
        remotes._check_interface("x", interface, {})


def test_an_imported_plan_comes_back_exactly_as_it_was(qapp_or_skip):
    """Order included: Logitech's lists are kept in the order the configuration had."""
    from afterglow.gui.activity_power import ActivityPowerPage
    existing = {"power_on_devices": ["3", "1"], "power_off_devices": ["5", "2", "4"]}
    page = ActivityPowerPage(DEVICES, existing)
    assert page.get_plan() == (["3", "1"], ["5", "2", "4"])


def test_a_plan_naming_only_what_goes_off_switches_the_rest_on(qapp_or_skip):
    from afterglow.gui.activity_power import ActivityPowerPage
    page = ActivityPowerPage(DEVICES, {"power_off_devices": ["4", "5"]})
    assert page.get_plan() == (["1", "2", "3"], ["4", "5"])


def test_taking_control_lets_a_device_be_switched_and_reordered(qapp_or_skip):
    from afterglow.gui.activity_power import ActivityPowerPage
    page = ActivityPowerPage(DEVICES, {})
    page.set_participating(["1", "2"])
    page.follow.setChecked(False)
    # the subwoofer joins, then starts first
    page.table.cellWidget(3, 1).setCurrentIndex(0)
    assert page.get_plan()[0] == ["1", "2", "4"]
    assert page._orderable(2) and not page._orderable(3)    # off has no order
    page._dragged(2, 0)                                    # dragged to the top
    assert page.get_plan() == (["4", "1", "2"], ["3", "5"])
    page._dragged(0, 3)                                    # not below what goes off
    assert page.get_plan() == (["4", "1", "2"], ["3", "5"])


def test_an_explicit_plan_that_switches_nothing_on_is_honoured(build):
    """`or` treated an empty list as no plan and powered the roles anyway."""
    import io
    import re
    import zipfile
    from afterglow import ezhex, ir_signal

    def device(device_id):
        return {"schema": "afterglow-project-device/1", "id": device_id,
                "label": f"D{device_id}", "type": "Television", "mfr": "T", "model": "M",
                "commands": [["PowerToggle", "PowerToggle", "", "", None]],
                "signals": {"PowerToggle": ir_signal.protocol_signal(
                    "nec1", {"address": 1, "command": int(device_id)})}}
    project = {"devices": [device("1"), device("2")], "activities": [{
        "id": "1001", "label": "Dark", "type": "VirtualGeneric", "display": "1",
        "control": "1", "power_on_devices": [], "power_off_devices": ["1", "2"]}]}
    raw = build(project).read_bytes()
    _h, start, size, _c = ezhex._split(raw)
    xml = zipfile.ZipFile(io.BytesIO(raw[start:start + size])).read(
        "userconfig/UserConfiguration.xml").decode()
    power = re.search(r"<Label>Dark</Label>.*?<Power>(.*?)</Power>", xml, re.S).group(1)
    assert "<On>" not in power and power.count("<Off>") == 2


def test_a_device_can_be_left_as_it_is(qapp_or_skip):
    """Asked for by a tester: an activity that neither switches a device on nor off."""
    from afterglow.gui.activity_power import LEAVE, ActivityPowerPage, apply_plan
    page = ActivityPowerPage(DEVICES, {})
    page.set_participating(["1", "2"])
    page.follow.setChecked(False)
    leave = page.table.cellWidget(4, 1)
    leave.setCurrentIndex(leave.findData(LEAVE))
    spec = {}
    apply_plan(spec, page.get_plan(), page.leave())
    assert spec["power_leave_devices"] == [DEVICES[4]["id"]]
    assert DEVICES[4]["id"] not in spec["power_on_devices"] + spec["power_off_devices"]
    again = ActivityPowerPage(DEVICES, spec)              # and it opens that way
    assert again.leave() == [DEVICES[4]["id"]]
    apply_plan(spec, None)                                # following the roles again
    assert "power_leave_devices" not in spec


def test_a_device_left_as_it_is_is_in_neither_list_of_a_built_activity(build):
    import io
    import re
    import zipfile
    from afterglow import ezhex, ir_signal

    def device(device_id):
        return {"schema": "afterglow-project-device/1", "id": device_id,
                "label": f"D{device_id}", "type": "Television", "mfr": "T", "model": "M",
                "commands": [["PowerToggle", "PowerToggle", "", "", None]],
                "signals": {"PowerToggle": ir_signal.protocol_signal(
                    "nec1", {"address": 1, "command": int(device_id)})}}
    activity = {"id": "1001", "label": "Watch", "type": "VirtualGeneric", "display": "1",
                "control": "1", "power_on_devices": ["1"], "power_off_devices": [],
                "power_leave_devices": ["3"]}
    project = {"devices": [device("1"), device("2"), device("3")], "activities": [activity]}
    raw = build(project).read_bytes()
    _h, start, size, _c = ezhex._split(raw)
    xml = zipfile.ZipFile(io.BytesIO(raw[start:start + size])).read(
        "userconfig/UserConfiguration.xml").decode()
    power = re.search(r"<Label>Watch</Label>.*?<Power>(.*?)</Power>", xml, re.S).group(1)
    assert power == "<On>1</On><Off>2</Off>"          # 3 neither on nor off

    import importlib
    for backend, remote in (("harmony_one", "harmony-one"), ("harmony_650", "harmony-650")):
        activities = importlib.import_module(f"afterglow.backends.{backend}.activities")
        devices = importlib.import_module(f"afterglow.backends.{backend}.devices")
        built = dict(project, settings={"remote": remote})
        planned = activities.plan(built, devices.lowered_devices(built))["activities"][0]
        assert (planned["on"], planned["off"]) == ([0], [1]), backend


def _imported_watch():
    return {"id": "10000001", "label": "Watch TV", "type": "VirtualTelevisionN",
            "display": "1", "volume": "2", "control": "1",
            "power_on_devices": ["1", "2"], "power_off_devices": ["3", "4", "5"]}


def test_a_device_chosen_for_an_imported_activity_is_switched_on_with_it(qapp_or_skip):
    """An imported (or duplicated) activity has a plan of its own, handed back as it
    came: choosing the Player to watch on left it in the off list, so starting the
    activity switched off the very device it was now watched on."""
    from afterglow.gui.activity_wizard import ActivityEditor
    editor = ActivityEditor(DEVICES, existing=_imported_watch())
    roles = editor.p1
    roles.disp_combo.setCurrentIndex(roles.disp_combo.findData("3"))
    spec = editor._collect()
    assert spec["display"] == "3"
    assert spec["power_on_devices"] == ["1", "2", "3"]
    assert "3" not in spec["power_off_devices"]


def test_an_untouched_imported_activity_keeps_its_plan_exactly(qapp_or_skip):
    from afterglow.gui.activity_wizard import ActivityEditor
    spec = ActivityEditor(DEVICES, existing=_imported_watch())._collect()
    assert (spec["power_on_devices"], spec["power_off_devices"]) == (["1", "2"],
                                                                     ["3", "4", "5"])


def test_a_device_switched_off_again_after_being_chosen_stays_off(qapp_or_skip):
    """Added once: what the Power page is then told stands."""
    from afterglow.gui.activity_power import OFF, ActivityPowerPage
    page = ActivityPowerPage(DEVICES, _imported_watch())
    page.set_baseline(["1", "2"])
    page.set_participating(["1", "2", "3"])
    row = next(r for r in range(page.table.rowCount())
               if page.table.item(r, 0).data(256) == "3")
    choice = page.table.cellWidget(row, 1)
    choice.setCurrentIndex(choice.findData(OFF))
    page.set_participating(["1", "2", "3"])
    assert "3" in page.get_plan()[1]
