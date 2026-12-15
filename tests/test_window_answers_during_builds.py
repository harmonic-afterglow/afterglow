"""The window answers while a build runs on a worker thread (gui/background.py)."""
from __future__ import annotations

import statistics
import sys
import threading
import time

import pytest


def test_the_app_shortens_the_switch_interval_at_start():
    """The interface thread waits up to Python's switch interval for each event that
    reaches Python while a worker builds; the app sets it under 1 ms before its window
    exists."""
    import inspect

    from afterglow.gui import app, background
    assert background.SWITCH_INTERVAL < 0.001
    before = sys.getswitchinterval()
    try:
        background.keep_window_answering()
        assert sys.getswitchinterval() == pytest.approx(background.SWITCH_INTERVAL)
    finally:
        sys.setswitchinterval(before)
    assert "keep_window_answering()" in inspect.getsource(app.main)


def _wait_for_python(samples: int = 100) -> float:
    """The median time the interface thread waits to have Python back after letting a
    busy worker run for a millisecond - the wait each event pays while a build runs."""
    waits = []
    for _ in range(samples):
        begun = time.perf_counter()
        time.sleep(0.001)
        waits.append(time.perf_counter() - begun - 0.001)
    return statistics.median(waits)


def test_with_a_busy_worker_the_interface_thread_has_python_back_sooner():
    """A Python-bound worker (as a build is) kept the interface thread waiting about 5 ms
    for each event - a window opened meanwhile took seconds. With the short interval the
    wait is about a tenth of that.

    Measured as the median wait, not as event-loop turns in a fixed time: the turns
    counted the machine's load as much as the interval, and a busy machine (a parallel
    suite) gave one turn in either half second. Here load only adds to both medians. On
    an idle machine the ratio is about 8; with the CPUs oversubscribed twice over it
    stayed above 2.2 - so 1.5 is the bound, with room for a loaded CI runner."""
    stop = threading.Event()

    def busy():                              # pure Python, as a build's inner loops
        n = 0
        while not stop.is_set():
            n += 1

    before = sys.getswitchinterval()
    worker = threading.Thread(target=busy)
    worker.start()
    try:
        sys.setswitchinterval(0.005)         # Python's default
        slow = _wait_for_python()
        from afterglow.gui import background
        background.keep_window_answering()
        quick = _wait_for_python()
    finally:
        stop.set()
        worker.join()
        sys.setswitchinterval(before)
    assert quick * 1.5 < slow, (slow, quick)
