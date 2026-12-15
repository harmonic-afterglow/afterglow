"""macOS: no heading repeating the selected tab's name under the tab bar; the rows
that also hold buttons keep them. Elsewhere every page keeps its heading.
"""
import sys

import pytest


def _window(monkeypatch, platform):
    from afterglow.gui import usb_driver
    monkeypatch.setattr(usb_driver, "offer_before_operation", lambda *_a, **_k: None)
    monkeypatch.setattr(sys, "platform", platform)
    from afterglow.gui.app import MainWindow
    return MainWindow()


def _pages(win):
    tabs = win.tabs
    return [(tabs.tabText(i), tabs.widget(i)) for i in range(tabs.count())]


def _labels(page):
    from afterglow.qt.QtWidgets import QLabel
    return [label.text() for label in page.findChildren(QLabel)]


def _buttons(page):
    from afterglow.qt.QtWidgets import QPushButton
    return [button.text() for button in page.findChildren(QPushButton)]


def _first_item(page):
    item = page.layout().itemAt(0)
    return item.widget() or item.layout()


@pytest.fixture
def window(qapp_or_skip, monkeypatch, request):
    win = _window(monkeypatch, request.param)
    yield win
    win.close()


@pytest.mark.parametrize("window", ["darwin"], indirect=True)
def test_mac_pages_do_not_repeat_the_tab(window):
    from afterglow.qt.QtWidgets import QFrame
    pages = dict(_pages(window))
    assert set(pages) == {"Devices", "Activities", "Remote Settings", "Flash"}
    for name, page in pages.items():
        assert name not in _labels(page), name
    assert {"Power-off order...", "Add Device"} <= set(_buttons(pages["Devices"]))
    assert "Add Activity" in _buttons(pages["Activities"])
    # nothing left above a page's first line: it does not start with one
    for name in ("Remote Settings", "Flash"):
        first = _first_item(pages[name])
        assert not (isinstance(first, QFrame)
                    and first.frameShape() == QFrame.Shape.HLine), name


@pytest.mark.parametrize("window", ["linux"], indirect=True)
def test_other_systems_keep_the_headings(window):
    for name, page in _pages(window):
        assert name in _labels(page), name
