"""macOS: the status bar's four fields are plain text, still clickable, with their
colours; elsewhere they stay auto-raised tool buttons with no sheet of their own.

No Mac here: these check the darwin branch's settings and that a field still clicks
and keeps its colour under the bar's sheet, not how QMacStyle draws it.
"""
import sys

import pytest


@pytest.fixture
def bar(qapp_or_skip, monkeypatch, request):
    monkeypatch.setattr(sys, "platform", request.param)
    from afterglow.gui.status_bar import ProjectStatusBar
    bar = ProjectStatusBar()
    bar.resize(900, 30)
    yield bar
    bar.close()


@pytest.mark.parametrize("bar", ["darwin"], indirect=True)
def test_mac_fields_are_plain_clickable_text(bar):
    from afterglow.gui.status_bar import MAC_PLAIN_FIELDS, UNSAVED_COLOUR
    from afterglow.qt.QtCore import Qt
    from afterglow.qt.QtGui import QColor
    assert bar.styleSheet() == MAC_PLAIN_FIELDS
    for field in (bar.contents, bar.file, bar.remote, bar.saved):
        assert field.cursor().shape() == Qt.CursorShape.PointingHandCursor
    clicked = []
    bar.saved_clicked.connect(lambda: clicked.append("saved"))
    bar.remote_clicked.connect(lambda: clicked.append("remote"))
    bar.saved.click()
    bar.remote.click()
    assert clicked == ["saved", "remote"]

    # "Unsaved changes" keeps its colour under the bar's sheet
    bar.show_project({"devices": [], "activities": []}, None, None, dirty=True)
    bar.saved.adjustSize()
    image = bar.saved.grab().toImage()
    want = QColor(UNSAVED_COLOUR)
    near = [QColor(image.pixel(x, y)) for x in range(image.width())
            for y in range(image.height())]
    assert any(abs(c.red() - want.red()) < 40 and abs(c.green() - want.green()) < 40
               and abs(c.blue() - want.blue()) < 40 and c.saturation() > 120
               for c in near)


@pytest.mark.parametrize("bar", ["linux"], indirect=True)
def test_other_systems_keep_raised_tool_buttons(bar):
    from afterglow.qt.QtCore import Qt
    assert bar.styleSheet() == ""
    for field in (bar.contents, bar.file, bar.remote, bar.saved):
        assert field.autoRaise()
        assert field.cursor().shape() == Qt.CursorShape.ArrowCursor
