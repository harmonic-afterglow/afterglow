"""A device's own page on the remote's screen: which of its commands get a button there,
in what order, and under what text.

Logitech's configurations put a chosen few of a device's commands on its page - 131 of the
144 devices in the donors - in an order of their own, often under other names, now and
then with a gap or one command twice. The page used to be made from the command list, so
an imported device came back with every command on it in alphabetical order. The page is
now the device's own `screen_buttons` (`project_devices.screen_buttons`), read from the
configuration and arranged here.

A device that has never been arranged keeps the page its labels make - every command with
text in "On screen as" - and nothing is written for it until something here changes.

The pages are drawn as the remote lays them out, every page at once (`ScreenSheet`):
the Commands list beside them, the picked button's own fields under them. The list sat
beside a table and a small preview of one page before: four columns side by side, the
list cut at its bottom edge, a table whose two columns said the same thing, and a
preview that did not move the table when it turned.
"""
from __future__ import annotations

import re
from typing import Callable

from ..i18n import later, tr, translated, trn
from ..qt.QtCore import QEvent, QRect, QSize, Qt, QTimer
from ..qt.QtGui import QFontMetrics, QPainter, QPalette, QPixmap
from ..qt.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFrame,
                             QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QMenu, QPushButton, QSizePolicy,
                             QStackedWidget, QStyle, QStyleOptionViewItem,
                             QStyledItemDelegate, QToolButton, QTreeView, QVBoxLayout,
                             QWidget, QWizardPage)

from .. import backends, project_devices
from .screen_sheet import (TEXT_CONTRAST, Elided, OwnDrag, Quiet, ScreenSheet, colours,
                           modifier, pick, press_kinds, roomy)
from .symbols import icon as symbol

PAGE_ROLE = Qt.ItemDataRole.UserRole + 1      # "page 2": where a command has its button
LIST_WIDTH = 196
NOTE_WIDTH = 370                 # the least the pages' column gives the note above them


def natural(text: str) -> list:
    """`text` as people sort it: Command 2 before Command 10."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part.casefold())
            for part in re.split(r"(\d+)", str(text)) if part]


def same_name(text: str, command: str) -> bool:
    """Whether a button's text only repeats its command's name."""
    return re.sub(r"\s+", "", text or "").casefold() == re.sub(r"\s+", "", command).casefold()


def describe(entry) -> tuple:
    """A button's tile: its text, the command it sends where that differs, its icon."""
    command, text = str(entry[0]), str(entry[1] or "")
    icon = entry[2] if len(entry) > 2 and entry[2] else None
    return text, ("" if same_name(text, command) else command), icon


class _PageMark(QStyledItemDelegate):
    """A command's row: its name, and the page its button is on, small, at the right.
    The style draws the row, selection included - the Windows 11 style's pale rounded
    one, the Mac's accent - and the text takes the theme's text role that reads on
    what the style drew there: its white HighlightedText on the Windows 11 pale grey had
    made a greyed, selected command unreadable."""

    def paint(self, painter: QPainter, option, index):
        mark = index.data(PAGE_ROLE)
        row = QStyleOptionViewItem(option)
        self.initStyleOption(row, index)
        text, row.text = row.text, ""
        widget = option.widget
        style = widget.style() if widget is not None else QApplication.style()
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        palette = option.palette
        enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
        quiet = colours(palette, enabled)
        ink = None
        if selected:
            ink = self._ink(style, row, widget, palette)
        ground = QStyleOptionViewItem(row)
        if isinstance(widget, QTreeView) and index.parent().isValid():
            # a command under its device: its row, selection included, runs from the
            # left edge over the indent, as the platform's own trees draw a selected
            # row (the indent stayed grey beside a blue row); a command row has no
            # expander there to cover
            ground.rect = QRect(0, row.rect.top(), row.rect.right() + 1, row.rect.height())
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, ground, painter, widget)
        metrics = QFontMetrics(row.font)           # the item's own font: a bold device
        room = metrics.horizontalAdvance(mark) + 10 if mark else 0
        # inside the text's own margin, where the style draws an item's text
        margin = style.pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, None, widget) + 1
        area = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, row,
                                    widget).adjusted(margin, 0, -margin, 0)
        painter.save()
        painter.setFont(row.font)
        # a command already on the screen (it has a page mark) is in the quiet text role
        # of colours(), both chosen from the theme's own roles
        painter.setPen(ink if selected else
                       quiet["caption"] if mark else quiet["text"])
        painter.drawText(area.adjusted(0, 0, -room, 0),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         metrics.elidedText(text, Qt.TextElideMode.ElideRight,
                                            max(0, area.width() - room)))
        if mark:
            painter.drawText(QRect(area.right() - room, area.top(), room - 2, area.height()),
                             int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                             mark)
        painter.restore()

    @staticmethod
    def _ink(style, row, widget, palette):
        """The text role for a selected row: HighlightedText, else Text or WindowText,
        the first that reads 4.5:1 on the selection as this style draws it (sampled
        from a picture of the row, since a style may paint its own colour)."""
        size = row.rect.size()
        picture = QPixmap(max(1, size.width()), max(1, size.height()))
        picture.fill(palette.color(QPalette.ColorRole.Base))
        painter = QPainter(picture)
        sample = QStyleOptionViewItem(row)
        sample.rect = QRect(0, 0, size.width(), size.height())
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, sample, painter, widget)
        painter.end()
        ground = picture.toImage().pixelColor(size.width() * 3 // 4, size.height() // 2)
        role = QPalette.ColorRole
        group = (QPalette.ColorGroup.Active if row.state & QStyle.StateFlag.State_Enabled
                 else QPalette.ColorGroup.Disabled)
        return pick(palette, group, (role.HighlightedText, role.Text, role.WindowText),
                    [ground], TEXT_CONTRAST)


class WholeRows(QWidget):
    """Holds a list at a height of whole rows, so its last row is never cut in half at
    the bottom edge (it was, on every remote); what is left over stays blank."""

    def __init__(self, view: QAbstractItemView, parent=None):
        super().__init__(parent)
        self.view = view
        view.setParent(self)
        # the owner's count note changes after a resize, never inside one: showing or
        # hiding it re-entered the page's layout from the resize event
        self._tell = QTimer(self)
        self._tell.setSingleShot(True)
        self._tell.setInterval(0)
        self._tell.timeout.connect(lambda: self.resized() if self.resized is not None
                                   else None)
        if hasattr(view, "setUniformItemSizes"):
            view.setUniformItemSizes(True)
        else:
            view.setUniformRowHeights(True)
        view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerItem)

    def row_height(self) -> int:
        height = self.view.sizeHintForRow(0) if self.view.model().rowCount() else -1
        return height if height > 0 else self.view.fontMetrics().height() + 4

    def sizeHint(self):
        return QSize(LIST_WIDTH, 12 * self.row_height())

    def minimumSizeHint(self):
        return QSize(60, 3 * self.row_height() + 2 * self.view.frameWidth())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        frame = 2 * self.view.frameWidth()
        self.rows = self.whole_rows()
        self.view.setGeometry(0, 0, self.width(), self.rows * self.row_height() + frame)
        if self.resized is not None:
            self._tell.start()

    def whole_rows(self) -> int:
        """Whole rows that fit in this holder, from its own height and the row height
        now - the list's sizes lag behind while a layout settles."""
        if self.height() <= 0:
            return 0
        frame = 2 * self.view.frameWidth()
        return max(3, (self.height() - frame) // self.row_height())

    rows = 0
    resized = None                   # called after each resize: the owner's count note


def wrap_if_needed(label: QLabel, width: int) -> None:
    """A second line where a language needs it; a label that may wrap is laid out
    otherwise even when it does not, so where one line is enough it stays one."""
    label.setWordWrap(label.fontMetrics().horizontalAdvance(label.text()) > width)


def count_note(label: QLabel, holder: WholeRows, shown: int,
               tip: str = later("{room} of {shown} commands in view")):
    """Under a list too long for its room, how much of it is in view: macOS hides its
    scroll bars until one scrolls, and a user saw no sign that there was more."""
    # whole rows in view now, measured each time: kept from the last resize it once read
    # 12 and then 13 of the same rows
    room = holder.whole_rows()
    label.setVisible(bool(room) and shown > room)
    label.setText(tr("{room} of {shown} - scroll for more", room=room, shown=shown))
    wrap_if_needed(label, LIST_WIDTH)
    label.setToolTip(translated(tip, room=room, shown=shown))


class _Commands(OwnDrag, QListWidget):
    """The device's commands, dragged onto the sheet by its own tracking."""


class DeviceScreenPage(QWizardPage):
    """Arrange the buttons on a device's page. `rows` gives the device's command rows as
    the Commands page has them now - `[name, label, ...]` - so a command added or renamed
    there is offered here, and a button whose command has gone is dropped."""

    def __init__(self, existing: dict, rows: Callable[[], list], parent=None,
                 remote=None):
        super().__init__(parent)
        self._rows = rows
        self._title = (existing or {}).get("label") or ""
        # what the remote's build leaves off a page not arranged yet: its own rule
        self._keys_off = remote.device_page_rule if remote is not None else False
        self._take(existing or {})
        self._renamed: dict = {}      # {name a command came with: the name followed to}
        self._dropped: set = set()    # the commands removed whose buttons are gone
        self._entries: list = []
        self._unfolded = False
        self._filling = False
        self.setTitle(tr("Screen"))
        self.setSubTitle(
            tr("The buttons on this device's own page of the remote's screen. A command left off "
               "still works on its key and in activities."))
        grid = remote.screen_grid("device") if remote is not None else None
        gaps = remote is None or backends.screen_gaps(remote)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.top = QHBoxLayout()               # over the page: a layout page's own row
        outer.addLayout(self.top)
        layout = QHBoxLayout()
        outer.addLayout(layout, 1)

        # the commands, to add from
        self.side = QWidget()
        self.side.setFixedWidth(LIST_WIDTH)
        side = QVBoxLayout(self.side)
        side.setContentsMargins(0, 0, 0, 0)
        side.addWidget(QLabel(f"<b>{tr('Commands')}</b>"))
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Find a command"))
        self.find.addAction(symbol("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self._filter)
        self.find.installEventFilter(self)
        side.addWidget(self.find)
        self.commands = _Commands()
        self.commands.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.commands.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # a press on a command already picked keeps the others picked until the mouse is
        # let go, so several can be dragged at once; the drag itself is ours (_list_drag)
        self.commands.setDragEnabled(True)
        self.commands.setItemDelegate(_PageMark(self.commands))
        self.commands.setToolTip(tr("Drag a command to the place on the screen it should go - or "
                                    "double-click it, or pick it and press Add to the screen. A "
                                    "command already on the screen shows the page it is on."))
        self.commands.itemDoubleClicked.connect(lambda _item: self._add())
        self.commands.installEventFilter(self)
        self.commands.viewport().installEventFilter(self)
        self._list_press = None
        self.rows = WholeRows(self.commands)
        side.addWidget(self.rows, 1)
        self.count = Quiet()
        self.count.hide()
        side.addWidget(self.count)
        self.rows.resized = self._count
        self.add_btn = QPushButton(symbol("add"), tr("Add to the screen"))
        side.addWidget(self.add_btn)
        self.gap_btn = QPushButton(tr("Add empty place"))
        self.gap_btn.setToolTip(tr("A place where the remote shows nothing, after the picked "
                                   "button."))
        self.gap_btn.setVisible(gaps)
        side.addWidget(self.gap_btn)
        layout.addWidget(self.side)

        # the pages, and the picked button's own fields
        right = QVBoxLayout()
        head = QHBoxLayout()
        self.summary = QLabel()
        roomy(self.summary)
        head.addWidget(self.summary, 1)
        self.fold_btn = QPushButton()
        self.fold_btn.setCheckable(True)
        self.fold_btn.toggled.connect(self._unfold)
        head.addWidget(self.fold_btn)
        self.more_btn = QPushButton(symbol("menu"), tr("More"))
        more = QMenu(self.more_btn)
        self.rest_action = more.addAction(tr("Add the missing commands"))
        self.rest_action.setToolTip(tr("A button for each command that has none yet and is on no "
                                       "key, at the end."))
        self.rest_action.triggered.connect(self._rest)
        self.clear_action = more.addAction(tr("Remove all buttons"))
        self.clear_action.triggered.connect(self._clear)
        more.setToolTipsVisible(True)
        self.more_btn.setMenu(more)
        head.addWidget(self.more_btn)
        right.addLayout(head)
        self.note = Quiet()
        self.note.hide()
        right.addWidget(self.note)
        self.sheet = ScreenSheet(grid or (2, 3), describe)
        self.sheet.gaps = gaps
        self.sheet.current_changed.connect(self._picked)
        self.sheet.moved.connect(self._moved)
        self.sheet.exchanged.connect(self._exchanged)
        self.sheet.dropped_in.connect(self._dropped_in)
        self.sheet.hint.connect(self._hint)
        self.sheet.remove_requested.connect(lambda _index: self._remove())
        self.sheet.edit_requested.connect(lambda _index: self._edit())
        right.addWidget(self.sheet, 1)
        # while a drag is held, what a drop would do, in the fields' place: a stack, so
        # the sheet keeps its height and its tiles do not jump under the pointer
        self.under = QStackedWidget()
        self.fields = self._fields()
        self.under.addWidget(self.fields)
        self.hint = Quiet()
        self.hint.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        # the fields decide the stack's size, and the hint is broken into lines here at
        # the width it has: a word-wrapped label measured narrow made the whole page
        # taller than the dialog mid-drag, and the tiles jumped
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.hint.setMinimumSize(1, 1)
        self.under.addWidget(self.hint)
        right.addWidget(self.under)
        layout.addLayout(right, 1)

        self.add_btn.clicked.connect(self._add)
        self.gap_btn.clicked.connect(self._add_gap)
        self.refresh()

    def _fields(self) -> QFrame:
        """The picked button: where it is, its text, what it sends, move and remove."""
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
        self.earlier_btn.setToolTip(tr("Move it a place earlier ({ctrl}+Left)",
                                       ctrl=modifier('ctrl')))
        self.earlier_btn.setAccessibleName(tr("Move earlier"))
        self.earlier_btn.clicked.connect(lambda: self._step(-1))
        moves.addWidget(self.earlier_btn)
        self.later_btn = QToolButton()
        self.later_btn.setIcon(symbol("arrow_forward"))
        self.later_btn.setToolTip(tr("Move it a place later ({ctrl}+Right)", ctrl=modifier('ctrl')))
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
        self.sends_label = QLabel(tr("Sends:"))
        grid.addWidget(self.sends_label, 1, 2)
        self.sends = QComboBox()
        self.sends.activated.connect(self._sends_chosen)
        self.sends.installEventFilter(self)
        grid.addWidget(self.sends, 1, 3)
        grid.setColumnStretch(1, 3)
        grid.setColumnStretch(3, 2)
        return box

    # - What is shown --------------------------------------------------
    def follow(self, renames: dict, removed=()):
        """Keep the page's buttons on commands renamed on the Commands page - {the name
        each came with: its name now}. The page named them by the old name, and a button
        whose command it could not find was dropped. A rename undone is followed back. The
        buttons of a command ``removed`` there go first, so another command renamed to its
        name does not take them over."""
        applied = self._renamed
        gone = {applied.get(name, name) for name in removed if name not in self._dropped}
        self._dropped |= set(removed)
        if gone:
            self._loaded = [entry for entry in self._loaded
                            if entry is None or entry[0] not in gone]
            self._entries = [entry for entry in self._entries
                             if entry is None or entry[0] not in gone]
        current = {}
        for original, now in {**{name: name for name in applied if name not in removed},
                              **(renames or {})}.items():
            last = applied.get(original, original)
            if last != now:
                current[last] = now
            applied[original] = now
        if not current:
            return
        self._loaded = [entry if entry is None or entry[0] not in current
                        else [current[entry[0]], *entry[1:]] for entry in self._loaded]
        self._entries = [entry if entry is None or entry[0] not in current
                         else [current[entry[0]], *entry[1:]] for entry in self._entries]

    def _device(self) -> dict:
        """The device as far as its page goes: its commands now, and its own buttons
        if it has been given any."""
        device = {"commands": [list(row) for row in self._rows() if row and row[0]]}
        if self._explicit:
            device["screen_buttons"] = self._loaded
        return device

    def _take(self, device: dict):
        """The page as `device` keeps it: its own buttons, or that it has none."""
        self._explicit = device.get("screen_buttons") is not None
        self._loaded = list(device.get("screen_buttons") or [])

    def _shown(self, device: dict) -> list:
        """The buttons `device`'s page has on the remote: its own, else the default's."""
        return project_devices.screen_buttons(device, self._keys_off)

    def refresh(self):
        """Show the page and the commands as the device has them now."""
        device = self._device()
        self._entries = self._shown(device)
        self.commands.clear()
        # by name, to be found: the device's own order is a catalogue's, or no order
        for row in sorted(device["commands"], key=lambda row: natural(row[0])):
            item = QListWidgetItem(str(row[0]))
            item.setData(Qt.ItemDataRole.UserRole,
                         str(row[1]) if len(row) > 1 and row[1] else str(row[0]))
            self.commands.addItem(item)
        self.sends.clear()
        self.sends.addItems([self.commands.item(index).text()
                             for index in range(self.commands.count())])
        self._show(min(self.sheet.current, len(self._entries) - 1))

    def _show(self, current: int | None = None):
        """Draw the page and everything that follows it."""
        self.sheet.set_entries(self._entries, current)
        self._mark_used()
        self._rest_state()
        buttons = sum(1 for entry in self._entries if entry is not None)
        pages = self.sheet.pages()
        self.summary.setText(f"<b>{tr('On the screen')}</b> - "
                             + trn("{n} button", "{n} buttons", buttons) + ", "
                             + trn("{n} page", "{n} pages", pages))
        self._fold()
        self._picked(self.sheet.current)
        self._filter(self.find.text())

    def _mark_used(self):
        """The commands already on the page, quieter, with the page each is on."""
        where = {}
        for index, entry in enumerate(self._entries):
            if entry is not None:
                where.setdefault(entry[0], self.sheet.place_of(index)[0])
        for index in range(self.commands.count()):
            item = self.commands.item(index)
            page = where.get(item.text())
            item.setData(PAGE_ROLE, tr("page {page}", page=page) if page else None)
            item.setToolTip(tr("On the screen already, page {page}", page=page) if page else "")

    def _filter(self, text: str):
        text = text.strip().casefold()
        for index in range(self.commands.count()):
            item = self.commands.item(index)
            item.setHidden(bool(text) and text not in item.text().casefold())
        self._count()

    def _count(self):
        shown = sum(not self.commands.item(index).isHidden()
                    for index in range(self.commands.count()))
        count_note(self.count, self.rows, shown)

    def _fold(self):
        """With every command on the screen there is nothing to add: the list folds
        away and the pages take its room, until asked for again."""
        total = self.commands.count()
        all_on = all(self.commands.item(index).data(PAGE_ROLE)
                     for index in range(total))
        self.fold_btn.setVisible(all_on)
        self.note.setVisible(all_on and not self._unfolded)
        self.note.setText(trn("All {n} command is on the screen, so the list is folded away.",
                              "All {n} commands are on the screen, so the list is folded away.",
                              total) if total else tr("This device has no commands yet."))
        wrap_if_needed(self.note, NOTE_WIDTH)
        self.side.setVisible(not all_on or self._unfolded)
        self.fold_btn.blockSignals(True)
        self.fold_btn.setChecked(self._unfolded)
        self.fold_btn.blockSignals(False)
        self.fold_btn.setText(tr("Hide the commands") if self._unfolded else
                              trn("Show the {n} command", "Show the {n} commands", total))

    def _unfold(self, on: bool):
        self._unfolded = on
        self._fold()

    def _picked(self, index: int):
        """The fields row and the Add button follow the pick."""
        entry = self._entries[index] if 0 <= index < len(self._entries) else None
        here = 0 <= index < len(self._entries)
        if here:
            page, place = self.sheet.place_of(index)
            what = tr("Empty place") if entry is None else tr("Button")
            self.place.setText(f"<b>{what}</b> - "
                               + tr("page {page}, place {place}", page=page, place=place))
        else:
            self.place.setText(f"<b>{tr('No button picked')}</b>")
        for widget in (self.text, self.sends, self.text_label, self.sends_label):
            widget.setEnabled(entry is not None)
        self.remove_btn.setEnabled(here)
        self.earlier_btn.setEnabled(here and index > 0)
        self.later_btn.setEnabled(here and index < len(self._entries) - 1)
        self._filling = True
        self.text.setText("" if entry is None else str(entry[1]))
        self.text.setPlaceholderText(tr("The remote leaves this place blank") if here and
                                     entry is None else "")
        found = self.sends.findText(str(entry[0])) if entry is not None else -1
        self.sends.setCurrentIndex(found)
        self._filling = False
        gap = here and entry is None
        self.add_btn.setText(tr("Put in the empty place") if gap else tr("Add to the screen"))
        self.add_btn.setToolTip(
            tr("The picked command goes in the picked empty place; nothing moves.") if gap
            else tr("A button for each picked command, after the picked button - or at the end "
                    "when none is picked."))

    def entries(self) -> list:
        """The page as `screen_buttons`: `[command, text(, icon)]`, or None for a gap."""
        return [None if entry is None else list(entry) for entry in self._entries]

    # - Changes ---------------------------------------------------------
    def _changed(self, current: int | None = None):
        """Once arranged here, the device keeps its page as it is now."""
        self._explicit = True
        self._loaded = self.entries()
        self._show(current)

    def _text_edited(self, text: str):
        index = self.sheet.current
        if self._filling or not 0 <= index < len(self._entries) or \
                self._entries[index] is None:
            return
        self._entries[index] = [self._entries[index][0], text, *self._entries[index][2:]]
        self._explicit = True
        self._loaded = self.entries()
        self.sheet.set_entries(self._entries)

    def _sends_chosen(self, _row: int):
        index = self.sheet.current
        command = self.sends.currentText()
        if self._filling or not command or not 0 <= index < len(self._entries) or \
                self._entries[index] is None:
            return
        self._entries[index] = [command, *self._entries[index][1:]]
        self._changed(index)

    def _edit(self):
        if self.text.isEnabled():
            self.text.setFocus()
            self.text.selectAll()

    def _picked_commands(self) -> list:
        """The commands picked in the list, in its order."""
        items = [self.commands.item(index) for index in range(self.commands.count())]
        chosen = [item for item in items if item.isSelected() and not item.isHidden()]
        current = self.commands.currentItem()
        if not chosen and current is not None and not current.isHidden():
            chosen = [current]
        return [[item.text(), item.data(Qt.ItemDataRole.UserRole)] for item in chosen]

    def _add(self):
        """A button for each picked command: into the picked empty place, else after
        the picked button, else at the end."""
        new = self._picked_commands()
        if not new:
            return
        index = self.sheet.current
        if 0 <= index < len(self._entries) and self._entries[index] is None:
            self._entries[index] = new.pop(0)
            place = index + 1
        else:
            place = index + 1 if 0 <= index < len(self._entries) else len(self._entries)
        self._entries[place:place] = new
        self._changed(place + len(new) - 1 if new else index)

    def _add_gap(self):
        index = self.sheet.current
        place = index + 1 if 0 <= index < len(self._entries) else len(self._entries)
        self._entries.insert(place, None)
        self._changed(place)

    def _remove(self):
        index = self.sheet.current
        if 0 <= index < len(self._entries):
            del self._entries[index]
            self._changed(min(index, len(self._entries) - 1))

    def _rest(self):
        """What has no button yet, at the end of the page. A command on a physical key
        (row[4]) has a place already: a tester's Xbox 360 got its digits a second time."""
        rest = self._missing()
        if not rest:
            return
        self._entries += rest
        self._changed(self.sheet.current)

    def _missing(self) -> list:
        used = {entry[0] for entry in self._entries if entry is not None}
        return [[str(row[0]), str(row[1]) if len(row) > 1 and row[1] else str(row[0])]
                for row in self._rows() if row and row[0] and str(row[0]) not in used
                and not (len(row) > 4 and row[4])]

    def _rest_state(self):
        """Add the missing commands, off - and saying why - when there are none: on a
        900 TV every other command is on a key, and the entry added nothing, silently."""
        missing = len(self._missing())
        self.rest_action.setEnabled(bool(missing))
        self.rest_action.setText(trn("Add the {n} missing command", "Add the {n} missing commands",
                                     missing) if missing else
                                 tr("Add the missing commands"))
        self.rest_action.setToolTip(
            tr("A button for each command that has none yet and is on no key, at the end.")
            if missing else tr("Nothing to add: every command has a button or a key."))

    def _clear(self):
        self._entries = []
        self._changed(-1)

    def _step(self, step: int):
        index = self.sheet.current
        if 0 <= index + step < len(self._entries) and index >= 0:
            self._moved(index, index + step)

    def _exchanged(self, one: int, other: int):
        """A button dropped on an empty place, or with Alt on another button: the two
        change places and nothing else moves."""
        self._entries[one], self._entries[other] = self._entries[other], self._entries[one]
        self._changed(other)

    def _dropped_in(self, kind: str, index: int):
        """Commands dragged from the list: into the empty place they were dropped on, or
        before the button they were dropped in front of."""
        new = self._picked_commands()
        if not new:
            return
        if kind == "fill" and 0 <= index < len(self._entries):
            self._entries[index] = new.pop(0)
            place = index + 1
        else:
            place = index
        self._entries[place:place] = new
        self._changed(place + len(new) - 1 if new else index)

    def _hint(self, text: str):
        """While something is dragged, what a drop there would do, where the picked
        button's fields are."""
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

    def _moved(self, from_row: int, to_row: int):
        """Move a button to `to_row` (counted after it has left): the ones between move
        a place."""
        entry = self._entries.pop(from_row)
        self._entries.insert(to_row, entry)
        self._changed(to_row)

    def eventFilter(self, watched, event):
        if not hasattr(self, "fields"):      # still being built: events of reparenting
            return False
        kind = event.type()
        if kind == QEvent.Type.KeyPress and watched in (self.text, self.sends, self.find) \
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # Enter keeps what was typed and goes back to the sheet (from the find
            # field, to the list): it pressed the dialog's Save and closed the editor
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
        """A command dragged out of the list onto the sheet: the main way to add one,
        to the very place it should go."""
        kind = event.type()
        if kind in press_kinds() and event.button() == Qt.MouseButton.LeftButton:
            item = self.commands.itemAt(event.position().toPoint())
            self._list_press = (event.position(), item) if item is not None else None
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

    def load(self, device: dict):
        """Start again from another model's page - or from its labels, when it has none."""
        self._take(device)
        self._renamed, self._dropped = {}, set()     # those of the commands it had before
        self.refresh()

    # - Out -------------------------------------------------------------
    def apply(self, spec: dict) -> None:
        """Write the page into `spec`, if it has one of its own."""
        if self._explicit:
            spec["screen_buttons"] = self.entries()
        else:
            spec.pop("screen_buttons", None)
