"""The activity editor's Activity | Sound | Picture switch (gui.layout_switch): both
button pages edit one activity's layouts, and only what differs is kept."""
import dataclasses

from afterglow import remotes

from test_activity_layouts import DEVICES, _activity


def _with_layouts():
    """A remote whose activities have Sound and Picture layouts: the 900, told so."""
    base = remotes.get("harmony-900")
    return dataclasses.replace(base, interface=dict(base.interface, activity_layouts=True))


def _editor(activity, remote=None):
    from afterglow.gui.activity_wizard import ActivityEditor
    return ActivityEditor(DEVICES, existing=activity, remote=remote or _with_layouts())


def test_an_untouched_activity_keeps_no_layouts_and_its_own_keys_and_buttons(
        qapp_or_skip):
    own = {"VolumeUp": [["command", "tv", "VolumeUp"]]}
    editor = _editor(_activity(hard_macros=own, soft_buttons=[["Rec", "box", "Record"]]))
    for page in (editor.p4, editor.p3b):
        page.switch.show_kind("sound")
        page.switch.show_kind("picture")
    spec = editor._collect()
    assert "layouts" not in spec
    assert spec["hard_macros"] == own
    assert spec["soft_buttons"] == [{"label": "Rec", "device": "box", "command": "Record"}]


def test_a_layouts_keys_are_changed_on_the_physical_buttons_page(qapp_or_skip):
    editor = _editor(_activity())
    page = editor.p4
    page.switch.show_kind("sound")
    # the keys the layout binds first, the ones it leaves to the activity after
    assert set(page.slots[:3]) == {"VolumeUp", "VolumeDown", "VolumeMute"}
    shown = {page._slot(r): page.table.item(r, 1).text() for r in range(len(page.slots))}
    assert shown["VolumeUp"].endswith("VolumeUp") and "AMP" in shown["VolumeUp"].upper()
    assert shown["Red"] == "The activity's"
    # a key left to the activity, and another given to the layout
    page.table.selectRow(page.slots.index("VolumeMute"))
    page._clear_btn_clicked()
    page.macros["Red"] = [["command", "amp", "InputTV"]]
    page._changed()
    spec = editor._collect()
    assert spec["layouts"] == {"sound": {"hard_macros": {
        "VolumeMute": [], "Red": [["command", "amp", "InputTV"]]}}}
    assert spec["hard_macros"] == {}


def test_a_layouts_screen_buttons_and_its_device_are_shared_by_both_pages(qapp_or_skip):
    editor = _editor(_activity())
    screen, keys = editor.p3b, editor.p4
    screen.switch.show_kind("picture")
    assert [e["label"] for e in screen._entries()] == ["PictureMode", "Aspect"]
    screen.table.selectRow(0)
    screen._remove()
    assert editor.layouts.stored == {"picture": {"soft_buttons": [
        {"label": "Aspect", "device": "tv", "command": "Aspect"}]}}
    # no Picture layout: chosen on one page, it is gone from the other
    keys.switch.show_kind("picture")
    keys.switch.device.setCurrentIndex(0)
    keys.switch._device_chosen(0)
    assert not keys.table.isEnabled() and not screen.table.isEnabled()
    assert editor._collect()["layouts"] == {"picture": {"device": None}}


def test_a_layout_nobody_changed_follows_the_activitys_volume_device(qapp_or_skip):
    editor = _editor(_activity())
    roles = editor.p1
    roles.vol_combo.setCurrentIndex(roles.vol_combo.findData("tv"))
    editor._share_participation()
    assert editor.layouts.layout("sound")["device"] == "tv"
    spec = editor._collect()
    assert spec["volume"] == "tv" and "layouts" not in spec


def test_only_a_remote_with_the_layouts_offers_the_switch(qapp_or_skip):
    editor = _editor(_activity(), remote=remotes.get("harmony-900"))
    assert editor.layouts is None and not hasattr(editor.p4, "switch")
    assert _with_layouts().activity_layouts
