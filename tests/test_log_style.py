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
                                        ("#1e1e1e", "#ffffff"), ("#2b2b2b", "#e0e0e0"),
                                        ("#000000", "#ffffff"), ("#ffffe0", "#000000")])
@pytest.mark.parametrize("kind", ["ask", "error", "failed", "warning", "done"])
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


# More kinds than the ask, each said by whoever writes the line (2026-12-17).

def _looks(box):
    """(text, bold, colour or None) for each line of the box."""
    from afterglow.qt.QtCore import Qt
    from afterglow.qt.QtGui import QFont
    out = []
    for text, fmt in _formats(box):
        if fmt is None:
            out.append((text, False, None))
            continue
        brush = fmt.foreground()
        out.append((text, fmt.fontWeight() == QFont.Weight.Bold,
                    None if brush.style() == Qt.BrushStyle.NoBrush else brush.color()))
    return out


def test_each_kind_has_its_look_and_the_rest_are_plain(box):
    from afterglow import concord
    from afterglow.gui import log_style
    lines = [("Connecting to the remote...", None),
             ("Warning: the network link is not running.", log_style.WARNING),
             (concord.PLUG_IN_ASK, None),
             ("Details: libconcord said no", log_style.ERROR),
             ("The configuration was not written.", log_style.FAILED),
             ("SUCCESS: Connected to Harmony 525.", log_style.DONE),
             ("Writing x.ezhex...", None)]
    for line, kind in lines:
        log_style.append(box, line, kind)
    palette = box.palette()
    want = [(None, False), (log_style.WARNING, False), (log_style.ASK, True),
            (log_style.ERROR, False), (log_style.FAILED, True), (log_style.DONE, False),
            (None, False)]
    for (text, bold, colour), (line, _), (kind, want_bold) in zip(
            _looks(box), lines, want):
        assert text == line
        assert bold is want_bold, line
        assert colour == (log_style.colour(kind, palette) if kind else None), line
    # an ask stands out from a warning: the same amber, but bold
    assert log_style.colour("ask", palette) == log_style.colour("warning", palette)


def test_only_the_first_nonempty_line_of_a_failure_is_bold(box):
    from afterglow.gui import log_style
    box.setPalette(_palette("#ffffff", "#000000"))
    log_style.append(box, "\n  \nThe remote was not found.\n\nPlug it in.", log_style.FAILED)
    log_style.append(box, "next")

    def check():
        red = log_style.colour("failed", box.palette())
        assert _looks(box) == [
            ("", False, None), ("  ", False, red), ("The remote was not found.", True, red),
            ("", False, None), ("Plug it in.", False, red), ("next", False, None)]

    check()
    box.setPalette(_palette("#1e1e1e", "#ffffff"))
    log_style.recolour(box)
    check()


def test_copied_text_is_plain_and_a_cleared_box_starts_plain(box):
    from afterglow.gui import log_style
    log_style.append(box, "<b>not markup</b>", log_style.FAILED)
    log_style.append(box, "SUCCESS: done", log_style.DONE)
    box.selectAll()
    copied = box.createMimeDataFromSelection()
    assert copied.text() == "<b>not markup</b>\nSUCCESS: done"
    box.clear()
    log_style.append(box, "plain again")
    assert _looks(box) == [("plain again", False, None)]


def test_a_theme_change_recolours_the_lines_shown(box):
    from afterglow.gui import log_style
    from afterglow.qt.QtWidgets import QApplication
    log_style.attach(box)
    box.setPalette(_palette("#ffffff", "#000000"))
    log_style.append(box, "failed", log_style.FAILED)
    log_style.append(box, "plain")
    light = _looks(box)[0][2]
    box.setPalette(_palette("#1e1e1e", "#ffffff"))
    QApplication.processEvents()
    dark = _looks(box)
    assert dark[0][2] == log_style.colour("failed", box.palette()) != light
    assert dark[0][1] is True and dark[1][1:] == (False, None)


def test_the_trace_takes_the_palette_s_dimmed_text_as_it_is(qapp_or_skip):
    from afterglow.gui import log_style
    from afterglow.qt.QtGui import QColor, QPalette
    palette = _palette("#ffffff", "#000000")
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#777777"))
    assert log_style.colour(log_style.TRACE, palette) == QColor("#777777")


def test_concord_s_word_that_it_is_still_trying_is_a_warning():
    from afterglow import concord
    from afterglow.gui import log_style
    assert log_style.kind_of(concord.REPLUG_HINT) == log_style.WARNING


def test_every_line_of_the_flash_log_goes_through_log_style():
    import inspect

    from afterglow.gui import tabs
    source = inspect.getsource(tabs.UpdateTab)
    assert "log_box.append(" not in source
    assert "log_style.attach(self.log_box)" in source


@pytest.fixture
def tab(qapp_or_skip, monkeypatch):
    from afterglow.qt.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    from afterglow.gui.app import MainWindow
    from afterglow.gui.tabs import UpdateTab
    win = MainWindow()
    yield win.findChildren(UpdateTab)[0]
    win.close()


@pytest.mark.parametrize("ok, stopped, kind", [
    (True, None, "done"), (False, None, "failed"), (False, "cancelled", None),
    (False, "asked", "warning")])
def test_how_an_operation_ended_decides_its_last_line(tab, ok, stopped, kind):
    from afterglow.gui import log_style
    tab._worker = type("Worker", (), {"operation": "identify", "said": None,
                                      "stopped": stopped,
                                      "isRunning": lambda self: False})()
    tab.log_box.clear()
    tab._on_remote_done(ok, "The end.")
    text, bold, colour = _looks(tab.log_box)[-1]
    assert text.endswith("The end.")
    assert colour == (log_style.colour(kind, tab.log_box.palette()) if kind else None)
    assert bold is (kind == "failed")
