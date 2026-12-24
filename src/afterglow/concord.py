#!/usr/bin/env python3
"""Talking to the remote over USB, through libconcord.

Afterglow used to tell the user to run the `concordance` command themselves. This
speaks to the library directly instead, so reading, writing and IR learning are things
the application does rather than instructions it prints.

## What this deliberately does not do

libconcord still carries the calls that reported back to `members.harmonyremote.com` -
`post_preconfig`, `post_postconfig`, `post_connect_test_success`. That service is gone,
and none of them are bound here. `update_configuration()` on its own is the whole
device-side write; the web calls were always separable, and `concordance` skips them
with `--noweb`.

## Safety

Writing is the one operation that can leave a remote unusable, and there is no vendor
server to recover from any more. So:

  * `write_config()` refuses a file that is not a configuration for the remote that is
    actually attached. It checks every identity constraint declared by the profile.
  * `flash_file()` writes any configuration file, such as a backup, the way
    `concordance -C` does. It refuses one made for a different remote unless forced.
  * libconcord's HID update reads back and verifies the configuration. Other update
    paths can finish successfully without a verification stage.
  * nothing here writes unless asked to. Reading, identifying and learning are safe and
    do not touch the configuration.

## Threading

Every call blocks, some for tens of seconds. The GUI runs them on worker threads, but
libconcord itself only ever runs on one thread of its own (`_LibraryThread`): hidapi
ties its device manager to the thread that first initialised it and libconcord never
releases it, so a call from the next worker used a manager whose thread had ended -
Apple Silicon killed the app for it on the second remote operation. The progress
callback is invoked from inside the library, on that thread.
"""
from __future__ import annotations

import contextlib
import ctypes
import ctypes.util
import logging
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import Future
from pathlib import Path

from .i18n import later, tr, translated
from . import problems as wording

# Every name libconcord is installed under, across the platforms it builds for. The
# Windows entries matter: libconcord is autotools/libtool with `-version-info 6:0:0`, so
# a MinGW build produces `libconcord-6.dll`, and none of the Unix names would ever match
# it. `ctypes.util.find_library` is still tried afterwards as a last resort, but on
# Windows it only searches PATH for an exact `concord.dll`, so it does not cover this.
LIBRARY_NAMES = (
    "libconcord.so.6", "libconcord.so",          # Linux
    "libconcord.6.dylib", "libconcord.dylib",    # macOS
    "libconcord-6.dll", "libconcord.dll", "concord.dll",   # Windows (MinGW libtool)
    "concord",
)

# Learning modes. Only the remotes on the USB network link have them (900, 1000, 1100):
# libconcord answers LC_ERROR for any other, which then learns one key its own way.
LEARN_SINGLE = 0        # wait a fixed time, return one IR frame
LEARN_STREAM = 1        # record for the whole timeout, silence included

# The stages a callback may report, so progress can be described rather than counted.
STAGE_VERIFY_CONFIG = 12
STAGES = {
    7: later("Identifying the remote"),
    8: later("Starting the update"),
    9: later("Preparing flash"),
    10: later("Erasing"),
    11: later("Writing configuration"),
    STAGE_VERIFY_CONFIG: later("Verifying"),
    13: later("Finishing"),
    14: later("Reading configuration"),
    15: later("Writing firmware"),
    16: later("Reading firmware"),
    17: later("Reading safe mode"),
    18: later("Restarting the remote"),
    19: later("Setting the clock"),
    20: later("Network"),
    21: later("Learning"),
    0xFF: later("Planning"),
}

# LC_CB_STAGE_GET_IDENTITY, and how a callback counts in it. The steps are two short
# questions, done before anything slow: "100%" on them stood for a minute while a 900 or
# 1100 sent its whole configuration to be measured (#40, #43). Those bytes are reported
# by a libconcord that knows to; the steps are shown as a bar with no percentage.
STAGE_GET_IDENTITY = 7
COUNTER_BYTES = 6
MEASURING = later("Measuring the configuration on the remote")

LC_CALLBACK = ctypes.CFUNCTYPE(
    None, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
    ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))


# libconcord's own account of each session, in the log file (applog). Not all of it: a
# libconcord with lc_get_trace() keeps its last 200 debug lines, leaving out the ones a
# transfer repeats for every packet, and a session is cut to its last TRACE_LIMIT
# characters here as well, so a user who connects all evening still sends a log that
# fits in a bug report. The file itself rotates at a megabyte.
TRACE_LOG = logging.getLogger("afterglow.libconcord")
LOG = logging.getLogger("afterglow.concord")
# libconcord's LC_CB_STAGE_SET_TIME: the last step of a configuration update
STAGE_SET_TIME = 19
# libconcord's LC_CB_STAGE_FINALIZE_UPDATE: everything is sent, the remote stores it
STAGE_FINALIZE_UPDATE = 13
# libconcord's callback stages before a HID remote's flash is touched: the list of stages
# (NUM_STAGES, sent first) and INITIALIZE_UPDATE. Its first change to the remote is
# INVALIDATE_FLASH, whose callback comes before the change is sent.
STAGE_NUM_STAGES, STAGE_INITIALIZE_UPDATE, STAGE_INVALIDATE_FLASH = 0xFF, 8, 9
TRACE_LIMIT = 16_000
# And Afterglow's own: each call it made into libconcord in a session, what it passed
# and what came back - never a file's or a configuration's contents, never a folder:
# a path is its file name, bytes their length. A call repeated with the same answer
# (waiting for the remote) is one line with a count. Kept to CALLS_LIMIT lines.
CALLS_LIMIT = 400


def _shown(value) -> str:
    """An argument or a result as the call log says it."""
    if value is None or isinstance(value, (bool, int, float)):
        return repr(value)
    if isinstance(value, (bytes, bytearray)):
        text = bytes(value)
        try:
            words = text.decode()
        except UnicodeDecodeError:
            words = None
        if words is None or not words.isprintable():
            return f"<{len(text)} bytes>"
        if "/" in words or "\\" in words:                  # a path: its file name alone
            return repr(words.replace("\\", "/").rsplit("/", 1)[-1])
        return repr(words) if len(words) <= 48 else f"<{len(text)} bytes>"
    if isinstance(value, str):
        return _shown(value.encode(errors="replace"))
    if callable(value):
        return "<callback>"
    return f"<{type(value).__name__}>"


class CallLog:
    """The calls of one session, in order (see CALLS_LIMIT)."""

    def __init__(self):
        self.lines: list[str] = []
        self._last = None
        self._repeats = 0

    def add(self, name, args, result=None, error=None) -> None:
        said = (f"{name}({', '.join(_shown(a) for a in args)}) -> "
                + (f"raised {type(error).__name__}" if error is not None else _shown(result)))
        if said == self._last:
            self._repeats += 1
            return
        self._close()
        self._last = said
        if len(self.lines) < CALLS_LIMIT:
            self.lines.append(said)
        elif len(self.lines) == CALLS_LIMIT:
            self.lines.append("... (more calls left out)")

    def _close(self):
        if self._repeats and self.lines and self.lines[-1] == self._last:
            self.lines[-1] += f" (x{self._repeats + 1})"
        self._repeats = 0

    def text(self) -> str:
        self._close()
        return "\n".join(self.lines)


# The last remote this session identified, for a problem report (problem_report).
LAST_IDENTITY: dict | None = None


class NotAvailable(RuntimeError):
    """libconcord is not installed, so the remote cannot be reached."""


def native_path(path) -> bytes:
    """A path as libconcord's C `fopen` reads it.

    On Windows that is the ANSI code page, not UTF-8: a Documents folder under an
    accented user name, a localised or OneDrive-redirected one, failed every save with
    "OS-level error related to file operations" (libconcord's error 14) while the
    Desktop worked. Raises UnicodeEncodeError for a path that code page cannot spell.
    """
    if os.name == "nt":
        return str(path).encode("mbcs", "strict")
    return os.fsencode(str(path))


def _staging_dirs():
    yield Path(tempfile.gettempdir())
    for variable in ("PUBLIC", "ProgramData", "SystemDrive"):
        value = os.environ.get(variable)
        if value:
            yield Path(value if variable != "SystemDrive" else value + os.sep)


@contextlib.contextmanager
def staged_file(name: str):
    """A temporary file path libconcord can open, removed afterwards.

    libconcord is never given a user's own path: it reads and writes here, and Python -
    which handles any path - moves the file into place or copies it in.
    """
    for parent in _staging_dirs():
        try:
            native_path(parent)
            folder = Path(tempfile.mkdtemp(prefix="afterglow-", dir=parent))
        except (UnicodeEncodeError, OSError):
            continue
        try:
            yield folder / name
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        return
    raise RemoteError(
        tr("Afterglow could not find a folder for temporary files whose name it can use - "
           "the TEMP folder's path has characters it cannot handle. Nothing was changed. Set "
           "the TMP environment variable to a plain folder such as C:\\Temp, then restart "
           "Afterglow."))


def _place(source: Path, target: Path) -> None:
    """Move a finished file to where the user asked, saying plainly if Windows refuses."""
    try:
        shutil.move(str(source), str(target))
    except OSError as exc:
        raise RemoteError(
            # tr: {why} is a sentence of its own: "The disk is full." and the like
            tr("The configuration was read, but it could not be saved in {folder} - {why} "
               "Windows may be protecting that folder (Controlled folder access, or OneDrive). "
               "Choose another folder, such as the Desktop.", folder=target.parent,
               why=wording.why_not_written(exc)), details=str(exc)) from exc


def _model_name(identity: dict) -> str:
    """The remote's model name, from its profile where libconcord has none.

    libconcord names models from its own table, which has no name for some sold variants
    - skin 64 is a Harmony 1100 - so every message said "writing to Unknown". The one
    profile that recognises the remote knows its name.
    """
    model = identity.get("model") or ""
    if model not in ("", "Unknown"):
        return model
    from . import remotes
    known = [profile for profile in remotes.load_all() if profile.matches(identity)]
    skin = identity.get("skin")
    named = (remotes.models().get(str(skin)) or {}).get("model") if skin is not None else None
    named = named if named and not named.isdigit() else None
    if len(known) == 1:
        # a profile for several models ("Harmony 600 / 650 / 665") gives way to the
        # name of the one the remote is, by its skin
        return named if named and " / " in known[0].model else known[0].model
    # a remote of a family no profile builds for yet - a tester's 620 came up as
    # "Unknown" - is named by the skin Logitech gave it; one of a family Afterglow builds
    # for whose skin no profile names is not guessed at
    if any(profile.arch == identity.get("arch") for profile in remotes.load_all()):
        return model
    return named or model


class RemoteError(RuntimeError):
    """The remote, or libconcord, could not do what was asked. The message is written
    for the person (problems.py's house style); libconcord's own words, its error code
    and the operation are kept apart in `details`, `code` and `operation`. `fault`
    marks one that is Afterglow's doing, so the interface offers a problem report."""

    def __init__(self, message: str = "", *, code: int | None = None,
                 operation: str | None = None, details: str = "", fault: bool = False):
        super().__init__(message)
        self.code, self.operation = code, operation
        self.details, self.fault = details, fault


class Cancelled(RemoteError):
    """The person stopped the wait for a remote that had not answered yet."""


class UnconfirmedRemote(RemoteError):
    """The file is for this model of remote, but this remote differs from every one of
    the model Afterglow knows in its board revision or flash chip - a Harmony 900 on
    board 0.0, where Logitech's own files say 0.1, wrote and ran fine. Nothing is written
    until the person says so: ``cautions`` says what differs."""

    def __init__(self, message: str, cautions: list[str]):
        super().__init__(message)
        self.cautions = cautions


class OtherRemote(UnconfirmedRemote):
    """The file does not look made for the attached remote at all: its arch, skin or
    software type differs, or the remote would not say. Still the person's call - a file
    can be right where Afterglow's records are wrong, and the Harmony 900's Safe Mode
    survives any configuration - but asked far more plainly, and accepted only by
    ``accept_mismatched``: a yes to an unconfirmed revision is not a yes to this."""


class UnknownSkin(UnconfirmedRemote):
    """The remote reports a skin no profile of Afterglow's has, and otherwise agrees with
    the file: most likely the same remote sold under a number nobody has told Afterglow
    about (Logitech gave one remote several). Asked as such, and accepted by
    ``accept_unknown_skin`` - or ``accept_mismatched``, which covers it. A skin another
    profile claims is that other remote: OtherRemote."""


# What an unconfirmed revision of a remote differs by: its board and its flash chip. A
# different arch, skin or software type looks like another remote: OtherRemote - unless
# the skin is one no profile knows, UnknownSkin.
CAUTION_FIELDS = ("board", "flash")


LC_FILE_TYPE_CONFIGURATION = 2
# libconcord's "The configuration present on the remote is invalid": the remote answered and
# said who it is, but its configuration area does not start with its model's cookie - an
# interrupted or a bad write, or none yet. Concordance itself only warns about it, since a
# remote in that state is exactly the one that needs a configuration written.
LC_ERROR = 1
# what was read back after a write is not what was sent
LC_ERROR_VERIFY = 7
LC_ERROR_UNSUPP = 15
LC_ERROR_INVALID_CONFIG = 16
# A learn that heard nothing in the remote's own ten seconds. Builds before the fork's
# cddd810 reported a 900/1100's timeout as invalid data instead.
LC_ERROR_IR_TIMEOUT = 18
NOTHING_LEARNED = wording.TEXT["remote.nothing_learned"]
# lc_cancel() stopped get_identity while it waited for the remote (newer builds only).
LC_ERROR_CANCELLED = 19
# update_configuration found the configuration larger than the remote's configuration
# area and refused it before sending anything (fork builds from config-size-stop on).
LC_ERROR_CONFIG_TOO_LARGE = 20
CONFIG_TOO_LARGE = wording.TEXT["write.too_large"]
# Some remotes - a Monster AV-100 (an 880, skin 37) so far - take requests only in the
# moment after they are plugged in, and ignore everything after. Logitech's client never
# sees that: it asks the moment Windows reports the remote. So when a remote does not
# answer, the person is asked to plug it in again, and the remote asked the moment it is
# back. (Resetting its USB connection from software was tried and did not wake it.)
REPLUG_HINT_AFTER_S = 5
REPLUG_WAIT_S = 180
REPLUG_HINT = later("The remote has not answered yet. Still trying...")
REPLUG_ASK = later("The remote did not answer. Some remotes only listen for a moment after "
                   "they are plugged in: unplug it and plug it back in, and Afterglow will "
                   "connect as soon as it appears.")
REPLUG_BACK = later("The remote was unplugged. Plug it back in, and Afterglow will connect as "
                    "soon as it appears.")
# said again while Afterglow waits, with the time left
REPLUG_REMIND_EVERY_S = 30
REPLUG_REMIND_UNPLUG = later(
    "Still waiting: unplug the remote and plug it back in ({left} left).")
REPLUG_REMIND_PLUG = later("Still waiting: plug the remote back in ({left} left).")
REPLUG_TIMED_OUT = later("The remote was not plugged back in within {minutes} minutes. Nothing "
                         "was changed. Try again when it is plugged in.")
# Nothing at all on USB when the session begins: a remote that dropped off after its last
# restart, a sleeping one, a loose cable. People clicked again and again, each try failing
# within a second; this waits for it to appear instead, the same way and as long.
PLUG_IN_ASK = later("No remote found. Plug it in, or unplug it and plug it back in if it is "
                    "already connected - Afterglow will connect as soon as it appears.")
PLUG_IN_REMIND = later("Still waiting: plug the remote in ({left} left).")
PLUG_IN_TIMED_OUT = later(
    "No remote was plugged in within {minutes} minutes. Nothing was changed.")
# How often to try connecting outright while nothing is seen on HID: a 900, 1000 or 1100
# is not a HID device, and only a connection attempt finds it. Not more often - on
# Windows each attempt takes a second, a second in which a remote plugged in is not seen.
PLUG_IN_RETRY_S = 5
LC_ERROR_CONNECT = 11
IDENTITY_FIELDS = ("arch", "skin", "flash", "board", "software_type")


def _in_safe_mode(identity: dict) -> bool:
    """Whether the remote is a known one, running its Safe Mode image."""
    from . import remotes
    try:
        profiles = remotes.load_all()
    except (OSError, ValueError):
        return False
    return any(p.in_safe_mode(identity) and p.matches(identity) for p in profiles)


def _usb_of(identity: dict) -> dict:
    """The profile's `usb` for a remote with this skin, whatever its board: what a write
    or a read has to know of its firmware's USB side."""
    from . import remotes
    try:
        return next((p.usb for p in remotes.load_all() if identity.get("skin") in p.skins), {})
    except (OSError, ValueError):
        return {}


def file_mismatches(path, identity: dict) -> list[str]:
    """How the configuration file at `path` was made for a remote other than `identity`:
    for the log and a message's details, so always in English.

    Only the file's own header is compared, so this works for any remote libconcord can
    write, with or without an Afterglow profile. Empty when they agree. The comparison
    is `prewrite.differences`, under Flash a Configuration File's policy.
    """
    from . import prewrite
    plan = prewrite.read(path)
    if plan.not_a_configuration is not None:
        return ["it is not a Harmony configuration file"]
    return [f"it does not say which {FIELD_WORDS.get(d.field, d.field)} it is for"
            if d.file is None else
            f"{FIELD_WORDS.get(d.field, d.field)}: the file is for {_field_value(d.field, d.file)}"
            f", the remote is {_field_value(d.field, d.remote)}"
            for d in prewrite.differences(plan, identity, prewrite.FLASH_FILE)]


def file_made_for(path, identity: dict) -> str | None:
    """The other model the file at `path` is for ("a Harmony 900"), when its model
    number is not this remote's; None when only the version differs."""
    from . import prewrite
    plan = prewrite.read(path)
    if plan.not_a_configuration is not None:
        return None
    for d in prewrite.differences(plan, identity, prewrite.FLASH_FILE):
        if d.field == "skin" and d.file is not None:
            # tr: both are put into "... is a configuration for a Harmony 900, not for this ..."
            name = _model_of(d.file)
            return tr("a {model}", model=name) if name else \
                tr("a remote with Logitech model number {number}", number=d.file)
    return None


# an identity field as the person knows it
FIELD_WORDS = {"skin": "model", "arch": "remote family", "board": "circuit board version",
               "flash": "memory chip", "software_type": "software type"}


def _field_value(field, value) -> str:
    """A model number as the model's name, where Logitech's catalogue names it."""
    if field == "skin" and value is not None:
        name = _model_of(value)
        if name:
            return f"a {name}"
    return str(value)


def _model_of(skin) -> str | None:
    """The name Logitech's catalogue has for a model number."""
    from . import remotes
    name = (remotes.models().get(str(skin)) or {}).get("model")
    return str(name) if name and not str(name).isdigit() else None


# Every way of reaching the remote fails the same way and has the same answer, so they
# say the same thing. It lives here because USB is the transport underneath all of them -
# the network channel in `hao` and the shell in `remote_shell` only exist while the remote
# is plugged in - and because this module depends on neither of those, so they can import
# it without a cycle.
NOT_CONNECTED_ADVICE = wording.TEXT["remote.not_found_advice"]

# Where a driver is needed, a remote that never connects is nearly always a missing one -
# three people stuck on the same first step said so. Kept apart from the general advice,
# which `hao` and `remote_shell` share on Linux too.
DRIVER_ADVICE = later(
    "If it never connects: this computer needs Logitech's Harmony Remote Software 7.x "
    "installed, for its USB driver (Help > Connecting a Remote says where to get it).")


WINUSB_ADVICE = later(
    "If it never connects: Settings > Remote connection shows how the remote is connected "
    "and turns on direct access.")


def connection_advice() -> str:
    """What to try when the remote cannot be reached, for this platform."""
    if needs_driver():
        return f"{translated(NOT_CONNECTED_ADVICE)}\n\n{translated(DRIVER_ADVICE)}"
    if sys.platform == "win32" and _usbnet_remote_off_winusb():
        return f"{translated(NOT_CONNECTED_ADVICE)}\n\n{translated(WINUSB_ADVICE)}"
    return translated(NOT_CONNECTED_ADVICE)


# libconcord's codes that say what went wrong, beyond the operation it happened in
LC_ERROR_INVALID_DATA_FROM_REMOTE = 2
LC_ERROR_OS = 12
LC_ERROR_OS_NET = 13
LC_ERROR_IR_OVERFLOW = 17


def said_for(code: int, operation: str, file=None) -> tuple[str, bool]:
    """What libconcord's `code` during `operation` means for the person, and whether it
    is Afterglow's fault: the cable, a replug, another program holding the remote, a
    remote in the wrong mode. `operation` is one of connect, identify, read, write,
    write_unstarted (a write that stopped before the remote's flash was touched),
    learn_mode, learn, parse (libconcord reading a file Afterglow staged for a write)
    and save (libconcord writing what it read to a staged file).

    libconcord's own sentences ("Error connecting or finding the remote", with a NOTE of
    hard-wrapped advice; "Unknown error") say which call failed, not what to do; they go
    to the log, in RemoteError.details."""
    name = f"'{Path(file).name}'" if file else tr("The file")
    if operation == "write":
        return wording.say("remote.write_stopped"), False
    if operation == "write_unstarted":       # before the flash was touched (concord stages)
        return wording.say("remote.write_unstarted"), False
    if operation in ("parse", "save"):
        return wording.say("remote.file_not_taken", file=name), True
    if code == LC_ERROR_CONNECT:
        return (f"{wording.say('remote.not_found')}\n\n{connection_advice()}", False)
    if code in (LC_ERROR_OS, LC_ERROR_OS_NET) and operation in ("connect", "identify"):
        return wording.say("remote.held"), False
    if code == LC_ERROR_UNSUPP:
        return wording.say("remote.refused"), False
    if operation == "learn":
        if code == LC_ERROR_INVALID_DATA_FROM_REMOTE:
            return wording.say("remote.learn_garbled"), False
        if code == LC_ERROR_IR_OVERFLOW:
            return wording.say("remote.learn_too_long"), False
        if code == LC_ERROR_IR_TIMEOUT:
            return wording.say("remote.nothing_learned"), False
    if operation in ("learn", "learn_mode"):
        return wording.say("remote.learn_stopped"), False
    if operation == "read":
        return wording.say("remote.read_stopped"), False
    if operation == "connect":
        return (f"{wording.say('remote.not_found')}\n\n{connection_advice()}", False)
    return wording.say("remote.no_answer"), False


def _usbnet_remote_off_winusb() -> bool:
    """Whether direct access is the answer: a 900/1000/1100 is plugged in and is not on
    WinUSB yet. A HID remote - a 600/650/665/700 or a One - uses Windows' own HID driver
    and has no direct access to turn on, so for it the hint only sends people looking
    for a switch that does not apply. If the plugged-in devices cannot be listed, the
    hint stays, as before."""
    try:
        from . import windows_driver
        return windows_driver.needs_switch()
    except Exception:                                              # noqa: BLE001
        return True


def _bundled_candidates():
    """Every libconcord a frozen build carries, by full path.

    `ctypes.CDLL("libconcord.so.6")` asks the *system* loader, which knows nothing about
    a PyInstaller archive, so a bundled copy would sit unused beside the executable while
    the application reported the library missing.

    Found by **pattern, not by exact name**. `LIBRARY_NAMES` lists the names a library is
    installed under, and a bundler does not have to use any of them: given
    `libconcord.so.6.0.0` PyInstaller renamed it to the SONAME `libconcord.so.6` on one
    machine and kept the full version on a CI runner, so matching the list exactly found
    it in one place and not the other - a bundle that carried the library and reported it
    missing.
    """
    bundled = getattr(sys, "_MEIPASS", None)
    if not bundled:
        return []
    root = Path(bundled)
    found = []
    for pattern in ("libconcord*.so*", "libconcord*.dylib", "*concord*.dll"):
        found.extend(sorted(root.glob(pattern)))
    return found


# Why each attempt to load the library failed, most recent run only. A bundled library
# that will not load is indistinguishable from one that was never bundled unless the
# loader records which it was - typically a missing dependency such as `libzip` or
# `libhidapi-0` beside the DLL.
LOAD_ERRORS: list[str] = []


def _load():
    LOAD_ERRORS.clear()
    # A particular build, such as Afterglow's own when running from source on a system
    # that also has upstream Concordance installed: by name the loader picks that one.
    chosen = os.environ.get("AFTERGLOW_LIBCONCORD")
    if chosen:
        try:
            return ctypes.CDLL(str(Path(chosen).expanduser()))
        except OSError as exc:
            raise NotAvailable(f"AFTERGLOW_LIBCONCORD could not be loaded: {exc}") from exc
    for candidate in _bundled_candidates():
        try:
            return ctypes.CDLL(str(candidate))
        except OSError as exc:
            # inside a bundle PyInstaller's ctypes hook raises its own "Failed to load
            # dynlib" from the loader's error, which is the one that names what is missing
            LOAD_ERRORS.append(f"{candidate}: {exc.__cause__ or exc}")
            continue
    for name in LIBRARY_NAMES:
        try:
            return ctypes.CDLL(name)
        except OSError:
            continue
    # Last resort, and deliberately defensive. `find_library` shells out and consults the
    # platform's own machinery - on Windows that reaches `shutil.which`, which calls into
    # `_winapi`. Anything it raises is an environment quirk, not an answer about whether
    # the library is present, and it must not become an unhandled error inside what is
    # only a probe: CI reached this line (no libconcord installed) with `sys.platform`
    # faked to win32 and got `'NoneType' object has no attribute
    # 'NeedCurrentDirectoryForExePath'` out of the standard library.
    try:
        found = ctypes.util.find_library("concord")
    except Exception:                                              # noqa: BLE001
        found = None
    if found:
        try:
            return ctypes.CDLL(found)
        except OSError:
            pass
    # Afterglow's own copy was there and the loader refused it: that is not "not found",
    # and saying so sent people looking for a library they had. The loader's own words
    # name what is missing - typically one of its dependencies the system lacks.
    if LOAD_ERRORS:
        reason = LOAD_ERRORS[-1].split(": ", 1)[-1]
        missing = re.search(r"([\w.+-]+\.(?:so[\w.]*|dylib|dll)): cannot open shared object",
                            reason)
        needs = (f"it needs {missing.group(1)}, which this system does not have"
                 if missing else reason)
        error = NotAvailable(wording.say("remote.connection_missing"))
        error.details = f"Afterglow's own libconcord could not be loaded: {needs}"
        error.fault = True
        raise error
    install = {
        # tr: these are put into "It comes with Concordance (...); {install}."
        "linux": tr("build and install that, then run ldconfig"),
        "darwin": tr("on macOS it has to be Afterglow's own build, from "
                     "github.com/harmonic-afterglow/concordance (branch usbnet-link; see "
                     "its INSTALL.mac) - the macOS download already includes it"),
        "win32": tr("build it with MinGW (see its INSTALL.windows) and put libconcord-6.dll "
                    "somewhere on PATH"),
    }.get(sys.platform) or tr("build and install it for this platform")
    if getattr(sys, "frozen", False):
        # a packaged Afterglow carries its own: not finding it is a broken install
        error = NotAvailable(wording.say("remote.connection_missing"))
        error.details, error.fault = "libconcord was not found in the package", True
        raise error
    raise NotAvailable(
        tr("Afterglow cannot reach the remote: libconcord, which it talks to the remote "
           "through, is not installed. It comes with Concordance "
           "(github.com/jaymzh/concordance); {install}. Building and exporting still work "
           "without it.", install=install))


# Whether anyone has actually reached a remote from this platform.
#
# The USB side is the hard part, and it is not libconcord's doing. The remote enumerates
# as a USB network adapter and then *waits for a DHCP server* to lease it 169.254.1.2.
# Logitech's Windows driver provides that server. Nothing in this project, and nothing in
# Concordance either, automates it outside Linux - Concordance's own helper
# (`start_concordance_dhcpd.sh`) is bash, dnsmasq, nmcli and udev.
#
# So this is deliberately not phrased as "supported/unsupported". Authoring, building,
# importing and the whole format layer are portable and covered by CI on all three
# platforms. Only the part that touches hardware is Linux-tested, and saying otherwise
# to someone about to write to a remote that has no vendor recovery would be dishonest.
# Platforms where a driver has to be installed before a remote can be reached, whether or
# not the path is proven. Kept apart from `LINK_SUPPORT` because the two answer different
# questions: that one says whether anyone has done it, this one says whether something
# must be installed first - with *upstream* libconcord, which only knows the network
# path: then both need Logitech's software for its driver. Afterglow's own libconcord
# needs neither (see `needs_driver`).
NEEDS_DRIVER = frozenset({"win32", "darwin"})

# Afterglow's own libconcord (github.com/harmonic-afterglow/concordance, branch
# usbnet-link) reaches the 900/1000/1100 over USB itself: no network driver, no DHCP
# server, no root. It is the only way in on macOS, where Logitech's last driver (the
# MUSBLAN DriverKit extension in 7.9.0) crashes on macOS 13. Recognised by the function
# it exports - the C++ name, as GCC and Clang both mangle it.
USB_LINK_SYMBOL = "_Z15UsbNetLink_Openj"


def has_usb_link() -> bool:
    """Whether the libconcord in use reaches usbnet remotes over USB by itself."""
    try:
        return hasattr(_load(), USB_LINK_SYMBOL)
    except Exception:                                              # noqa: BLE001
        return False


LINK_SUPPORT = {
    # No instruction to run anything: Afterglow sets the USB link up itself now,
    # and telling somebody to run a script we already ran is how a fixed problem keeps
    # looking like an unfixed one.
    "linux": ("tested", later(
              "The remote waits for a DHCP lease before it will answer, which Afterglow "
              "arranges - see Settings > Remote connection.")),
    "darwin": ("untested", later(
               "Reaching the remote from macOS needs Afterglow's own libconcord, which "
               "the macOS download includes; Logitech's driver crashes on macOS 13 and "
               "later. Use the macOS download from Afterglow's releases page; running "
               "from source, point AFTERGLOW_LIBCONCORD at Afterglow's own build of "
               "libconcord. Authoring and building configurations work normally.")),
    "win32": ("tested", later(
              "Install Logitech's old Harmony Remote Software 7.8 first: this libconcord "
              "needs its driver to reach the remote. Help > Connecting a Remote has the "
              "steps and a button to get it. Afterglow's own Windows download needs no "
              "Logitech software. Confirmed working on Windows 10 and Windows 11.")),
}


# With Afterglow's libconcord, macOS needs nothing installed: proven on macOS 13
# Ventura with a Harmony 900 (identity, dumps, a reset and a config write).
DARWIN_USB_LINK = later("Afterglow reaches the remote over USB itself, so no driver or other "
                        "software is needed. Tested on macOS 13 Ventura.")


WINDOWS_USB_LINK = later("Afterglow reaches the remote with direct access, over USB through a "
                         "driver that comes with Windows: no Logitech software is needed. The "
                         "first time a remote is connected, Afterglow offers to turn it on, "
                         "which asks for administrator permission once.")


LINUX_USB_LINK = later("Afterglow reaches the remote with direct access, over USB, with no "
                       "network setup. Settings > Remote connection turns it on, which asks "
                       "for your password once.")


def link_support() -> tuple[str, str]:
    """`("tested"|"untested", explanation)` for reaching a remote on this platform.

    `{helper}` is filled in here rather than in the table above, because resolving it
    materialises the script beside the user's files - a side effect that has no business
    running at import time, and would run on every import of this module.
    """
    if sys.platform == "darwin" and has_usb_link():
        return "tested", translated(DARWIN_USB_LINK)
    if sys.platform == "win32" and has_usb_link():
        return "tested", translated(WINDOWS_USB_LINK)
    if sys.platform.startswith("linux") and has_usb_link():
        return "tested", translated(LINUX_USB_LINK)
    status, explanation = LINK_SUPPORT.get(
        sys.platform,
        ("untested", later("This platform has never been tried against a remote. Authoring "
                           "and building work normally.")))
    return status, translated(explanation)


def available() -> bool:
    """Is the library present? Used to grey out what cannot work."""
    try:
        _load()
        return True
    except NotAvailable:
        return False


class _LibraryThread:
    """The library's functions, each called on the one thread libconcord runs on.

    A thread that stays: hidapi schedules its device manager on the run loop of the
    thread that called `hid_init`, and libconcord calls that once per process. It stays
    until the process is gone, too - a daemon, so interpreter shutdown does not stop it:
    libconcord releases hidapi from a C `atexit` handler, after Python has finished, and
    that unschedules from the same run loop. Calls from the thread itself - a progress
    callback reaching back in - go straight through.
    """

    NAME = "libconcord"
    _queue = None
    _lock = threading.Lock()

    def __init__(self, lib, calls: CallLog | None = None):
        self._lib = lib
        self._calls = calls

    def __getattr__(self, name):
        function = getattr(self._lib, name)
        if not callable(function):
            return function
        calls = self._calls
        if calls is None or name in ("lc_get_trace", "lc_clear_trace"):
            return lambda *args: self.call(function, *args)

        def logged(*args):
            try:
                result = self.call(function, *args)
            except BaseException as exc:
                calls.add(name, args, error=exc)
                raise
            calls.add(name, args, result)
            return result
        return logged

    @classmethod
    def _serve(cls, jobs):
        while True:
            future, function, args = jobs.get()
            try:
                future.set_result(function(*args))
            except BaseException as exc:                           # noqa: BLE001
                future.set_exception(exc)

    @classmethod
    def call(cls, function, *args):
        if threading.current_thread().name == cls.NAME:
            return function(*args)
        with cls._lock:
            if cls._queue is None:
                cls._queue = queue.SimpleQueue()
                threading.Thread(target=cls._serve, args=(cls._queue,), name=cls.NAME,
                                 daemon=True).start()
        future = Future()
        cls._queue.put((future, function, args))
        return future.result()


class Remote:
    """A connected remote. Use as a context manager; every call may raise RemoteError.

        with Remote() as remote:
            print(remote.identity())
            data = remote.read_config()
    """

    # Set per instance in __init__; here so that an instance made without it has them.
    _direct = None
    cancelled = False
    on_identified = None
    on_wait = None
    # Set by a write that finished and could not be read back to check it.
    last_write_unchecked = False
    # From identity(): the profile's `usb`, and whether what the remote answers to a read
    # means nothing in the mode it is in.
    _usb: dict = {}
    _unread = False

    def __init__(self):
        self.lib = _load()
        self._bind()
        # lc_cancel is called straight on the library, from whichever thread asks: on
        # the library's own thread it would wait behind the call it is meant to stop.
        self._direct = self.lib
        self.calls = CallLog()
        self.lib = _LibraryThread(self.lib, self.calls)
        self._open = False
        self.cancelled = False
        # Called once the remote has said who it is, when nothing is left to cancel.
        self.on_identified = None
        # Called with what to tell the person while waiting for the remote. Without it
        # nothing waits for a remote to be plugged in again.
        self.on_wait = None
        # Set by restart(): libconcord's message when the remote was not seen coming
        # back. Not an error - see restart() - but worth showing once.
        self.last_restart_error = None
        # Set by a write whose last step, setting the remote's clock, failed after the
        # configuration was written. Not an error either.
        self.last_clock_error = None

    # plumbing
    def _bind(self):
        lib = self.lib
        for name, restype, argtypes in (
            ("init_concord", ctypes.c_int, []),
            ("deinit_concord", ctypes.c_int, []),
            ("lc_strerror", ctypes.c_char_p, [ctypes.c_int]),
            ("get_mfg", ctypes.c_char_p, []),
            ("get_model", ctypes.c_char_p, []),
            ("get_codename", ctypes.c_char_p, []),
            ("get_skin", ctypes.c_int, []),
            ("get_arch", ctypes.c_int, []),
            ("get_fw_ver_maj", ctypes.c_int, []),
            ("get_fw_ver_min", ctypes.c_int, []),
            ("get_fw_type", ctypes.c_int, []),
            ("get_hw_ver_maj", ctypes.c_int, []),
            ("get_hw_ver_min", ctypes.c_int, []),
            ("get_hw_ver_mic", ctypes.c_int, []),
            ("get_flash_mfg", ctypes.c_int, []),
            ("get_flash_id", ctypes.c_int, []),
            ("get_config_bytes_used", ctypes.c_int, []),
            ("get_config_bytes_total", ctypes.c_int, []),
            ("is_config_dump_supported", ctypes.c_int, []),
            ("is_config_update_supported", ctypes.c_int, []),
            ("get_identity", ctypes.c_int, [LC_CALLBACK, ctypes.c_void_p]),
            ("reset_remote", ctypes.c_int, [LC_CALLBACK, ctypes.c_void_p]),
            ("read_and_parse_file", ctypes.c_int,
             [ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)]),
            ("delete_opfile_obj", None, []),
            ("update_configuration", ctypes.c_int,
             [LC_CALLBACK, ctypes.c_void_p, ctypes.c_int]),
            ("read_config_from_remote", ctypes.c_int,
             [ctypes.POINTER(ctypes.POINTER(ctypes.c_uint8)),
              ctypes.POINTER(ctypes.c_uint32), LC_CALLBACK, ctypes.c_void_p]),
            ("delete_blob", None, [ctypes.POINTER(ctypes.c_uint8)]),
            ("write_config_to_file", ctypes.c_int,
             [ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint32, ctypes.c_char_p,
              ctypes.c_int]),
            ("learn_from_remote", ctypes.c_int,
             [ctypes.POINTER(ctypes.c_uint32),
              ctypes.POINTER(ctypes.POINTER(ctypes.c_uint32)),
              ctypes.POINTER(ctypes.c_uint32), LC_CALLBACK, ctypes.c_void_p]),
            ("delete_ir_signal", None, [ctypes.POINTER(ctypes.c_uint32)]),
            ("lc_get_trace", ctypes.c_char_p, []),
            ("lc_clear_trace", None, []),
            ("lc_cancel", None, [ctypes.c_int]),
            ("lc_remote_present", ctypes.c_int, []),
        ):
            function = getattr(lib, name, None)
            if function is None:
                continue                      # older builds lack the newer calls
            function.restype = restype
            function.argtypes = argtypes
        # H900 learning modes arrived late; treat them as optional.
        self.has_learning_modes = hasattr(lib, "set_learning_mode")
        if self.has_learning_modes:
            lib.set_learning_mode.restype = ctypes.c_int
            lib.set_learning_mode.argtypes = [ctypes.c_int, ctypes.c_uint32]
        self.can_learn = hasattr(lib, "learn_from_remote")

    @property
    def can_cancel(self) -> bool:
        """Whether this libconcord can stop waiting for a remote (`lc_cancel`)."""
        return hasattr(self._direct, "lc_cancel")

    def cancel(self):
        """Stop waiting for a remote that has not answered. Safe from any thread."""
        self.cancelled = True
        if self.can_cancel:
            self._direct.lc_cancel(1)

    def _check(self, err, operation, file=None):
        """Raise a RemoteError for libconcord's `err` during `operation` (a key of
        `said_for`), said for the person; libconcord's own words go to `details`."""
        if err:
            message = self.lib.lc_strerror(err)
            words = message.decode(errors="replace") if message else ""
            text, fault = said_for(err, operation, file)
            raise RemoteError(text, code=err, operation=operation, fault=fault,
                              details=f"libconcord, {operation}: {words or 'no message'} "
                                      f"(error {err})")

    def _callback(self, on_progress):
        """Wrap a `(stage_text, current, total) -> None` in libconcord's signature."""
        self._last_stage = None
        self._planned_stages = ()
        self._saw_verify = False

        def relay(stage, count, current, total, kind, _arg, stages):
            # the stage reached, so an error after the write can be told from one in it
            self._last_stage = stage
            if stage == STAGE_VERIFY_CONFIG:
                self._saw_verify = True
            if stage == STAGE_NUM_STAGES and stages:
                self._planned_stages = tuple(stages[i] for i in range(count))
            if on_progress is None:
                return
            text = translated(STAGES[stage]) if stage in STAGES else \
                tr("stage {number}", number=stage)
            if stage == STAGE_GET_IDENTITY:
                if kind == COUNTER_BYTES:
                    text = translated(MEASURING)
                else:
                    current = total = 0
            try:
                on_progress(text, current, total)
            except Exception:                 # a failing UI must not abort a flash
                pass
        holder = LC_CALLBACK(relay)
        self._keep_alive = holder             # ctypes will not keep this for us
        return holder

    # lifetime
    def _trace(self, function):
        """Call libconcord's trace function `function`, if this build has it."""
        call = getattr(self.lib, function, None)
        return call() if call is not None else None

    def _log_trace(self, outcome):
        """Put what libconcord did this session in the log, as it ended: Afterglow's
        calls into it, then its own trace."""
        calls = getattr(self, "calls", None)
        if calls is not None and calls.lines:
            TRACE_LOG.info("libconcord calls, %s:\n%s", outcome,
                           "\n".join(f"    {line}" for line in calls.text().split("\n")))
            self.calls = CallLog()
            if isinstance(self.lib, _LibraryThread):
                self.lib._calls = self.calls
        text = self._trace("lc_get_trace")
        if not text:
            return
        lines = text.decode(errors="replace").rstrip("\n")
        if len(lines) > TRACE_LIMIT:
            lines = "...\n" + lines[-TRACE_LIMIT:].split("\n", 1)[-1]
        TRACE_LOG.info("libconcord, %s:\n%s", outcome,
                       "\n".join(f"    {line}" for line in lines.split("\n")))
        self._trace("lc_clear_trace")

    def __enter__(self):
        # What is logged when the session ends is this session's, not the last one's.
        self._trace("lc_clear_trace")
        if self.can_cancel:
            self.lib.lc_cancel(0)
            if self.cancelled:                # asked for before the session began
                self._direct.lc_cancel(1)
        try:
            self._check(self._connect(), "connect")
        except RemoteError:
            self._log_trace("could not connect")
            # libconcord says "Error connecting or finding the remote", which reads as
            # "this remote is not supported" when the usual cause is that it is supported
            # and simply is not ready yet. A Harmony enumerates on USB in stages and only
            # answers once the last one is up, so an attempt made a second after plugging
            # in fails against hardware that is sitting right there working.
            #
            # Not a Windows problem, though it is worst there: the driver binds the
            # interface after enumeration, adding a delay on top of the remote's own.
            # Nothing here can wait for it - libconcord has already given up - so the
            # honest thing is to say what the state probably is and what ends it.
            raise
        self._open = True
        return self

    def __exit__(self, kind=None, *_exc):
        if self._open:
            self.lib.deinit_concord()
            self._open = False
        self._log_trace("session failed" if kind else "session")

    def _replug_pause(self, deadline, reminder, timed_out=None):
        if self.cancelled:
            raise Cancelled(tr("Cancelled."))
        now = time.monotonic()
        if now > deadline:
            raise RemoteError(timed_out or translated(
                REPLUG_TIMED_OUT, minutes=REPLUG_WAIT_S // 60), code=LC_ERROR_CONNECT, operation="connect")
        if now >= self._next_reminder:
            self._next_reminder = now + REPLUG_REMIND_EVERY_S
            left = round(deadline - now)
            self.on_wait(translated(reminder, left=f"{left // 60}:{left % 60:02d}"))
        time.sleep(0.2)

    def _close(self):
        if self._open:
            self.lib.deinit_concord()
            self._open = False

    def _start_wait(self, ask):
        """Tell the person what to do, and when the wait for it ends."""
        self.on_wait(translated(ask))
        now = time.monotonic()
        self._next_reminder = now + REPLUG_REMIND_EVERY_S
        return now + REPLUG_WAIT_S

    def _connect_when_plugged_in(self, deadline, reminder, timed_out=None,
                                 retry=False) -> int:
        """Wait for a remote to appear on USB and connect the moment it does: some remotes
        listen only then. With `retry`, also try to connect every PLUG_IN_RETRY_S, for a
        remote that is not a HID device and so is never seen appearing. Returns
        init_concord's answer once it is something other than "no remote"."""
        next_try = time.monotonic() + PLUG_IN_RETRY_S
        was_present = False
        while True:
            # the moment it appears; one that is there and will not open, every few seconds
            present = bool(self.lib.lc_remote_present())
            if (present and not was_present) or (retry and time.monotonic() >= next_try):
                err = self.lib.init_concord()
                if err != LC_ERROR_CONNECT or not retry:
                    return err
                next_try = time.monotonic() + PLUG_IN_RETRY_S
            was_present = present
            self._replug_pause(deadline, reminder, timed_out)

    def _usbnet_remote_seen(self) -> bool:
        """Whether the last connection attempt came across a 900, 1000 or 1100 on USB.
        lc_remote_present sees HID remotes only; for these, libconcord's own trace is
        the word - it names the usbnet remote whenever it finds one, connected or not."""
        trace = self._trace("lc_get_trace") or b""
        return b"usbnet remote" in trace

    def _may_wait_for_plug_in(self) -> bool:
        """Whether a failed connection is worth waiting out: someone to tell, nothing on
        USB, and a libconcord that tells HID remotes appearing (lc_remote_present) and
        reaches the usbnet ones by itself (USB_LINK_SYMBOL) - without it, a 900 still
        bringing its network link up looks exactly like no remote at all."""
        return (self.on_wait is not None and not self.cancelled
                and hasattr(self._direct, "lc_remote_present")
                and hasattr(self._direct, USB_LINK_SYMBOL)
                and not self.lib.lc_remote_present()
                and not self._usbnet_remote_seen())

    def _connect(self) -> int:
        """Connect; with nothing plugged in, wait for a remote to be plugged in."""
        err = self.lib.init_concord()
        if err == LC_ERROR_CONNECT and self._may_wait_for_plug_in():
            deadline = self._start_wait(PLUG_IN_ASK)
            timed_out = (translated(PLUG_IN_TIMED_OUT, minutes=REPLUG_WAIT_S // 60)
                         + f"\n\n{connection_advice()}")
            err = self._connect_when_plugged_in(deadline, PLUG_IN_REMIND, timed_out,
                                                retry=True)
        return err

    def _identity_after_replug(self, callback, err) -> int:
        """The remote did not answer: wait for the person to plug it in again and ask the
        moment it is back. `err` is how the first attempt ended."""
        unplugged = err == LC_ERROR_CONNECT   # pulled out while libconcord waited
        deadline = self._start_wait(REPLUG_BACK if unplugged else REPLUG_ASK)
        self._close()
        if not unplugged:
            while self.lib.lc_remote_present():
                self._replug_pause(deadline, REPLUG_REMIND_UNPLUG)
        # no retries: these are HID remotes, and the moment one is back is when it listens
        self._check(self._connect_when_plugged_in(deadline, REPLUG_REMIND_PLUG),
                    "connect")
        self._open = True
        return self.lib.get_identity(callback, None)

    # reading
    def identity(self, on_progress=None) -> dict:
        """Who is attached. Also the connectivity test - it talks to the remote.

        A remote whose configuration is damaged or missing is still identified, with
        ``config_valid`` False: it cannot be read or backed up, but it can and should be
        written (``concordance`` does the same, with a warning)."""
        callback = self._callback(on_progress)
        # Only for a remote on HID: the USB network remotes (900, 1000, 1100) are slow to
        # answer for reasons of their own, and lc_remote_present does not see them.
        waiting = (self.on_wait is not None and hasattr(self._direct, "lc_remote_present")
                   and bool(self.lib.lc_remote_present()))
        hint = threading.Timer(REPLUG_HINT_AFTER_S, self.on_wait,
                               (translated(REPLUG_HINT),))
        if waiting:
            hint.daemon = True
            hint.start()
        try:
            err = self.lib.get_identity(callback, None)
        finally:
            hint.cancel()
        if err not in (0, LC_ERROR_INVALID_CONFIG, LC_ERROR_CANCELLED) and waiting \
                and not self.cancelled:
            err = self._identity_after_replug(callback, err)
        if err == LC_ERROR_CANCELLED or (err and self.cancelled):
            raise Cancelled(tr("Cancelled."))
        if err != LC_ERROR_INVALID_CONFIG:
            self._check(err, "identify")
        if self.on_identified is not None:
            self.on_identified()

        def text(name):
            value = getattr(self.lib, name)()
            return value.decode(errors="replace") if value else ""

        def number(name):
            function = getattr(self.lib, name, None)
            return function() if function is not None else None

        hw = tuple(number(name) for name in (
            "get_hw_ver_maj", "get_hw_ver_min", "get_hw_ver_mic"))
        flash = (number("get_flash_mfg"), number("get_flash_id"))

        identity = {
            "mfg": text("get_mfg"),
            "model": text("get_model"),
            "codename": text("get_codename"),
            "skin": self.lib.get_skin(),
            "arch": self.lib.get_arch(),
            "firmware": f"{self.lib.get_fw_ver_maj()}.{self.lib.get_fw_ver_min()}",
            "software_type": number("get_fw_type"),
            "board": ".".join(str(value) for value in hw)
            if all(value is not None for value in hw) else None,
            "flash": ":".join(f"0x{value:02x}" for value in flash)
            if all(value is not None for value in flash) else None,
            "config_used": self.lib.get_config_bytes_used(),
            "config_total": self.lib.get_config_bytes_total(),
            "can_read": self.lib.is_config_dump_supported() == 0,
            "can_write": self.lib.is_config_update_supported() == 0,
        }
        global LAST_IDENTITY
        LAST_IDENTITY = dict(identity)
        used, total = identity["config_used"], identity["config_total"]
        # a configuration said to end past the end of its area is not one: its cookie
        # survived and the rest did not (a Harmony 650 reported 16,580,406 bytes)
        identity["config_valid"] = (err != LC_ERROR_INVALID_CONFIG
                                    and not (total > 1 and used > total))
        if not identity["config_valid"]:
            identity["config_used"] = 0
        identity["safe_mode"] = _in_safe_mode(identity)
        self._read_as(identity)
        identity["model"] = _model_name(identity)
        return identity

    def _read_as(self, identity: dict) -> None:
        """What the profile's `usb` says of a remote like this one, and that it cannot be
        read where the answers mean nothing."""
        self._usb = _usb_of(identity)
        self._unread = identity["safe_mode"] and self._usb.get("safe_mode_reads") is False
        if self._unread:
            identity["can_read"] = False

    def _read_blob(self, on_progress):
        """`read_config_from_remote`: the blob, to be freed with `delete_blob`, and
        its size."""
        blob = ctypes.POINTER(ctypes.c_uint8)()
        size = ctypes.c_uint32()
        err = self.lib.read_config_from_remote(
            ctypes.byref(blob), ctypes.byref(size), self._callback(on_progress), None)
        if err == LC_ERROR_UNSUPP:
            # "Model or configuration or operation unsupported" says nothing a person
            # can use. What happened: the remote answered, and would not hand over the
            # region a configuration is read from. On a Harmony 1000 that is its
            # firmware's rule, not a fault: its region manager lets only the Z-Wave
            # regions (7 and 10) be read. Logitech's software never read a 1000's
            # configuration back either - it kept it on its servers and only wrote one,
            # to region 4, which the 1000 accepts.
            raise RemoteError(
                tr("This remote does not let its configuration be read back over USB. A "
                   "Harmony 1000's firmware only hands over its Z-Wave regions, and "
                   "Logitech's own software never read a 1000's configuration either. "
                   "Nothing on it was changed."))
        self._check(err, "read")
        return blob, size

    def save_config(self, path, on_progress=None) -> int:
        """Read the configuration off the remote and save it as a `.ezhex`.

        `read_config_from_remote` hands back the **binary blob only** - no envelope.
        `write_config_to_file` is what builds the `<INFORMATION>` header around it, and
        it is what `concordance -c` uses, so the file this writes is the same shape.
        Writing the blob unwrapped produces a file nothing can read back, including
        Afterglow's own importer.
        """
        blob, size = self._read_blob(on_progress)
        try:
            with staged_file("remote.ezhex") as staged:
                self._check(self.lib.write_config_to_file(
                    blob, size.value, native_path(staged), 0), "save", path)
                _place(staged, Path(path))
        finally:
            self.lib.delete_blob(blob)
        return size.value

    def read_config(self, on_progress=None) -> bytes:
        """The raw configuration blob, with no envelope around it.

        Use `save_config()` to write a file - see the note there about the header.
        """
        blob, size = self._read_blob(on_progress)
        try:
            return bytes(bytearray(blob[i] for i in range(size.value)))
        finally:
            self.lib.delete_blob(blob)

    # writing
    def write_config(self, path, on_progress=None, reset=True,
                     accept_unconfirmed=False, accept_unknown_skin=False,
                     accept_mismatched=False) -> None:
        """Flash a `.ezhex` onto the attached remote.

        Stops before a file built for a different model unless ``accept_mismatched``.
        libconcord would likely refuse it too, but not before invalidating flash, and a
        remote whose flash has been invalidated and not rewritten does not boot.
        """
        path = Path(path)
        if not path.is_file():
            raise RemoteError(wording.say("write.built_file_gone", file=f"'{path.name}'"),
                              details=f"no such configuration: {path}", fault=True)

        identity = self.identity()
        if not identity["can_write"]:
            raise RemoteError(wording.say("write.unsupported", model=identity["model"]))
        self._require_writing_on(identity)
        self._verify_intended_for(path, identity, accept_unconfirmed=accept_unconfirmed,
                                  accept_unknown_skin=accept_unknown_skin,
                                  accept_mismatched=accept_mismatched)
        self._apply_config(path, on_progress=on_progress, reset=reset)

    def check_write(self, path, identity: dict, accept_unconfirmed=False,
                    accept_unknown_skin=False, accept_mismatched=False) -> None:
        """What write_config checks before anything is written, on its own: so a backup
        is not taken for a write that then stops to ask."""
        self._require_writing_on(identity)
        self._verify_intended_for(Path(path), identity, accept_unconfirmed=accept_unconfirmed,
                                  accept_unknown_skin=accept_unknown_skin,
                                  accept_mismatched=accept_mismatched)

    def flash_file(self, path, on_progress=None, force=False) -> None:
        """Write any configuration file, such as a backup, as `concordance -C` would.

        Refuses a file made for a different remote unless `force`. Forcing skips only
        that identity check: a file libconcord does not take for a configuration - a
        firmware image, a learned-IR file - is refused whatever, since writing it into
        the configuration region leaves the remote unable to start.
        """
        from . import prewrite
        path = Path(path)
        if not path.is_file():
            raise RemoteError(wording.say("file.gone", file=f"'{path.name}'")
                              + " " + tr("Choose the file again."))
        identity = self.identity()
        if not identity["can_write"]:
            raise RemoteError(wording.say("write.unsupported", model=identity["model"]))
        self._require_writing_on(identity)
        if not force:
            try:
                problems = file_mismatches(path, identity)
                other = file_made_for(path, identity) if problems else None
            except prewrite.Refused as exc:
                raise RemoteError(str(exc), details=exc.details) from exc
            if problems:
                # the model by name in the text; the fields and their raw values in the
                # details, for whoever reads the log
                model = identity.get("model") or tr("remote")
                if "it is not a Harmony configuration file" in problems:
                    text = wording.say("write.not_configuration", file=f"'{path.name}'")
                elif other:
                    text = wording.say("write.other_model", file=f"'{path.name}'",
                                       other=other, model=model)
                else:
                    text = wording.say("write.other_version", file=f"'{path.name}'",
                                       model=model)
                raise RemoteError(text, details="; ".join(problems))
        self._apply_config(path, on_progress=on_progress)

    def _authorize_experimental_config(self, path, expected_identity: dict, *,
                                       allow_safe_mode: bool = False) -> None:
        """Repeat every read-only first-write check on the current connection.

        Recovery capture, artifact validation, change review and confirmation live in
        ``afterglow.first_write``. It calls this before durably recording that a write is
        about to start, so a missing remote or identity mismatch cannot leave an
        ambiguous report despite no write having been attempted.

        ``allow_safe_mode`` is for putting the remote's own configuration back: a remote
        that does not start what was written is reached in Safe Mode, whose skin and
        firmware may be its boot block's and not the remote's (the 688 family). There the
        chips and the board are compared, and the skin as every write compares it.
        """
        from . import remotes

        path = Path(path)
        identity = self.identity()
        profile = self._verify_intended_for(path, identity, allow_experimental=True)
        if profile.status != remotes.EXPERIMENTAL:
            raise RemoteError(
                f"the development write path requires an experimental profile, got "
                f"{profile.status!r}")
        problems = []
        fields = ("arch", "skin", "flash", "board", "software_type", "firmware")
        if allow_safe_mode and profile.in_safe_mode(identity):
            fields = ("arch", "flash", "board")
        for field in fields:
            if identity.get(field) != expected_identity.get(field):
                problems.append(
                    f"{field} changed from {expected_identity.get(field)!r} to "
                    f"{identity.get(field)!r}")
        if problems:
            raise RemoteError(
                "the attached remote no longer matches the prepared first-write report: "
                + "; ".join(problems))
        if not identity["can_write"]:
            raise RemoteError(f"{identity['model']} does not support configuration updates")
        Remote._require_writing_on(identity)

    @staticmethod
    def _require_writing_on(identity: dict) -> None:
        """Refuse the attached remote where its profile turns writing off (`write_off`),
        whatever the file is and whether or not the write is forced."""
        from . import remotes
        profile = remotes.writing_off(identity)
        if profile is None:
            return
        try:
            profile.require_writable()
        except remotes.NotWritable as exc:
            raise RemoteError(str(exc)) from exc

    def _apply_config(self, path, on_progress=None, reset=True) -> None:
        """Parse and apply a config whose safety policy has already authorized it."""
        path = Path(path)
        self.last_write_verified = self.last_write_unchecked = False
        # the envelope and the backend's validator (prewrite), on every write, forced or
        # not, and on the first-write tool's own apply and restore
        _validate_payload(path)

        kind = ctypes.c_int()
        with staged_file("config.ezhex") as staged:
            shutil.copyfile(path, staged)
            self._check(self.lib.read_and_parse_file(native_path(staged),
                                                     ctypes.byref(kind)),
                        "parse", path)
        if kind.value != LC_FILE_TYPE_CONFIGURATION:
            self.lib.delete_opfile_obj()
            raise RemoteError(wording.say("write.not_configuration", file=f"'{path.name}'"),
                              details=f"libconcord file type {kind.value}")
        try:
            # Always 1 (== do not reset), because we do the restart ourselves below.
            #
            # Letting libconcord reset makes the write and the restart one call with one
            # return code, and the restart is the part that routinely "fails": it reboots
            # the remote, then waits for it to reappear on USB. On Linux the RNDIS
            # interface goes away and comes back with a new address, so libconcord often
            # cannot see it again inside its timeout and returns "Error connecting or
            # finding the remote" - *after* the configuration was written perfectly.
            #
            # Reported as-is that reads as a failed flash, which is the one thing a user
            # must not be misled about on hardware that has no vendor recovery: the
            # natural response to "the flash failed" is to flash again. Splitting them
            # means a write error stays fatal and a restart error stays a warning.
            error = self.lib.update_configuration(self._callback(on_progress), None, 1)
            self.last_clock_error = None
            if error == LC_ERROR_CONFIG_TOO_LARGE:
                raise RemoteError(translated(CONFIG_TOO_LARGE, name=f"'{path.name}'"),
                                  code=error, operation="write_size",
                                  details=f"libconcord: configuration too large (error {error})")
            if error and getattr(self, "_last_stage", None) == STAGE_SET_TIME:
                # The fork's update ends by setting the remote's clock and returns that
                # step's error as its own. By then the configuration is written,
                # so this is a clock not set, not a failed flash: reported
                # as such, for the reason the restart is split off above.
                self.last_clock_error = (
                    self.lib.lc_strerror(error) or b"").decode() or f"error {error}"
                LOG.warning("the configuration was written; setting the remote's clock "
                            "failed: %s", self.last_clock_error)
            elif error == LC_ERROR_VERIFY and self._unread \
                    and getattr(self, "_last_stage", None) == STAGE_VERIFY_CONFIG:
                # The remote took every packet, and what libconcord then reads back means
                # nothing (the profile's `usb.safe_mode_reads`): written, and not checked.
                LOG.warning("the configuration was written in Safe Mode, where this "
                            "remote cannot be read back to check it")
                self.last_write_unchecked = True
            else:
                self._check(error, "write" if self._flash_may_have_changed() else
                            "write_unstarted")
            # A planned stage alone proves nothing. Record the observed stage only
            # after the update succeeded, before restart resets the callback state.
            self.last_write_verified = self._saw_verify and not self.last_write_unchecked
            LOG.info("configuration sent%s",
                     " and checked" if self.last_write_verified else "")
        finally:
            self.lib.delete_opfile_obj()
        if reset and self._usb.get("restart_after_write", True):
            back = self.restart(on_progress)
            if self._usb.get("clock_after_restart"):
                self.last_clock_error = self._set_clock() if back else (
                    tr("the remote was not seen after its restart"))

    def _set_clock(self) -> str | None:
        """Set the remote's clock; what went wrong, if it did. For a remote that starts
        with the time its configuration was built: libconcord sets the clock before the
        restart, which loses it."""
        error = self.lib.set_time(self._callback(None), None)
        if not error:
            return None
        return (self.lib.lc_strerror(error) or b"").decode() or f"error {error}"

    def _flash_may_have_changed(self) -> bool:
        """After a failed update: False only when libconcord's stages say the remote's
        flash was not reached yet - a HID remote's update (one that lists
        INVALIDATE_FLASH) stopped before that stage began. A 900/1000/1100 sends its
        whole update in one call whose stages say nothing of that, so it may always have
        changed."""
        return not (STAGE_INVALIDATE_FLASH in getattr(self, "_planned_stages", ())
                    and getattr(self, "_last_stage", None) in (STAGE_NUM_STAGES,
                                                               STAGE_INITIALIZE_UPDATE))

    def write_stopped_at(self) -> str:
        """After a failed update, where it stopped: "finishing" once everything had been
        sent, else "sending". A profile's `write_stopped` says what each asks for."""
        return ("finishing" if getattr(self, "_last_stage", None) == STAGE_FINALIZE_UPDATE
                else "sending")

    def restart(self, on_progress=None) -> bool:
        """Reboot the remote. True if it was seen coming back, False if it was not.

        Never raises. Losing sight of the remote after a reboot is expected on Linux and
        says nothing about whether the configuration on it is good - the remote reboots
        either way, it is just no longer answering on a USB link that has been torn down
        and re-enumerated. The caller decides how loudly to mention it.

        `libconcord`'s own `reset_remote` deinitialises the library before it waits, and
        only re-initialises it if the remote answers again. So on the failure path this
        object no longer holds an open connection, and `__exit__` must not close it twice.
        """
        LOG.info("restarting the remote")
        error = self.lib.reset_remote(self._callback(on_progress), None)
        LOG.info("restart ended: %s", error)
        if error:
            self._open = False
            self.last_restart_error = (
                self.lib.lc_strerror(error) or b"").decode() or f"error {error}"
            return False
        self.last_restart_error = None
        return True

    @staticmethod
    def _verify_intended_for(
            path: Path, identity: dict, *, allow_experimental: bool = False,
            accept_unconfirmed: bool = False, accept_unknown_skin: bool = False,
            accept_mismatched: bool = False):
        """Prove that the artifact, profile, and attached remote all agree. What looks
        like a different remote raises OtherRemote unless ``accept_mismatched``; a skin
        no profile knows on a remote that otherwise agrees, UnknownSkin unless
        ``accept_unknown_skin``; an unconfirmed board revision or flash chip of the same one raises UnconfirmedRemote
        unless ``accept_unconfirmed`` (``accept_mismatched`` covers both). A file
        that is no configuration, or for no remote Afterglow writes, is always refused."""
        from . import prewrite, remotes
        policy = prewrite.EXPERIMENTAL if allow_experimental else prewrite.WRITE
        try:
            plan = prewrite.check(path, identity, policy)
        except prewrite.Refused as exc:
            raise RemoteError(str(exc), details=exc.details) from exc
        except remotes.UnknownRemote as exc:
            raise RemoteError(wording.unsupported(exc, "write", path),
                              details=str(exc)) from exc
        except (remotes.NotBuildable, remotes.NotWritable) as exc:
            raise RemoteError(str(exc)) from exc
        if plan.not_a_configuration is not None:
            raise RemoteError(wording.say("write.not_configuration", file=f"'{path.name}'"),
                              details=str(plan.not_a_configuration))
        profile, wanted, stated = plan.profile, plan.wanted, plan.stated

        artifact_problems = profile.identity_mismatches(wanted, require_all=True,
                                                        stated=stated)
        remote_problems = profile.identity_mismatches(identity, require_all=True)
        # the one comparator (prewrite.differences); a remote in Safe Mode, or a file
        # read from one, is the same remote
        disagreements = [f"{d.field} differs: file {d.file!r}, remote {d.remote!r}"
                         for d in plan.differences]
        identity = profile.normal_identity(identity)
        problems = artifact_problems + remote_problems + disagreements
        cautions = [problem for problem in problems
                    if problem.split(" ", 1)[0] in CAUTION_FIELDS]
        # The remote's own skin, when no profile has it: said apart from the rest
        skin = identity.get("skin")
        known_skins = {remotes.comparable("skin", known)
                       for each in remotes.load_all() for known in each.skins}
        unknown_skin = [] if skin in (None, -1) or \
            remotes.comparable("skin", skin) in known_skins else \
            [problem for problem in remote_problems + disagreements
             if problem.split(" ", 1)[0] == "skin"]
        # A skin the catalogue names as another model is that model, with a profile of its
        # own or not: an 1100 build on a Harmony 1000 is not "the same remote under another
        # number", and "skin is 49 (expected 63)" alone does not say which remote it is.
        other = remotes.listed_as_other_model(profile, skin)
        if other:
            problems = problems + [f"skin {skin} is a {other}"]
            unknown_skin = []
        refusals = [problem for problem in problems
                    if problem not in cautions and problem not in unknown_skin]
        if refusals and not accept_mismatched:
            raise OtherRemote(
                tr("{file} is not proven compatible with the attached {model}: {differences}. "
                   "Nothing was written.", file=path.name,
                   model=identity.get("model") or tr("remote"),
                   differences="; ".join(problems)), problems)
        if unknown_skin and not (accept_unknown_skin or accept_mismatched):
            raise UnknownSkin(
                tr("The attached remote reports skin {skin}, which Afterglow has no profile "
                   "for: {differences}. Nothing was written.", skin=skin,
                   differences="; ".join(unknown_skin + cautions)),
                unknown_skin + cautions)
        if cautions and not (accept_unconfirmed or accept_unknown_skin or accept_mismatched):
            raise UnconfirmedRemote(
                tr("{file} is for this {model}, but this one has not been confirmed with "
                   "Afterglow: {differences}. Nothing was written.", file=path.name,
                   model=profile.model, differences="; ".join(cautions)),
                cautions)
        return profile


    # learning
    def set_learning_mode(self, mode: int, timeout_ms: int) -> bool:
        """False when there are no learning modes to set: the installed libconcord
        predates them, or the remote is not on the USB network link. A Harmony One,
        600/650/665/700 or 800 has none - libconcord answers LC_ERROR - and learns a
        single key by itself, so that is not a failure."""
        if not self.has_learning_modes:
            return False
        err = self.lib.set_learning_mode(mode, timeout_ms)
        if err == LC_ERROR:
            return False
        self._check(err, "learn_mode")
        return True

    def learn(self, on_progress=None) -> tuple[int, list[int]]:
        """Listen for one IR code. Returns `(carrier_hz, [mark, space, ...])` in us.

        The durations alternate and always start with a mark. libconcord derives the
        carrier from the first burst's cycle count, so it is a measurement: expect it
        to move by a few hertz between presses of the same key.
        """
        if not self.can_learn:
            raise RemoteError(
                tr("This copy of Afterglow's connection to the remote is too old to learn "
                   "codes. Update Afterglow."),
                details="libconcord has no learn_from_remote (Concordance 6ec3fae)")
        carrier = ctypes.c_uint32()
        signal = ctypes.POINTER(ctypes.c_uint32)()
        length = ctypes.c_uint32()
        err = self.lib.learn_from_remote(
            ctypes.byref(carrier), ctypes.byref(signal), ctypes.byref(length),
            self._callback(on_progress), None)
        if err == LC_ERROR_IR_TIMEOUT:
            raise RemoteError(translated(NOTHING_LEARNED))
        if err == LC_ERROR_CANCELLED or (err and self.cancelled):
            raise Cancelled(tr("Cancelled."))
        self._check(err, "learn")
        try:
            return carrier.value, [signal[i] for i in range(length.value)]
        finally:
            self.lib.delete_ir_signal(signal)


def merge_zero_durations(durations: list[int]) -> list[int]:
    """Drop zero-length entries, joining the neighbours they separated.

    libconcord reports a space as `t_off`, and `t_off` is genuinely 0 when two bursts run
    together with no measurable gap - the odd-word branch computes `t - t_on`, which is
    zero whenever the total equals the on time. It is a real measurement, not corruption.

    A zero-length element cannot be transmitted and has no meaning on its own: two marks
    separated by a zero space *are* one longer mark. So the entry is removed and its
    neighbours summed, which is the same waveform expressed without the artefact.

    Removing an entry flips the mark/space parity of everything after it, so polarity is
    tracked explicitly rather than read back off the index.
    """
    merged: list[tuple[int, int]] = []
    for index, duration in enumerate(durations):
        if duration <= 0:
            continue
        polarity = index % 2                    # 0 mark, 1 space; libconcord starts on a mark
        if merged and merged[-1][0] == polarity:
            merged[-1] = (polarity, merged[-1][1] + duration)
        else:
            merged.append((polarity, duration))
    while merged and merged[0][0] == 1:         # a waveform starts with a mark
        merged.pop(0)
    return [duration if polarity == 0 else -duration for polarity, duration in merged]


def learned_capture(carrier_hz: int, durations: list[int], name: str) -> dict:
    """A learned signal as a portable Afterglow waveform.

    `carrier_hz` records what the remote measured. The Harmony PK backend converts it to
    SsIr's u32 carrier period in nanoseconds when building; imported captures separately
    retain their exact observed integer period as native evidence.

    Raises `ValueError` when nothing usable was received, which the interface reports as
    a failed capture rather than an error.
    """
    from . import ir_signal

    pulses = merge_zero_durations(durations)
    if not pulses:
        raise ValueError("no usable mark/space durations were received")
    return ir_signal.waveform(
        pulses,
        name=name,
        carrier_hz=carrier_hz,
        provenance={"kind": "measured", "tool": "libconcord learn_from_remote"},
    )


def needs_driver() -> bool:
    """Whether this platform needs a driver Afterglow does not install.

    With Afterglow's own libconcord neither macOS nor Windows does: macOS needs no driver,
    and on Windows the driver is Windows' own WinUSB, which Afterglow puts on the remote
    itself (`windows_driver`).
    """
    if sys.platform in ("darwin", "win32") and has_usb_link():
        return False
    return sys.platform in NEEDS_DRIVER


def _validate_payload(path: Path) -> None:
    """Refuse a damaged file, or a configuration its remote's backend does not accept,
    before any write (prewrite.file_checks).

    The backend's validator checks a format's structure, and prewrite.fits its size
    against the remote's profile ("space", space.py) - the 5xx configuration region's
    above all, since libconcord erases as much flash as the file is long. A file no
    profile names (no header, an unknown skin) has neither; libconcord's own parse is
    then all there is, as with `concordance -C`. A file whose declared checksum does not
    hold is damaged and is never written.
    """
    from . import prewrite
    try:
        prewrite.file_checks(path)
    except prewrite.Refused as exc:
        raise RemoteError(str(exc), details=exc.details) from exc
