"""Offering direct access to the remote on Windows, offering to keep a HID remote awake
there, and Settings > Remote connection."""
from __future__ import annotations

import threading

from ..i18n import later, listed, tr, translated
from ..qt.QtCore import QEventLoop, QSettings, Qt, QTimer
from ..qt.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QLabel, QMessageBox,
                             QProgressDialog, QPushButton, QVBoxLayout)

from .. import concord, windows_awake, windows_driver
from .constants import KEEP_AWAKE_ASK_KEY, USB_DRIVER_ASK_KEY

WHY_DIRECT = later("With direct access Afterglow talks to the remote over USB itself, using a "
                   "driver that comes with Windows. It is faster and more reliable than Logitech's "
                   "driver, which is no longer maintained, makes the remote a network adapter, and "
                   "is refused by many current PCs.")


WINDOWS_7_NOTE = later("On Windows 7, Windows then says it cannot verify the driver's publisher: "
                       "choose \"Install this driver software anyway\". The driver is Windows' own "
                       "WinUSB; the only part from Afterglow is the file that points the remote at "
                       "it, and it is not signed.")


WHY_AWAKE = later("Keeping it awake changes one power setting of this remote on this USB port. "
                  "Either change asks for administrator permission.")
# "Not now" holds until Afterglow is closed: asking before every Check, Read and Flash
# would be nagging, and never asking again is what the checkbox is for.
_not_now = []


def _windows_7_note() -> str:
    return f"\n\n{translated(WINDOWS_7_NOTE)}" if windows_driver.needs_own_inf() else ""


def _relevant() -> bool:
    return windows_driver.applicable() and concord.has_usb_link()


def _remotes() -> list[dict]:
    try:
        return windows_driver.remotes()
    except Exception:                                              # noqa: BLE001
        return []


def _sleepers() -> list[dict]:
    """The plugged-in remotes Windows puts to sleep; none off Windows."""
    try:
        return windows_awake.remotes()
    except Exception:                                              # noqa: BLE001
        return []


def _switch(parent, action: str, owner=None) -> tuple[bool, str]:
    """Run the elevated switch off the interface thread and report the result. The
    remote is held meanwhile (busy.py); `owner` is an operation about to start that
    holds it already and asked for the switch first."""
    from . import busy
    own = owner if owner is not None else object()
    try:
        busy.take("driver", own)
    except busy.Busy as exc:
        busy.say_busy(parent, exc)
        return False, str(exc)
    try:
        return _switch_held(parent, action)
    finally:
        if owner is None:
            busy.give(own)


def _switch_held(parent, action: str) -> tuple[bool, str]:
    dialog = QProgressDialog(tr("Waiting for Windows to allow the change..."), None, 0, 0, parent)
    dialog.setWindowTitle(tr("Remote connection"))
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    dialog.setMinimumDuration(0)
    dialog.setCancelButton(None)
    outcome = {}
    loop = QEventLoop()

    def work():
        try:
            outcome["result"] = windows_driver.run_elevated(action)
        except Exception as exc:                                   # noqa: BLE001
            from ..applog import LOG
            LOG.error("switching the remote's driver", exc_info=exc)
            from .. import problems
            outcome["result"] = (False, problems.explain(exc, "driver").text)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    timer = QTimer()
    timer.timeout.connect(lambda: loop.quit() if not thread.is_alive() else None)
    timer.start(100)
    dialog.show()
    loop.exec()
    timer.stop()
    dialog.close()
    # The loop can end before the switch has said how it went - one did on Windows,
    # and the missing answer came out as "Unexpected error: KeyError: 'result'".
    thread.join(timeout=60)
    ok, message = outcome.get("result") or (
        False, tr("Windows did not say whether the change was made. Unplug the remote, plug it "
                  "back in, and look at Settings > Remote connection again."))
    if message == windows_driver.CANCELLED:
        QMessageBox.information(parent, tr("Remote connection"),
                                tr("Nothing was changed: Windows did not get permission."))
    elif ok:
        QMessageBox.information(parent, tr("Remote connection"), message)
    else:
        QMessageBox.warning(parent, tr("Remote connection"),
                            tr("Nothing was changed.") + f"\n\n{message}")
    return ok, message


def offer_before_operation(parent, owner=None) -> None:
    """Offer direct access if a remote is not using it, and to keep a HID remote awake
    if Windows may put it to sleep. The operation goes ahead either way: Logitech's
    driver still works where it loads, and a sleeping remote is asked to be replugged."""
    offer_to_keep_awake(parent, owner=owner)
    if not _relevant():
        return
    found = _remotes()
    if not windows_driver.needs_switch(found):
        return
    settings = QSettings("Afterglow", "Afterglow")
    if settings.value(USB_DRIVER_ASK_KEY, False, type=bool):
        return

    now = {windows_driver.connection(remote) for remote in found}
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(tr("Turn on direct access?"))
    if now == {windows_driver.LOGITECH}:
        box.setText(tr("The remote is connected through Logitech's driver."))
    else:
        box.setText(tr("Windows has no working driver for the remote, so Afterglow cannot reach it "
                       "until direct access is turned on."))
    box.setInformativeText(
        translated(WHY_DIRECT) + "\n\n" +
        tr("Turning it on asks for administrator permission once. Settings > "
           "Remote connection switches back at any time. If the remote is later plugged into a "
           "different USB port, Windows sees a new device and Afterglow asks "
           "again.") + _windows_7_note())
    switch = box.addButton(tr("Turn on direct access"), QMessageBox.ButtonRole.AcceptRole)
    box.addButton(tr("Not now"), QMessageBox.ButtonRole.RejectRole)
    never = QCheckBox(tr("Don't ask again"))
    box.setCheckBox(never)
    box.exec()
    if never.isChecked():
        settings.setValue(USB_DRIVER_ASK_KEY, True)
        settings.sync()
    if box.clickedButton() is switch:
        _switch(parent, windows_driver.INSTALL, owner=owner)


def offer_to_keep_awake(parent, owner=None) -> None:
    """Offer to stop Windows putting a HID remote to sleep. The operation goes ahead
    either way: without it Afterglow asks for the remote to be plugged in again when it
    has stopped answering."""
    if not windows_awake.applicable():
        return
    found = _sleepers()
    if not windows_awake.needs_step(found):
        return
    settings = QSettings("Afterglow", "Afterglow")
    if _not_now or settings.value(KEEP_AWAKE_ASK_KEY, False, type=bool):
        return

    several = sum(1 for remote in found if not remote["awake"]) > 1
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(tr("Keep the remotes awake?") if several else tr("Keep the remote awake?"))
    if several:
        box.setText(tr("Windows puts these remotes to sleep a few seconds after each use, and they "
                       "answer again only after they are unplugged and plugged back in."))
        box.setInformativeText(
            tr("Keep them awake changes one power setting of each of these remotes on its USB "
               "port, after asking for administrator permission. Nothing else on the PC "
               "changes.\n\nSettings > Remote connection puts it back. Without it, Afterglow asks "
               "you to replug a remote whenever it stops answering."))
    else:
        box.setText(tr("Windows puts this remote to sleep a few seconds after each use, and it "
                       "answers again only after it is unplugged and plugged back in."))
        box.setInformativeText(
            tr("Keep it awake changes one power setting of this remote on this USB port, after "
               "asking for administrator permission. Nothing else on the PC changes.\n\nSettings > "
               "Remote connection puts it back. Without it, Afterglow asks you to replug the "
               "remote whenever it stops answering."))
    keep = box.addButton(tr("Keep them awake") if several else tr("Keep it awake"),
                         QMessageBox.ButtonRole.AcceptRole)
    box.addButton(tr("Not now"), QMessageBox.ButtonRole.RejectRole)
    never = QCheckBox(tr("Don't ask again"))
    box.setCheckBox(never)
    box.exec()
    if never.isChecked():
        settings.setValue(KEEP_AWAKE_ASK_KEY, True)
        settings.sync()
    if box.clickedButton() is keep:
        _switch(parent, windows_awake.KEEP_AWAKE, owner=owner)
    else:
        _not_now.append(True)


def driver_dialog(parent) -> None:
    """Settings > Remote connection: how the remote is connected, and switching."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("Remote connection"))
    layout = QVBoxLayout(dialog)
    state = QLabel()
    state.setWordWrap(True)
    layout.addWidget(state)
    explain = QLabel(translated(WHY_DIRECT) + " "
                     + tr("Either change asks for administrator permission.") + _windows_7_note())
    explain.setWordWrap(True)
    explain.setStyleSheet("color: gray;")
    layout.addWidget(explain)
    install = QPushButton(tr("Use direct access (recommended)"))
    restore = QPushButton(tr("Go back to Logitech's driver"))
    layout.addWidget(install)
    layout.addWidget(restore)
    # The other thing Windows does to a remote: putting a HID one to sleep.
    asleep = QLabel()
    asleep.setWordWrap(True)
    layout.addWidget(asleep)
    explain_awake = QLabel(translated(WHY_AWAKE))
    explain_awake.setWordWrap(True)
    explain_awake.setStyleSheet("color: gray;")
    layout.addWidget(explain_awake)
    keep = QPushButton(tr("Keep the remote awake"))
    sleep = QPushButton(tr("Let Windows put it to sleep again"))
    layout.addWidget(keep)
    layout.addWidget(sleep)
    close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    close.rejected.connect(dialog.reject)
    layout.addWidget(close)

    def refresh():
        found = _remotes()
        if not found:
            state.setText(tr("No Harmony 900, 1000 or 1100 is plugged in. Plug the remote in and "
                             "wait for its screen to say it is connected."))
        else:
            # tr: {how} is "direct access", "Logitech's driver", "another driver", "no driver"
            state.setText(tr("The remote is connected through {how}.", how=listed(
                sorted({windows_driver.describe(remote) for remote in found}))))
        on_winusb = [r for r in found if r["service"].upper() == windows_driver.WINUSB]
        install.setEnabled(bool(found) and len(on_winusb) < len(found))
        restore.setEnabled(bool(on_winusb))
        sleepers = _sleepers()
        for widget in (asleep, explain_awake, keep, sleep):
            widget.setVisible(windows_awake.applicable())
        if not sleepers:
            asleep.setText(tr("No remote that Windows puts to sleep is plugged in."))
        elif windows_awake.needs_step(sleepers):
            asleep.setText(tr("Windows puts the remote to sleep when it is not being used. "
                              "Afterglow asks you to plug it in again when that happens."))
        else:
            asleep.setText(tr("Windows leaves the remote awake while it is plugged in."))
        keep.setEnabled(windows_awake.needs_step(sleepers))
        sleep.setEnabled(any(remote["awake"] for remote in sleepers))

    install.clicked.connect(lambda: (_switch(dialog, windows_driver.INSTALL), refresh()))
    restore.clicked.connect(lambda: (_switch(dialog, windows_driver.RESTORE), refresh()))
    keep.clicked.connect(lambda: (_switch(dialog, windows_awake.KEEP_AWAKE), refresh()))
    sleep.clicked.connect(lambda: (_switch(dialog, windows_awake.ALLOW_SLEEP), refresh()))
    refresh()
    dialog.exec()
