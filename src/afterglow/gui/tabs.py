"""The four workflow tabs: Devices, Activities, Remote Settings and Flash."""

import sys
from pathlib import Path

from ..qt.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFormLayout, QLineEdit, QComboBox,
    QSpinBox, QFileDialog, QMessageBox, QTextEdit, QListWidget, QMenu,
    QListWidgetItem, QAbstractItemView, QCheckBox,
    QProgressBar
)
from ..qt.QtCore import Qt, pyqtSignal
from ..qt.QtGui import QColor, QFontDatabase, QPainter, QPalette

from .build_service import BuildWorker as ConfigBuildWorker
from . import log_style
from .project import (mark_device_new, new_device_ids)

from .activity_wizard import ActivityEditor, ActivityWizard, one_activity_a_button
from .activity_buttons import know_project_pictures, know_project_settings
from .icons import pixmap as type_pixmap
from .constants import user_folder
from .device_editor import DeviceEditor
from .device_wizard import DeviceWizard
from .rf_routing import rf_get, rf_label, rf_set
from .drag_rows import RowDragger, moved_list
from .widgets import bold, sep
from .sections import _scrolled
from .ui_helpers import icon_button, keep_sheet_live
from .symbols import icon as symbol
from .. import project_devices, vocabulary
from ..i18n import tr, translated, trn
from ..project_devices import ROLE_NAMES


def saved_text(project) -> str:
    """The project as its file would say it: an editor's OK that leaves this the same
    changed nothing, and marks nothing unsaved."""
    import json
    return json.dumps(project, indent=2, default=str)


def project_remote(project):
    """The profile this project is built for - the one the whole window follows."""
    from .. import remotes
    return remotes.for_project(project or {})


HOVER_SHARE = 0.14     # how much of the selection colour a hovered row takes


def hover_colour(palette: QPalette) -> QColor:
    """A faint highlight for the row under the pointer: the theme's selection colour
    (Highlight) blended a little into the list's own background (Base). Read from the
    palette, so it follows light and dark and the platform's accent, and stays far from
    the selection colour itself."""
    base = palette.color(QPalette.ColorRole.Base)
    over = palette.color(QPalette.ColorRole.Highlight)
    mix = lambda a, b: round(a + (b - a) * HOVER_SHARE)
    return QColor(mix(base.red(), over.red()), mix(base.green(), over.green()),
                  mix(base.blue(), over.blue()))


class _RowCard(QWidget):
    """A row of a card list, highlighted while the pointer is anywhere over it - its
    Edit and menu buttons included, since they are part of it. Painted here rather than
    by a style sheet on the list, which the macOS native style does not draw."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hovered = False

    def enterEvent(self, event):
        self.hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        if self.hovered:
            painter = QPainter(self)
            painter.fillRect(self.rect(), hover_colour(self.palette()))
            painter.end()
        super().paintEvent(event)


class DeviceCard(_RowCard):
    """Single device row displayed in the list."""
    def __init__(self, spec, on_edit, on_delete, parent=None, project=None, on_find=None,
                 on_duplicate=None):
        super().__init__(parent)
        self.spec = spec
        self.project = project
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 12, 8, 12)
        layout.addWidget(_grip())

        profile = project_remote(project)
        labels = profile.device_types
        # A remote with no device types (a 5xx: its menus draw no icons) shows no type
        # and no icon - not the raw id a device brought from another remote, nor the
        # stand-in an import gave it. One whose menus draw no icon for a type (the 650,
        # the 700) shows its type in words. Neither leaves an empty column for an icon.
        if labels and profile.draws_type_icons:
            glyph = QLabel()
            glyph.setPixmap(type_pixmap(spec.get("type", ""), 34, profile))
            glyph.setFixedWidth(42)
            layout.addWidget(glyph)

        info = QVBoxLayout()
        name_lbl = bold(spec.get("label","?"))
        kind = labels.get(spec.get("type", ""), spec.get("type", "")) if labels else ""
        kind = translated(kind, vocabulary.DEVICE_TYPE)
        # Where its codes go out, only where there is a choice: a remote without RF
        # blasters says "Remote (front IR)" of every device.
        route = rf_label(project or {}, spec.get("id")) if profile.can("rf_blaster") else ""
        # Only what is known: a device imported from a configuration has no make or
        # model, and the line started with a lone dot.
        make = project_devices.make_and_model(spec.get("mfr"), spec.get("model"))
        commands = len(spec.get("commands", []))
        sub = "  -  ".join(part for part in (
            # tr: in a device's row: how many commands it has
            make, kind, trn("{n} command", "{n} commands", commands), route) if part)
        sub_lbl  = QLabel(sub)
        sub_lbl.setStyleSheet("color: gray;")
        info.addWidget(name_lbl)
        info.addWidget(sub_lbl)

        layout.addLayout(info, stretch=1)
        # Edit, and everything else in the row's menu
        actions = []
        # a device read off a remote that keeps no make or model - a Harmony One's -
        # can be looked up by what it sends (device_match)
        if on_find is not None and not make:
            actions.append(("search", tr("Find model..."), on_find,
                            tr("Look this device up in the Logitech database by the codes "
                               "it sends and its name, and pick the model it is.")))
        if on_duplicate is not None:
            actions.append(("content_copy", tr("Duplicate"), on_duplicate,
                            tr("A copy of this device with its commands and settings, to "
                               "change what differs - a second TV of the same kind.")))
        actions.append(("delete", tr("Delete"), on_delete, None))
        self.menu = _row_buttons(self, layout, on_edit, actions)


def _row_buttons(card: QWidget, layout, on_edit, actions) -> QMenu:
    """A row's Edit, and a menu of the rest - Delete and what else the row can do -
    behind a button and on a right-click: one button a row, not four. ``actions``:
    (icon name or None, text, call, tooltip or None)."""
    # a pencil, beside the menu button and the same size as it: the word made the
    # row's one action look like a form's button
    side = max(QPushButton().sizeHint().height(), 26)
    edit = icon_button(symbol("edit"), tr("Edit"), tr("Edit"), size=(side, side))
    edit.clicked.connect(on_edit)
    menu = QMenu(card)
    for icon, text, call, tip in actions:
        action = menu.addAction(text)
        if icon:
            action.setIcon(symbol(icon))
        if tip:
            action.setToolTip(tip)
        action.triggered.connect(call)
    menu.setToolTipsVisible(True)
    more = icon_button(symbol("menu"),
                       # tr: over a row's menu button; {actions} is what the menu holds
                       tr("More: {actions}", actions=", ".join(
                           text.rstrip(".") for _i, text, _c, _t in actions)),
                       tr("More"), menu=menu, size=(side, side))
    card.edit = edit
    card.more = more
    layout.addWidget(edit)
    layout.addWidget(more)
    card.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    card.customContextMenuRequested.connect(lambda pos: menu.exec(card.mapToGlobal(pos)))
    return menu


def _grip():
    """Where a card is picked up to move it."""
    from .drag_rows import Grip
    grip = Grip(18)                 # drawn from the palette: it follows a dark theme
    grip.setFixedWidth(20)
    grip.setToolTip(tr("Drag to move it: the remote lists them in this order."))
    return grip


class CardList(QListWidget):
    """Cards one under another, put in order by dragging (drag_rows)."""

    def __init__(self, moved, parent=None):
        super().__init__(parent)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setStyleSheet("QListWidget::item { border-bottom: 1px solid palette(midlight); }")
        keep_sheet_live(self)
        self._empty = QLabel(self.viewport())
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setStyleSheet("color: gray; padding: 20px;")
        self.dragger = RowDragger(self, moved)

    def fill(self, cards, empty_text):
        self.clear()
        for card in cards:
            item = QListWidgetItem()
            item.setSizeHint(card.sizeHint())
            self.addItem(item)
            self.setItemWidget(item, card)
        self._empty.setText(empty_text)
        self._empty.setVisible(not cards)
        self._place_empty()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_empty()

    def _place_empty(self):
        self._empty.setGeometry(0, 0, self.viewport().width(), 80)

    def card(self, row):
        return self.itemWidget(self.item(row))


class DevicesTab(QWidget):
    changed = pyqtSignal()

    def __init__(self, project, templates, parent=None, source_preferences=None):
        super().__init__(parent)
        self.project   = project
        self.templates = templates
        self.source_preferences = source_preferences
        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        _add_heading(top, tr("Devices"))
        top.addStretch()
        # The remote's Off button is one for the whole remote, not an activity's: it
        # switches off every device that is on. Only its order is chosen, so it sits
        # with the devices it orders.
        off_btn = QPushButton(tr("Power-off order..."))
        off_btn.setToolTip(tr("The order the remote's Off button switches devices off"))
        off_btn.clicked.connect(self.edit_off_order)
        top.addWidget(off_btn)
        add_btn = QPushButton(symbol("add"), tr("Add Device"))
        add_btn.clicked.connect(self.add_device)
        top.addWidget(add_btn)
        layout.addLayout(top)
        layout.addWidget(sep())

        self.cards = CardList(self._moved)
        layout.addWidget(self.cards)

        self.refresh()

    def refresh(self):
        self.cards.fill([
            DeviceCard(spec,
                       on_edit   = lambda _, idx=i: self.edit_device(idx),
                       on_delete = lambda _, idx=i: self.delete_device(idx),
                       project   = self.project,
                       on_find   = lambda _, idx=i: self.find_model(idx),
                       on_duplicate = lambda _, idx=i: self.duplicate_device(idx))
            for i, spec in enumerate(self.project["devices"])],
            tr("No devices yet. Click Add Device to get started."))

    def _moved(self, from_row, to_row):
        """In the order the remote lists them."""
        self.project["devices"] = moved_list(self.project["devices"], from_row, to_row)
        self.refresh()
        self.changed.emit()

    def edit_off_order(self):
        """The order the remote's Off button switches devices off (off_order.py)."""
        from .off_order import OffOrderDialog
        dialog = OffOrderDialog(self.project, self)
        if dialog.exec() and dialog.apply():
            self.changed.emit()
        dialog.deleteLater()

    def add_device(self):
        wiz = DeviceWizard(
            self.templates, self, project=self.project,
            source_preferences=self.source_preferences)
        if wiz.exec() and wiz.result_spec:
            mark_device_new(wiz.result_spec)
            self.project["devices"].append(wiz.result_spec)
            rf_set(self.project, wiz.result_spec.get("id"), wiz.rf_token())
            self.refresh()
            self.changed.emit()
        wiz.deleteLater()          # an editor is made for one use, not kept until exit

    def edit_device(self, idx):
        from .project import NEW_DEVICE_PROPERTY
        spec = self.project["devices"][idx]
        was_new = NEW_DEVICE_PROPERTY in (spec.get("properties") or {})
        wiz = DeviceEditor(
            self.templates, self, existing=spec, project=self.project,
            source_preferences=self.source_preferences)
        if wiz.exec() and wiz.result_spec:
            before = saved_text(self.project)
            # a flash that finished while the editor was open retired the device's
            # one-time "new" flag; the editor's copy must not bring it back (#31)
            if was_new and NEW_DEVICE_PROPERTY not in (spec.get("properties") or {}):
                properties = dict(wiz.result_spec.get("properties") or {})
                properties.pop(NEW_DEVICE_PROPERTY, None)
                if properties:
                    wiz.result_spec["properties"] = properties
                else:
                    wiz.result_spec.pop("properties", None)
            self.project["devices"][idx] = wiz.result_spec
            # the activities' steps, keys and buttons follow a command renamed; the
            # device itself the editor has renamed already, and a second pass moved a
            # chain of renames one step too far
            from .. import project_devices
            ours = {"id": wiz.result_spec.get("id")}
            # what used a removed command goes first, so a command renamed to its
            # name does not take its uses over (the editor said which, and asked)
            # Only when something was removed: the clean-up after a removal took every
            # empty key out of the project, and in a Sound or Picture layout an empty
            # key is one set to do nothing - an untouched Save gave it its default back
            if wiz.removed_commands():
                project_devices.remove_commands(
                    {"devices": [ours], "activities": self.project.get("activities") or []},
                    ours["id"], wiz.removed_commands())
            project_devices.rename_commands(ours, wiz.renames(),
                                            self.project.get("activities") or [])
            # and the activities switch to an input by the name it has now
            if wiz.removed_inputs():
                project_devices.remove_inputs(
                    {"devices": [ours], "activities": self.project.get("activities") or []},
                    ours["id"], wiz.removed_inputs())
            project_devices.rename_inputs(ours, wiz.input_renames(),
                                          self.project.get("activities") or [])
            # routing as it was writes nothing: a project with none would gain
            # settings "rf": "front" on every OK
            did = wiz.result_spec.get("id")
            if (wiz.rf_token() or "remote") != rf_get(self.project, did):
                rf_set(self.project, did, wiz.rf_token())
            self.refresh()
            if saved_text(self.project) != before:
                self.changed.emit()
        wiz.deleteLater()

    def duplicate_device(self, idx):
        """A copy of the device opened in its editor; saved under the original, or not
        made at all if the editor is cancelled."""
        from .rf_routing import rf_get
        from .widgets import _new_id
        original = self.project["devices"][idx]
        taken = [d.get("id") for d in self.project["devices"]]
        copy = project_devices.device_copy(self.project, original, _new_id(taken))
        wiz = DeviceEditor(
            self.templates, self, existing=copy, project=self.project,
            source_preferences=self.source_preferences)
        wiz.setWindowTitle(tr("Duplicate Device"))
        # it goes out where the original does, until told otherwise
        rf = wiz.page_identity.rf_combo
        found = rf.findData(rf_get(self.project, original.get("id")))
        if found >= 0:
            rf.setCurrentIndex(found)
        if wiz.exec() and wiz.result_spec:
            mark_device_new(wiz.result_spec)
            project_devices.place_device_copy(self.project, original, wiz.result_spec)
            rf_set(self.project, wiz.result_spec.get("id"), wiz.rf_token())
            self.refresh()
            self.changed.emit()
        wiz.deleteLater()

    def find_model(self, idx):
        """Which database model this device is, from its codes and its name: every
        model that sends them, searchable (device_lookup), the one picked named onto
        the device, and the commands it could not name called what that model calls
        them."""
        from .device_lookup import look_up
        if look_up(self, self.project, [idx], ask=False):
            self.refresh()
            self.changed.emit()

    def delete_device(self, idx):
        import copy
        from .. import project_devices
        device = self.project["devices"][idx]
        lbl = device.get("label", tr("device"))
        # what the activities would lose with it, said before anything is taken
        uses = project_devices.remove_device(copy.deepcopy(self.project), device.get("id"))
        text = tr("Remove '{device}'?", device=lbl)
        if uses:
            text += ("\n\n" + tr("These activities use it, and lose what does:") + "\n"
                     + "\n".join(f"- {line}" for line in uses))
        if QMessageBox.question(
            self, tr("Delete Device"), text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        ) == QMessageBox.StandardButton.Yes:
            if device.get("id") is None:
                del self.project["devices"][idx]
            else:
                project_devices.remove_device(self.project, device.get("id"))
            self.refresh()
            self.changed.emit()
class _Branch(QWidget):
    """The line from an activity down to one of its layouts, as a tree draws it: the
    layout is part of the activity, not one beside it."""

    STEM = 6                        # where its line comes down, from its left edge

    def __init__(self, last: bool, parent=None):
        super().__init__(parent)
        self.last = last
        self.setFixedWidth(self.STEM + 12)

    def paintEvent(self, _event):
        from ..qt.QtGui import QPainter
        painter = QPainter(self)
        from .drag_rows import grip_colour
        painter.setPen(grip_colour(self.palette()))      # Mid was near-black on dark
        x, middle = self.STEM, self.height() // 2
        painter.drawLine(x, 0, x, self.height() if not self.last else middle)
        painter.drawLine(x, middle, self.width(), middle)
        painter.end()


class ActivityCard(_RowCard):
    def __init__(self, spec, devices_by_id, on_edit, on_delete, parent=None, type_names=None,
                 remote=None, layouts=(), on_layout=None, on_duplicate=None):
        super().__init__(parent)
        self.spec = spec
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 12, 8, 12 if not layouts else 6)
        natural = outer.spacing()        # the style's, as a Devices row has
        outer.setSpacing(0)
        layout = QHBoxLayout()
        outer.addLayout(layout)
        # nested layouts take their parent's spacing: 0 would have Edit and the menu
        # button touching, and the name and its line tighter than on a Devices row
        layout.setSpacing(natural)

        layout.addWidget(_grip())
        disp_lbl = devices_by_id.get(spec.get("display",""), {}).get("label")
        ctrl_lbl = devices_by_id.get(spec.get("control",""), {}).get("label")
        # where the volume goes, when it is not the display's: a receiver an activity
        # turns up was nowhere on its row, and read as lost after a move
        vol_lbl = (devices_by_id.get(spec.get("volume") or "", {}).get("label")
                   if spec.get("volume") not in (None, spec.get("display")) else None)
        atype    = spec.get("type","VirtualTelevisionN")

        # no activity types on this remote (a 5xx): no type and no icon, as for devices;
        # types but no pictures of them (the 650, the 700): the type in words, no icon
        typed = bool(type_names)
        pictured = typed and (remote is None or remote.draws_type_icons)
        if pictured:
            glyph = QLabel()
            glyph.setPixmap(type_pixmap(atype, 34, remote))
            glyph.setFixedWidth(42)
            layout.addWidget(glyph)

        info = QVBoxLayout()
        info.setSpacing(natural)
        info.addWidget(bold(spec.get("label","?")))
        shown = translated(type_names.get(atype, atype),
                           vocabulary.ACTIVITY_TYPE) if typed else ""
        # A role the activity does not fill is left out, not shown as "?".
        sub = QLabel("  -  ".join(part for part in (
            # named as the activity's Devices page asks for them
            shown, disp_lbl and f"{translated(ROLE_NAMES['display'])}: {disp_lbl}",
            vol_lbl and f"{translated(ROLE_NAMES['volume'])}: {vol_lbl}",
            ctrl_lbl and f"{translated(ROLE_NAMES['control'])}: {ctrl_lbl}")
            if part))
        sub.setStyleSheet("color: gray;")
        info.addWidget(sub)

        layout.addLayout(info, stretch=1)
        actions = []
        if on_duplicate is not None:
            actions.append(("content_copy", tr("Duplicate"), on_duplicate,
                            tr("A copy of this activity - its devices, steps, keys and "
                               "screens - to change what differs, such as one input.")))
        actions.append(("delete", tr("Delete"), on_delete, None))
        self.menu = _row_buttons(self, layout, on_edit, actions)

        # Its Sound and Picture layouts, on a remote with those keys: each edited in a
        # window of its own, hung under the activity they belong to
        from .activity_layouts_dialog import details, summary
        devices = list(devices_by_id.values())
        self.layout_buttons = {}
        # under the activity's name, where its text starts: past the grip, and the icon
        # where the remote draws one
        indent = 20 + layout.spacing() + ((42 + layout.spacing()) if pictured else 0)
        for n, kind in enumerate(layouts):
            from .. import activity_layouts
            text, has = summary(spec, devices, kind)
            row = QHBoxLayout()
            row.setContentsMargins(indent - _Branch.STEM, 2 if n == 0 else 0, 0, 0)
            row.addWidget(_Branch(n == len(layouts) - 1))
            name = QLabel(translated(activity_layouts.TITLES[kind]))
            name.setFixedWidth(64)
            what = QLabel(text)
            what.setStyleSheet("color: gray;")
            for widget in (name, what):
                widget.setToolTip(details(spec, devices, kind))
            if not has:
                name.setStyleSheet("color: gray;")
            # a pencil, or a plus where there is none yet, under the activity's own
            # pencil and smaller: a part of it, not one beside it
            button = icon_button(
                symbol("edit" if has else "add"),
                (tr("Edit what {layout} does in this activity: the device, the keys it takes over "
                    "and its screen buttons", layout=name.text()) if has else
                 tr("Add what {layout} does in this activity: the device, the keys it takes over "
                    "and its screen buttons", layout=name.text())),
                tr("Edit") if has else tr("Add"),
                size=(self.edit.maximumWidth(), max(20, self.fontMetrics().height() + 6)),
                small=True)
            if on_layout is not None:
                button.clicked.connect(lambda _=False, k=kind: on_layout(k))
            self.layout_buttons[kind] = button
            row.addWidget(name)
            row.addWidget(what, 1)
            row.addWidget(button)
            # under Edit, with the menu's width left empty: a layout cannot be deleted
            row.addSpacing(self.more.maximumWidth() + layout.spacing())
            outer.addLayout(row)


class ActivitiesTab(QWidget):
    changed = pyqtSignal()

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        _add_heading(top, tr("Activities"))
        top.addStretch()
        add_btn = QPushButton(symbol("add"), tr("Add Activity"))
        add_btn.clicked.connect(self.add_activity)
        top.addWidget(add_btn)
        layout.addLayout(top)
        layout.addWidget(sep())

        hint = QLabel(tr("Activities group devices into one-touch tasks (e.g. 'Watch TV'). Add "
                         "your devices first, then create activities here."))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        layout.addWidget(hint)

        self.cards = CardList(self._moved)
        layout.addWidget(self.cards)

        self.refresh()

    def _moved(self, from_row, to_row):
        """In the order the remote lists them."""
        self.project["activities"] = moved_list(self.project["activities"], from_row,
                                                to_row)
        self.refresh()
        self.changed.emit()

    def _by_id(self):
        return {d["id"]: d for d in self.project["devices"]}

    def refresh(self):
        by_id = self._by_id()
        try:
            remote = project_remote(self.project)
            names = {identifier: label for label, identifier
                     in vocabulary.activity_types(remote)}
        except LookupError:
            remote, names = None, {}
        skin = (self.project.get("settings") or {}).get("skin")
        kinds = remote.layout_kinds(skin) if remote is not None else ()
        self.cards.fill([
            ActivityCard(spec, by_id,
                         on_edit   = lambda _, idx=i: self.edit_activity(idx),
                         on_delete = lambda _, idx=i: self.delete_activity(idx),
                         type_names=names, remote=remote, layouts=kinds,
                         on_layout = lambda kind, idx=i: self.edit_layout(idx, kind),
                         on_duplicate = lambda _, idx=i: self.duplicate_activity(idx))
            for i, spec in enumerate(self.project["activities"])],
            tr("No activities yet. Click Add Activity to create one."))

    def add_activity(self):
        devs = self.project["devices"]
        if not devs:
            QMessageBox.information(self, tr("No Devices"),
                                    tr("Add at least one device before creating an activity."))
            return
        know_project_pictures(self.project.get("assets"))
        know_project_settings(self.project.get("settings"))
        wiz = ActivityWizard(devs, self,
                             taken_ids=[a.get("id") for a in self.project["activities"]],
                             remote=project_remote(self.project),
                             activities=self.project["activities"])
        if wiz.exec() and wiz.result_spec:
            self._keep_assets(wiz)
            self.project["activities"].append(wiz.result_spec)
            one_activity_a_button(self.project["activities"], wiz.result_spec)
            project_devices.inputs_from_commands(self.project)
            self.refresh()
            self.changed.emit()
        wiz.deleteLater()

    def _keep_assets(self, dialog, before=None):
        """Record any picture a favourite uses, so the build copies it in.

        A favourite names its logo in the configuration; the file itself has to be put
        alongside. Without this the config referred to images that were never
        included, and the remote drew an empty favourite.
        """
        import hashlib
        import shutil
        from pathlib import Path
        # a project with no pictures says nothing about them: OK in an editor that
        # added none left it an empty list it did not have
        had = "assets" in self.project
        assets = self.project.setdefault("assets", [])
        known = {a.get("name"): a for a in assets}

        def contents(path):
            try:
                return Path(path).read_bytes()
            except OSError:
                return None
        for path in getattr(dialog, "_assets", []) or []:
            name = Path(path).name
            if name not in known:
                known[name] = {"source": str(path), "name": name}
                assets.append(known[name])
                continue
            data = contents(path)
            if data is None or data == contents(known[name].get("source") or ""):
                continue
            # A different picture under a name the project already has - an imported or
            # bundled "bbcone.png" - was dropped, and the build sent the old one: the new
            # one gets a name of its own, and the favourites this dialog set to it follow
            unique = f"{Path(name).stem}-{hashlib.sha256(data).hexdigest()[:6]}{Path(name).suffix}"
            target = Path(path).with_name(unique)
            if not target.exists():
                shutil.copyfile(path, target)
            known[unique] = {"source": str(target), "name": unique}
            assets.append(known[unique])
            self._rename_new_logo(dialog, before, name, unique)
        if not had and not assets:
            del self.project["assets"]

    @staticmethod
    def _rename_new_logo(dialog, before, name, unique):
        """Point the favourites ``dialog`` added or changed at ``unique`` where they name
        ``name``; one the activity already had (``before``) keeps the picture it had."""
        spec = getattr(dialog, "result_spec", None) or {}
        old = [tuple(entry) for entry in (before or {}).get("image_buttons") or []]
        for at, entry in enumerate(spec.get("image_buttons") or []):
            if len(entry) > 3 and entry[3] == name and tuple(entry) not in old:
                spec["image_buttons"][at] = [*entry[:3], unique, *entry[4:]]

    def edit_activity(self, idx):
        know_project_pictures(self.project.get("assets"))
        know_project_settings(self.project.get("settings"))
        editor = ActivityEditor(self.project["devices"], self,
                                existing=self.project["activities"][idx],
                                remote=project_remote(self.project),
                                activities=self.project["activities"])
        before = self.project["activities"][idx]
        if editor.exec() and editor.result_spec:
            text = saved_text(self.project)
            self._keep_assets(editor, before)
            self.project["activities"][idx] = editor.result_spec
            one_activity_a_button(self.project["activities"], editor.result_spec)
            project_devices.inputs_from_commands(self.project)
            self.refresh()
            if saved_text(self.project) != text:
                self.changed.emit()
        editor.deleteLater()

    def duplicate_activity(self, idx):
        """A copy of the activity opened in its editor; saved under the original, or
        not made at all if the editor is cancelled."""
        from .widgets import _new_act_id
        activities = self.project["activities"]
        original = activities[idx]
        copy = project_devices.activity_copy(
            activities, original, _new_act_id([a.get("id") for a in activities]))
        know_project_pictures(self.project.get("assets"))
        know_project_settings(self.project.get("settings"))
        editor = ActivityEditor(self.project["devices"], self, existing=copy,
                                remote=project_remote(self.project), activities=activities)
        editor.setWindowTitle(tr("Duplicate Activity"))
        if editor.exec() and editor.result_spec:
            at = next((i for i, a in enumerate(activities) if a is original), idx)
            activities.insert(at + 1, editor.result_spec)
            one_activity_a_button(activities, editor.result_spec)
            project_devices.inputs_from_commands(self.project)
            self._keep_assets(editor, copy)
            self.refresh()
            self.changed.emit()
        editor.deleteLater()

    def edit_layout(self, idx, kind):
        """An activity's Sound or Picture layout, in its own window."""
        from .activity_layouts_dialog import LayoutDialog
        activity = self.project["activities"][idx]
        dialog = LayoutDialog(activity, self.project["devices"], kind,
                              remote=project_remote(self.project), parent=self)
        if dialog.exec():
            before = saved_text(self.project)
            dialog.apply(activity)
            if saved_text(self.project) != before:
                self.refresh()
                self.changed.emit()
        dialog.deleteLater()

    def delete_activity(self, idx):
        lbl = self.project["activities"][idx].get("label", tr("activity"))
        if QMessageBox.question(
            self, tr("Delete Activity"),
            tr("Remove '{activity}'?", activity=lbl),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        ) == QMessageBox.StandardButton.Yes:
            del self.project["activities"][idx]
            self.refresh()
            self.changed.emit()
def remote_profiles():
    """Remotes the user may build for: verified ones, then experimental ones.

    A read-only profile is left out - its identity is known but nothing can be built
    for it. An experimental one is offered, labelled, because building is how it gets
    tested; writing one backs the remote up first.
    """
    from ..remotes import load_all
    return [p for p in load_all() if p.buildable]


class SettingsTab(QWidget):
    # A field the user edited. Only edits: filling the fields from the project (on
    # open, on refresh) must not mark it unsaved, so the signals are the user-only ones
    # where Qt has them, and spin boxes are ignored while `_loading`.
    changed = pyqtSignal()

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self._loading = False
        outer = QVBoxLayout(self)
        if _add_heading(outer, tr("Remote Settings")):
            outer.addWidget(sep())
        # The form scrolls under the heading rather than setting the window's height: a
        # remote's own settings and a wrapped note under them (made whole when first
        # shown, ui_helpers.keep_wrapped_labels_whole) made the window grow taller on
        # its own the first time this tab was opened.
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(_scrolled(body))

        form = QFormLayout()
        self.form = form
        s = project.get("settings", {})

        # Which remote this is for is not set here: it is shown in the status bar, and
        # changing it migrates the project. Everything below is what that remote's
        # profile says it has (`interface.settings`, `interface.languages`,
        # `preferences`); nothing is shown for a remote that does not declare it.

        self.out_file   = QLineEdit(s.get("out_file", ""))
        self.first_name = QLineEdit(s.get("first_name", ""))
        self.last_name  = QLineEdit(s.get("last_name", ""))
        for field, hint in ((self.out_file, tr("optional - named after the remote if empty")),
                            (self.first_name, tr("optional - Harmony if empty")),
                            (self.last_name, tr("optional - User if empty"))):
            field.setPlaceholderText(hint)
        self.locale = QComboBox()

        form.addRow(tr("Output .ezhex file:"), self.out_file)
        form.addRow(tr("First Name:"), self.first_name)
        form.addRow(tr("Last Name:"), self.last_name)
        form.addRow(tr("Language:"), self.locale)

        # A theme is a folder in Documents/Afterglow/Themes/<remote>, laid out like the
        # remote's scaffold: its pictures, fonts and colours (themes.py). The Example
        # there is a copy of the default to start one from, so it is not offered.
        theme_row = QHBoxLayout()
        self.theme = QComboBox()
        self.theme.setToolTip(tr("Themes are the folders in Documents/Afterglow/Themes for this "
                                 "remote. Copy the Example folder there and change its pictures, "
                                 "fonts and colours to make one."))
        theme_row.addWidget(self.theme, 1)
        open_themes = QPushButton(tr("Open folder"))
        open_themes.setToolTip(tr("Show this remote's themes folder"))
        open_themes.clicked.connect(self._open_themes)
        theme_row.addWidget(open_themes)
        self.theme_row = theme_row
        form.addRow(tr("Theme:"), theme_row)

        # Pictures of the owner's own for the whole remote (the Harmony 1000)
        from .remote_pictures import BackgroundPicture, SlideshowPictures
        self.background = BackgroundPicture()
        self.background.changed.connect(self._picture_changed)
        form.addRow(tr("Background picture:"), self.background)
        self.slideshow = SlideshowPictures()
        self.slideshow.changed.connect(self._picture_changed)
        form.addRow(tr("Slideshow:"), self.slideshow)

        # The Remote Assistant's notes after an activity starts and after Off. Every
        # write starts them again from the welcome, which someone flashing often tires of.
        self.assistant = QCheckBox(tr("Show the Remote Assistant's notes after an activity starts "
                                      "and after Off"))
        self.assistant.setChecked(True)
        self.assistant.toggled.connect(
            lambda _on: None if self._loading else self.changed.emit())
        form.addRow(tr("Remote Assistant:"), self.assistant)

        # The welcome a remote shows once after a write - the 650's tour, the One's
        # Tutorial, the 900's first-time setup - on its first Afterglow configuration only,
        # on every one, or never (welcome.py)
        from .. import welcome
        self.welcome = QComboBox()
        for label, value in welcome.CHOICES:
            self.welcome.addItem(translated(label), value)
        self.welcome.setToolTip(tr("When the remote shows its welcome after a flash. First flash "
                                   "only shows it when the remote does not already hold a "
                                   "configuration made with Afterglow."))
        self.welcome.activated.connect(self.changed)
        form.addRow(tr("Welcome after flashing:"), self.welcome)

        # Blasters are paired with the remote, not with a device, so this lives here
        # rather than on a device's Edit page: pairing must not require a device first.
        blaster_row = QHBoxLayout()
        self.blaster_label = QLabel()
        self.blaster_label.setWordWrap(True)
        blaster_row.addWidget(self.blaster_label, 1)
        self.add_blaster_btn = QPushButton(tr("Add blaster..."))
        self.add_blaster_btn.setToolTip(
            tr("Pair a wireless blaster base with the remote, then read its address back"))
        self.add_blaster_btn.clicked.connect(self._add_blaster)
        blaster_row.addWidget(self.add_blaster_btn)
        self.blaster_row = blaster_row
        form.addRow(tr("RF blasters:"), blaster_row)
        self._refresh_blasters()

        # The remote's own preferences (platformconfig/system_*.dat), rebuilt from the
        # profile whenever the remote changes: models keep different ones.
        self.prefs_box = QWidget()
        self.prefs_form = QFormLayout(self.prefs_box)
        self.prefs_form.setContentsMargins(0, 0, 0, 0)
        form.addRow(self.prefs_box)
        self.prefs = {}
        self._profile_id = None

        layout.addLayout(form)
        layout.addStretch()

        for field in (self.out_file, self.first_name, self.last_name):
            field.textEdited.connect(self.changed)
        self.locale.activated.connect(self.changed)
        self.theme.activated.connect(self._show_theme_pictures)
        self.theme.activated.connect(self.changed)
        self.refresh()

    def _profile(self):
        try:
            return project_remote(self.project)
        except LookupError:
            return None

    def _show_what_the_remote_has(self, profile):
        """Offer only what the project's remote declares it has."""
        shown = profile.settings_fields if profile else ()
        for widget, field in ((self.first_name, "owner"), (self.last_name, "owner"),
                              (self.locale, "language"), (self.blaster_row, "rf_blasters"),
                              (self.theme_row, "theme"), (self.background, "background"),
                              (self.slideshow, "slideshow"), (self.assistant, "assistant"),
                              (self.welcome, "welcome"), (self.prefs_box, "preferences")):
            self.form.setRowVisible(widget, field in shown)
        if profile is None or profile.id == self._profile_id:
            return
        self._profile_id = profile.id
        if "background" in shown:
            self.background.size_ = profile.picture_size("background")
        if "slideshow" in shown:
            self.slideshow.size_ = profile.picture_size("slideshow")
            self.slideshow.most = profile.pictures_most("slideshow")
            self.slideshow.offer_seconds(profile.picture_seconds("slideshow"))
        from .. import backends, remotes
        self.locale.clear()
        for name, code in profile.languages:
            self.locale.addItem(translated(name, remotes.LANGUAGE), code)
        # and every translation of a remote whose words Afterglow writes, as its files
        # say, each named in its own language
        from ..qt.QtCore import QLocale
        listed = {code for _name, code in profile.languages}
        for code in backends.translations(profile):
            if code not in listed:
                name = QLocale(code).nativeLanguageName() or code
                self.locale.addItem(name[:1].upper() + name[1:], code)
        self._build_preferences(profile)

    def _build_preferences(self, profile):
        from .. import preferences as prefs
        while self.prefs_form.rowCount():
            self.prefs_form.removeRow(0)
        self.prefs = {}
        definitions = prefs.definitions(profile)
        if not definitions:
            return
        self.prefs_form.addRow(sep())
        self.prefs_form.addRow(bold(tr("Remote's own settings")))
        # a remote with no Options of its own says so in its profile (`_note`)
        own = (profile.preference_definitions or {}).get("_note")
        note = QLabel(translated(own) if own else tr(
            "These are applied when you flash. The remote keeps its own copy, so a setting you "
            "change on the device under Options stays until the next flash overwrites it."))
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        self.prefs_form.addRow(note)
        for key, definition in definitions.items():
            choices = prefs.choices(definition)
            if choices:
                widget = QComboBox()
                for label, value in choices:
                    widget.addItem(translated(label), value)
                widget.activated.connect(self.changed)
            else:
                widget = QSpinBox()          # numeric, so it cannot be given a non-number
                widget.setRange(*prefs.bounds(definition))
                widget.valueChanged.connect(
                    lambda _value: None if self._loading else self.changed.emit())
            widget.setToolTip(tr("Applied to the remote when you flash this configuration."))
            self.prefs[key] = widget
            self.prefs_form.addRow(QLabel(translated(definition["label"]) + ":"), widget)

    def _picture_changed(self):
        if not self._loading:
            self.changed.emit()

    def _fill_themes(self, profile, chosen: str):
        """The themes this remote has, the default first; a project's theme that is not
        there any more stays listed, so saving does not silently drop it."""
        from .. import themes
        self.theme.clear()
        self.theme.addItem(tr("Default"), "")
        names = themes.names(profile.id) if profile else []
        for name in names:
            self.theme.addItem(name, name)
        if chosen and chosen not in names:
            self.theme.addItem(tr("{name} (missing)", name=chosen), chosen)
        self.theme.setCurrentIndex(max(0, self.theme.findData(chosen)))
        self._show_theme_pictures()

    def _show_theme_pictures(self):
        """Tell the background's and the slideshow's rows what stands there without
        pictures of the owner's."""
        from .. import backends
        profile, theme = self._profile(), self.theme.currentData()
        own = backends.theme_pictures(profile, theme) if profile and theme else {}
        self.background.show_theme(next(iter(own.get("background", [])), None))
        self.slideshow.show_theme(own.get("slideshow", []))

    def _open_themes(self):
        from ..qt.QtCore import QUrl
        from ..qt.QtGui import QDesktopServices
        from .. import themes
        profile = self._profile()
        if profile is None:
            return
        target = themes.folder(profile.id)
        target.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _refresh_blasters(self):
        from .rf_routing import rf_receivers
        receivers = rf_receivers(self.project)
        if receivers:
            self.blaster_label.setText(", ".join(
                tr("Base {name} ({address})", name=r.get("label"),
                   address=r.get("mac")) for r in receivers))
            self.blaster_label.setStyleSheet("")
        else:
            self.blaster_label.setText(tr("None paired - devices can only use the remote's own "
                                          "front emitter."))
            self.blaster_label.setStyleSheet("color: gray;")

    def _add_blaster(self):
        from .rf_routing import add_receiver
        if add_receiver(self.project, self):
            self._refresh_blasters()
            self.changed.emit()

    def save(self):
        if "settings" not in self.project:
            self.project["settings"] = {}
        settings = self.project["settings"]
        settings["out_file"] = self.out_file.text().strip()
        profile = self._profile()
        shown = profile.settings_fields if profile else ()
        if "owner" in shown:
            settings["first_name"] = self.first_name.text().strip()
            settings["last_name"] = self.last_name.text().strip()
        if "language" in shown and self.locale.currentData():
            settings["locale"] = self.locale.currentData()
        if "theme" in shown:
            theme = self.theme.currentData() or ""
            if theme:
                settings["theme_folder"] = theme
            else:
                settings.pop("theme_folder", None)
        for field, key, value in (
                ("background", "background_picture", self.background.name),
                ("slideshow", "slideshow_pictures", self.slideshow.names()),
                ("slideshow", "slideshow_seconds", self.slideshow.seconds())):
            if field in shown:
                if value:
                    settings[key] = value
                else:
                    settings.pop(key, None)
        if "welcome" in shown:
            if self.welcome.currentData() == "first":
                settings.pop("welcome", None)
            else:
                settings["welcome"] = self.welcome.currentData()
        if "assistant" in shown:
            if self.assistant.isChecked():
                settings.pop("remote_assistant", None)
            else:
                settings["remote_assistant"] = False
        for key, widget in self.prefs.items():
            settings[key] = (widget.currentData() if isinstance(widget, QComboBox)
                             else str(widget.value()))
        # Clean up obsolete settings from old projects
        settings.pop("work_dir", None)

    # The output file is not among them: Flash builds each time, to a file named after
    # the remote unless one is given. Nor is the owner's name any more: the 900's and
    # 1100's configurations carry one, and their scaffold's "Harmony User" goes in when
    # the project gives none - asking for it stopped the first build of every new 900 or
    # 1100 project for a name the build already has.
    REQUIRED = ()

    def missing(self):
        """Required settings the user has not filled in yet."""
        self.save()
        s = self.project.get("settings", {})
        profile = self._profile()
        shown = profile.settings_fields if profile else ("output_file",)
        return [label for key, label, field in self.REQUIRED
                if field in shown and not str(s.get(key, "")).strip()]

    def refresh(self):
        self._loading = True
        try:
            self._refresh()
        finally:
            self._loading = False

    def _refresh(self):
        from .. import preferences as prefs
        s = self.project.get("settings", {})
        profile = self._profile()
        self._show_what_the_remote_has(profile)
        self.out_file.setText(s.get("out_file", ""))
        self.first_name.setText(s.get("first_name", ""))
        self.last_name.setText(s.get("last_name", ""))
        self._fill_themes(profile, s.get("theme_folder", ""))
        self.background.show_name(s.get("background_picture"))
        self.slideshow.show_names(s.get("slideshow_pictures"))
        self.slideshow.show_seconds(s.get("slideshow_seconds"))
        # "false" is how an 1100 project kept it while it was one of the remote's preferences
        self.assistant.setChecked(s.get("remote_assistant", True) not in (False, "false"))
        from .. import welcome
        self.welcome.setCurrentIndex(self.welcome.findData(welcome.setting(self.project)))
        _select_keeping(self.locale, s.get("locale"), "enu")
        self._refresh_blasters()
        # An imported config brings its own preferences; show those, not the defaults.
        definitions = prefs.definitions(profile) if profile else {}
        for key, widget in self.prefs.items():
            current = str(s.get(key, definitions[key]["default"]))
            if isinstance(widget, QComboBox):
                _select_keeping(widget, str(s[key]) if s.get(key) is not None else None,
                                str(definitions[key]["default"]))
            elif current.lstrip("-").isdigit():
                widget.setValue(int(current))
            else:
                widget.setValue(int(definitions[key]["default"]))


def tab_names_its_page() -> bool:
    """Whether the selected tab already names the page under it, so a heading with the
    same word says it twice. On macOS the selected segment is centred straight above
    the page, as wide as its word, and Mac apps do not repeat it inside the pane. On
    Windows and Linux the tab is a small one at the left among the others, and the
    page's heading is what titles the page."""
    return sys.platform == "darwin"


def _add_heading(layout, text) -> bool:
    """The page's bold heading, unless the tab already names the page (macOS). A row
    that also holds buttons keeps them either way. Whether a heading was added."""
    if tab_names_its_page():
        return False
    layout.addWidget(bold(text, 11))
    return True


def bar_draws_text() -> bool:
    """Whether the platform's style draws a progress bar's text. The macOS style never
    does (QMacStyle draws nothing for CE_ProgressBarLabel, in every Qt version)."""
    return sys.platform != "darwin"


def text_keeps_bar_whole(bar) -> bool:
    """Whether `bar`'s style draws its text inside the bar, leaving the bar the whole
    width. Centred text is drawn inside in most styles, but a style may put it beside the
    bar whatever the alignment asks - Windows 11's does - and keep that strip even while
    idle; there the bar's own text is turned off and the label above says the step."""
    from ..qt.QtCore import QRect
    from ..qt.QtWidgets import QStyle, QStyleOptionProgressBar
    option = QStyleOptionProgressBar()
    bar.initStyleOption(option)
    option.rect = QRect(0, 0, 600, max(bar.sizeHint().height(), 1))
    option.textVisible = True
    option.minimum, option.maximum, option.progress = 0, 100, 100
    option.text = tr("Writing configuration - 100%")
    groove = bar.style().subElementRect(QStyle.SubElement.SE_ProgressBarGroove, option, bar)
    return groove.width() >= option.rect.width()


def _select_keeping(combo, stored, default) -> None:
    """Show ``stored`` in ``combo``; one the combo does not offer - a language or a
    setting another Afterglow or an import wrote - is listed as it is, so saving keeps
    it rather than writing the first choice over it (#33). Nothing stored shows
    ``default``."""
    value = default if stored is None else stored
    at = combo.findData(value)
    if at < 0 and stored is not None:
        combo.addItem(tr("{value} - as the project has it", value=stored), stored)
        at = combo.count() - 1
    combo.setCurrentIndex(at if at >= 0 else 0)


class UpdateTab(QWidget):
    flash_succeeded = pyqtSignal(object)  # ids flagged new in the configuration written
    migrate_requested = pyqtSignal(str, object)   # move the project to this remote, skin

    def __init__(self, project, settings_tab, parent=None):
        super().__init__(parent)
        self.project  = project
        self.settings = settings_tab
        self.worker   = None
        # puts the project on disk before a write; False calls the write off. The window
        # sets it: which file the project has, and whether it is saved, are the window's
        self.keep_before_write = lambda: True
        self._building_new_device_ids = ()
        self._built_new_device_ids = ()
        layout = QVBoxLayout(self)

        if _add_heading(layout, tr("Flash")):
            layout.addWidget(sep())

        info = QLabel(
            tr("Flash to Remote builds this project and writes it to the remote. Read from Remote "
               "saves what is on the remote now - do that once before you change anything, and "
               "keep the file. To keep a built .ezhex without writing it, use File > Export "
               ".ezhex.")
        )
        info.setWordWrap(True)
        layout.addWidget(info)
        layout.addWidget(sep())

        btn_row = QHBoxLayout()
        self.flash_btn = QPushButton(tr("Flash to Remote"))
        self.read_btn = QPushButton(tr("Read from Remote"))
        self.check_btn = QPushButton(tr("Check Connection"))
        # Stops the wait for a remote that has not answered. Shown only while connecting:
        # from the moment the remote has said who it is, a read or a write runs to its end.
        self.cancel_btn = QPushButton(tr("Cancel"))
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._cancel_remote)
        self.flash_btn.clicked.connect(self.flash)
        self.read_btn.clicked.connect(self.read_from_remote)
        self.check_btn.clicked.connect(self.check_connection)
        for button in (self.flash_btn, self.read_btn, self.check_btn):
            btn_row.addWidget(button)
        btn_row.addStretch()
        btn_row.addWidget(self.cancel_btn)       # at the right edge, away from Flash
        layout.addLayout(btn_row)
        # why there is no Flash, for a remote whose profile turns writing off
        self.write_off = QLabel()
        self.write_off.setWordWrap(True)
        self.write_off.setVisible(False)
        layout.addWidget(self.write_off)

        # Everything that touches the remote needs libconcord. Say so once, here,
        # rather than failing at the moment the user presses a button.
        from .. import concord
        # kept: a build's end (_busy) switches the buttons back on only if they can work
        self._reachable = concord.available()
        if not self._reachable:
            for button in (self.flash_btn, self.read_btn, self.check_btn):
                button.setEnabled(False)
                button.setToolTip(tr("The remote cannot be reached: libconcord was not found."))
            note = QLabel(tr("libconcord was not found, so the remote cannot be reached. Building "
                             "configurations still works. Download Afterglow again to get it back; "
                             "running from source, install libconcord or point "
                             "AFTERGLOW_LIBCONCORD at Afterglow's own build."))
            note.setWordWrap(True)
            note.setStyleSheet("color: #b26a00;")
            layout.addWidget(note)

        # Having libconcord is not the same as being able to reach the remote. The remote
        # waits for a DHCP lease on its USB network interface before it answers, and only
        # Linux automates that here. Say so before the user writes to hardware that has no
        # vendor recovery - a silent failure at that point is the worst place for one.
        #
        # The buttons stay enabled: this is a statement about what has been tried, not a
        # capability gate, and someone finding out that it works on macOS is exactly the
        # report this project wants.
        status, explanation = concord.link_support()
        if status != "tested":
            warning = QLabel(tr("Reaching the remote is untested on this system.") + " "
                             + explanation)
            warning.setWordWrap(True)
            warning.setStyleSheet("color: #b26a00;")
            layout.addWidget(warning)

        # The step and how far it is ("Writing configuration - 42%") are written inside
        # the bar, which spans the whole width. Where the style cannot do both - the
        # macOS style never draws a bar's text (#40), Windows 11's draws it beside the
        # bar - the bar's text is off and a label above the bar says it instead.
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        # Centred, the text is inside the bar in most styles. Left-aligned (Qt's
        # default) the Windows styles keep a strip beside the bar for it, empty while
        # idle, and the bar looked short with nothing next to it.
        self.progress.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress_text = QLabel()
        # its line is kept from the moment it shows, before the first step has a name,
        # so the bar below does not jump when one arrives; idle, both are hidden
        self.progress_text.setMinimumHeight(self.progress_text.fontMetrics().height())
        self._place_progress_text()
        self.progress_text.setVisible(False)
        self.progress.setVisible(False)
        layout.addWidget(self.progress_text)
        layout.addWidget(self.progress)

        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        # the system's own fixed font (Consolas on Windows, the desktop's monospace
        # elsewhere): "Courier" was wide, thin Courier New on Windows
        self.log_box.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        # every line goes in through log_style (self._say), and keeps its look when the
        # theme changes
        log_style.attach(self.log_box)
        layout.addWidget(self.log_box)
        self._name_the_write()

    def _profile(self):
        return project_remote(self.project)

    def _remote_name(self) -> str:
        from .. import remotes
        return remotes.model_name(self._profile(),
                                  self.project.get("settings", {}).get("skin"))

    def _name_the_write(self):
        """An experimental remote is written the same way, backed up first. One whose
        profile turns writing off has no Flash, and the reason stands under the buttons."""
        try:
            profile = self._profile()
            verified, off = profile.verified, profile.write_off
        except LookupError:          # no remote chosen yet: asked once the window is up
            verified, off = True, ""
        self.write_off.setText(
            tr("Flash is off for the {model}. {reason} File > Export .ezhex still builds the file.",
               model=profile.model, reason=translated(off)) if off else "")
        self.write_off.setVisible(bool(off))
        if self._reachable and self.progress.isHidden():
            self.flash_btn.setEnabled(not off)
        self.flash_btn.setToolTip(
            self.write_off.text() if off else
            "" if verified else tr("This remote's support is experimental: what is on it is saved "
                                   "to the Dumps folder before anything is written"))

    def refresh(self):
        """The project's remote changed; the next Flash builds for the new one."""
        self._name_the_write()

    def out_path(self) -> Path:
        """Where a Flash builds to: the Output file named on Remote Settings, or one
        named after the remote. Built each time, so it is never stale."""
        out = str(self.project.get("settings", {}).get("out_file") or "").strip()
        name = out or f"{self._profile().id}.ezhex"
        path = Path(name)
        # A name typed without its extension: the build wrote it as typed, and writing
        # it to the remote then failed - the remote's writer goes by the extension.
        if path.suffix.lower() != ".ezhex":
            path = path.with_name(path.name + ".ezhex")
        return path if path.is_absolute() else user_folder("generated") / path

    def can_build(self) -> bool:
        """Whether anything can be built for the project's remote; says so when not. A
        read-only one is opened and edited, and asked about no file and no write."""
        if self._profile().buildable:
            return True
        from ..problems import say
        QMessageBox.information(self, tr("Not possible yet"),
                                say("build.read_only", model=self._remote_name()))
        return False

    def _ready_to_build(self) -> bool:
        if not self.can_build():
            return False
        # Required settings have no defaults on purpose, so ask rather than invent one.
        self.settings.save()
        missing = self.settings.missing()
        if missing:
            QMessageBox.warning(
                self, tr("Missing settings"),
                tr("Fill these in on the Remote Settings tab first:") + "\n\n  • "
                + "\n  • ".join(missing))
            return False
        return True

    def _build(self, out_path: Path, then, project: dict | None = None,
               operation: str = "export", judge: bool = True) -> None:
        """Build the project as it is now to `out_path`, then call `then()`.

        Flash and Export both come through here, so a write is always of the project
        on screen - saved or not - and there is no separate step to forget. The remote is
        held from here (busy.py): an Export during a flash re-enabled the buttons
        part-way through the write, and a project opened during the build before a write
        had its own file written."""
        import copy

        from . import busy
        try:
            busy.take(operation, self)
        except busy.Busy as exc:
            busy.say_busy(self, exc)
            return
        self.log_box.clear()
        self._busy(True)
        self._building_new_device_ids = new_device_ids(self.project)
        project = copy.deepcopy(self.project if project is None else project)
        project.setdefault("settings", {})["out_file"] = str(out_path)
        self._built_path = Path(out_path)
        self._judge = judge
        self.worker = ConfigBuildWorker(user_folder("generated"), project)
        self.worker.log.connect(self._say)
        self.worker.success.connect(lambda: self._on_built(then))
        self.worker.failure.connect(self._on_failure)
        self.worker.too_big.connect(self._on_too_big)
        self.worker.too_many.connect(self._on_too_many)
        self.worker.start()

    def _on_built(self, then):
        from . import busy
        self._built_new_device_ids = self._building_new_device_ids
        self._busy(False)
        flashing = busy.current() == "build"
        if not flashing:
            busy.give(self)                    # an Export ends here; a flash goes on
        # Whether it fits the remote (space.py): silent below the safe size, asked
        # between it and the true limit, refused past it - for Flash and Export alike
        from . import space_dialogs
        skin = (self.project.get("settings") or {}).get("skin")
        verdict = space_dialogs.outcome(self, self._profile(), self._built_path,
                                        "flash" if flashing else "save",
                                        skin) if self._judge else space_dialogs.GO
        if verdict != space_dialogs.GO:
            self._built_path.unlink(missing_ok=True)
            if verdict == space_dialogs.REFUSED:
                self._say("\n" + (
                    tr("The configuration was not written: it does not fit on the remote.")
                    if flashing else
                    tr("The configuration was not saved: it does not fit on the remote.")),
                    log_style.FAILED)
            else:                              # the person's own choice, not a failure
                self._say("\n" + (
                    tr("The configuration was not written: it is over the remote's safe size, and "
                       "you chose not to go on.") if flashing else
                    tr("The configuration was not saved: it is over the remote's safe size, and "
                       "you chose not to go on.")))
            if flashing:
                busy.give(self)
            return
        then()

    def _on_too_big(self, refused):
        """The build refused a configuration past the remote's limit (space.TooBig): said
        in its own dialog, with how far over and what to remove; nothing is written."""
        from .. import problems
        from . import busy
        from .space_dialogs import refuse
        flashing = busy.current() == "build"
        self._busy(False)
        busy.give(self)
        self._say(f"\n{problems.say('doing.build' if flashing else 'doing.export')}"
                  f"\n{refused}", log_style.FAILED)
        refuse(self, refused.report, refused.model, "flashed" if flashing else "saved")

    def _on_too_many(self, said):
        """The build refused a project over a count limit (limits.TooMuch): said in a
        dialog as a size is, naming what and where; nothing is written."""
        from .. import problems
        from . import busy
        from .space_dialogs import refuse_counts
        flashing = busy.current() == "build"
        self._busy(False)
        busy.give(self)
        self._say(f"\n{problems.say('doing.build' if flashing else 'doing.export')}"
                  f"\n{said}", log_style.FAILED)
        refuse_counts(self, said, self._remote_name(),
                      "flashed" if flashing else "saved")

    def _on_failure(self, said):
        """A build that stopped: what was not done and why, in the Flash log; a fault in
        Afterglow also gets a box, which carries the problem-report button."""
        from .. import problems
        from . import busy, problem_box
        self._busy(False)
        busy.give(self)
        if isinstance(said, str):
            said = problems.Said(said)
        # whole sentences, no "FAILED:" before them: the first says what did not happen
        self._say(f"\n{problems.say('doing.build')}\n{said.text}", log_style.FAILED)
        if said.details and said.fault:
            self._say(tr("Details: {details}", details=said.details), log_style.ERROR)
        if said.fault:
            problem_box.show(self, tr("Build"), said)

    def export_to(self, path: Path) -> None:
        """Build the project to a file of the user's choosing, writing nothing. Built
        beside the others first and moved into place once it is known to fit, so a
        configuration refused for its size never lands in the user's folder."""
        if not self._ready_to_build():
            return
        import shutil
        import uuid
        staged = user_folder("generated") / f"export-{uuid.uuid4().hex[:8]}.ezhex"

        def keep():
            shutil.move(str(staged), str(path))
            self._say("\n" + tr("SUCCESS: Saved {file}.", file=path), log_style.DONE)
        self._build(staged, keep)

    def _place_progress_text(self):
        """Inside the bar or in the label above it, for the bar's style as it is now."""
        self._text_in_bar = bar_draws_text() and text_keeps_bar_whole(self.progress)
        self.progress.setTextVisible(self._text_in_bar)

    def _busy(self, busy: bool):
        for button in (self.flash_btn, self.read_btn, self.check_btn):
            button.setEnabled(not busy and self._reachable)
        if busy:
            self._place_progress_text()             # the style may have changed since
        self.progress.setVisible(busy)
        self.progress_text.setVisible(busy and not self._text_in_bar)
        if not busy:
            self.cancel_btn.setVisible(False)
            self._name_the_write()               # Flash stays off where the profile says so

    def _cancel_remote(self):
        worker = getattr(self, "_worker", None)
        if worker is not None and worker.isRunning():
            worker.cancel()
            self.cancel_btn.setEnabled(False)

    def running_operation(self) -> str | None:
        """What holds the remote, window-wide - "write", "build", "read", "learn"... - or
        None. It used to be this tab's worker alone, so the build before a write, and
        anything a dialog was doing, counted as nothing."""
        from . import busy
        worker = getattr(self, "_worker", None)
        if worker is not None and worker.isRunning():
            return worker.operation
        return busy.current()

    def _run(self, operation, **kwargs):
        """Start a remote operation on a worker thread and wire it to the log; None if
        the remote is busy with something else (said in a box)."""
        from . import busy
        from .remote_ops import RemoteWorker
        from .usb_driver import offer_before_operation
        if busy.holder() not in (None, self):
            busy.say_busy(self, busy.Busy(busy.current()))
            return None
        offer_before_operation(self, owner=self)
        try:
            busy.take(operation, self)
        except busy.Busy as exc:
            busy.say_busy(self, exc)
            return None
        self._warn_if_the_link_is_down()
        self._busy(True)
        # Connecting: the one stretch there is to cancel (not the build before a flash).
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setVisible(True)
        self._worker = RemoteWorker(operation, self, **kwargs)
        # Busy until the worker has really stopped, not when it says how it went.
        self._worker.finished.connect(
            lambda worker=self._worker: self._remote_finished(worker))
        self._worker.log.connect(self._say)
        self._worker.warning.connect(lambda line: self._say(line, log_style.WARNING))
        self._worker.progress.connect(self._on_remote_progress)
        self._worker.done.connect(self._on_remote_done)
        # Once the remote has answered there is no stopping a read or a write.
        self._worker.identified.connect(lambda: self.cancel_btn.setVisible(False))
        self._worker.unconfirmed.connect(
            lambda cautions, kind, kwargs=dict(kwargs), operation=operation:
            self._confirm_unconfirmed(operation, kwargs, cautions, kind))
        return self._worker

    def _confirm_unconfirmed(self, operation, kwargs, cautions, kind="revision"):
        """The remote is the model the file is for, but a revision of it Afterglow has not
        seen ("revision"); or it reports a skin Afterglow has no profile for ("skin"); or
        it does not look like the remote the file is for at all ("other"): say how it
        differs and write it only if the person agrees."""
        profile = self._profile()
        other = kind == "other"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical if other else QMessageBox.Icon.Warning)
        listed = "\n".join(f"- {line}" for line in cautions)
        if kind == "skin":
            box.setWindowTitle(tr("Unknown skin"))
            box.setText(tr("The attached remote reports a skin Afterglow has no profile for:")
                        + "\n\n" + listed)
            box.setInformativeText(
                tr("Logitech sold some remotes under several skin numbers, so it may well work the "
                   "same as one Afterglow knows - but Afterglow cannot tell. If you have not saved "
                   "its current configuration, cancel and use Read from Remote first.\n\nWrite it "
                   "anyway? If it works, tell us the skin number (Discord or GitHub) so Afterglow "
                   "knows it."))
            yes = box.addButton(tr("Write anyway"), QMessageBox.ButtonRole.AcceptRole)
            no = box.addButton(QMessageBox.StandardButton.Cancel)
        elif other:
            box.setWindowTitle(tr("Different remote"))
            box.setText(tr("The attached remote does not look like the {model} this configuration "
                           "was made for:", model=profile.model) + "\n\n" + listed)
            box.setInformativeText(
                tr("Writing a configuration made for another remote can leave this one unable to "
                   "start. Go ahead only if you are sure the remote is right and Afterglow's "
                   "records are wrong, and you have saved its current configuration with Read from "
                   "Remote.\n\nWrite it anyway, at your own risk?"))
            yes = box.addButton(tr("Write anyway"), QMessageBox.ButtonRole.DestructiveRole)
            no = box.addButton(QMessageBox.StandardButton.Cancel)
        else:
            box.setWindowTitle(tr("Unconfirmed remote"))
            box.setText(tr("This {model} differs from the ones Afterglow has been confirmed "
                           "on:", model=profile.model) + "\n\n" + listed)
            box.setInformativeText(
                tr("It is most likely a revision of the same remote - others like it have been "
                   "written and worked - but nobody has confirmed it yet. If you have not saved "
                   "its current configuration, cancel and use Read from Remote first.\n\nWrite it "
                   "anyway? Telling us how it went (Discord or GitHub) is what makes it "
                   "confirmed."))
            yes = box.addButton(QMessageBox.StandardButton.Yes)
            no = box.addButton(QMessageBox.StandardButton.No)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        if box.clickedButton() is yes:
            accept = {{"other": "accept_mismatched", "skin": "accept_unknown_skin"}.get(
                kind, "accept_unconfirmed"): True}
            worker = self._run(operation, **{**kwargs, **accept})
            if worker is not None:
                worker.start()

    def _warn_if_the_link_is_down(self):
        """Say in the log that the Linux USB link is not up, then carry on regardless.

        Placed on every button rather than on Flash alone: identify and read need the
        link just as much, and "check connection" failing for this reason is the moment
        someone is most likely to be looking for a cause.

        Never blocks. The detection is inference from outside the helper, so a false
        positive has to cost one wrong line in a log rather than a refused operation -
        and the operation itself will say plainly enough whether it worked.
        """
        from ..qt.QtCore import QSettings

        from .. import usb_link
        from .constants import USB_LINK_CHOICE_KEY

        choice = str(QSettings("Afterglow", "Afterglow").value(USB_LINK_CHOICE_KEY, ""))
        warning = usb_link.link_warning(choice)
        if warning:
            self._say(warning, log_style.WARNING)

    def _say(self, line: str, kind: str | None = None) -> None:
        """`line` in the Flash log, in the look of its `kind` (log_style)."""
        log_style.append(self.log_box, line, kind)

    def _on_remote_progress(self, stage, current, total):
        if total:
            self.progress.setRange(0, total)
            self.progress.setValue(min(current, total))
            self.progress.setFormat(f"{stage} - %p%")
            self.progress_text.setText(f"{stage} - {min(current, total) * 100 // total}%")
        else:
            self.progress.setRange(0, 0)
            self.progress.setFormat(stage)
            self.progress_text.setText(stage)

    def _remote_finished(self, worker):
        """The worker has stopped: the remote is free, unless another has started."""
        from . import busy
        if worker is getattr(self, "_worker", None):
            self._busy(False)
            busy.give(self)

    def _on_remote_done(self, ok, message):
        operation = getattr(getattr(self, "_worker", None), "operation", None)
        self.progress.setRange(0, 0)
        self.progress.setFormat("")
        self.progress_text.setText("")
        # Words, not glyphs. A tick and a cross differ by one character in a proportional
        # -to-monospace fallback and are indistinguishable to a screen reader, and on
        # Windows a console font may have neither. `append` decides between rich and plain
        # text by sniffing, and this has no markup in it, so embedded newlines survive as
        # line breaks - which the connection advice below depends on.
        # A failure is whole sentences that say what did not happen; no "FAILED:" first.
        stopped = getattr(getattr(self, "_worker", None), "stopped", None)
        kind = (log_style.DONE if ok else None if stopped == "cancelled" else
                log_style.WARNING if stopped == "asked" else log_style.FAILED)
        self._say("\n" + (tr("SUCCESS: {done}", done=message) if ok else message), kind)
        said = getattr(getattr(self, "_worker", None), "said", None)
        if not ok and said is not None and said.fault:
            from . import problem_box
            if said.details:
                self._say(tr("Details: {details}", details=said.details), log_style.ERROR)
            problem_box.show(self, tr("Flash"), said)
        if ok and operation == "write":
            self.flash_succeeded.emit(self._built_new_device_ids)

    def check_connection(self):
        """Identify the attached remote. Reads nothing and changes nothing."""
        self.log_box.clear()
        worker = self._run("identify")
        if worker is not None:
            worker.start()

    def read_from_remote(self):
        """Save the configuration currently on the remote. This is the way back."""
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save the remote's current configuration"),
            str(user_folder("dumps") / "my-remote.ezhex"), tr("Harmony config (*.ezhex)"))
        if not path:
            return
        self.log_box.clear()
        worker = self._run("read", path=path)
        if worker is None:
            return
        worker.result.connect(self._name_what_was_read)
        worker.start()

    def _name_what_was_read(self, path):
        """Say which remote that was, and offer to build for it if the project is not.

        A dump from a remote nobody supports yet is exactly what the project needs to
        add it, so that case asks for the file rather than only failing to recognise it.
        """
        from .. import ezhex, remotes
        try:
            header = ezhex.read(Path(path).read_bytes()).header
            profile = remotes.identify(header)
        except remotes.UnknownRemote:
            self._say(
                "\n" + tr("Afterglow does not support this remote yet. The file you just saved is "
                          "what adding it starts from - please share it with the project (GitHub "
                          "or Discord) if you are happy to."))
            return
        except (OSError, ValueError):
            return
        # the model, not only the profile: a 600 read into a 650 project is another remote
        skin = remotes.identity_of(header).get("skin")
        read = remotes.model_name(profile, skin)
        current = self.project.get("settings", {}).get("remote")
        if not profile.buildable or profile.id == current and read == self._remote_name():
            return
        answer = QMessageBox.question(
            self, tr("Different remote"),
            tr("That was a {read}, and this project is for the {model}. Move this project to the "
               "{read}? You will see what changes first.", read=read, model=self._remote_name())
            if current else
            tr("That was a {read}. Move this project to the {read}? You will see what changes "
               "first.", read=read))
        if answer == QMessageBox.StandardButton.Yes:
            self.migrate_requested.emit(profile.id, skin)

    def flash(self):
        """Build the project as it is on screen and write it, after one confirmation."""
        if not self._ready_to_build():
            return
        profile = self._profile()
        if profile.write_off:
            QMessageBox.information(self, tr("Flash to Remote"), self.write_off.text())
            return
        if profile.verified:
            answer = QMessageBox.question(
                self, tr("Flash to Remote"),
                tr("Build this project and write it to the {model}?\n\nThis replaces everything on "
                   "it. If you have not saved the remote's current configuration, cancel and use "
                   "Read from Remote first - there is no way to get it back afterwards.",
                   model=profile.model),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
            backup = None
        else:
            backup = self._confirm_experimental(profile)
            if backup is None:
                return
        if not self.keep_before_write():
            return
        out_path = self.out_path()
        options = {"backup": str(backup)} if backup else {}
        # The welcome on "first flash only": built without it, and the write builds it
        # in once it has seen that the remote holds no configuration of ours (welcome.py)
        from .. import welcome
        build = None
        if welcome.setting(self.project) == "first":
            import copy
            build = welcome.resolved(copy.deepcopy(self.project), "never")
            build["settings"]["out_file"] = str(out_path)
            options.update(welcome_project=build, build_root=str(user_folder("generated")))
        def write():
            worker = self._run("write", path=str(out_path), **options)
            if worker is not None:
                worker.start()
            else:
                from . import busy
                busy.give(self)
        if build is None:
            self._build(out_path, write, operation="build")
            return
        # "First flash only": the write may build the welcome in (with "always", after
        # its backup), so the size is judged here, before anything is read or written,
        # on that build - the most it can write, as the space bar measures it - then the
        # build written first is made without it
        import uuid
        measured = user_folder("generated") / f"measure-{uuid.uuid4().hex[:8]}.ezhex"

        def judged():
            measured.unlink(missing_ok=True)
            self._build(out_path, write, project=build, operation="build", judge=False)
        self._build(measured, judged, project=welcome.most(self.project),
                    operation="build")

    def _confirm_experimental(self, profile):
        """Warn, and name the backup a write will take first; None if cancelled.

        A remote's own safe mode recovers it from a configuration that does not work, and
        the backup puts it back as it was. Asking for more than one confirmation, or
        checking a read-back byte for byte, stopped no one and failed good writes."""
        from datetime import datetime

        from .. import remotes
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = user_folder("dumps") / f"{profile.id}-before-write-{stamp}.ezhex"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("Flash to Remote"))
        box.setText(tr("Build this project and write it to the {model}?", model=profile.model))
        tried = (tr("Support for the {model} is experimental: no configuration built for it has "
                    "run on a real {model} yet, only in an emulator. It may not start, or "
                    "something may not work.", model=profile.model)
                 if profile.tried == remotes.EMULATOR else
                 tr("Support for the {model} is experimental: no configuration built for it has "
                    "run on a real {model} yet, nor in an emulator. It may not start, or "
                    "something may not work.", model=profile.model)
                 if profile.tried else
                 tr("Support for the {model} is experimental: configurations built for it have "
                    "been tried on only a few remotes, so something may not work.",
                    model=profile.model))
        box.setInformativeText(
            tried + "\n\n"
            + tr("Before writing, Afterglow saves what is on the remote now to\n{file}\n\nIf the "
                 "remote does not work afterwards, put that file back with Settings > Flash a "
                 "Configuration File, and please send us a problem report (Help > Save a Problem "
                 "Report).", file=backup)
            + (f"\n\n{translated(profile.not_answering)}" if profile.not_answering else ""))
        write = box.addButton(tr("Back up and write"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return backup if box.clickedButton() is write else None
