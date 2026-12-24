"""The Commands page of the wizard and the editor: what a device can be told to do.

Each command is a row with the name it was loaded with, the key of its code and a number
of its own, so a rename keeps its code, its keys and its place in the power choices. A
code comes with the model, or is learned from the original remote, typed, read from a
Flipper file or copied from another device of the project.
"""
import copy

from ..i18n import listed, tr, translated, trn
from ..qt.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFormLayout, QCheckBox,
    QTableWidget, QTableWidgetItem, QListWidget, QListWidgetItem, QMenu,
    QAbstractItemView, QHeaderView, QWizardPage
)
from ..qt.QtCore import Qt, pyqtSignal
from ..qt.QtGui import QColor, QCursor

from .. import ir_signal, problems, project_devices, remotes
from . import log_style
from .keys_view import ASSIGNED, CHANGED, FREE, KeysViewChoice, RemoteKeys, legend
from .learned_codes import common_capture, learned_signal
from .protocol_names import _protocol_name
from .ui_helpers import FilterCombo
from .widgets import RemotePickerDialog

# Where a command row keeps the name it was loaded with (CommandsPage.renames).
ORIGINAL_NAME = Qt.ItemDataRole.UserRole + 1
# Where a command row keeps the key of its code in CommandsPage._signals. A code is the
# row's, not the name's: looked up by name, a rename onto a name a removed or renamed
# row had took that row's code, and a code learned under one name was lost when the
# row was renamed.
CODE_KEY = Qt.ItemDataRole.UserRole + 2
# A command row's own number, which the power choices hold: a name they held was renamed
# again on every refresh, so a chain of renames moved power onto the wrong command.
ROW_ID = Qt.ItemDataRole.UserRole + 3
# a command the project's remote cannot send, which a build leaves out
UNSENDABLE_COLOUR = "#b03a2e"


class CommandsPage(QWizardPage):
    learned = pyqtSignal()

    def __init__(self, existing, parent=None, remote=None, others=None):
        super().__init__(parent)
        self._remote = remote
        # The project's other devices, whose commands can be copied in: a command a
        # model's database entry lacks is often in another model's of the same make.
        self._others = [device for device in others or []
                        if device.get("id") != (existing or {}).get("id")]
        # Which commands already carry a captured code. For those the address and
        # command columns are not merely unused - `builder.devices.code_for` returns
        # the stored code and never looks at them - so showing them as editable 00s
        # invited people to type values that could not possibly do anything.
        self._signals = dict((existing or {}).get("signals") or {})
        self._learned = {}                  # code key -> a code brought in here
        self._next_key = 0
        self._copied_definitions: dict = {}
        self._definitions = dict((existing or {}).get("portable_protocol_definitions")
                                 or {})
        self.setTitle(tr("Commands"))
        # Where the device's own page is arranged: its Screen page, or - on a remote
        # with none (the 600, 650, 665 and 700) - this list, whose labels it shows in
        # order. Both texts named a Screen page those remotes do not have.
        self._screen_page = remote is None or "screen" in remote.device_pages
        self.setSubTitle(
            tr("What the device can be told to do. Put a command on one of the remote's own keys "
               "in the picture, or in the Key column of the list.") + " "
            + (tr("Which commands get a button on the device's page of the screen, and in what "
                  "order, is on the Screen page.") if self._screen_page else
               tr("The device's page of the screen shows the commands that have an on-screen "
                  "label, in the order of the list.")))
        layout = QVBoxLayout(self)

        # - Power commands ----------------------------------------------
        # Three fields, because devices genuinely differ. A discrete pair (separate On
        # and Off codes) is what lets an activity turn a television on without turning
        # an already-on one off; a toggle is one code that flips it. Some devices have
        # only one of a pair - a stereo with a dedicated standby key. Collapsing all of
        # this to a single "power command" silently threw the other half away.
        # Its own widget, so the editor can show it with the inputs, where people look
        # for how a device is switched on; adding a learned device keeps it here.
        self.power_box = QWidget()
        pwr_form = QFormLayout(self.power_box)
        pwr_form.setContentsMargins(0, 0, 0, 0)
        # Filterable: these list every command the device has, which for a television
        # is sixty-five entries and a popup taller than the screen.
        self.pwr_on_combo = FilterCombo()
        self.pwr_off_combo = FilterCombo()
        self.pwr_combo = FilterCombo()               # the toggle
        for label, combo in ((tr("Power on:"), self.pwr_on_combo),
                             (tr("Power off:"), self.pwr_off_combo),
                             (tr("Power toggle:"), self.pwr_combo)):
            combo.addItem(tr("(none)"), None)
            combo.setMinimumWidth(220)
            pwr_form.addRow(label, combo)
        layout.addWidget(self.power_box)

        # - Toolbar ------------------------------------------------------
        btn_row = QHBoxLayout()
        self.add_btn    = QPushButton(tr("Add Command"))
        self.remove_btn = QPushButton(tr("Remove"))
        self.learn_btn  = QPushButton(tr("Learn from remote..."))
        self.learn_btn.setToolTip(
            tr("Point the original remote at the Harmony and press a key. Needs libconcord and a "
               "connected remote."))
        self.copy_btn = QPushButton(tr("Copy from..."))   # a longer name pushes Picture/List off
        self.copy_btn.setToolTip(tr("Bring in a command another device in this project has, with "
                                    "its code"))
        self.copy_btn.setVisible(bool(self._others))
        self.copy_btn.clicked.connect(self._copy_command)
        # A code written down, or a Flipper remote file: any device, any remote, no
        # remote to learn from needed.
        self.code_btn = QPushButton(tr("Add a code"))
        self.code_btn.setToolTip(tr("Type a code in any protocol, or bring in the commands of a "
                                    "Flipper .ir file"))
        code_menu = QMenu(self.code_btn)
        code_menu.addAction(tr("Type a code..."), self._type_code)
        code_menu.addAction(tr("From a Flipper .ir file..."), self._flipper_file)
        self.code_btn.setMenu(code_menu)
        for b in (self.add_btn, self.copy_btn, self.remove_btn, self.learn_btn,
                  self.code_btn):
            btn_row.addWidget(b)
        # Only where Afterglow can learn on this remote: the button stood on the One,
        # which has no learning yet, and answered every press with "unknown error".
        self.learn_btn.setVisible(remote is None or remote.can("ir_learning"))
        btn_row.addStretch()
        # The address and command bytes mean something only to someone typing in a
        # code by hand; for everyone else they were two columns of "captured".
        # Under the table it shows the columns of (see below): in the toolbar it pushed
        # Picture/List off the editor once Add a code joined it.
        self.show_codes = QCheckBox(tr("Show codes"))
        self.show_codes.toggled.connect(self._show_code_columns)
        self.view_choice = KeysViewChoice()
        btn_row.addWidget(self.view_choice)
        layout.addLayout(btn_row)

        # The picture: the remote, its keys tinted by whether a command is on them,
        # and the commands on no key beside it.
        self.picture = QWidget()
        picture = QHBoxLayout(self.picture)
        picture.setContentsMargins(0, 0, 0, 0)
        self.keys_view = RemoteKeys(remote)
        self.keys_view.key_clicked.connect(self._key_clicked)
        picture.addWidget(self.keys_view, 3)
        side = QVBoxLayout()
        side.addWidget(QLabel("<b>" + tr("On no key") + "</b>"))
        self.unplaced = QListWidget()
        self.unplaced.setToolTip(tr("Pick one, then click a key to put it there."))
        side.addWidget(self.unplaced, 1)
        hint = QLabel(tr("Pick a command here, then click a key to put it there. Click a key on "
                         "its own to change or clear it. Hover over a key to see what it sends."))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        side.addWidget(hint)
        side.addWidget(legend([(ASSIGNED, tr("Sends a command")), (FREE, tr("Nothing"))]))
        self.clash_legend = legend([(CHANGED, tr("More than one command"))])
        self.clash_legend.setVisible(False)
        side.addWidget(self.clash_legend)
        picture.addLayout(side, 2)
        layout.addWidget(self.picture, 1)

        # - Command table (col 4 = clickable hard-key button) --------------
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            [tr("Name"), tr("On screen as"), tr("Address (hex)"), tr("Command (hex)"), tr("Key")])
        self.table.horizontalHeaderItem(1).setToolTip(
            tr("The text a button for the command shows on the remote's screen. Until the device's "
               "page is arranged on the Screen page, a command left empty here has no button; it "
               "still works on a key and in activities.")
            if self._screen_page else
            tr("The text a button for the command shows on the device's page of the remote's "
               "screen, in the order of this list. A command left empty here has no button; it "
               "still works on a key and in activities."))
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        # Only cols 0-3 are text-editable; col 4 is opened via cell click
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked |
                                   QAbstractItemView.EditTrigger.SelectedClicked)
        self.table.cellClicked.connect(self._on_cell_clicked)
        self.table.itemChanged.connect(self._name_edited)
        layout.addWidget(self.table)
        layout.addWidget(self.show_codes)
        self._show_code_columns(False)
        self.view_choice.changed.connect(self._show_picture)

        # What stops a build: a key more than one command is on
        self._dup_lbl = QLabel()
        self._dup_lbl.setWordWrap(True)
        self._dup_lbl.setStyleSheet(log_style.text_colour("error", self._dup_lbl))
        self._dup_lbl.setVisible(False)
        layout.addWidget(self._dup_lbl)

        # Load existing commands
        for cmd in existing.get("commands", []):
            self._add_row(*self._with_signal_fields(cmd))
        # the names the device came with: one no row has any more was removed
        self._loaded_names = [str(cmd[0]) for cmd in existing.get("commands", []) if cmd]
        self._refresh_pwr_combo(existing.get("power_cmd"),
                                on=existing.get("power_on_cmd"),
                                off=existing.get("power_off_cmd"))

        self.add_btn.clicked.connect(self._add_empty)
        self.remove_btn.clicked.connect(self._remove_selected)
        self.learn_btn.clicked.connect(self._learn_command)
        self._show_picture(self.view_choice.is_picture())
        self._keys_changed()

    # - The picture --------------------------------------------------
    def _show_picture(self, picture):
        """The picture or the table. Adding, removing and the codes are the table's."""
        self.picture.setVisible(picture)
        for widget in (self.table, self.add_btn, self.remove_btn, self.show_codes):
            widget.setVisible(not picture)
        if picture:
            self.refresh_picture()

    def _key_owners(self) -> dict:
        """{key: the rows of the commands on it}."""
        owners = {}
        for row in range(self.table.rowCount()):
            for slot in self._hard_slots(row):
                owners.setdefault(self._key_of(slot), []).append(row)
        return owners

    def _profile(self):
        return self._remote or remotes.default()

    def _key_of(self, slot):
        """The key a row's key name means on this remote, whichever spelling it has."""
        return self._profile().hard_key_aliases.get(slot, slot)

    def _clashes(self) -> dict:
        """{key: its commands} for every key more than one command is on. A build
        refuses these on every remote, by the same rule, once it has left out the
        commands the remote cannot send."""
        rows = []
        for row in range(self.table.rowCount()):
            slots, name = self._hard_slots(row), self._row_name(row)
            code = self._signals.get(self.table.item(row, 0).data(CODE_KEY)) or {}
            if slots and name and not self._cannot_send(code):
                rows.append([name, "", "", "", slots])
        return project_devices.keys_in_conflict({"commands": rows}, self._profile())

    def _row_name(self, row):
        return (self.table.item(row, 0) or QTableWidgetItem("")).text().strip()

    def refresh_picture(self):
        owners, clashes = self._key_owners(), self._clashes()
        label = self.keys_view.label
        self.keys_view.set_states({
            key: ((CHANGED, tr("{key}: {commands}. No configuration can be built until it has one "
                               "command.", key=label(key), commands=listed(clashes[key])))
                  if key in clashes else
                  (ASSIGNED, tr("{key}: sends {command}", key=label(key),
                                command=self._row_name(owners[key][0])))
                  if key in owners else (FREE, tr("{key}: nothing", key=label(key))))
            for key in self.keys_view.keys()})
        self.clash_legend.setVisible(bool(clashes))
        self.unplaced.clear()
        for row in range(self.table.rowCount()):
            name = self._row_name(row)
            if name and not self._hard_slots(row):
                item = QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole, row)
                self.unplaced.addItem(item)

    def _key_clicked(self, key):
        """Put the command picked beside the picture on the key, or ask what goes
        there."""
        picked = self.unplaced.currentItem()
        if picked is not None and picked.isSelected():
            self._place(key, picked.data(Qt.ItemDataRole.UserRole))
            return
        owners = self._key_owners()
        menu = QMenu(self)
        menu.addSection(self.keys_view.label(key))
        clear = menu.addAction(tr("Nothing"))
        clear.setEnabled(key in owners)
        menu.addSeparator()
        rows = {}
        for row in range(self.table.rowCount()):
            name = self._row_name(row)
            if name:
                action = menu.addAction(name)
                action.setCheckable(True)
                action.setChecked(row in owners.get(key, ()))
                rows[action] = row
        chosen = menu.exec(QCursor.pos())
        if chosen is clear:
            self._place(key, None)
        elif chosen in rows:
            self._place(key, rows[chosen])

    def _place(self, key, row):
        """Put a key on a command's row - or on none - taking it off any other."""
        self._take_off_others(key, row)
        if row is not None and key not in map(self._key_of, self._hard_slots(row)):
            self._set_hard_key_btn(row, self._hard_slots(row) + [key], keep_extra=False)
        self.keys_view.select(key)
        self._keys_changed()

    def _take_off_others(self, key, row):
        """A key holds one command: taken from every other row that has it."""
        for other in range(self.table.rowCount()):
            slots = self._hard_slots(other)
            left = [slot for slot in slots if self._key_of(slot) != key]
            if other != row and left != slots:
                self._set_hard_key_btn(other, left or None, keep_extra=False)

    def _show_code_columns(self, shown):
        for column in (2, 3):
            self.table.setColumnHidden(column, not shown)

    # - Template loading ---------------------------------------------
    def load_template(self, t):
        self.table.setRowCount(0)
        self._signals = dict(t.get("signals") or {})
        self._learned = {}
        self._copied_definitions = {}       # what was copied in went with the rows
        self._definitions = dict(t.get("portable_protocol_definitions") or {})
        for cmd in t.get("commands", []):
            self._add_row(*self._with_signal_fields(cmd))
        self._refresh_pwr_combo(t.get("power_cmd"), on=t.get("power_on_cmd"),
                                off=t.get("power_off_cmd"))
        self._keys_changed()

    # - Row management -----------------------------------------------
    def _add_empty(self):
        self._add_row("NewCommand", "New", "00", "00", None)
        self._refresh_pwr_combo()

    def _with_signal_fields(self, command):
        """Fill old projects whose semantic signals predate populated table cells."""
        from .. import device_json

        row = list(command)
        while len(row) < 5:
            row.append(None if len(row) == 4 else "")
        address, value = device_json.command_fields(self._signals.get(str(row[0]), {}))
        if not row[2]:
            row[2] = address
        if not row[3]:
            row[3] = value
        return row

    def _new_key(self, signal: dict) -> str:
        """Keep `signal` under a key no command name can be, and return the key."""
        self._next_key += 1
        key = f"\x00{self._next_key}"
        self._signals[key] = signal
        return key

    def _add_row(self, name, label, addr, cmd, hardslot, key=None):
        r = self.table.rowCount()
        self.table.insertRow(r)
        # A command with a captured code is played back as-is; its address and command
        # bytes are not consulted. Rather than offer two boxes that quietly do nothing,
        # show what will actually be sent, and keep the stored values out of sight so
        # nothing is lost on the way back out.
        if key is None and str(name) in self._signals:
            key = str(name)                 # loaded with the device: kept by its name
        signal = self._signals.get(key) or {} if key is not None else {}
        # A code read from a remote and made portable is a protocol with its whole
        # transmission fixed and no parameter to edit: captured, as far as these go.
        fixed = signal.get("kind") == "protocol" and not signal.get("parameters")
        captured = signal.get("kind") in ("waveform", "backend-opaque") or fixed
        cannot = self._cannot_send(signal)
        for col, val in enumerate([str(name), str(label), str(addr), str(cmd)]):
            item = QTableWidgetItem(val)
            if col == 0:
                self._next_key += 1
                item.setData(ROW_ID, self._next_key)
            if col == 0 and key is not None:
                item.setData(CODE_KEY, key)
                if key == str(name):
                    # the name it came with: a rename is followed everywhere the
                    # command is named (renames)
                    item.setData(ORIGINAL_NAME, str(name))
            if cannot and col in (0, 1):
                item.setForeground(QColor(UNSENDABLE_COLOUR))
                item.setToolTip(cannot)
            if captured and col in (2, 3):
                item.setData(Qt.ItemDataRole.UserRole, val)      # keep the real value
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setForeground(Qt.GlobalColor.gray)
                if col == 2:
                    item.setText(tr("captured"))
                    item.setToolTip(tr("This command plays a captured code. Its address and "
                                       "command bytes are not used."))
                else:
                    kind = signal.get("kind", "captured")
                    item.setText(
                        tr("extender") if ir_signal.through_extender(signal)
                        else tr("900 code") if kind == "backend-opaque"
                        else _protocol_name(signal.get("protocol"), {
                            "portable_protocol_definitions": self._definitions})
                        if fixed else kind)
                    item.setToolTip(cannot or
                                    tr("This signal has no editable address/command parameter."))
            self.table.setItem(r, col, item)
        # Hard key column: a button showing the current mapping
        self._set_hard_key_btn(r, hardslot)

    def _cannot_send(self, signal: dict) -> str:
        """Why this project's remote cannot send a command, or "" when it can.

        Only a remote's own Code is asked about: a Harmony 900's, read from its
        configuration, which another remote has no way to play. Such a command is left
        out of a build (`migrate.without_unsendable`), so its row says so first."""
        if signal.get("kind") != "backend-opaque" or self._remote is None:
            return ""
        from .. import migrate
        probe = {"devices": [{"signals": {"Probe": signal}}]}
        lost = migrate.unsendable(probe, self._remote)
        if not lost:
            return ""
        if ir_signal.through_extender(signal):
            return tr("Afterglow cannot send this command: {reason}. It is left out when the "
                      "configuration is built. To send it straight from the remote, add the device "
                      "again with Find model, or learn the command from the original remote.",
                      reason=migrate.plain_reason(lost[0][1][0][1]))
        return tr("{model} cannot send this command: it is a Harmony 900 or 1100's own code, read "
                  "from its configuration. It is left out when the configuration is built. Delete "
                  "the device and add it again with Find model, or learn the command from the "
                  "original remote.", model=self._remote.model)

    def _set_hard_key_btn(self, row, slot, keep_extra=True):
        """Place or replace the hard-key button in column 4 for the given row.

        A command can sit on more than one key - a set-top box with Menu on both Menu
        and Exit is ordinary, and donors carry several. The button can only show one, so
        it shows the first and carries the rest; taking `slot[0]` and discarding the
        remainder meant opening a device and pressing Save silently unbound the second
        key, undoing on the way out exactly what the importer had just been fixed to
        keep.
        """
        slots = ([s for s in slot if s] if isinstance(slot, (list, tuple))
                 else ([slot] if slot else []))
        if keep_extra:
            previous = self._hard_slots(row)
            if slots and len(previous) > 1:
                slots = slots[:1] + [s for s in previous[1:] if s not in slots]
        primary = slots[0] if slots else None
        label = self.keys_view.label(primary) if primary else tr("(none)")
        if len(slots) > 1:
            label += f"  +{len(slots) - 1}"
        btn = QPushButton(label)
        if len(slots) > 1:
            btn.setToolTip(tr("Also on: {keys}", keys=", ".join(
                self.keys_view.label(s) for s in slots[1:])))
        btn.setProperty("hardslots", slots)
        btn.setProperty("hardslot", primary)
        btn.setFlat(False)
        # The row is looked up when clicked: one fixed here went stale when a row above
        # was removed, and the picker then opened for - and moved the key to - another.
        btn.clicked.connect(lambda _, b=btn: self._open_picker(self._row_of_key_button(b)))
        self.table.setCellWidget(row, 4, btn)

    def _row_of_key_button(self, button) -> int:
        """The row whose key button `button` is, now."""
        return next((r for r in range(self.table.rowCount())
                     if self.table.cellWidget(r, 4) is button), -1)

    def _hard_slots(self, row):
        """Every key this row's command sits on, in order."""
        widget = self.table.cellWidget(row, 4)
        if widget is None:
            return []
        slots = widget.property("hardslots")
        if slots:
            return list(slots)
        single = widget.property("hardslot")
        return [single] if single else []

    def _remove_selected(self):
        rows = sorted({i.row() for i in self.table.selectedItems()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)
        self._keys_changed()
        self._refresh_pwr_combo()

    # - Remote picker ------------------------------------------------
    def _on_cell_clicked(self, row, col):
        if col == 4:
            self._open_picker(row)

    def _open_picker(self, row):
        if row < 0:
            return
        current = self._hard_slots(row)
        # The keys other rows hold, and which command holds each
        used = {}
        for r in range(self.table.rowCount()):
            if r != row:
                for slot in self._hard_slots(r):
                    used.setdefault(slot, self._row_name(r))
        dlg = RemotePickerDialog(current, used, self, remote=self._remote,
                                 command=self._row_name(row), also=True)
        if dlg.exec():
            if dlg.chosen:
                self._take_off_others(dlg.chosen, row)
            if dlg.adding:
                if dlg.chosen not in current:
                    self._set_hard_key_btn(row, current + [dlg.chosen], keep_extra=False)
            else:
                self._set_hard_key_btn(row, dlg.chosen)
            self._keys_changed()

    # - Two commands on one key ---------------------------------------
    def _keys_changed(self):
        """Say which keys more than one command is on - under the table, on the rows'
        key buttons and on the picture."""
        clashes = self._clashes()
        for row in range(self.table.rowCount()):
            button = self.table.cellWidget(row, 4)
            clashing = any(self._row_name(row) in clashes.get(self._key_of(slot), ())
                           for slot in self._hard_slots(row))
            button.setStyleSheet(log_style.text_colour("error", self) if clashing else "")
        label = self.keys_view.label
        self._dup_lbl.setText(
            tr("No configuration can be built while a key has more than one command: {keys}. "
               "Leave each key one command.", keys="; ".join(
                   # tr: one of a list: a key's name, and the commands it has
                   tr("{key} has {commands}", key=label(key), commands=listed(names))
                   for key, names in clashes.items())) if clashes else "")
        self._dup_lbl.setVisible(bool(clashes))
        self.refresh_picture()

    # - Power command dropdowns ----------------------------------------
    def _power_combos(self):
        return {"power_on_cmd": self.pwr_on_combo, "power_off_cmd": self.pwr_off_combo,
                "power_cmd": self.pwr_combo}

    def _rows(self) -> list[tuple[int, str, str | None]]:
        """(row number, name now, name it came with) for every named command row."""
        out = []
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item is not None and item.text().strip():
                out.append((item.data(ROW_ID), item.text().strip(),
                            item.data(ORIGINAL_NAME)))
        return out

    def _refresh_pwr_combo(self, select=None, on=None, off=None):
        """Re-populate the power dropdowns from the current table contents. Each holds a
        row, so it follows the row through any renames; a name given (`select`, `on`,
        `off`, as a device or model says them) picks the row of that name."""
        rows = self._rows()
        for wanted, combo in zip((on, off, select), (self.pwr_on_combo,
                                                     self.pwr_off_combo, self.pwr_combo)):
            if wanted is not None:
                previous = next((row for row, name, _o in rows if name == wanted),
                                next((row for row, _n, original in rows
                                      if original == wanted), None))
            else:
                previous = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(tr("(none)"), None)
            for row, name, _original in rows:
                combo.addItem(name, row)
            index = combo.findData(previous) if previous is not None else -1
            if index >= 0:
                combo.setCurrentIndex(index)
            combo.blockSignals(False)

    def _name_of_row(self, row) -> str | None:
        return next((name for number, name, _o in self._rows() if number == row), None)


    def power_fields(self) -> dict:
        """Only the power fields that are actually set, for the device spec."""
        out = {}
        for key, combo in self._power_combos().items():
            name = self._name_of_row(combo.currentData())
            if name:
                out[key] = name
        return out

    # - Codes brought in: learned, typed, from a Flipper file ----------
    def _learn_command(self):
        """Learn one command straight off the original remote.

        The learned waveform is stored as a recorded capture, which is how the format
        carries a code no protocol describes: the command's <Code> points into
        SsIr.bin and its <Protocol> is -1.
        """
        from ..qt.QtWidgets import QInputDialog, QMessageBox

        from .. import concord
        from .remote_ops import run_with_progress

        # A greyed-out button with the reason in a tooltip read as "this device cannot
        # learn". Saying why when it is pressed is the same check, and gets read.
        if not concord.available():
            try:
                concord._load()
                reason = ""
            except concord.NotAvailable as error:
                reason = f"{error}\n\n"
            QMessageBox.information(
                self, tr("Learning needs libconcord"),
                reason + tr("Once it is installed, Learn from remote adds the key to this device "
                            "as a recording of what the original remote sends."))
            return

        name, ok = QInputDialog.getText(
            self, tr("Learn a command"),
            tr("What is this key called? (e.g. PowerOn, VolumeUp)"))
        name = (name or "").strip()
        if not ok or not name:
            return
        # A key the device has already - a database TV's Menu - is learned over its
        # code. A second row of the same name made Save refuse the whole device.
        row = next((r for r in range(self.table.rowCount())
                    if (self.table.item(r, 0) or QTableWidgetItem("")).text().strip()
                    .casefold() == name.casefold()), None)
        if row is not None:
            name = self.table.item(row, 0).text().strip()
            if QMessageBox.question(
                    self, tr("Learn a command"),
                    tr("This device already has '{name}'. Learning it replaces its code with what "
                       "the original remote sends; its keys and the activities that use it stay as "
                       "they are.\n\nLearn it again?", name=name),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            ) != QMessageBox.StandardButton.Yes:
                return

        # Twice, and the two compared: one capture is not always the code - a tester
        # comparing learned codes found them differ from press to press.
        while True:
            captures = []
            for ask in (tr("Point the original remote at the front of the Harmony and press "
                           "'{key}' - briefly...", key=name),
                        tr("Point the original remote at the front of the Harmony and press again "
                           "'{key}' - briefly...", key=name)):
                ok, message, capture = run_with_progress(
                    self, "learn", tr("Learning"), ask,
                    name=name, identify=getattr(self._remote, "identify_to_learn",
                                                   False))
                if not ok or not capture:
                    from .problem_box import show_text
                    show_text(self, tr("Learning failed"),
                              message or translated(concord.NOTHING_LEARNED))
                    return
                captures.append(capture)
            capture = common_capture(*captures)
            if capture is not None:
                break
            again = QMessageBox.question(
                self, tr("The two presses differ"),
                problems.say("learn.differ", name=name),
                QMessageBox.StandardButton.Retry | QMessageBox.StandardButton.Cancel)
            if again != QMessageBox.StandardButton.Retry:
                return

        signal = learned_signal(capture)
        self._put_code(name, signal, "learned",
                       tr("Learned from the original remote: it sends what was captured."))
        # One word on how it is kept; the pairs and the carrier are in the log.
        QMessageBox.information(self, tr("Learned"), (
            tr("Learning was successful. Saved as protocol.") if signal.get("kind") == "protocol"
            else tr("Learning was successful. Saved as waveform.")))

    def _row_of(self, name: str) -> int | None:
        """The row of a command by its name, whatever its case."""
        return next((r for r in range(self.table.rowCount())
                     if (self.table.item(r, 0) or QTableWidgetItem("")).text().strip()
                     .casefold() == name.casefold()), None)

    def _put_code(self, name: str, signal: dict, source: str, tooltip: str,
                  refresh: bool = True) -> None:
        """A code this dialog brought in - learned, typed or from a file - as the
        command's: a new row, or the code of the row that has the name already, its keys
        and activities kept."""
        row = self._row_of(name)
        key = self._new_key(signal)
        self._learned[key] = signal
        if row is None:
            self._add_row(name, name, "", "", None, key=key)
        else:
            self.table.item(row, 0).setData(CODE_KEY, key)
            for col, text in ((2, source), (3, signal.get("kind", source))):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, "")
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setForeground(Qt.GlobalColor.gray)
                item.setToolTip(tooltip)
                self.table.setItem(row, col, item)
        if refresh:
            self._refresh_pwr_combo()
            self._keys_changed()
            self.learned.emit()

    def _type_code(self):
        """A code typed by hand, in any protocol the IRP definitions describe."""
        from ..qt.QtWidgets import QMessageBox
        from .code_entry import CodeEntryDialog

        dialog = CodeEntryDialog(self)
        if not dialog.exec() or not dialog.result:
            return
        name, signal = dialog.result
        row = self._row_of(name)
        if row is not None and QMessageBox.question(
                self, tr("Type a code"),
                tr("This device already has '{name}'. The code typed replaces its code; its keys "
                   "and the activities that use it stay as they are.\n\nReplace it?",
                   name=self.table.item(row, 0).text().strip()),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Yes:
            return
        self._put_code(name, signal, "typed", tr(
            "Typed by hand: {protocol}",
            protocol=str((signal.get("provenance") or {}).get("protocol", ""))))

    # - Flipper import ------------------------------------------------
    def _flipper_file(self):
        """Every command of a Flipper ``.ir`` file the owner has, read as the online
        Flipper-IRDB's are. One that cannot be sent is left out and named."""
        from ..qt.QtWidgets import QFileDialog, QMessageBox
        from .. import public_ir_sources

        path, _ = QFileDialog.getOpenFileName(
            self, tr("A Flipper .ir file"), "", tr("Flipper IR files (*.ir);;All files (*)"))
        if not path:
            return
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                commands = public_ir_sources.flipper_file(handle.read())
        except OSError as error:
            from .problem_box import report
            report(self, tr("A Flipper .ir file"), error, "open", path)
            return
        usable = _distinct_names([entry for entry in commands if entry["signal"] is not None])
        left_out = [entry for entry in commands if entry["signal"] is None]
        if not usable:
            QMessageBox.warning(self, tr("A Flipper .ir file"),
                                tr("It has no command Afterglow can send.")
                                + _left_out_text(left_out))
            return
        clashes = [entry["name"] for entry in usable if self._row_of(entry["name"]) is not None]
        if clashes:
            answer = QMessageBox.question(
                self, tr("A Flipper .ir file"),
                trn("This device already has {n} of its commands ({names}). Take the file's code "
                    "for it too? Its keys and the activities that use it stay as they are.\n\nNo "
                    "keeps the device's own code for it.",
                    "This device already has {n} of its commands ({names}). Take the file's "
                    "codes for those too? Their keys and the activities that use them stay as "
                    "they are.\n\nNo keeps the device's own codes for them.",
                    len(clashes),
                    names=", ".join(clashes[:5]) + (", ..." if len(clashes) > 5 else "")),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                | QMessageBox.StandardButton.Cancel)
            if answer == QMessageBox.StandardButton.Cancel:
                return
            if answer == QMessageBox.StandardButton.No:
                usable = [entry for entry in usable if entry["name"] not in clashes]
        for entry in usable:
            self._put_code(entry["name"], entry["signal"], "flipper",
                           tr("From a Flipper .ir file"), refresh=False)
        self._refresh_pwr_combo()
        self._keys_changed()
        self.learned.emit()
        QMessageBox.information(self, tr("A Flipper .ir file"),
                                trn("{n} command brought in.", "{n} commands brought in.",
                                    len(usable))
                                + _left_out_text(left_out))

    def brought_in(self) -> list[str]:
        """The commands whose code the owner brought in here: learned, typed, read from
        a file or copied from another device."""
        return [name for r in range(self.table.rowCount())
                if (name := self._row_name(r))
                and str(self.table.item(r, 0).data(CODE_KEY) or "").startswith("\x00")]

    def learned_captures(self) -> dict:
        """Codes learned, typed or read from a file in this dialog, by the name their row
        has now - one whose row was removed is gone with it."""
        out = {}
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            key = item.data(CODE_KEY) if item is not None else None
            if key in self._learned and item.text().strip():
                out[item.text().strip()] = _named(self._learned[key],
                                                  item.text().strip(), key)
        return out

    # - Data extraction -----------------------------------------------
    def get_commands(self):
        cmds = []
        for r in range(self.table.rowCount()):
            name  = (self.table.item(r, 0) or QTableWidgetItem("")).text().strip()
            label = (self.table.item(r, 1) or QTableWidgetItem("")).text().strip()
            # For a captured command the cells show the code, not the bytes; the real
            # values live behind them so a round trip through this page changes nothing.
            def cell(col, fallback="00"):
                item = self.table.item(r, col)
                if item is None:
                    return fallback
                kept = item.data(Qt.ItemDataRole.UserRole)
                return (kept if kept is not None else item.text()).strip()
            addr  = cell(2)
            cmd   = cell(3)
            # One key stays a plain string, several become a list - the shape the
            # builder and the importer both already use.
            slots = self._hard_slots(r)
            hard = slots[0] if len(slots) == 1 else (slots or None)
            if name:
                # A list, as a project read from a file has it: code that renames or
                # drops a key changes the row in place.
                cmds.append([name, label, addr, cmd, hard])
        return cmds

    def _copy_command(self):
        """Copy commands, codes and all, from another device of the project."""
        from ..qt.QtWidgets import QDialog, QDialogButtonBox, QTreeWidget, QTreeWidgetItem

        dialog = QDialog(self)
        dialog.setWindowTitle(tr("Copy commands from another device"))
        layout = QVBoxLayout(dialog)
        tree = QTreeWidget()
        tree.setHeaderHidden(True)
        tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        for device in self._others:
            parent = QTreeWidgetItem([device.get("label") or str(device.get("id"))])
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            for row in device.get("commands") or []:
                name = str(row[0])
                signal = (device.get("signals") or {}).get(name)
                if signal is None:
                    continue
                child = QTreeWidgetItem([name])
                definition = (device.get("portable_protocol_definitions") or {}).get(
                    signal.get("protocol") or "")
                child.setData(0, Qt.ItemDataRole.UserRole, (name, signal, definition))
                parent.addChild(child)
            if parent.childCount():
                tree.addTopLevelItem(parent)
        layout.addWidget(QLabel(tr("Pick the commands to copy into this device:")))
        layout.addWidget(tree)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(420, 480)
        if not dialog.exec():
            return
        self.copy_commands([item.data(0, Qt.ItemDataRole.UserRole)
                            for item in tree.selectedItems()])

    def copy_commands(self, picked):
        """Add each ``(name, signal)`` or ``(name, signal, definition)``, renamed when
        this device has the name already. The definition of a protocol the source device
        carries travels with the code: without it the copy builds only while that
        device is still in the project."""
        import copy
        taken = {name for name, *_rest in self.get_commands()}
        codes = (self._signals.get(self.table.item(row, 0).data(CODE_KEY)) or {}
                 for row in range(self.table.rowCount()))
        in_use = {code.get("protocol") for code in codes}
        for name, signal, *definition in picked or []:
            protocol = signal.get("protocol")
            if definition and definition[0] and protocol:
                # one left by copies removed again gives way to the one copied now
                if protocol not in in_use:
                    self._copied_definitions[protocol] = copy.deepcopy(definition[0])
                self._copied_definitions.setdefault(protocol, copy.deepcopy(definition[0]))
                in_use.add(protocol)
            new, number = name, 2
            while new in taken:
                new, number = f"{name} ({number})", number + 1
            taken.add(new)
            key = self._new_key(dict(copy.deepcopy(signal), name=new))
            self._add_row(new, new, "", "", None, key=key)
        self._refresh_pwr_combo()
        if self.picture.isVisible():
            self.refresh_picture()

    def renames(self) -> dict:
        """{the name a command came with: the name it has now}, for every renamed one."""
        out = {}
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item is None:
                continue
            original, now = item.data(ORIGINAL_NAME), item.text().strip()
            if original and now and original != now:
                out[original] = now
        return out

    def removed(self) -> list[str]:
        """The commands the device came with that no row is any more: removed here, or
        gone with a model picked in their place. A row is the command it was loaded as
        whatever it is called now, so a command removed and another renamed to its name
        is still a removal; a row added here is the command it is named."""
        kept = set()
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item is not None:
                kept.add(item.data(ORIGINAL_NAME) or item.text().strip())
        return [name for name in getattr(self, "_loaded_names", []) if name not in kept]

    def _name_edited(self, item):
        """A command renamed: the power choices follow it."""
        if item.column() == 0:
            self._refresh_pwr_combo()
            # not for a row being added, which is on no key yet
            if self.table.cellWidget(item.row(), 4) is not None:
                self._keys_changed()

    def updated_signals(self, commands=None):
        """Return one portable signal for every command row."""
        import copy

        from .. import device_json

        rows = commands if commands is not None else self.get_commands()
        # Each row's own code, by its key, under the name the row has now: a rename
        # keeps the row's code, a removed row's code goes with it, and a name another
        # row once had brings nothing of that row's.
        updated = {}
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            name = item.text().strip() if item is not None else ""
            key = item.data(CODE_KEY) if item is not None else None
            if name and key in self._signals and name not in updated:
                updated[name] = _named(self._signals[key], name, key)
        exemplars = [signal for signal in list(updated.values()) + list(self._signals.values())
                     if signal.get("kind") == "protocol"]
        protocol_ids = {signal.get("protocol") for signal in exemplars}
        exemplar = exemplars[0] if len(protocol_ids) == 1 else None
        for row in rows:
            name = str(row[0])
            if name not in updated and exemplar is not None:
                updated[name] = copy.deepcopy(exemplar)
                updated[name]["name"] = name
        wanted = {str(row[0]) for row in rows}
        updated = {name: signal for name, signal in updated.items() if name in wanted}
        return device_json.update_signal_fields(updated, rows)


def _named(signal: dict, name: str, key: str) -> dict:
    """A row's code under the name the row has now: a copy, its own `name` (if it says
    one) made the row's; one kept under that very name is handed back as it was."""
    out = copy.deepcopy(signal)
    if "name" in out or name != key:
        out["name"] = name
    return out


def _distinct_names(entries: list[dict]) -> list[dict]:
    """A file's commands with every name its own: a Flipper file can hold two commands of
    one name (or of names differing only in case), and bringing both in under it kept
    only the last. The later ones are numbered, as a copied command is: "Power (2)"."""
    taken, out = set(), []
    for entry in entries:
        name, number = entry["name"], 2
        while name.lower() in taken:
            name, number = f"{entry['name']} ({number})", number + 1
        taken.add(name.lower())
        out.append(dict(entry, name=name) if name != entry["name"] else entry)
    return out


def _left_out_text(left_out: list[dict]) -> str:
    """The commands a file had that cannot be sent, and why - a few, then a count."""
    if not left_out:
        return ""
    lines = [f"- {entry['name']}: {entry['reason']}" for entry in left_out[:6]]
    if len(left_out) > 6:
        lines.append("- " + trn("and {n} more", len(left_out) - 6))
    return "\n\n" + trn("Left out, as it cannot be sent ({n}):",
                        "Left out, as they cannot be sent ({n}):",
                        len(left_out)) + "\n" + (
        "\n".join(lines))
