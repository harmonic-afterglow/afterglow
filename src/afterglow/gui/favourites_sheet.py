"""An activity's favourites as a sheet: every page at once, as the remote lays them out
(`ScreenSheet`) - logos where the remote shows them, names where it shows names - and
under it the picked one's own fields in one row - its logo, its label, the number it
tunes to, Move and Remove - and a line under the row with its place and what there is
to say about it.

It replaced a list beside a one-page preview whose arrows turned the preview and left
the list where it was (issue #43). Every remote with favourites edits them here: the
activity editor's Favourites section, and on the 1100 the middle of its top-right
screen, which Edit the favourites... opens (activity_screens).

What the remote decides comes from its profile, never from here: its grid, whether it
draws logos and at what size, and a button its build puts first on the favourites'
own screen (the 650's "Commands", `interface.favourites.lead`). Where the remote's
build cuts a name to fit, the tile says so before the build, by the build's own
measurement (`backends.drawn_labels`).

A favourite is (label, kind, payload, picture): kind "channel" tunes to the number in
payload, "command" sends (device, command), "macro" runs its steps. The remote fills
the pages in order with no gaps, so a drop never leaves one.
"""
from __future__ import annotations

import re
from html import escape
from pathlib import Path

from ..i18n import tr, translated, trn
from ..qt.QtCore import QPoint, QRect, QSize, Qt, QTimer, pyqtSignal
from ..qt.QtGui import QFont, QFontMetrics, QIcon, QPixmap
from ..qt.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton,
                             QSizePolicy, QStackedWidget, QToolButton, QWidget, QWizardPage)

from .activity_buttons import PROJECT_SETTINGS, FavouriteDialog, _describe, _find_image
from .drag_rows import moved_list
from .ui_helpers import FilterCombo
from .screen_sheet import Column, Elided, Quiet, ScreenSheet, modifier
from .symbols import icon as symbol

NUMBER = re.compile(r"\d+([.-]\d+)?")
LOGO_SHOWN = (64, 36)                 # the picked one's logo in its fields row
IN_VIEW = 2                           # pages the tiles are sized to keep in view (R2.3)
LEAD = object()                       # a button the remote's build puts first


def _put(field: QLineEdit, text: str):
    """``text`` into ``field`` where it differs: setText puts the cursor at the end and
    drops the selection, even with the same text - typing mid-label had gone on at
    its end."""
    if field.text() != text:
        field.setText(text)


def favourite_does(kind, payload) -> str:
    """Under a favourite's label: the number it tunes to, or what it sends."""
    if kind == "channel":
        return str(payload)
    return _describe(kind, payload)


class _Hint(Quiet):
    """The line under the sheet while a tile is held: wrapped in the fields' own room,
    asking the layout for none - a wrapped label's height for its width reached the
    editor's scroll area, which grew a scroll bar mid-drag."""

    def hasHeightForWidth(self):                         # noqa: N802 - Qt's name
        return False


class _Said(_Hint):
    """A line wrapped in the width it is given. Its height for a width is the room the
    longest of `others()` - what each of the other places would say - needs there, at
    least one line: a duplicate or a cut that came or went had moved the fields row and
    the tiles by a line, under the pointer and mid-word while a label was typed. The
    page's Column asks it (screen_sheet.Column); it sets nothing on itself - it once set
    its own height from its resize event, inside a layout pass."""

    others = staticmethod(lambda: [])

    def hasHeightForWidth(self):                         # noqa: N802 - Qt's name
        return True

    def heightForWidth(self, width):                     # noqa: N802 - Qt's name
        width = max(1, width)
        height = max(self.fontMetrics().lineSpacing(),
                     QLabel.heightForWidth(self, width) if self.text() else 0)
        heavy = QFont(self.font())
        heavy.setBold(True)               # bold is the widest a line of it is drawn in
        metrics = QFontMetrics(heavy)
        for text in set(self.others()):
            plain = re.sub(r"<[^>]*>", "", text).replace("&amp;", "&") \
                .replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
            height = max(height, metrics.boundingRect(
                QRect(0, 0, width, 10000), Qt.TextFlag.TextWordWrap, plain).height())
        margins = self.contentsMargins()
        return height + margins.top() + margins.bottom()

    def sizeHint(self):                                  # noqa: N802 - Qt's name
        return QSize(1, self.heightForWidth(max(1, self.width())))

    def minimumSizeHint(self):                           # noqa: N802 - Qt's name
        return QSize(1, self.fontMetrics().lineSpacing())


class FavouritesSheet(QWizardPage):
    """The favourites of `existing` (its image_buttons, and channels in the older form)
    on the remote's pages, with the confirm key after the digits. As the activity
    editor's own section (`page`) it heads itself with the activity's name and count and
    Add favourite...; inside the 1100's screen the screen's header holds them."""

    changed = pyqtSignal()

    def __init__(self, devices, existing, parent=None, remote=None, page: bool = True):
        super().__init__(parent)
        self.devices = devices
        self.logos = remote is None or remote.favourite_logos
        self.logo_size = remote.favourite_logo_size if remote is not None else None
        self.remote = remote
        self._lead = remote.favourites_lead if remote is not None else None
        self._cuts: dict = {}             # label: its lines, where the build cuts it
        self._measured = None
        self._measure_timer = QTimer(self)
        self._measure_timer.setSingleShot(True)
        self._measure_timer.setInterval(250)
        self._measure_timer.timeout.connect(self._measure)
        self._name = (existing or {}).get("label") or ""
        self._participating = None
        self._assets: list = []
        self._pictures: dict = {}
        existing = existing or {}
        self.entries = [tuple(entry) for entry in existing.get("image_buttons") or []]
        self.entries += [(station, "channel", number, image)
                         for station, number, image in existing.get("channels") or []]
        grid = (remote is not None and (remote.favourites_grid
                                        or remote.screen_grid("activity"))) or (3, 2)
        # past the most Logitech's software allowed, or where it gave no number the most
        # any real file of this remote has: said under the sheet, never blocked
        self._logitech = remote.favourites_logitech if remote is not None else None
        self._limit = remote.favourites_limit if remote is not None else None
        self._seen = remote.favourites_seen if remote is not None else None
        # the parts' heights the layout's own (Column): see _Said
        layout = Column(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.add_btn = QPushButton(symbol("add"), tr("Add favourite..."))
        self.add_btn.setToolTip(
            tr("A logo that tunes to a channel, sends a command or runs a macro - after the "
               "picked one.") if self.logos else
            tr("A name that tunes to a channel, sends a command or runs a macro - after the "
               "picked one."))
        self.add_btn.clicked.connect(self._add)
        self.summary = QLabel()
        if page:
            self.setTitle(tr("Favourites"))
            self.setSubTitle(
                tr("Channel logos for the screen. Each one tunes to a channel, sends a command, or "
                   "runs a macro.") if self.logos else
                tr("Favourite channels, by name. Each one tunes to a channel, sends a command, or "
                   "runs a macro."))
            head = QHBoxLayout()
            head.addWidget(self.summary, 1)
            head.addWidget(self.add_btn)
            layout.add(head)

        self.sheet = ScreenSheet(grid, self.describe)
        self.sheet.gaps = False           # the remote fills its pages with no gaps
        self.sheet.holds_favourites = True
        # two pages in view where the section has the room; inside the 1100's screen
        # tab that flattened the tiles to strips with tiny logos, so there the sheet's
        # own rule sizes them
        self.sheet.in_view = IN_VIEW if page else None
        self.sheet.scrolls = bool(remote is not None and remote.favourites_scroll)
        self.sheet.setAccessibleName(tr("Favourites pages"))
        self.sheet.current_changed.connect(lambda index: self._picked(index - self._offset()))
        self.sheet.moved.connect(lambda one, other: self._moved(one - self._offset(),
                                                                other - self._offset()))
        self.sheet.exchanged.connect(lambda one, other: self._exchanged(
            one - self._offset(), other - self._offset()))
        self.sheet.remove_requested.connect(lambda _index: self._remove())
        self.sheet.edit_requested.connect(lambda _index: self._edit())
        self.sheet.hint.connect(self._hint)
        layout.add(self.sheet, 1)

        self.under = QStackedWidget()
        self.fields = self._fields()
        self.under.addWidget(self.fields)
        self.hint = _Hint()
        self.hint.setWordWrap(True)
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.hint.setMinimumSize(1, 1)
        self.under.addWidget(self.hint)
        # the hint takes the fields' own room while a tile is held, never more: a
        # wrapped line asked for its height and the page grew a scroll bar mid-drag
        self.under.setFixedHeight(self.fields.sizeHint().height())
        layout.add(self.under)
        # the picked one's place, and its duplicate and its cut, whole: the point of the
        # row, never cut to "page 1, plac..."
        self.said = _Said()
        self.said.setWordWrap(True)
        self.said.setTextFormat(Qt.TextFormat.RichText)
        self.said.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.said.setMinimumWidth(1)
        self.said.others = lambda: [self._lead_said()] + [
            self._said(index) for index in range(len(self.entries))]
        layout.add(self.said)
        # one line cut to the room, whole in its tooltip: a wrapped label asks for a
        # height for its width, and the 1100's screen tab grew a scroll bar
        self.untested = Elided(quiet=True)
        self.untested.hide()
        # what this model of the remote does with them, where one profile covers models
        # that differ (the 670 has no Media key: they follow the activity's buttons)
        note = remote.favourites_note(PROJECT_SETTINGS.get("skin")) if remote else None
        self.note = Elided(translated(note or ""), quiet=True)
        self.note.setVisible(bool(note))
        layout.add(self.note)
        layout.add(self.untested)

        # Many receivers need the channel number confirmed with OK. Without this the
        # favourite types the digits and sits there.
        confirm_row = QHBoxLayout()
        confirm_row.addWidget(QLabel(tr("Press after the digits:")))
        self.confirm = FilterCombo()
        self.confirm.setToolTip(
            tr("The key that confirms a channel number on the control device - often Select or OK. "
               "Leave blank if it tunes as soon as the digits are entered."))
        confirm_row.addWidget(self.confirm, 1)
        layout.add(confirm_row)
        self._control = existing.get("control")
        self._load_confirm_choices(existing.get("channel_confirm"), self._control)
        self._show(0 if self.entries else -1)

    def _fields(self) -> QFrame:
        box = QFrame()
        box.setFrameShape(QFrame.Shape.StyledPanel)
        row = QHBoxLayout(box)
        row.setContentsMargins(8, 6, 8, 6)
        # the logo itself is the way to change it: a new picture, or none. Its menu has
        # a button of its own beside it with an icon at the size of the others: the
        # style's own menu arrow was a tiny mark in the corner on Windows and the Mac
        self.logo_menu = QMenu(self)
        self.choose_logo = self.logo_menu.addAction(tr("Choose a picture..."))
        self.choose_logo.triggered.connect(self._edit)
        self.no_logo = self.logo_menu.addAction(tr("No logo - show the label"))
        self.no_logo.triggered.connect(self._drop_logo)
        self.logo = QToolButton()
        self.logo.setIconSize(QSize(*LOGO_SHOWN))
        self.logo.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.logo.setAutoRaise(False)
        self.logo.clicked.connect(self._logo_menu)
        self.logo.setToolTip(tr("Its logo: choose another picture, or none"))
        self.logo.setAccessibleName(tr("Logo"))
        self.logo.setFixedSize(self.logo.sizeHint().expandedTo(
            QSize(LOGO_SHOWN[0] + 8, LOGO_SHOWN[1] + 8)))
        self.logo_arrow = QToolButton()
        self.logo_arrow.setIcon(symbol("expand_more"))
        self.logo_arrow.setAutoRaise(False)
        self.logo_arrow.setFixedHeight(self.logo.height())
        self.logo_arrow.clicked.connect(self._logo_menu)
        self.logo_arrow.setToolTip(tr("Its logo: choose another picture, or none"))
        self.logo_arrow.setAccessibleName(tr("Logo menu"))
        pair = QHBoxLayout()
        pair.setSpacing(0)
        pair.addWidget(self.logo)
        pair.addWidget(self.logo_arrow)
        row.addLayout(pair)
        self.change_btn = QToolButton()
        self.change_btn.setIcon(symbol("edit"))
        self.change_btn.setToolTip(tr("Change its logo and what it does (Enter)")
                                   if self.logos else tr("Change what it does (Enter)"))
        self.change_btn.setAccessibleName(tr("Change"))
        self.change_btn.clicked.connect(self._edit)
        row.addWidget(self.change_btn)
        self.label_label = QLabel(tr("Label:"))
        row.addWidget(self.label_label)
        self.label = QLineEdit()
        self.label.textEdited.connect(self._label_edited)
        self.label.returnPressed.connect(self.sheet.setFocus)
        row.addWidget(self.label, 3)
        self.tunes_label = QLabel(tr("Tunes to:"))
        row.addWidget(self.tunes_label)
        self.tunes = QLineEdit()
        self.tunes.setMaximumWidth(self.tunes.fontMetrics().horizontalAdvance("0000000") + 16)
        self.tunes.setToolTip(tr("The channel's number, in digits - 101, for example."))
        self.tunes.textEdited.connect(self._number_edited)
        self.tunes.editingFinished.connect(self._number_done)
        self.tunes.returnPressed.connect(self.sheet.setFocus)
        row.addWidget(self.tunes)
        self.does = Elided(quiet=True)
        row.addWidget(self.does, 2)
        # its place is the line under the row (said), whole: in the row it was cut
        row.addStretch(1)
        # A single column reads down, even when it continues on another page.
        down = self.sheet.laid_grid()[0] == 1
        self.earlier_btn = QToolButton()
        self.earlier_btn.setIcon(symbol("arrow_upward" if down else "arrow_back"))
        self.earlier_btn.setToolTip(
            tr("Move it up ({ctrl}+Up)", ctrl=modifier('ctrl')) if down else
            tr("Move it a place earlier ({ctrl}+Left)", ctrl=modifier('ctrl')))
        self.earlier_btn.setAccessibleName(tr("Move up") if down else tr("Move earlier"))
        self.earlier_btn.clicked.connect(lambda: self._step(-1))
        row.addWidget(self.earlier_btn)
        self.later_btn = QToolButton()
        self.later_btn.setIcon(symbol("arrow_downward" if down else "arrow_forward"))
        self.later_btn.setToolTip(
            tr("Move it down ({ctrl}+Down)", ctrl=modifier('ctrl')) if down else
            tr("Move it a place later ({ctrl}+Right)", ctrl=modifier('ctrl')))
        self.later_btn.setAccessibleName(tr("Move down") if down else tr("Move later"))
        self.later_btn.clicked.connect(lambda: self._step(1))
        row.addWidget(self.later_btn)
        self.remove_btn = QToolButton()
        self.remove_btn.setIcon(symbol("delete"))
        self.remove_btn.setToolTip(tr("Remove it (Delete)"))
        self.remove_btn.setAccessibleName(tr("Remove"))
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
        if entry is LEAD:
            return str(self._lead), "", None
        label, kind, payload, image = entry
        does = favourite_does(kind, payload)
        other = self.duplicate_of(entry)
        if other is not None:
            page, place = self.sheet.place_of(other + self._offset())
            # tr: under a favourite's tile: where else the same channel is
            does += " - " + (tr("also {place}", place=place) if self.sheet.scrolls
                             # tr: p is short for page; the room is narrow
                             else tr("also p{page}", page=page))
        if self.cut(entry):
            # first, so the caption's own cut never hides it
            # tr: under a favourite's tile: its label is too long and the remote cuts it
            does = tr("cut - {does}", does=does)
        return str(label), does, self.picture(image)

    def cut(self, entry) -> list | None:
        """The lines the remote's build draws ``entry``'s label in, where it cuts it."""
        label, _kind, _payload, image = entry
        if self.picture(image) is not None and self.logos:
            return None                   # a logo is drawn alone, its label not at all
        return self._cuts.get(str(label))

    def _measure(self):
        """Ask the remote's build how it draws the labels shown as text, and mark the
        ones it cuts (backends.drawn_labels): only for a remote whose build draws them."""
        if self.remote is None:
            return
        from .. import backends
        from .activity_buttons import PROJECT_SETTINGS
        labels = [None if self.picture(image) is not None and self.logos else str(label)
                  for label, _kind, _payload, image in self.entries]
        key = (tuple(labels), tuple(sorted(PROJECT_SETTINGS.items(), key=str)))
        if key == self._measured:
            return
        self._measured = key
        drawn = backends.drawn_labels(self.remote, {"settings": dict(PROJECT_SETTINGS)},
                                      "favourites", labels) or []
        self._cuts = {label: shown["lines"] for label, shown in zip(labels, drawn)
                      if label and shown and shown["cut"]}
        self.sheet.canvas.update()
        self._picked(self.current())

    def duplicate_of(self, entry) -> int | None:
        """Another favourite tuning to the same number, the first found, or None."""
        label, kind, payload, _image = entry
        if kind != "channel":
            return None
        return next((index for index, other in enumerate(self.entries)
                     if other is not entry and other[1] == "channel"
                     and str(other[2]) == str(payload)), None)

    def pages(self) -> int:
        return self.sheet.pages()

    def _offset(self) -> int:
        """1 where the build puts its own button first (the 650's "Commands"), which
        it does only while there are favourites."""
        return 1 if self._lead and self.entries else 0

    def _show(self, current: int | None = None):
        """The sheet as the list has it now, `current` picked (an index of the list)."""
        lead = [LEAD] if self._offset() else []
        self.sheet.fixed = len(lead)
        self.sheet.set_entries(lead + self.entries,
                               None if current is None else
                               (current + len(lead) if current >= 0 else -1))
        self._picked(self.sheet.current - self._offset())
        self._measure_timer.start()
        count, pages = len(self.entries), self.pages()
        self._untested(count)
        self.add_btn.setEnabled(not self._limit or count < self._limit)
        name = f"<b>{self._name}</b> - " if self._name else ""
        held = [trn("{n} favourite", "{n} favourites", count)]
        if not self.sheet.scrolls:
            held.append(trn("{n} page", "{n} pages", pages))
        self.summary.setText(name + (", ".join(held) if count else tr("no favourites yet")))

    def _untested(self, count: int):
        """One quiet line, never a block, past what is known: more favourite channels
        than Logitech's software allowed (its number counts channels, not commands),
        or more favourites than one activity has in any real file of this remote."""
        channels = sum(1 for entry in self.entries if entry[1] == "channel")
        if self._limit and count >= self._limit:
            # the remote's own limit, a measured fact: Add stops there
            over = count - self._limit
            text = (tr("The remote holds at most {limit} favourites on an activity - remove "
                       "{over}.", limit=self._limit, over=over) if over else
                    tr("The remote holds at most {limit} favourites on an activity.",
                       limit=self._limit))
        elif self._logitech and channels > self._logitech:
            text = tr("More favourite channels than Logitech's software allowed on this remote "
                      "({most}) - not tested on the remote.", most=self._logitech)
        elif self._seen == 0 and count:
            text = tr("No Logitech file we have seen for this remote has favourites - not tested "
                      "on the remote.")
        elif self._seen and count > self._seen:
            text = tr("More favourites than any Logitech file we have seen for this remote - not "
                      "tested on the remote.")
        else:
            text = ""
        self.untested.setText(text)
        self.untested.setVisible(bool(text))

    def _lead_said(self) -> str:
        """The line under the row for the button the build puts first, where it does."""
        if not self._offset():
            return ""
        return f"<b>{escape(str(self._lead))}</b> - " + tr(
            "the remote puts it first, back to the activity's buttons; it cannot move")

    def _said(self, index: int) -> str:
        """The line under the fields row for favourite ``index`` (of the list): its
        place, then another on the same number and the name as the remote cuts it."""
        if not 0 <= index < len(self.entries):
            return ""
        entry = self.entries[index]
        label, _kind, payload, _image = entry
        notes = []
        other = self.duplicate_of(entry)
        if other is not None:
            notes.append(tr("{favourite} also tunes to {channel}, {place}.",
                            favourite=escape(str(self.entries[other][0])),
                            channel=escape(str(payload)),
                            place=self.sheet.where(other + self._offset())))
        cut = self.cut(entry)
        if cut:
            notes.append(tr("The remote shows \"{label}\".", label=escape(" ".join(cut))))
        where = self.sheet.where(index + self._offset())
        return " - ".join([where[:1].upper() + where[1:], " ".join(notes)] if notes
                          else [where[:1].upper() + where[1:]])

    def _picked(self, index: int):
        """Show favourite ``index`` (of the list) in the fields. It runs on every key
        typed into them too: a field is written only where its text differs, so the one
        being typed in keeps its cursor and selection, and nothing in the row is hidden,
        disabled or moved while it has the keys."""
        entry = self.entries[index] if 0 <= index < len(self.entries) else None
        self.fields.setEnabled(entry is not None)
        lead = entry is None and index == -1 and self._offset() and self.sheet.current == 0
        for widget in self.fields.findChildren(QWidget):
            widget.setEnabled(not lead)   # the lead's pick leaves nothing to change
        # the lead has nothing to edit: its fields make way for why it stays
        for widget in (self.change_btn, self.label_label, self.label):
            widget.setVisible(not lead)
        for widget in (self.logo, self.logo_arrow):
            widget.setVisible(bool(self.logos) and not lead)
        for field in (self.label, self.tunes):
            field.blockSignals(True)
        if lead:
            # the lead: the build puts it there to go back to the activity's buttons
            self.fields.setEnabled(True)
            _put(self.label, "")
            _put(self.tunes, "")
            self.tunes_label.hide()
            self.tunes.hide()
            self.does.hide()
            self.said.setText(self._lead_said())
            self.logo.setIcon(QIcon())
            self.logo.setText("")
        elif entry is None:
            _put(self.label, "")
            _put(self.tunes, "")
            self.does.setText("")
            self.said.setText("")
            self.logo.setText("")
            self.tunes_label.show()
            self.tunes.show()
            self.does.hide()
            self.logo.setIcon(QIcon())
        else:
            label, kind, payload, image = entry
            _put(self.label, str(label))
            channel = kind == "channel"
            self.tunes_label.setVisible(channel)
            self.tunes.setVisible(channel)
            self.does.setVisible(not channel)
            _put(self.tunes, str(payload) if channel else "")
            does = favourite_does(kind, payload)
            # the first letter only: the command's own name stays as it is
            self.does.setText("" if channel else does[:1].upper() + does[1:])
            self.said.setText(self._said(index))
            picture = self.picture(image)
            self.logo.setIcon(QIcon(picture) if picture is not None else QIcon())
            self.logo.setText("" if picture is not None else
                              (Path(str(image)).stem[:8] if image else tr("No logo")))
            self.logo.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonIconOnly if picture is not None
                else Qt.ToolButtonStyle.ToolButtonTextOnly)
            self.no_logo.setEnabled(bool(image))
            self.earlier_btn.setEnabled(index > 0)
            self.later_btn.setEnabled(index < len(self.entries) - 1)
        for field in (self.label, self.tunes):
            field.blockSignals(False)
        # the room the line keeps follows the list (its height for its width); asked
        # here, after a change, never from inside a layout pass
        self.said.updateGeometry()

    def _logo_menu(self):
        self.logo_menu.exec(self.logo.mapToGlobal(QPoint(0, self.logo.height())))

    def _hint(self, text: str):
        self.hint.setText(text)
        self.under.setCurrentWidget(self.hint if text else self.fields)

    # - Changes ----------------------------------------------------------------------
    def current(self) -> int:
        """The picked favourite, an index of the list (the sheet's, less a lead)."""
        return self.sheet.current - self._offset()

    def _set(self, entries: list, current: int | None = None):
        self.entries = [tuple(entry) for entry in entries]
        self._show(current)
        self.sheet.show_current()         # one added on page 3 is in sight
        self.changed.emit()

    def _replace(self, index: int, entry: tuple):
        """One favourite changed in place, the fields left as they are being typed."""
        self.entries[index] = tuple(entry)
        lead = [LEAD] if self._offset() else []
        self.sheet.set_entries(lead + self.entries, index + len(lead))
        self._measure_timer.start()
        self.changed.emit()

    def _label_edited(self, text: str):
        index = self.current()
        if 0 <= index < len(self.entries):
            _label, kind, payload, image = self.entries[index]
            self._replace(index, (text, kind, payload, image))

    def _number_edited(self, text: str):
        """A number in digits goes in as it is typed; anything else waits for one."""
        index = self.current()
        text = text.strip()
        if 0 <= index < len(self.entries) and NUMBER.fullmatch(text):
            label, kind, _payload, image = self.entries[index]
            self._replace(index, (label, kind, text, image))
            self._picked(index)

    def _number_done(self):
        """Left with no number in digits: it shows the number it still tunes to."""
        index = self.current()
        if 0 <= index < len(self.entries) and not NUMBER.fullmatch(self.tunes.text().strip()):
            self.tunes.setText(str(self.entries[index][2]))

    def _drop_logo(self):
        """No logo: the remote shows the favourite's label instead."""
        index = self.current()
        if 0 <= index < len(self.entries):
            label, kind, payload, _image = self.entries[index]
            self._set([*self.entries[:index], (label, kind, payload, ""),
                       *self.entries[index + 1:]], index)

    def _step(self, step: int):
        index = self.current()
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
        index = self.current()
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
            at = self.current() + 1 if self.current() >= 0 else len(self.entries)
            entries = list(self.entries)
            entries.insert(at, tuple(dialog.result_data))
            self._remember(dialog)
            self._set(entries, at)
        self.sheet.setFocus()

    def _edit(self):
        """Change the picked favourite, in its place."""
        index = self.current()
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
        missing = [(tr("{command} (not on the control device)", command=current), current)] if (
            current and control and current not in names) else []
        self.confirm.set_items([(tr("(none)"), None)] + [(n, n) for n in likely + rest]
                               + missing)
        if current:
            self.confirm.select_data(current)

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


# the activity editors' name for it
FavouritesPage = FavouritesSheet
