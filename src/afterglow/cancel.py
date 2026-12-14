"""Stopping a build no one wants any more - the space bar's measure of a project that has
changed since, or one running when the window closes - at points where stopping is safe.

A build is stopped only where it asks (`checkpoint`), never from outside: an exception
sent into a thread (PyThreadState_SetAsyncExc) lands wherever that thread happens to be -
between a lock's acquire and the `try` that releases it (BUILD_LOCK was left held, and no
build ran again until a restart), inside a `finally`, or half-way through importing a
module that other code then keeps using.

The checkpoints are where a build can already stop with an exception:
- `limits.count`, which every builder calls as it goes, per device, command, activity and
  screen, and which raises limits.TooMuch there already;
- `build_service.build_lock`, between its waits for BUILD_LOCK - before the lock is
  taken, so nothing is held when it raises;
- `build_service.ConfigBuildService`, before the backend builds and after it has built;
- the 900/1100 builder (backends/v1.py), between devices, which counts nothing per device.

Whoever starts a build that may be stopped runs it inside `watching(event)` and sets the
event to stop it; Cancelled is a BaseException, so no builder's `except Exception` keeps
it from reaching the caller.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from contextvars import ContextVar


class Cancelled(BaseException):
    """The build was stopped at a checkpoint because the event it watches was set."""


_STOP: ContextVar = ContextVar("afterglow_cancel", default=None)


@contextmanager
def watching(event: threading.Event):
    """Run a build that stops at its next checkpoint once `event` is set."""
    token = _STOP.set(event)
    try:
        yield
    finally:
        _STOP.reset(token)


def checkpoint() -> None:
    """Raise Cancelled if the build running here has been asked to stop."""
    event = _STOP.get()
    if event is not None and event.is_set():
        raise Cancelled()
