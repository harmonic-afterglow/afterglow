"""An activity's screen as a set of tabs, for a remote that shows it that way (the 1100
and the 1000).

These do not give an activity one page of buttons. They give it up to four screens,
picked with the icons in the corners of the display - Transport, Numbers, one of
Favorites / Game controller / Discs, and a page of buttons - each turned on by a property
of the activity, each with named places of its own and side bars down both edges
(afterglow-research/harmony-1100.md, docs/harmony_1000/activity-screens.md). The remote's
profile describes them (`RemoteProfile.activity_screens`); this page edits them.

A fixed place - Play, 7, A - is its own picture. What it sends comes, unless the owner
says otherwise, from the activity's main device: the builder fills it there
(`RemoteProfile.place_defaults`) and this page only shows what that will be. The
activity keeps what the owner chose as `screen_groups`, the form an imported 1100
activity already has; a place emptied on purpose is kept as `{"slot", "blank": True}`.
Nothing is written until something here changes, so an activity from an older project -
its buttons in `soft_buttons`, no tabs of its own - builds as it always did.

Each corner is a picture of the screen it shows (`screen_picture.ScreenPicture`), at the
room the tab gives it: its places are clicked to change them, and its side-bar places
dragged onto each other to swap. Favourites and the page of buttons are lists of the
owner's, many pages long: the picture shows their first page, and Edit opens the middle
as a whole sheet in the tab (`_Full`), every page in view, with the way back.
"""
from __future__ import annotations

from html import escape

from ..remotes import KEY_LABEL
from ..i18n import later, listed, tr, translated, trn
from ..qt.QtGui import QCursor, QKeySequence, QShortcut
from ..qt.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QMenu, QPushButton,
                             QStackedWidget, QStyle, QTabWidget, QVBoxLayout, QWidget,
                             QWidgetAction, QWizardPage)
from ..qt.QtCore import QSize, Qt

from .activity_buttons import ScreenButtonDialog
from .activity_sheet import ActivityScreenPage
from .device_screen import same_name
from .favourites_sheet import FavouritesSheet
from .screen_picture import ScreenPicture
from .screen_sheet import Column, Quiet, roomy
from .symbols import icon as symbol

TITLES = {"Transport": later("Transport"), "Numbers": later("Numbers"),
          "Favorites": later("Favourites"), "GameController": later("Game controller"),
          "Discs": later("Discs"), "Misc": later("Buttons")}


def tab_groups(existing: dict) -> dict:
    """{group name: its buttons} as the activity has them. An activity with no tabs of
    its own has its plain list of buttons on the page of buttons."""
    groups = {name: list(buttons) for name, buttons in existing.get("screen_groups") or []}
    if not groups and existing.get("soft_buttons"):
        groups["Misc"] = [dict(_as_dict(entry), position=index)
                          for index, entry in enumerate(existing["soft_buttons"])
                          if entry is not None]
    return groups


def _as_dict(entry) -> dict:
    if isinstance(entry, dict):
        return dict(entry)
    return {"label": entry[0], "device": entry[1], "command": entry[2],
            **({"icon": entry[3]} if len(entry) > 3 else {})}


def slot_name(slot: str) -> str:
    """A place as people read it: SideBarLeft2 is Left 2, NumberStar is *."""
    if slot.startswith("SideBarLeft"):
        return tr("Left {n}", n=slot.removeprefix("SideBarLeft"))
    if slot.startswith("SideBarRight"):
        return tr("Right {n}", n=slot.removeprefix("SideBarRight"))
    named = {"NumberStar": "*", "NumberInput": "#", "FrameAdvance": tr("Slow"),
             "SkipBack": tr("Skip back"), "SkipForward": tr("Skip forward"),
             "FastForward": tr("Fast forward"), "DiscNext": tr("Next disc")}
    return named.get(slot) or translated(
        slot.replace("Number", "") if slot.startswith("Number") else slot, KEY_LABEL)


def _middle(held: str, pages: int) -> str:
    """What a corner's middle has, and that only its first page is drawn."""
    if pages > 1:
        # tr: {what} is "12 buttons" or "3 favourites"
        return trn("The middle is your {what}, {n} page; page 1 is shown.",
                   "The middle is your {what}, {n} pages; page 1 is shown.", pages, what=held)
    return trn("The middle is your {what}, {n} page.", "The middle is your {what}, {n} pages.",
               pages, what=held)


class _Full(QWidget):
    """A screen's middle as a whole sheet, in the tab in place of the picture: a header
    saying whose it is, with the way back, over the middle's own editor."""

    def __init__(self, page: "ActivityTabsPage", corner, title: str, editor: QWidget,
                 extra: QWidget | None = None):
        super().__init__()
        self.page, self.corner, self.title, self.editor = page, corner, title, editor
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        self.back = QPushButton(symbol("arrow_back"), tr("Screen"))
        self.back.setToolTip(tr("Back to the picture of the screen (Escape)"))
        self.back.clicked.connect(lambda: page.close_middle(corner))
        head.addWidget(self.back)
        self.heading = QLabel()
        roomy(self.heading)
        head.addWidget(self.heading, 1)
        if extra is not None:
            head.addWidget(extra)
        column.addLayout(head)
        column.addWidget(editor, 1)
        escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        escape.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        escape.activated.connect(self._escape)

    def _escape(self):
        sheet = getattr(self.editor, "sheet", None)
        if sheet is not None and sheet.drag is not None:
            sheet.cancel_drag()           # Escape puts a held tile back first
            return
        self.page.close_middle(self.corner)

    def set_heading(self, said: str):
        self.heading.setText(f"<b>{self.title}</b>" + (f" - {said}" if said else ""))


class ActivityTabsPage(QWizardPage):
    """The screens of an activity: which show, which it opens on, and what is on each
    one's named places, its side bars and its page of buttons."""

    def __init__(self, devices, existing, parent=None, remote=None):
        super().__init__(parent)
        self.devices = devices
        self.remote = remote
        self.model = remote.activity_screens
        existing = existing or {}
        self._existing = existing
        self._groups = tab_groups(existing)
        self._properties = dict(existing.get("properties") or {})
        self._control = existing.get("control")
        self._changed = False
        self._participating = None
        self._defaults: dict = {}
        self.setTitle(tr("Screen buttons"))
        self.setSubTitle(
            tr("The {model} shows an activity as up to four screens, picked with the icons in the "
               "corners of its display.", model=remote.model))
        layout = QVBoxLayout(self)

        opens = QHBoxLayout()
        opens.addWidget(QLabel(tr("Opens on:")))
        self.start = QComboBox()
        self.start.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        opens.addWidget(self.start)
        opens.addStretch()
        layout.addLayout(opens)

        self._kind = existing.get("type")
        self._chosen_corners = set()
        self._start_choice = self._properties.get(self.model.get("start_property", ""))
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self._tab_of = {tab["group"]: tab for tab in self.model["tabs"]}
        self._corners: dict = {}
        for tab in self.model["tabs"]:
            self._corners.setdefault(tab.get("corner"), []).append(tab)
        self._on = self._tab_defaults()
        self._shows: dict = {}          # corner: its Shows choice
        self._pictures: dict = {}       # corner: ScreenPicture
        self._stacks: dict = {}         # corner: picture or full sheet
        self._fulls: dict = {}          # group: _Full
        self._notes: dict = {}          # corner: the note over the picture
        self._hints: dict = {}          # corner: the line under it
        self._moved: dict = {}          # corner: why Opens on left it, while it shows nothing
        self._edits: dict = {}          # corner: Edit the favourites... / buttons...
        self._aboves: dict = {}         # corner: its Shows row, hidden under a sheet
        self._misc = None
        self._misc_start = None
        self.favourites = None          # the activity's favourites, edited here
        self._favourites_warning = None
        self.top_right = None
        self._recompute_defaults()
        if any(tab["group"] == "Misc" for tab in self.model["tabs"]):
            self._make_misc()
        if any(tab.get("channels") for tab in self.model["tabs"]):
            self._make_favourites()
        for corner, tabs in self._corners.items():
            self.tabs.addTab(self._corner(corner, tabs), self._corner_title(corner))
        self._fill_start()
        self._favourites_note()
        self.start.currentIndexChanged.connect(self._start_changed)

    def _corner_name(self, corner) -> str:
        named = (self.model.get("corners") or {}).get(str(corner))
        return translated(named) if named else tr("Corner {number}", number=corner)

    def opening_size(self) -> QSize:
        """The room this section asks the editor to open with (SectionDialog): the
        buttons sheet's commands, its fields row and a corner's picture with the words
        under it. At the editors' usual size the fields row read "Button - page 1,..."
        and the picture's last line was cut on the Mac."""
        return QSize(860, 620)

    def _corner_title(self, corner) -> str:
        """A corner's tab, as its Shows choice reads: "Top left: Transport", or
        "Top left: Nothing" while it shows nothing."""
        tabs = self._corners[corner]
        shown = next((tab for tab in tabs if self._on[tab["group"]]), None)
        return self.screen_title(shown) if shown else \
            tr("{corner}: Nothing", corner=self._corner_name(corner))

    def _index_of(self, corner) -> int:
        return list(self._corners).index(corner)

    def screen_title(self, tab: dict) -> str:
        """A screen by its corner, as an owner finds it: "Top left: Transport"."""
        corner = (self.model.get("corners") or {}).get(str(tab.get("corner")))
        name = translated(TITLES.get(tab["group"], tab["group"]))
        return f"{translated(corner)}: {name}" if corner else name

    # - The middles that are lists of their own -----------------------------------
    def _make_misc(self):
        existing = {"label": self._existing.get("label"),
                    "soft_buttons": self._misc_entries()}
        self._misc = ActivityScreenPage(self.devices, existing, remote=self.remote)
        self._misc.setTitle("")
        self._misc.setSubTitle("")
        self._misc_start = self._misc.get_buttons()

    def _make_favourites(self):
        self.favourites = FavouritesSheet(self.devices, self._existing, remote=self.remote,
                                          page=False)
        self.favourites.changed.connect(self._favourites_changed)

    def _favourites_changed(self):
        full = self._fulls.get(next(tab["group"] for tab in self.model["tabs"]
                                    if tab.get("channels")))
        if full is not None:
            self._head(full)

    # - Building the tabs ----------------------------------------------------
    def _corner(self, corner, tabs: list) -> QWidget:
        """A corner: what it shows, and that screen as a picture, its middle opening
        as a whole sheet where it is a list of the owner's."""
        page = QWidget()
        layout = QVBoxLayout(page)
        above = QWidget()
        row = QHBoxLayout(above)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel(tr("Shows:")))
        shows = QComboBox()
        required = any(tab.get("required") for tab in tabs)
        if not required:
            shows.addItem(tr("Nothing"), None)
        for tab in tabs:
            shows.addItem(translated(TITLES.get(tab["group"], tab["group"])), tab["group"])
        if required:
            shows.setEnabled(False)
            shows.setToolTip(next(translated(tab.get("required_note")
                                             or later("The remote needs this screen."))
                                  for tab in tabs if tab.get("required")))
        current = next((tab["group"] for tab in tabs if self._on[tab["group"]]), None)
        shows.setCurrentIndex(max(0, shows.findData(current)))
        shows.currentIndexChanged.connect(lambda _i, c=corner: self._chosen(c))
        row.addWidget(shows)
        row.addStretch()
        self._shows[corner] = shows
        if len(tabs) > 1:
            self.top_right = shows
        self._aboves[corner] = above
        layout.addWidget(above)
        if any(tab.get("channels") for tab in tabs):
            self._favourites_warning = Quiet()
            self._favourites_warning.setWordWrap(True)
            self._favourites_warning.hide()
            layout.addWidget(self._favourites_warning)

        stack = QStackedWidget()
        self._stacks[corner] = stack
        view = QWidget()
        # the picture takes the room there is, up to its own proportions, and the
        # words under it stay in view (Column)
        column = Column(view)
        column.setContentsMargins(0, 0, 0, 0)
        note = Quiet()
        note.setWordWrap(True)
        note.hide()
        self._notes[corner] = note
        column.add(note)
        sides = any(tab.get("side_bars", True) for tab in tabs)
        picture = ScreenPicture((self.model.get("side_bars") or []) if sides else [],
                                lambda slot, c=corner: self.face(self._group(c), slot),
                                lambda slot, c=corner: self.tip(self._group(c), slot))
        picture.place_clicked.connect(lambda slot, c=corner: self._place_menu(c, slot))
        picture.swapped.connect(
            lambda one, other, c=corner: self.swap_slots(self._group(c), one, other))
        picture.middle_clicked.connect(lambda index, c=corner: self.open_middle(c, index))
        self._pictures[corner] = picture
        column.add(picture, 1)
        under = QHBoxLayout()
        hint = Quiet()
        hint.setWordWrap(True)
        self._hints[corner] = hint
        under.addWidget(hint, 1)
        edit = QPushButton(symbol("edit"), "")
        edit.clicked.connect(lambda _c=False, c=corner: self.open_middle(c))
        edit.hide()
        self._edits[corner] = edit
        under.addWidget(edit, 0, Qt.AlignmentFlag.AlignTop)
        column.add(under)
        stack.addWidget(view)
        for tab in tabs:
            full = None
            if tab["group"] == "Misc" and self._misc is not None:
                full = _Full(self, corner, self.screen_title(tab), self._misc)
            elif tab.get("channels") and self.favourites is not None:
                full = _Full(self, corner, self.screen_title(tab), self.favourites,
                             self.favourites.add_btn)
            if full is not None:
                self._fulls[tab["group"]] = full
                stack.addWidget(full)
        layout.addWidget(stack, 1)
        self._show_corner(corner)
        return page

    def _group(self, corner):
        """The screen a corner shows now, or None."""
        return self._shows[corner].currentData()

    def _chosen(self, corner):
        self._chosen_corners.add(corner)
        group = self._group(corner)
        opened_on = self.start.currentData()
        for tab in self._corners[corner]:
            self._on[tab["group"]] = tab["group"] == group
        self.tabs.setTabText(self._index_of(corner), self._corner_title(corner))
        self._moved.pop(corner, None)
        if group is None and opened_on in {tab["group"] for tab in self._corners[corner]}:
            # the activity cannot open on a screen that is not there
            self._moved[corner] = opened_on
        self.close_middle(corner)
        self._screens_changed()
        self._favourites_note()

    def _show_corner(self, corner):
        """The picture of what the corner shows now, and the words round it."""
        group = self._group(corner)
        picture, note, hint, edit = (self._pictures[corner], self._notes[corner],
                                     self._hints[corner], self._edits[corner])
        tab = self._tab_of.get(group)
        picture.setVisible(tab is not None)
        edit.hide()
        said = ""
        drag = tr("Drag a side-bar place onto another to swap them.")
        side = (tr("Click a side-bar place to change it.") + f" {drag} "
                if tab is not None and tab.get("side_bars", True) else "")
        if tab is None:
            said = tr("This corner shows nothing.")
            hint.setText("")
            if corner in self._moved and self.start.currentData() != self._moved[corner]:
                was = translated(TITLES.get(self._moved[corner], self._moved[corner]))
                hint.setText(tr("The activity opened on {was}, which this corner no longer shows: "
                                "it now opens on {now}.", was=was,
                                now=self.start.currentText() or tr("no screen")))
        elif group == "Misc" and self._misc is not None:
            entries = self._misc.get_buttons()
            picture.show_page(entries, self._misc.sheet.grid, self._misc.sheet.describe,
                              self._misc.sheet.pages())
            count = sum(entry is not None for entry in entries)
            gaps = len(entries) - count
            pages = self._misc.sheet.pages()
            if not entries:
                what = tr("The middle is empty: no buttons yet.")
            else:
                held = trn("{n} button", "{n} buttons", count)
                if gaps:
                    held = listed([held, trn("{n} empty place", "{n} empty places", gaps)])
                what = _middle(held, pages)
            hint.setText(side + what)
            edit.setText(tr("Edit the buttons..."))
            edit.show()
        elif tab.get("channels") and self.favourites is not None:
            entries = self.favourites.get_buttons()
            pages = self.favourites.pages()
            picture.show_page(entries, self.favourites.sheet.grid,
                              self.favourites.describe, pages)
            count = len(entries)
            hint.setText(side + (
                _middle(trn("{n} favourite", "{n} favourites", count), pages) if count else
                tr("The middle is your favourites: none yet.")))
            edit.setText(tr("Edit the favourites..."))
            edit.show()
        else:
            rows, said = self._layout(tab)
            if rows:
                picture.show_places(rows)
            else:
                picture.show_note(tr("The remote shows nothing here."))
            draws = tab.get("draws", ("label", "icon"))
            hint.setText((
                tr("Click a place to change what it sends; the remote draws these buttons itself, "
                   "with your label.") if "label" in draws else
                tr("Click a place to change what it sends; the remote draws these buttons itself."))
                + f" {drag}")
        note.setText(said)
        note.setVisible(bool(said))
        picture.refresh()

    def open_middle(self, corner, index: int | None = None):
        """The middle of what the corner shows - favourites or buttons - as a whole
        sheet, with `index` picked."""
        full = self._fulls.get(self._group(corner))
        if full is None:
            return
        self._head(full)
        self._stacks[corner].setCurrentWidget(full)
        self._aboves[corner].hide()
        if self._favourites_warning is not None:
            self._favourites_warning.hide()
        sheet = getattr(full.editor, "sheet", None)
        if sheet is not None:
            if index is not None:
                sheet.set_current(index)
            sheet.setFocus()
        else:
            full.editor.setFocus()

    def close_middle(self, corner):
        stack = self._stacks.get(corner)
        if stack is None:
            return
        was = stack.currentIndex()
        stack.setCurrentIndex(0)
        self._aboves[corner].show()
        self._show_corner(corner)
        if was:
            self._favourites_note()
            self._pictures[corner].setFocus()

    def _head(self, full: _Full):
        if full.editor is self._misc:
            full.set_heading("")          # its own line under this one counts them
        else:
            count, pages = len(self.favourites.get_buttons()), self.favourites.pages()
            # tr: how many favourites, and on how many pages: "12 on 2 pages"
            full.set_heading(trn("{count} on {n} page", "{count} on {n} pages", pages,
                                 count=count) if count else tr("none yet"))

    # - A place's face, words and menu ---------------------------------------------
    def _place_name(self, group, slot: str) -> str:
        tab = self._tab_of.get(group) or {}
        return (tab.get("labels") or {}).get(slot) or slot_name(slot)

    def face(self, group, slot: str) -> tuple:
        """(text, caption, icon, dimmed) of a place as the picture draws it: a side-bar
        place its icon or its text (the remote draws what the configuration gives it);
        a fixed place its name, and under it what it sends when that is not the same
        name; a place sending nothing its name, dimmed, as the remote dims it."""
        entry = self.slot_entry(group, slot)
        default = self.default_for(group, slot)
        own = entry is not None and not entry.get("blank")
        shown = entry if own else default if entry is None else None
        name = self._place_name(group, slot)
        if shown is None:
            return name, "", None, True
        if slot.startswith("SideBar"):
            draws = self.model.get("side_bar_draws", ("label", "icon"))
            label = shown.get("label") if "label" in draws else None
            icon = shown.get("icon") if "icon" in draws else None
            if label or icon:
                return label or "", "", icon, False
            return self.describe(shown, brief=True), "", None, False
        tab = self._tab_of.get(group) or {}
        label = shown.get("label") if "label" in tab.get("draws", ()) else None
        text = label or name
        does = self.describe(shown, brief=True)
        return text, ("" if same_name(text, does) else does), None, False

    def tip(self, group, slot: str) -> str:
        entry = self.slot_entry(group, slot)
        default = self.default_for(group, slot)
        own = entry is not None and not entry.get("blank")
        said = self.describe(entry) if own else (
            self.describe(default) if entry is None and default is not None else None)
        how = tr("set here") if own else tr("the main device's own")
        name = self._place_name(group, slot)
        return f"{name}: " + (f"{said} - {how}" if said else self._unset(group, slot))

    def _unset(self, group, slot: str) -> str:
        """What the remote does with a place that sends nothing."""
        tab = self._tab_of.get(group) or {}
        if tab.get("unset") == "left out" and not slot.startswith("SideBar"):
            return tr("nothing; the remote leaves it off the screen")
        return tr("nothing; the remote dims it")

    def _place_menu(self, corner, slot: str):
        group = self._group(corner)
        entry, default = self.slot_entry(group, slot), self.default_for(group, slot)
        empty = ((entry is not None and entry.get("blank"))
                 or (entry is None and default is None))
        menu = QMenu(self)
        # A section's title shows only in some styles (not the Windows ones), so the
        # heading is a label of its own.
        heading = QLabel(f"<b>{escape(self._place_name(group, slot))}</b>")
        heading.setContentsMargins(menu.style().pixelMetric(
            QStyle.PixelMetric.PM_MenuHMargin) + 8, 4, 8, 4)
        title = QWidgetAction(menu)
        title.setDefaultWidget(heading)
        title.setEnabled(False)
        menu.addAction(title)
        menu.addSeparator()
        change = menu.addAction(tr("Set...") if empty else tr("Send something else..."))
        clear = menu.addAction(tr("Nothing"))
        clear.setEnabled(not empty)
        back = None
        if default is not None and entry is not None:
            back = menu.addAction(tr("Back to default ({does})",
                                     does=self.describe(default)))
        picture = self._pictures[corner]
        chosen = menu.exec(picture.menu_point(slot, menu.sizeHint().width())
                           if picture.isVisible() else QCursor.pos())
        if chosen is change:
            if slot.startswith("SideBar"):
                shows = self.model.get("side_bar_draws", ("label", "icon"))
            else:
                shows = self._tab_of[group].get("draws", ("label", "icon"))
            self.edit_slot(group, slot, shows)
        elif chosen is clear:
            # with a default to come back, "nothing" has to be said out loud
            self.set_slot(group, slot, {"blank": True} if default is not None else None)
        elif back is not None and chosen is back:
            self.set_slot(group, slot, None)

    def _main_device(self) -> dict:
        return next((d for d in self.devices if d.get("id") == self._control), {})

    def _layout(self, tab: dict) -> tuple[list, str]:
        """The tab's places, and anything to say about them. The game controller tab
        draws the pad of the activity's main device - by its model, as the remote
        decides - and nothing at all for a model it does not know."""
        model = self._main_device().get("model") or ""
        rows = self.remote.tab_layout(tab, model)
        if rows is not None:
            return rows, ""
        if "layouts" not in tab:
            return [], ""
        return [], tr("The remote shows this screen empty: it draws a pad only for a main device "
                      "whose model is an Xbox or a PlayStation, and this activity's is {model}. "
                      "The side bars still work.", model=model or tr("not set"))

    def set_main_device(self, device_id):
        """The activity's main device, as its Devices page now says: the defaults and
        the game pad follow it."""
        if self.favourites is not None:
            self.favourites.set_main_device(device_id)
        if device_id == self._control:
            return
        self._control = device_id
        self._recompute_defaults()
        self._refresh()

    # - Screens on and off -------------------------------------------------------
    def _tab_defaults(self):
        act = dict(self._existing, type=self._kind)
        shown = {tab["group"] for tab in self.remote.shown_tabs(act)}
        on = {}
        for tabs in self._corners.values():
            # A saved choice wins over a new type's default in the same corner.
            chosen = next((tab for tab in tabs if tab.get("required")
                           or self._properties.get(tab["flag"]) == "True"), None)
            if chosen is None:
                chosen = next((tab for tab in tabs if tab["group"] in shown), None)
            for tab in tabs:
                on[tab["group"]] = tab is chosen
        return on

    def set_kind(self, kind):
        """Follow the activity type in corners the owner has not chosen by hand."""
        if kind == self._kind:
            return
        self._kind = kind
        defaults = self._tab_defaults()
        for corner, tabs in self._corners.items():
            if corner in self._chosen_corners:
                continue
            for tab in tabs:
                self._on[tab["group"]] = defaults[tab["group"]]
            group = next((t["group"] for t in tabs if self._on[t["group"]]), None)
            shows = self._shows[corner]
            if group != shows.currentData():
                shows.blockSignals(True)
                shows.setCurrentIndex(shows.findData(group))
                shows.blockSignals(False)
                self.tabs.setTabText(self._index_of(corner), self._corner_title(corner))
                self.close_middle(corner)
        self._recompute_defaults()
        self._fill_start()
        self._refresh()
        self._favourites_note()

    def _start_changed(self):
        self._start_choice = self.start.currentData()
        self._mark()

    def is_shown(self, group: str) -> bool:
        return self._on[group]

    def show_screen(self, group: str, on: bool):
        """Turn a screen on or off, as its corner's Shows choice does."""
        shows = self._shows[self._tab_of[group].get("corner")]
        current = shows.currentData()
        index = shows.findData(group if on else (None if current == group else current))
        if index >= 0:
            shows.setCurrentIndex(index)

    def _screens_changed(self):
        self._recompute_defaults()
        self._fill_start()          # before the pictures: a corner's hint names it
        self._refresh()
        self._mark()

    def _fill_start(self):
        current = self._start_choice
        self.start.blockSignals(True)
        self.start.clear()
        for tab in self.model["tabs"]:
            if self._on[tab["group"]]:
                self.start.addItem(self.screen_title(tab), tab["group"])
        index = self.start.findData(current)
        if index < 0:      # as a new activity would open
            index = self.start.findData(self.remote.start_screen(
                [tab["group"] for tab in self.model["tabs"] if self._on[tab["group"]]],
                self._kind))
        self.start.setCurrentIndex(index if index >= 0 else 0)
        self.start.blockSignals(False)

    # - Places ------------------------------------------------------------------
    def _recompute_defaults(self):
        act = {"type": self._kind, "control": self._control,
               "properties_complete": self._existing.get("properties_complete"),
               "properties": {tab["flag"]: "True" if self._on[tab["group"]] else "False"
                              for tab in self.model["tabs"]}}
        self._defaults = self.remote.place_defaults(
            act, {d.get("id"): d for d in self.devices})

    def default_for(self, group: str, slot: str):
        """What the place sends if the owner leaves it: {device, command}, or None."""
        found = (self._defaults.get(group) or {}).get(slot)
        return dict(found) if found else None

    def slot_entry(self, group: str, slot: str):
        return next((entry for entry in self._groups.get(group) or []
                     if entry.get("slot") == slot), None)

    def set_slot(self, group: str, slot: str, entry):
        buttons = [b for b in self._groups.get(group) or [] if b.get("slot") != slot]
        if entry is not None:
            buttons.append(dict(entry, slot=slot))
        self._groups[group] = buttons
        self._refresh(group, slot)
        self._mark()

    def swap_slots(self, group: str, first: str, second: str):
        """Two places on a screen's side bars change what is on them."""
        a, b = self.slot_entry(group, first), self.slot_entry(group, second)
        buttons = [entry for entry in self._groups.get(group) or []
                   if entry.get("slot") not in (first, second)]
        buttons += [dict(entry, slot=slot) for entry, slot in ((a, second), (b, first))
                    if entry is not None]
        self._groups[group] = buttons
        self._refresh(group, first)
        self._refresh(group, second)
        self._mark()

    def _refresh(self, group=None, slot=None):
        """Redraw the pictures: every place of a screen is painted by one widget, so a
        swap shows both of its places at once."""
        for corner in self._pictures:
            self._show_corner(corner)

    def edit_slot(self, group: str, slot: str, shows=("label", "icon")):
        current = self.slot_entry(group, slot)
        if current is None or current.get("blank"):
            current = self.default_for(group, slot)
        icons = (self.model.get("side_bar_icons") if slot.startswith("SideBar")
                 else None)
        dialog = ScreenButtonDialog(self.devices, self, participating=self._participating,
                                    existing=current, shows=shows, icons=icons)
        if dialog.exec() and dialog.result_data:
            self.set_slot(group, slot, {k: v for k, v in dialog.result_data.items()
                                        if k not in ("slot", "blank")})

    def describe(self, entry: dict, brief: bool = False) -> str:
        """What a place sends: "TV: Play" - or, `brief`, only "Play" where the main
        device sends it, which is what every default is."""
        if entry.get("macro"):
            steps = len(entry["macro"])
            return trn("{n} step", "{n} steps", steps)
        if brief and entry.get("device") == self._control:
            return str(entry.get("command"))
        name = next((d.get("label", "?") for d in self.devices
                     if d.get("id") == entry.get("device")), entry.get("device"))
        return f"{name}: {entry.get('command')}"

    def set_participating(self, ids):
        self._participating = list(ids or [])
        if self._misc is not None:
            self._misc.set_participating(ids)
        if self.favourites is not None:
            self.favourites.set_participating(ids)

    def _favourites_note(self):
        """Favourites the remote will not show: they are kept, but this corner shows
        something else."""
        if self._favourites_warning is None or self.favourites is None:
            return
        count = len(self.favourites.get_buttons())
        hidden = count and not any(self._on[tab["group"]] for tab in self.model["tabs"]
                                   if tab.get("channels"))
        self._favourites_warning.setText(
            trn("This activity has {n} favourite, which the remote shows only when this corner "
                "shows Favourites. They are kept.",
                "This activity has {n} favourites, which the remote shows only when this corner "
                "shows Favourites. They are kept.", count) if hidden
            else "")
        self._favourites_warning.setVisible(bool(hidden))

    def _misc_entries(self) -> list:
        """The page of buttons as a list in position order, a None for each gap."""
        misc = [entry for entry in self._groups.get("Misc") or [] if not entry.get("slot")]
        placed = {entry["position"]: entry for entry in misc
                  if entry.get("position") is not None}
        loose = [entry for entry in misc if entry.get("position") is None]
        return [placed.get(position) for position in range(max(placed, default=-1) + 1)
                ] + loose

    # - Out ---------------------------------------------------------------------
    def _mark(self, *_args):
        self._changed = True

    def _resolve_type_defaults(self, spec):
        """Keep implicit defaults implicit. Override only a new default that conflicts
        with a saved corner or would open on a hidden screen."""
        properties = dict(spec.get("properties") or {})
        defaults = self.remote.activity_tabs(spec)
        for tab in self.remote.shown_tabs(spec):
            if not self._on[tab["group"]]:
                properties[tab["flag"]] = "False"
        start = self.model.get("start_property")
        preferred = self.remote.start_screen([tab["group"] for tab in self.model["tabs"]
                                              if tab["flag"] in defaults],
                                             spec.get("type"))
        if start and properties.get(start, preferred) != self.start.currentData():
            properties[start] = self.start.currentData()
        if properties:
            spec["properties"] = properties

    def apply(self, spec: dict) -> None:
        """Write the tabs into `spec` - after its properties, whose flags these are - if
        anything here was changed."""
        if self._misc is not None and self._misc.get_buttons() != self._misc_start:
            self._changed = True
        if not self._changed:
            if self._kind != self._existing.get("type") and not spec.get("properties_complete"):
                self._resolve_type_defaults(spec)
            return
        groups = dict(self._groups)
        if self._misc is not None:
            side = [entry for entry in groups.get("Misc") or [] if entry.get("slot")]
            listed = [dict(_as_dict(entry), position=index)
                      for index, entry in enumerate(self._misc.get_buttons())
                      if entry is not None]
            groups["Misc"] = side + listed
        # the activity's own order, then any tab it gains
        order = [name for name, _buttons in self._existing.get("screen_groups") or []]
        order += [tab["group"] for tab in self.model["tabs"] if tab["group"] not in order]
        spec["screen_groups"] = [[name, groups[name]] for name in order
                                 if groups.get(name)]
        spec.pop("soft_buttons", None)
        properties = dict(spec.get("properties") or {})
        for tab in self.model["tabs"]:
            properties[tab["flag"]] = "True" if self._on[tab["group"]] else "False"
        if self.start.currentData():
            properties[self.model.get("start_property", "ActivityStartPage")] = \
                self.start.currentData()
        spec["properties"] = properties

    def get_buttons(self) -> list:
        """The page of buttons, for code that asks every screen page for its list."""
        return self._misc.get_buttons() if self._misc is not None else []
