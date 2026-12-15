"""The window answers while a build runs on a worker thread (gui/background.py)."""
from __future__ import annotations

import sys
import threading
import time


def test_a_window_opened_during_a_build_comes_up_and_answers(qapp_or_skip):
    """A Python-bound worker (as a build is) kept the interface thread waiting 5 ms for
    each event that reaches Python - every one, through the application-wide label
    filter - so a window opened meanwhile took seconds. With the short switch interval
    the event loop turns many times more often."""
    from afterglow.gui import background
    from afterglow.gui.ui_helpers import keep_wrapped_labels_whole
    from afterglow.qt.QtWidgets import QDialog, QLabel, QVBoxLayout
    app = qapp_or_skip
    keep_wrapped_labels_whole(app)
    stop = threading.Event()

    def busy():                              # pure Python, as a build's inner loops
        n = 0
        while not stop.is_set():
            n += 1

    def passes():
        dialog = QDialog()
        layout = QVBoxLayout(dialog)
        for i in range(40):
            label = QLabel(f"line {i} " * 8)
            label.setWordWrap(True)
            layout.addWidget(label)
        dialog.show()
        begun, count = time.perf_counter(), 0
        while time.perf_counter() - begun < 0.5:
            app.processEvents()
            count += 1
        dialog.close()
        return count

    before = sys.getswitchinterval()
    worker = threading.Thread(target=busy)
    worker.start()
    try:
        slow = passes()
        background.keep_window_answering()
        quick = passes()
    finally:
        stop.set()
        worker.join()
        sys.setswitchinterval(before)
    assert background.SWITCH_INTERVAL < 0.001
    assert quick > 3 * slow, (slow, quick)
