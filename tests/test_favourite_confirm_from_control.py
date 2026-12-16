"""Every builder sends a favourite's confirm key ("Press after the digits") to the
activity's control device, which dials the digits. The editor offered every device's
commands, so a name only another device has was accepted and failed at flash time."""
from __future__ import annotations


def _devices():
    return [{"id": "tv", "label": "TV", "commands": [["Power"], ["Select"], ["Info"]]},
            {"id": "box", "label": "Box", "commands": [["Power"], ["OK"], ["Guide"]]}]


def _offered(page):
    combo = page.confirm
    return [combo.itemData(i) for i in range(combo.count())]


def test_the_confirm_key_is_offered_from_the_control_device(qapp_or_skip):
    from afterglow.gui.favourites_sheet import FavouritesPage
    page = FavouritesPage(_devices(), {"control": "box"})
    assert set(_offered(page)) == {None, "Power", "OK", "Guide"}
    page.set_main_device("tv")
    assert set(_offered(page)) == {None, "Power", "Select", "Info"}


def test_a_chosen_key_the_control_device_lacks_stays_chosen_and_marked(qapp_or_skip):
    from afterglow.gui.favourites_sheet import FavouritesPage
    page = FavouritesPage(_devices(), {"control": "box", "channel_confirm": "Select"})
    assert page.get_confirm() == "Select"
    assert "not on the control device" in page.confirm.currentText()


def test_the_editor_tells_its_favourites_page_the_control_device():
    import inspect

    from afterglow.gui import activity_wizard
    source = inspect.getsource(activity_wizard.ActivityEditor._share_participation)
    assert "self.p3, self.p3b" in source
