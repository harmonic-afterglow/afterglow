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
