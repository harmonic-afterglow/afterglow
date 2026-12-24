from ..i18n import later, listed, tr, translated
from ..qt.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QTableWidget, QTableWidgetItem,
    QAbstractItemView, QHeaderView, QDialog, QFormLayout, QComboBox,
    QDialogButtonBox, QLabel, QLineEdit, QSpinBox, QMessageBox,
    QMenu, QRadioButton, QStackedWidget
)
from ..qt.QtCore import Qt, pyqtSignal
from ..qt.QtGui import QIntValidator, QKeySequence, QShortcut

from .drag_rows import RowDragger, move_table_row
from .ui_helpers import FilterCombo, order_by_participation, whole_text

class CommandPicker(QDialog):
    """A device and one of its commands. Nothing is chosen for you: the device's first
    command was, and a television's first is "-", the dash of a channel like 7-1, which
    read as "no command" and was sent all the same. OK waits for a command. `preset`
    (device, command, modifier, held ms) opens it on a step being changed; `device`
    alone opens it on that device - the one the step before acts on, as a tester
    choosing the TV again for every step of a long macro asked.

    How long the code is sent for is the step's fifth item, in ms. Without it a Hold went
    out as one short press, and an Apple TV opens Control Center only on a long Home."""

    def __init__(self, devices, parent=None, participating=None, preset=None,
                 device=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Add Command") if preset is None else tr("Change Command"))
        self.devices = devices
        self.result_cmd = None
        self.result_held = None

        layout = QFormLayout(self)
        # Filterable and bounded: a device with seventy commands opened a list taller
        # than the screen, and what you wanted was not always reachable.
        self.dev_combo = FilterCombo()
        self.dev_combo.setEditable(False)
        ordered, split = order_by_participation(devices, participating)
        self.dev_combo.set_items([(d.get("label", "?"), d["id"]) for d in ordered])
        if split:
            self.dev_combo.insertSeparator(split)

        self.cmd_combo = FilterCombo()
        # Press vs Hold. Real configs use Hold more often than Press - a volume key
        # that only ever sends Press steps one notch and stops.
        self.mod_combo = QComboBox()
        self.mod_combo.addItem(tr("Press (a single tap)"), "Press")
        self.mod_combo.addItem(tr("Hold (repeat while held)"), "Hold")
        layout.addRow(tr("Device:"), self.dev_combo)
        layout.addRow(tr("Command:"), self.cmd_combo)
        whole_text(self.dev_combo)
        layout.addRow(tr("Send as:"), self.mod_combo)
        self.held = QSpinBox()
        self.held.setRange(0, 30000)
        self.held.setSingleStep(100)
        self.held.setSuffix(" ms")
        self.held.setSpecialValueText(tr("not held"))
        # Logitech's own files give a long press as Press with a held time, never Hold
        # with one; every builder writes the time for either (harmony_pk/builder/
        # actions.py `_a_send`), so both stay open
        self.held.setToolTip(tr("How long the remote keeps sending the code, as if the key were "
                                "held that long. A long press is Press with a time here, as "
                                "Logitech's own setups write it: an Apple TV's Home for Control "
                                "Center needs about 1500 ms."))
        layout.addRow(tr("Held for:"), self.held)
        
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addRow(btns)
        self.ok = btns.button(QDialogButtonBox.StandardButton.Ok)

        self.dev_combo.currentIndexChanged.connect(self._dev_changed)
        self.cmd_combo.currentIndexChanged.connect(self._ready)
        # a command typed out in full is chosen, as one picked from the list is: OK
        # stayed grey until it was picked, or Return pressed
        self.cmd_combo.lineEdit().textEdited.connect(self._ready)
        if preset is not None:
            self.dev_combo.select_data(preset[0])
        elif device is not None:
            self.dev_combo.select_data(device)
        if self.dev_combo.count() > 0:
            self._dev_changed()
        if preset is not None:
            self.cmd_combo.select_data(preset[1])
            index = self.mod_combo.findData(preset[2] if len(preset) > 2 else "Press")
            self.mod_combo.setCurrentIndex(max(index, 0))
            self.held.setValue(int(preset[3] or 0) if len(preset) > 3 else 0)
        self._ready()

    def _dev_changed(self):
        device = next((d for d in self.devices
                       if d["id"] == self.dev_combo.currentData()), None)
        # the command chosen, kept where the other device has one of that name: a step
        # moved from the receiver's Mute to the TV's had to have Mute found again
        before = self.cmd_combo.currentData()
        names = [c[0] for c in (device or {}).get("commands", [])]
        self.cmd_combo.set_items([(name, name) for name in names])
        same = next((name for name in names if before and name == before), None) or \
            next((name for name in names
                  if before and name.casefold() == str(before).casefold()), None)
        self.cmd_combo.setCurrentIndex(self.cmd_combo.findData(same) if same else -1)
        self.cmd_combo.lineEdit().setPlaceholderText(tr("choose a command (type to filter)"))
        whole_text(self.cmd_combo)
        self._ready()

    def _chosen(self):
        """The command whose name is exactly what the command box holds - picked from the
        list or typed out in full - or None: a part of a name, or another case, is not
        one."""
        text = self.cmd_combo.lineEdit().text()
        index = self.cmd_combo.findText(
            text, Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchCaseSensitive) if text else -1
        return self.cmd_combo.itemData(index) if index >= 0 else None

    def _ready(self, *_):
        self.ok.setEnabled(bool(self._chosen()))

    def accept(self):
        typed = self._chosen()
        if typed and typed != self.cmd_combo.currentData():
            self.cmd_combo.select_data(typed)
        if self.dev_combo.currentData() and self.cmd_combo.currentData():
            self.result_cmd = (self.dev_combo.currentData(), self.cmd_combo.currentData(),
                               self.mod_combo.currentData())
            self.result_held = self.held.value() or None
            super().accept()


class StatePicker(QDialog):
    """Set one of a device's states - the input it is on, its power, anything it has.

    A television's input is often not a command but a state: sending the code for
    "HDMI 1" and telling the remote the television is now on HDMI 1 are different
    things, and only the second keeps the remote's tracking honest.
    """
    def __init__(self, devices, parent=None, participating=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Set a device state"))
        self.devices = devices
        self.result_state = None

        layout = QFormLayout(self)
        self.dev_combo = FilterCombo()
        self.dev_combo.setEditable(False)
        ordered, split = order_by_participation(devices, participating)
        self.dev_combo.set_items([(d.get("label", "?"), d["id"]) for d in ordered])
        if split:
            self.dev_combo.insertSeparator(split)
        self.state_combo = FilterCombo()
        self.state_combo.setEditable(False)
        self.value_combo = FilterCombo()
        self.value_combo.setEditable(True)
        layout.addRow(tr("Device:"), self.dev_combo)
        layout.addRow(tr("State:"), self.state_combo)
        whole_text(self.dev_combo)
        layout.addRow(tr("Set to:"), self.value_combo)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addRow(btns)

        self.dev_combo.currentIndexChanged.connect(self._dev_changed)
        self.state_combo.currentIndexChanged.connect(self._state_changed)
        if self.dev_combo.count():
            self._dev_changed()

    def _device(self):
        return next((d for d in self.devices
                     if d["id"] == self.dev_combo.currentData()), None)

    def _dev_changed(self):
        self.state_combo.clear()
        device = self._device() or {}
        for state in device.get("states", []):
            self.state_combo.addItem(state.get("id", "?"), state.get("id"))
        from ..project_devices import input_names
        if not device.get("states") and input_names(device):
            self.state_combo.addItem(tr("Input"), "Input")
        self._state_changed()

    def _state_changed(self):
        self.value_combo.clear()
        device = self._device() or {}
        wanted = self.state_combo.currentData()
        for state in device.get("states", []):
            if state.get("id") != wanted:
                continue
            names = [a["name"] for a in state.get("actions", []) if a.get("name")]
            for value in names or state.get("values", []):
                self.value_combo.addItem(value, value)
            return
        from ..project_devices import input_names
        for name in input_names(device):
            self.value_combo.addItem(name)

    def accept(self):
        value = self.value_combo.currentText().strip()
        if self.dev_combo.currentData() and self.state_combo.currentData() and value:
            self.result_state = (self.dev_combo.currentData(),
                                 self.state_combo.currentData(), value)
            super().accept()

class DelayPicker(QDialog):
    """How long to wait, and which device to hold up."""

    def __init__(self, devices, default_device=None, parent=None, participating=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Add a delay"))
        self.result_delay = None

        layout = QFormLayout(self)
        self.ms = QSpinBox()
        self.ms.setRange(50, 30000)
        self.ms.setSingleStep(100)
        self.ms.setValue(1000)
        self.ms.setSuffix(" ms")
        layout.addRow(tr("Wait:"), self.ms)

        self.device = FilterCombo()
        self.device.setEditable(False)
        ordered, split = order_by_participation(devices, participating)
        self.device.set_items([(d.get("label", "?"), d["id"]) for d in ordered])
        if split:
            self.device.insertSeparator(split)
        if default_device:
            self.device.select_data(default_device)
        layout.addRow(tr("Before the next command to:"), self.device)

        note = QLabel(tr("The remote holds up only this device; commands to others carry on "
                         "meanwhile."))
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        layout.addRow("", note)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def accept(self):
        if self.device.currentData():
            self.result_delay = (self.device.currentData(), self.ms.value())
        super().accept()


class InputPicker(QDialog):
    """One device, one input."""

    # Argument order matches CommandPicker, StatePicker and DelayPicker on purpose:
    # it arrived here with `participating` second, and the first caller written against
    # the house style passed a widget as the participation list.
    def __init__(self, devices, parent=None, participating=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Input switch"))
        self.devices = devices
        self.result_data = None
        layout = QFormLayout(self)

        self.device = FilterCombo()
        self.device.setEditable(False)
        ordered, split = order_by_participation(devices, participating)
        self.device.set_items([(d.get("label", "?"), d["id"]) for d in ordered])
        if split:
            self.device.insertSeparator(split)
        layout.addRow(tr("Device:"), self.device)
        whole_text(self.device)

        self.value = FilterCombo()
        layout.addRow(tr("Switch to:"), self.value)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

        self.device.currentIndexChanged.connect(self._device_changed)
        self._device_changed()

    def _device_changed(self):
        device = next((d for d in self.devices
                       if d["id"] == self.device.currentData()), None)
        if device is None:
            self.value.set_items([])
            return
        # The values the device's Input state can take. Its full command list is not
        # that, and offering it is how a receiver was set to "DSPSimulation".
        from ..project_devices import input_names
        names = input_names(device)
        if names:
            self.value.lineEdit().setPlaceholderText(tr("type to filter..."))
            self.value.set_items([(n, n) for n in names])
        else:
            self.value.lineEdit().setPlaceholderText(
                tr("no inputs yet - the command picked becomes one"))
            self.value.set_items([(c[0], c[0]) for c in device.get("commands", [])])

    def accept(self):
        device_id, value = self.device.currentData(), self.value.currentData()
        if not device_id or not value:
            QMessageBox.warning(self, tr("Nothing chosen"),
                                tr("Pick a device and the input to switch it to."))
            return
        self.result_data = (device_id, value)
        super().accept()


# The steps last copied in any macro editor: a paste in another macro of the project
# takes them from here. Device ids are numbered alike in every project, so the copy
# keeps the name of each device it names (`_COPIED_NAMES`): a paste after opening
# another project goes to the device of that name there, or is refused.
_COPIED: list[list] = []
_COPIED_NAMES: dict = {}


class MacroEditorWidget(QWidget):
    # Emitted once the sequence has actually changed - that is, after a row is
    # fully built. QTableWidget.insertRow fires rowsInserted *before* setItem, so
    # anything listening to the model sees a row whose data is still missing; doing
    # that took the interpreter down rather than raising.
    changed = pyqtSignal()

    def __init__(self, devices, existing_macro=None, parent=None, participating=None):
        super().__init__(parent)
        self.devices = devices
        self._participating = list(participating or [])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        
        # One Add button with a menu of what a step can be: five buttons side by side
        # with Up, Down and Remove were wider than the editor they sat in.
        btn_row = QHBoxLayout()
        self.add_btn = QPushButton(tr("Add step"))
        menu = QMenu(self.add_btn)
        for text, slot in ((tr("Switch an input"), self._add_input),
                           (tr("Send a command"), self._add_cmd),
                           (tr("Set a state"), self._add_state),
                           (tr("Dial a channel"), self._add_channel),
                           (tr("Wait"), self._add_delay)):
            menu.addAction(text, slot)
        self.add_btn.setMenu(menu)
        self.rem_btn = QPushButton(tr("Remove"))
        # Several buttons' macros began with the same six or eight steps, made again for
        # each: the steps picked are copied, and pasted after the step picked here or in
        # another macro of the project.
        self.copy_btn = QPushButton(tr("Copy"))
        self.copy_btn.setToolTip(tr("Copy the steps picked (Ctrl+C), to paste here or into another "
                                    "macro."))
        self.paste_btn = QPushButton(tr("Paste"))
        self.paste_btn.setToolTip(tr("Paste the steps copied (Ctrl+V), after the step picked or at "
                                     "the end."))
        for b in [self.add_btn, self.rem_btn, self.copy_btn, self.paste_btn]:
            btn_row.addWidget(b)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("Step"), tr("Device"), tr("Value")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setToolTip(tr("Double-click a step to change it."))
        self._replacing = None
        self.table.cellDoubleClicked.connect(self._edit)
        layout.addWidget(self.table)
        # Under the table: beside Copy and Paste it made the editor wider than its page.
        hint = QLabel(tr("Double-click a step to change it; drag its grip to move it."))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        layout.addWidget(hint)
        # In the order they run: dragged by the grip in the row header.
        self.dragger = RowDragger(self.table, self._moved)

        self.rem_btn.clicked.connect(self._rem)
        self.copy_btn.clicked.connect(self.copy_steps)
        self.paste_btn.clicked.connect(self.paste_steps)
        for keys, slot in (("Ctrl+C", self.copy_steps), ("Ctrl+V", self.paste_steps)):
            shortcut = QShortcut(QKeySequence(keys), self.table)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)

        if existing_macro:
            for m in existing_macro:
                if len(m) >= 3:
                    self._add_row(*m)

    LABELS = {"command": later("Command"), "state": later("Set state"),
              "delay": later("Delay"), "number": later("Channel"), "input": later("Set input")}
    SENT = {"Hold": later("hold"), "Release": later("release")}

    def _add_row(self, mtype, dev, val, extra=None, duration=None):
        """One step. A command may carry how long it is held, in ms, after its modifier -
        `["command", device, name, "Press", 2000]` - as an imported Harmony One's held
        codes do; it is shown and kept."""
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(translated(self.LABELS.get(mtype, mtype))))
        dev_label = next((d.get("label", "?") for d in self.devices if d["id"] == dev), dev)
        self.table.setItem(r, 1, QTableWidgetItem(dev_label))

        if mtype == "delay":
            v_str = f"{val} ms"
        elif mtype == "state":
            v_str = f"{val} = {extra}"                  # state name = value
        elif mtype == "command" and duration:
            # tr: a step of a macro: the command, and how long it is held
            v_str = tr("{command}  (held {duration} ms)", command=val, duration=duration)
        elif mtype == "command" and extra and extra != "Press":
            v_str = f"{val}  ({translated(self.SENT.get(extra, extra.lower()))})"
        else:
            v_str = str(val)
        self.table.setItem(r, 2, QTableWidgetItem(v_str))
        step = ((mtype, dev, val) if extra is None and duration is None
                else (mtype, dev, val, extra) if duration is None
                else (mtype, dev, val, extra, duration))
        self.table.item(r, 0).setData(Qt.ItemDataRole.UserRole, step)
        if self._replacing is not None:           # a step changed: it takes the old one's place
            move_table_row(self.table, r, self._replacing)
            self.table.removeRow(self._replacing + 1)
            self.table.selectRow(self._replacing)
        self.changed.emit()

    def _edit(self, row, _column=0):
        """Change a step: double-click opens the picker it was made with - filled in for a
        command or a wait - and what is chosen takes its place. A step could only be
        removed and added again, at the end of the list."""
        cell = self.table.item(row, 0)
        step = cell.data(Qt.ItemDataRole.UserRole) if cell is not None else None
        if not step:
            return
        self._replacing = row
        try:
            if step[0] == "command":
                dialog = CommandPicker(self.devices, self, self._participating,
                                       preset=(step[1], step[2],
                                               step[3] if len(step) > 3 else "Press",
                                               step[4] if len(step) > 4 else None))
                if dialog.exec() and dialog.result_cmd:
                    device, command, modifier = dialog.result_cmd
                    self._add_row("command", device, command, modifier,
                                  dialog.result_held)
            elif step[0] == "delay":
                dialog = DelayPicker(self.devices, step[1], self, self._participating)
                dialog.setWindowTitle(tr("Change the delay"))
                dialog.ms.setValue(int(step[2]))
                if dialog.exec() and dialog.result_delay:
                    self._add_row("delay", *dialog.result_delay)
            else:
                {"input": self._add_input, "state": self._add_state,
                 "number": self._add_channel}.get(step[0], lambda: None)()
        finally:
            self._replacing = None
        
    def load(self, steps):
        """Replace the steps shown - used when editing a button that already exists."""
        self.table.setRowCount(0)
        for step in steps or []:
            if len(step) >= 3:
                self._add_row(*step)
        self.changed.emit()

    def set_participating(self, ids):
        """Which devices this activity uses, so they are offered first."""
        self._participating = list(ids or [])

    def _add_input(self):
        """Switch a device to one of its inputs.

        An input switch is an ordinary startup step - the format writes it as a
        SetValue on the device's Input state, which is what `('input', dev, value)`
        means. It belongs in the same list as the other steps so the order between a
        switch and a delay stays visible.
        """
        dialog = InputPicker(self.devices, self, self._participating)
        if dialog.exec() and dialog.result_data:
            self._add_row("input", *dialog.result_data)

    def _add_cmd(self):
        dlg = CommandPicker(self.devices, self, self._participating,
                            device=self._previous_device())
        if dlg.exec() and dlg.result_cmd:
            dev, cmd, modifier = dlg.result_cmd
            self._add_row("command", dev, cmd, modifier, dlg.result_held)

    def _add_state(self):
        dlg = StatePicker(self.devices, self, self._participating)
        if dlg.exec() and dlg.result_state:
            dev, state, value = dlg.result_state
            self._add_row("state", dev, state, value)

    def _add_channel(self):
        if not self.devices:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Dial a channel"))
        form = QFormLayout(dlg)
        dev_combo = FilterCombo()
        dev_combo.setEditable(False)
        for d in self.devices:
            dev_combo.addItem(d.get("label", "?"), d["id"])
        number = QLineEdit()
        number.setValidator(QIntValidator(0, 99999, dlg))
        number.setPlaceholderText(tr("e.g. 101"))
        form.addRow(tr("Device:"), dev_combo)
        form.addRow(tr("Channel:"), number)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        form.addRow(btns)
        if dlg.exec() and number.text().strip():
            self._add_row("number", dev_combo.currentData(), number.text().strip())
            
    def _add_delay(self):
        """A pause, on a particular device.

        The remote holds back only the devices a wait names, and lets commands for
        other devices carry on. So in a sequence the builders make a pause wait for the
        device it names and for every device a later step sends to (activities._steps);
        in an activity's start and end it waits for the device it names alone, as
        Logitech's do. Attaching it to whichever device happened to be first in the
        list, as this did, gave a wait shown against the wrong name.

        The device therefore defaults to the one the previous step used, which is
        almost always what a pause is for, and stays editable.
        """
        if not self.devices:
            return
        dialog = DelayPicker(self.devices, self._previous_device(), self,
                             self._participating)
        if dialog.exec() and dialog.result_delay:
            device_id, ms = dialog.result_delay
            self._add_row("delay", device_id, ms)

    def _previous_device(self):
        """The device the last step acts on, if there is one."""
        for row in range(self.table.rowCount() - 1, -1, -1):
            step = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            if step and len(step) > 1:
                return step[1]
        return None
            
    def copy_steps(self):
        """The steps picked, in their order, kept for a paste here or in another macro."""
        rows = sorted({item.row() for item in self.table.selectedItems()})
        steps = [self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) for row in rows]
        steps = [list(step) for step in steps if step]
        if steps:
            _COPIED[:] = steps
            _COPIED_NAMES.clear()
            _COPIED_NAMES.update({str(d.get("id")): d.get("label") for d in self.devices})

    def _pasted(self) -> list[list] | None:
        """The steps copied, each on this project's device of the name it was copied
        with; None when a step names a device this project has no one of that name."""
        here = {str(d.get("id")): d.get("label") for d in self.devices}
        by_label = {}
        for did, label in here.items():
            by_label.setdefault(label, did)
        out = []
        for step in _COPIED:
            step = list(step)
            if len(step) > 1 and step[1] is not None:
                label = _COPIED_NAMES.get(str(step[1]))
                if here.get(str(step[1])) != label:
                    if label not in by_label:
                        return None
                    step[1] = by_label[label]
            out.append(step)
        return out

    def paste_steps(self):
        """The steps copied, after the last step picked, or at the end."""
        if not _COPIED:
            return
        steps = self._pasted()
        if steps is None:
            QMessageBox.information(
                self, tr("Paste steps"),
                tr("The steps copied name a device this project does not have, so they were not "
                   "pasted."))
            return
        rows = sorted({item.row() for item in self.table.selectedItems()})
        at = rows[-1] + 1 if rows else self.table.rowCount()
        for offset, step in enumerate(steps):
            self._add_row(*step)
            move_table_row(self.table, self.table.rowCount() - 1, at + offset)
        self.table.clearSelection()
        self.changed.emit()

    def _rem(self):
        """Remove every step picked, the last first so the rows above keep their place.
        One went, whatever the selection."""
        rows = {index.row() for index in self.table.selectionModel().selectedIndexes()}
        for row in sorted(rows, reverse=True):
            self.table.removeRow(row)
        self.changed.emit()
            
    def _moved(self, from_row, to_row):
        move_table_row(self.table, from_row, to_row)
        self.changed.emit()

    def get_macro(self):
        out = []
        for r in range(self.table.rowCount()):
            cell = self.table.item(r, 0)
            step = cell.data(Qt.ItemDataRole.UserRole) if cell is not None else None
            if step:                       # a half-built row is not a step
                out.append(step)
        return out


# one sequence, two ways of looking at it
#
# Most activities do one plain thing when they start: switch a device or two to the
# right input and let each device's own timings settle it. A step list is more than
# that needs. But the moment a sequence has a wait, or sends a command, a table of
# inputs cannot say what it does - and the failure mode to avoid is the one that has
# already cost this project six separate bugs: a view that quietly drops what it cannot
# show.
#
# So Simple is offered only when it can represent the sequence completely. Otherwise it
# is disabled and says why. It is never a lossy view of a richer thing.

SIMPLE_KIND = "input"

# tr: put into "Advanced only - this sequence also has a command and a wait."
_KIND_NAMES = {"command": later("a command"), "delay": later("a wait"),
               "state": later("a state change"), "number": later("a channel")}


def can_be_simple(steps) -> bool:
    """Whether a plain table of input switches says everything this sequence does."""
    return all(step and step[0] == SIMPLE_KIND for step in steps or [])


def why_not_simple(steps) -> str:
    """What is in the way, in the words the interface should use."""
    kinds = [step[0] for step in steps or [] if step and step[0] != SIMPLE_KIND]
    if not kinds:
        return ""
    names = sorted({_KIND_NAMES.get(k, k) for k in kinds})
    return tr("Advanced only - this sequence also has {steps}.",
              steps=listed([translated(name) for name in names]))


class SimpleStartupList(QWidget):
    """Just the inputs: which device switches to what, one row each."""

    def __init__(self, devices, steps=None, parent=None, participating=None):
        super().__init__(parent)
        self.devices = devices
        self._participating = list(participating or [])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        row = QHBoxLayout()
        self.add_btn = QPushButton(tr("Add input switch..."))
        self.rem_btn = QPushButton(tr("Remove"))
        row.addWidget(self.add_btn)
        row.addWidget(self.rem_btn)
        row.addStretch()
        layout.addLayout(row)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([tr("Device"), tr("Switch to")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)
        # The switches happen in this order; drag a row by its grip to change it.
        self.dragger = RowDragger(self.table, lambda a, b: move_table_row(self.table, a, b))

        self.add_btn.clicked.connect(self._add)
        self.rem_btn.clicked.connect(self._remove)
        self.load(steps)

    def set_participating(self, ids):
        self._participating = list(ids or [])

    def _add_row(self, device_id, value):
        r = self.table.rowCount()
        self.table.insertRow(r)
        label = next((d.get("label", "?") for d in self.devices
                      if d["id"] == device_id), device_id)
        self.table.setItem(r, 0, QTableWidgetItem(label))
        self.table.setItem(r, 1, QTableWidgetItem(str(value)))
        self.table.item(r, 0).setData(Qt.ItemDataRole.UserRole, (device_id, value))

    def _add(self):
        dialog = InputPicker(self.devices, self, self._participating)
        if dialog.exec() and dialog.result_data:
            self._add_row(*dialog.result_data)

    def _remove(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)

    def load(self, steps):
        self.table.setRowCount(0)
        for step in steps or []:
            if step and step[0] == SIMPLE_KIND:
                self._add_row(step[1], step[2])

    def get_macro(self):
        return [(SIMPLE_KIND, *self.table.item(r, 0).data(Qt.ItemDataRole.UserRole))
                for r in range(self.table.rowCount())]


class StartupEditor(QWidget):
    """A sequence, shown simply when that is honest and in full when it is not.

    Stands in for MacroEditorWidget and keeps its interface (`load`, `get_macro`,
    `set_participating`), so the pages using it do not care which view is on screen.
    Only one view is ever live: the other is filled from it when the toggle is thrown,
    which is what keeps this from becoming two half-editors over one list again.
    """

    def __init__(self, devices, steps=None, parent=None, participating=None):
        super().__init__(parent)
        steps = list(steps or [])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        row = QHBoxLayout()
        self.simple_btn = QRadioButton(tr("Simple"))
        self.advanced_btn = QRadioButton(tr("Advanced"))
        self.reason = QLabel("")
        self.reason.setStyleSheet("color: gray;")
        row.addWidget(self.simple_btn)
        row.addWidget(self.advanced_btn)
        row.addWidget(self.reason, 1)
        layout.addLayout(row)

        self.simple = SimpleStartupList(devices, steps, participating=participating)
        self.advanced = MacroEditorWidget(devices, steps, participating=participating)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.simple)
        self.stack.addWidget(self.advanced)
        layout.addWidget(self.stack)

        # Which view opens is decided by the activity, not by a remembered preference:
        # a straightforward one never has to see a step list, and a complicated one is
        # never shown a view that cannot describe it.
        self._show(simple=can_be_simple(steps))
        self.simple_btn.toggled.connect(self._toggled)
        self.advanced.changed.connect(self._refresh_availability)

    # the toggle
    def _show(self, simple: bool):
        button = self.simple_btn if simple else self.advanced_btn
        for b in (self.simple_btn, self.advanced_btn):
            b.blockSignals(True)
        button.setChecked(True)
        for b in (self.simple_btn, self.advanced_btn):
            b.blockSignals(False)
        self.stack.setCurrentWidget(self.simple if simple else self.advanced)
        self._refresh_availability()

    def _toggled(self, simple_now: bool):
        """Carry the sequence across, so the view that appears shows what was there."""
        if simple_now:
            steps = self.advanced.get_macro()
            # Refused in code, not merely greyed out. Disabling a radio button stops a
            # user clicking it and nothing else - setChecked still works - so relying on
            # that alone left the one path where somebody's three-second projector delay
            # could be silently dropped.
            if not can_be_simple(steps):
                self._show(simple=False)
                return
            self.simple.load(steps)
            self.stack.setCurrentWidget(self.simple)
        else:
            self.advanced.load(self.simple.get_macro())
            self.stack.setCurrentWidget(self.advanced)

    def _refresh_availability(self, *_):
        """Simple is selectable only while it can say everything the sequence does."""
        steps = self.get_macro()
        allowed = can_be_simple(steps)
        self.simple_btn.setEnabled(allowed or self.stack.currentWidget() is self.simple)
        self.reason.setText("" if allowed else why_not_simple(steps))

    # the interface the pages use
    def load(self, steps):
        steps = list(steps or [])
        self.simple.load(steps)
        self.advanced.load(steps)
        self._show(simple=can_be_simple(steps))

    def get_macro(self):
        return self.stack.currentWidget().get_macro()

    def set_participating(self, ids):
        self.simple.set_participating(ids)
        self.advanced.set_participating(ids)
