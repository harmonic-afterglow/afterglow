"""Slow work runs off the interface thread, behind a dialog that can be cancelled: an
online catalogue's first answer froze the window for up to a minute."""
from __future__ import annotations

import threading

import pytest


def test_work_runs_on_another_thread_and_its_answer_comes_back(qapp_or_skip):
    from afterglow.gui import background
    here = threading.get_ident()
    assert background.call(None, "working", lambda: threading.get_ident()) != here


def test_an_error_in_the_work_is_raised_where_it_was_asked(qapp_or_skip):
    from afterglow.gui import background

    def broken():
        raise KeyError("an unexpected record")
    with pytest.raises(KeyError, match="unexpected record"):
        background.call(None, "working", broken)


def test_cancel_stops_the_wait_and_the_work_finishes_unseen(qapp_or_skip):
    from afterglow.qt.QtCore import QTimer
    from afterglow.qt.QtWidgets import QApplication, QProgressDialog

    from afterglow.gui import background
    release = threading.Event()

    def cancel():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QProgressDialog):
                widget.canceled.emit()          # as its Cancel button does
    QTimer.singleShot(50, cancel)
    with pytest.raises(background.Cancelled):
        background.call(None, "waiting", lambda: release.wait(5), delay_ms=0)
    assert background._ABANDONED
    release.set()
    for worker in list(background._ABANDONED):
        worker.wait(2000)


def test_widgets_left_in_a_cycle_are_never_deleted_on_the_worker(qapp_or_skip):
    """Python collects cycles on whichever thread allocates when a collection falls due.
    A dialog a lambda slot kept in a cycle was collected - its widgets deleted - on the
    catalogue download's thread, and macOS CI crashed while the device editor waited."""
    import gc

    from afterglow.qt.QtWidgets import QDialog, QLabel

    from afterglow.gui import background
    gui = threading.get_ident()
    deleted_on = []

    class Cyclic(QDialog):
        def __init__(self):
            super().__init__()
            QLabel("a child widget", self)
            self.slot = lambda: self            # the cycle a lambda slot makes

        def __del__(self):
            deleted_on.append(threading.get_ident())

    gc.disable()
    for _ in range(50):
        Cyclic()
    gc.enable()                                 # as a library left it, say

    def allocating():                           # enough to make collections fall due
        return len([[n, {"n": n}] for n in range(200_000)])

    background.call(None, "working", allocating)
    gc.collect()
    assert len(deleted_on) == 50
    assert set(deleted_on) == {gui}


def test_source_check_opens_off_thread_and_reports_on_gui_thread(qapp_or_skip, monkeypatch):
    from afterglow.gui.source_settings import SourcePreferences, SourceSettingsDialog
    from afterglow.qt.QtWidgets import QMessageBox

    gui = threading.get_ident()
    calls = []

    def open_source():
        calls.append(threading.get_ident())
        return ["one", "two"]

    def report(parent, title, text):
        calls.append((threading.get_ident(), title, text))

    monkeypatch.setattr(QMessageBox, "information", report)
    dialog = SourceSettingsDialog(SourcePreferences())
    dialog._test_source(open_source, "Testing the repository...",
                        lambda n: f"The repository contains {n} devices.")
    assert calls[0] != gui
    assert calls[1:] == [(gui, "Source Ready", "The repository contains 2 devices.")]


def test_cancel_source_check_has_no_result_popup(qapp_or_skip, monkeypatch):
    from afterglow.gui import background, problem_box
    from afterglow.gui.source_settings import SourcePreferences, SourceSettingsDialog
    from afterglow.qt.QtWidgets import QMessageBox

    def cancel(*args, **kwargs):
        raise background.Cancelled()

    monkeypatch.setattr(background, "call", cancel)
    monkeypatch.setattr(QMessageBox, "information", lambda *args: pytest.fail("success popup"))
    monkeypatch.setattr(problem_box, "report", lambda *args: pytest.fail("error popup"))
    dialog = SourceSettingsDialog(SourcePreferences())
    dialog._test_source(lambda: [], "Testing the repository...",
                        lambda _n: pytest.fail("no count to say"))
