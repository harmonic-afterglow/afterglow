"""Help > Connecting a Remote (and the first-start box): numbered plain lines, and a box
that can be closed from its title bar."""
from __future__ import annotations


def test_the_steps_are_numbered_plain_lines_and_the_box_can_be_closed(qapp_or_skip,
                                                                     monkeypatch):
    from afterglow.gui import app
    from afterglow.qt.QtCore import Qt
    from afterglow.qt.QtWidgets import QMessageBox
    seen = {}

    def exec_(box):
        seen.update(text=box.text(), format=box.textFormat(), escape=box.escapeButton())
        return 0
    monkeypatch.setattr(QMessageBox, "exec", exec_)
    app.connection_help(None)
    assert seen["format"] == Qt.TextFormat.PlainText
    assert seen["text"].startswith("1. ") and "\n\n2. " in seen["text"]
    assert "<" not in seen["text"] and seen["text"].isascii()
    assert seen["escape"] is not None


def _shown(monkeypatch, platform, usb_link):
    from afterglow import concord
    from afterglow.gui import app
    from afterglow.qt.QtWidgets import QMessageBox
    monkeypatch.setattr(concord.sys, "platform", platform)
    monkeypatch.setattr(app.sys, "platform", platform)
    monkeypatch.setattr(concord, "has_usb_link", lambda: usb_link)
    seen = {}

    def exec_(box):
        seen.update(text=box.text(),
                    buttons=[b.text().strip("&") for b in box.buttons()])
        return 0
    monkeypatch.setattr(QMessageBox, "exec", exec_)
    app.connection_help(None)
    return seen


def test_a_mac_without_afterglow_s_libconcord_is_not_sent_to_logitech_s_driver(
        qapp_or_skip, monkeypatch):
    seen = _shown(monkeypatch, "darwin", False)
    assert "Get the driver software" not in seen["buttons"]
    assert "Install Logitech" not in seen["text"]
    assert "libconcord" in seen["text"] and "macOS download" in seen["text"]
    assert seen["text"].isascii()


def test_windows_without_direct_access_still_gets_logitech_s_driver_step(
        qapp_or_skip, monkeypatch):
    seen = _shown(monkeypatch, "win32", False)
    assert "Get the driver software" in seen["buttons"]
    assert "Install Logitech Harmony Remote Software 7.8" in seen["text"]


def test_a_mac_with_afterglow_s_libconcord_has_no_first_step_about_it(
        qapp_or_skip, monkeypatch):
    seen = _shown(monkeypatch, "darwin", True)
    assert "libconcord" not in seen["text"] and "Logitech" not in seen["text"]
    assert "Get the driver software" not in seen["buttons"]
