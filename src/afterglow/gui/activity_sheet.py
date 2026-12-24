"""An activity's buttons on the remote's screen - or a Sound or Picture layout's - drawn
as the remote lays out its pages, every page at once (`ScreenSheet`), as the device
Screen page draws a device's.

Beside the pages, the commands of the devices taking part, each under its device, to be
dragged to the very place a button should go, or added with Add to the screen; a macro,
or a button with an icon, through Add a button... Under the pages, the picked button's
own fields: its text, what it does (Change... for the rest), Move and Remove.

On a remote that opens the activity's favourites with a button of its own (the 650's
"Favorite Channels"), that button is drawn first while there are favourites, and nothing
goes before it.

The 1100's four screens have their own editor (activity_screens): its Buttons screen
opens this page as the screen's middle.
"""
from __future__ import annotations

from ..i18n import later, tr, translated, trn
from ..qt.QtCore import QEvent, Qt, QTimer
from ..qt.QtWidgets import (QAbstractItemView, QApplication, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton,
                             QSizePolicy, QStackedWidget, QToolButton, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget, QWizardPage)

from .. import activity_layouts, backends
from .activity_buttons import ScreenButtonDialog, screen_buttons_subtitle
from .device_screen import (LIST_WIDTH, PAGE_ROLE, WholeRows, _PageMark, count_note, natural,
                            same_name)
from .screen_sheet import (Elided, OwnDrag, Quiet, ScreenSheet, modifier, press_kinds,
                           roomy)
from .symbols import icon as symbol

COMMAND_ROLE = Qt.ItemDataRole.UserRole + 2     # (device id, command) of a command row
LEAD = object()                                 # the button that opens the favourites


class _Commands(OwnDrag, QTreeWidget):
    """The devices and their commands, dragged onto the sheet by its own tracking."""


def as_entry(entry):
    """A button as the page keeps it: a dict, or None for a gap."""
    if entry is None or isinstance(entry, dict):
        return None if entry is None else dict(entry)
    return {"label": entry[0], "device": entry[1], "command": entry[2],
            **({"icon": entry[3]} if len(entry) > 3 else {})}


def sends(entry: dict) -> str:
    """What a button does, short, under its text: its command, or a macro's steps - a
    one-step macro too, saved as a macro and shown as one."""
    macro = entry.get("macro")
    if macro:
        return trn("{n} step", "{n} steps", len(macro))
    return str(entry.get("command") or "")


class ActivityScreenPage(QWizardPage):
    """The activity's screen buttons (`soft_buttons`), or with `layout` - (Layouts,
    "sound" or "picture") - the buttons that layout shows. Same signature as the list it
    replaces (activity_buttons.ScreenButtonsPage)."""

    def __init__(self, devices, existing, parent=None, remote=None, layout=None):
        super().__init__(parent)
        self.devices = list(devices or [])
        self.layouts, self.kind = layout if layout else (None, None)
        kind = translated(activity_layouts.TITLES.get(self.kind, ""))
        self.icons = remote is None or remote.screen_icons
        self.remote = remote
        self._cuts: dict = {}             # text: its lines, where the build cuts it
        self._measured = None
        self._measure_timer = QTimer(self)
        self._measure_timer.setSingleShot(True)
        self._measure_timer.setInterval(250)
        self._measure_timer.timeout.connect(self._measure)
        self.setTitle(tr("{layout} screen buttons", layout=kind) if kind else tr("Screen buttons"))
        self.setSubTitle(screen_buttons_subtitle(self.kind, self.icons))
        grid = remote.screen_grid("activity") if remote is not None else None
        gaps = remote is None or backends.screen_gaps(remote)
        self._participating = None
        self._lead = None
        self._lead_last = remote is not None and remote.favourites_button_last
        self._entries: list = []
        self._storing = False
        self._filling = False
        self._list_press = None

        layout_ = QHBoxLayout(self)
        layout_.setContentsMargins(0, 0, 0, 0)
        self.side = QWidget()
        self.side.setFixedWidth(LIST_WIDTH)
        side = QVBoxLayout(self.side)
        side.setContentsMargins(0, 0, 0, 0)
        side.addWidget(QLabel("<b>" + tr("Commands") + "</b>"))
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Find a command"))
        self.find.addAction(symbol("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self._filter)
        self.find.installEventFilter(self)
        side.addWidget(self.find)
        # each device's name, bold and with the tree's own expander, over its commands;
        # a selected command's row is drawn from the left edge (_PageMark)
        self.commands = _Commands()
        self.commands.setHeaderHidden(True)
        self.commands.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.commands.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.commands.setItemDelegate(_PageMark(self.commands))
        self.commands.setDragEnabled(True)
        self.commands.setToolTip(tr("Drag a command to the place on the screen it should go - or "
                                    "double-click it, or pick it and press Add to the screen."))
        self.commands.itemDoubleClicked.connect(
            lambda item, _column: self._add() if item.data(0, COMMAND_ROLE) else None)
        self.commands.installEventFilter(self)
        self.commands.viewport().installEventFilter(self)
        self.rows = WholeRows(self.commands)
        side.addWidget(self.rows, 1)
        self.count = Quiet()
        self.count.hide()
        side.addWidget(self.count)
        self.rows.resized = self._count
        self.add_btn = QPushButton(symbol("add"), tr("Add to the screen"))
        self.add_btn.clicked.connect(self._add)
        side.addWidget(self.add_btn)
        self.button_btn = QPushButton(symbol("add"), tr("Add a button..."))
        self.button_btn.setToolTip(tr("A button that runs a macro, or with an icon of the remote's "
                                      "own."))
        self.button_btn.clicked.connect(self._add_button)
        side.addWidget(self.button_btn)
        self.gap_btn = QPushButton(tr("Add empty place"))
        self.gap_btn.setToolTip(tr("A place where the remote shows nothing, after the picked "
                                   "button."))
        self.gap_btn.setVisible(gaps)
        self.gap_btn.clicked.connect(self._add_gap)
        side.addWidget(self.gap_btn)
        layout_.addWidget(self.side)

        right = QVBoxLayout()
        head = QHBoxLayout()
        self.summary = QLabel()
        roomy(self.summary)
        head.addWidget(self.summary, 1)
        self.more_btn = QPushButton(symbol("menu"), tr("More"))
        more = QMenu(self.more_btn)
        self.clear_action = more.addAction(tr("Remove all buttons"))
        self.clear_action.triggered.connect(self._clear)
        self.more_btn.setMenu(more)
        head.addWidget(self.more_btn)
        right.addLayout(head)
        self.sheet = ScreenSheet(grid or (2, 3), self._describe)
        self.sheet.gaps = gaps
        self.sheet.current_changed.connect(self._picked)
        self.sheet.moved.connect(lambda one, other: self._moved(one - self._offset(),
                                                                other - self._offset()))
        self.sheet.exchanged.connect(lambda one, other: self._exchanged(
            one - self._offset(), other - self._offset()))
        self.sheet.dropped_in.connect(lambda kind, at: self._dropped_in(
            kind, at - self._offset()))
        self.sheet.remove_requested.connect(lambda _index: self._remove())
        self.sheet.edit_requested.connect(lambda _index: self._edit())
        self.sheet.hint.connect(self._hint)
        right.addWidget(self.sheet, 1)
        self.under = QStackedWidget()
        self.fields = self._fields()
        self.under.addWidget(self.fields)
        self.hint = Quiet()
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.hint.setMinimumSize(1, 1)
        self.under.addWidget(self.hint)
        right.addWidget(self.under)
        layout_.addLayout(right, 1)

        if self.layouts is not None:
            self._take_layout()
            self.layouts.changed.connect(self._layout_changed)
        else:
            self._entries = [as_entry(entry) for entry in
                             (existing or {}).get("soft_buttons") or []]
        self._fill_commands()
        self._show()
        self._count()

    def _fields(self) -> QFrame:
        box = QFrame()
        box.setFrameShape(QFrame.Shape.StyledPanel)
        grid = QGridLayout(box)
        grid.setContentsMargins(8, 6, 8, 6)
        self.place = Elided()
        grid.addWidget(self.place, 0, 0, 1, 2)
        moves = QHBoxLayout()
        moves.addStretch()
        moves.addWidget(QLabel(tr("Move")))
        self.earlier_btn = QToolButton()
        self.earlier_btn.setIcon(symbol("arrow_back"))
        self.earlier_btn.setToolTip(tr("Move it a place earlier ({key}+Left)",
                                       key=modifier("ctrl")))
        self.earlier_btn.setAccessibleName(tr("Move earlier"))
        self.earlier_btn.clicked.connect(lambda: self._step(-1))
        moves.addWidget(self.earlier_btn)
        self.later_btn = QToolButton()
        self.later_btn.setIcon(symbol("arrow_forward"))
        self.later_btn.setToolTip(tr("Move it a place later ({key}+Right)", key=modifier("ctrl")))
        self.later_btn.setAccessibleName(tr("Move later"))
        self.later_btn.clicked.connect(lambda: self._step(1))
        moves.addWidget(self.later_btn)
        self.remove_btn = QPushButton(symbol("delete"), tr("Remove"))
        self.remove_btn.clicked.connect(self._remove)
        moves.addWidget(self.remove_btn)
        grid.addLayout(moves, 0, 2, 1, 2)
        self.text_label = QLabel(tr("Button text:"))
        grid.addWidget(self.text_label, 1, 0)
        self.text = QLineEdit()
        self.text.textEdited.connect(self._text_edited)
        self.text.installEventFilter(self)
        grid.addWidget(self.text, 1, 1)
        self.does = Elided(quiet=True)
        grid.addWidget(self.does, 1, 2)
        self.change_btn = QPushButton(symbol("edit"), tr("Change..."))
        self.change_btn.setToolTip(tr("What it does, and its icon") if self.icons
                                   else tr("What it does"))
        self.change_btn.clicked.connect(self._edit)
        grid.addWidget(self.change_btn, 1, 3)
        grid.setColumnStretch(1, 3)
        grid.setColumnStretch(2, 2)
        return box

    # - What is shown -------------------------------------------------------------
    def _offset(self) -> int:
        return 1 if self._lead and not self._lead_last else 0

    def _describe(self, entry) -> tuple:
        if entry is LEAD:
            return self._lead or "", "", None
        text = str(entry.get("label") or "")
        what = sends(entry)
        icon = entry.get("icon") if self.icons else None
        caption = "" if same_name(text, what) else what
        if text in self._cuts:
            # the build cuts it, and an import can bring back only the cut text
            caption = f"cut - {caption}" if caption else "cut"
        return text, caption, icon

    def _measure(self):
        """Ask the remote's build how it draws the activity's own buttons, and mark the
        ones it cuts (backends.drawn_labels): only where the build draws them - the 5xx."""
        if self.remote is None or self.layouts is not None:
            return
        from .activity_buttons import PROJECT_SETTINGS
        labels = [None if entry is None else str(entry.get("label") or "")
                  for entry in self._entries]
        key = (tuple(labels), tuple(sorted(PROJECT_SETTINGS.items(), key=str)))
        if key == self._measured:
            return
        self._measured = key
        drawn = backends.drawn_labels(self.remote, {"settings": dict(PROJECT_SETTINGS)},
                                      "activity_buttons", labels) or []
        self._cuts = {label: shown["lines"] for label, shown in zip(labels, drawn)
                      if label and shown and shown["cut"]}
        self.sheet.canvas.update()
        self._picked(self.sheet.current)

    def _device_name(self, device_id) -> str:
        return next((str(d.get("label") or "?") for d in self.devices
                     if str(d.get("id")) == str(device_id)), str(device_id or "?"))

    def _fill_commands(self):
        """The commands of the devices taking part, each under its device."""
        self.commands.clear()
        ids = self._participating
        for device in self.devices:
            if ids is not None and device.get("id") not in ids and \
                    str(device.get("id")) not in {str(i) for i in ids}:
                continue
            top = QTreeWidgetItem([str(device.get("label") or device.get("id"))])
            top.setFlags(Qt.ItemFlag.ItemIsEnabled)
            bold = top.font(0)
            bold.setBold(True)
            top.setFont(0, bold)
            names = sorted({str(row[0]) for row in device.get("commands") or [] if row},
                           key=natural)
            for name in names:
                child = QTreeWidgetItem([name])
                child.setData(0, COMMAND_ROLE, (device.get("id"), name))
                top.addChild(child)
            self.commands.addTopLevelItem(top)
            top.setExpanded(True)
        self._mark_used()

    def _mark_used(self):
        # an activity may hold two buttons for one command (each with its own text), as
        # the remotes' own configurations do: every page it is on is marked
        where: dict = {}
        for index, entry in enumerate(self._entries):
            if entry is not None and entry.get("command"):
                key = (str(entry.get("device")), str(entry["command"]))
                page = self.sheet.place_of(index + self._offset())[0]
                if page not in where.setdefault(key, []):
                    where[key].append(page)
        for top in range(self.commands.topLevelItemCount()):
            parent = self.commands.topLevelItem(top)
            for row in range(parent.childCount()):
                item = parent.child(row)
                device, name = item.data(0, COMMAND_ROLE)
                pages = where.get((str(device), name))
                item.setData(0, PAGE_ROLE, trn("page {pages}", "pages {pages}", len(pages),
                                                pages=", ".join(str(page) for page in pages))
                             if pages else None)

    def _filter(self, text: str):
        text = text.strip().casefold()
        for top in range(self.commands.topLevelItemCount()):
            parent = self.commands.topLevelItem(top)
            shown = 0
            for row in range(parent.childCount()):
                item = parent.child(row)
                hide = bool(text) and text not in item.text(0).casefold()
                item.setHidden(hide)
                shown += not hide
            parent.setHidden(bool(text) and not shown)
        self._count()

    def _count(self):
        shown = 0
        for top in range(self.commands.topLevelItemCount()):
            parent = self.commands.topLevelItem(top)
            if parent.isHidden():
                continue
            shown += 1 + (sum(not parent.child(row).isHidden()
                              for row in range(parent.childCount()))
                          if parent.isExpanded() else 0)
        count_note(self.count, self.rows, shown, later("{room} of {shown} rows in view"))

    def _show(self, current: int | None = None):
        """Draw the page; a layout's buttons go to the shared Layouts."""
        lead = [LEAD] if self._lead else []
        shown = self._entries + lead if self._lead_last else lead + self._entries
        self.sheet.fixed = self._offset()
        self.sheet.fixed_end = len(lead) - self._offset()
        self.sheet.set_entries(shown, None if current is None else current + self._offset())
        buttons = sum(1 for entry in self._entries if entry is not None)
        pages = self.sheet.pages()
        self.summary.setText("<b>" + tr("On the screen") + "</b> - "
                             + trn("{n} button", "{n} buttons", buttons) + ", "
                             + trn("{n} page", "{n} pages", pages))
        self._mark_used()
        self._picked(self.sheet.current)
        self._measure_timer.start()
        if self.layouts is not None and not self._storing \
                and self.layouts.layout(self.kind) is not None:
            self._storing = True
            try:
                self.layouts.set_part(self.kind, "soft_buttons", self.get_buttons())
            finally:
                self._storing = False

    def _picked(self, index: int):
        index -= self._offset()
        here = 0 <= index < len(self._entries)
        entry = self._entries[index] if here else None
        if here:
            page, place = self.sheet.place_of(index + self._offset())
            what = tr("Empty place") if entry is None else tr("Button")
            cut = self._cuts.get(str(entry.get("label") or "")) if entry else None
            self.place.setText(
                f"<b>{what}</b> - " + tr("page {page}, place {place}", page=page, place=place)
                + (" - " + tr("the remote shows \"{text}\"", text=" ".join(cut)) if cut else ""))
        elif self._lead and index == (len(self._entries) if self._lead_last else -1):
            self.place.setText("<b>" + tr("Favourites' button") + "</b> - "
                               + (tr("the remote puts it last") if self._lead_last
                                  else tr("the remote puts it first")))
        else:
            self.place.setText("<b>" + tr("No button picked") + "</b>")
        for widget in (self.text, self.text_label, self.change_btn):
            widget.setEnabled(entry is not None)
        self.remove_btn.setEnabled(here)
        self.earlier_btn.setEnabled(here and index > 0)
        self.later_btn.setEnabled(here and index < len(self._entries) - 1)
        self._filling = True
        self.text.setText("" if entry is None else str(entry.get("label") or ""))
        self._filling = False
        if entry is None:
            self.does.setText("")
        elif entry.get("macro"):
            macro = entry["macro"]
            one = macro[0] if len(macro) == 1 and macro[0][0] == "command" and \
                len(macro[0]) >= 3 else None
            self.does.setText(tr("Macro, 1 step - {device} - {command}",
                                 device=self._device_name(one[1]), command=one[2])
                              if one else trn("Macro, {n} step", "Macro, {n} steps", len(macro)))
        else:
            self.does.setText(f"{self._device_name(entry.get('device'))} - "
                              f"{entry.get('command')}")
        gap = here and entry is None
        self.add_btn.setText(tr("Put in the empty place") if gap else tr("Add to the screen"))

    # - Changes ---------------------------------------------------------------------
    def _picked_commands(self) -> list:
        items = [item for item in self.commands.selectedItems()
                 if item.data(0, COMMAND_ROLE) and not item.isHidden()]
        current = self.commands.currentItem()
        if not items and current is not None and current.data(0, COMMAND_ROLE):
            items = [current]
        order = {id(item): n for n, item in enumerate(self._all_items())}
        items.sort(key=lambda item: order.get(id(item), 0))
        return [{"label": name, "device": device, "command": name}
                for device, name in (item.data(0, COMMAND_ROLE) for item in items)]

    def _all_items(self) -> list:
        out = []
        for top in range(self.commands.topLevelItemCount()):
            parent = self.commands.topLevelItem(top)
            out += [parent.child(row) for row in range(parent.childCount())]
        return out

    def _current(self) -> int:
        return self.sheet.current - self._offset()

    def _place(self, new: list):
        """`new` buttons into the picked empty place, or after the picked button, or at
        the end."""
        index = self._current()
        if 0 <= index < len(self._entries) and self._entries[index] is None and new:
            self._entries[index] = new.pop(0)
            at = index + 1
        else:
            at = index + 1 if 0 <= index < len(self._entries) else len(self._entries)
        self._entries[at:at] = new
        self._show(at + len(new) - 1 if new else index)

    def _add(self):
        new = self._picked_commands()
        if new:
            self._place(new)

    def _add_button(self):
        dialog = ScreenButtonDialog(self.devices, self, participating=self._participating,
                                    shows=("label", "icon") if self.icons else ("label",))
        if dialog.exec() and dialog.result_data:
            self._place([dialog.result_data])

    def _add_gap(self):
        index = self._current()
        at = index + 1 if 0 <= index < len(self._entries) else len(self._entries)
        self._entries.insert(at, None)
        self._show(at)

    def _edit(self):
        index = self._current()
        if not 0 <= index < len(self._entries) or self._entries[index] is None:
            return
        dialog = ScreenButtonDialog(self.devices, self, participating=self._participating,
                                    existing=self._entries[index],
                                    shows=("label", "icon") if self.icons else ("label",))
        if dialog.exec() and dialog.result_data:
            self._entries[index] = dialog.result_data
            self._show(index)

    def _text_edited(self, text: str):
        index = self._current()
        if self._filling or not 0 <= index < len(self._entries) or \
                self._entries[index] is None:
            return
        self._entries[index] = {**self._entries[index], "label": text}
        self._show(index)

    def _remove(self):
        index = self._current()
        if 0 <= index < len(self._entries):
            del self._entries[index]
            self._show(min(index, len(self._entries) - 1))

    def _clear(self):
        self._entries = []
        self._show(-1)

    def _step(self, step: int):
        index = self._current()
        if index >= 0 and 0 <= index + step < len(self._entries):
            self._moved(index, index + step)

    def _moved(self, one: int, other: int):
        entry = self._entries.pop(one)
        self._entries.insert(other, entry)
        self._show(other)

    def _exchanged(self, one: int, other: int):
        self._entries[one], self._entries[other] = self._entries[other], self._entries[one]
        self._show(other)

    def _dropped_in(self, kind: str, index: int):
        new = self._picked_commands()
        if not new:
            return
        if kind == "fill" and 0 <= index < len(self._entries):
            self._entries[index] = new.pop(0)
            at = index + 1
        else:
            at = index
        self._entries[at:at] = new
        self._show(at + len(new) - 1 if new else index)

    def _hint(self, text: str):
        metrics = self.hint.fontMetrics()
        room = max(80, self.under.width() - 8)
        lines, line = [], ""
        for word in text.split():
            trial = f"{line} {word}".strip()
            if line and metrics.horizontalAdvance(trial) > room:
                lines.append(line)
                line = word
            else:
                line = trial
        if line:
            lines.append(line)
        self.hint.setText("\n".join(lines[:3]))
        self.under.setCurrentWidget(self.hint if text else self.fields)

    def eventFilter(self, watched, event):
        if not hasattr(self, "fields"):      # still being built: events of reparenting
            return False
        kind = event.type()
        if kind == QEvent.Type.KeyPress and watched in (self.text, self.find) and \
                event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # Enter keeps what was typed and goes back to the sheet, never Save
            (self.commands if watched is self.find else self.sheet).setFocus()
            return True
        if watched is self.commands and kind == QEvent.Type.KeyPress:
            if self.sheet.drag is not None:
                if event.key() == Qt.Key.Key_Escape:
                    self.sheet.cancel_drag()
                else:
                    self.sheet.update_drag()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._add()
                return True
        if watched is self.commands.viewport():
            return self._list_drag(event)
        return super().eventFilter(watched, event)

    def _list_drag(self, event) -> bool:
        kind = event.type()
        if kind in press_kinds() and event.button() == Qt.MouseButton.LeftButton:
            item = self.commands.itemAt(event.position().toPoint())
            self._list_press = (event.position(), item) \
                if item is not None and item.data(0, COMMAND_ROLE) else None
            return False
        if kind == QEvent.Type.MouseMove and event.buttons() & Qt.MouseButton.LeftButton:
            if self.sheet.drag is not None:
                self.sheet.update_drag(event.globalPosition())
                return True
            press = self._list_press
            if press is not None and (event.position() - press[0]).manhattanLength() >= \
                    QApplication.startDragDistance():
                if not press[1].isSelected():
                    self.commands.setCurrentItem(press[1])
                picked = self._picked_commands()
                if picked:
                    self.sheet.begin_drag(picked[0], count=len(picked))
                    self.sheet.update_drag(event.globalPosition())
                    self.commands.setFocus()
                    return True
            return False
        if kind == QEvent.Type.MouseButtonRelease:
            self._list_press = None
            if self.sheet.drag is not None:
                self.sheet.update_drag(event.globalPosition())
                self.sheet.finish_drag()
                return True
        return False

    # - The favourites' button, the devices taking part, a layout ---------------------
    def follow_favourites(self, favourites, label: str) -> None:
        """Draw ``label`` while ``favourites`` - the favourites page - has any."""
        self._favourites, self._favourites_label = favourites, label
        favourites.changed.connect(self._favourites_changed)
        self._favourites_changed()

    def _favourites_changed(self, *_args) -> None:
        self.show_favourites_button(
            self._favourites_label if self._favourites.get_buttons() else None)

    def show_favourites_button(self, label: str | None):
        current = self._current()
        self._lead = label
        self._show(current if current >= 0 else None)

    def set_participating(self, ids):
        self._participating = list(ids) if ids is not None else None
        self._fill_commands()
        self._filter(self.find.text())

    def _take_layout(self):
        layout = self.layouts.layout(self.kind)
        self._entries = [as_entry(entry) for entry in
                         (layout["soft_buttons"] if layout else [])]
        self.setEnabled(layout is not None)

    def _layout_changed(self):
        if not self._storing:
            self._take_layout()
            self._show()

    # - Out ---------------------------------------------------------------------------
    def apply(self, spec: dict) -> None:
        spec["soft_buttons"] = self.get_buttons()

    def get_buttons(self):
        """The buttons in order, None for a gap; gaps after the last button go."""
        out = [None if entry is None else dict(entry) for entry in self._entries]
        while out and out[-1] is None:
            out.pop()
        return out
