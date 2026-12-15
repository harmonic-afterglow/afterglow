"""Small icon buttons: on macOS native push buttons (a tool button outside a toolbar is
an old square bevelled box there, seen on the test Mac), elsewhere tool buttons as
before. Either way: the icon, the tooltip, the accessible name, the hit area, a menu
that opens."""
import sys

import pytest


def _button(monkeypatch, platform, **kwargs):
    monkeypatch.setattr(sys, "platform", platform)
    from afterglow.gui.symbols import icon as symbol
    from afterglow.gui.ui_helpers import icon_button
    return icon_button(symbol("edit"), "Edit", "Edit", **kwargs)


def test_mac_gets_a_native_push_button_its_own_height(qapp_or_skip, monkeypatch):
    from afterglow.qt.QtWidgets import QPushButton
    button = _button(monkeypatch, "darwin", size=(26, 26))
    assert isinstance(button, QPushButton) and not button.isFlat()
    assert button.text() == "" and not button.icon().isNull()
    assert (button.toolTip(), button.accessibleName()) == ("Edit", "Edit")
    height = button.sizeHint().height()
    assert button.height() == height and button.width() >= height


def test_mac_menu_opens_under_the_button_on_a_click(qapp_or_skip, monkeypatch):
    from afterglow.qt.QtWidgets import QMenu
    menu = QMenu()
    menu.addAction("Delete")
    shown = []
    monkeypatch.setattr(menu, "popup", lambda point, *a: shown.append(point))
    button = _button(monkeypatch, "darwin", menu=menu)
    assert button.menu() is None                    # no pull-down arrow
    button.click()
    assert len(shown) == 1


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_elsewhere_a_tool_button_as_before(qapp_or_skip, monkeypatch, platform):
    from afterglow.qt.QtWidgets import QMenu, QToolButton
    menu = QMenu()
    button = _button(monkeypatch, platform, menu=menu, size=(26, 26))
    assert isinstance(button, QToolButton) and button.menu() is menu
    assert (button.width(), button.height()) == (26, 26)


def test_elsewhere_a_push_button_where_one_was(qapp_or_skip, monkeypatch):
    from afterglow.qt.QtWidgets import QPushButton
    button = _button(monkeypatch, "linux", size=(30, 0), push=True)
    assert isinstance(button, QPushButton) and button.width() == 30


def test_mac_small_is_the_small_native_size(qapp_or_skip, monkeypatch):
    from afterglow.qt.QtCore import Qt
    button = _button(monkeypatch, "darwin", size=(26, 20), small=True)
    assert button.testAttribute(Qt.WidgetAttribute.WA_MacSmallSize)
    assert button.iconSize().width() == 14


def test_mac_menu_opens_above_where_the_screen_has_no_room_below(qapp_or_skip, monkeypatch):
    from types import SimpleNamespace

    from afterglow.gui import ui_helpers
    from afterglow.qt.QtCore import QPoint, QRect
    from afterglow.qt.QtWidgets import QMenu
    menu = QMenu()
    menu.addAction("Duplicate")
    menu.addAction("Delete")
    button = _button(monkeypatch, "darwin", menu=menu)
    button.resize(32, 32)
    area = QRect(0, 0, 1000, 500)
    monkeypatch.setattr(button, "screen",
                        lambda: SimpleNamespace(availableGeometry=lambda: area))
    height = menu.sizeHint().height()
    for top, opens in ((100, 132), (480, 480 - height)):
        monkeypatch.setattr(button, "mapToGlobal", lambda p, t=top: QPoint(p.x(), t + p.y()))
        assert ui_helpers._menu_point(button, menu).y() == opens
