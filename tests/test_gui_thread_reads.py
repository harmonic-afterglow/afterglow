"""What waits on the network does not freeze the window (#34): the blaster scan reads the
remote's list on a thread of its own, and Find model opens the IR database behind the
"please wait" of its look-up."""
from __future__ import annotations

import threading
import time

import pytest


class _SlowLink:
    """A remote that has stopped answering: each read waits."""

    def __init__(self):
        self.reads = 0
        self.slow = False                   # opening the dialog reads it as it is
        self.release = threading.Event()

    def receivers_now(self):
        self.reads += 1
        if self.slow:
            self.release.wait(5)
        return []


def test_a_blaster_tick_does_not_wait_for_the_remote(qapp_or_skip):
    from afterglow.gui.blaster_scan import BlasterScanDialog
    link = _SlowLink()
    dialog = BlasterScanDialog([], link, window=30)
    try:
        dialog._left = 30
        opened, link.slow = link.reads, True
        started = time.monotonic()
        for _second in range(3):
            dialog._tick()
        assert time.monotonic() - started < 1.0
        assert link.reads - opened == 1     # one read in flight, not one per tick
    finally:
        link.release.set()
        if dialog._reading is not None:
            dialog._reading.result(5)
        dialog.reject()


def test_a_slow_read_is_shown_by_a_later_tick(qapp_or_skip):
    from afterglow.gui.blaster_scan import BlasterScanDialog
    link = _SlowLink()
    dialog = BlasterScanDialog([], link, window=30)
    try:
        dialog._left = 30
        link.slow = True
        shown = []
        dialog._refresh_list = shown.append
        dialog._tick()                       # the read waits on the remote
        assert shown == []
        link.release.set()
        dialog._reading.result(5)
        dialog._tick()                       # the finished read is shown, not dropped
        assert shown and shown[0] == []
    finally:
        link.release.set()
        dialog.reject()


def test_find_model_opens_the_database_off_the_interface_thread(qapp_or_skip, monkeypatch):
    from afterglow.gui import background, device_lookup
    from afterglow.qt.QtWidgets import QMessageBox
    called = {}

    def call(_parent, message, work, **_kwargs):
        called["work"] = work
        raise __import__("afterglow.logitech_archive").logitech_archive.Unreachable("offline")
    monkeypatch.setattr(background, "call", call)
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a[2]))
    project = {"devices": [{"id": "d", "label": "Box", "signals": {}, "commands": []}],
               "activities": [], "settings": {}}
    assert device_lookup.look_up(None, project, [0], ask=False) is False
    assert called["work"] is device_lookup._archive
    assert warned and "could not reach the online IR database" in warned[0]


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    from afterglow import harmony_archive
    monkeypatch.setattr(harmony_archive.ApiArchive, "__init__",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
