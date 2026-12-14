"""An Activities row is spaced as a Devices row: its outer layout has no spacing (the
Sound and Picture rows hang right under it), and the nested row and name/subtitle layouts
inherited that 0 - Edit and the menu button touched, and the lines sat tighter."""
from __future__ import annotations


def test_an_activity_row_is_spaced_as_a_device_row(qapp_or_skip):
    import projects
    from afterglow.gui import tabs
    project = projects.project_for("harmony-650")
    noop = lambda *a: None                               # noqa: E731
    device = tabs.DeviceCard(project["devices"][0], noop, noop)
    activity = tabs.ActivityCard(project["activities"][0],
                                 {d["id"]: d for d in project["devices"]}, noop, noop)
    device_row = device.layout()
    device_info = next(device_row.itemAt(i).layout() for i in range(device_row.count())
                       if device_row.itemAt(i).layout() is not None)
    activity_row = activity.layout().itemAt(0).layout()
    activity_info = next(activity_row.itemAt(i).layout() for i in range(activity_row.count())
                         if activity_row.itemAt(i).layout() is not None)
    assert activity_row.spacing() == device_row.spacing() > 0
    assert activity_info.spacing() == device_info.spacing() > 0
