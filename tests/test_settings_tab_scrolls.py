"""The window keeps its size when Remote Settings is first shown.

The 900's own settings bring a wrapped note under "Remote's own settings". When the page
is first shown, the application-wide wrapped-label fix (ui_helpers.keep_wrapped_labels_whole)
gives that note its full height, which raised the page's minimum past the room a
900 x 600 window has; the window grew taller on its own. The form scrolls instead, and
the window opens at the editors' 900 x 640, where the page fits whole.
"""
from __future__ import annotations

import pytest


@pytest.fixture
def window(qapp_or_skip, monkeypatch, tmp_path):
    import json

    from afterglow.qt.QtWidgets import QApplication

    from afterglow.gui import usb_driver
    from afterglow.gui.ui_helpers import keep_wrapped_labels_whole, remove_wrapped_label_fix
    monkeypatch.setattr(usb_driver, "offer_before_operation", lambda *_a, **_k: None)
    keep_wrapped_labels_whole(QApplication.instance())
    from afterglow.gui.app import MainWindow
    win = MainWindow()
    path = tmp_path / "remote-900.json"
    path.write_text(json.dumps({"devices": [], "activities": [],
                                "settings": {"remote": "harmony-900"}}))
    win._load_project_file(str(path))
    yield win
    win.close()
    remove_wrapped_label_fix()


def _settle():
    from afterglow.qt.QtWidgets import QApplication
    for _ in range(5):
        QApplication.processEvents()


def test_showing_remote_settings_does_not_grow_the_window(window):
    window.resize(900, 600)
    window.show()
    _settle()
    before = window.size()
    window.tabs.setCurrentWidget(window.settings_tab)
    _settle()
    assert window.size() == before
    assert window.minimumSizeHint().height() <= 600


def test_the_window_opens_where_the_settings_page_fits_whole(window):
    from afterglow.qt.QtCore import QSize
    from afterglow.qt.QtWidgets import QScrollArea
    window.show()
    _settle()
    room = window.screen().availableGeometry().size()
    from conftest import widest
    assert window.size() == QSize(900, 640).boundedTo(room), widest(window)  # never past
    # the screen
    if room.height() < 640:
        import pytest
        pytest.skip("the test screen is under 640 high (Qt 5's offscreen one is 600)")
    window.tabs.setCurrentWidget(window.settings_tab)
    _settle()
    assert window.height() == 640
    area = window.settings_tab.findChild(QScrollArea)
    assert area.verticalScrollBar().maximum() == 0      # nothing to scroll to


def test_the_settings_form_scrolls_where_it_does_not_fit(window):
    from afterglow.qt.QtWidgets import QScrollArea
    window.resize(900, 360)
    window.show()
    window.tabs.setCurrentWidget(window.settings_tab)
    _settle()
    assert window.height() == 360
    area = window.settings_tab.findChild(QScrollArea)
    assert area is not None and area.widgetResizable()
    assert area.verticalScrollBar().maximum() > 0       # the rest is a scroll away
    assert window.settings_tab.form.parentWidget() is area.widget()
