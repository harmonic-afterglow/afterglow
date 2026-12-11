"""The Flash tab says the step and how far it is in a label of its own, not in the bar's
text, which the macOS style never draws (#40)."""
import pytest


@pytest.fixture
def tab(qapp_or_skip, monkeypatch):
    from afterglow.gui import usb_driver
    from afterglow.qt.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(usb_driver, "offer_before_operation", lambda *_a, **_k: None)
    from afterglow.gui.app import MainWindow
    from afterglow.gui.tabs import UpdateTab
    win = MainWindow()
    tab = win.findChildren(UpdateTab)[0]
    yield tab
    win.close()


def test_the_step_and_its_percentage_are_a_label_beside_the_bar(tab):
    from afterglow.qt.QtWidgets import QHBoxLayout
    row = next(l for l in tab.findChildren(QHBoxLayout) if l.indexOf(tab.progress) >= 0)
    assert row.indexOf(tab.progress_text) >= 0
    assert not tab.progress.isTextVisible()          # nothing left for a style to drop

    tab._busy(True)
    assert not tab.progress_text.isHidden() and not tab.progress.isHidden()
    tab._on_remote_progress("Connecting to the remote", 0, 0)
    assert tab.progress_text.text() == "Connecting to the remote"
    assert (tab.progress.minimum(), tab.progress.maximum()) == (0, 0)
    tab._on_remote_progress("Writing configuration", 21, 50)
    assert tab.progress_text.text() == "Writing configuration - 42%"
    assert (tab.progress.maximum(), tab.progress.value()) == (50, 21)
    tab._on_remote_progress("Verifying", 50, 50)
    assert tab.progress_text.text() == "Verifying - 100%"
    assert tab.progress_text.text().isascii()

    tab._on_remote_done(True, "The configuration was written and verified.")
    tab._busy(False)
    assert tab.progress_text.isHidden() and tab.progress.isHidden()
    assert tab.progress_text.text() == ""
