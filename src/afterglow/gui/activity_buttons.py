"""The two kinds of button an activity puts on the touchscreen.

They are different things on the remote and were being edited as one, which is why an
"image button" dialog also asked for an icon:

**Favourites** are a grid of channel logos. Each carries an `<Image>` - a picture file
copied into the configuration - and dials a channel, sends a command, or runs a macro.
Their `<Number>` is followed by a confirm key on many receivers.

**Screen buttons** are labelled keys. Each may carry an `<Icon>`: the *name* of one of
the 87 glyphs already in the remote's firmware, not a file. There is nothing to import
and nothing to scale.

So: favourites take an image and no icon, screen buttons take an icon and no image, and
both show what was picked instead of a filename.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from ..qt.QtCore import Qt, pyqtSignal
from ..qt.QtGui import QPixmap
from ..qt.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox,
                             QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
                             QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy,
                             QSlider, QStackedWidget, QTableWidget, QTableWidgetItem,
                             QVBoxLayout, QWidget, QWizardPage)

from .. import activity_layouts, backends, paths
from .drag_rows import RowDragger, moved_list
from .icon_picker import choose as choose_icon
from .icons import pixmap as glyph_pixmap
from .macro import MacroEditorWidget
from .screen_preview import ScreenPreview
from .ui_helpers import FilterCombo, keep_sheet_live, order_by_participation

PREVIEW = 48          # the remote draws these small; showing them huge flatters them


class _Preview(QLabel):
    """A fixed square that shows the chosen picture, or says nothing is chosen."""

    def __init__(self, side: int = PREVIEW):
        super().__init__()
        self._side = side
        self.setFixedSize(side, side)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("border: 1px solid palette(mid); color: gray;")
        keep_sheet_live(self)            # palette(mid) follows dark and light
        self.clear_preview()

    def clear_preview(self):
        self.setPixmap(QPixmap())
        self.setText("none")

    def show_file(self, path):
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self.clear_preview()
            return False
        self.setPixmap(pixmap.scaled(self._side, self._side,
                                     Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation))
        self.setText("")
        return True

    def show_logo(self, image, zoom: int = 2) -> bool:
        """A fitted logo (a Pillow picture) at `zoom` times the size the remote draws it,
        pixel for pixel, and the breathing room round its artwork hatched, so it reads
        as background: the logo's own colour on the remote, or the button where clear."""
        import io

        from ..qt.QtCore import QRectF
        from ..qt.QtGui import QBrush, QColor, QPainter, QPainterPath

        encoded = io.BytesIO()
        image.save(encoded, "PNG")
        logo = QPixmap()
        if not logo.loadFromData(encoded.getvalue()):
            self.clear_preview()
            return False
        logo = logo.scaled(logo.width() * zoom, logo.height() * zoom,
                           Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.FastTransformation)
        canvas = QPixmap(logo.size())
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.drawPixmap(0, 0, logo)
        artwork = image.info.get("artwork") or (0, 0, image.width, image.height)
        if tuple(artwork) != (0, 0, image.width, image.height):
            margin = QPainterPath()
            margin.addRect(QRectF(0, 0, logo.width(), logo.height()))
            inner = QPainterPath()
            left, top, right, bottom = (value * zoom for value in artwork)
            inner.addRect(QRectF(left, top, right - left, bottom - top))
            margin = margin.subtracted(inner)
            # light and dark lines side by side, so the hatching shows on any colour
            for colour, shift in ((QColor(255, 255, 255, 190), 0), (QColor(0, 0, 0, 140), 2)):
                painter.setBrushOrigin(shift, 0)
                painter.fillPath(margin, QBrush(colour, Qt.BrushStyle.BDiagPattern))
        painter.end()
        self.setPixmap(canvas)
        self.setText("")
        return True

    def show_glyph(self, name):
        if not name:
            self.clear_preview()
            return
        pixmap = glyph_pixmap(name, self._side)
        if pixmap.isNull():
            self.setText(name)
            return
        self.setPixmap(pixmap)
        self.setText("")


class _Missing:
    """A device or command a button names that is no longer there: shown as such and
    refused, rather than the first entry of the list taking its place unseen."""

    def __init__(self, name):
        self.name = name


class _ActionEditor(QWidget):
    """Pick what a button does: a command, or a macro. Shared by both dialogs.

    Only the page shown takes room: a stack sized to its largest page kept the macro's
    table as an empty area under a command, where a remote without pictures has nothing
    else to fill it. `fitted` says the size changed, for the dialog to fit it."""

    fitted = pyqtSignal()

    def __init__(self, devices, with_channel: bool, parent=None, participating=None,
                 existing=None):
        super().__init__(parent)
        self.devices = devices
        self._existing = existing or {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.kind = FilterCombo()
        kinds = [("Send a command", "command"), ("Run a macro", "macro")]
        if with_channel:
            kinds.insert(0, ("Tune to a channel", "channel"))
        self.kind.set_items(kinds)
        self.kind.setEditable(False)
        layout.addWidget(self.kind)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        self.channel = QLineEdit()
        self.channel.setPlaceholderText("channel number, e.g. 101")
        if with_channel:
            self.stack.addWidget(self.channel)

        command = QWidget()
        form = QFormLayout(command)
        form.setContentsMargins(0, 0, 0, 0)
        self.device = FilterCombo()
        self.device.setEditable(False)
        ordered, split = order_by_participation(devices, participating)
        self.device.set_items([(d.get("label", "?"), d["id"]) for d in ordered])
        if split:
            self.device.insertSeparator(split)
        self.command = FilterCombo()
        form.addRow("Device:", self.device)
        form.addRow("Command:", self.command)
        self.stack.addWidget(command)

        self.macro = MacroEditorWidget(devices, participating=participating)
        self.stack.addWidget(self.macro)

        self.kind.currentIndexChanged.connect(
            lambda: self.stack.setCurrentIndex(self.kind.currentIndex()))
        self.stack.currentChanged.connect(self._fit)
        self.device.currentIndexChanged.connect(self._device_changed)
        self._device_changed()
        self._load(self._existing)
        self._fit()

    def _fit(self, *_args) -> None:
        """The stack as tall as the page shown, not as its tallest page."""
        shown = self.stack.currentWidget()
        for i in range(self.stack.count()):
            page = self.stack.widget(i)
            ignored = QSizePolicy.Policy.Ignored
            page.setSizePolicy(*((QSizePolicy.Policy.Preferred,) * 2 if page is shown
                                 else (ignored, ignored)))
        self.stack.adjustSize()
        self.updateGeometry()
        self.fitted.emit()

    def _load(self, existing):
        """Fill in an action that already exists, so it can be edited rather than
        deleted and typed again."""
        kind = existing.get("kind")
        if not kind:
            return
        self.kind.select_data(kind)
        self.stack.setCurrentIndex(self.kind.currentIndex())
        payload = existing.get("payload")
        if kind == "channel":
            self.channel.setText(str(payload or ""))
        elif kind == "command" and isinstance(payload, (list, tuple)):
            # A device or command deleted or renamed since is kept in view, as missing,
            # rather than left to the list's first entry: OK would then quietly send that.
            if not self.device.select_data(payload[0]):
                self.device.insertItem(0, f"(missing) {payload[0]}", _Missing(payload[0]))
                self.device.setCurrentIndex(0)
            self._device_changed()
            if not self.command.select_data(payload[1]):
                self.command.insertItem(0, f"(missing) {payload[1]}", _Missing(payload[1]))
                self.command.setCurrentIndex(0)
        elif kind == "macro":
            self.macro.load(payload or [])

    def _device_changed(self):
        device = next((d for d in self.devices
                       if d["id"] == self.device.currentData()), None)
        self.command.set_items([(c[0], c[0]) for c in (device or {}).get("commands", [])])

    def problem(self) -> str | None:
        """What is missing for this to send anything, said for a message box."""
        kind, payload = self.value()
        if kind == "channel" and not re.fullmatch(r"\d+([.-]\d+)?", payload):
            return "Give the channel's number, in digits - 101, for example."
        if kind == "command" and isinstance(payload[0], _Missing):
            return (f"The device this sent, {payload[0].name}, is not in the project any "
                    "more. Choose a device and one of its commands.")
        if kind == "command" and isinstance(payload[1], _Missing):
            return (f"The command this sent, {payload[1].name}, is not on the device any "
                    "more. Choose one of its commands.")
        if kind == "command" and (payload[0] is None or not payload[1]):
            return ("Choose a device and one of its commands. A device with no "
                    "commands has nothing to send: learn or add one first.")
        if kind == "macro" and not payload:
            return "Give the sequence at least one step."
        return None

    def value(self):
        kind = self.kind.currentData()
        if kind == "channel":
            return kind, self.channel.text().strip()
        if kind == "command":
            return kind, (self.device.currentData(), self.command.currentData())
        return kind, self.macro.get_macro()


class FavouriteDialog(QDialog):
    """A favourite: a logo, a label, and what it tunes to."""

    def __init__(self, devices, parent=None, existing=None, participating=None,
                 logos=True, logo_size=None):
        super().__init__(parent)
        self.setWindowTitle("Favourite")
        self.logos = logos
        self.logo_size = logo_size
        self.setMinimumWidth(520)
        self.result_data = None
        self.image_path = None
        self._source = None            # the picture the logo is fitted from
        self._picked = False           # a picture chosen in this dialog, not the kept one
        self._fitted = None
        self._room_default = 0

        layout = QFormLayout(self)
        self.label_edit = QLineEdit((existing or {}).get("label", ""))
        self.label_edit.setPlaceholderText("e.g. BBC One")
        layout.addRow("Label:", self.label_edit)

        self.action = _ActionEditor(devices, with_channel=True,
                                    participating=participating,
                                    existing=existing)
        layout.addRow("Does:", self.action)

        row = QHBoxLayout()
        self.preview = _Preview()
        # the logo at the size the remote draws it, so the room round it shows as it will
        cell = logo_cell(logo_size)
        self.preview.setFixedSize(max(PREVIEW, cell[0] * LOGO_ZOOM + 4),
                                  max(PREVIEW, cell[1] * LOGO_ZOOM + 4))
        browse = QPushButton("Choose image...")
        browse.clicked.connect(self._browse)
        self.image_name = QLabel("none")
        self.image_name.setStyleSheet("color: gray;")
        row.addWidget(self.preview)
        row.addWidget(browse)
        row.addWidget(self.image_name, 1)
        self.room = QSlider(Qt.Orientation.Horizontal)
        self.room.setRange(0, MAX_ROOM)
        self.room.setPageStep(5)
        self.room.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.room.setTickInterval(10)
        self.room_value = QLabel()
        self.room_value.setMinimumWidth(40)
        self.room.valueChanged.connect(lambda value: self.room_value.setText(f"{value} %"))
        self.room_value.setText("0 %")
        room_row = QHBoxLayout()
        room_row.addWidget(self.room, 1)
        room_row.addWidget(self.room_value)
        self.room_hint = QLabel("Hatched: the background round the logo - the logo's own "
                                "colour on the remote, or the button where it is clear.")
        self.room_hint.setWordWrap(True)
        self.room_hint.setStyleSheet("color: gray;")
        self.room.setToolTip(
            "Space left round the logo inside its button. 0 fills the button, as "
            f"Logitech's own logos do: a picture already {cell[0]}x{cell[1]} starts at 0, "
            f"any other at {DEFAULT_ROOM} %.")
        self.room.setEnabled(False)
        self.room.valueChanged.connect(self._refit)
        if logos:
            layout.addRow("Logo:", row)
            layout.addRow("Breathing room:", room_row)
            layout.addRow("", self.room_hint)
        else:
            for widget in (self.preview, browse, self.image_name, self.room,
                           self.room_value, self.room_hint):
                widget.hide()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
        _fit_height(self)
        self.action.fitted.connect(lambda: _fit_height(self))

        keep = (existing or {}).get("image")
        if keep:
            self.image_name.setText(str(keep))
            found = _find_image(keep)
            if found:
                self.preview.show_file(found)
                if logos:
                    self._take(found, picked=False)
            self._kept_image = keep

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a logo", str(paths.logos_dir()), "Images (*.png *.jpg *.jpeg *.gif)")
        if not path:
            return
        self._take(path, picked=True)

    def _take(self, path, picked: bool) -> bool:
        """Fit `path` to the touchscreen's cell: what goes in the configuration is the
        fitted copy, not the original, and the preview shows what the remote will. The
        breathing room starts at the picture's own default."""
        try:
            room = default_room(path, self.logo_size)
            fitted = fitted_logo(path, self.logo_size, room)
        except Exception as exc:
            from .. import problems
            logging.getLogger(__name__).warning("picture %s: %s", path, exc, exc_info=True)
            if picked:
                why = (f"\n\n{exc}" if isinstance(exc, problems.Problem) else
                       "\n\nChoose a PNG, JPEG or GIF picture.")
                QMessageBox.warning(self, "Not an image",
                                    f"'{Path(path).name}' could not be read as a picture, "
                                    f"so it was not used.{why}")
            return False
        self._source, self._picked = path, picked
        self._room_default = room
        self.room.blockSignals(True)
        self.room.setValue(room)
        self.room.blockSignals(False)
        self.room_value.setText(f"{room} %")
        self.room.setEnabled(True)
        self._show(fitted)
        if picked:
            self.image_name.setText(f"{Path(path).stem.replace(' ', '').lower()}.png")
        return True

    def _refit(self, room: int) -> None:
        if self._source is None:
            return
        try:
            self._show(fitted_logo(self._source, self.logo_size, room))
        except Exception:
            return

    def _show(self, fitted) -> None:
        self._fitted = fitted
        self.preview.show_logo(fitted, LOGO_ZOOM)

    def _changed_logo(self) -> bool:
        """Whether a fitted logo has to be written: a new picture, or a new room."""
        return self._fitted is not None and (
            self._picked or self.room.value() != self._room_default)

    def accept(self):
        label = self.label_edit.text().strip()
        if not label:
            QMessageBox.warning(self, "A label is needed",
                                "Give the favourite a name to show "
                                + ("under its logo." if self.logos else "on the remote."))
            return
        problem = self.action.problem()
        if problem:
            QMessageBox.warning(self, "Nothing to send", problem)
            return
        kind, payload = self.action.value()
        if self._changed_logo():
            self.image_path = str(save_logo(self._fitted, self._source))
        image = (Path(self.image_path).name if self.image_path
                 else getattr(self, "_kept_image", ""))
        self.result_data = (label, kind, payload, image)
        super().accept()


class ScreenButtonDialog(QDialog):
    """A touchscreen button: a label, a glyph from the remote, and what it does.

    `shows` is what the remote draws on this button from the configuration: a place
    whose picture is the button itself - the 1100's Play, its 7 - shows neither, and
    is asked only what it does."""

    def __init__(self, devices, parent=None, participating=None, existing=None,
                 shows=("label", "icon"), icons=None):
        super().__init__(parent)
        self.setWindowTitle("Command")
        self.icons = icons              # the icons this place can draw, if not all
        self.setMinimumWidth(520)
        self.result_data = None
        self.shows = tuple(shows)
        existing = existing or {}
        self.icon_name = existing.get("icon") if "icon" in self.shows else None

        layout = QFormLayout(self)
        self.label_edit = QLineEdit(existing.get("label", ""))
        self.label_edit.setPlaceholderText("e.g. Guide")
        if "label" in self.shows:
            layout.addRow("Label:", self.label_edit)
        else:
            self.label_edit.hide()

        action_state = {}
        if existing.get("macro"):
            action_state = {"kind": "macro", "payload": existing["macro"]}
        elif existing.get("command"):
            action_state = {"kind": "command",
                            "payload": (existing.get("device"), existing["command"])}
        self.action = _ActionEditor(devices, with_channel=False,
                                    participating=participating,
                                    existing=action_state)
        layout.addRow("Does:", self.action)

        row = QHBoxLayout()
        self.preview = _Preview()
        choose = QPushButton("Choose icon...")
        choose.clicked.connect(self._choose_icon)
        self.icon_label = QLabel("none")
        self.icon_label.setStyleSheet("color: gray;")
        row.addWidget(self.preview)
        row.addWidget(choose)
        row.addWidget(self.icon_label, 1)
        if self.icon_name:
            self.icon_label.setText(self.icon_name)
            self.preview.show_glyph(self.icon_name)
        note = QLabel("Icons come from the remote's own set.")
        note.setStyleSheet("color: gray;")
        if "icon" in self.shows:
            layout.addRow("Icon:", row)
            layout.addRow("", note)
        else:
            for widget in (self.preview, choose, self.icon_label, note):
                widget.hide()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
        _fit_height(self)
        self.action.fitted.connect(lambda: _fit_height(self))

    def _choose_icon(self):
        ok, name = choose_icon(self.icon_name, self, only=self.icons)
        if not ok:
            return
        self.icon_name = name or None
        self.icon_label.setText(self.icon_name or "none")
        self.preview.show_glyph(self.icon_name)

    def accept(self):
        label = self.label_edit.text().strip() if "label" in self.shows else ""
        if not label and "label" in self.shows:
            QMessageBox.warning(self, "A label is needed",
                                "Give the button a name to show on screen.")
            return
        problem = self.action.problem()
        if problem:
            QMessageBox.warning(self, "Nothing to send", problem)
            return
        kind, payload = self.action.value()
        entry = {"label": label}
        if self.icon_name:
            entry["icon"] = self.icon_name
        if kind == "macro":
            entry["macro"] = payload
        else:
            entry["device"], entry["command"] = payload
        self.result_data = entry
        super().accept()


def _fit_height(dialog: QDialog) -> None:
    """The dialog as tall as what it shows now: no room kept for a picture the remote
    cannot show, nor for the macro table while a command is picked."""
    dialog.layout().activate()
    dialog.resize(max(dialog.width(), dialog.minimumWidth()), dialog.sizeHint().height())


class _ButtonTable(QTableWidget):
    """Shared table plumbing: a preview column and one row per button. Without
    `pictures` (a remote whose buttons carry none) the column is hidden and a row is as
    tall as its text, not as a picture."""

    def __init__(self, headers, pictures: bool = True):
        super().__init__(0, len(headers))
        self.setHorizontalHeaderLabels(headers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setColumnHidden(0, not pictures)
        if pictures:
            self.verticalHeader().setDefaultSectionSize(PREVIEW + 8)
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for column in range(1, len(headers)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)


class FavouritesPage(QWizardPage):
    """Favourites: logos that tune to something, with their pages drawn as the remote
    shows them - six a page, in the grid of the activity's own buttons on every remote
    that has favourites (the 900's app-main.swf, the One's generator, the 1100's
    favorite-group-1.swf), filled in order with no gaps."""

    def __init__(self, devices, existing, parent=None, remote=None):
        super().__init__(parent)
        self.devices = devices
        # a remote whose favourites are labels only (the 650's and 700's) is offered no
        # logo to pick: Logitech never gave them one
        self.logos = remote is None or remote.favourite_logos
        self.logo_size = remote.favourite_logo_size if remote is not None else None
        self.setTitle("Favourites")
        self.setSubTitle(
            "Channel logos for the touchscreen. Each one tunes to a channel, sends a "
            "command, or runs a macro." if self.logos else
            "Favourite channels, by name. Each one tunes to a channel, sends a command, "
            "or runs a macro.")
        layout = QVBoxLayout(self)

        self.table = _ButtonTable(["Logo", "Label", "Does"], pictures=self.logos)
        body = QHBoxLayout()
        body.addWidget(self.table, 1)
        grid = remote.screen_grid("activity") if remote is not None else None
        self.preview = ScreenPreview(*(grid or (2, 3)),
                                     title=(existing or {}).get("label") or "")
        # labels behind a button of the activity's screen are no page of logos to draw
        self.preview.setVisible(grid is not None and self.logos)
        self.preview.picked.connect(self.table.selectRow)
        self.table.currentCellChanged.connect(lambda row, *_rest: self.preview.select(row))
        body.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(body, 1)
        self.dragger = RowDragger(self.table, self._moved)

        row = QHBoxLayout()
        add = QPushButton("Add favourite...")
        add.clicked.connect(self._add)
        edit = QPushButton("Edit...")
        edit.clicked.connect(self._edit)
        remove = QPushButton("Remove")
        remove.clicked.connect(self._remove)
        for button in (add, edit, remove):
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)
        self.table.itemDoubleClicked.connect(lambda *_: self._edit())

        # Many receivers need the channel number confirmed with OK. Without this the
        # favourite types the digits and sits there.
        confirm_row = QHBoxLayout()
        confirm_row.addWidget(QLabel("Press after the digits:"))
        self.confirm = FilterCombo()
        self.confirm.setToolTip(
            "The key that confirms a channel number on the control device - often "
            "Select or OK. Leave blank if it tunes as soon as the digits are entered.")
        confirm_row.addWidget(self.confirm, 1)
        layout.addLayout(confirm_row)
        self._control = existing.get("control")
        self._load_confirm_choices(existing.get("channel_confirm"), self._control)

        for entry in existing.get("image_buttons", []):
            self._add_row(*entry)
        for station, number, image in existing.get("channels", []):
            self._add_row(station, "channel", number, image)
        for signal in (self.table.model().rowsInserted, self.table.model().rowsRemoved):
            signal.connect(lambda *_: self._show())
        self._show()

    def _show(self):
        """Draw the pages as the list has them: each logo, or its label without one."""
        self.preview.set_buttons([
            (label, None, _find_image(image) if image and self.logos else None)
            for label, _kind, _payload, image in self.get_buttons()])

    def _load_confirm_choices(self, current, control=None):
        """The confirm key's choices: the commands of the activity's control device,
        which is where every build sends it once its digits are dialled - before one is
        chosen, every device's. A key already chosen that the control device lacks stays
        listed, marked, rather than quietly changing to another."""
        devices = [d for d in self.devices if d.get("id") == control] or (
            [] if control else self.devices)
        names = {c[0] for d in devices for c in d.get("commands", [])}
        likely = [n for n in ("Select", "OK", "Enter", "NumberEnter") if n in names]
        rest = sorted(names - set(likely))
        missing = [(f"{current} (not on the control device)", current)] if (
            current and control and current not in names) else []
        self.confirm.set_items([("(none)", None)] + [(n, n) for n in likely + rest]
                               + missing)
        if current:
            self.confirm.select_data(current)

    def set_main_device(self, device_id):
        """The activity's control device, as its Devices page now says: the confirm key
        is offered from its commands."""
        if device_id == getattr(self, "_control", None):
            return
        self._control = device_id
        self._load_confirm_choices(self.confirm.currentData(), device_id)

    def _add_row(self, label, kind, payload, image):
        row = self.table.rowCount()
        self.table.insertRow(row)
        preview = _Preview(PREVIEW - 8)
        if image:
            found = _find_image(image)
            if found:
                preview.show_file(found)
            else:
                preview.setText(Path(str(image)).stem[:6])
        self.table.setCellWidget(row, 0, preview)
        self.table.setItem(row, 1, QTableWidgetItem(str(label)))
        self.table.setItem(row, 2, QTableWidgetItem(_describe(kind, payload)))
        self.table.item(row, 1).setData(Qt.ItemDataRole.UserRole,
                                        (label, kind, payload, image))
        if hasattr(self, "preview"):
            self._show()

    def set_participating(self, ids):
        self._participating = list(ids or [])

    def _add(self):
        dialog = FavouriteDialog(self.devices, self,
                                 participating=getattr(self, "_participating", None),
                                 logos=self.logos, logo_size=self.logo_size)
        if dialog.exec() and dialog.result_data:
            self._add_row(*dialog.result_data)
            if dialog.image_path:
                self._remember_asset(dialog.image_path)

    def _remember_asset(self, path):
        self.setProperty("assets", (self.property("assets") or []) + [path])

    def _edit(self):
        """Change a favourite that is already in the list.

        Without this the only way to correct a typo or swap a logo was to delete the
        row and build it again from nothing.
        """
        row = self.table.currentRow()
        if row < 0:
            return
        label, kind, payload, image = self.table.item(row, 1).data(
            Qt.ItemDataRole.UserRole)
        dialog = FavouriteDialog(
            self.devices, self,
            existing={"label": label, "kind": kind, "payload": payload, "image": image},
            participating=getattr(self, "_participating", None), logos=self.logos,
            logo_size=self.logo_size)
        if dialog.exec() and dialog.result_data:
            # In its place: it used to go to the end of the list.
            entries = self.get_buttons()
            entries[row] = tuple(dialog.result_data)
            self._set_rows(entries, row)
            if dialog.image_path:
                self._remember_asset(dialog.image_path)

    def _set_rows(self, entries, select=None):
        self.table.setRowCount(0)
        for entry in entries:
            self._add_row(*entry)
        if select is not None:
            self.table.selectRow(select)

    def _moved(self, from_row, to_row):
        """Favourites appear on the remote in this order."""
        self._set_rows(moved_list(self.get_buttons(), from_row, to_row), to_row)

    def _remove(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)

    def get_buttons(self):
        return [self.table.item(r, 1).data(Qt.ItemDataRole.UserRole)
                for r in range(self.table.rowCount())
                if self.table.item(r, 1) is not None]

    def get_confirm(self):
        return self.confirm.currentData()

    def get_assets(self):
        return list(self.property("assets") or [])


class ScreenButtonsPage(QWizardPage):
    """The labelled buttons the activity puts on the touchscreen, in order - a gap is a
    place the remote leaves empty - with the page drawn as the remote shows it.

    Only the 1100's Buttons screen (activity_screens) still uses this list; every other
    remote's activity page, and the layouts dialog, draw the pages themselves
    (activity_sheet.ActivityScreenPage)."""

    def __init__(self, devices, existing, parent=None, remote=None, layout=None):
        super().__init__(parent)
        self.devices = devices
        # (Layouts, "sound" or "picture"): the page that layout of the activity shows,
        # in its own window (activity_layouts_dialog), not the activity's own
        self.layouts, self.kind = layout if layout else (None, None)
        kind = activity_layouts.TITLES.get(self.kind)
        label = (existing or {}).get("label") or ""
        self._title = (f"{label} ({kind})" if label else kind) if kind else label
        self.setTitle(f"{kind} screen buttons" if kind else "Screen buttons")
        # the remote's own icons, where its screen draws them beside a label
        self.icons = remote is None or remote.screen_icons
        self.setSubTitle(
            f"The buttons on the screen while {kind} is pressed in this activity. "
            f"Logitech's left them empty, or put the {kind} device's own "
            f"{kind.lower()} settings there." if kind else
            "The buttons on this activity's page of the remote's screen. Each sends "
            "one command or runs a macro"
            + (", and can carry one of the remote's own icons." if self.icons else "."))
        layout = QVBoxLayout(self)

        self.table = _ButtonTable(["Icon", "Label", "Does"], pictures=self.icons)
        body = QHBoxLayout()
        body.addWidget(self.table, 1)
        grid = remote.screen_grid("activity") if remote is not None else None
        self.preview = ScreenPreview(*(grid or (2, 3)), title=self._title)
        self.preview.setVisible(grid is not None)
        # the button a remote puts first while the activity has favourites (the 650's
        # "Favorite Channels"): drawn, but no row of the list
        self._lead = None
        self.preview.picked.connect(
            lambda index: self.table.selectRow(index - self._offset())
            if index >= self._offset() else None)
        self.table.currentCellChanged.connect(
            lambda row, *_rest: self.preview.select(row + self._offset() if row >= 0 else -1))
        body.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(body, 1)
        self.dragger = RowDragger(self.table, self._moved)

        row = QHBoxLayout()
        add = QPushButton("Add command...")
        add.clicked.connect(self._add)
        gap = QPushButton("Add gap")
        gap.setToolTip("An empty place between buttons, where the remote shows nothing.")
        gap.clicked.connect(self._add_gap)
        # Only where the remote can leave a place empty; the One closes a gap up.
        gap.setVisible(remote is None or backends.screen_gaps(remote))
        edit = QPushButton("Edit...")
        edit.clicked.connect(self._edit)
        remove = QPushButton("Remove")
        remove.clicked.connect(self._remove)
        for button in (add, gap, edit, remove):
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)
        self.table.itemDoubleClicked.connect(lambda *_: self._edit())

        self._storing = False
        if self.layouts is not None:
            self._take_layout()
            self.layouts.changed.connect(self._layout_changed)
        else:
            for entry in existing.get("soft_buttons", []):
                self._add_row(entry)
        self._show()

    # - A Sound or Picture layout's buttons --------------------------------------------
    def _take_layout(self):
        layout = self.layouts.layout(self.kind)
        self.table.setRowCount(0)
        for entry in (layout["soft_buttons"] if layout else []):
            self._add_row(entry)
        # a layout no device has: nothing to change until one is chosen
        self.setEnabled(layout is not None)

    def _layout_changed(self):
        """Another device, or Default: that device's buttons."""
        if not self._storing:
            self._take_layout()
            self._show()

    def _shows(self) -> tuple:
        return ("label", "icon") if self.icons else ("label",)

    def _offset(self) -> int:
        return 1 if self._lead else 0

    def follow_favourites(self, model, label: str) -> None:
        """Draw ``label`` first while ``model`` - the favourites page's list - has rows.
        Connected to this page's own method, so Qt drops the connections with the page:
        a plain function outlived it and ran while an editor was being destroyed."""
        self._favourites_model, self._favourites_label = model, label
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
            signal.connect(self._favourites_changed)
        self._favourites_changed()

    def _favourites_changed(self, *_args) -> None:
        self.show_favourites_button(
            self._favourites_label if self._favourites_model.rowCount() else None)

    def show_favourites_button(self, label: str | None):
        """Draw ``label`` first on the page, as the remote puts its favourites' button,
        or nothing there."""
        self._lead = label
        self._show()

    def _show(self):
        """Draw the page as the list has it now. A layout's goes to the shared Layouts."""
        self.preview.set_buttons(([(self._lead, None)] if self._lead else []) + [
            None if entry is None else (entry.get("label") or "", entry.get("icon"))
            for entry in self._entries()])
        if self.layouts is not None and not self._storing \
                and self.layouts.layout(self.kind) is not None:
            self._storing = True
            try:
                self.layouts.set_part(self.kind, "soft_buttons", self.get_buttons())
            finally:
                self._storing = False

    def _add_gap(self):
        row = self.table.currentRow()
        at = row + 1 if row >= 0 and self.table.selectedItems() else self.table.rowCount()
        entries = self._entries()
        entries.insert(at, None)
        self._set_rows(entries, at)

    def _add_row(self, entry):
        if entry is None:                           # a place left empty
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setCellWidget(row, 0, QLabel(""))
            item = QTableWidgetItem("(gap)")
            item.setForeground(Qt.GlobalColor.gray)
            item.setData(Qt.ItemDataRole.UserRole, None)
            self.table.setItem(row, 1, item)
            self.table.setItem(row, 2, QTableWidgetItem(""))
            return
        if isinstance(entry, (list, tuple)):        # (label, device, command[, icon])
            entry = {"label": entry[0], "device": entry[1], "command": entry[2],
                     **({"icon": entry[3]} if len(entry) > 3 else {})}
        row = self.table.rowCount()
        self.table.insertRow(row)
        preview = _Preview(PREVIEW - 8)
        preview.show_glyph(entry.get("icon"))
        self.table.setCellWidget(row, 0, preview)
        self.table.setItem(row, 1, QTableWidgetItem(entry.get("label", "?")))
        macro = entry.get("macro")
        if macro and len(macro) == 1 and macro[0][0] == "command" and len(macro[0]) >= 3:
            held = macro[0][4] if len(macro[0]) > 4 else None
            does = (f"{self._device_name(macro[0][1])} - {macro[0][2]}"
                    + (f"  (held {held} ms)" if held else ""))
        elif macro:
            does = f"{len(macro)} steps"
        else:
            does = f"{self._device_name(entry.get('device'))} - {entry.get('command')}"
        self.table.setItem(row, 2, QTableWidgetItem(does))
        self.table.item(row, 1).setData(Qt.ItemDataRole.UserRole, entry)

    def _device_name(self, device_id):
        return next((d.get("label", "?") for d in self.devices
                     if d["id"] == device_id), device_id or "?")

    def set_participating(self, ids):
        self._participating = list(ids or [])

    def _add(self):
        dialog = ScreenButtonDialog(
            self.devices, self, participating=getattr(self, "_participating", None),
            shows=self._shows())
        if dialog.exec() and dialog.result_data:
            self._add_row(dialog.result_data)
            self._show()

    def _edit(self):
        """Change a command that is already in the list."""
        row = self.table.currentRow()
        if row < 0:
            return
        entry = self.table.item(row, 1).data(Qt.ItemDataRole.UserRole)
        if entry is None:                           # a gap has nothing to change
            return
        dialog = ScreenButtonDialog(
            self.devices, self, participating=getattr(self, "_participating", None),
            existing=entry, shows=self._shows())
        if dialog.exec() and dialog.result_data:
            # In its place: it used to go to the end of the list.
            entries = self._entries()
            entries[row] = dialog.result_data
            self._set_rows(entries, row)

    def _set_rows(self, entries, select=None):
        self.table.setRowCount(0)
        for entry in entries:
            self._add_row(entry)
        self._show()
        if select is not None:
            self.table.selectRow(select)

    def _moved(self, from_row, to_row):
        """The buttons appear on the remote's screen in this order."""
        self._set_rows(moved_list(self._entries(), from_row, to_row), to_row)

    def _remove(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)
            self._show()

    def _entries(self):
        """Every row as it stands, gaps and all."""
        return [self.table.item(r, 1).data(Qt.ItemDataRole.UserRole)
                for r in range(self.table.rowCount())]

    def apply(self, spec: dict) -> None:
        """Write the buttons into `spec`."""
        spec["soft_buttons"] = self.get_buttons()

    def get_buttons(self):
        """The buttons in order, None for a gap; gaps after the last button go."""
        out = self._entries()
        while out and out[-1] is None:
            out.pop()
        return out


def _describe(kind, payload):
    if kind == "channel":
        return f"tunes to {payload}"
    if kind == "command":
        return f"sends {payload[1]}" if isinstance(payload, (list, tuple)) else "sends"
    if len(payload) == 1 and payload[0][0] == "command" and len(payload[0]) >= 3:
        return f"sends {payload[0][2]}"
    return f"{len(payload)} steps"


# {picture name: file} of the project whose activities are being edited: an imported
# configuration's logos live in Logos/Imported/<file>/, found by the project's assets,
# not by their bare names. Set by the Activities tab before it opens an editor.
_PROJECT_PICTURES: dict[str, str] = {}


def know_project_pictures(assets) -> None:
    """Tell the logo finder which pictures the open project carries, and where."""
    _PROJECT_PICTURES.clear()
    for asset in assets or []:
        if isinstance(asset, dict) and asset.get("name") and asset.get("source"):
            _PROJECT_PICTURES[str(asset["name"])] = str(asset["source"])


def _find_image(name):
    """Where a logo might live, so the table can show it rather than its filename."""
    from .. import paths
    from .constants import HERE
    carried = _PROJECT_PICTURES.get(str(name))
    if carried and Path(carried).is_file():
        return Path(carried)
    # The application's own folder, not the package's: the two below it were left over
    # from when this code lived at the top level, and never held any logos.
    for folder in (prepared_dir(), paths.root() / "channel_logos", HERE):
        candidate = Path(folder) / str(name)
        if candidate.is_file():
            return candidate
    return None


# The cell a favourite's logo is fitted into on a remote whose own logo size is not known
# (Remote.favourite_logo_size). Nothing scales a logo on the remote.
LOGO_W, LOGO_H = 90, 54
# Breathing room: the share of the button, in per cent of its width and of its height,
# left round a logo's artwork. A logo made the remote's own size - Logitech's, or one
# made for it - fills its button, as Logitech's do, so it starts at none; any other
# picture starts with a little, and the owner sets it in the favourite's dialog, the
# preview showing what the remote will.
DEFAULT_ROOM = 10
MAX_ROOM = 50
# The favourite's dialog shows a logo twice the size the remote draws it, pixel for pixel,
# so a few pixels of room can be seen.
LOGO_ZOOM = 2


def previous_prepared_dir() -> Path | None:
    """Where versions before 0.2 kept normalised logos: Qt's application data."""
    from ..qt.QtCore import QStandardPaths
    base = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppDataLocation)
    return Path(base) / "logos" if base else None


def prepared_dir() -> Path:
    """Where normalised logos are kept: `Documents/Afterglow/Logos`, beside the projects
    that use them, outside any one project so it stays portable."""
    from .. import paths
    folder = paths.logos_dir()
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def logo_cell(size=None) -> tuple[int, int]:
    """The size a favourite's logo is made: the remote's own, or the fitted cell."""
    return (int(size[0]), int(size[1])) if size else (LOGO_W, LOGO_H)


def default_room(src_path, size=None) -> int:
    """The breathing room a picture starts with: none for one already the logo's size,
    which is how Logitech's are made, DEFAULT_ROOM for any other."""
    from PIL import Image

    with Image.open(src_path) as image:
        return 0 if image.size == logo_cell(size) else DEFAULT_ROOM


def _fill_cell(image, size, room=0):
    """`image` filling a cell of `size`, less `room` per cent of it round the artwork.
    A transparent margin is not artwork and is cut away first; round an opaque picture
    the cell is painted in its own edge colour, so no button shows round it."""
    from collections import Counter

    from PIL import Image

    width, height = size
    if image.size == (width, height) and not room:
        image.info["artwork"] = (0, 0, width, height)
        return image
    opaque = image.split()[3].getextrema()[0] == 255
    if not opaque:
        bbox = image.split()[3].getbbox()
        if bbox:
            image = image.crop(bbox)
    share = 1 - max(0, min(room, MAX_ROOM)) / 100
    scale = min(width * share / image.width, height * share / image.height)
    image = image.resize((max(1, round(image.width * scale)),
                          max(1, round(image.height * scale))), Image.LANCZOS)
    background = (0, 0, 0, 0)
    if opaque:
        # the picture's own background, so the margin a different shape leaves is it
        ring = ([image.getpixel((x, y)) for x in range(image.width)
                 for y in (0, image.height - 1)]
                + [image.getpixel((x, y)) for y in range(image.height)
                   for x in (0, image.width - 1)])
        background = Counter(ring).most_common(1)[0][0]
    canvas = Image.new("RGBA", (width, height), background)
    left, top = (width - image.width) // 2, (height - image.height) // 2
    canvas.paste(image, (left, top), image)
    canvas.info["artwork"] = (left, top, left + image.width, top + image.height)
    return canvas


def fitted_logo(src_path, size=None, room=None):
    """The logo `src_path` makes for a remote whose logos are `size` (or the fitted
    cell), with `room` per cent of breathing room - by default default_room's."""
    from PIL import Image

    image = Image.open(src_path).convert("RGBA")
    cell = logo_cell(size)
    if room is None:
        room = 0 if image.size == cell else DEFAULT_ROOM
    return _fill_cell(image, cell, room)


def prepare_logo(src_path, size=None, room=None) -> Path:
    """Fit a picture to the favourites grid and return the file to put in the config.

    The picture a user picks is whatever they had - a screenshot, a photo, a 2000-pixel
    wordmark off a website. The remote does not resize anything: it draws the file as it
    is, so an oversized one is simply wrong on screen and wastes the config's space.

    `size` is the remote's own logo size (Remote.favourite_logo_size). Logitech's logos
    fill the button edge to edge - every one of the 900's is 89x55 and opaque - so one
    already that size is kept as it is, and another is scaled to fill the cell less its
    breathing room (`room`, DEFAULT_ROOM unless chosen), an opaque one's margin painted
    in its own edge colour.

    This is done when the image is chosen rather than at build time because the build
    layer is deliberately pure standard library, and fitting the artwork needs Pillow.
    """
    return save_logo(fitted_logo(src_path, size, room), src_path)


def save_logo(canvas, src_path) -> Path:
    """Write a fitted logo into the logos folder, named after the picture it came from."""
    # Always PNG, whatever came in: every logo in every real configuration is one, and
    # the name has to be settled here so the <Image> reference and the file agree.
    # Named after the picture; another picture already under that name - two called
    # logo.png, or "BBC One.jpg" and bbcone.png - gets a mark of its own contents added,
    # rather than replacing the logo of every project that used the first.
    import hashlib
    import io
    encoded = io.BytesIO()
    canvas.save(encoded, "PNG")
    data = encoded.getvalue()
    # a logo fitted again from one of these keeps its name, not a second mark on it
    stem = re.sub(r"-[0-9a-f]{6}$", "", Path(src_path).stem.replace(" ", "").lower())
    out = prepared_dir() / f"{stem}.png"
    if out.is_file() and out.read_bytes() != data:
        out = out.with_name(f"{stem}-{hashlib.sha256(data).hexdigest()[:6]}.png")
    out.write_bytes(data)
    return out
