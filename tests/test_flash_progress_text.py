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
