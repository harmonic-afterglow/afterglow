"""Python's cycle collector runs on the interface thread, and only there.

Python collects reference cycles on whichever thread happens to allocate when a
collection falls due. A window, dialog or page that a lambda slot keeps in a cycle is
such garbage, and collecting it deletes its Qt widgets - on a background thread, if
that is where the collection fell: the catalogue download behind `background.call`, a
build, a remote operation. Widgets may only be touched on the interface thread; deleted
elsewhere the process crashed, intermittently, in whatever the interface thread was
doing at the time (on macOS CI with Python 3.11: a segfault or an abort while the
device editor waited on the online catalogues).

`collect_on_gui_thread` turns automatic collection off and collects from a timer on
the interface thread instead, as often as Python itself would.
"""
from __future__ import annotations

import gc

_INTERVAL_MS = 500
_timer = None


def collect_if_due() -> None:
    """One collection of the generations Python's own thresholds say are due."""
    threshold, count = gc.get_threshold(), gc.get_count()
    if count[0] <= threshold[0]:
        return
    generation = 0
    if count[1] > threshold[1]:
        generation = 1
        if threshold[2] and count[2] > threshold[2]:
            generation = 2
    gc.collect(generation)


def collect_on_gui_thread() -> bool:
    """From now on, collect cycles only on the interface thread. Called again, it only
    turns automatic collection off again; False when there is no application yet, or
    when not called on its thread."""
    global _timer
    from ..qt.QtCore import QCoreApplication, QThread, QTimer

    app = QCoreApplication.instance()
    if app is None or QThread.currentThread() is not app.thread():
        return False
    gc.disable()                                # again: a library may have enabled it
    if _timer is not None:
        try:
            if _timer.parent() is app:
                return True
        except RuntimeError:                    # its application has gone
            pass
    gc.collect()
    _timer = QTimer(app)
    _timer.setInterval(_INTERVAL_MS)
    _timer.timeout.connect(collect_if_due)
    _timer.start()
    return True
