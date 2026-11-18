"""The Activity | Sound | Picture switch on an activity's Physical buttons and Screen
buttons pages, for a remote whose activities have Sound and Picture layouts (the 5xx's
and the 688's Sound and Picture keys; `RemoteProfile.activity_layouts`).

Logitech's software put the same switch on the same two pages: the activity's own
keys and buttons, or what they become once Sound or Picture is pressed - a few keys
of one device (the amplifier's volume, the TV's menu keys) and that device's sound or
picture settings as buttons, every other key left to the activity. Both pages edit
one `Layouts`, so a device chosen on one is the device on the other; what the project
keeps is only what differs from Logitech's defaults (afterglow.activity_layouts).
"""
from __future__ import annotations

import copy

from ..qt.QtCore import QObject, pyqtSignal
from ..qt.QtWidgets import (QButtonGroup, QComboBox, QHBoxLayout, QLabel, QPushButton,
                             QToolButton, QWidget)

from .. import activity_layouts

# The parts of an activity its layouts' defaults go by.
_ROLES = ("display", "volume", "control", "power_on_devices")


class Layouts(QObject):
    """An activity's Sound and Picture layouts while its editor is open.

    The truth is what the project stores (``activity["layouts"]``, only differences);
    every view of a layout is resolved from it against the activity's devices as the
    editor has them now, so a layout nobody changed follows the activity's Volume and
    Display when those change."""

    changed = pyqtSignal()

    def __init__(self, devices, existing: dict, parent=None):
        super().__init__(parent)
        self.devices = list(devices or [])
        self._roles = {key: copy.deepcopy(existing.get(key)) for key in _ROLES}
        # an activity with a power plan of its own; one without has the devices taking
        # part in it, as the builder gives it
        self._planned = bool(existing.get("power_on_devices"))
        self.stored = copy.deepcopy(existing.get("layouts") or {})

    def activity(self, stored=None) -> dict:
        return dict(self._roles, layouts=self.stored if stored is None else stored)

    def set_roles(self, display=None, volume=None, taking_part=None,
                  power_on=None) -> None:
        """The activity's devices as its Devices page has them now. Its power plan, where
        it has none, is the devices taking part - where Picture looks for a screen."""
        roles = dict(self._roles, display=display, volume=volume or display)
        if power_on:
            roles["power_on_devices"] = list(power_on)
        elif not self._planned and taking_part:
            roles["power_on_devices"] = list(taking_part)
        if roles != self._roles:
            self._roles = roles
            self.changed.emit()

    def resolved(self, stored=None) -> dict:
        return activity_layouts.resolve(self.activity(stored), self.devices)

    def layout(self, kind: str) -> dict | None:
        """The layout as the remote will have it - a copy to change and hand back - or
        None when the activity has none of this kind."""
        return copy.deepcopy(self.resolved().get(kind))

    def default_device(self, kind: str) -> str | None:
        return activity_layouts.default_device(self._roles, kind, self.devices)

    def _store(self, resolved: dict) -> None:
        stored = activity_layouts.minimal(self.activity(), self.devices, resolved)
        if stored != self.stored:
            self.stored = stored
        self.changed.emit()

    def set_layout(self, kind: str, layout: dict | None) -> None:
        resolved = self.resolved()
        if layout is None:
            resolved.pop(kind, None)
        else:
            resolved[kind] = layout
        self._store(resolved)

    def set_part(self, kind: str, field: str, value) -> None:
        """Change one part of a layout - its keys or its buttons - and keep the rest."""
        layout = self.layout(kind)
        if layout is not None:
            layout[field] = copy.deepcopy(value)
            self.set_layout(kind, layout)

    def set_device(self, kind: str, device_id: str | None) -> None:
        """Give the layout to another device - with that device's own defaults - or
        none, for an activity that has no layout of this kind."""
        stored = dict(self.stored, **{kind: {"device": device_id}})
        self._store(self.resolved(stored))

    def reset(self, kind: str) -> None:
        """Logitech's layout again: the default device, keys and buttons."""
        stored = {k: v for k, v in self.stored.items() if k != kind}
        self._store(self.resolved(stored))

    def changed_from_default(self, kind: str) -> bool:
        return kind in self.stored

    def apply(self, spec: dict) -> None:
        """Write the layouts into ``spec``, the activity as its editor collected it."""
        self.set_roles(spec.get("display"), spec.get("volume"),
                       power_on=spec.get("power_on_devices"))
        stored = activity_layouts.minimal(spec, self.devices, self.resolved())
        if stored:
            spec["layouts"] = stored
        else:
            spec.pop("layouts", None)


class LayoutSwitch(QWidget):
    """Activity, Sound or Picture, and the device the layout shown is for."""

    # None for the activity's own, else "sound" or "picture"
    view_changed = pyqtSignal(object)

    def __init__(self, layouts: Layouts, parent=None):
        super().__init__(parent)
        self.layouts = layouts
        self.kind = None
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        group = QButtonGroup(self)
        self.buttons = {}
        for kind, text in ((None, "Activity"), *((k, activity_layouts.TITLES[k])
                                                  for k in activity_layouts.KINDS)):
            button = QToolButton()
            button.setText(text)
            button.setCheckable(True)
            button.setToolTip(
                "What the keys and screen do in this activity" if kind is None else
                f"What they do after {text} is pressed in this activity: the keys a "
                f"{text} layout binds, the rest the activity's own")
            group.addButton(button)
            row.addWidget(button)
            self.buttons[kind] = button
        self.buttons[None].setChecked(True)
        group.buttonClicked.connect(self._clicked)

        self.device_label = QLabel("Device:")
        self.device = QComboBox()
        self.device.setMinimumContentsLength(16)
        self.device.activated.connect(self._device_chosen)
        self.reset = QPushButton("Default")
        self.reset.setToolTip("This layout as Logitech's software gave it: the "
                              "activity's own device, its keys and its settings")
        self.reset.clicked.connect(lambda: self.layouts.reset(self.kind))
        for widget in (self.device_label, self.device, self.reset):
            row.addWidget(widget)
        row.addStretch()
        layouts.changed.connect(self.refresh)
        self.refresh()

    def _clicked(self, button):
        kind = next(k for k, b in self.buttons.items() if b is button)
        if kind != self.kind:
            self.kind = kind
            self.refresh()
            self.view_changed.emit(kind)

    def show_kind(self, kind) -> None:
        self.buttons[kind].setChecked(True)
        self._clicked(self.buttons[kind])

    def refresh(self) -> None:
        on_layout = self.kind is not None
        for widget in (self.device_label, self.device, self.reset):
            widget.setVisible(on_layout)
        if not on_layout:
            return
        layout = self.layouts.layout(self.kind)
        current = layout["device"] if layout else None
        default = self.layouts.default_device(self.kind)
        names = {d.get("id"): d.get("label") or d.get("id") for d in self.layouts.devices}
        self.device.blockSignals(True)
        self.device.clear()
        self.device.addItem(f"None - no {activity_layouts.TITLES[self.kind]} layout", None)
        for did, name in names.items():
            self.device.addItem(name + ("  (default)" if did == default else ""), did)
        self.device.setCurrentIndex(
            0 if current is None else max(0, self.device.findData(current)))
        self.device.blockSignals(False)
        self.reset.setEnabled(self.layouts.changed_from_default(self.kind))

    def _device_chosen(self, index):
        self.layouts.set_device(self.kind, self.device.itemData(index))
