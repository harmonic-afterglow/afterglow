"""The Device page of the wizard and the editor: a device's name, type, maker and model,
and which output its codes are sent from.
"""
from ..i18n import later, tr, translated, trn
from ..qt.QtWidgets import QComboBox, QFormLayout, QLabel, QLineEdit, QWizardPage

from .. import ir_signal, remotes, vocabulary
from .icons import populate as populate_types
from .protocol_names import _protocol_name
from .rf_routing import rf_get, rf_options, rf_receivers
from .widgets import sep

# what the Type box shows for a device that has none
NOT_CHOSEN = later("(not chosen)")


class IdentityPage(QWizardPage):
    """Step 2 - label, device type, manufacturer, model, codec and power command.
    Pre-filled by SearchPage when a template is selected; all fields stay editable.
    """

    def __init__(self, existing, parent=None, project=None):
        super().__init__(parent)
        self.project = project
        profile = remotes.for_project(project or {})
        self._types = profile.device_types
        self.setTitle(tr("Device"))
        # A remote with no device types (a 5xx) draws no icon and has no type to choose;
        # one with types but no pictures of them (the 650, the 700) has a type, no icon.
        self._subtitle = (tr("The name the remote shows for this device, and its icon.")
                          if self._types and profile.draws_type_icons else
                          tr("The name the remote shows for this device."))
        self.setSubTitle(self._subtitle)
        form = QFormLayout(self)
        self._form = form

        self.label_edit = QLineEdit(existing.get("label", ""))
        form.addRow(tr("Name:"), self.label_edit)

        self.type_combo = QComboBox()
        # Editable, and the device's own type is always present: a type never
        # seen must survive being edited rather than being replaced by the first entry.
        self.type_combo.setEditable(True)
        existing_type = (existing.get("type") or "").strip()
        types = vocabulary.device_type_choices(profile)
        if existing_type and existing_type not in types:
            types.insert(0, existing_type)
        populate_types(self.type_combo, types, remote=profile, labels={
            kind: translated(label, vocabulary.DEVICE_TYPE)
            for kind, label in self._types.items()})
        if existing.get("type") in self._types:
            index = self.type_combo.findData(existing["type"])
            if index >= 0:
                self.type_combo.setCurrentIndex(index)
        elif existing.get("id") and not existing_type:
            # A device with no type - from a remote whose files hold none (the 688
            # family) - shows none chosen, and keeps none until one is picked: the first
            # entry ("A/V switch") was shown, and saved without anyone choosing it.
            self.type_combo.setCurrentIndex(-1)
            self.type_combo.lineEdit().setPlaceholderText(translated(NOT_CHOSEN))
        form.addRow(tr("Type:"), self.type_combo)
        # kept, not shown: a device's own type stays in the combo and is saved as it was
        form.setRowVisible(self.type_combo, bool(self._types))

        self.mfr_edit   = QLineEdit(existing.get("mfr", ""))
        self.model_edit = QLineEdit(existing.get("model", ""))
        form.addRow(tr("Manufacturer:"), self.mfr_edit)
        form.addRow(tr("Model:"),        self.model_edit)

        self.id_edit = QLineEdit(existing.get("id", ""))
        self.id_edit.setReadOnly(True)
        self.id_edit.setPlaceholderText(tr("assigned automatically"))
        self.id_edit.setStyleSheet("color: gray;")
        self._existing_id = existing.get("id")
        # Internal identity: activities and devices reference each other by id, and
        # editing one silently breaks every reference to it. Shown, never editable.
        form.addRow(tr("Device ID:"), self.id_edit)
        form.setRowVisible(self.id_edit, False)      # nobody needs to see it

        # Where this device's commands are transmitted from: the remote's own front IR
        # LED, or a wireless RF blaster base. Set here rather than on the device list,
        # because it is a property of the device, not a shortcut.
        # Which output THIS device uses. Pairing a blaster is a remote-level thing and
        # lives on the Remote Settings tab, so this page is never a prerequisite for it.
        self.rf_combo = QComboBox()
        self._refresh_rf_options()
        form.addRow(tr("IR output:"), self.rf_combo)
        # Only a remote that drives RF blasters has more than one output to pick.
        form.setRowVisible(self.rf_combo, profile.can("rf_blaster"))

        form.addRow(sep())

        # Protocols belong to individual portable signals.  There is deliberately no
        # remote-specific codec or block picker here: the selected backend decides how to
        # reproduce each signal when the project is built.
        self._existing = existing
        self.proto_label = QLabel(self._protocol_text())
        self.proto_label.setWordWrap(True)
        self.proto_label.setStyleSheet("color: gray;")
        form.addRow(tr("Codes:"), self.proto_label)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        form.addRow(self.summary)
        form.setRowVisible(self.summary, False)

        # (Power command is now chosen on the Commands page)
        self._opened = (existing, self.label_edit.text(), self.mfr_edit.text(),
                        self.model_edit.text(), self.type_combo.currentIndex())

    def _protocol_text(self):
        """Summarise the portable signals without exposing a backend's encoding."""
        signals = (self._existing or {}).get("signals") or {}
        protocols = sorted({_protocol_name(signal.get("protocol"), self._existing)
                            for signal in signals.values()
                            if signal.get("kind") == "protocol"})
        waveforms = sum(signal.get("kind") == "waveform" for signal in signals.values())
        extender = sum(ir_signal.through_extender(signal) for signal in signals.values())
        opaque = sum(signal.get("kind") == "backend-opaque"
                     for signal in signals.values()) - extender
        parts = protocols
        if waveforms:
            parts.append(trn("{n} recorded waveform", "{n} recorded waveforms", waveforms))
        if opaque:
            parts.append(trn("{n} command in a Harmony 900 or 1100's own code",
                             "{n} commands in a Harmony 900 or 1100's own code",
                             opaque))
        if extender:
            parts.append(trn("{n} command through the wireless extender, which Afterglow cannot "
                             "send yet",
                             "{n} commands through the wireless extender, which Afterglow cannot "
                             "send yet",
                             extender))
        return ", ".join(parts) if parts else tr("Choose a device or learn a command.")


    def for_adding(self):
        """Adding: the name and type are the questions; the manufacturer and model came
        from the search, and an empty "Codes" line before a model is picked says
        nothing."""
        for widget in (self.mfr_edit, self.model_edit, self.proto_label):
            self._form.setRowVisible(widget, False)
        self.setSubTitle(self._subtitle)

    def show_summary(self, text):
        self.summary.setText(text)
        self._form.setRowVisible(self.summary, bool(text))

    def refresh_protocol(self):
        """Called after learning, so the label stops saying there is nothing yet."""
        self.proto_label.setText(self._protocol_text())

    def _refresh_rf_options(self):
        wanted = self.rf_combo.currentData() if self.rf_combo.count() else \
            rf_get(self.project or {}, self._existing_id)
        self.rf_combo.clear()
        for display, token in rf_options(self.project or {}):
            self.rf_combo.addItem(display, token)
        index = self.rf_combo.findData(wanted)
        self.rf_combo.setCurrentIndex(index if index >= 0 else 0)
        if not rf_receivers(self.project or {}):
            self.rf_combo.setToolTip(
                tr("No blaster is paired. Pair one on the Remote Settings tab, or import a "
                   "configuration that already has one."))

    def chosen_type(self) -> str:
        """The device's type: as chosen, on a remote that has types. A remote with none
        (a 5xx) shows no box, and its empty one must not erase the type the device or
        its catalogue entry has - which the 900 and the others use after Change Remote."""
        if self._types:
            if self.type_combo.currentIndex() < 0 and not self.type_combo.currentText().strip():
                return None                        # none chosen: none invented either
            return self.type_combo.currentData() or self.type_combo.currentText()
        return (self._existing or {}).get("type") or self.type_combo.currentText()

    def apply_template(self, t, keep_name: bool = False):
        """Called by DeviceWizard when SearchPage fires template_selected. `keep_name`:
        Change model in the editor, where the page says the device keeps its name - it
        was renamed to the new model's. A name typed by hand is kept in any case."""
        if t.get("label") and not keep_name and not self._name_typed():
            self.label_edit.setText(t["label"])
        if t.get("type") and t["type"] in self._types:
            index = self.type_combo.findData(t["type"])
            if index >= 0:
                self.type_combo.setCurrentIndex(index)
        if t.get("mfr"):   self.mfr_edit.setText(t["mfr"])
        if t.get("model"): self.model_edit.setText(t["model"])
        self._existing = t
        self.proto_label.setText(self._protocol_text())

    def _name_typed(self) -> bool:
        return self.label_edit.isModified() and bool(self.label_edit.text().strip())

    def forget_template(self, keep_name: bool = False):
        """The model picked is given up: the page as it opened, but for a name typed by
        hand. `keep_name`: as for apply_template."""
        self._existing, label, mfr, model, device_type = self._opened
        if not keep_name and not self._name_typed():
            self.label_edit.setText(label)
        self.mfr_edit.setText(mfr)
        self.model_edit.setText(model)
        self.type_combo.setCurrentIndex(device_type)
        self.proto_label.setText(self._protocol_text())
        self.show_summary("")
