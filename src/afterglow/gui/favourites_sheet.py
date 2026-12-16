"""The 1100's favourites as a sheet: every page of logos at once, as the remote lays them
out (`ScreenSheet`), and under it the picked one's own fields in one row - its logo, its
label, the number it tunes to, its place, Move and Remove.

The 1100 shows an activity's favourites on one of its four screens (activity_screens),
whose picture shows their first page; Edit the favourites... opens this. It took the
place of a one-row list under a squeezed picture of one page. The other remotes'
favourites keep their own page (activity_buttons.FavouritesPage) until theirs is
decided; this has the same outward calls, so the activity editors read either alike.

A favourite is (label, kind, payload, picture): kind "channel" tunes to the number in
payload, "command" sends (device, command), "macro" runs its steps. The remote fills
the pages in order with no gaps, so a drop never leaves one.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..qt.QtCore import Qt, pyqtSignal
from ..qt.QtGui import QPixmap
from ..qt.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from .activity_buttons import FavouriteDialog, FavouritesPage, _describe, _find_image
from .drag_rows import moved_list
from .ui_helpers import FilterCombo
from .screen_sheet import Elided, Quiet, ScreenSheet, modifier
from .symbols import icon as symbol

NUMBER = re.compile(r"\d+([.-]\d+)?")
LOGO_SHOWN = (64, 36)                 # the picked one's logo in its fields row


def favourite_does(kind, payload) -> str:
    """Under a favourite's label: the number it tunes to, or what it sends."""
    if kind == "channel":
        return str(payload)
    return _describe(kind, payload)


class FavouritesSheet(QWidget):
    """The favourites of `existing` (its image_buttons, and channels in the older form)
    on the remote's pages, with the confirm key after the digits."""

    changed = pyqtSignal()

    def __init__(self, devices, existing, parent=None, remote=None):
        super().__init__(parent)
        self.devices = devices
        self.logos = remote is None or remote.favourite_logos
        self.logo_size = remote.favourite_logo_size if remote is not None else None
        self._participating = None
        self._assets: list = []
        self._pictures: dict = {}
        existing = existing or {}
        self.entries = [tuple(entry) for entry in existing.get("image_buttons") or []]
        self.entries += [(station, "channel", number, image)
                         for station, number, image in existing.get("channels") or []]
        grid = (remote.screen_grid("activity") if remote is not None else None) or (3, 2)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.add_btn = QPushButton(symbol("add"), "Add favourite...")
        self.add_btn.setToolTip("A logo that tunes to a channel, sends a command or runs "
                                "a macro - after the picked one.")
        self.add_btn.clicked.connect(self._add)

        self.sheet = ScreenSheet(grid, self.describe)
        self.sheet.gaps = False           # the remote fills its pages with no gaps
        self.sheet.noun = "favourites"
        self.sheet.setAccessibleName("Favourites pages")
        self.sheet.current_changed.connect(self._picked)
        self.sheet.moved.connect(self._moved)
        self.sheet.exchanged.connect(self._exchanged)
        self.sheet.remove_requested.connect(lambda _index: self._remove())
        self.sheet.edit_requested.connect(lambda _index: self._edit())
        self.sheet.hint.connect(self._hint)
        layout.addWidget(self.sheet, 1)

        self.under = QStackedWidget()
        self.fields = self._fields()
        self.under.addWidget(self.fields)
        self.hint = Quiet()
        self.hint.setWordWrap(True)
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.hint.setMinimumSize(1, 1)
        self.under.addWidget(self.hint)
        # the hint takes the fields' own room while a tile is held, never more: a
        # wrapped line asked for its height and the page grew a scroll bar mid-drag
        self.under.setFixedHeight(self.fields.sizeHint().height())
        layout.addWidget(self.under)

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
        self.sheet.set_entries(self.entries, 0 if self.entries else -1)
        self._picked(self.sheet.current)

    def _fields(self) -> QFrame:
        box = QFrame()
        box.setFrameShape(QFrame.Shape.StyledPanel)
        row = QHBoxLayout(box)
        row.setContentsMargins(8, 6, 8, 6)
        self.logo = QLabel()
        self.logo.setFixedSize(*LOGO_SHOWN)
        self.logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.logo.setVisible(self.logos)
        row.addWidget(self.logo)
        self.change_btn = QToolButton()
        self.change_btn.setIcon(symbol("edit"))
        self.change_btn.setToolTip("Change its logo and what it does (Enter)"
                                   if self.logos else "Change what it does (Enter)")
        self.change_btn.setAccessibleName("Change")
        self.change_btn.clicked.connect(self._edit)
        row.addWidget(self.change_btn)
        row.addWidget(QLabel("Label:"))
        self.label = QLineEdit()
        self.label.textEdited.connect(self._label_edited)
        self.label.returnPressed.connect(self.sheet.setFocus)
        row.addWidget(self.label, 3)
        self.tunes_label = QLabel("Tunes to:")
        row.addWidget(self.tunes_label)
        self.tunes = QLineEdit()
        self.tunes.setMaximumWidth(self.tunes.fontMetrics().horizontalAdvance("0000000") + 16)
        self.tunes.setToolTip("The channel's number, in digits - 101, for example.")
        self.tunes.textEdited.connect(self._number_edited)
        self.tunes.editingFinished.connect(self._number_done)
        self.tunes.returnPressed.connect(self.sheet.setFocus)
        row.addWidget(self.tunes)
        self.does = Elided(quiet=True)
        row.addWidget(self.does, 2)
        self.place = Quiet()
        row.addWidget(self.place)
        self.earlier_btn = QToolButton()
        self.earlier_btn.setIcon(symbol("arrow_back"))
        self.earlier_btn.setToolTip(f"Move it a place earlier ({modifier('ctrl')}+Left)")
        self.earlier_btn.setAccessibleName("Move earlier")
        self.earlier_btn.clicked.connect(lambda: self._step(-1))
        row.addWidget(self.earlier_btn)
        self.later_btn = QToolButton()
        self.later_btn.setIcon(symbol("arrow_forward"))
        self.later_btn.setToolTip(f"Move it a place later ({modifier('ctrl')}+Right)")
        self.later_btn.setAccessibleName("Move later")
        self.later_btn.clicked.connect(lambda: self._step(1))
        row.addWidget(self.later_btn)
        self.remove_btn = QToolButton()
        self.remove_btn.setIcon(symbol("delete"))
        self.remove_btn.setToolTip("Remove it (Delete)")
        self.remove_btn.setAccessibleName("Remove")
        self.remove_btn.clicked.connect(self._remove)
        row.addWidget(self.remove_btn)
        return box

    # - What is shown -------------------------------------------------------------
    def picture(self, image) -> QPixmap | None:
        """A favourite's logo, or None where it has none or it is not found."""
        if not image or not self.logos:
            return None
        if image not in self._pictures:
            found = _find_image(image)
            picture = QPixmap(str(found)) if found else QPixmap()
            self._pictures[image] = picture if not picture.isNull() else None
        return self._pictures[image]

    def describe(self, entry) -> tuple:
        label, kind, payload, image = entry
        return str(label), favourite_does(kind, payload), self.picture(image)

    def pages(self) -> int:
        return self.sheet.pages()

    def _picked(self, index: int):
        entry = self.entries[index] if 0 <= index < len(self.entries) else None
        self.fields.setEnabled(entry is not None)
        for field in (self.label, self.tunes):
            field.blockSignals(True)
        if entry is None:
            self.label.clear()
            self.tunes.clear()
            self.does.setText("")
            self.place.setText("")
            self.logo.clear()
            self.tunes_label.show()
            self.tunes.show()
            self.does.hide()
        else:
            label, kind, payload, image = entry
            self.label.setText(str(label))
            channel = kind == "channel"
            self.tunes_label.setVisible(channel)
            self.tunes.setVisible(channel)
            self.does.setVisible(not channel)
            self.tunes.setText(str(payload) if channel else "")
            does = favourite_does(kind, payload)
            # the first letter only: the command's own name stays as it is
            self.does.setText("" if channel else does[:1].upper() + does[1:])
            page, place = self.sheet.place_of(index)
            self.place.setText(f"page {page}, place {place}")
            picture = self.picture(image)
            if picture is not None:
                self.logo.setPixmap(picture.scaled(
                    *LOGO_SHOWN, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation))
            else:
                self.logo.setText(Path(str(image)).stem[:8] if image else "")
            self.earlier_btn.setEnabled(index > 0)
            self.later_btn.setEnabled(index < len(self.entries) - 1)
        for field in (self.label, self.tunes):
            field.blockSignals(False)

    def _hint(self, text: str):
        self.hint.setText(text)
        self.under.setCurrentWidget(self.hint if text else self.fields)

    # - Changes ----------------------------------------------------------------------
    def _set(self, entries: list, current: int | None = None):
        self.entries = [tuple(entry) for entry in entries]
        self.sheet.set_entries(self.entries, current)
        self._picked(self.sheet.current)
        self.changed.emit()

    def _label_edited(self, text: str):
        index = self.sheet.current
        if 0 <= index < len(self.entries):
            _label, kind, payload, image = self.entries[index]
            self.entries[index] = (text, kind, payload, image)
            self.sheet.set_entries(self.entries, index)
            self.changed.emit()

    def _number_edited(self, text: str):
        """A number in digits goes in as it is typed; anything else waits for one."""
        index = self.sheet.current
        text = text.strip()
        if 0 <= index < len(self.entries) and NUMBER.fullmatch(text):
            label, kind, _payload, image = self.entries[index]
            self.entries[index] = (label, kind, text, image)
            self.sheet.set_entries(self.entries, index)
            self.changed.emit()

    def _number_done(self):
        """Left with no number in digits: it shows the number it still tunes to."""
        index = self.sheet.current
        if 0 <= index < len(self.entries) and not NUMBER.fullmatch(self.tunes.text().strip()):
            self.tunes.setText(str(self.entries[index][2]))

    def _step(self, step: int):
        index = self.sheet.current
        target = index + step
        if 0 <= index < len(self.entries) and 0 <= target < len(self.entries):
            self._moved(index, target)

    def _moved(self, one: int, other: int):
        """Favourites appear on the remote in this order."""
        self._set(moved_list(self.entries, one, other), other)

    def _exchanged(self, one: int, other: int):
        entries = list(self.entries)
        if 0 <= other < len(entries):
            entries[one], entries[other] = entries[other], entries[one]
            self._set(entries, other)

    def _remove(self):
        index = self.sheet.current
        if 0 <= index < len(self.entries):
            entries = list(self.entries)
            del entries[index]
            self._set(entries, min(index, len(entries) - 1))

    def _dialog(self, existing=None) -> FavouriteDialog:
        return FavouriteDialog(self.devices, self, existing=existing,
                               participating=self._participating, logos=self.logos,
                               logo_size=self.logo_size)

    def _add(self):
        dialog = self._dialog()
        if dialog.exec() and dialog.result_data:
            at = self.sheet.current + 1 if self.sheet.current >= 0 else len(self.entries)
            entries = list(self.entries)
            entries.insert(at, tuple(dialog.result_data))
            self._remember(dialog)
            self._set(entries, at)
        self.sheet.setFocus()

    def _edit(self):
        """Change the picked favourite, in its place."""
        index = self.sheet.current
        if not 0 <= index < len(self.entries):
            return
        label, kind, payload, image = self.entries[index]
        dialog = self._dialog({"label": label, "kind": kind, "payload": payload,
                               "image": image})
        if dialog.exec() and dialog.result_data:
            entries = list(self.entries)
            entries[index] = tuple(dialog.result_data)
            self._remember(dialog)
            self._set(entries, index)
        self.sheet.setFocus()

    def _remember(self, dialog):
        if dialog.image_path:
            self._assets.append(dialog.image_path)
            self._pictures.pop(Path(str(dialog.image_path)).name, None)

    # - The confirm key -------------------------------------------------------------
    # the same choices as the other remotes' favourites page offers
    _load_confirm_choices = FavouritesPage._load_confirm_choices

    # - The calls the activity editors make ----------------------------------------
    def set_main_device(self, device_id):
        if device_id == self._control:
            return
        self._control = device_id
        self._load_confirm_choices(self.confirm.currentData(), device_id)

    def set_participating(self, ids):
        self._participating = list(ids or [])

    def get_buttons(self) -> list:
        return [tuple(entry) for entry in self.entries]

    def get_confirm(self):
        return self.confirm.currentData()

    def get_assets(self) -> list:
        return list(self._assets)
