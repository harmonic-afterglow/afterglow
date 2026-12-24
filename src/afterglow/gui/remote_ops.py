"""Talking to the remote from the interface: read, write, learn, pair a blaster.

Every one of these blocks for seconds to minutes, so each runs on a worker thread and
reports back through signals. The work itself lives in `afterglow.concord` (USB, via
libconcord) and `afterglow.hao` (the remote's own event channel over USB-net) - this
module is only the threading and the wording.
"""
from __future__ import annotations

from pathlib import Path

from ..i18n import later, tr, translated, trn
from ..qt.QtCore import QThread, pyqtSignal

from ..applog import LOG

from .. import concord, hao, problems

# what each operation is, for problems.explain's first sentence
DOING = {"identify": "identify", "read": "read", "write": "write", "learn": "learn",
         "flash": "flash_file"}

# How long a Learn press listens: a 900 or 1100 hears nothing for ten seconds before it
# says so. A remote without learning modes (the One, 650 family, 5xx, 800 and 688 family)
# listens for libconcord's IR_LEARN_START_TIMEOUT per attempt, and is asked again.
LEARN_WINDOW_S = 10
LEARN_ATTEMPT_S = 5

# A Harmony 900 in Safe Mode (and an 1100, the same firmware family) still answers on
# USB: it can be read, and a configuration written to it is how it gets out.
DAMAGED_CONFIG_NOTE = later("The configuration on the remote is damaged or missing - most often a "
                            "write that did not finish - so there is nothing on it to read or back "
                            "up. Writing a configuration repairs it: your backup (Settings > Flash "
                            "a Configuration File), or a build with Flash to Remote.")
# libconcord learns this in identify: the remote refused its config region (a Harmony
# 1000, whose firmware reads out only its Z-Wave regions, in Safe Mode too).
UNREADABLE_CONFIG_NOTE = later("This remote takes a configuration but does not let one be read "
                               "back - a Harmony 1000's firmware never hands its configuration "
                               "over, and Logitech's own software never read one either. It can be "
                               "written; it cannot be backed up.")
SAFE_MODE_NOTE = later("The remote is in Safe Mode. It can still be read, and writing a "
                       "configuration to it - Flash, or Settings > Flash a Configuration File with "
                       "a backup - is how it is brought back.")


# The same for a remote that cannot be read there (the profile's `usb.safe_mode_reads`)
SAFE_MODE_UNREAD_NOTE = later("The remote is in Safe Mode. Writing a configuration to it - "
                              "Settings > Flash a Configuration File with a backup, or Flash - is "
                              "how it is brought back. What is on it cannot be read or backed up "
                              "in this mode, and what is written cannot be checked.")


def _safe_mode_note(identity: dict) -> str:
    return translated(SAFE_MODE_UNREAD_NOTE if identity.get("can_read") is False
                      else SAFE_MODE_NOTE)


def _unreadable_note(identity: dict) -> str:
    return translated(SAFE_MODE_UNREAD_NOTE if identity.get("safe_mode")
                      else UNREADABLE_CONFIG_NOTE)


def _not_a_way_back(backup) -> str | None:
    """What to say of a backup no write would take, or None. A write that stopped leaves
    part of a configuration that still says how long it is, so it is read and saved like
    a whole one."""
    try:
        concord._validate_payload(Path(backup))
    except concord.RemoteError:
        return tr("The backup just saved cannot be put back: as far as Afterglow can tell, what "
                  "was on the remote is not a whole configuration. A write that stopped leaves "
                  "that - keep the backup from before it.")
    return None


def _not_answering(identity: dict) -> str:
    """What this remote's profile says to do when it does not answer after a write
    (`not_answering`), as a paragraph of its own; "" where it says nothing."""
    from .. import remotes
    text = next((p.not_answering for p in remotes.load_all()
                 if identity.get("skin") in p.skins), "")
    return f"\n\n{translated(text)}" if text else ""


def _check_backup(path: Path) -> None:
    """A backup that could not be put back is no backup: whole, and checksummed."""
    from .. import ezhex
    _header, payload, checksum, outside = ezhex.read(path.read_bytes())
    if not payload or outside < 0 or (
            checksum is not None and ezhex.checksum(payload) != checksum):
        raise problems.Problem(problems.say("write.backup_incomplete"),
                               details=f"{path.name} came back incomplete")


def _write_stopped(remote, identity: dict, backup=None) -> str | None:
    """What this remote's profile says to do after a write that stopped where this one
    did (`write_stopped`), or None: the usual advice fits it."""
    from .. import remotes
    texts = next((p.write_stopped for p in remotes.load_all()
                  if identity.get("skin") in p.skins), None)
    if not texts:
        return None
    again = (problems.say("remote.again_backup", backup=f"'{Path(backup).name}'",
                          folder=Path(backup).parent) if backup
             else problems.say("remote.again_file"))
    return (f"{translated(texts[remote.write_stopped_at()], again=again)}\n\n"
            f"{translated(problems.REPORT)}")


class RemoteWorker(QThread):
    """One remote operation. `log` for the transcript, `done` for the outcome."""

    log = pyqtSignal(str)
    # a caution, said in the log as one (log_style.WARNING): a line the person should
    # not read past, short of an ask
    warning = pyqtSignal(str)
    progress = pyqtSignal(str, int, int)      # stage, current, total
    done = pyqtSignal(bool, str)              # succeeded, message
    result = pyqtSignal(object)               # operation-specific payload
    # a write that stopped before anything was done, for the person to confirm: what
    # differs, and which kind of question it is - "other" (concord.OtherRemote), "skin"
    # (concord.UnknownSkin) or "revision" (concord.UnconfirmedRemote)
    unconfirmed = pyqtSignal(list, str)
    # the remote has said who it is: from here on there is nothing to cancel
    identified = pyqtSignal()

    def __init__(self, operation: str, parent=None, **kwargs):
        super().__init__(parent)
        self.operation = operation
        self.kwargs = kwargs
        self._session = None
        self._cancel_asked = False
        self.said = None                      # how it failed (problems.Said), if it did
        # how it ended short of done without failing: "cancelled" by the person, or
        # "asked" - an unconfirmed remote, waiting for their answer
        self.stopped = None
        # Everything an operation says, and how it ended, also goes to the log file.
        self.log.connect(lambda line: LOG.info("%s: %s", operation, line))
        self.warning.connect(lambda line: LOG.info("%s: %s", operation, line))
        self.done.connect(lambda ok, message: (LOG.info if ok else LOG.warning)(
            "%s %s: %s", operation, "finished" if ok else "failed", message))

    def _on_progress(self, stage, current, total):
        self.progress.emit(stage, current, total)

    def _remote(self):
        """The remote, saying so first: finding it alone can take 20 seconds."""
        self.progress.emit(tr("Connecting to the remote"), 0, 0)
        # In Safe Mode the remote asks for its USB link only every 4 to 32 seconds, and
        # libconcord waits for the next time: the first connection can take that long.
        self.log.emit(tr("Connecting to the remote... (in Safe Mode this can take up to "
                         "half a minute)"))
        remote = concord.Remote()
        remote.on_identified = self.identified.emit
        remote.on_wait = self.log.emit
        self._session = remote
        if self._cancel_asked:
            remote.cancel()
        return remote

    def cancel(self):
        """Stop waiting for a remote that has not answered yet. From any thread.

        Only the wait is stopped: once the remote has said who it is (`identified`),
        a read or a write runs to its end, since a write stopped halfway leaves the
        remote without a configuration."""
        self._cancel_asked = True
        if self._session is not None:
            self._session.cancel()

    def run(self):
        try:
            getattr(self, f"_{self.operation}")()
        except concord.UnconfirmedRemote as exc:
            kind = ("other" if isinstance(exc, concord.OtherRemote) else
                    "skin" if isinstance(exc, concord.UnknownSkin) else "revision")
            self.stopped = "asked"
            self.unconfirmed.emit(list(exc.cautions), kind)
            self.done.emit(False, f"{exc} " + tr("Waiting for your answer."))
        except concord.Cancelled:
            self.stopped = "cancelled"
            self.done.emit(False, tr("Cancelled."))
        except concord.NotAvailable as exc:
            self._failed(exc)
        except (concord.RemoteError, hao.NotReachable) as exc:
            LOG.warning("%s: %r - %s", self.operation, exc,
                        getattr(exc, "details", ""), exc_info=True)
            self._failed(exc)
        except Exception as exc:              # a bug here must not kill the interface
            LOG.exception("%s stopped", self.operation)
            self._failed(exc)

    def _failed(self, exc):
        """End with `exc` as the person reads it (problems.explain); `said` keeps the
        whole of it - a fault's details and report button - for whoever shows it."""
        self.said = problems.explain(exc, DOING.get(self.operation, "other"),
                                     self.kwargs.get("path"))
        self.done.emit(False, self.said.full)

    # the operations
    def _identify(self):
        with self._remote() as remote:
            identity = remote.identity(self._on_progress)
        self.log.emit(tr("{maker} {model} (skin {skin}, firmware {firmware})",
                         maker=identity["mfg"], model=identity["model"], skin=identity["skin"],
                         firmware=identity["firmware"]))
        if identity.get("safe_mode"):
            self.warning.emit(_safe_mode_note(identity))
        if identity.get("config_valid") is False:
            self.warning.emit(translated(DAMAGED_CONFIG_NOTE))
        if identity.get("can_read") is False and not identity.get("safe_mode"):
            self.warning.emit(translated(UNREADABLE_CONFIG_NOTE))
        used, total = identity["config_used"], identity["config_total"]
        # libconcord cannot learn the size of the configuration region on the usbnet
        # remotes (900, 1000, 1100) and reports 1 for it.
        if total > 1 and used <= total:
            self.log.emit(tr("Configuration memory: {used} of {total} bytes used ({percent}%)",
                             used=f"{used:,}", total=f"{total:,}", percent=used * 100 // total))
        elif used:
            self.log.emit(trn("Configuration: {n:,} bytes", used))
        self.result.emit(identity)
        self.done.emit(True, tr("Connected to {model} in Safe Mode.", model=identity["model"])
                       if identity.get("safe_mode") else
                       tr("Connected to {model}.", model=identity["model"]))

    def _read(self):
        target = Path(self.kwargs["path"])
        with self._remote() as remote:
            identity = remote.identity(self._on_progress)
            if identity.get("safe_mode"):
                self.warning.emit(_safe_mode_note(identity))
            if identity.get("config_valid") is False:
                raise concord.RemoteError(translated(DAMAGED_CONFIG_NOTE))
            if identity.get("can_read") is False:
                raise concord.RemoteError(_unreadable_note(identity) + " "
                                          + tr("Nothing was changed."))
            self.log.emit(tr("Reading from {model}...", model=identity["model"]))
            size = remote.save_config(target, self._on_progress)
        self.log.emit(tr("Saved {file}", file=target))
        self.result.emit(target)
        self.done.emit(True, trn("Read {n:,} bytes into {file}.", size, file=target.name))

    def _write(self):
        path = Path(self.kwargs["path"])
        backup = self.kwargs.get("backup")
        accept = {key: bool(self.kwargs.get(key)) for key in (
            "accept_unconfirmed", "accept_unknown_skin", "accept_mismatched")}
        with self._remote() as remote:
            identity = remote.identity(self._on_progress)
            # whether it may be written at all, before a backup is taken for it
            remote.check_write(path, identity, **accept)
            if identity.get("safe_mode"):
                self.warning.emit(_safe_mode_note(identity))
            from .. import prewrite
            blocker = prewrite.backup_blocker(identity)
            if backup and blocker == "damaged":
                # nothing whole to keep: the write is what repairs it
                self.warning.emit(translated(DAMAGED_CONFIG_NOTE))
                self.warning.emit(tr("No backup was taken: there is no whole configuration on the "
                                     "remote to save."))
                backup = None
            if backup and blocker == "unreadable":
                # nothing can be saved first: say so, and write anyway, as Logitech's
                # software did - a written 1000 recovers through its Safe Mode
                if not identity.get("safe_mode"):           # said above
                    self.warning.emit(translated(UNREADABLE_CONFIG_NOTE))
                self.warning.emit(tr("No backup was taken: this remote's configuration cannot be "
                                     "read."))
                backup = None
            if backup:
                # Same connection, before anything is changed. No backup, no write.
                self.log.emit(tr("Saving what is on the {model} now...", model=identity["model"]))
                try:
                    remote.save_config(Path(backup), self._on_progress)
                    _check_backup(Path(backup))
                except problems.Problem:
                    raise                           # said whole already
                except OSError as exc:               # the backup could not be saved
                    raise concord.RemoteError(
                        problems.say("write.no_backup_saved", folder=Path(backup).parent,
                                     why=problems.why_not_written(exc)),
                        details=problems._technical(exc)) from exc
                except (concord.RemoteError, ValueError) as exc:     # nor read
                    why = problems.explain(exc, "read", backup)
                    raise concord.RemoteError(
                        problems.say("write.no_backup_read"),
                        details=f"{why.text}\n{why.details}") from exc
                self.log.emit(tr("Backed up to {file}", file=backup))
                if refused := _not_a_way_back(backup):
                    self.warning.emit(refused)
                    backup = None
            self._welcome(remote, identity, backup)
            self.log.emit(tr("Writing {file} to {model}...", file=path.name,
                             model=identity["model"]))
            try:
                remote.write_config(path, self._on_progress, **accept)
            except concord.RemoteError as exc:
                own = (_write_stopped(remote, identity, backup)
                       if exc.operation == "write" else None)
                if exc.operation != "write" or not (backup or own):
                    raise
                # stopped part-way: say where the backup to put back is
                raise concord.RemoteError(
                    own or problems.say("remote.write_stopped_backup",
                                        backup=f"'{Path(backup).name}'",
                                        folder=Path(backup).parent),
                    code=exc.code, operation=exc.operation,
                    details=f"{exc}\n{exc.details}".strip()) from exc
            # The write succeeded or write_config would have raised. Only the restart
            # is in question, and on Linux the USB link is routinely torn down and
            # re-enumerated faster than libconcord can follow. Say so plainly rather
            # than letting it read as a failed flash - a user who believes the flash
            # failed will flash again, which is the wrong instinct on a remote with no
            # vendor recovery.
            missed_restart = remote.last_restart_error
            if getattr(remote, "last_clock_error", None):
                self.warning.emit(tr("(the configuration was written; setting the remote's clock "
                                     "failed: {reason}. Set it on the remote.)",
                                     reason=remote.last_clock_error))
        self._written(missed_restart, getattr(remote, "last_write_verified", False),
                      getattr(remote, "last_write_unchecked", False), identity)

    def _welcome(self, remote, identity, backup) -> None:
        """On "first flash only", build the welcome in when what the remote holds now is
        not one of Afterglow's configurations (welcome.py): read from the backup just
        taken, or read for this alone when no backup was."""
        project = self.kwargs.get("welcome_project")
        if not project:
            return
        from .. import welcome
        from ..build_service import ConfigBuildService
        raw = None
        if backup:
            raw = Path(backup).read_bytes()
        elif identity.get("can_read") is not False and identity.get("config_valid") is not False:
            import tempfile
            self.log.emit(tr("Reading what is on the {model} now, to see whether this is its "
                             "first Afterglow configuration...", model=identity["model"]))
            with tempfile.TemporaryDirectory() as folder:
                current = Path(folder) / "current.ezhex"
                try:
                    remote.save_config(current, self._on_progress)
                    raw = current.read_bytes()
                except (concord.RemoteError, OSError, ValueError) as exc:
                    self.warning.emit(tr("(could not read it: {reason})", reason=exc))
        if welcome.decide(project, raw) == "always":
            self.log.emit(tr("The remote has no Afterglow configuration yet, so this one "
                             "shows the welcome once after it is written."))
            ConfigBuildService(Path(self.kwargs["build_root"]), self.log.emit).build(
                welcome.resolved(project, "always"))

    def _flash(self):
        path = Path(self.kwargs["path"])
        force = bool(self.kwargs.get("force"))
        with self._remote() as remote:
            identity = remote.identity(self._on_progress)
            if identity.get("safe_mode"):
                self.warning.emit(_safe_mode_note(identity))
            if identity.get("config_valid") is False:
                self.warning.emit(translated(DAMAGED_CONFIG_NOTE))
            self.log.emit(tr("Writing {file} to {model} (forced)...", file=path.name,
                             model=identity["model"]) if force else
                          tr("Writing {file} to {model}...", file=path.name,
                             model=identity["model"]))
            try:
                remote.flash_file(path, self._on_progress, force=force)
            except concord.RemoteError as exc:
                if exc.operation != "write":
                    raise
                # no backup was taken here: the file itself is what to write again
                raise concord.RemoteError(
                    _write_stopped(remote, identity)
                    or problems.say("remote.write_stopped_file", file=f"'{path.name}'"),
                    code=exc.code, operation=exc.operation, details=exc.details) from exc
            missed_restart = remote.last_restart_error
            if getattr(remote, "last_clock_error", None):
                self.warning.emit(tr("(the configuration was written; setting the remote's clock "
                                     "failed: {reason}. Set it on the remote.)",
                                     reason=remote.last_clock_error))
        self._written(missed_restart, getattr(remote, "last_write_verified", False),
                      getattr(remote, "last_write_unchecked", False), identity)

    def _written(self, missed_restart, verified, unchecked=False, identity=None):
        result = (tr("The configuration was written and verified.") if verified else
                  tr("The configuration was written. It could not be checked, because the remote "
                     "was in Safe Mode: see whether the remote starts as it should.")
                  if unchecked else tr("The configuration was written."))
        if missed_restart:
            self.warning.emit(tr("(the remote stopped answering while it rebooted: {reason})",
                                 reason=missed_restart))
            # The reboot is the last step of a flash and the one most likely to look like
            # a failure, because the remote tears down the USB link to do it and can come
            # back slower than libconcord waits. The write is already done at this point,
            # so the first sentence has to say so - and the rest has to match what every
            # other connection message says, rather than sending a Windows user to a
            # shell script.
            self.done.emit(True,
                           result + " " + tr(
                               "The remote is restarting and dropped off USB before it came back, "
                               "which does not affect what was written. Give it a few seconds; if "
                               "it has not reappeared after 20 seconds, unplug it and plug it back "
                               "in.") + hao.linux_link_note()
                           + _not_answering(identity or {}))
            return
        self.done.emit(True, result)

    def _learn(self):
        mode = self.kwargs.get("mode", concord.LEARN_SINGLE)
        timeout = int(self.kwargs.get("timeout_ms", 5000))
        with self._remote() as remote:
            if self.kwargs.get("identify"):
                # Not a point of no return, as before a write: Cancel still stops a learn.
                remote.on_identified = None
                remote.identity()    # no progress: 100% stood there while it listened
            # A 900 or 1100 listens as long as it is asked to. A remote without
            # learning modes listens for libconcord's fixed LEARN_ATTEMPT_S, and is
            # asked again until the person has had the 900's LEARN_WINDOW_S.
            fixed = not remote.set_learning_mode(mode, timeout)
            self.log.emit(tr("Ready - press the key on the other remote."))
            attempts = LEARN_WINDOW_S // LEARN_ATTEMPT_S if fixed else 1
            for attempt in range(1, attempts + 1):
                try:
                    carrier, durations = remote.learn(self._on_progress)
                    break
                except concord.RemoteError as exc:
                    if attempt == attempts or \
                            str(exc) != translated(concord.NOTHING_LEARNED):
                        raise
                if self._cancel_asked:
                    raise concord.Cancelled(tr("Cancelled."))
                self.log.emit(tr("Still listening - press the key on the other remote."))
        if not durations:
            self.done.emit(False, translated(concord.NOTHING_LEARNED))
            return
        try:
            capture = concord.learned_capture(carrier, durations,
                                              self.kwargs.get("name", "learned"))
        except ValueError:
            # A capture that carries no usable durations is a bad reading, not a fault:
            # report it the same way as receiving nothing, rather than showing whatever
            # the validator said.
            self.done.emit(False, problems.say("learn.unusable"))
            return
        self.log.emit(trn("Learned {n} mark/space pair, carrier {carrier} Hz",
                          "Learned {n} mark/space pairs, carrier {carrier} Hz",
                          len(durations) // 2, carrier=carrier))
        self.result.emit(capture)
        self.done.emit(True, tr("Learned a code at {carrier} Hz.", carrier=carrier))


def run_with_progress(parent, operation: str, title: str, message: str, **kwargs):
    """Run a remote operation without freezing the interface.

    Every one of these blocks - learning waits five seconds for a keypress, pairing
    waits the better part of a minute. Calling them on the main thread stops the
    interface repainting, so the window greys out and the desktop offers to kill it.

    The work goes on a `RemoteWorker`; this spins a nested event loop so the dialog
    stays alive and the caller still reads as a straight line. Returns
    `(ok, message, result)`.
    """
    from ..qt.QtCore import QEventLoop, Qt, QTimer
    from ..qt.QtWidgets import QProgressDialog

    from . import busy
    from .usb_driver import offer_before_operation
    if busy.current() is not None:
        return False, busy.refused(busy.current()), None
    offer_before_operation(parent)
    # One session at a time, window-wide (busy.py): this one is held until the worker
    # has really stopped, after the dialog is gone.
    owner = object()
    try:
        busy.take(operation, owner)
    except busy.Busy as exc:
        return False, busy.refused(exc.operation), None
    try:
        return _run_held(parent, operation, title, message, QEventLoop, Qt, QTimer,
                         QProgressDialog, **kwargs)
    finally:
        busy.give(owner)


def _run_held(parent, operation, title, message, QEventLoop, Qt, QTimer,
              QProgressDialog, **kwargs):
    dialog = QProgressDialog(message, tr("Cancel"), 0, 0, parent)
    dialog.setWindowTitle(title)
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    dialog.setMinimumDuration(0)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)

    loop = QEventLoop()
    outcome = {"ok": False, "message": "", "result": None}

    worker = RemoteWorker(operation, parent, **kwargs)
    # Cancel stops the wait for the remote; once it has answered there is no stopping.
    # A progress dialog hides itself on Cancel, which unlocked the window while the
    # worker ran on: it is shown again, saying so, until the worker has stopped.
    def cancelled():
        worker.cancel()
        dialog.setCancelButton(None)
        dialog.setLabelText(f"{message}\n\n" + tr("Cancelling..."))
        QTimer.singleShot(0, dialog.show)
    dialog.canceled.connect(cancelled)
    worker.identified.connect(lambda: dialog.setCancelButton(None))
    worker.log.connect(lambda line: dialog.setLabelText(f"{message}\n\n{line}"))
    worker.warning.connect(lambda line: dialog.setLabelText(f"{message}\n\n{line}"))

    def progress(stage, current, total):
        # How far along, as the Flash tab shows it: a busy bar said nothing about
        # whether a two-minute write was nearly done or stuck.
        dialog.setLabelText(f"{message}\n\n{stage}"
                            + (f" - {current * 100 // total}%" if total else ""))
        dialog.setRange(0, total or 0)
        if total:
            dialog.setValue(min(current, total))
    worker.progress.connect(progress)
    worker.result.connect(lambda value: outcome.update(result=value))

    def finished(ok, text):
        outcome.update(ok=ok, message=text)
        loop.quit()

    worker.done.connect(finished)
    worker.finished.connect(loop.quit)          # also stop if run() dies outright
    worker.start()
    dialog.show()
    loop.exec()
    worker.wait()
    # closing a progress dialog emits canceled: without this the dialog came straight
    # back as "Cancelling..." on top of the outcome's box, and stayed
    dialog.canceled.disconnect(cancelled)
    dialog.close()
    dialog.deleteLater()
    message = outcome["message"]
    if not outcome["ok"]:
        said = worker.said or problems.Said(
            # the worker ended without a word: an empty error box reads as a crash
            message or problems.say("fault"), fault=not message,
            headline="" if message else problems.say(
                f"doing.{DOING.get(operation, 'other')}", file=tr("The file")))
        message = Told(said.full)
        message.said = said
    return outcome["ok"], message, outcome["result"]


class Told(str):
    """A failure's text that also carries how it was said (`said`, a problems.Said), so
    the box showing it can offer the problem report for a fault
    (problem_box.show_text)."""

    said = None
