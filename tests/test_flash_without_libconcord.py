"""Without libconcord the Flash tab's remote buttons are off and say why; a build (an
Export is enough) used to switch them back on, under the note that says they cannot work."""
from __future__ import annotations


def test_the_remote_buttons_stay_off_after_a_build_without_libconcord(qapp_or_skip,
                                                                       monkeypatch):
    from afterglow import concord
    monkeypatch.setattr(concord, "available", lambda: False)
    from afterglow.qt.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    from afterglow.gui.app import MainWindow
    win = MainWindow()
    try:
        tab = win.update_tab
        buttons = (tab.flash_btn, tab.read_btn, tab.check_btn)
        assert not any(b.isEnabled() for b in buttons)
        tab._busy(True)                  # a build starts...
        tab._busy(False)                 # ...and ends
        assert not any(b.isEnabled() for b in buttons)
    finally:
        win._dirty = False
        win.close()


def test_with_libconcord_the_buttons_come_back_after_a_build(qapp_or_skip, monkeypatch):
    from afterglow import concord
    monkeypatch.setattr(concord, "available", lambda: True)
    from afterglow.qt.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    from afterglow.gui.app import MainWindow
    win = MainWindow()
    try:
        tab = win.update_tab
        buttons = (tab.flash_btn, tab.read_btn, tab.check_btn)
        tab._busy(True)
        assert not any(b.isEnabled() for b in buttons)
        tab._busy(False)
        assert all(b.isEnabled() for b in buttons)
    finally:
        win._dirty = False
        win.close()
