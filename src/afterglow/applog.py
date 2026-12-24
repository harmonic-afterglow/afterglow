"""The log file: what the remote operations did, and anything that went wrong.

A tester whose remote answered "unknown error" had nothing to send: the interface showed
the one line, nothing reached the console, and there was no file. Now every remote
operation's steps and outcome, and any error the interface did not expect, go to
`Documents/Afterglow/afterglow.log` (and the console), which Help > Show log file opens.
"""
from __future__ import annotations

import contextlib
import faulthandler
import logging
import logging.handlers
import sys
import threading
from pathlib import Path

from . import i18n, paths

LOG = logging.getLogger("afterglow")
NAME = "afterglow.log"
CRASH_NAME = "afterglow-crash.txt"
_crash_file = None


class InEnglish(logging.Formatter):
    """A line as the log has it: in English, whatever language the window shows it in,
    its traceback's message included."""
    def format(self, record):
        return i18n.in_english(super().format(record))


def path() -> Path:
    return paths.app_dir() / NAME


def setup() -> Path | None:
    """Start logging to the file and the console; None when the file cannot be
    written, and the console alone is used."""
    if LOG.handlers:
        return path()
    LOG.setLevel(logging.INFO)
    form = InEnglish("%(asctime)s %(levelname)s %(message)s")
    console = logging.StreamHandler()
    console.setFormatter(form)
    LOG.addHandler(console)
    written = None
    with contextlib.suppress(OSError):
        target = path()
        target.parent.mkdir(parents=True, exist_ok=True)
        # Two files of a megabyte: enough for a session's worth of writes, small enough
        # to attach to a bug report.
        handler = logging.handlers.RotatingFileHandler(
            target, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
        handler.setFormatter(form)
        LOG.addHandler(handler)
        written = target
    from . import __version__
    LOG.info("Afterglow %s on %s, Python %s", __version__, sys.platform,
             sys.version.split()[0])
    _catch_uncaught()
    return written


def catch_crashes() -> None:
    """Keep where each thread was when the program is ended by a crash outside Python (in
    Qt, libconcord or a system library), which leaves the log without a word. It goes to a
    file of its own, as the log's may be rotated, and the next start moves it to the log.

    Not on Windows, where Python reports errors there that Windows itself then handles.
    The system's own crash report is still written."""
    global _crash_file
    if sys.platform == "win32" or _crash_file is not None:
        return
    with contextlib.suppress(OSError):
        target = paths.app_dir() / CRASH_NAME
        if target.exists():
            left = target.read_text("utf-8", "replace").strip()
            if left:
                LOG.error("An earlier session ended in a crash:\n%s", left)
        _crash_file = open(target, "w", encoding="utf-8")        # noqa: SIM115
        faulthandler.enable(_crash_file, all_threads=True)


# Told of each unexpected error on the main thread, after it is logged: the interface
# puts up a notice, so a menu action that failed is not simply nothing happening.
LISTENERS: list = []


def _catch_uncaught():
    previous, previous_thread = sys.excepthook, threading.excepthook

    def hook(kind, value, trace):
        LOG.error("Unexpected error", exc_info=(kind, value, trace))
        previous(kind, value, trace)
        for listener in list(LISTENERS):
            try:
                listener(f"{kind.__name__}: {value}")
            except Exception:                    # a notice must not raise a second error
                LOG.exception("telling of an error")

    def thread_hook(args):
        LOG.error("Unexpected error in %s", getattr(args.thread, "name", "a thread"),
                  exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        previous_thread(args)

    sys.excepthook = hook
    threading.excepthook = thread_hook
