"""A device's own Sound or Picture page: the buttons the remote shows once Sound or Picture
is pressed on the device's page, arranged as the device's Screen page is.

On a remote whose profile lists the page (`RemoteProfile.device_layout_pages`: the 688
family, the 550, the 555 and the 880 Pro), the key turns the device's page to a copy of it, with the same keys and buttons
of its own. Which of the two a device has goes by its type until it is chosen here
(``device["layouts"]``), and its buttons are its sound or picture settings, picked by their
names, until they are arranged here (``device["layout_buttons"]``) - an empty list then
being a page left empty on purpose (afterglow.activity_layouts). What the page shows is
what the build lays out, from the same functions; a page nothing was done to writes
nothing.
"""
from __future__ import annotations

from typing import Callable

from ..i18n import tr, translated
from ..qt.QtWidgets import QCheckBox, QPushButton

from .. import activity_layouts
from .device_screen import NOTE_WIDTH, DeviceScreenPage, wrap_if_needed
from .screen_sheet import roomy


class DeviceLayoutPage(DeviceScreenPage):
    """The Screen page's sheet for one `kind` of layout, "sound" or "picture".
    `type_of` gives the device's type as the Device page has it now."""

    def __init__(self, kind: str, existing: dict, rows: Callable[[], list],
                 type_of: Callable[[], str | None], parent=None, remote=None):
        self.kind = kind
        self.name = translated(activity_layouts.TITLES[kind])
        self._type_of = type_of
        self._need_text = remote is not None and remote.layout_rows_need_text
        super().__init__(existing, rows, parent, remote=remote)
        self.setTitle(tr("{name} page", name=self.name))
        self.setSubTitle(
            tr("The buttons {name} opens from this device's own page. The remote's keys do there "
               "what they do on that page.", name=self.name))
        # everything a device needs is on its Screen page; this one is for a few settings
        self.rest_action.setVisible(False)
        roomy(self.note)
        self.opens_box = QCheckBox(tr("{name} opens a page of this device's own", name=self.name))
        self.opens_box.clicked.connect(self._opens_chosen)
        self.top.addWidget(self.opens_box, 1)
        self.default_btn = QPushButton(tr("Default"))
        self.default_btn.setToolTip(
            tr("The Sound page as it is when nothing is chosen: whether the device has one goes by "
               "its type, and its buttons are the device's own sound settings, picked by their "
               "names") if kind == "sound" else
            tr("The Picture page as it is when nothing is chosen: whether the device has one goes "
               "by its type, and its buttons are the device's own picture settings, picked by "
               "their names"))
        self.default_btn.clicked.connect(self._default)
        self.top.addWidget(self.default_btn)
        self._state()

    # - What is shown --------------------------------------------------
    def _take(self, device: dict):
        self._chosen = self.kind in (device["layouts"] or ()) if "layouts" in device else None
        rows = (device.get("layout_buttons") or {}).get(self.kind)
        self._explicit = rows is not None
        # a removed command leaves a gap in the rows, which no such page has
        self._loaded = [[row[1], row[0]] for row in rows or () if row]

    def _shown(self, device: dict) -> list:
        names = {row[0] for row in device["commands"]
                 if self._explicit or not self._need_text or len(row) < 2 or row[1] != ""}
        kept = {self.kind: [[text, command] for command, text in self._loaded]} \
            if self._explicit else {}
        given = {"id": None, "commands": device["commands"], "layout_buttons": kept}
        return [[command, text] for text, _device, command
                in activity_layouts.device_buttons(given, self.kind) if command in names]

    @property
    def opens(self) -> bool:
        """Whether the key opens a page on this device: as chosen, else by its type."""
        return self._by_type() if self._chosen is None else self._chosen

    def _by_type(self) -> bool:
        return self.kind in activity_layouts.device_kinds({"type": self._type_of()})

    def _fold(self):
        """The command list stays: a page of a few settings never has every command."""
        self.fold_btn.setText(tr("Hide the commands"))
        self.fold_btn.hide()
        self._state()

    def _state(self):
        """The row over the page, and in a line what the page is when nobody arranged it."""
        if not hasattr(self, "default_btn"):         # the page is still being built
            return
        opens, sound = self.opens, self.kind == "sound"
        self.opens_box.setChecked(opens)
        self.default_btn.setEnabled(self._explicit or opens != self._by_type())
        for widget in (self.side, self.sheet, self.under, self.more_btn, self.summary):
            widget.setEnabled(opens)
        if not opens:
            text = tr("{name} does nothing on this device's page.", name=self.name)
        elif not self.commands.count():
            text = tr("This device has no commands yet.")
        elif self._explicit:
            text = "" if self._entries else tr("Left empty: {name} opens a page with no buttons.",
                                               name=self.name)
        elif self._entries:
            text = (tr("Default - the device's own sound settings, picked by their names.")
                    if sound else
                    tr("Default - the device's own picture settings, picked by their names."))
        else:
            text = (tr("Default - no buttons: no command is named like a sound setting.")
                    if sound else
                    tr("Default - no buttons: no command is named like a picture setting."))
        self.note.setText(text)
        wrap_if_needed(self.note, NOTE_WIDTH)
        self.note.setToolTip(text)
        self.note.setVisible(bool(text))

    # - Changes ---------------------------------------------------------
    def _opens_chosen(self, on: bool):
        self._chosen = on
        self._state()

    def _default(self):
        self._chosen, self._explicit, self._loaded = None, False, []
        self.refresh()

    def _text_edited(self, text: str):
        super()._text_edited(text)
        self._state()

    # - Out -------------------------------------------------------------
    def apply(self, spec: dict) -> None:
        """Write the page's buttons into `spec`, if it has any of its own."""
        kept = dict(spec.get("layout_buttons") or {})
        kept.pop(self.kind, None)
        if self._explicit:
            names = {row[0] for row in spec.get("commands") or [] if row}
            # a text cleared is the command's name, as on the Screen page
            kept[self.kind] = [[text or command, command]
                               for command, text, *_icon in self._entries if command in names]
        if kept:
            spec["layout_buttons"] = {kind: kept[kind] for kind in activity_layouts.KINDS
                                      if kind in kept}
        else:
            spec.pop("layout_buttons", None)


def apply_pages(pages: dict[str, DeviceLayoutPage], spec: dict) -> None:
    """Write a device's Sound and Picture pages into `spec`: each one's buttons, and
    which of the two the device has where its type does not say so."""
    if not pages:
        return
    for page in pages.values():
        page.apply(spec)
    had = activity_layouts.device_kinds(spec)
    kinds = [kind for kind in activity_layouts.KINDS
             if (pages[kind].opens if kind in pages else kind in had)]
    if tuple(kinds) == activity_layouts.device_kinds({"type": spec.get("type")}):
        spec.pop("layouts", None)
    else:
        spec["layouts"] = kinds
