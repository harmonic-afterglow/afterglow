"""The main window: menu bar, tabs, project load and save."""

import logging
import sys
import json
import re
from pathlib import Path

from ..qt.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QLabel,
    QMainWindow, QMessageBox, QRadioButton, QTabWidget, QVBoxLayout
)
from ..qt.QtCore import QRectF, QSettings, QSize, Qt, QTimer, QUrl
from ..qt.QtGui import (QAction, QDesktopServices, QIcon, QIconEngine,
                         QPainter, QPixmap)
from ..qt.QtSvg import QSvgRenderer

from . import problem_box
from .language import month_name
from ..i18n import tr, translated, trn
from .project import new_project as empty_project

from .constants import (EZHEX_OPEN_FILTER, EZHEX_PATTERNS, USB_LINK_ASK_KEY,
                        USB_LINK_CHOICE_KEY, USB_LINK_UPDATE_SEEN_KEY, user_files, user_folder)
from .project import drop_retired_fields, retire_new_devices
from .rf_routing import rf_receivers
from .source_settings import SourcePreferences, SourceSettingsDialog
from .remote_bar import ChooseRemoteDialog, MigrationDialog
from .status_bar import ProjectStatusBar
from .tabs import (
    ActivitiesTab, DevicesTab, SettingsTab, UpdateTab, project_remote, remote_profiles)
from .widgets import load_repo_templates


def start_summary(adopted: dict) -> str:
    """One short sentence for what the start did (``{kind: [notes]}``): the status bar
    shows that, and the log each note with its folders."""
    library = adopted.get("library") or []
    themes = adopted.get("themes") or []
    if library:
        return tr("Library brought over from an earlier version - Help > Show log file lists it")
    if any(note.startswith("could not") for note in themes):
        return tr("An example theme could not be copied - Help > Show log file says why")
    if any(note.startswith("updated") for note in themes):
        return tr("Example themes updated")
    if themes:
        return tr("Example themes copied")
    return ""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Afterglow")
        # The editors' size: tall enough for the longest Remote Settings page whole (it
        # scrolls in a smaller window), never more than the screen has room for.
        size = QSize(900, 640)
        if self.screen() is not None:
            size = size.boundedTo(self.screen().availableGeometry().size())
        self.resize(size)

        from .default_remote import default_remote_id, default_remote_skin
        self.project   = empty_project(default_remote_id(), default_remote_skin())
        from .. import paths
        from .activity_buttons import previous_prepared_dir
        # Earlier versions kept the library and logos in application data. Brought into
        # Documents/Afterglow once, here, before anything reads them.
        # A folder that cannot be made - Windows' Controlled folder access, a read-only
        # Documents - must not stop the window opening: `_folder_access_check` then says
        # why nothing can be saved, which a crash on first start never let it do.
        from .. import themes
        self._adopted = {}
        for step, kind in (
                (lambda: paths.adopt_previous_library(previous_prepared_dir()), "library"),
                (paths.prepare_user_folders, None),
                (lambda: paths.user_library("devices").mkdir(parents=True, exist_ok=True),
                 None),
                (themes.seed_examples, "themes")):
            try:
                done = step()
            except OSError as exc:
                logging.getLogger(__name__).warning("user folder: %s", exc)
                continue
            if kind and done:
                self._adopted.setdefault(kind, []).extend(done)
        library = paths.user_library()
        self.templates = (load_repo_templates(library) if (library / "devices").is_dir()
                          else [])
        self.source_preferences = SourcePreferences.load()
        self._project_path = None
        self._dirty = False
        # a copy kept before a write, noted for the next start until it is saved or given
        # up; and, for one opened again after a crash, the file it was a version of
        from ..project_backups import Unsaved
        self._unsaved = Unsaved()
        self._kept_from = None

        # Build tabs
        self.tabs = QTabWidget()
        # Pages of the window, not a box inside it: no frame of their own. macOS keeps its
        # centred segmented tabs, which document mode would turn into a flat strip;
        # there the title bar's own line is what goes (`_join_title_bar`), and the
        # box under the tabs (`PagesWithoutBox`).
        self.tabs.setDocumentMode(sys.platform != "darwin")
        if sys.platform == "darwin":
            from .ui_helpers import pages_without_box
            self._tabs_style = pages_without_box()
            self.tabs.setStyle(self._tabs_style)
        # Clicks and Ctrl+Tab switch tabs. Taking keyboard focus as well only had Breeze
        # and Oxygen underline the current tab's name from the moment the window opened.
        self.tabs.tabBar().setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.devices_tab = DevicesTab(
            self.project, self.templates, source_preferences=self.source_preferences)
        self.activities_tab = ActivitiesTab(self.project)
        self.settings_tab = SettingsTab(self.project)
        self.update_tab   = UpdateTab(self.project, self.settings_tab)

        self.tabs.addTab(self.devices_tab,    tr("Devices"))
        self.tabs.addTab(self.activities_tab, tr("Activities"))
        self.tabs.addTab(self.settings_tab,   tr("Remote Settings"))
        self.tabs.addTab(self.update_tab,     tr("Flash"))

        self.devices_tab.changed.connect(self.activities_tab.refresh)
        self.devices_tab.changed.connect(self._mark_dirty)
        self.activities_tab.changed.connect(self._mark_dirty)
        self.settings_tab.changed.connect(self._settings_changed)
        self.update_tab.keep_before_write = self.keep_before_write
        self.update_tab.flash_succeeded.connect(self._retire_flashed_devices)
        self.update_tab.migrate_requested.connect(self.change_remote)

        self.setCentralWidget(self.tabs)
        # What the project is and whether it is saved, along the bottom. The remote is
        # there too: every tab follows it, and clicking it migrates the whole project.
        self.status = ProjectStatusBar()
        self.status.remote_clicked.connect(self.change_remote)
        self.status.contents_clicked.connect(
            lambda: self.tabs.setCurrentWidget(self.devices_tab))
        self.status.file_clicked.connect(self._open_project_folder)
        self.status.saved_clicked.connect(self.save_project)
        self.status.space_clicked.connect(self._show_detail)
        self.status.limits_clicked.connect(self._show_space)
        self._detail = None
        self.setStatusBar(self.status)
        # a newer release, when there is one: a field of its own (update_check)
        from .update_check import UpdateCheck
        self.update_check = UpdateCheck(self.status, parent=self)
        # How much of the remote the project takes: built in the background after each
        # change, measured against the remote's limits (space.py, space_meter.py)
        from .space_meter import SpaceMeter
        self._space = {"report": None, "problem": "", "stale": False, "remote": None,
                       "limits": []}
        self.space_meter = SpaceMeter(user_folder("generated"), self)
        self.space_meter.stale.connect(self._space_stale)
        self.space_meter.measured.connect(self._space_measured)
        # files the project uses (logos, themes) edited elsewhere: measured again when
        # the window is used again
        QApplication.instance().applicationStateChanged.connect(self._space_recheck)
        self._setup_menu()
        self._show_state()
        self._show_tabs()
        # what the start did, in a sentence; each step, with its folders, in the log
        said = start_summary(self._adopted)
        if said:
            from ..applog import LOG
            for note in (note for notes in self._adopted.values() for note in notes):
                LOG.info("start-up: %s", note)
            self.status.showMessage(said, 15000)


    # Menu bar
    def _setup_menu(self):
        mb = self.menuBar()

        file_menu = mb.addMenu(tr("File"))

        def _act(text, slot, shortcut=None, role=QAction.MenuRole.NoRole):
            a = QAction(text, self)
            # said rather than left to Qt, which on macOS goes by the entry's words
            a.setMenuRole(role)
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(shortcut)
            return a

        # Written out rather than QKeySequence.StandardKey, which is empty for some keys
        # on some platforms (Quit, on several Linux desktops). Qt shows Ctrl as Cmd on
        # macOS, so these are the usual keys there too.
        file_menu.addAction(_act(tr("New Project"),       self.new_project,     "Ctrl+N"))
        file_menu.addAction(_act(tr("Open Project..."),     self.open_project,    "Ctrl+O"))
        file_menu.addAction(_act(tr("Import .ezhex..."),    self.import_ezhex,    "Ctrl+I"))
        file_menu.addAction(_act(tr("Save Project"),      self.save_project,    "Ctrl+S"))
        file_menu.addAction(_act(tr("Save Project As..."),  self.save_project_as, "Ctrl+Shift+S"))
        file_menu.addAction(_act(tr("Export Shareable Project..."), self.export_bundle,
                                 "Ctrl+Shift+E"))
        file_menu.addAction(_act(tr("Export .ezhex..."), self.export_ezhex, "Ctrl+E"))
        file_menu.addAction(_act(tr("Show Earlier Versions..."), self.show_backups))
        file_menu.addSeparator()
        # It was reached only by clicking the remote's name in the status bar.
        file_menu.addAction(_act(tr("Change Remote..."), lambda: self.change_remote()))
        file_menu.addSeparator()
        file_menu.addAction(_act(tr("Exit"), self.close, "Ctrl+Q",
                                 QAction.MenuRole.QuitRole))

        settings_menu = mb.addMenu(tr("Settings"))
        settings_menu.addAction(_act(tr("Device Sources..."), self.configure_sources))
        # Only where there is a link to set up. The startup offer stops asking after a
        # failure or a "don't ask again", and without a way back that would be a
        # one-way door - somebody who dismissed the password prompt once could never
        # reach it again.
        from .. import usb_link
        if usb_link.applicable():
            settings_menu.addAction(_act(tr("Remote connection..."), self.setup_usb_link))
        from .. import windows_driver
        if windows_driver.applicable():
            settings_menu.addAction(_act(tr("Remote connection..."), self.usb_driver))
        settings_menu.addAction(_act(tr("Flash a Configuration File..."), self.flash_file))
        if len(remote_profiles()) > 1:
            settings_menu.addAction(_act(tr("Default Remote..."), self.choose_default_remote))
        # only once there is a second language; the remote's is on Remote Settings
        from . import language
        if language.offered():
            settings_menu.addAction(_act(tr("Window Language..."),
                                         lambda: language.language_dialog(self)))

        help_menu = mb.addMenu(tr("Help"))
        help_menu.addAction(_act(tr("Connecting a Remote..."), lambda: connection_help(self)))
        help_menu.addAction(_act(tr("Show log file"), self._show_log))
        help_menu.addAction(_act(tr("Save a Problem Report..."), self._save_problem_report))
        help_menu.addAction(_act(tr("Check for Updates..."), self.check_for_updates))
        help_menu.addAction(_act(tr("About"), self._about,
                                 role=QAction.MenuRole.AboutRole))

    def check_for_updates(self):
        """Ask GitHub now, whatever the automatic setting, and say the answer."""
        from .update_check import check_now
        self._update_dialog = check_now(self)

    def setup_usb_link(self):
        """Re-open the startup offer on demand, whatever was answered before."""
        _usb_link_offer(self, forced=True)

    def usb_driver(self):
        """How the remote is connected, and switching it either way (Windows)."""
        from .usb_driver import driver_dialog
        driver_dialog(self)

    def flash_file(self):
        """Write any configuration file, such as a backup, as `concordance -C` would."""
        from .flash_file import flash_file_dialog
        # it writes a file, not this project, but a crash would take unsaved work with it
        flash_file_dialog(self, user_folder("generated"),
                          lambda: not self._dirty or self.keep_before_write())

    def configure_sources(self):
        dialog = SourceSettingsDialog(self.source_preferences, self)
        if dialog.exec():
            self.source_preferences = dialog.preferences()
            self.source_preferences.save()
            self.devices_tab.source_preferences = self.source_preferences

    # Saved state
    def _mark_dirty(self):
        self._dirty = True
        self._show_state()

    def _settings_changed(self):
        """Into the project at once, so the space bar measures the theme, the pictures and
        the language chosen, not those of the last save."""
        self.settings_tab.save()
        self._mark_dirty()

    def _mark_clean(self):
        self._dirty = False
        self._show_state()

    def _show_state(self):
        """The title and the status bar, from the project, its file and whether it is
        saved. Qt shows `[*]` as an asterisk while the window is marked modified."""
        name = Path(self._project_path).name if self._project_path else tr("Untitled")
        if name == "project.json":
            name = Path(self._project_path).parent.name
        self.setWindowTitle(tr("{name}[*] - Afterglow", name=name))
        self.setWindowModified(self._dirty)
        self.status.show_project(self.project, self._project_path, self._profile(),
                                 self._dirty)
        self._measure_space()

    def _measure_space(self):
        """Hand the project to the space meter; its build brings the count limits too."""
        profile = self._profile()
        if profile is None:
            self.status.show_space(None, False, "", "", [])
            return
        if self._space["remote"] != profile.id:
            self._space.update(report=None, problem="", remote=profile.id, limits=[])
        self.space_meter.consider(self.project, profile)
        self._show_space_state()

    def _show_space_state(self):
        from .. import remotes, space
        profile = self._profile()
        model = ""
        if profile is not None and space.measures(profile):
            skin = (self.project.get("settings") or {}).get("skin")
            model = remotes.model_name(profile, skin)
        state = self._space
        self.status.show_space(state["report"], state["stale"], state["problem"], model,
                               state["limits"])

    def _space_recheck(self, state):
        from ..qt.QtCore import Qt
        if state == Qt.ApplicationState.ApplicationActive:
            self.space_meter.recheck()

    def _space_stale(self):
        self._space["stale"] = True
        self._show_space_state()

    def _space_measured(self, report, problem, rows):
        # a build that could not be measured keeps no earlier number: it may be another
        # project's, or from before a change that broke the build
        self._space.update(report=report, problem=problem, stale=False, limits=rows)
        self._show_space_state()
        if self._detail is not None and self._detail.isVisible():
            from .. import space_detail
            profile = self._profile()
            if profile is None or not space_detail.available(profile):
                self._detail.close()                # another remote: nothing to split
            else:
                self._detail.refresh(self.project, report)   # again if it changed

    def _show_space(self):
        """The bar or the marker clicked: each measure, and the counts nearest a limit."""
        from .. import remotes
        from .space_bar import SpacePopup
        state, profile = self._space, self._profile()
        report = state["report"]
        if profile is None or (report is None and not state["limits"]):
            return
        skin = (self.project.get("settings") or {}).get("skin")
        popup = SpacePopup(self, report, self.status.limits.limits,
                           remotes.model_name(profile, skin))
        anchor = self.status.space if self.status.space.isVisible() else self.status.limits
        popup.show_above(anchor)
        self._space_popup = popup

    def _show_detail(self):
        """The bar clicked: what takes the space, where the remote's builds can be split;
        else the popup."""
        from .. import remotes, space_detail
        profile = self._profile()
        # open at once even while the bar still measures: the window says Measuring...
        # and takes the bar's build when it arrives (it did nothing, then or later)
        if profile is None or not space_detail.available(profile):
            self._show_space()
            return
        if self._detail is not None and self._detail.isVisible():
            self._detail.raise_()
            self._detail.activateWindow()
            return
        from .space_detail import DetailDialog
        skin = (self.project.get("settings") or {}).get("skin")
        report = self._space["report"]
        self._detail = DetailDialog(
            self, self.project, user_folder("generated"), remotes.model_name(profile, skin),
            numbers=({r.kind: r.used for r in report.readings}
                     if report is not None and not self._space["stale"] else None))
        self._detail.open_owner.connect(self._open_owner)
        self._detail.show()

    def _open_owner(self, key):
        """A device or activity double-clicked in what takes the space: its editor."""
        kind, ident = key
        items = self.project.get("devices" if kind == "device" else "activities") or []
        index = next((i for i, item in enumerate(items) if str(item.get("id")) == ident),
                     None)
        if index is None:
            return
        self.raise_()
        self.activateWindow()
        if kind == "device":
            self.tabs.setCurrentWidget(self.devices_tab)
            self.devices_tab.edit_device(index)
        else:
            self.tabs.setCurrentWidget(self.activities_tab)
            self.activities_tab.edit_activity(index)

    def _open_project_folder(self):
        if self._project_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._project_path).parent)))

    def _remote_busy(self) -> bool:
        """While the remote is being talked to, the window stays open and the project
        stays in it: closing tore the worker thread down part-way through a write, which
        leaves the remote showing an error until it is written again. True means stay."""
        operation = self.update_tab.running_operation()
        if operation is None:
            return False
        # the build before a write is part of the write: the file it makes is what goes
        if operation in ("write", "build", "flash"):
            text = tr("Afterglow is writing to the remote. Stopping part-way would leave it "
                      "without a working configuration until it is written again.\n\nWait for the "
                      "write to finish; the Flash tab shows how far it has got.")
        else:
            from .busy import doing
            text = doing(operation) + " " + tr(
                "Wait for it to finish; the Flash tab or its own window shows how far it has "
                "got.")
        QMessageBox.information(self, tr("The remote is busy"), text)
        return True

    def _keep_or_discard_changes(self) -> bool:
        """Before the project is replaced: save, discard, or stay. False means stay."""
        if self._remote_busy():
            return False
        if not self._dirty:
            return True
        answer = QMessageBox.question(
            self, tr("Unsaved Changes"),
            tr("This project has unsaved changes. Save them first?"),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Save:
            self.save_project()
            return not self._dirty               # a cancelled Save As keeps us here
        return answer == QMessageBox.StandardButton.Discard

    def keep_before_write(self) -> bool:
        """Put the project on screen on disk before the remote is written. False: it
        could not be, and the person called the write off."""
        from .. import problems, project_backups
        self.settings_tab.save()
        owner = self._project_path or self._kept_from
        try:
            kept = project_backups.keep_before_write(
                self.project, owner, self._suggested_project_path().stem)
        except Exception as exc:               # noqa: BLE001 - whatever it was, ask
            logging.getLogger(__name__).warning("keeping the project before a write: %s",
                                                exc, exc_info=True)
            why = (problems.why_not_written(exc) if isinstance(exc, OSError)
                   else problems.sentence_start(str(exc)))
            box = QMessageBox(QMessageBox.Icon.Warning, tr("Flash to Remote"), problems.say(
                "write.project_not_kept", why=why,
                folder=str(project_backups.folder_for(owner))), parent=self)
            write = box.addButton(tr("Write anyway"), QMessageBox.ButtonRole.AcceptRole)
            cancel = box.addButton(QMessageBox.StandardButton.Cancel)
            box.setDefaultButton(cancel)
            box.exec()
            return box.clickedButton() is write
        if kept is not None and (self._dirty or (owner and not Path(owner).exists())):
            self._unsaved.note(kept, owner)
        return True

    def _project_replaced(self):
        """Another project is on screen: the last one was saved or given up."""
        self._unsaved.drop()
        self._kept_from = None

    def _retire_flashed_devices(self, device_ids):
        """Make a successful flash's one-time device flags durable in the project."""
        if not retire_new_devices(self.project, device_ids):
            return
        self.devices_tab.refresh()
        if self._project_path:
            self._write_project(self._project_path)
        else:
            # An imported or never-saved project has nowhere safe to write without
            # asking. Keep the change in memory and let the normal close prompt save it.
            self._mark_dirty()

    # The remote
    def _profile(self):
        from .. import remotes
        try:
            return remotes.for_project(self.project)
        except LookupError:
            return None

    def _show_tabs(self):
        """The tabs this project's remote has, as its profile lists them."""
        profile = self._profile()
        offered = profile.tabs if profile else ("devices", "flash")
        for name, tab in (("devices", self.devices_tab), ("activities", self.activities_tab),
                          ("settings", self.settings_tab), ("flash", self.update_tab)):
            self.tabs.setTabVisible(self.tabs.indexOf(tab), name in offered)

    def _reload_tabs(self):
        """Everything shown depends on the project and on its remote; redraw it all."""
        # another project: the bar's last number was the other one's (it showed greyed
        # while this one was measured), and this one is measured even if it is the same
        self._space.update(report=None, problem="", limits=[])
        self.space_meter.forget()
        self._show_state()
        self._show_tabs()
        self.devices_tab.refresh()
        self.activities_tab.refresh()
        self.settings_tab.refresh()
        self.update_tab.refresh()
        # another project, or this one for another remote: the last build's log was not
        # this one's ("Building for Harmony 900" still showed after moving it to a 550)
        self.update_tab.log_box.clear()

    def _choose_remote(self, title, intro, exclude=None, preselect=True):
        """(remote id, skin) chosen, or None. ``exclude`` is a (remote id, skin) - the
        model the project is for - left out of the list; its other models are not."""
        from .default_remote import default_remote_id, default_remote_skin
        choices = remote_profiles()
        if exclude is not None and all(len(p.skins) <= 1 for p in choices
                                       if p.id == exclude[0]):
            choices = [p for p in choices if p.id != exclude[0]]
        if not choices:
            QMessageBox.information(
                self, title, tr("There is no other remote Afterglow can build for yet."))
            return None
        dialog = ChooseRemoteDialog(choices, title, intro, self,
                                    selected=default_remote_id(),
                                    selected_skin=default_remote_skin(),
                                    known=remote_profiles(), exclude=exclude,
                                    preselect=preselect)
        if not dialog.exec() or not dialog.chosen():
            return None
        return dialog.chosen(), dialog.chosen_skin()

    def change_remote(self, target_id=None, target_skin=None):
        """Move the project to another remote: review what changes, save it as new."""
        from .. import migrate, remotes
        if self._remote_busy():
            return
        source = self._profile()
        source_skin = (self.project.get("settings") or {}).get("skin")
        if not target_id:
            # which remote it is for now, as the list leaves that one out; and nothing
            # chosen for you - it highlighted the default remote
            now = (tr("This project is for the {model}.",
                      model=remotes.model_name(source, source_skin)) + " "
                   if source else "")
            chosen = self._choose_remote(
                tr("Change remote"),
                now + tr("Move it to another remote. Devices, activities and settings are checked "
                         "against what that remote can do; you see every change before anything is "
                         "saved, and this project is left as it is."),
                exclude=(source.id, source_skin) if source else None, preselect=False)
            if not chosen:
                return
            target_id, target_skin = chosen
        self.settings_tab.save()
        target = remotes.get(target_id)
        try:
            migrated, report = migrate.migrate(self.project, target, target_skin)
        except Exception as exc:
            problem_box.report(self, tr("Change Remote"), exc, "change_remote")
            return
        if target_skin in target.skins:
            migrated.setdefault("settings", {})["skin"] = target_skin
        if not MigrationDialog(source, target, report, self, source_skin=source_skin,
                               target_skin=target_skin).exec():
            return
        # named after the remote it is for now, as a new project is: the old name with
        # each remote added grew to "ora-900-harmony-525-harmony-650.json"
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save the moved project"), str(self._suggested_project_path(migrated)),
            tr("JSON Project (*.json);;All (*)"))
        if not path:
            return
        migrated.get("settings", {}).pop("out_file", None)   # its build is not this one's
        self.project.clear()
        self.project.update(migrated)
        self._project_path = path
        self._reload_tabs()
        if not self._write_project(path):
            # the moved project is only in the window: say so, as the close prompt will
            self._mark_dirty()
            return
        from .default_remote import offer_after_change
        offer_after_change(self, target, skin=migrated.get("settings", {}).get("skin"))

    def start_with_default_remote(self, remote_id):
        """The startup project is for the remote just chosen, if nothing was done in it."""
        untouched = not self._project_path and not self._dirty and \
            not self.project.get("devices") and not self.project.get("activities")
        from .default_remote import default_remote_skin
        profile = self._profile()
        same = profile and profile.id == remote_id and \
            (self.project.get("settings") or {}).get("skin") == default_remote_skin()
        if not remote_id or not untouched or same:
            return
        self.project.clear()
        self.project.update(empty_project(remote_id, default_remote_skin()))
        self._reload_tabs()

    def choose_default_remote(self):
        from .default_remote import choose_default_remote
        self.start_with_default_remote(choose_default_remote(self))

    # Project I/O
    def new_project(self):
        if not self._keep_or_discard_changes():
            return
        project = empty_project()
        # Asked only when there is a choice to make; with one remote, it is that one.
        if len(remote_profiles()) > 1:
            chosen = self._choose_remote(
                tr("New project"), tr("Which remote is this project for?"))
            if not chosen:
                return
            project = empty_project(*chosen)
        self.project.clear()
        self.project.update(project)
        self._project_path = None
        self._dirty = False
        self._project_replaced()
        self._reload_tabs()

    def open_project(self):
        from .. import project_bundle
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Open Project"), str(user_folder("projects")),
            tr("Projects (*.json *{suffix});;Shareable project (*{suffix});;JSON Project "
               "(*.json);;All (*)", suffix=project_bundle.SUFFIX))
        if not path or not self._keep_or_discard_changes():
            return
        if path.lower().endswith(project_bundle.SUFFIX):
            self.open_bundle(path)
            return
        try:
            self._load_project_file(path)
        except Exception as e:
            problem_box.report(self, tr("Open Project"), e, "open", path)

    def _load_project_file(self, path, rewrite: bool = True):
        """Show the project saved at `path`. Raises if it cannot be read; on failure the
        window is left on an empty project rather than half of a broken one."""
        from .. import project_devices, recording_repair
        from .. import problems
        data = Path(path).read_bytes()
        try:
            raw = json.loads(data.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            if problems.looks_like_a_project(data):
                raise problems.Problem(problems.damaged_project(path),
                                       problems._technical(exc)) from exc
            raise
        if not isinstance(raw, dict) or not {"devices", "activities", "settings"} & set(raw):
            # JSON, but not a project: a list, or another program's file
            raise problems.Problem(problems.say("file.not_project",
                                                file=f"'{Path(path).name}'"))
        raw = drop_retired_fields(raw)
        native = project_devices.native_only(raw)
        typed = project_devices.typed_values_as_numbers(raw)
        from collections import Counter
        changes = Counter()
        data = project_devices.normalise_project(raw, changes=changes)
        repaired = recording_repair.repair(data)
        self._project_replaced()
        try:
            self.project.clear()
            self.project.update(data)
            self._project_path = str(path)
            self._dirty = False
            self._reload_tabs()
        except Exception:
            self.project.clear()
            self.project.update(empty_project())
            self._project_path = None
            self._dirty = False
            self._reload_tabs()
            raise
        if rewrite:                              # an earlier version is not the project
            _remember_project(self._project_path)
        self._say_dangling()
        converted = native - project_devices.native_only(self.project)
        updates = [f"{count} {kind}" + ("s" if count != 1 else "")
                   for kind, count in changes.items()]
        if converted > 0 or repaired > 0 or typed > 0:
            # Commands kept in a remote's own code (an older Afterglow left RC5/RC6 that
            # way) were made portable on reading, and recordings an older Afterglow
            # rendered wrongly became their protocols again; keep that, so the file says
            # what the window does. The save backs the old file up first, as every save does.
            # An earlier version (rewrite=False) is never written over: it is opened as
            # this project's, unsaved, and its caller marks it so.
            # A repair must not silently save a change to keys or inputs along with it.
            if changes or not rewrite or not self._write_project(path):
                self._mark_dirty()
            from ..applog import LOG
            if converted > 0:
                LOG.info("opening %s: converted %d command(s) to portable protocols, so "
                         "they work on every remote", path, converted)
            if repaired > 0:
                LOG.info("opening %s: repaired %d command(s) recorded from an older "
                         "Afterglow build; they are protocols again", path, repaired)
            if typed > 0:
                LOG.info("opening %s: read %d typed address or command value(s) as the "
                         "hexadecimal the editor shows", path, typed)
            total = converted + repaired + typed
            updates.insert(0, (
                trn("Converted {n} command", "Converted {n} commands", total)
                if total == converted else
                trn("Repaired {n} command", "Repaired {n} commands", total)
                if total == repaired else
                trn("Read {n} command", "Read {n} commands", total) if total == typed else
                trn("Updated {n} command", "Updated {n} commands", total)))
        elif changes and rewrite:
            self._mark_dirty()
        if changes:
            from ..applog import LOG
            LOG.info("opening %s: %s", path, ", ".join(updates))
            self.status.showMessage(
                tr("On open, project settings changed - save to keep them or see Help > Show log "
                   "file"),
                15000)
        elif updates:
            action = (tr("save to keep changes") if self._dirty or not rewrite else
                      tr("saved the previous version in Backups"))
            self.status.showMessage(updates[0] + " - " + action, 15000)

    def _say_dangling(self):
        """Say once, without waiting for an answer, what the opened project names but no
        longer has. Opening changes nothing: it is Save's warning and the build that
        leave a missing command out, and nothing is lost by opening a file."""
        from .. import project_references
        self._dangling_box = None
        said = project_references.dangling_said(self.project)
        if said is None:
            return
        from ..applog import LOG
        LOG.info("opened project names what it does not have:\n%s", said)
        box = QMessageBox(QMessageBox.Icon.Information, tr("Missing commands or devices"),
                          said, QMessageBox.StandardButton.Ok, self)
        box.setModal(False)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._dangling_box = box
        box.show()

    def reopen_last_project(self) -> bool:
        """Open the project worked on last time. Never raises: a project that was moved,
        deleted or broken is reported in the status bar and an empty one shown."""
        path = str(QSettings("Afterglow", "Afterglow").value(LAST_PROJECT_KEY, "") or "")
        if not path:
            return False
        if not Path(path).is_file():
            _remember_project(None)
            from ..applog import LOG
            LOG.info("the last project, %s, is not there any more", path)
            self.status.showMessage(
                tr("The last project, {name}, is not there any more", name=Path(path).name), 15000)
            return False
        try:
            self._load_project_file(path)
        except Exception as exc:                 # noqa: BLE001 - start-up must go on
            from ..applog import LOG
            LOG.warning("could not reopen %s: %s", path, exc, exc_info=True)
            # no guess at why here: File > Open Project says it in full
            self.status.showMessage(
                tr("Could not reopen {name} - File > Open Project says why", name=Path(path).name),
                15000)
            return False
        if not self.status.currentMessage():     # what opening it said comes first
            self.status.showMessage(tr("Reopened {name}", name=Path(path).name), 5000)
        return True

    def show_backups(self):
        """Open the folder of this project's earlier versions, to open one from there."""
        from .. import project_backups
        owner = self._project_path or self._kept_from
        if not owner and not project_backups.history(None):
            QMessageBox.information(
                self, tr("Earlier versions"),
                tr("Earlier versions are kept each time a project is saved. Save this one first."))
            return
        folder = project_backups.folder_for(owner)
        if not project_backups.history(owner):
            QMessageBox.information(
                self, tr("Earlier versions"),
                tr("No earlier version of this project yet. Each time it is saved, the version it "
                   "replaces is kept in\n{folder}", folder=folder))
            return
        current = self._project_path
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Open an earlier version"), str(folder), tr("JSON Project (*.json)"))
        if not path or not self._keep_or_discard_changes():
            return
        try:
            self._load_project_file(path, rewrite=False)
        except Exception as e:
            problem_box.report(self, tr("Open an Earlier Version"), e, "open", path)
            return
        # The earlier version is this project's, unsaved: Save puts it back in place of
        # the current one (which is kept as a backup in turn), not into Backups. One kept
        # before a write and never saved has no file: Save asks where.
        self._project_path = current
        if current:
            _remember_project(current)
        self._kept_from = owner
        self._mark_dirty()
        self.status.showMessage(
            tr("Opened the version saved in {name} - save to keep it", name=Path(path).name), 15000)

    def offer_unsaved_project(self) -> bool:
        """After an Afterglow that ended without closing: the project it kept before a
        write, if that holds changes no saved file has, opened as an unsaved project or
        not. Whether one was opened."""
        from .. import project_backups
        opened = False
        for left in project_backups.left_behind():
            if opened:                   # one at a time: the next start offers the rest
                left.release()
                continue
            if not self._wants_unsaved(left):
                left.drop()
                continue
            try:
                self._load_project_file(left.copy, rewrite=False)
            except Exception as exc:                 # noqa: BLE001 - start-up must go on
                problem_box.report(self, tr("Unsaved Project"), exc, "open", left.copy)
                left.drop()
                continue
            opened = True
            self._project_path = None
            self._kept_from = left.project_path      # where Save As starts
            self._unsaved.note(left.copy, left.project_path)     # this window's now
            left.drop()
            self._mark_dirty()
            self.status.showMessage(
                tr("Opened the project kept before the last write - save to keep it"), 15000)
        return opened

    def _wants_unsaved(self, left) -> bool:
        when = left.kept_at
        # tr: a day and a time of day; {month} is the month's name
        when = tr("{day} {month} {year} at {time}", day=when.day, month=month_name(when.month),
                  year=when.year, time=f"{when:%H:%M}")
        from .. import project_backups
        what = (tr("It is '{project}' as it was on {when}, with changes that had not been saved. "
                   "It opens as an unsaved project, and your own file stays as it is:\n{file}",
                   project=project_backups.name_of(left.project_path), when=when,
                   file=left.project_path)
                if left.project_path else
                tr("It is a project that had never been saved, as it was on {when}. It opens as an "
                   "unsaved project.", when=when))
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("Unsaved project"))
        box.setText(tr("Afterglow did not close normally. Open the project it kept just before "
                       "writing to the remote?"))
        box.setInformativeText(
            what + "\n\n" + tr("If you do not open it, it stays with the earlier versions (File > "
                               "Show Earlier Versions...) in\n{folder}", folder=left.copy.parent))
        yes = box.addButton(tr("Open"), QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton(tr("Do not open"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(yes)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    def open_bundle(self, path):
        """Unpack a shareable project into a folder of its own and work on it there."""
        from .. import project_bundle
        stem, parent = Path(path).stem, user_folder("projects")
        folder, n = parent / stem, 2
        while folder.exists():                      # never unpack over an earlier copy
            folder, n = parent / f"{stem}-{n}", n + 1
        try:
            data = project_bundle.open_bundle(path, folder)
            from .. import recording_repair
            repaired = recording_repair.repair(data)
        except Exception as exc:
            problem_box.report(self, tr("Open Project"), exc, "open", path)
            return
        self.project.clear()
        self.project.update(drop_retired_fields(data))
        self._project_path = str(folder / "project.json")
        self._project_replaced()
        self._reload_tabs()
        if not self._write_project(folder / "project.json"):
            self._mark_dirty()          # only in the window; the failure was said
            return
        QMessageBox.information(
            self, tr("Shareable project"),
            tr("Opened {name}. It is saved as its own project in\n{folder}\nso the file you were "
               "sent is left as it was.", name=Path(path).name, folder=folder)
            + ("\n\n" + trn("{n} command recorded from an older Afterglow build was repaired; it "
                            "is a protocol again.",
                            "{n} commands recorded from an older Afterglow build were repaired; "
                            "they are protocols again.",
                            repaired) if repaired else ""))

    def export_bundle(self):
        """One file holding the project and everything it needs to build anywhere."""
        from .. import project_bundle
        self.settings_tab.save()
        stem = Path(self._project_path).stem if self._project_path else "project"
        if stem == "project" and self._project_path:
            stem = Path(self._project_path).parent.name
        suggested = user_folder("projects") / f"{stem}{project_bundle.SUFFIX}"
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export Shareable Project"), str(suggested),
            tr("Shareable project (*{suffix})", suffix=project_bundle.SUFFIX))
        if not path:
            return
        if not path.lower().endswith(project_bundle.SUFFIX):
            path += project_bundle.SUFFIX
        base = Path(self._project_path).parent if self._project_path else user_files()
        try:
            notes = project_bundle.export(self.project, path, base_dir=base)
        except Exception as exc:
            problem_box.report(self, tr("Export Shareable Project"), exc, "export_bundle")
            return
        QMessageBox.information(
            self, tr("Export Shareable Project"),
            tr("Saved {name}. It holds the project, its pictures and every protocol its devices "
               "use, so it builds on any computer with Afterglow.", name=Path(path).name)
            + ("\n\n" + trn("{n} thing was added or left out to make that so.",
                            "{n} things were added or left out to make that so.",
                            len(notes))
               if notes else ""))

    def export_ezhex(self):
        """Build the project to a file of the user's choosing, without writing it.

        Flash builds on its own; this is for keeping or sharing the file itself. The
        build is shown on the Flash tab, where its log is."""
        if not self.update_tab.can_build():
            return
        self.settings_tab.save()
        suggested = self.update_tab.out_path()
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export .ezhex"), str(suggested), tr("Harmony Config (*.ezhex)"))
        if not path:
            return
        if not path.lower().endswith(".ezhex"):
            path += ".ezhex"
        self.tabs.setCurrentWidget(self.update_tab)
        self.update_tab.export_to(Path(path))

    def import_ezhex(self):
        """Import an existing .ezhex: its devices and activities, and on a remote that has
        them its RF blasters (so devices can be routed to a known base station), as an
        editable project. Nothing is left beside the file (importer.import_file)."""
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Import .ezhex"), str(user_folder("dumps")),
            translated(EZHEX_OPEN_FILTER, patterns=EZHEX_PATTERNS))
        if not path or not self._keep_or_discard_changes():
            return
        try:
            from ..importer import import_file
            imported = import_file(path)
            data = imported.project
            # A remote that keeps no protocols hands back what Afterglow built for it as
            # recordings; the ones an older release rendered wrongly become their
            # protocols again, from where this computer still has them.
            from .. import recording_repair
            repaired = recording_repair.repair(data)
            # Rebuild on the imported tree and keep its (possibly exotic) IrProto verbatim;
            # The imported devices and activities are kept; the config is rebuilt from
            # the scaffold rather than from the imported tree, so nothing unmodelled
            # rides along from the remote it came off.
            data["settings"].pop("template", None)
            data["settings"].pop("base_dir", None)
            data["settings"].pop("keep_base_irproto", None)
            self.project.clear()
            self.project.update(data)
            self._project_path = None
            self._project_replaced()
            self._dirty = True                   # imported, and not saved anywhere yet
            self._reload_tabs()
            # Everything this config can teach goes into the library: unseen protocols,
            # the devices' command sets, any recorded waveforms. Without it the knowledge
            # stays in one project file, and a config using an unknown protocol cannot be
            # rebuilt.
            learned, report = "", None
            try:
                from ..library import learn, summarise
                report = learn(self.project, path)
                learned = tr("Learned into the library:") + "\n" + summarise(report)
                from .. import paths
                self.templates[:] = load_repo_templates(paths.user_library())
            except Exception:                              # never block an import
                logging.getLogger(__name__).exception("adding %s to the library", path)
                from .. import problems
                learned = problems.say("import.library_not_updated")
            n_rec = len(rf_receivers(self.project))
            parts = [tr("Imported {devices} and {activities} from {file}.",
                        devices=trn("{n} device", "{n} devices", len(self.project["devices"])),
                        activities=trn("{n} activity", "{n} activities",
                                       len(self.project["activities"])),
                        file=Path(path).name)]
            # Blasters only mean something on a remote that has them.
            if "rf_blasters" in project_remote(self.project).settings_fields:
                parts.append(
                    trn("Found {n} RF blaster base station - each device's 'IR output' picker "
                        "now lists it.",
                        "Found {n} RF blaster base stations - each device's 'IR output' picker "
                        "now lists them.",
                        n_rec) if n_rec else
                    tr("No RF blaster base was configured; all devices emit from the remote's "
                       "front IR."))
            if repaired:
                parts.append(trn("Repaired {n} command an older Afterglow build had recorded "
                                 "into this remote; it is a protocol again.",
                                 "Repaired {n} commands an older Afterglow build had recorded "
                                 "into this remote; they are protocols again.",
                                 repaired))
            if learned:
                parts.append(learned)
            # what could not be carried over, as the backend said it
            if imported.warnings:
                parts.append(tr("Not carried over:") + "\n" + "\n".join(
                    f"- {note}" for note in imported.warnings))
            _log_import(path, parts, report, imported.warnings)
            QMessageBox.information(self, tr("Import Complete"), "\n\n".join(parts))
        except Exception as e:
            problem_box.report(self, tr("Import .ezhex"), e, "import", path)
            return
        # a remote that keeps no maker or model: what its devices are, if wanted
        try:
            from .device_lookup import offer_after_import
            if offer_after_import(self, self.project):
                self.devices_tab.refresh()
                self.activities_tab.refresh()
        except Exception:                                  # the import itself stands
            logging.getLogger(__name__).exception("looking up %s's devices failed", path)

    def save_project(self):
        if self._project_path:
            self._write_project(self._project_path)
        else:
            self.save_project_as()

    def _suggested_project_path(self, project=None) -> Path:
        """Where Save As starts: the project's own file, else one named after its remote
        that is not taken yet - "Harmony 550.json". It suggested "project.json", which the
        window names after its folder, so every project saved that way was "Projects".
        `project`: one not yet in the window (a moved copy), named after its remote."""
        if project is None and (self._project_path or self._kept_from):
            return Path(self._project_path or self._kept_from)
        from .. import remotes
        project = self.project if project is None else project
        try:
            profile = remotes.for_project(project)
        except LookupError:
            profile = None
        skin = (project.get("settings") or {}).get("skin")
        name = remotes.model_name(profile, skin) if profile else "Project"
        # "Harmony 600 / 650 / 665" when the project names no model: not folders
        name = " ".join(re.sub(r'[\\/:*?"<>|]', "-", name).split())
        folder = user_folder("projects")
        path, number = folder / f"{name}.json", 2
        while path.exists():
            path, number = folder / f"{name} ({number}).json", number + 1
        return path

    def save_project_as(self):
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save Project As"), str(self._suggested_project_path()),
            tr("JSON Project (*.json);;All (*)"))
        if path:
            # a name typed without its extension is still a project the Open dialog lists
            if not Path(path).suffix:
                path += ".json"
            if self._write_project(path):
                self._project_path = path
                # the title and status bar were drawn before the path was known, and
                # still said "Untitled" and "Not saved yet" after the save
                self._show_state()

    def _write_project(self, path) -> bool:
        """Save the project to ``path``, whole or not at all; False, said, if it failed.
        Written beside it first and moved over it, so a crash or a full disk part-way
        leaves the previous version where it was, not half of the new one."""
        from .. import project_backups, recording_repair
        self.settings_tab.save()
        try:
            project_backups.back_up(path)    # the version this save replaces
        except OSError as exc:               # a backup is a kindness, not a condition
            logging.getLogger(__name__).warning("backup of %s: %s", path, exc)
        recording_repair.stamp(self.project)
        target = Path(path)
        try:
            project_backups.write_whole(target, json.dumps(self.project, indent=2))
        except OSError as exc:
            from .. import problems
            logging.getLogger(__name__).warning("saving %s: %s", target, exc, exc_info=True)
            why = problems.why_not_written(exc)
            QMessageBox.warning(
                self, tr("Save Project"),
                problems.say("save.failed", folder=str(target.parent), why=why))
            return False
        self._mark_clean()
        self._unsaved.drop()
        _remember_project(str(path))
        self.status.showMessage(tr("Saved {name}", name=Path(path).name), 5000)
        return True

    def _save_problem_report(self):
        """One file to attach to a report: the log, libconcord's part of it, what this
        is and the remote last connected - the project only if the person ticks it."""
        from .problem_report import save_problem_report
        save_problem_report(self, self.project)

    def _show_log(self):
        """Open the folder that holds the log, for attaching it to a bug report."""
        from ..qt.QtCore import QUrl
        from ..qt.QtGui import QDesktopServices

        from .. import applog
        log = applog.path()
        if not log.exists():
            QMessageBox.information(self, tr("Log file"),
                                    tr("Nothing has been logged yet. It will be at:\n{file}",
                                       file=log))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(log.parent)))
        QMessageBox.information(
            self, tr("Log file"),
            tr("The log is {name} in the folder that opened:\n{file}\n\nAttach it when you "
               "report a problem.", name=log.name, file=log))

    def _about(self):
        # Deliberately no list of supported remotes. It is in the README, and the
        # application answers the question better by reading the model off whatever is
        # plugged in.
        from ..qt.QtCore import QSize

        box = QMessageBox(self)
        box.setWindowTitle(tr("About"))
        box.setIconPixmap(_about_icon().pixmap(QSize(72, 72)))
        from .. import __version__

        box.setText(
            tr("<b>Afterglow</b> {version}<br><br>Sets up universal remote controls whose "
               "manufacturer's service has shut down. Builds and projects stay on this computer. "
               "Optional online device sources fetch only catalogue records you choose to search "
               "or import, and once a day Afterglow asks github.com for its newest release (Help > "
               "Check for Updates turns that off).<br><br>Free software, GPL-3.0-or-later. Some "
               "artwork and data files are Logitech's and are not covered by that licence - see "
               "the NOTICE.md in the icons, scaffolds and library/remotes folders.",
               version=__version__))
        box.exec()

    def closeEvent(self, event):
        if not self._keep_or_discard_changes():
            event.ignore()
            return
        self._unsaved.drop()
        self._stop_builds()
        if self._detail is not None:
            self._detail.close()
        event.accept()

    def _stop_builds(self, msecs: int = 5000) -> None:
        """For the window closing: the bar's measure and the breakdown are both stopped
        first, then waited for together - one may be waiting on the other's lock. One
        that does not end in time (it was inside a library call): the window goes now,
        the application ends when the build does."""
        import time
        threads = [thread for thread in (
            self.space_meter.cancel(),
            self._detail.cancel_build() if self._detail is not None else None)
            if thread is not None]
        deadline = time.monotonic() + msecs / 1000
        late = [thread for thread in threads
                if not thread.wait(max(0, int((deadline - time.monotonic()) * 1000)))]
        if late:
            self.hide()
            for thread in late:
                thread.wait()
def _folder_access_check(parent) -> None:
    """Say why nothing can be saved, when Windows Security is the reason.

    Checked on every start, not once: the block comes and goes with a setting outside
    Afterglow, and while it is on, every save fails with a message that names a missing
    file rather than the protection.
    """
    from .. import folder_access
    folder = folder_access.blocked_folder()
    while folder is not None:
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("Afterglow cannot save its files"))
        box.setText(tr("Windows is not letting Afterglow save in\n{folder}", folder=folder))
        box.setInformativeText(
            tr("This is usually Windows Security's ransomware protection (Controlled folder "
               "access), which guards Documents from programs it does not know. Until Afterglow is "
               "allowed, saving a project, a backup or a built configuration there fails - "
               "sometimes as \"File not found\".\n\nTo allow it: Open Windows Security, choose "
               "\"Allow an app through Controlled folder access\", then Add an allowed app and "
               "pick {program} in\n{folder}\n\nOr click Allow on the Windows Security notice when "
               "it appears. Then press Try again.", program=Path(sys.executable).name,
               folder=Path(sys.executable).parent))
        open_settings = box.addButton(
            tr("Open Windows Security"), QMessageBox.ButtonRole.ActionRole)
        retry = box.addButton(tr("Try again"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is open_settings:
            QDesktopServices.openUrl(QUrl(folder_access.RANSOMWARE_PROTECTION))
        elif box.clickedButton() is not retry:
            return
        folder = folder_access.blocked_folder()


LAST_PROJECT_KEY = "ui/last_project"


def _remember_project(path) -> None:
    """The project to reopen next time; None forgets it."""
    settings = QSettings("Afterglow", "Afterglow")
    if path:
        settings.setValue(LAST_PROJECT_KEY, str(path))
    else:
        settings.remove(LAST_PROJECT_KEY)


def _driver_reminder(parent) -> None:
    """Say once, where the platform needs it, that a driver must be installed first.

    Only the first time per platform: a warning on every launch is one people learn to
    dismiss without reading, which is worse than not showing it. The Flash tab keeps the
    full explanation for anyone who wants it again.

    Not a blocker - authoring and building need no driver, and someone editing a
    configuration should not be stopped by a dialog about hardware.
    """
    from .. import concord

    # Driven by whether a driver is needed, not by whether the platform is proven.
    # Windows is proven *and* still needs Logitech's driver installed first; gating on
    # the status hid the notice the moment the platform started working.
    if not concord.needs_driver():
        return
    settings = QSettings("Afterglow", "Afterglow")
    if str(settings.value("ui/driver_reminder_shown_for", "")) == sys.platform:
        return

    connection_help(parent)
    settings.setValue("ui/driver_reminder_shown_for", sys.platform)
    settings.sync()


# Logitech's servers are gone; this is the archived installer, opened by the "Get the
# driver software" button below.
DRIVER_DOWNLOAD = "https://archive.org/details/logitech-harmony-software-7-8"


def connection_help(parent) -> None:
    """How to get a remote talking to this computer, step by step.

    Shown once at first start where a driver is needed, and from Help at any time. It
    used to say only "install the official drivers, see the README", and that is where
    people stopped: which software, where from now, and what to press once it is in.
    """
    from .. import concord
    steps = []
    # Logitech's driver is the way only on Windows. On a Mac it is never the answer: its
    # driver crashes on macOS 13 and later, a 5xx/600/One family remote needs none, and a
    # 900, 1000 or 1100 is reached through Afterglow's own libconcord, which every macOS
    # download carries - missing only in a copy run from source.
    logitech = concord.needs_driver() and sys.platform == "win32"
    if logitech:
        steps.append(
            tr("Install Logitech Harmony Remote Software 7.8. Afterglow only needs its USB driver "
               "- you never have to open it, and it cannot sign in any more."))
    elif concord.needs_driver() and sys.platform == "darwin":
        steps.append(
            tr("This copy of Afterglow has no libconcord of its own, which it needs to reach a "
               "remote on a Mac: use the macOS download from the Releases page (from source, point "
               "AFTERGLOW_LIBCONCORD at Afterglow's libconcord). Logitech's driver is not needed, "
               "and it crashes on macOS 13 and later."))
    steps += [
        tr("Plug the remote in and wait until its screen says it is connected over USB."),
        tr("In Afterglow, open the Flash tab and press Check Connection."),
    ]
    if sys.platform == "win32" and not concord.needs_driver():
        steps.append(
            tr("The first time, Afterglow offers to turn on direct access. Accept, and allow the "
               "change when Windows asks; Logitech's software is not needed."))
    steps += [
        tr("Press Read from Remote to save what is on it now. Keep that file: it is how you get "
           "back to where you started."),
    ]
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Information)
    box.setWindowTitle(tr("Connecting a remote"))
    # Numbered plain lines: an HTML list took Qt's list margins and indent, so the steps
    # sat low and far right of the icon with empty bands above and below them.
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText("\n\n".join(f"{n}. {step}" for n, step in enumerate(steps, 1)))
    download = (box.addButton(tr("Get the driver software"), QMessageBox.ButtonRole.ActionRole)
                if logitech else None)
    ok = box.addButton(QMessageBox.StandardButton.Ok)
    box.setEscapeButton(ok)              # the title bar's close works too (it was greyed)
    box.exec()
    if download is not None and box.clickedButton() is download:
        QDesktopServices.openUrl(QUrl(DRIVER_DOWNLOAD))


def _usb_link_offer(parent, forced: bool = False) -> None:
    """Offer, once, to set up the Linux connection: direct access where our libconcord
    has it, otherwise the network link that comes up by itself.

    The remote waits for a DHCP lease that only arrives if something runs
    `harmony_net.sh` as root, so on Linux flashing simply does not work until someone
    does. That is a bad thing to discover from a failed flash, and a worse thing to
    discover from a *partly* failed one.

    Deliberately not asked when there is nothing to ask: an installed rule or a running
    helper means the link is already handled, and `usb_link.should_ask` is checked before
    the preference so that installing the rule ends the question without the user having
    had to tick anything.

    `forced` is the Settings menu entry, which asks regardless of both - it is the way
    back for anyone who declined, dismissed a password prompt, or ticked the box.

    A rule an earlier Afterglow installed and this one ships changed is the exception to
    "Don't ask again": it is asked about once for each change, since an outdated rule can
    stop the remote being found at all.

    Never blocks authoring. Declining is a supported answer and is remembered.
    """
    from .. import usb_link

    settings = QSettings("Afterglow", "Afterglow")
    outdated = usb_link.outdated()
    if not forced:
        if not usb_link.should_ask():
            return
        update_unasked = bool(outdated) and settings.value(
            USB_LINK_UPDATE_SEEN_KEY, "", type=str) != usb_link.shipped_version()
        if settings.value(USB_LINK_ASK_KEY, False, type=bool) and not update_unasked:
            return

    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("Remote connection"))
    layout = QVBoxLayout(dialog)
    direct_possible = usb_link.direct_possible()
    if outdated == "direct":
        headline = tr("Direct access was set up by an earlier version of Afterglow, and its rule "
                      "has changed since. Without the update Afterglow may not be able to open "
                      "your remote. Updating asks for your password once.")
    elif direct_possible and usb_link.direct_state() == usb_link.CURRENT:
        headline = tr("Direct access is already on. You can set it up again if the remote is not "
                      "found.")
    elif direct_possible:
        headline = tr("Afterglow can talk to the remote over USB itself - direct access. It is "
                      "faster and more reliable than the old network link, which needs a DHCP "
                      "helper running and can be disturbed by the network manager. Turning it on "
                      "asks for your password once.")
    elif usb_link.rule_state() == usb_link.CURRENT:
        headline = tr("The network link is already installed. You can reinstall it if something is "
                      "not working.")
    elif usb_link.rule_state() == usb_link.STALE:
        headline = tr("An older version of the network link is installed and needs replacing.")
    else:
        headline = tr("A Harmony waits for this computer to give it a network address, which needs "
                      "one privileged helper. Without it, flashing will not work.")
    label = QLabel(headline)
    label.setWordWrap(True)
    layout.addWidget(label)

    direct = QRadioButton(tr("Direct access (recommended, asks for your password once)"))
    permanent = QRadioButton(tr("The network link, the old way (asks for your password once)"))
    session = QRadioButton(tr("The network link for this session only (asks each time)"))
    decline = QRadioButton(tr("Neither - Afterglow may not reach the remote"))
    choices = ([direct] if direct_possible else []) + [permanent, session, decline]
    choices[0].setChecked(True)
    for button in choices:
        layout.addWidget(button)

    never = QCheckBox(tr("Don't ask again"))
    layout.addWidget(never)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
    buttons.accepted.connect(dialog.accept)
    layout.addWidget(buttons)
    dialog.exec()
    if outdated:
        # Asked about this change; the next one is asked about again.
        settings.setValue(USB_LINK_UPDATE_SEEN_KEY, usb_link.shipped_version())

    # Recorded before acting: someone who ticks the box and then has the password prompt
    # fail has still said they do not want to be asked, and asking again next launch
    # would be overriding them at the worst moment.
    if never.isChecked():
        settings.setValue(USB_LINK_ASK_KEY, True)

    # Remembered whichever way it went, because it changes what a later failure means.
    # Someone who asked for the link and then flashes without it running has hit
    # something that went wrong; someone who declined has not, and telling them the same
    # thing on every button would be nagging about a decision they already made.
    choice = ("direct" if direct.isChecked() else "udev" if permanent.isChecked()
              else "session" if session.isChecked() else "declined")
    settings.setValue(USB_LINK_CHOICE_KEY, choice)
    settings.sync()

    if decline.isChecked():
        return
    ok, message = (usb_link.install_direct() if direct.isChecked()
                   else usb_link.install_rule() if permanent.isChecked()
                   else usb_link.start_helper())
    if not ok:
        # Whatever went wrong - a dismissed password prompt, no agent, a failed install -
        # say so and then stop asking at startup. Repeating an unanswered question every
        # launch is how a dialog becomes something people close without reading, and
        # Settings -> Remote connection is always there for a second attempt.
        settings.setValue(USB_LINK_ASK_KEY, True)
        settings.sync()
        QMessageBox.warning(
            parent, tr("The connection was not set up"),
            message + "\n\n" + tr("Afterglow will not ask again at startup. You can try again "
                                  "from Settings > Remote connection."))
        return
    QMessageBox.information(parent, tr("Remote connection"), message)


# Which drawing to use, by the pixel size actually being drawn. Below 32px these are
# separate files, not scaled copies: a tapered ray ends in a sub-pixel point and
# disappears, and the squiggle's crossings merge into a blob.
ICON_STEPS = ((20, "afterglow-icon-16.svg"),
              (28, "afterglow-icon-24.svg"),
              (40, "afterglow-icon-32.svg"),
              (10 ** 6, "afterglow-icon.svg"))


def _icon_source(pixels: int):
    """The drawing intended for `pixels`, as a path."""
    from .. import paths

    for limit, name in ICON_STEPS:
        if pixels < limit:
            return paths.branding(name)
    return paths.branding(ICON_STEPS[-1][1])


class _MarkIconEngine(QIconEngine):
    """Renders the mark at whatever size is asked for, from the right drawing.

    A `QIcon` full of fixed pixmaps cannot serve a fractionally scaled desktop. At 150%
    the titlebar wants 24 physical pixels for a 16-logical icon, at 125% it wants 20, and
    no fixed set covers every factor - so the compositor upscales the nearest bitmap, and
    that resampling is what puts colour fringes on the edges.

    Rendering from SVG on demand removes the resampling: whatever size is requested is
    drawn at that size. `paint` is the important half, because Qt hands it a painter
    already carrying the device pixel ratio, so a scaled desktop gets a vector-sharp icon
    rather than a stretched bitmap.

    The per-size drawings are kept: the source is chosen by the size being drawn, so 16px
    still gets the drawing made for 16px.
    """

    def __init__(self):
        super().__init__()
        self._cache = {}

    def _renderer(self, pixels: int):
        source = _icon_source(pixels)
        if source not in self._cache:
            renderer = QSvgRenderer(str(source)) if source.is_file() else None
            self._cache[source] = renderer if renderer and renderer.isValid() else None
        return self._cache[source]

    def paint(self, painter, rect, mode, state):
        renderer = self._renderer(min(rect.width(), rect.height()))
        if renderer is not None:
            renderer.render(painter, QRectF(rect))

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def scaledPixmap(self, size, mode, state, scale):
        # `scale` is the device pixel ratio. Render at the physical size and label the
        # pixmap, so Qt draws it 1:1 instead of stretching it. `size` is logical in the
        # Qt 6 the Windows bundle ships and physical already in the Linux bundle's: it
        # was multiplied again, a 25-pixel icon at 125%.
        if _scaled_size_is_physical():
            physical = QSize(max(1, size.width()), max(1, size.height()))
        else:
            physical = QSize(max(1, int(size.width() * scale)),
                             max(1, int(size.height() * scale)))
        pixmap = QPixmap(physical)
        pixmap.fill(Qt.GlobalColor.transparent)
        renderer = self._renderer(min(physical.width(), physical.height()))
        if renderer is not None:
            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()
        pixmap.setDevicePixelRatio(scale)
        return pixmap

    def availableSizes(self, mode=None, state=None):
        return [QSize(s, s) for s in (16, 22, 24, 32, 48, 64, 128, 256)]

    def clone(self):
        return _MarkIconEngine()


_PHYSICAL_SIZES = None


def _scaled_size_is_physical() -> bool:
    """Whether this Qt hands `QIconEngine.scaledPixmap` the size in physical pixels.
    Qt 6 releases differ, so it is asked once: a 16-pixel icon at twice the scale
    arrives as 16 or as 32."""
    global _PHYSICAL_SIZES
    if _PHYSICAL_SIZES is None:
        from ..qt import QT5
        _PHYSICAL_SIZES = False
        if not QT5:         # Qt 5's QIcon has no ratio overload; it asks in logical
            seen = []

            class _Probe(QIconEngine):
                def paint(self, painter, rect, mode, state):
                    pass

                def pixmap(self, size, mode, state):
                    return QPixmap(1, 1)

                def scaledPixmap(self, size, mode, state, scale):
                    seen.append(size.width())
                    return QPixmap(1, 1)

                def clone(self):
                    return _Probe()
            probe = _Probe()
            QIcon(probe).pixmap(QSize(16, 16), 2.0)
            _PHYSICAL_SIZES = seen[:1] == [32]
    return _PHYSICAL_SIZES


def _set_application_icon(app) -> None:
    """The icon windows and the taskbar show. Not in the macOS app: there Qt's window
    icon becomes the Dock's, over the icon the bundle carries for macOS (Assets.car, the
    Icon Composer one) - the test Mac's Dock showed the bare mark, not the Mac icon - and
    a Mac title bar shows no icon. Run from source on a Mac there is no bundle icon, so
    the mark is still set: better than Python's."""
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        return
    app.setWindowIcon(_application_icon())


def _about_icon():
    """The icon About shows. In the macOS app the one the bundle carries for macOS (its
    .icns, compiled from the same Icon Composer icon as the Dock's): the bare mark there
    read as another app's icon beside the Dock's (seen on the test Mac). Everywhere else,
    and if the bundle's cannot be read, the window icon."""
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        from ..qt.QtGui import QIcon
        icns = Path(sys.executable).resolve().parents[1] / "Resources" / "afterglow.icns"
        if icns.is_file():
            icon = QIcon(str(icns))
            if not icon.isNull():
                return icon
    return _application_icon()


def _application_icon():
    """The window icon. Vector, so it is sharp at any scale factor."""
    from .. import paths

    missing = [name for _, name in ICON_STEPS if not paths.branding(name).is_file()]
    if missing:
        # An empty icon is not a blank titlebar - the window manager substitutes its own
        # generic application icon, which reads as a rendering fault rather than a
        # missing file.
        print(f"Warning: window icon incomplete, missing {sorted(set(missing))} "
              f"under {paths.branding()}")
    return QIcon(_MarkIconEngine())


class _ObjC:
    """The few Objective-C runtime calls the title bar needs, made through ctypes."""

    def __init__(self, lib):
        import ctypes
        self._ctypes = ctypes
        self._lib = lib
        lib.sel_registerName.restype = ctypes.c_void_p
        lib.sel_registerName.argtypes = [ctypes.c_char_p]
        lib.objc_getClass.restype = ctypes.c_void_p
        lib.objc_getClass.argtypes = [ctypes.c_char_p]

    def send(self, receiver, selector, *args, restype=None, argtypes=()):
        ctypes = self._ctypes
        send = self._lib.objc_msgSend
        send.restype = ctypes.c_void_p if restype is None else restype
        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p, *argtypes]
        return send(receiver, self._lib.sel_registerName(selector), *args)

    def cls(self, name):
        return self._lib.objc_getClass(name)

    def selector(self, name):
        return self._lib.sel_registerName(name)

    def string(self, text):
        """An NSString, for the AppKit calls that take one."""
        return self.send(self.cls(b"NSString"), b"stringWithUTF8String:", text,
                         argtypes=(self._ctypes.c_char_p,))


def _objc_runtime():
    import ctypes
    import ctypes.util
    path = ctypes.util.find_library("objc")
    if not path:
        return None
    try:
        return _ObjC(ctypes.CDLL(path))
    except (OSError, AttributeError):
        return None


def _palette_is_dark(palette) -> bool:
    """Dark when the window's text is lighter than the window behind it: true of a dark
    system palette and of any dark palette set on the app, whatever its colours."""
    return palette.window().color().lightness() < palette.windowText().color().lightness()


def _join_title_bar(window, runtime=None):
    """On macOS, run the title bar straight on into the tabs below it, in the window's
    own light or dark.

    The title bar is made transparent over a window background in the colour Qt paints
    the tabs' row with, and its separator line is dropped, so nothing divides the two.
    Qt has no setting for either, so they are set on the NSWindow directly (the
    separator from macOS 11; older systems keep the line).

    The window's appearance is set to dark or light Aqua from the palette as well, so
    the title, the window buttons and the bar's own material match the window under
    them: the title bar of a dark window stayed light. Both are set again whenever the
    palette changes - not only when the system scheme does (Qt 6.5's
    colorSchemeChanged), as the palette may turn dark only after the window first shows,
    and the legacy Qt 5 builds have no scheme signal at all.
    """
    if sys.platform != "darwin":
        return
    import ctypes
    from ..qt.QtCore import QEvent, QObject, QTimer
    runtime = runtime or _objc_runtime()
    if runtime is None:
        return
    send = runtime.send

    nswindow = send(int(window.winId()), b"window")      # winId is the NSView
    if not nswindow:
        return
    send(nswindow, b"setTitlebarAppearsTransparent:", True, argtypes=(ctypes.c_bool,))
    separator = b"setTitlebarSeparatorStyle:"
    if send(nswindow, b"respondsToSelector:", runtime.selector(separator),
            restype=ctypes.c_bool, argtypes=(ctypes.c_void_p,)):
        send(nswindow, separator, 1,                     # NSTitlebarSeparatorStyleNone
             argtypes=(ctypes.c_long,))

    def paint():
        palette = window.palette()
        # DarkAqua is macOS 10.14; on 10.13 (the legacy build) there is no dark
        # appearance to ask for, `appearanceNamed:` answers nil and the window keeps
        # the system's.
        name = (b"NSAppearanceNameDarkAqua" if _palette_is_dark(palette)
                else b"NSAppearanceNameAqua")
        appearance = send(runtime.cls(b"NSAppearance"), b"appearanceNamed:",
                          runtime.string(name), argtypes=(ctypes.c_void_p,))
        if appearance:
            send(nswindow, b"setAppearance:", appearance, argtypes=(ctypes.c_void_p,))
        colour = palette.window().color()
        nscolour = send(runtime.cls(b"NSColor"),
                        b"colorWithSRGBRed:green:blue:alpha:",
                        colour.redF(), colour.greenF(), colour.blueF(), 1.0,
                        argtypes=(ctypes.c_double,) * 4)
        send(nswindow, b"setBackgroundColor:", nscolour, argtypes=(ctypes.c_void_p,))

    class _Repaint(QObject):
        def eventFilter(self, _watched, event):
            if event.type() in (QEvent.Type.PaletteChange,
                                QEvent.Type.ApplicationPaletteChange):
                paint()
            return False

    window._title_bar_repaint = _Repaint(window)
    window.installEventFilter(window._title_bar_repaint)
    paint()
    QTimer.singleShot(0, paint)          # once more, after the first palette settles
    changed = getattr(QApplication.styleHints(), "colorSchemeChanged", None)
    if changed is not None:
        changed.connect(lambda _scheme: paint())


def _error_notice(window):
    """Say, without stopping anything, that something went wrong and where the details
    are. One notice at a time: a fault that repeats on every repaint opens one box."""
    shown = []

    def notice(error):
        if shown and shown[0].isVisible():
            return
        from .. import problems
        from .problem_box import show
        said = problems.Said(problems.say("fault"), str(error), fault=True,
                             headline=problems.say("doing.other"))
        shown[:] = [show(window, tr("Something went wrong"), said, modal=False)]
    return notice


def main():
    from .. import applog
    applog.setup()
    applog.catch_crashes()
    from ..certificates import use_system_store
    use_system_store()
    from ..qt import prepare_application
    prepare_application()
    app = QApplication(sys.argv)
    app.setApplicationName("Afterglow")
    app.setOrganizationName("Afterglow")
    from . import language
    language.apply(app)                  # before anything says a word
    # before any worker thread starts: a cycle collected on one deletes widgets there
    from .garbage import collect_on_gui_thread
    collect_on_gui_thread()
    from .background import keep_window_answering
    keep_window_answering()
    # what an Afterglow that was killed or crashed left in its work folder
    from .. import work_folder
    work_folder.sweep()
    from .ui_helpers import keep_wrapped_labels_whole, let_form_fields_grow
    let_form_fields_grow(app)
    keep_wrapped_labels_whole(app)
    # Held for this process's lifetime so the session USB helper can tell when the last
    # window has gone; see `usb_link.hold_instance_lock`.
    from .. import usb_link
    usb_link.hold_instance_lock()
    _set_application_icon(app)

    win = MainWindow()
    applog.LISTENERS.append(_error_notice(win))
    win.show()
    _join_title_bar(win)
    _folder_access_check(win)
    _driver_reminder(win)
    _usb_link_offer(win)
    if not win.offer_unsaved_project() and not win.reopen_last_project():
        from .default_remote import ask_at_first_start
        win.start_with_default_remote(ask_at_first_start(win))
    # after the window and whatever it asked at start: never in their way
    QTimer.singleShot(5000, win.update_check.start)
    sys.exit(app.exec())


def _log_import(path, parts, report, warnings) -> None:
    """The import's report in the log file, whole: the dialog shortens what was learned
    ("..."), and a tester looking for the rest found nothing in the log."""
    log = logging.getLogger(__name__)
    log.info("import of %s: %s", path, parts[0] if parts else "")
    for key, title in (("devices", "new device"), ("protocols", "new protocol"),
                       ("captures", "new capture"), ("known_devices", "known device"),
                       ("unresolved_protocols", "protocol with assumed fields")):
        for item in (report or {}).get(key) or []:
            log.info("import: %s: %s", title, item)
    for note in warnings or []:
        log.info("import: not carried over: %s", note)
