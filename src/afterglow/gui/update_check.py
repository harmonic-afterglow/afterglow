"""The window's side of the update check (afterglow.updates).

After start-up, at most once a day and only while the setting is on, the newest release
is asked for on a thread of its own; a newer one shows as a field in the status bar,
"Afterglow 0.4.0 is available", whose menu opens the release page or skips that
version. Nothing is said when the check fails. Help > Check for Updates... asks at once
and always answers, and holds the setting with what the check contacts.
"""
from __future__ import annotations

import time

from ..i18n import later, tr, translated
from ..qt.QtCore import QObject, QSettings, QUrl, pyqtSignal
from ..qt.QtGui import QDesktopServices
from ..qt.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QLabel, QMenu,
                             QPushButton, QToolButton, QVBoxLayout)

from .. import updates

AUTOMATIC_KEY = "updates/automatic"
CHECKED_KEY = "updates/last_checked"
SEEN_KEY = "updates/last_seen_tag"
SKIPPED_KEY = "updates/skipped_tag"

WHAT_IT_CONTACTS = later("Asks github.com for the newest Afterglow release, once a day. Nothing "
                         "about you or your remote is sent.")


def _settings() -> QSettings:
    return QSettings("Afterglow", "Afterglow")


def automatic_on(settings=None) -> bool:
    return (settings or _settings()).value(AUTOMATIC_KEY, True, type=bool)


def set_automatic(on: bool, settings=None) -> None:
    (settings or _settings()).setValue(AUTOMATIC_KEY, bool(on))


def _running() -> str:
    from .. import __version__
    return __version__


def worth_saying(release, running: str, settings=None) -> bool:
    """A release newer than this version, and not one skipped."""
    store = settings or _settings()
    return (updates.is_newer(release.tag, running)
            and str(store.value(SKIPPED_KEY, "") or "") != release.tag)


class UpdateCheck(QObject):
    """The automatic check: one ask on a thread, a field in the status bar if a newer
    release is out. ``fetch(version) -> Release`` is injectable; ``clock`` too."""

    found = pyqtSignal(object)

    def __init__(self, status_bar, fetch=updates.fetch, clock=time.time, settings=None,
                 parent=None):
        super().__init__(parent)
        self._fetch, self._clock, self._settings = fetch, clock, settings or _settings()
        self._worker = None
        self.release = None
        # a field of the strip like the others, giving way in a narrow window
        from .status_bar import _field
        self.field = _field(tr("A newer Afterglow release"))          # until one is shown
        self.field.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.field.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        menu = QMenu(self.field)
        self.open_page = menu.addAction(tr("Open the release page"))
        self.open_page.triggered.connect(self._open)
        self.skip = menu.addAction(tr("Skip this version"))
        self.skip.triggered.connect(self._skip)
        self.field.setMenu(menu)
        self.field.hide()
        status_bar.addPermanentWidget(self.field)
        self.found.connect(self.show_release)

    def start(self) -> bool:
        """Ask in the background if the setting is on and a day has passed. Whether it
        asked."""
        if not (updates.automatic_allowed() and automatic_on(self._settings)):
            return False
        last = self._settings.value(CHECKED_KEY, None)
        try:
            last = float(last) if last is not None else None
        except (TypeError, ValueError):
            last = None
        now = self._clock()
        if not updates.due(last, now):
            return False
        self._settings.setValue(CHECKED_KEY, now)
        from .background import _Worker
        running = _running()
        self._worker = _Worker(lambda: self._fetch(running))
        self._worker.finished_with.connect(self._answered)
        self._worker.start()
        return True

    def _answered(self, release, error) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.wait()
        if error is not None or release is None:
            return                                   # silent: offline, refused, garbled
        self._settings.setValue(SEEN_KEY, release.tag)
        if worth_saying(release, _running(), self._settings):
            self.found.emit(release)

    def show_release(self, release) -> None:
        self.release = release
        self.field.setText(tr("Afterglow {version} is available", version=release.version))
        self.field.setToolTip(tr("You have {running}. Click to open the release page or skip this "
                                 "version. Nothing is downloaded.", running=_running()))
        self.field.show()

    def _open(self) -> None:
        if self.release is not None:
            QDesktopServices.openUrl(QUrl(self.release.page))

    def _skip(self) -> None:
        if self.release is not None:
            self._settings.setValue(SKIPPED_KEY, self.release.tag)
        self.release = None
        self.field.hide()

    def wait(self) -> None:
        """For tests: let an ask in flight finish."""
        if self._worker is not None:
            self._worker.wait()


class CheckDialog(QDialog):
    """Help > Check for Updates...: the answer, the release page when there is a newer
    one, and the automatic check's setting with what it contacts."""

    def __init__(self, outcome: str, release=None, settings=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Check for Updates"))
        self._settings = settings or _settings()
        layout = QVBoxLayout(self)
        running = _running()
        if outcome == "newer":
            text = tr("Afterglow {version} is available. You have {running}.",
                      version=release.version, running=running)
        elif outcome == "latest":
            text = tr("You have the latest Afterglow ({running}).", running=running)
        else:
            text = tr("Could not check for updates - GitHub did not answer. Check the internet "
                      "connection and try again later.")
        self.answer = QLabel(text)
        self.answer.setWordWrap(True)
        layout.addWidget(self.answer)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        self.page = None
        if outcome == "newer":
            self.page = QPushButton(tr("Open the release page"))
            self.page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(release.page)))
            buttons.addButton(self.page, QDialogButtonBox.ButtonRole.ActionRole)
        self.automatic = QCheckBox(tr("Check for updates automatically"))
        self.automatic.setChecked(automatic_on(self._settings))
        self.automatic.toggled.connect(lambda on: set_automatic(on, self._settings))
        layout.addSpacing(8)
        layout.addWidget(self.automatic)
        note = QLabel(translated(WHAT_IT_CONTACTS))
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(buttons)
        self.setMinimumWidth(420)


def check_now(parent, fetch=updates.fetch, settings=None):
    """Ask at once and say the answer, whatever the setting. The dialog, shown."""
    from .background import Cancelled, call
    store = settings or _settings()
    running = _running()
    release = None
    try:
        release = call(parent, tr("Asking GitHub for the newest release..."),
                       lambda: fetch(running), title=tr("Check for Updates"))
    except Cancelled:
        return None
    except Exception:                               # noqa: BLE001 - said as "could not"
        outcome = "failed"
    else:
        store.setValue(SEEN_KEY, release.tag)
        outcome = "newer" if updates.is_newer(release.tag, running) else "latest"
    dialog = CheckDialog(outcome, release, store, parent)
    dialog.show()
    return dialog
