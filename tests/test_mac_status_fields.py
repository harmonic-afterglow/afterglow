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


@pytest.mark.parametrize("bar", ["darwin"], indirect=True)
def test_mac_strip_follows_the_system_turning_dark_and_back(bar, monkeypatch):
    """A widget with a style sheet keeps the palette it had when the sheet was set: on
    the test Mac the strip stayed dark after the system turned light. It follows each
    change now, and applying the sheet again does not set off another round."""
    from afterglow.qt.QtGui import QColor, QPalette
    from afterglow.qt.QtWidgets import QApplication
    app = QApplication.instance()
    before = app.palette()
    calls = []
    real = bar._restyle
    monkeypatch.setattr(bar, "_restyle", lambda: (calls.append(1), real()))
    bar.show()
    try:
        for colour in ("#202020", "#f0f0f0"):
            palette = QPalette(before)
            palette.setColor(QPalette.ColorRole.Window, QColor(colour))
            app.setPalette(palette)
            for _ in range(5):
                app.processEvents()
            assert bar.palette().color(QPalette.ColorRole.Window).name() == colour
        assert 1 <= len(calls) <= 6
    finally:
        app.setPalette(before)


@pytest.mark.parametrize("bar", ["darwin"], indirect=True)
def test_mac_strip_restyles_on_the_applications_palette_signal(bar):
    """What a real Mac sends when the system turns dark or light: the application's
    paletteChanged, and no palette event to the strip itself (seen on the test Mac)."""
    from afterglow.qt.QtWidgets import QApplication
    app = QApplication.instance()
    calls = []
    real = bar._restyle
    bar._restyle = lambda: (calls.append(1), real())
    app.paletteChanged.emit(app.palette())
    for _ in range(3):
        app.processEvents()
    assert calls == [1]
