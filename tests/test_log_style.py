"""The ask to replug the remote stands out in the Flash log: bold, in a colour that reads
on light and dark backgrounds, as plain text; the lines around it stay plain."""
from __future__ import annotations

import pytest


@pytest.fixture
def box(qapp_or_skip):
    from afterglow.qt.QtWidgets import QTextEdit
    return QTextEdit()


def _palette(base_hex, text_hex):
    from afterglow.qt.QtGui import QColor, QPalette
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Base, QColor(base_hex))
    palette.setColor(QPalette.ColorRole.Text, QColor(text_hex))
    return palette


def _formats(box):
    block = box.document().begin()
    out = []
    while block.isValid():
        fragment = block.begin().fragment() if not block.begin().atEnd() else None
        fmt = fragment.charFormat() if fragment is not None else None
        out.append((block.text(), fmt))
        block = block.next()
    return out


def test_the_replug_ask_is_bold_and_coloured_and_the_next_line_plain(box):
    from afterglow import concord
    from afterglow.gui import log_style
    from afterglow.qt.QtCore import Qt
    from afterglow.qt.QtGui import QFont
    for line in ("Connecting to the remote...", concord.REPLUG_ASK,
                 concord.REPLUG_REMIND_UNPLUG.format(left="2 minutes"), "Connected."):
        log_style.append(box, line)
    (first, f1), (ask, f2), (remind, f3), (last, f4) = _formats(box)
    assert ask == concord.REPLUG_ASK and remind.startswith("Still waiting:")
    for fmt in (f2, f3):
        assert fmt.fontWeight() == QFont.Weight.Bold
        assert fmt.foreground().color() == log_style.colour("ask", box.palette())
    for fmt in (f1, f4):
        assert fmt.fontWeight() != QFont.Weight.Bold
        assert fmt.foreground().style() == Qt.BrushStyle.NoBrush     # no .name on Qt 5


def test_a_line_that_looks_like_markup_is_shown_as_it_is(box, monkeypatch):
    from afterglow import concord
    from afterglow.gui import log_style
    monkeypatch.setattr(concord, "REPLUG_BACK", "Plug <b>it</b> back & wait")
    log_style.append(box, concord.REPLUG_BACK)
    assert box.toPlainText() == "Plug <b>it</b> back & wait"


@pytest.mark.parametrize("base, text", [("#ffffff", "#000000"), ("#f0f0f0", "#000000"),
                                        ("#1e1e1e", "#ffffff"), ("#2b2b2b", "#e0e0e0")])
@pytest.mark.parametrize("kind", ["ask", "error", "warning", "done"])
def test_every_colour_reads_on_light_and_dark(qapp_or_skip, base, text, kind):
    from afterglow.gui import log_style
    from afterglow.qt.QtGui import QColor
    palette = _palette(base, text)
    assert log_style.contrast(log_style.colour(kind, palette), QColor(base)) >= 4.5


def test_the_flash_log_uses_it_for_the_remote_s_lines():
    import inspect

    from afterglow.gui import tabs
    source = inspect.getsource(tabs.UpdateTab)
    assert "self._worker.log.connect(self.log_box.append)" not in source


@pytest.mark.parametrize("base", ["#ffffff", "#2d2d2d"])
def test_a_status_label_s_colour_comes_from_its_palette(qapp_or_skip, base):
    from afterglow.gui import log_style
    from afterglow.qt.QtGui import QColor, QPalette
    from afterglow.qt.QtWidgets import QLabel
    label = QLabel()
    palette = label.palette()
    palette.setColor(QPalette.ColorRole.Base, QColor(base))
    label.setPalette(palette)
    for kind in ("error", "done"):
        sheet = log_style.text_colour(kind, label)
        assert sheet == f"color: {log_style.colour(kind, palette).name()};"
        assert log_style.contrast(QColor(sheet[7:-1]), QColor(base)) >= 4.5


def test_the_plug_in_ask_and_its_reminder_stand_out():
    from afterglow import concord
    from afterglow.gui import log_style
    assert log_style.kind_of(concord.PLUG_IN_ASK) == log_style.ASK
    assert log_style.kind_of(concord.PLUG_IN_REMIND.format(left="2:30")) == log_style.ASK
    assert log_style.kind_of("Connecting to the remote...") is None
