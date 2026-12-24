"""Typing a command's code by hand: a protocol, and the values its definition takes.

A tester had a Sony 20-bit code written down and no way to give it to a device short of
learning it from a remote they did not have. Any protocol the IRP definitions describe can
be typed, not only Sony's: the fields are the protocol's own parameters (D, S, F, T...),
each with the range its definition gives, and one with a default may be left empty. The
code is rendered as the online catalogues' are (public_ir_sources.typed_signal), so it is
sent exactly as a database or Flipper code in that protocol would be.
"""
from __future__ import annotations

from ..i18n import tr
from ..qt.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QVBoxLayout, QWidget
)

from .ui_helpers import FilterCombo, whole_text
from . import log_style


def _number(text: str) -> int | None:
    """A typed value: decimal, or hex with 0x. None when empty."""
    text = text.strip()
    if not text:
        return None
    return int(text, 16) if text.lower().startswith("0x") else int(text)


class CodeEntryDialog(QDialog):
    """A name, a protocol and its values. ``result`` is ``(name, signal)`` once OK."""

    def __init__(self, parent=None, name: str = ""):
        super().__init__(parent)
        from .. import public_ir_sources

        self.setWindowTitle(tr("Type a code"))
        self.result = None
        self._protocols = {item["name"]: item for item in public_ir_sources.typed_protocols()}

        outer = QVBoxLayout(self)
        intro = QLabel(tr("For a code you have written down, as a protocol and its numbers (D "
                          "device, S subdevice, F function, as IRDB and most code lists give "
                          "them). Numbers are decimal, or hex with 0x."))
        intro.setWordWrap(True)
        outer.addWidget(intro)
        form = QFormLayout()
        self.name = QLineEdit(name)
        self.name.setPlaceholderText(tr("e.g. PowerOn, VolumeUp"))
        form.addRow(tr("Command name:"), self.name)
        self.protocol = FilterCombo()
        self.protocol.set_items([(protocol, protocol) for protocol in self._protocols])
        self.protocol.lineEdit().setPlaceholderText(tr("choose a protocol (type to filter)"))
        form.addRow(tr("Protocol:"), self.protocol)
        whole_text(self.name)
        whole_text(self.protocol)
        outer.addLayout(form)
        self.fields_box = QWidget()
        self.fields = QFormLayout(self.fields_box)
        self.fields.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.fields_box)
        self.problem = QLabel("")
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet(log_style.text_colour("error", self.problem))
        outer.addWidget(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self._edits: dict[str, QLineEdit] = {}
        self.protocol.currentIndexChanged.connect(self._protocol_changed)
        self.protocol.setCurrentIndex(-1)

    def _protocol_changed(self, *_):
        while self.fields.rowCount():
            self.fields.removeRow(0)
        self._edits = {}
        protocol = self._protocols.get(self.protocol.currentData())
        for parameter, low, high, has_default in (protocol or {}).get("parameters", []):
            edit = QLineEdit()
            span = tr("{low} to {high}", low=low, high=high)
            edit.setPlaceholderText(tr("its default") if has_default else span)
            edit.setToolTip(tr("{low} to {high}, or empty for the protocol's default", low=low,
                               high=high) if has_default else span)
            self.fields.addRow(f"{parameter} ({low}-{high}):", edit)
            self._edits[parameter] = edit
        self.problem.setText("")

    def set_values(self, protocol: str, values: dict) -> None:
        """Fill the dialog in (a test, or a code read from elsewhere)."""
        self.protocol.select_data(protocol)
        for parameter, value in values.items():
            if parameter in self._edits:
                self._edits[parameter].setText(str(value))

    def accept(self):
        from .. import public_ir_sources

        name = self.name.text().strip()
        protocol = self.protocol.currentData()
        if not name or not protocol:
            self.problem.setText(tr("Give the command a name and choose its protocol."))
            return
        try:
            values = {parameter: _number(edit.text())
                      for parameter, edit in self._edits.items()}
        except ValueError:
            self.problem.setText(tr("Each value is a number: decimal, or hex with 0x."))
            return
        try:
            signal = public_ir_sources.typed_signal(
                protocol, {key: value for key, value in values.items() if value is not None})
        except ValueError as error:                 # a whole sentence (problems.Problem)
            self.problem.setText(str(error))
            return
        self.result = (name, signal)
        super().accept()
