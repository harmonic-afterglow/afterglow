"""macOS: the window's tabs stay the centred segmented control (no document mode), and
the box under them goes, as on current Mac apps. Elsewhere nothing changes.

No Mac here: these check which settings the darwin branch makes, not how QMacStyle
draws them.
"""
import sys

import pytest


def _window(monkeypatch, platform):
    from afterglow.gui import usb_driver
    monkeypatch.setattr(usb_driver, "offer_before_operation", lambda *_a, **_k: None)
    monkeypatch.setattr(sys, "platform", platform)
    from afterglow.gui.app import MainWindow
    return MainWindow()


@pytest.fixture
def mac_window(qapp_or_skip, monkeypatch):
    win = _window(monkeypatch, "darwin")
    yield win
    win.close()


@pytest.fixture
def linux_window(qapp_or_skip, monkeypatch):
    win = _window(monkeypatch, "linux")
    yield win
    win.close()


def _drawn(style, element):
    """Whether drawing `element` with `style` touches any pixel."""
    from afterglow.qt.QtCore import QRect
    from afterglow.qt.QtGui import QColor, QImage, QPainter
    from afterglow.qt.QtWidgets import QStyleOptionTabWidgetFrame
    image = QImage(120, 80, QImage.Format.Format_ARGB32)
    image.fill(QColor(0, 0, 0, 0))
    option = QStyleOptionTabWidgetFrame()
    option.rect = QRect(0, 0, 120, 80)
    painter = QPainter(image)
    style.drawPrimitive(element, option, painter, None)
    painter.end()
    return any(image.pixel(x, y) for x in range(120) for y in range(80))


def test_mac_tabs_are_segmented_without_a_box(mac_window):
    from afterglow.gui.ui_helpers import PagesWithoutBox
    from afterglow.qt.QtWidgets import QStyle
    tabs = mac_window.tabs
    assert not tabs.documentMode()
    assert isinstance(tabs.style(), PagesWithoutBox)
    # only the tab widget: its bar and pages keep the application's style
    assert not isinstance(tabs.tabBar().style(), PagesWithoutBox)
    assert not isinstance(tabs.widget(0).style(), PagesWithoutBox)
    frame = QStyle.PrimitiveElement.PE_FrameTabWidget
    assert not _drawn(tabs.style(), frame)
    assert _drawn(tabs.style().baseStyle(), frame)     # the base style would draw it
    assert _drawn(tabs.style(), QStyle.PrimitiveElement.PE_Frame)


def test_other_systems_unchanged(linux_window):
    from afterglow.gui.ui_helpers import PagesWithoutBox
    from afterglow.qt.QtWidgets import QApplication
    tabs = linux_window.tabs
    assert tabs.documentMode()
    assert not isinstance(tabs.style(), PagesWithoutBox)
    assert tabs.style() is QApplication.style()
