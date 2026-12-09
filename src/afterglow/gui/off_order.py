"""The order the Off button switches devices off.

A tester's TV switched their soundbar off over HDMI-CEC as it went off itself, and Off then
toggled the soundbar back on: the soundbar has to go first. Off went in the order of the
Devices list, which is the list's job, not this one's. This dialog says the order Off uses
(`power_off_order`, device ids) and nothing else: which devices Off switches off stays
as it was - every device with power, less any marked Always on.
"""
from __future__ import annotations

from ..qt.QtCore import Qt
from ..qt.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QVBoxLayout
)

from .. import project_devices


def switched_off(project: dict) -> list[dict]:
    """The devices Off switches off, in the order it does: those with a power command,
    not marked Always on, and on the Off list where the project keeps one."""
    listed = project.get("power_off_all")
    listed = None if listed is None else {str(did) for did in listed}
    devices = [device for device in project.get("devices") or []
               if (device.get("power_cmd") or device.get("power_on_cmd")
                   or device.get("power_off_cmd"))
               and not device.get("always_on")
               and (listed is None or str(device.get("id")) in listed)]
    return project_devices.in_off_order(project, devices, key=lambda d: d.get("id"))


class OffOrderDialog(QDialog):
    """Drag the devices, or move the one picked up and down; OK keeps the order."""

    def __init__(self, project: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Power-off order")
        self.project = project
        outer = QVBoxLayout(self)
        intro = QLabel("The remote's Off button switches off every device that is on, "
                       "whatever the activity, from the top of this list down. Put first a "
                       "device another one switches off with it - a soundbar the TV turns "
                       "off over HDMI-CEC. A device marked Always on (in its Timing) is "
                       "never switched off, and is not listed. What an activity switches "
                       "off when it ends is on its own Power page.")
        intro.setWordWrap(True)
        outer.addWidget(intro)
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        outer.addWidget(self.list, 1)
        moves = QHBoxLayout()
        self.up = QPushButton("Move up")
        self.down = QPushButton("Move down")
        self.reset = QPushButton("As in the Devices list")
        self.reset.setToolTip("Off goes in the order of the Devices tab, as it does "
                              "until an order is chosen here.")
        for button in (self.up, self.down):
            moves.addWidget(button)
        moves.addStretch()
        moves.addWidget(self.reset)
        outer.addLayout(moves)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self.up.clicked.connect(lambda: self._move(-1))
        self.down.clicked.connect(lambda: self._move(1))
        self.reset.clicked.connect(self._reset)
        self._fill(switched_off(project))

    def _fill(self, devices: list[dict]) -> None:
        self.list.clear()
        for device in devices:
            item = QListWidgetItem(device.get("label") or str(device.get("id")))
            item.setData(Qt.ItemDataRole.UserRole, device.get("id"))
            self.list.addItem(item)
        if not devices:
            self.list.addItem(QListWidgetItem("No device has a power command."))
            self.list.setEnabled(False)

    def _move(self, step: int) -> None:
        row = self.list.currentRow()
        to = row + step
        if row < 0 or not 0 <= to < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(to, item)
        self.list.setCurrentRow(to)

    def _reset(self) -> None:
        self._fill(switched_off({**self.project, "power_off_order": None}))

    def order(self) -> list:
        """The device ids as listed now."""
        return [self.list.item(row).data(Qt.ItemDataRole.UserRole)
                for row in range(self.list.count())
                if self.list.item(row).data(Qt.ItemDataRole.UserRole) is not None]

    def apply(self) -> bool:
        """Keep the order in the project - or none, where it is the Devices list's own.
        True when that changed anything."""
        order = self.order()
        default = [device.get("id") for device in
                   switched_off({**self.project, "power_off_order": None})]
        before = self.project.get("power_off_order")
        if order == default:
            self.project.pop("power_off_order", None)
        else:
            self.project["power_off_order"] = order
        return self.project.get("power_off_order") != before
