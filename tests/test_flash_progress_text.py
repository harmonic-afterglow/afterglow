"""The Flash tab says the step and how far it is. Inside the bar, as before, where the
style draws a bar's text; in a label above the bar on macOS, whose style never does (#40).
"""
import pytest


def _tab(monkeypatch, draws_text):
    from afterglow.gui import tabs, usb_driver
    from afterglow.qt.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(usb_driver, "offer_before_operation", lambda *_a, **_k: None)
    monkeypatch.setattr(tabs, "bar_draws_text", lambda: draws_text)
    from afterglow.gui.app import MainWindow
    win = MainWindow()
    return win, win.findChildren(tabs.UpdateTab)[0]


@pytest.fixture
def tab(qapp_or_skip, monkeypatch):
    win, tab = _tab(monkeypatch, draws_text=True)
    yield tab
    win.close()


@pytest.fixture
def mac_tab(qapp_or_skip, monkeypatch):
    win, tab = _tab(monkeypatch, draws_text=False)
    yield tab
    win.close()


def _run_through(tab):
    """Connect, write, verify, finish; what is shown at each step."""
    seen = []
    tab._busy(True)
    for stage, current, total in (("Connecting to the remote", 0, 0),
                                  ("Writing configuration", 21, 50),
                                  ("Verifying", 50, 50)):
        tab._on_remote_progress(stage, current, total)
        if total == 0:
            assert tab.progress.format() == stage
        seen.append((tab.progress.text() if tab.progress.isTextVisible() else None,
                     tab.progress_text.text() if not tab.progress_text.isHidden() else None,
                     tab.progress.maximum(), tab.progress.value()))
    return seen


def test_windows_and_linux_write_the_step_inside_the_bar(tab):
    assert tab.progress.isTextVisible()

    seen = _run_through(tab)
    assert not tab.progress.isHidden()
    assert tab.progress_text.isHidden()                  # no label: the bar says it
    # As beta 8: a step with no count sets the bar's format, which Qt does not draw on
    # a busy bar; a counted one is drawn with its percentage.
    assert [s[0] for s in seen] == [
        "", "Writing configuration - 42%", "Verifying - 100%"]
    assert [s[1] for s in seen] == [None, None, None]
    assert seen[1][2:] == (50, 21)

    tab._on_remote_done(True, "The configuration was written and verified.")
    tab._busy(False)
    assert tab.progress.isHidden() and tab.progress_text.isHidden()
    assert tab.progress.format() == ""


def test_macos_writes_the_step_in_a_label_above_the_bar(mac_tab):
    tab = mac_tab
    from afterglow.qt.QtWidgets import QVBoxLayout
    column = next(l for l in tab.findChildren(QVBoxLayout) if l.indexOf(tab.progress) >= 0)
    assert column.indexOf(tab.progress_text) == column.indexOf(tab.progress) - 1   # above
    assert not tab.progress.isTextVisible()          # nothing left for the style to drop

    seen = _run_through(tab)
    assert not tab.progress_text.isHidden() and not tab.progress.isHidden()
    assert [s[1] for s in seen] == [
        "Connecting to the remote", "Writing configuration - 42%", "Verifying - 100%"]
    assert [s[0] for s in seen] == [None, None, None]
    assert seen[0][2] == 0 and seen[1][2:] == (50, 21)
    assert all(s[1].isascii() for s in seen)

    tab._on_remote_done(True, "The configuration was written and verified.")
    tab._busy(False)
    assert tab.progress_text.isHidden() and tab.progress.isHidden()
    assert tab.progress_text.text() == ""


def test_the_platform_check_is_macos_alone(monkeypatch):
    from afterglow.gui import tabs
    for platform, expected in (("darwin", False), ("linux", True), ("win32", True)):
        monkeypatch.setattr(tabs.sys, "platform", platform)
        assert tabs.bar_draws_text() is expected


def _groove(bar, fmt):
    from afterglow.qt.QtWidgets import QStyle, QStyleOptionProgressBar
    bar.setFormat(fmt)
    option = QStyleOptionProgressBar()
    bar.initStyleOption(option)
    return bar.style().subElementRect(QStyle.SubElement.SE_ProgressBarGroove, option, bar)


def test_on_windows_and_linux_the_bar_spans_the_whole_width_idle_or_not(tab):
    """Left-aligned, the Windows styles keep a strip beside the bar for its text, empty
    while idle: the bar looked short with nothing beside it. Centred, the text is drawn
    inside in most styles; a style that still puts it beside the bar (Windows 11's) gets
    the label above instead. Either way the bar takes the whole width, in every style Qt
    offers here, as the tab sets the bar up for that style."""
    from afterglow.qt.QtCore import Qt
    from afterglow.qt.QtWidgets import QStyleFactory
    assert tab.progress.alignment() & Qt.AlignmentFlag.AlignHCenter
    bar = tab.progress
    bar.resize(600, 24)
    for name in QStyleFactory.keys():
        bar.setStyle(QStyleFactory.create(name))
        tab._busy(True)
        for fmt in ("", "Writing configuration - %p%"):
            assert _groove(bar, fmt).width() == bar.width(), (name, fmt)
        assert bar.isTextVisible() != (not tab.progress_text.isHidden()), name
        tab._busy(False)


class _TextBeside:
    """A style that puts a bar's text beside the bar whatever its alignment, as
    Windows 11's does: its groove is short whenever the text is shown."""

    def __new__(cls):
        from afterglow.qt.QtCore import Qt
        from afterglow.qt.QtWidgets import QProxyStyle, QStyle, QStyleOptionProgressBar

        class TextBeside(QProxyStyle):
            def subElementRect(self, element, option, widget=None):
                if element in (QStyle.SubElement.SE_ProgressBarGroove,
                               QStyle.SubElement.SE_ProgressBarContents,
                               QStyle.SubElement.SE_ProgressBarLabel) \
                        and isinstance(option, QStyleOptionProgressBar):
                    option = QStyleOptionProgressBar(option)
                    option.textAlignment = Qt.AlignmentFlag.AlignRight
                return super().subElementRect(element, option, widget)

        return TextBeside("Windows")


def test_a_style_that_puts_the_text_beside_the_bar_gets_the_label_above(tab):
    bar = tab.progress
    bar.resize(600, 24)
    style = _TextBeside()
    bar.setStyle(style)
    bar.setTextVisible(True)
    assert _groove(bar, "").width() < bar.width()          # what such a style does

    seen = _run_through(tab)
    assert not bar.isTextVisible() and not tab.progress_text.isHidden()
    assert [s[1] for s in seen] == [
        "Connecting to the remote", "Writing configuration - 42%", "Verifying - 100%"]
    for fmt in ("", "Writing configuration - %p%"):
        assert _groove(bar, fmt).width() == bar.width()
    tab._busy(False)
    assert bar.isHidden() and tab.progress_text.isHidden()


def test_the_longest_step_fits_inside_the_bar_at_the_window_s_smallest(tab):
    """Laid out, not shown: a shown main window started libconcord's thread in the test
    process, and the process crashed at exit."""
    from afterglow import concord
    longest = max((f"{stage} - 100%" for stage in concord.STAGES.values()),
                  key=tab.progress.fontMetrics().horizontalAdvance)
    width = tab.window().minimumSizeHint().width()
    tab.setParent(None)
    tab.progress.setVisible(True)
    tab.resize(width, 600)
    tab.layout().activate()
    assert (tab.progress.fontMetrics().horizontalAdvance(longest) + 16
            <= tab.progress.width()), (longest, tab.progress.width())


def test_on_macos_the_label_keeps_its_line_so_nothing_jumps(mac_tab):
    """Shown with the bar, the label has its line from the start: the row does not grow
    when the first step arrives. Idle, label and bar both go, leaving no gap."""
    tab = mac_tab
    tab._busy(True)
    empty = tab.progress_text.sizeHint().height()
    tab._on_remote_progress("Writing configuration", 21, 50)
    assert tab.progress_text.minimumHeight() >= tab.progress_text.fontMetrics().height()
    assert max(empty, tab.progress_text.minimumHeight()) == max(
        tab.progress_text.sizeHint().height(), tab.progress_text.minimumHeight())
    tab._busy(False)
    assert tab.progress_text.isHidden() and tab.progress.isHidden()


@pytest.mark.parametrize("details", ["", "libconcord, write: error 7"])
def test_a_fault_s_details_line_is_written_only_when_there_are_details(tab, details,
                                                                       problem_boxes):
    from afterglow import problems
    said = problems.Said("The remote stopped answering.", details, fault=True)
    kept = getattr(tab, "_worker", None)
    tab._worker = type("Worker", (), {"operation": "write", "said": said})()
    try:
        tab._on_remote_done(False, said.text)
    finally:
        tab._worker = kept               # closing the window asks the real one
    log = tab.log_box.toPlainText()
    assert ("Details:" in log) is bool(details)
    assert problem_boxes == [said]


def _relayed(*calls):
    """What the window is told for libconcord's callbacks (stage, current, total, kind)."""
    from afterglow import concord
    seen = []
    callback = concord.Remote._callback(
        type("Session", (), {})(), lambda *step: seen.append(step))
    for count, (stage, current, total, kind) in enumerate(calls):
        callback(stage, count, current, total, kind, None, None)
    return seen


STEPS, BYTES = 5, 6                        # libconcord.h, LC_CB_COUNTER_TYPE_*


def test_identifying_is_no_percentage(tab):
    """Its two steps are over at once; "100%" then stood for as long as a 900 or 1100
    takes to send its whole configuration (#40, #43)."""
    seen = _relayed((7, 1, 2, STEPS), (7, 2, 2, STEPS))
    assert seen == [("Identifying the remote", 0, 0)] * 2
    tab._busy(True)
    tab._on_remote_progress(*seen[-1])
    assert (tab.progress.minimum(), tab.progress.maximum()) == (0, 0)      # a busy bar
    assert "%" not in tab.progress_text.text()


def test_measuring_the_configuration_says_so_and_how_far(tab):
    """A libconcord that reports the bytes of that read: they are a line of their own."""
    seen = _relayed((7, 2, 2, STEPS), (7, 25, 100, BYTES), (14, 10, 100, BYTES))
    assert seen[1:] == [("Measuring the configuration on the remote", 25, 100),
                        ("Reading configuration", 10, 100)]
    tab._busy(True)
    tab._on_remote_progress(*seen[1])
    assert tab.progress_text.text() == "Measuring the configuration on the remote - 25%"
