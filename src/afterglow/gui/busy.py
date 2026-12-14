"""One owner of the remote at a time, for the whole window.

Each way of reaching the remote kept its own idea of busy: the Flash tab's buttons,
a progress dialog's modality, a worker's `isRunning`. Export during a flash re-enabled
Flash, Read and Check part-way through the write and could start a second worker; Learn
from remote and Flash a Configuration File opened their own session beside a running
one; and nothing saw the build that comes before a write, so opening another project
then wrote that project's file. libconcord's connection, cancel and teardown are
process-wide, so two sessions at once are not two independent things.

So there is one lock here. Whatever is about to talk to the remote - or build the file
a write is about to send - takes it with `take`, naming what it is doing, and gives it
back with `give` when the work has really stopped. A second `take` while it is held
raises `Busy`, which says what holds it; `current` is what the window asks before
closing or replacing the project.
"""
from __future__ import annotations

import threading

# How each operation reads in "the remote is busy: ..."
WORDS = {
    "write": "writing a configuration",
    "build": "building the configuration it is about to write",
    "export": "building a configuration file",
    "read": "reading the configuration",
    "identify": "checking the connection",
    "flash": "writing a configuration file",
    "learn": "learning a command",
    "pair": "pairing a blaster",
    "driver": "changing the USB driver",
}

_lock = threading.Lock()
_held: dict | None = None             # {"operation": str, "owner": object}


class Busy(RuntimeError):
    """The remote is in use; `operation` says by what."""

    def __init__(self, operation: str):
        self.operation = operation
        super().__init__(f"the remote is busy: {describe(operation)}")


def describe(operation: str | None) -> str:
    return WORDS.get(operation or "", operation or "")


def take(operation: str, owner) -> None:
    """Hold the remote for `operation`, on behalf of `owner`, or raise Busy. The same
    owner taking it again moves it to the new operation (a build handing on to its
    write)."""
    global _held
    with _lock:
        if _held is not None and _held["owner"] is not owner:
            raise Busy(_held["operation"])
        _held = {"operation": operation, "owner": owner}


def give(owner) -> None:
    """Let go of the remote, if `owner` holds it; anything else is left as it is."""
    global _held
    with _lock:
        if _held is not None and _held["owner"] is owner:
            _held = None


def current() -> str | None:
    """What holds the remote now, or None."""
    with _lock:
        return None if _held is None else _held["operation"]


def holder():
    with _lock:
        return None if _held is None else _held["owner"]


def say_busy(parent, exc: Busy) -> None:
    """Tell the person, in a box, why nothing started."""
    from ..qt.QtWidgets import QMessageBox
    QMessageBox.information(parent, "The remote is busy",
                            f"Afterglow is already {describe(exc.operation)}. Wait for it "
                            "to finish; nothing was started.")
