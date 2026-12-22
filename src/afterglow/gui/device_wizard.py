"""Add and edit a device: search, import, learn commands."""

import copy
import json
import logging
from collections import Counter
from pathlib import Path

from ..qt.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFormLayout, QLineEdit, QComboBox,
    QCheckBox, QSpinBox, QTableWidget, QTableWidgetItem, QListWidget, QListWidgetItem,
    QMenu, QMessageBox, QAbstractItemView, QHeaderView, QWizardPage
)
from ..qt.QtCore import Qt, pyqtSignal
from ..qt.QtGui import QColor, QCursor

from . import background
from .ui_helpers import FilterCombo

from .. import problems, project_devices, remotes, vocabulary
from .rf_routing import rf_get, rf_options, rf_receivers
from .icons import populate as populate_types
from .device_inputs import DeviceInputsPage
from .device_screen import DeviceScreenPage
from .properties_editor import PropertiesEditor, PropertiesPage
from .keys_view import ASSIGNED, FREE, KeysViewChoice, RemoteKeys, legend
from .sections import SectionDialog, StepWizard
from .widgets import RemotePickerDialog, _SuggestBox, _new_id, bold, build_repo_index, sep
from . import log_style


class DeviceWizard(StepWizard):
    """Add a new device: find it, name it, done.

    Everything else - commands, power, inputs, timing - comes with the model, and is
    there to change under Edit. The wizard used to walk through every page the editor
    has, which put nine timing fields in front of someone who had only picked a TV.
    A device learned from its own remote has no model to bring commands, so for that
    one the Commands page follows.
    """

    def __init__(self, templates, parent=None, existing=None, project=None,
                 taken_ids=None, source_preferences=None):
        super().__init__("Add Device" if not existing else "Edit Device", parent)
        existing = _portable_if_possible(existing)
        self.project = project
        self._taken_ids = list(
            taken_ids if taken_ids is not None
            else [d.get("id") for d in (project or {}).get("devices", [])])
        self.result_spec  = None
        self._existing    = existing or {}
        self._loaded_tpl  = None          # shared across pages
        self._inputs      = list((existing or {}).get("inputs") or [])

        self.profile = remotes.for_project(project or {})
        self.page_search = SearchPage(
            templates, self._existing, source_preferences=source_preferences,
            remote=self.profile)
        self.page_identity = IdentityPage(self._existing, project=project)
        self.page_cmds     = CommandsPage(self._existing, remote=self.profile,
                                          others=(project or {}).get("devices"))
        self.page_inputs   = DeviceInputsPage(self._existing, self._command_names)
        self.page_timing   = TimingPage(self._existing,
                                        fields=self.profile.timing_fields,
                                        defaults=self.profile.timing_defaults)
        self.page_props    = PropertiesPage("device", self._existing.get("properties"),
                                    kind=self._existing.get("type"), remote=self.profile)

        # Finding and naming it, of the pages this remote's profile lists, and the
        # commands for a learned device. The others are still built and filled from the
        # model, so collecting from them hands back exactly what the model said.
        self._page_ids = {}
        for name, label in (("search", "Find it"), ("identity", "Name it"),
                            ("commands", "Learn its commands")):
            if name in self.profile.device_pages:
                self._page_ids[name] = self.add_step(label, self._pages()[name])
        # On the naming page the model's details are already settled; what it brings is
        # said in a line instead.
        self.page_identity.for_adding()
        self.page_search.search_type.currentIndexChanged.connect(self._learning_step)
        self._learning_step()

        # When a model is chosen on the search page, pre-fill the later pages
        self.page_search.template_selected.connect(self._on_template_selected)
        self.page_cmds.learned.connect(self._on_learned)

    def _learning_step(self, *_):
        """The commands step is listed only for a device being learned."""
        if "commands" in self._page_ids and "search" in self._page_ids:
            self.hide_step(self._page_ids["commands"],
                           self.page_search.search_type.currentData() != "learn")

    def nextId(self):
        """After naming the device: done, unless it is being learned."""
        if (self.currentId() == self._page_ids.get("identity")
                and self.page_search.search_type.currentData() != "learn"
                and "search" in self._page_ids):
            return -1
        return super().nextId()

    def _on_learned(self):
        """Refresh the summary after a portable waveform was learned."""
        self.page_identity.refresh_protocol()

    def _pages(self) -> dict:
        """Every page by the name a profile's `interface.device_pages` uses."""
        return {"search": self.page_search, "identity": self.page_identity,
                "commands": self.page_cmds, "inputs": self.page_inputs,
                "timing": self.page_timing, "advanced": self.page_props}

    def _command_names(self):
        return [row[0] for row in self.page_cmds.get_commands() if row and row[0]]

    def _on_template_selected(self, t):
        t = _portable_if_possible(t)
        self._loaded_tpl = t
        self._inputs = list(t.get("inputs") or [])
        self.page_inputs.load(t)
        # The type decides which properties are worth offering, so it has to reach the
        # Advanced page before the values do.
        self.page_props.set_kind(t.get("type"))
        if t.get("properties"):
            self.page_props.set_values(t["properties"])
        self.page_identity.apply_template(t)
        self.page_cmds.load_template(t)
        self.page_timing.load_template(t)
        # A model listed without codes, going on to be learned, comes with nothing.
        self.page_identity.show_summary(_summary(t) if t.get("commands") else "")

    def rf_token(self):
        """The IR output the user chose, applied by the caller once the id is known."""
        return self.page_identity.rf_combo.currentData()

    def accept(self):
        try:
            self.result_spec = self._collect()
        except ValueError as exc:
            _cannot_save(self, exc)
            return
        super().accept()

    def _collect(self):
        ident = self.page_identity
        cmds  = self.page_cmds
        tim   = self.page_timing
        template = self._loaded_tpl or {}
        # Everything the chosen library entry says, including the parts no widget here
        # shows: raw codes, numeric entry, states, per-command icons. See _carry.
        spec = _carry(template)
        command_rows = cmds.get_commands()
        spec.update({
            "schema":            "afterglow-project-device/1",
            "id":                ident.id_edit.text().strip() or _new_id(self._taken_ids),
            "label":             ident.label_edit.text().strip() or "Unnamed Device",
            "type":              ident.chosen_type(),
            "mfr":               ident.mfr_edit.text().strip(),
            "model":             ident.model_edit.text().strip(),
            **cmds.power_fields(),
            "properties":        self.page_props.values(),
            **tim.values(),
            "commands":          command_rows,
            # Tracks the template chosen on the search page, which is not necessarily
            # the one the spec was carried from if the user changed their mind.
            "inputs":            list(self._inputs or []),
        })
        if spec.get("type") is None:     # none chosen (chosen_type): none written
            spec.pop("type", None)
        self.page_inputs.apply(spec)
        spec["signals"] = cmds.updated_signals(command_rows)
        _attach_learned(spec, self._existing, cmds.learned_captures())
        _attach_copied(spec, cmds._copied_definitions)
        from .. import device_json, project_devices
        # a model from a library an older build saved may still carry typed text
        device_json.integer_parameters(spec)
        project_devices.validate(spec)
        return spec
def _summary(device: dict) -> str:
    """What a model brings with it, in a line: so adding a device says what it got
    without showing every page it came with."""
    parts = [f"{len(device.get('commands') or [])} commands"]
    if device.get("power_on_cmd") and device.get("power_off_cmd"):
        parts.append("power on and off")
    elif device.get("power_cmd") or device.get("power_on_cmd"):
        parts.append("a power toggle")
    inputs = device.get("inputs") or []
    cycle = (device.get("input_cycle") or {}).get("values") or []
    if inputs or cycle:
        parts.append(f"{len(inputs) or len(cycle)} inputs")
    return ("Comes with " + ", ".join(parts) + ". Any of it can be changed later "
            "with Edit.")


class SearchPage(QWizardPage):
    """Step 1 - search the device database by typing manufacturer then model."""
    template_selected = pyqtSignal(dict)

    def __init__(self, templates, existing, parent=None, source_preferences=None,
                 remote=None, replacing=False):
        super().__init__(parent)
        # Catalogues judge every command against the remote it will run on, so they
        # are opened for the project's remote rather than for whichever is default.
        self._profile = remote if remote is not None else remotes.default()
        if replacing:
            self.setTitle("Change model")
            self.setSubTitle(
                "Only for a device that was added as the wrong model. Picking another "
                "model replaces this device's commands, power, inputs and timing with "
                "that model's; its name stays, and activities go on using it.")
        else:
            self.setTitle("Find your device")
            self.setSubTitle(
                "Type the manufacturer, then pick the model. Its commands, power, "
                "inputs and timing come with it.")
        self._local_repo_index = build_repo_index(templates)
        self._repo_index = self._local_repo_index
        self._external_repo_indexes = {}
        self._online_catalogs = {}
        self._all_archive_models = {}
        self._matched_online_cats = []
        self._source_errors = {}
        self._matched_mfr = None
        # Next is gated on this. "Not listed" is the one source that needs no selection,
        # because it exists precisely for devices the database does not have.
        self._chosen = False
        self._archive = None
        self._archive_models = {}
        if source_preferences is None:
            from .source_settings import SourcePreferences
            source_preferences = SourcePreferences()
        self._sources = source_preferences

        self._shown_once = False
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # Search-by selector
        row = QHBoxLayout()
        row.addWidget(QLabel("Search by:"))
        self.search_type = QComboBox()
        # "All" first, and selected by default: someone adding a device knows the make
        # and model, not which catalogue happens to hold it. The individual sources stay
        # for narrowing a search that returns too much.
        self.search_type.addItem("All sources", "all")
        if self._sources.local_devices:
            self.search_type.addItem("Local devices - Device Model", "device")
        if self._sources.logitech_online:
            self.search_type.addItem(
                "Logitech Harmony database - Online", "logitech_online")
        if self._sources.flipper_irdb_online:
            self.search_type.addItem("Flipper-IRDB - Online", "flipper_irdb_online")
        if self._sources.irdb_online:
            self.search_type.addItem("IRDB - Online", "irdb_online")
        for number, repository in enumerate(self._sources.external_repositories):
            if repository.enabled:
                self.search_type.addItem(
                    f"Afterglow database - {repository.name}",
                    f"afterglow_external:{number}")
        # The third answer to "how do I find this device?" is that you cannot - it is
        # not in the library. Learning belongs here, next to the other two ways of
        # identifying a device, rather than as a separate button somewhere else.
        if self._profile.can("ir_learning"):
            self.search_type.addItem("Not listed - learn from its own remote", "learn")
        self.search_type.setFixedWidth(390)
        self.search_type.currentIndexChanged.connect(self._on_search_type_changed)
        row.addWidget(self.search_type)
        row.addStretch()
        layout.addLayout(row)

        # Clickable enabled sources chips layout (shown when in "All sources" mode)
        self._sources_chips_widget = QWidget()
        chips_layout = QHBoxLayout(self._sources_chips_widget)
        chips_layout.setContentsMargins(0, 0, 0, 0)
        chips_layout.setSpacing(6)
        chips_layout.addWidget(
            QLabel("Searching:")
        )
        for i in range(1, self.search_type.count()):
            data = self.search_type.itemData(i)
            text = self.search_type.itemText(i)
            if data != "learn":
                btn = QPushButton(text)
                btn.setFlat(True)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet(
                    "color: #1a73e8; font-weight: bold; border: none; padding: 0 4px;"
                )
                btn.clicked.connect(lambda _, index=i: self.search_type.setCurrentIndex(index))
                chips_layout.addWidget(btn)
        chips_layout.addStretch()
        layout.addWidget(self._sources_chips_widget)

        # Manufacturer
        self._mfr_label = bold("Manufacturer")
        layout.addWidget(self._mfr_label)
        self._mfr_box = _SuggestBox(
            "e.g. Samsung, Yamaha, Eurolan...",
            none_found="No manufacturer called \"{}\" in this source.")
        self._mfr_box.set_choices(sorted(self._repo_index.keys()))
        self._mfr_box.item_chosen.connect(self._on_mfr_chosen)
        self._mfr_box.edit.textChanged.connect(self._on_mfr_typed)
        layout.addWidget(self._mfr_box)

        # Model (hidden until a manufacturer is matched)
        self._model_section = QWidget()
        ml = QVBoxLayout(self._model_section)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(4)
        ml.addWidget(bold("Model"))
        # The catalogues list a model by its number: "Bravia" finds none of Sony's
        # 20,006, "XR80" finds the Bravia 8 II.
        self._model_box = _SuggestBox(
            "The model number, e.g. QE55S90D, HTR-5630...",
            none_found="No model number has \"{}\" in it. Models are listed by their "
                       "number, not a series name: it is on a label on the back of "
                       "the device, or on its box.")
        self._model_box.item_chosen.connect(self._on_model_chosen)
        self._model_box.edit.textChanged.connect(self._on_model_typed)
        ml.addWidget(self._model_box)
        self._model_section.setVisible(False)
        self._model_section_wanted = False
        layout.addWidget(self._model_section)

        # Confirmation label
        self._status_lbl = QLabel()
        self._status_lbl.setStyleSheet(log_style.text_colour("done", self._status_lbl))
        self._status_lbl.setVisible(False)
        layout.addWidget(self._status_lbl)

        # A catalogue model listed without any codes is still a make, model and type:
        # this takes it to learning instead of leaving the user with a refusal.
        self._learn_instead = None
        self._learn_instead_btn = QPushButton("Learn its commands")
        self._learn_instead_btn.clicked.connect(self._learn_listed_model)
        self._learn_instead_btn.setVisible(False)
        layout.addWidget(self._learn_instead_btn, 0, Qt.AlignmentFlag.AlignLeft)

        self._capabilities = QTableWidget(0, 3)
        self._capabilities.setHorizontalHeaderLabels(
            ["Command", "Source conversion", self._profile.model])
        self._capabilities.horizontalHeader().setStretchLastSection(True)
        self._capabilities.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._capabilities.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._capabilities.setMaximumHeight(180)
        self._capabilities.setVisible(False)
        layout.addWidget(self._capabilities)

        # Shown instead of the search boxes when the device is not in the library.
        self._learn_note = QLabel(
            "This device will be built from codes captured off its own remote.\n\n"
            "Click Next, name it, then use "
            "'Learn from remote...' on the Commands page: hold the "
            "original remote 5 to 10 cm (2 to 4 inches) from the front of the Harmony and "
            "press each key you want."
            "\n\nThe remote must be plugged in and connected.")
        self._learn_note.setWordWrap(True)
        self._learn_note.setVisible(False)
        layout.addWidget(self._learn_note)

        layout.addStretch()

        # Pre-fill when editing an existing device
        if existing.get("mfr"):
            self._mfr_box.setText(existing["mfr"])
            self._refresh_model_choices(existing["mfr"])
        if existing.get("model"):
            self._model_box.setText(existing["model"])
        self._on_search_type_changed()

    def showEvent(self, event):
        super().showEvent(event)
        if (not self._shown_once and self.search_type.currentData() == "all"
                and any(getattr(self._sources, key, False) for key in
                        ("logitech_online", "flipper_irdb_online", "irdb_online"))):
            self._shown_once = True
            self._on_search_type_changed()
        self._shown_once = True

    def _set_chosen(self, chosen):
        """Record whether a device is selected, and let the wizard re-check Next."""
        self._chosen = chosen
        self.completeChanged.emit()

    def isComplete(self):
        """Next is only offered once there is something to carry to the next page.

        Every source but "Not listed" produces a device by selection, and going on
        without one lands on a details page with nothing filled in - not an error the
        wizard can report, just an empty form the user has to work out. "Not listed" is
        exempt: it exists for devices no source has.
        """
        if self.search_type.currentData() == "learn":
            return True
        return self._chosen

    def _archive_mode(self):
        return self.search_type.currentData() in {
            "logitech_online", "flipper_irdb_online", "irdb_online"}

    def _external_mode(self):
        return str(self.search_type.currentData()).startswith("afterglow_external:")

    def _on_search_type_changed(self):
        mode = self.search_type.currentData()
        learning = mode == "learn"
        archive = self._archive_mode()
        self._sources_chips_widget.setVisible(mode == "all")
        self._mfr_label.setVisible(not learning)
        self._mfr_box.setVisible(not learning)
        self._model_section.setVisible(not learning and self._model_section_wanted)
        self._learn_note.setVisible(learning)
        self._status_lbl.setVisible(False)
        self._learn_instead_btn.setVisible(False)
        self._capabilities.setVisible(False)
        self._set_chosen(False)
        if archive:
            self._archive = None
            self._open_archive()
        elif self._external_mode():
            self._archive = None
            if mode not in self._external_repo_indexes:
                from ..afterglow_sources import sync_repository
                from .widgets import load_repo_templates
                number = int(mode.partition(":")[2])
                repository = self._sources.external_repositories[number]
                try:
                    templates = background.call(
                        self, "Fetching the device library...",
                        lambda: load_repo_templates(sync_repository(repository)))
                    self._external_repo_indexes[mode] = build_repo_index(templates)
                except Exception as exc:          # anything at all is said, not swallowed
                    self._external_repo_indexes[mode] = {}
                    self._source_errors[mode] = _said(exc)
            self._repo_index = self._external_repo_indexes.get(mode, {})
            self._mfr_box.set_choices(sorted(self._repo_index))
            self._model_section_wanted = False
            self._model_section.setVisible(False)
            if mode in self._source_errors:
                self._status_lbl.setText(self._source_errors[mode])
                self._status_lbl.setStyleSheet(log_style.text_colour("error", self._status_lbl))
                self._status_lbl.setVisible(True)
            else:
                self._refresh_model_choices(self._mfr_box.text())
        elif mode == "all":
            self._archive = None
            self._repo_index = self._merged_repo_index()
            self._mfr_box.set_choices(sorted(self._repo_index.keys()))
            self._refresh_model_choices(self._mfr_box.text())
            if self._source_errors:            # a source that failed is said, not dropped
                self._status_lbl.setText(" ".join(dict.fromkeys(self._source_errors.values())))
                self._status_lbl.setStyleSheet(
                    log_style.text_colour("error", self._status_lbl))
                self._status_lbl.setVisible(True)
        elif not learning:
            self._archive = None
            self._repo_index = self._local_repo_index
            self._mfr_box.set_choices(sorted(self._repo_index.keys()))
            self._refresh_model_choices(self._mfr_box.text())

    def _open_online_catalogs(self):
        """Ensure enabled online catalogues are lazily initialized for 'All sources'."""
        from ..corpus_provider import online_logitech_catalog
        from ..public_ir_sources import FlipperIrdbCatalog, IrdbCatalog

        openers = {
            "logitech_online": lambda: online_logitech_catalog(
                remote_id=self._profile.id),
            "flipper_irdb_online": lambda: FlipperIrdbCatalog(remote_id=self._profile.id),
            "irdb_online": lambda: IrdbCatalog(remote_id=self._profile.id),
        }
        for mode_key, opener in openers.items():
            if getattr(self._sources, mode_key, False) and mode_key not in self._online_catalogs:
                def open_and_list(opener=opener):
                    catalog = opener()
                    catalog.manufacturers(limit=1)      # its index, fetched here
                    return catalog
                try:
                    self._online_catalogs[mode_key] = background.call(
                        self, "Opening the online device catalogues...", open_and_list)
                except Exception as exc:
                    self._source_errors[mode_key] = _said(exc)

    def _merged_repo_index(self) -> dict:
        """Every catalogue at once, with local library taking precedence."""
        merged: dict = {}
        for manufacturer, templates in self._local_repo_index.items():
            merged[manufacturer] = list(templates)
        for index in self._external_repo_indexes.values():
            for manufacturer, templates in index.items():
                have = merged.setdefault(manufacturer, [])
                known = {str(t.get("model", "")).casefold() for t in have}
                have.extend(t for t in templates
                            if str(t.get("model", "")).casefold() not in known)

        # Only once the page is on screen: the editor builds this page for every Edit
        # and Duplicate, where it is the Change model section few open, and opening the
        # catalogues downloads their indexes - a wait on every edit, and an error
        # offline, for a page nobody looked at. showEvent opens them on first sight.
        if self.isVisible():
            self._open_online_catalogs()
        for mode_key, cat in self._online_catalogs.items():
            try:
                for entry in cat.manufacturers(limit=100_000):
                    merged.setdefault(entry.name, [])
            except Exception as exc:
                self._source_errors[mode_key] = _said(exc)
        return merged

    def _on_mfr_typed(self, text):
        self._refresh_model_choices(text)

    def _on_mfr_chosen(self, mfr):
        self._refresh_model_choices(mfr)

    def _on_model_typed(self, text):
        mode = self.search_type.currentData()
        if mode == "all" and self._matched_online_cats:
            offline_choices = [t.get("model", "?") for t in self._repo_index.get(self._matched_mfr, [])] if self._matched_mfr in self._repo_index else []
            if not self._matched_mfr or len(text.strip()) < 2:
                self._all_archive_models = {}
                self._model_box.set_choices(offline_choices)
                return

            names = {}
            all_choices = list(offline_choices)
            # More dominant sources (local library, external repos) take precedence.
            # Duplicates from less dominant (online) sources are omitted.
            seen_models = {c.casefold() for c in offline_choices}

            for matched_mfr, cat in self._matched_online_cats:
                try:
                    models = cat.models(matched_mfr, text, limit=300)
                except (LookupError, OSError, ValueError):
                    continue
                unique_models = [m for m in models if m.name.casefold() not in seen_models]
                repeated = Counter(m.name for m in unique_models)
                for model in unique_models:
                    display = base = model.name
                    if repeated[model.name] > 1:
                        display = base = f"{model.name} - catalogue {model.global_device_id}"
                    number = 2
                    while display in names or display in all_choices:
                        display, number = f"{base} ({number})", number + 1
                    names[display] = (model, cat)
                    all_choices.append(display)
                    seen_models.add(model.name.casefold())

            self._all_archive_models = names
            self._model_box.set_choices(all_choices)
            return

        if not self._archive_mode() or not self._archive:
            return
        if not self._matched_mfr or len(text.strip()) < 2:
            self._archive_models = {}
            self._model_box.set_choices([])
            return
        try:
            models = self._archive.models(self._matched_mfr, text, limit=300)
        except (LookupError, OSError, ValueError) as exc:
            logging.getLogger(__name__).warning("models of %s: %s", self._matched_mfr, exc)
            self._status_lbl.setText(_said(exc))
            self._status_lbl.setStyleSheet(log_style.text_colour("error", self._status_lbl))
            self._status_lbl.setVisible(True)
            return
        repeated = Counter(model.name for model in models)
        names = {}
        for model in models:
            display = base = model.name
            if repeated[model.name] > 1:
                display = base = f"{model.name} - catalogue {model.global_device_id}"
            number = 2
            while display in names:
                display, number = f"{base} ({number})", number + 1
            names[display] = model
        self._archive_models = names
        self._model_box.set_choices(list(names))

    def _refresh_model_choices(self, mfr):
        mode = self.search_type.currentData()
        if mode == "all":
            matched = next(
                (k for k in self._repo_index if k.lower() == mfr.strip().lower()), None)
            self._matched_online_cats = []
            for mode_key, cat in self._online_catalogs.items():
                try:
                    m_obj = cat.manufacturer(mfr)
                except LookupError:
                    continue
                try:
                    background.call(self, f"Fetching {m_obj.name}'s devices...",
                                    lambda cat=cat, name=m_obj.name:
                                    cat.models(name, limit=1))
                except Exception as exc:
                    self._source_errors[mode_key] = _said(exc)
                    continue
                self._matched_online_cats.append((m_obj.name, cat))

            if not matched and not self._matched_online_cats:
                self._model_section_wanted = False
                self._model_section.setVisible(False)
                return

            if matched != self._matched_mfr:
                self._model_box.setText("")
            self._matched_mfr = matched or (self._matched_online_cats[0][0] if self._matched_online_cats else "")

            offline_choices = [t.get("model", "?") for t in self._repo_index.get(matched, [])] if matched else []
            self._all_archive_models = {}
            self._model_box.set_choices(offline_choices)
            self._model_section_wanted = True
            self._model_section.setVisible(True)
            return

        if self._archive_mode():
            if not self._archive:
                self._model_section_wanted = False
                self._model_section.setVisible(False)
                return
            try:
                matched = self._archive.manufacturer(mfr).name
                background.call(self, f"Fetching {matched}'s devices...",
                                lambda: self._archive.models(matched, limit=1))
            except LookupError:
                self._model_section_wanted = False
                self._model_section.setVisible(False)
                return
            except Exception as exc:
                logging.getLogger(__name__).warning("devices of %s: %s", mfr, exc)
                self._status_lbl.setText(_said(exc))
                self._status_lbl.setStyleSheet(log_style.text_colour("error", self._status_lbl))
                self._status_lbl.setVisible(True)
                self._model_section_wanted = False
                self._model_section.setVisible(False)
                return
            self._matched_mfr = matched
            self._archive_models = {}
            self._model_box.set_choices([])
            self._model_box.setText("")
            self._model_section_wanted = True
            self._model_section.setVisible(True)
            return
        matched = next(
            (k for k in self._repo_index if k.lower() == mfr.strip().lower()), None)
        if not matched:
            self._model_section_wanted = False
            self._model_section.setVisible(False)
            return
        if matched != self._matched_mfr:
            self._model_box.setText("")
        self._matched_mfr = matched
        tmpls = self._repo_index[matched]
        choices = [t.get("model", "?") for t in tmpls]
        self._model_box.set_choices(choices)
        self._model_section_wanted = True
        self._model_section.setVisible(True)

    def _on_model_chosen(self, model_str):
        if not self._matched_mfr:
            return
        if self.search_type.currentData() == "all":
            if model_str in self._all_archive_models:
                model, cat = self._all_archive_models[model_str]
                self._select_archive_model(model, catalog=cat)
                return
            for t in self._repo_index.get(self._matched_mfr, []):
                if t.get("model", "").lower() == model_str.lower():
                    self._fire(t); return
                if model_str in t.get("remote_models", []):
                    self._fire(t); return
            return

        if self._archive_mode():
            model = self._archive_models.get(model_str)
            if model is not None:
                self._select_archive_model(model)
            return
        for t in self._repo_index.get(self._matched_mfr, []):
            if t.get("model", "").lower() == model_str.lower():
                self._fire(t); return
            if model_str in t.get("remote_models", []):
                self._fire(t); return

    def _open_archive(self):
        if not self._archive_mode():
            return
        mode = self.search_type.currentData()
        try:
            from ..corpus_provider import online_logitech_catalog
            from ..public_ir_sources import FlipperIrdbCatalog, IrdbCatalog

            openers = {
                "logitech_online": lambda: online_logitech_catalog(
                    remote_id=self._profile.id),
                "flipper_irdb_online": lambda: FlipperIrdbCatalog(
                    remote_id=self._profile.id),
                "irdb_online": lambda: IrdbCatalog(remote_id=self._profile.id),
            }
            def open_and_list():
                catalog = openers[mode]()
                return catalog, catalog.manufacturers(limit=100_000)
            self._archive, manufacturers = background.call(
                self, "Opening the online device catalogue...", open_and_list)
        except Exception as exc:
            self._archive = None
            logging.getLogger(__name__).warning("opening the IR database: %s", exc)
            message = _said(exc)
            self._status_lbl.setText(message)
            self._status_lbl.setStyleSheet(log_style.text_colour("error", self._status_lbl))
            self._status_lbl.setVisible(True)
            self._mfr_box.set_choices([])
            return
        self._mfr_box.set_choices([entry.name for entry in manufacturers])
        self._matched_mfr = None
        self._model_section_wanted = False
        self._model_section.setVisible(False)

    def _select_archive_model(self, model, catalog=None):
        from ..corpus_provider import NoCodes
        cat = catalog or self._archive
        if not cat:
            return
        try:
            result = background.call(self, f"Fetching {model.name}'s commands...",
                                     lambda: cat.materialize(model))
            from .. import device_json
            template = device_json.to_project_device(result["template"], device_id="")
        except NoCodes as exc:
            self._offer_learning(model, exc.device)
            return
        except Exception as exc:
            logging.getLogger(__name__).warning("using %s: %s", model, exc)
            self._status_lbl.setText(_said(exc, "use_model"))
            self._status_lbl.setStyleSheet(log_style.text_colour("error", self._status_lbl))
            self._status_lbl.setVisible(True)
            self._capabilities.setVisible(False)
            return
        template["_template_name"] = model.name
        self._show_capabilities(result)
        counts = result["counts"]
        self._status_lbl.setText(
            f"SUCCESS: {project_devices.make_and_model(model.manufacturer, model.name)}: {counts['supported']} of "
            f"{counts['source']} commands are faithful on {self._profile.model} - click Next")
        self._status_lbl.setStyleSheet(log_style.text_colour("done", self._status_lbl))
        self._status_lbl.setVisible(True)
        self._set_chosen(True)
        self.template_selected.emit(template)

    def _offer_learning(self, model, device):
        """A model the database lists without codes: learn them, or pick another."""
        name = project_devices.make_and_model(model.manufacturer, model.name)
        learnable = self.search_type.findData("learn") >= 0
        self._status_lbl.setText(
            f"{name} is in this database without any codes. "
            + ("Click 'Learn its commands' to add it and learn them from its own "
               "remote, or choose another model." if learnable
               else "Choose another model."))
        self._status_lbl.setStyleSheet(log_style.text_colour("error", self._status_lbl))
        self._status_lbl.setWordWrap(True)
        self._status_lbl.setVisible(True)
        self._capabilities.setVisible(False)
        self._learn_instead = dict(device, _template_name=model.name)
        self._learn_instead_btn.setVisible(learnable)

    def _learn_listed_model(self):
        """Go on as "Not listed - learn", keeping the listed make, model and type."""
        device = self._learn_instead
        if device is None:
            return
        self.search_type.setCurrentIndex(self.search_type.findData("learn"))
        self.template_selected.emit(device)

    def _show_capabilities(self, result):
        rows = result["commands"]
        self._capabilities.setRowCount(len(rows))
        for row, command in enumerate(rows):
            values = (
                command["name"],
                command["classification"],
                command["reason"],
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 2 and not command["supported"]:
                    item.setToolTip("Excluded from the materialized device")
                self._capabilities.setItem(row, column, item)
        self._capabilities.resizeColumnsToContents()
        self._capabilities.horizontalHeader().setStretchLastSection(True)
        self._capabilities.setVisible(True)

    def _fire(self, t):
        name = t.get("_template_name") or t.get("label", "?")
        ncmds = len(t.get("commands", []))
        self._status_lbl.setText(f"SUCCESS: {name} ({ncmds} commands) - click Next to continue")
        self._status_lbl.setStyleSheet(log_style.text_colour("done", self._status_lbl))
        self._status_lbl.setVisible(True)
        self._capabilities.setVisible(False)
        self._set_chosen(True)
        self.template_selected.emit(t)
def _protocol_name(protocol, device) -> str:
    """A protocol as a person reads it: a protocol carried from Logitech's database by
    the name Logitech gave it ("NEC1 (Logitech database)"), not its identifier
    "logitech-476-379492f53de8", which said nothing on the Device page."""
    protocol = protocol or ""
    definition = ((device or {}).get("portable_protocol_definitions") or {}).get(protocol)
    if protocol.startswith("structural-"):
        return _read_from_remote(protocol, definition, device)
    if protocol.startswith("irp-") and (definition or {}).get("name"):
        return definition["name"]                    # a typed or Flipper code: "Sony20 (IRP)"
    if not protocol.startswith("logitech-"):
        return protocol
    name = ((definition or {}).get("provenance") or {}).get("source_name")
    return f"{name} (Logitech database)" if name else "Logitech database"


def _read_from_remote(protocol, definition, device) -> str:
    """Codes a 900 or 1100 import read off the remote's own config: their protocol is
    rebuilt from the timings ("structural-a0bd3b0376bc"), which said nothing on the
    Device page. Named after the protocol every one of them renders back as ("NEC1 (read
    from the remote)"), or by their carrier when not all of them are one Afterglow knows."""
    from .. import ir_protocol, ir_recognise, ir_signal
    try:
        spec = ir_protocol.Protocol(definition or {})
        carrier = spec.carrier_hz
    except (ValueError, TypeError, KeyError):
        return "Read from the remote"
    names = set()
    catalog = ir_protocol.catalog()
    for signal in ((device or {}).get("signals") or {}).values():
        if signal.get("protocol") != protocol:
            continue
        try:
            press, _state = spec.transmission(signal.get("parameters") or {}, "press",
                                              sequence=signal.get("transmission"))
            known = ir_recognise.recognise(ir_signal.waveform(press, carrier_hz=carrier))
        except (ValueError, TypeError, KeyError):
            known = None
        if known is None:
            names = set()
            break
        names.add((catalog.get(known["protocol"]) or {}).get("name") or known["protocol"])
    if names:
        return " / ".join(sorted(names)) + " (read from the remote)"
    return f"Read from the remote ({round(carrier / 1000)} kHz)" if carrier else \
        "Read from the remote"


# what the Type box shows for a device that has none
NOT_CHOSEN = "(not chosen)"


class IdentityPage(QWizardPage):
    """Step 2 - label, device type, manufacturer, model, codec and power command.
    Pre-filled by SearchPage when a template is selected; all fields stay editable.
    """

    def __init__(self, existing, parent=None, project=None):
        super().__init__(parent)
        self.project = project
        profile = remotes.for_project(project or {})
        self._types = profile.device_types
        self.setTitle("Device")
        # A remote with no device types (a 5xx) draws no icon and has no type to choose;
        # one with types but no pictures of them (the 650, the 700) has a type, no icon.
        self._subtitle = ("The name the remote shows for this device"
                          + (", and its icon." if self._types and profile.draws_type_icons
                             else "."))
        self.setSubTitle(self._subtitle)
        form = QFormLayout(self)
        self._form = form

        self.label_edit = QLineEdit(existing.get("label", ""))
        form.addRow("Name:", self.label_edit)

        self.type_combo = QComboBox()
        # Editable, and the device's own type is always present: a type never
        # seen must survive being edited rather than being replaced by the first entry.
        self.type_combo.setEditable(True)
        existing_type = (existing.get("type") or "").strip()
        types = vocabulary.device_type_choices(profile)
        if existing_type and existing_type not in types:
            types.insert(0, existing_type)
        populate_types(self.type_combo, types, labels=self._types, remote=profile)
        if existing.get("type") in self._types:
            index = self.type_combo.findData(existing["type"])
            if index >= 0:
                self.type_combo.setCurrentIndex(index)
        elif existing.get("id") and not existing_type:
            # A device with no type - from a remote whose files hold none (the 688
            # family) - shows none chosen, and keeps none until one is picked: the first
            # entry ("A/V switch") was shown, and saved without anyone choosing it.
            self.type_combo.setCurrentIndex(-1)
            self.type_combo.lineEdit().setPlaceholderText(NOT_CHOSEN)
        form.addRow("Type:", self.type_combo)
        # kept, not shown: a device's own type stays in the combo and is saved as it was
        form.setRowVisible(self.type_combo, bool(self._types))

        self.mfr_edit   = QLineEdit(existing.get("mfr", ""))
        self.model_edit = QLineEdit(existing.get("model", ""))
        form.addRow("Manufacturer:", self.mfr_edit)
        form.addRow("Model:",        self.model_edit)

        self.id_edit = QLineEdit(existing.get("id", ""))
        self.id_edit.setReadOnly(True)
        self.id_edit.setPlaceholderText("assigned automatically")
        self.id_edit.setStyleSheet("color: gray;")
        self._existing_id = existing.get("id")
        # Internal identity: activities and devices reference each other by id, and
        # editing one silently breaks every reference to it. Shown, never editable.
        form.addRow("Device ID:", self.id_edit)
        form.setRowVisible(self.id_edit, False)      # nobody needs to see it

        # Where this device's commands are transmitted from: the remote's own front IR
        # LED, or a wireless RF blaster base. Set here rather than on the device list,
        # because it is a property of the device, not a shortcut.
        # Which output THIS device uses. Pairing a blaster is a remote-level thing and
        # lives on the Remote Settings tab, so this page is never a prerequisite for it.
        self.rf_combo = QComboBox()
        self._refresh_rf_options()
        form.addRow("IR output:", self.rf_combo)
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
        form.addRow("Codes:", self.proto_label)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        form.addRow(self.summary)
        form.setRowVisible(self.summary, False)

        # (Power command is now chosen on the Commands page)

    def _protocol_text(self):
        """Summarise the portable signals without exposing a backend's encoding."""
        signals = (self._existing or {}).get("signals") or {}
        protocols = sorted({_protocol_name(signal.get("protocol"), self._existing)
                            for signal in signals.values()
                            if signal.get("kind") == "protocol"})
        waveforms = sum(signal.get("kind") == "waveform" for signal in signals.values())
        opaque = sum(signal.get("kind") == "backend-opaque" for signal in signals.values())
        parts = protocols
        if waveforms:
            parts.append(f"{waveforms} recorded waveform(s)")
        if opaque:
            parts.append(f"{opaque} command(s) in a Harmony 900 or 1100's own code")
        return ", ".join(parts) if parts else "Choose a device or learn a command."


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
                "No blaster is paired. Pair one on the Remote Settings tab, or import "
                "a configuration that already has one.")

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
        was renamed to the new model's."""
        if t.get("label") and not keep_name:
            self.label_edit.setText(t["label"])
        if t.get("type") and t["type"] in self._types:
            index = self.type_combo.findData(t["type"])
            if index >= 0:
                self.type_combo.setCurrentIndex(index)
        if t.get("mfr"):   self.mfr_edit.setText(t["mfr"])
        if t.get("model"): self.model_edit.setText(t["model"])
        self._existing = t
        self.proto_label.setText(self._protocol_text())
# A space this long ends a frame; shorter ones are bits. ir_recognise splits at the same.
FRAME_GAP_US = 10000


def _capture_frames(pulses: list[int]) -> list[list[int]]:
    """A capture's frames, each with the space that ends it."""
    out, current = [], []
    for pulse in pulses:
        current.append(pulse)
        if pulse < 0 and -pulse >= FRAME_GAP_US:
            out.append(current)
            current = []
    if current:
        out.append(current)
    return out


def common_capture(first: dict, second: dict, *, share: float = 0.2,
                   slack_us: int = 150) -> dict | None:
    """What two learned captures of one key agree on, or None when they are not the
    same code. A key sends its frame again for as long as it is held, so two presses
    carry a different number of frames - a tester's One learned one key as three frames,
    then two. They agree when the carrier is within 5%, the first frames match - as
    many marks and spaces, each within ``share`` of the other or ``slack_us`` - and so
    do the later frames both have, up to the first that does not (a key let go mid
    frame). The frames they agree on are kept, so a tap sends what a tap sent. The
    space that ends a frame is left out: it is padding, or how long the key was held."""
    carriers = first.get("carrier_hz") or 0, second.get("carrier_hz") or 0
    if max(carriers) and abs(carriers[0] - carriers[1]) > 0.05 * max(carriers):
        return None

    def body(frame):
        return frame[:-1] if frame and frame[-1] < 0 and -frame[-1] >= FRAME_GAP_US \
            else frame

    def same(x, y):
        x, y = body(x), body(y)
        return bool(x) and len(x) == len(y) and all(
            abs(abs(p) - abs(q)) <= max(slack_us, share * max(abs(p), abs(q)))
            for p, q in zip(x, y))
    a = _capture_frames(list(first.get("pulses_us") or []))
    b = _capture_frames(list(second.get("pulses_us") or []))
    kept = []
    for x, y in zip(a, b):
        if not same(x, y):
            break
        kept.append(x)
    if not kept:
        return None
    return dict(first, pulses_us=[pulse for frame in kept for pulse in frame])


def learned_signal(capture: dict, library=None) -> dict:
    """What a learned key is kept as: the protocol command when a protocol Afterglow
    knows renders the capture back - a code then repeats while the key is held, as the
    protocol does - and the recording itself when none does."""
    from .. import ir_recognise
    return ir_recognise.recognise(capture, library) or capture


def same_capture(first: dict, second: dict, **tolerance) -> bool:
    """Whether two learned captures are the same code; see ``common_capture``."""
    return common_capture(first, second, **tolerance) is not None


def _cannot_save(parent, problem) -> None:
    """Say why a device was not saved. Save used to do nothing at all: the reason went
    only to the log. One the person can put right (problems.Problem) is said as it is;
    anything else is said by problems.explain, with the report offered for a fault."""
    if isinstance(problem, problems.Problem):
        logging.getLogger(__name__).info("device not saved: %s", problem)
        QMessageBox.warning(parent, "The device was not saved", str(problem))
        return
    from .problem_box import report
    report(parent, "The device was not saved", problem, "device")


# Where a command row keeps the name it was loaded with (CommandsPage.renames).
ORIGINAL_NAME = Qt.ItemDataRole.UserRole + 1
# Where a command row keeps the key of its code in CommandsPage._signals. A code is the
# row's, not the name's: looked up by name, a rename onto a name a removed or renamed
# row had took that row's code, and a code learned under one name was lost when the
# row was renamed.
CODE_KEY = Qt.ItemDataRole.UserRole + 2
# A command row's own number, which the power choices hold: a name they held was renamed
# again on every refresh, so a chain of renames moved power onto the wrong command.
ROW_ID = Qt.ItemDataRole.UserRole + 3
# a command the project's remote cannot send, which a build leaves out
UNSENDABLE_COLOUR = "#b03a2e"


class CommandsPage(QWizardPage):
    learned = pyqtSignal()

    def __init__(self, existing, parent=None, remote=None, others=None):
        super().__init__(parent)
        self._remote = remote
        # The project's other devices, whose commands can be copied in: a command a
        # model's database entry lacks is often in another model's of the same make.
        self._others = [device for device in others or []
                        if device.get("id") != (existing or {}).get("id")]
        # Which commands already carry a captured code. For those the address and
        # command columns are not merely unused - `builder.devices.code_for` returns
        # the stored code and never looks at them - so showing them as editable 00s
        # invited people to type values that could not possibly do anything.
        self._signals = dict((existing or {}).get("signals") or {})
        self._learned = {}                  # code key -> a code brought in here
        self._next_key = 0
        self._copied_definitions: dict = {}
        self._definitions = dict((existing or {}).get("portable_protocol_definitions")
                                 or {})
        self.setTitle("Commands")
        # Where the device's own page is arranged: its Screen page, or - on a remote
        # with none (the 600, 650, 665 and 700) - this list, whose labels it shows in
        # order. Both texts named a Screen page those remotes do not have.
        self._screen_page = remote is None or "screen" in remote.device_pages
        self.setSubTitle(
            "What the device can be told to do. Put a command on one of the remote's "
            "own keys in the picture, or in the Key column of the list. "
            + ("Which commands get a button on the device's page of the screen, and in "
               "what order, is on the Screen page." if self._screen_page else
               "The device's page of the screen shows the commands that have an "
               "on-screen label, in the order of the list."))
        layout = QVBoxLayout(self)

        # - Power commands ----------------------------------------------
        # Three fields, because devices genuinely differ. A discrete pair (separate On
        # and Off codes) is what lets an activity turn a television on without turning
        # an already-on one off; a toggle is one code that flips it. Some devices have
        # only one of a pair - a stereo with a dedicated standby key. Collapsing all of
        # this to a single "power command" silently threw the other half away.
        # Its own widget, so the editor can show it with the inputs, where people look
        # for how a device is switched on; adding a learned device keeps it here.
        self.power_box = QWidget()
        pwr_form = QFormLayout(self.power_box)
        pwr_form.setContentsMargins(0, 0, 0, 0)
        # Filterable: these list every command the device has, which for a television
        # is sixty-five entries and a popup taller than the screen.
        self.pwr_on_combo = FilterCombo()
        self.pwr_off_combo = FilterCombo()
        self.pwr_combo = FilterCombo()               # the toggle
        for label, combo in (("Power on:", self.pwr_on_combo),
                             ("Power off:", self.pwr_off_combo),
                             ("Power toggle:", self.pwr_combo)):
            combo.addItem("(none)", None)
            combo.setMinimumWidth(220)
            pwr_form.addRow(label, combo)
        layout.addWidget(self.power_box)

        # - Toolbar ------------------------------------------------------
        btn_row = QHBoxLayout()
        self.add_btn    = QPushButton("Add Command")
        self.remove_btn = QPushButton("Remove")
        self.learn_btn  = QPushButton("Learn from remote...")
        self.learn_btn.setToolTip(
            "Point the original remote at the Harmony and press a key. Needs "
            "libconcord and a connected remote.")
        self.copy_btn = QPushButton("Copy from...")   # the long name pushed Picture/List off the page
        self.copy_btn.setToolTip("Bring in a command another device in this project has, "
                                 "with its code")
        self.copy_btn.setVisible(bool(self._others))
        self.copy_btn.clicked.connect(self._copy_command)
        # A code written down, or a Flipper remote file: any device, any remote, no
        # remote to learn from needed.
        self.code_btn = QPushButton("Add a code")
        self.code_btn.setToolTip("Type a code in any protocol, or bring in the commands "
                                 "of a Flipper .ir file")
        code_menu = QMenu(self.code_btn)
        code_menu.addAction("Type a code...", self._type_code)
        code_menu.addAction("From a Flipper .ir file...", self._flipper_file)
        self.code_btn.setMenu(code_menu)
        for b in (self.add_btn, self.copy_btn, self.remove_btn, self.learn_btn,
                  self.code_btn):
            btn_row.addWidget(b)
        # Only where Afterglow can learn on this remote: the button stood on the One,
        # which has no learning yet, and answered every press with "unknown error".
        self.learn_btn.setVisible(remote is None or remote.can("ir_learning"))
        btn_row.addStretch()
        # The address and command bytes mean something only to someone typing in a
        # code by hand; for everyone else they were two columns of "captured".
        # Under the table it shows the columns of (see below): in the toolbar it pushed
        # Picture/List off the editor once Add a code joined it.
        self.show_codes = QCheckBox("Show codes")
        self.show_codes.toggled.connect(self._show_code_columns)
        self.view_choice = KeysViewChoice()
        btn_row.addWidget(self.view_choice)
        layout.addLayout(btn_row)

        # The picture: the remote, its keys tinted by whether a command is on them,
        # and the commands on no key beside it.
        self.picture = QWidget()
        picture = QHBoxLayout(self.picture)
        picture.setContentsMargins(0, 0, 0, 0)
        self.keys_view = RemoteKeys(remote)
        self.keys_view.key_clicked.connect(self._key_clicked)
        picture.addWidget(self.keys_view, 3)
        side = QVBoxLayout()
        side.addWidget(QLabel("<b>On no key</b>"))
        self.unplaced = QListWidget()
        self.unplaced.setToolTip("Pick one, then click a key to put it there.")
        side.addWidget(self.unplaced, 1)
        hint = QLabel("Pick a command here, then click a key to put it there. Click a "
                      "key on its own to change or clear it. Hover over a key to see "
                      "what it sends.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        side.addWidget(hint)
        side.addWidget(legend([(ASSIGNED, "Sends a command"), (FREE, "Nothing")]))
        picture.addLayout(side, 2)
        layout.addWidget(self.picture, 1)

        # - Command table (col 4 = clickable hard-key button) --------------
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Name", "On screen as", "Address (hex)", "Command (hex)", "Key"])
        self.table.horizontalHeaderItem(1).setToolTip(
            ("The text a button for the command shows on the remote's screen. Until the "
             "device's page is arranged on the Screen page, a command left empty here "
             "has no button; it still works on a key and in activities.")
            if self._screen_page else
            ("The text a button for the command shows on the device's page of the "
             "remote's screen, in the order of this list. A command left empty here has "
             "no button; it still works on a key and in activities."))
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        # Only cols 0-3 are text-editable; col 4 is opened via cell click
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked |
                                   QAbstractItemView.EditTrigger.SelectedClicked)
        self.table.cellClicked.connect(self._on_cell_clicked)
        self.table.itemChanged.connect(self._name_edited)
        layout.addWidget(self.table)
        layout.addWidget(self.show_codes)
        self._show_code_columns(False)
        self.view_choice.changed.connect(self._show_picture)

        # Duplicate warning label
        self._dup_lbl = QLabel()
        self._dup_lbl.setStyleSheet("color: orange;")
        self._dup_lbl.setVisible(False)
        layout.addWidget(self._dup_lbl)

        # Load existing commands
        for cmd in existing.get("commands", []):
            self._add_row(*self._with_signal_fields(cmd))
        # the names the device came with: one no row has any more was removed
        self._loaded_names = [str(cmd[0]) for cmd in existing.get("commands", []) if cmd]
        self._refresh_pwr_combo(existing.get("power_cmd"),
                                on=existing.get("power_on_cmd"),
                                off=existing.get("power_off_cmd"))

        self.add_btn.clicked.connect(self._add_empty)
        self.remove_btn.clicked.connect(self._remove_selected)
        self.learn_btn.clicked.connect(self._learn_command)
        self._show_picture(self.view_choice.is_picture())

    # - The picture --------------------------------------------------
    def _show_picture(self, picture):
        """The picture or the table. Adding, removing and the codes are the table's."""
        self.picture.setVisible(picture)
        for widget in (self.table, self.add_btn, self.remove_btn, self.show_codes):
            widget.setVisible(not picture)
        if picture:
            self.refresh_picture()

    def _key_owners(self) -> dict:
        """{key: row of the command on it}."""
        owners = {}
        for row in range(self.table.rowCount()):
            for key in self._hard_slots(row):
                owners.setdefault(key, row)
        return owners

    def _row_name(self, row):
        return (self.table.item(row, 0) or QTableWidgetItem("")).text().strip()

    def refresh_picture(self):
        owners = self._key_owners()
        label = self.keys_view.label
        self.keys_view.set_states({
            key: ((ASSIGNED, f"{label(key)}: sends {self._row_name(owners[key])}")
                  if key in owners else (FREE, f"{label(key)}: nothing"))
            for key in self.keys_view.keys()})
        self.unplaced.clear()
        for row in range(self.table.rowCount()):
            name = self._row_name(row)
            if name and not self._hard_slots(row):
                item = QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole, row)
                self.unplaced.addItem(item)

    def _key_clicked(self, key):
        """Put the command picked beside the picture on the key, or ask what goes
        there."""
        picked = self.unplaced.currentItem()
        if picked is not None and picked.isSelected():
            self._place(key, picked.data(Qt.ItemDataRole.UserRole))
            return
        owners = self._key_owners()
        menu = QMenu(self)
        menu.addSection(self.keys_view.label(key))
        clear = menu.addAction("Nothing")
        clear.setEnabled(key in owners)
        menu.addSeparator()
        rows = {}
        for row in range(self.table.rowCount()):
            name = self._row_name(row)
            if name:
                action = menu.addAction(name)
                action.setCheckable(True)
                action.setChecked(owners.get(key) == row)
                rows[action] = row
        chosen = menu.exec(QCursor.pos())
        if chosen is clear:
            self._place(key, None)
        elif chosen in rows:
            self._place(key, rows[chosen])

    def _place(self, key, row):
        """Put a key on a command's row - or on none - taking it off any other."""
        for other in range(self.table.rowCount()):
            slots = self._hard_slots(other)
            if key in slots and other != row:
                self._set_hard_key_btn(other, [s for s in slots if s != key] or None,
                                       keep_extra=False)
        if row is not None and key not in self._hard_slots(row):
            self._set_hard_key_btn(row, self._hard_slots(row) + [key], keep_extra=False)
        self._check_duplicates()
        self.keys_view.select(key)
        self.refresh_picture()

    def _show_code_columns(self, shown):
        for column in (2, 3):
            self.table.setColumnHidden(column, not shown)

    # - Template loading ---------------------------------------------
    def load_template(self, t):
        self.table.setRowCount(0)
        self._signals = dict(t.get("signals") or {})
        self._learned = {}
        self._definitions = dict(t.get("portable_protocol_definitions") or {})
        for cmd in t.get("commands", []):
            self._add_row(*self._with_signal_fields(cmd))
        self._refresh_pwr_combo(t.get("power_cmd"), on=t.get("power_on_cmd"),
                                off=t.get("power_off_cmd"))

    # - Row management -----------------------------------------------
    def _add_empty(self):
        self._add_row("NewCommand", "New", "00", "00", None)
        self._refresh_pwr_combo()

    def _with_signal_fields(self, command):
        """Fill old projects whose semantic signals predate populated table cells."""
        from .. import device_json

        row = list(command)
        while len(row) < 5:
            row.append(None if len(row) == 4 else "")
        address, value = device_json.command_fields(self._signals.get(str(row[0]), {}))
        if not row[2]:
            row[2] = address
        if not row[3]:
            row[3] = value
        return row

    def _new_key(self, signal: dict) -> str:
        """Keep `signal` under a key no command name can be, and return the key."""
        self._next_key += 1
        key = f"\x00{self._next_key}"
        self._signals[key] = signal
        return key

    def _add_row(self, name, label, addr, cmd, hardslot, key=None):
        r = self.table.rowCount()
        self.table.insertRow(r)
        # A command with a captured code is played back as-is; its address and command
        # bytes are not consulted. Rather than offer two boxes that quietly do nothing,
        # show what will actually be sent, and keep the stored values out of sight so
        # nothing is lost on the way back out.
        if key is None and str(name) in self._signals:
            key = str(name)                 # loaded with the device: kept by its name
        signal = self._signals.get(key) or {} if key is not None else {}
        # A code read from a remote and made portable is a protocol with its whole
        # transmission fixed and no parameter to edit: captured, as far as these go.
        fixed = signal.get("kind") == "protocol" and not signal.get("parameters")
        captured = signal.get("kind") in ("waveform", "backend-opaque") or fixed
        cannot = self._cannot_send(signal)
        for col, val in enumerate([str(name), str(label), str(addr), str(cmd)]):
            item = QTableWidgetItem(val)
            if col == 0:
                self._next_key += 1
                item.setData(ROW_ID, self._next_key)
            if col == 0 and key is not None:
                item.setData(CODE_KEY, key)
                if key == str(name):
                    # the name it came with: a rename is followed everywhere the
                    # command is named (renames)
                    item.setData(ORIGINAL_NAME, str(name))
            if cannot and col in (0, 1):
                item.setForeground(QColor(UNSENDABLE_COLOUR))
                item.setToolTip(cannot)
            if captured and col in (2, 3):
                item.setData(Qt.ItemDataRole.UserRole, val)      # keep the real value
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setForeground(Qt.GlobalColor.gray)
                if col == 2:
                    item.setText("captured")
                    item.setToolTip("This command plays a captured code. Its address "
                                    "and command bytes are not used.")
                else:
                    kind = signal.get("kind", "captured")
                    item.setText(
                        "900 code" if kind == "backend-opaque"
                        else _protocol_name(signal.get("protocol"), {
                            "portable_protocol_definitions": self._definitions})
                        if fixed else kind)
                    item.setToolTip(cannot or
                                    "This signal has no editable address/command "
                                    "parameter.")
            self.table.setItem(r, col, item)
        # Hard key column: a button showing the current mapping
        self._set_hard_key_btn(r, hardslot)

    def _cannot_send(self, signal: dict) -> str:
        """Why this project's remote cannot send a command, or "" when it can.

        Only a remote's own Code is asked about: a Harmony 900's, read from its
        configuration, which another remote has no way to play. Such a command is left
        out of a build (`migrate.without_unsendable`), so its row says so first."""
        if signal.get("kind") != "backend-opaque" or self._remote is None:
            return ""
        from .. import migrate
        probe = {"devices": [{"signals": {"Probe": signal}}]}
        if not migrate.unsendable(probe, self._remote):
            return ""
        return (f"{self._remote.model} cannot send this command: it is a Harmony 900 "
                "or 1100's own code, read from its configuration. It is left out when "
                "the configuration is built. Delete the device and add it again with "
                "Find model, or learn the command from the original remote.")

    def _set_hard_key_btn(self, row, slot, keep_extra=True):
        """Place or replace the hard-key button in column 4 for the given row.

        A command can sit on more than one key - a set-top box with Menu on both Menu
        and Exit is ordinary, and donors carry several. The button can only show one, so
        it shows the first and carries the rest; taking `slot[0]` and discarding the
        remainder meant opening a device and pressing Save silently unbound the second
        key, undoing on the way out exactly what the importer had just been fixed to
        keep.
        """
        slots = ([s for s in slot if s] if isinstance(slot, (list, tuple))
                 else ([slot] if slot else []))
        if keep_extra:
            previous = self._hard_slots(row)
            if slots and len(previous) > 1:
                slots = slots[:1] + [s for s in previous[1:] if s not in slots]
        primary = slots[0] if slots else None
        label = self.keys_view.label(primary) if primary else "(none)"
        if len(slots) > 1:
            label += f"  +{len(slots) - 1}"
        btn = QPushButton(label)
        if len(slots) > 1:
            btn.setToolTip("Also on: " + ", ".join(self.keys_view.label(s)
                                                   for s in slots[1:]))
        btn.setProperty("hardslots", slots)
        btn.setProperty("hardslot", primary)
        btn.setFlat(False)
        # The row is looked up when clicked: one fixed here went stale when a row above
        # was removed, and the picker then opened for - and moved the key to - another.
        btn.clicked.connect(lambda _, b=btn: self._open_picker(self._row_of_key_button(b)))
        self.table.setCellWidget(row, 4, btn)

    def _row_of_key_button(self, button) -> int:
        """The row whose key button `button` is, now."""
        return next((r for r in range(self.table.rowCount())
                     if self.table.cellWidget(r, 4) is button), -1)

    def _hard_slots(self, row):
        """Every key this row's command sits on, in order."""
        widget = self.table.cellWidget(row, 4)
        if widget is None:
            return []
        slots = widget.property("hardslots")
        if slots:
            return list(slots)
        single = widget.property("hardslot")
        return [single] if single else []

    def _remove_selected(self):
        rows = sorted({i.row() for i in self.table.selectedItems()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)
        self._check_duplicates()
        self._refresh_pwr_combo()

    # - Remote picker ------------------------------------------------
    def _on_cell_clicked(self, row, col):
        if col == 4:
            self._open_picker(row)

    def _open_picker(self, row):
        if row < 0:
            return
        current = self._hard_slots(row)
        # The keys other rows hold, and which command holds each
        used = {}
        for r in range(self.table.rowCount()):
            if r != row:
                for slot in self._hard_slots(r):
                    used.setdefault(slot, self._row_name(r))
        dlg = RemotePickerDialog(current, used, self, remote=self._remote,
                                 command=self._row_name(row), also=True)
        if dlg.exec():
            # A key holds one command: taken from the row that had it.
            for other in range(self.table.rowCount()):
                slots = self._hard_slots(other)
                if other != row and dlg.chosen in slots:
                    self._set_hard_key_btn(
                        other, [s for s in slots if s != dlg.chosen] or None,
                        keep_extra=False)
            if dlg.adding:
                if dlg.chosen not in current:
                    self._set_hard_key_btn(row, current + [dlg.chosen], keep_extra=False)
            else:
                self._set_hard_key_btn(row, dlg.chosen)
            self._check_duplicates()
            self.refresh_picture()

    # - Duplicate detection -------------------------------------------
    def _check_duplicates(self):
        slots = []
        for r in range(self.table.rowCount()):
            w = self.table.cellWidget(r, 4)
            s = w.property("hardslot") if w else None
            slots.append(s)
        counts = Counter(s for s in slots if s)
        dups = {s for s, n in counts.items() if n > 1}
        # Colour the rows and buttons
        for r, s in enumerate(slots):
            w = self.table.cellWidget(r, 4)
            if not w: continue
            if s and s in dups:
                w.setStyleSheet("background: #c0392b; color: white;")
            else:
                w.setStyleSheet("")
        if dups:
            self._dup_lbl.setText(
                "WARNING: duplicate hard key mapping: " + ", ".join(sorted(dups)) +
                " - the last command in the list wins on the remote."
            )
            self._dup_lbl.setVisible(True)
        else:
            self._dup_lbl.setVisible(False)

    # - Power command dropdowns ----------------------------------------
    def _power_combos(self):
        return {"power_on_cmd": self.pwr_on_combo, "power_off_cmd": self.pwr_off_combo,
                "power_cmd": self.pwr_combo}

    def _rows(self) -> list[tuple[int, str, str | None]]:
        """(row number, name now, name it came with) for every named command row."""
        out = []
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item is not None and item.text().strip():
                out.append((item.data(ROW_ID), item.text().strip(),
                            item.data(ORIGINAL_NAME)))
        return out

    def _refresh_pwr_combo(self, select=None, on=None, off=None):
        """Re-populate the power dropdowns from the current table contents. Each holds a
        row, so it follows the row through any renames; a name given (`select`, `on`,
        `off`, as a device or model says them) picks the row of that name."""
        rows = self._rows()
        for wanted, combo in zip((on, off, select), (self.pwr_on_combo,
                                                     self.pwr_off_combo, self.pwr_combo)):
            if wanted is not None:
                previous = next((row for row, name, _o in rows if name == wanted),
                                next((row for row, _n, original in rows
                                      if original == wanted), None))
            else:
                previous = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("(none)", None)
            for row, name, _original in rows:
                combo.addItem(name, row)
            index = combo.findData(previous) if previous is not None else -1
            if index >= 0:
                combo.setCurrentIndex(index)
            combo.blockSignals(False)

    def _name_of_row(self, row) -> str | None:
        return next((name for number, name, _o in self._rows() if number == row), None)


    def power_fields(self) -> dict:
        """Only the power fields that are actually set, for the device spec."""
        out = {}
        for key, combo in self._power_combos().items():
            name = self._name_of_row(combo.currentData())
            if name:
                out[key] = name
        return out

    # - Flipper import ------------------------------------------------
    def _learn_command(self):
        """Learn one command straight off the original remote.

        The learned waveform is stored as a recorded capture, which is how the format
        carries a code no protocol describes: the command's <Code> points into
        SsIr.bin and its <Protocol> is -1.
        """
        from ..qt.QtWidgets import QInputDialog, QMessageBox

        from .. import concord
        from .remote_ops import run_with_progress

        # A greyed-out button with the reason in a tooltip read as "this device cannot
        # learn". Saying why when it is pressed is the same check, and gets read.
        if not concord.available():
            try:
                concord._load()
                reason = ""
            except concord.NotAvailable as error:
                reason = f"{error}\n\n"
            QMessageBox.information(
                self, "Learning needs libconcord",
                f"{reason}Once it is installed, Learn from remote adds the key to this "
                "device as a recording of what the original remote sends.")
            return

        name, ok = QInputDialog.getText(
            self, "Learn a command",
            "What is this key called? (e.g. PowerOn, VolumeUp)")
        name = (name or "").strip()
        if not ok or not name:
            return
        # A key the device has already - a database TV's Menu - is learned over its
        # code. A second row of the same name made Save refuse the whole device.
        row = next((r for r in range(self.table.rowCount())
                    if (self.table.item(r, 0) or QTableWidgetItem("")).text().strip()
                    .casefold() == name.casefold()), None)
        if row is not None:
            name = self.table.item(row, 0).text().strip()
            if QMessageBox.question(
                    self, "Learn a command",
                    f"This device already has '{name}'. Learning it replaces "
                    "its code with what the original remote sends; its keys and the "
                    "activities that use it stay as they are.\n\nLearn it again?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            ) != QMessageBox.StandardButton.Yes:
                return

        # Twice, and the two compared: one capture is not always the code - a tester
        # comparing learned codes found them differ from press to press.
        while True:
            captures = []
            for attempt in ("press", "press again"):
                ok, message, capture = run_with_progress(
                    self, "learn", "Learning",
                    f"Point the original remote at the front of the Harmony and "
                    f"{attempt} '{name}' - briefly...",
                    name=name, identify=getattr(self._remote, "identify_to_learn",
                                                   False))
                if not ok or not capture:
                    from .problem_box import show_text
                    show_text(self, "Learning failed",
                              message or concord.NOTHING_LEARNED)
                    return
                captures.append(capture)
            capture = common_capture(*captures)
            if capture is not None:
                break
            again = QMessageBox.question(
                self, "The two presses differ",
                problems.say("learn.differ", name=name),
                QMessageBox.StandardButton.Retry | QMessageBox.StandardButton.Cancel)
            if again != QMessageBox.StandardButton.Retry:
                return

        signal = learned_signal(capture)
        self._put_code(name, signal, "learned",
                       "Learned from the original remote: it sends what was captured.")
        # One word on how it is kept; the pairs and the carrier are in the log.
        kind = "protocol" if signal.get("kind") == "protocol" else "waveform"
        QMessageBox.information(self, "Learned",
                                f"Learning was successful. Saved as {kind}.")

    def _row_of(self, name: str) -> int | None:
        """The row of a command by its name, whatever its case."""
        return next((r for r in range(self.table.rowCount())
                     if (self.table.item(r, 0) or QTableWidgetItem("")).text().strip()
                     .casefold() == name.casefold()), None)

    def _put_code(self, name: str, signal: dict, source: str, tooltip: str,
                  refresh: bool = True) -> None:
        """A code this dialog brought in - learned, typed or from a file - as the
        command's: a new row, or the code of the row that has the name already, its keys
        and activities kept."""
        row = self._row_of(name)
        key = self._new_key(signal)
        self._learned[key] = signal
        if row is None:
            self._add_row(name, name, "", "", None, key=key)
        else:
            self.table.item(row, 0).setData(CODE_KEY, key)
            for col, text in ((2, source), (3, signal.get("kind", source))):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, "")
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setForeground(Qt.GlobalColor.gray)
                item.setToolTip(tooltip)
                self.table.setItem(row, col, item)
        if refresh:
            self._refresh_pwr_combo()
            self.learned.emit()

    def _type_code(self):
        """A code typed by hand, in any protocol the IRP definitions describe."""
        from ..qt.QtWidgets import QMessageBox
        from .code_entry import CodeEntryDialog

        dialog = CodeEntryDialog(self)
        if not dialog.exec() or not dialog.result:
            return
        name, signal = dialog.result
        row = self._row_of(name)
        if row is not None and QMessageBox.question(
                self, "Type a code",
                f"This device already has '{self.table.item(row, 0).text().strip()}'. "
                "The code typed replaces its code; its keys and the activities that use "
                "it stay as they are.\n\nReplace it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Yes:
            return
        self._put_code(name, signal, "typed", "Typed by hand: "
                       + str((signal.get("provenance") or {}).get("protocol", "")))

    def _flipper_file(self):
        """Every command of a Flipper ``.ir`` file the owner has, read as the online
        Flipper-IRDB's are. One that cannot be sent is left out and named."""
        from ..qt.QtWidgets import QFileDialog, QMessageBox
        from .. import public_ir_sources

        path, _ = QFileDialog.getOpenFileName(
            self, "A Flipper .ir file", "", "Flipper IR files (*.ir);;All files (*)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                commands = public_ir_sources.flipper_file(handle.read())
        except OSError as error:
            from .problem_box import report
            report(self, "A Flipper .ir file", error, "open", path)
            return
        usable = _distinct_names([entry for entry in commands if entry["signal"] is not None])
        left_out = [entry for entry in commands if entry["signal"] is None]
        if not usable:
            QMessageBox.warning(self, "A Flipper .ir file",
                                "It has no command Afterglow can send."
                                + _left_out_text(left_out))
            return
        clashes = [entry["name"] for entry in usable if self._row_of(entry["name"]) is not None]
        if clashes:
            answer = QMessageBox.question(
                self, "A Flipper .ir file",
                f"This device already has {len(clashes)} of its commands "
                f"({', '.join(clashes[:5])}{', ...' if len(clashes) > 5 else ''}). Take "
                "the file's codes for those too? Their keys and the activities that use "
                "them stay as they are.\n\nNo keeps the device's own codes for them.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                | QMessageBox.StandardButton.Cancel)
            if answer == QMessageBox.StandardButton.Cancel:
                return
            if answer == QMessageBox.StandardButton.No:
                usable = [entry for entry in usable if entry["name"] not in clashes]
        for entry in usable:
            self._put_code(entry["name"], entry["signal"], "flipper",
                           "From a Flipper .ir file", refresh=False)
        self._refresh_pwr_combo()
        self.learned.emit()
        QMessageBox.information(self, "A Flipper .ir file",
                                f"{len(usable)} command(s) brought in."
                                + _left_out_text(left_out))

    def learned_captures(self) -> dict:
        """Codes learned, typed or read from a file in this dialog, by the name their row
        has now - one whose row was removed is gone with it."""
        out = {}
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            key = item.data(CODE_KEY) if item is not None else None
            if key in self._learned and item.text().strip():
                out[item.text().strip()] = _named(self._learned[key],
                                                  item.text().strip(), key)
        return out

    # - Data extraction -----------------------------------------------
    def get_commands(self):
        cmds = []
        for r in range(self.table.rowCount()):
            name  = (self.table.item(r, 0) or QTableWidgetItem("")).text().strip()
            label = (self.table.item(r, 1) or QTableWidgetItem("")).text().strip()
            # For a captured command the cells show the code, not the bytes; the real
            # values live behind them so a round trip through this page changes nothing.
            def cell(col, fallback="00"):
                item = self.table.item(r, col)
                if item is None:
                    return fallback
                kept = item.data(Qt.ItemDataRole.UserRole)
                return (kept if kept is not None else item.text()).strip()
            addr  = cell(2)
            cmd   = cell(3)
            # One key stays a plain string, several become a list - the shape the
            # builder and the importer both already use.
            slots = self._hard_slots(r)
            hard = slots[0] if len(slots) == 1 else (slots or None)
            if name:
                # A list, as a project read from a file has it: code that renames or
                # drops a key changes the row in place.
                cmds.append([name, label, addr, cmd, hard])
        return cmds

    def _copy_command(self):
        """Copy commands, codes and all, from another device of the project."""
        from ..qt.QtWidgets import QDialog, QDialogButtonBox, QTreeWidget, QTreeWidgetItem

        dialog = QDialog(self)
        dialog.setWindowTitle("Copy commands from another device")
        layout = QVBoxLayout(dialog)
        tree = QTreeWidget()
        tree.setHeaderHidden(True)
        tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        for device in self._others:
            parent = QTreeWidgetItem([device.get("label") or str(device.get("id"))])
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            for row in device.get("commands") or []:
                name = str(row[0])
                signal = (device.get("signals") or {}).get(name)
                if signal is None:
                    continue
                child = QTreeWidgetItem([name])
                definition = (device.get("portable_protocol_definitions") or {}).get(
                    signal.get("protocol") or "")
                child.setData(0, Qt.ItemDataRole.UserRole, (name, signal, definition))
                parent.addChild(child)
            if parent.childCount():
                tree.addTopLevelItem(parent)
        layout.addWidget(QLabel("Pick the commands to copy into this device:"))
        layout.addWidget(tree)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(420, 480)
        if not dialog.exec():
            return
        self.copy_commands([item.data(0, Qt.ItemDataRole.UserRole)
                            for item in tree.selectedItems()])

    def copy_commands(self, picked):
        """Add each ``(name, signal)`` or ``(name, signal, definition)``, renamed when
        this device has the name already. The definition of a protocol the source device
        carries travels with the code: without it the copy builds only while that
        device is still in the project."""
        import copy
        taken = {name for name, *_rest in self.get_commands()}
        for name, signal, *definition in picked or []:
            protocol = signal.get("protocol")
            if definition and definition[0] and protocol:
                self._copied_definitions.setdefault(protocol, copy.deepcopy(definition[0]))
            new, number = name, 2
            while new in taken:
                new, number = f"{name} ({number})", number + 1
            taken.add(new)
            key = self._new_key(dict(copy.deepcopy(signal), name=new))
            self._add_row(new, new, "", "", None, key=key)
        self._refresh_pwr_combo()
        if self.picture.isVisible():
            self.refresh_picture()

    def renames(self) -> dict:
        """{the name a command came with: the name it has now}, for every renamed one."""
        out = {}
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item is None:
                continue
            original, now = item.data(ORIGINAL_NAME), item.text().strip()
            if original and now and original != now:
                out[original] = now
        return out

    def removed(self) -> list[str]:
        """The commands the device came with that no row is any more: removed here, or
        gone with a model picked in their place. A row is the command it was loaded as
        whatever it is called now, so a command removed and another renamed to its name
        is still a removal; a row added here is the command it is named."""
        kept = set()
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item is not None:
                kept.add(item.data(ORIGINAL_NAME) or item.text().strip())
        return [name for name in getattr(self, "_loaded_names", []) if name not in kept]

    def _name_edited(self, item):
        """A command renamed: the power choices follow it."""
        if item.column() == 0:
            self._refresh_pwr_combo()

    def updated_signals(self, commands=None):
        """Return one portable signal for every command row."""
        import copy

        from .. import device_json

        rows = commands if commands is not None else self.get_commands()
        # Each row's own code, by its key, under the name the row has now: a rename
        # keeps the row's code, a removed row's code goes with it, and a name another
        # row once had brings nothing of that row's.
        updated = {}
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            name = item.text().strip() if item is not None else ""
            key = item.data(CODE_KEY) if item is not None else None
            if name and key in self._signals and name not in updated:
                updated[name] = _named(self._signals[key], name, key)
        exemplars = [signal for signal in list(updated.values()) + list(self._signals.values())
                     if signal.get("kind") == "protocol"]
        protocol_ids = {signal.get("protocol") for signal in exemplars}
        exemplar = exemplars[0] if len(protocol_ids) == 1 else None
        for row in rows:
            name = str(row[0])
            if name not in updated and exemplar is not None:
                updated[name] = copy.deepcopy(exemplar)
                updated[name]["name"] = name
        wanted = {str(row[0]) for row in rows}
        updated = {name: signal for name, signal in updated.items() if name in wanted}
        return device_json.update_signal_fields(updated, rows)


# Each timing field: when to change it. The values come from the device
# database or an imported configuration, so the help says what going wrong looks like
# rather than what the number is - that is the only reason to touch one. Each field's
# name is project_devices.FIELD_NAMES's, the one the build's refusals use.
TIMING_HELP = {
    "power_delay": ("Raise it if the device misses its input or first command after "
                    "switching on."),
    "press_presilence": ("Raise it if the first command after another device's is "
                         "missed."),
    "press_interkey": ("Raise it if the device misses digits or repeated presses."),
    "hold_presilence": ("Raise it if holding a key does nothing at first."),
    "hold_interkey": ("Lower it for faster volume while a key is held; raise it if "
                      "the device skips."),
    "input_delay": ("Raise it if the command after an input switch is missed."),
    "app_power_delay": ("For smart TVs: how long after switching on its apps, such as "
                        "Netflix, answer. Used only for inputs marked App."),
    "inter_device_delay": ("Raise it if the next device in an activity misses its "
                           "command after this one's."),
}


class TimingPage(QWizardPage):
    def __init__(self, existing, parent=None, fields=None, defaults=None):
        super().__init__(parent)
        self.setTitle("Timing")
        # What is handed back: the fields this remote's builder uses, and whatever the
        # device had already. A save used to add every field at its default, which a
        # later move to another remote would take for the owner's own values.
        self._kept = None if fields is None else set(fields) | set(existing)
        self.setSubTitle(
            "These come from the device database or your imported configuration and "
            "are right for most devices. Change one only when the device misses "
            "commands or is not ready in time.")
        layout = QFormLayout(self)
        self._help = {}

        self.always_on = QCheckBox(
            "Always on: activities never switch this device off")
        # None is an imported device with no AlwaysOn at all, which the remote treats
        # unlike false; it stays None unless the box is actually changed.
        self._always_on_absent = "always_on" in existing and existing["always_on"] is None
        self.always_on.setChecked(bool(existing.get("always_on", False)))
        self.always_on.toggled.connect(lambda _on: setattr(self, "_always_on_absent", False))
        layout.addRow(self.always_on)
        self._help["always_on"] = self._explain(
            layout, "For something that stays on, such as a receiver that is never "
            "switched off at the wall.")
        layout.addRow(sep())

        def spin(key, top, step, value):
            box = QSpinBox()
            # never below what the device has: an imported wait longer than the box
            # offers (a projector's 45 s warm-up) must survive a save made for another reason
            box.setRange(0, max(top, int(value or 0)))
            box.setSingleStep(step)
            box.setSuffix(" ms")
            box.setValue(value)
            label, help_text = f"{project_devices.FIELD_NAMES[key]}:", TIMING_HELP[key]
            layout.addRow(label, box)
            self._help[key] = self._explain(layout, help_text)
            return box

        self.pwr_delay = spin("power_delay", 30000, 500, existing.get("power_delay", 1500))
        self.pre_sil = spin("press_presilence", 5000, 50,
                            existing.get("press_presilence", 1000))
        # what the remote's builder uses for a device with none: 500 ms on most, the
        # send's own 100 ms gate on the 650 and 700 (their interface.timing_defaults)
        self._interkey_default = (defaults or {}).get("press_interkey", 500)
        # only where the remote says what its builder uses: elsewhere a save writes the
        # 500 shown, as it always has
        self._interkey_own_default = "press_interkey" in (defaults or {})
        # None is a device that names no pause, which the builder fills with its own
        # default; it stays None unless the box is set to something else.
        self._interkey_absent = existing.get("press_interkey") is None
        self.inter_key = spin("press_interkey", 2000, 50, self._interkey_default
                              if self._interkey_absent else existing["press_interkey"])
        # The press-and-HOLD pair, which governs how fast volume and channel ramp when
        # a key is held down. Every dump agrees on 50/100, but they are per-device
        # values in the format, and they were previously written as constants.
        self.hold_sil = spin("hold_presilence", 2000, 10,
                             existing.get("hold_presilence", 50))
        self.hold_key = spin("hold_interkey", 2000, 10, existing.get("hold_interkey", 100))
        # How long the device needs after switching inputs before the next command, and
        # after switching on before its online apps (Netflix) answer - Logitech's own
        # figures for a catalogue device; 0 waits for nothing.
        self.input_delay = spin("input_delay", 30000, 100, existing.get("input_delay") or 0)
        self.app_delay = spin("app_power_delay", 120000, 1000,
                              existing.get("app_power_delay") or 0)
        # How long an activity waits after this device's commands before the next
        # device's - Logitech's InterDeviceDelay, which a remote keeping it per device has.
        self.inter_device = spin("inter_device_delay", 30000, 100,
                                 existing.get("inter_device_delay", 500))

        # Only the fields this remote's builder uses (its profile's `interface.timing`);
        # the rest keep their values, so collecting hands back what was there.
        if fields is not None:
            for key, widget in (("always_on", self.always_on), ("power_delay", self.pwr_delay),
                                ("press_presilence", self.pre_sil),
                                ("press_interkey", self.inter_key),
                                ("hold_presilence", self.hold_sil),
                                ("hold_interkey", self.hold_key),
                                ("input_delay", self.input_delay),
                                ("app_power_delay", self.app_delay),
                                ("inter_device_delay", self.inter_device)):
                layout.setRowVisible(widget, key in fields)
                layout.setRowVisible(self._help[key], key in fields)

    @staticmethod
    def _explain(layout, text):
        note = QLabel(text)
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        layout.addRow(note)
        return note

    def values(self) -> dict:
        """The timing fields as a project device keeps them."""
        values = {
            "always_on": None if self._always_on_absent else self.always_on.isChecked(),
            "power_delay": self.pwr_delay.value(),
            "press_presilence": self.pre_sil.value(),
            "press_interkey": None if (
                self._interkey_own_default and self._interkey_absent
                and self.inter_key.value() == self._interkey_default)
                else self.inter_key.value(),
            "hold_presilence": self.hold_sil.value(),
            "hold_interkey": self.hold_key.value(),
            "input_delay": self.input_delay.value(),
            "app_power_delay": self.app_delay.value(),
            "inter_device_delay": self.inter_device.value(),
        }
        if values["press_interkey"] is None:
            del values["press_interkey"]          # left out, as the device had it
        if self._kept is None:
            return values
        return {key: value for key, value in values.items() if key in self._kept}

    def load_template(self, t):
        """A device that is always on, or needs a long warm-up, says so itself - and
        every other timing the model brings: the database's inter-key delay was left at
        the box's 500 ms, so digits a slower device needs 800 ms between were missed."""
        self.always_on.setChecked(bool(t.get("always_on")))
        for key, widget in (("power_delay", self.pwr_delay),
                            ("press_presilence", self.pre_sil),
                            ("press_interkey", self.inter_key),
                            ("hold_presilence", self.hold_sil),
                            ("hold_interkey", self.hold_key),
                            ("input_delay", self.input_delay),
                            ("app_power_delay", self.app_delay),
                            ("inter_device_delay", self.inter_device)):
            if t.get(key) is not None:
                widget.setValue(int(t[key]))


# Keys that describe where a library entry came from rather than what the device is.
# They belong to the library file format and mean nothing to a project or the builder.
_LIBRARY_ONLY = frozenset({
    "names", "fingerprint", "source", "notes", "manufacturer", "encoding",
    "remote_models", "_template_name", "_source_file", "_database_root",
})

# Power is stored either as one toggle command or as a discrete on/off pair, so the
# keys belonging to the mode that was not chosen have to go before the chosen one is
# written - otherwise switching a device from toggle to discrete leaves both behind.
_POWER_KEYS = ("power_cmd", "power_on_cmd", "power_off_cmd")


def _portable_if_possible(device):
    """Accept old project/library records only at the UI's input edge.

    Normal application callers already provide portable devices. This defensive
    migration keeps an old saved project editable without letting native fields flow
    through the widgets or back into a newly saved project.
    """
    if not device:
        return device
    from .. import device_json, project_devices

    if project_devices.is_portable(device):
        return project_devices.clean(device)
    try:
        root = device.get("_database_root")
        return device_json.to_project_device(
            device,
            str(device.get("id") or ""),
            library=Path(root) if root else None,
        )
    except (KeyError, LookupError, TypeError, ValueError):
        # A partially entered device may not have enough IR evidence to migrate yet.
        # Keep it inspectable; collection gives the precise missing-signal error.
        return device


def _carry(base: dict) -> dict:
    """The starting point for a device spec: everything the base already said.

    Both editors used to assemble a fresh dictionary out of named widget values, which
    meant anything not named was dropped on the floor. Raw codes, inputs, properties,
    numeric and states were each lost that way, found one at a time and months apart,
    and every field the library gains would have been next.

    Starting from the base and overwriting only what the widgets own inverts the
    default: a field nobody here recognises survives instead of vanishing.
    """
    spec = {key: copy.deepcopy(value) for key, value in (base or {}).items()
            if key not in _LIBRARY_ONLY}
    for key in _POWER_KEYS:
        spec.pop(key, None)
    return spec


def _named(signal: dict, name: str, key: str) -> dict:
    """A row's code under the name the row has now: a copy, its own `name` (if it says
    one) made the row's; one kept under that very name is handed back as it was."""
    out = copy.deepcopy(signal)
    if "name" in out or name != key:
        out["name"] = name
    return out


def _said(exc, doing: str = "lookup") -> str:
    """A failure in a status line: problems.explain's words, never the exception's.
    `doing` is "lookup" (searching the database) or "use_model" (fetching a chosen
    model's commands), which says what did not happen."""
    return problems.explain(exc, doing).full


def _distinct_names(entries: list[dict]) -> list[dict]:
    """A file's commands with every name its own: a Flipper file can hold two commands of
    one name (or of names differing only in case), and bringing both in under it kept
    only the last. The later ones are numbered, as a copied command is: "Power (2)"."""
    taken, out = set(), []
    for entry in entries:
        name, number = entry["name"], 2
        while name.lower() in taken:
            name, number = f"{entry['name']} ({number})", number + 1
        taken.add(name.lower())
        out.append(dict(entry, name=name) if name != entry["name"] else entry)
    return out


def _attach_copied(spec: dict, copied: dict) -> None:
    """The definitions of protocols copied in with commands from another device, under
    any the device has itself (its own win where both name one)."""
    if copied:
        spec["portable_protocol_definitions"] = {
            **copied, **(spec.get("portable_protocol_definitions") or {})}


def _attach_learned(spec: dict, existing: dict, learned: dict) -> None:
    """Fold the codes this dialog brought in - learned, typed, from a file - into the
    device's signal map, with the definitions of any protocol only an IRP defines."""
    if not learned:
        return
    from .. import irp_portable

    signals = dict(spec.get("signals") or existing.get("signals") or {})
    for name, capture in learned.items():
        signals[name] = capture
    spec["signals"] = signals
    carried = irp_portable.definitions_for(learned.values())
    if carried:
        spec["portable_protocol_definitions"] = {
            **(spec.get("portable_protocol_definitions")
               or existing.get("portable_protocol_definitions") or {}), **carried}


def _left_out_text(left_out: list[dict]) -> str:
    """The commands a file had that cannot be sent, and why - a few, then a count."""
    if not left_out:
        return ""
    lines = [f"- {entry['name']}: {entry['reason']}" for entry in left_out[:6]]
    if len(left_out) > 6:
        lines.append(f"- and {len(left_out) - 6} more")
    return f"\n\nLeft out, as they cannot be sent ({len(left_out)}):\n" + "\n".join(lines)


# The editor's sections, in the order they are listed, by the names a profile's
# `interface.device_pages` uses: the ones people come to change, then the ones whose
# values come from the database or the imported configuration and are right as they are.
DEVICE_SECTIONS = (("identity", "Device", False), ("commands", "Commands", False),
                   ("screen", "Screen", False),
                   ("inputs", "Power & inputs", False), ("timing", "Timing", True),
                   ("search", "Change model", True), ("advanced", "Advanced", True))


class DeviceEditor(SectionDialog):
    def __init__(self, templates, parent=None, existing=None, project=None,
                 source_preferences=None):
        super().__init__("Edit Device", parent)
        self._loaded = copy.deepcopy(existing or {})     # as the project file has it
        existing = _portable_if_possible(existing)
        self.project = project
        self.result_spec  = None
        self._existing    = existing or {}
        self._loaded_tpl  = None      # a different model picked under Change model

        self.profile = remotes.for_project(project or {})
        self.page_search = SearchPage(
            templates, self._existing, source_preferences=source_preferences,
            remote=self.profile, replacing=True)
        self.page_identity = IdentityPage(self._existing, project=project)
        self.page_cmds     = CommandsPage(self._existing, remote=self.profile,
                                          others=(project or {}).get("devices"))
        self.page_screen   = DeviceScreenPage(self._existing, self.page_cmds.get_commands,
                                              remote=self.profile)
        self.page_inputs   = DeviceInputsPage(self._existing, self._command_names)
        self.page_timing   = TimingPage(self._existing,
                                        fields=self.profile.timing_fields,
                                        defaults=self.profile.timing_defaults)
        self.page_props    = PropertiesEditor("device", self._existing.get("properties"),
                                      kind=self._existing.get("type"), remote=self.profile)
        # Power is chosen with the inputs, when the remote has an inputs section.
        if "inputs" in self.profile.device_pages:
            self.page_inputs.take_power(self.page_cmds.power_box)

        # Only the sections this remote's profile lists; see DeviceWizard.
        pages = {"search": self.page_search, "identity": self.page_identity,
                 "commands": self.page_cmds, "screen": self.page_screen,
                 "inputs": self.page_inputs,
                 "timing": self.page_timing, "advanced": self.page_props}
        for name, label, seldom in DEVICE_SECTIONS:
            if name in self.profile.device_pages:
                self.add_section(name, label, pages[name], seldom=seldom)

        self.page_search.template_selected.connect(self._on_template_selected)
        self.page_cmds.learned.connect(self._on_learned)
        # the device as these pages show it before anything is done in them: on Save,
        # what is still so is written as it was loaded (untouched.as_opened)
        try:
            self._opened = json.loads(json.dumps(self._collect(), default=str))
        except Exception:                     # a device the pages cannot say yet
            self._opened = None

    def section_shown(self, name):
        if name == "inputs":
            self.page_inputs.refresh_commands(self.page_cmds.renames())
        elif name == "screen":
            self.page_screen.follow(self.page_cmds.renames())
            self.page_screen.refresh()


    def renames(self) -> dict:
        """{old: new} for the commands renamed in this editor, which the project's
        activities have to follow (DevicesTab.edit_device)."""
        return self.page_cmds.renames()

    def _on_learned(self):
        """Refresh the summary after a portable waveform was learned."""
        self.page_identity.refresh_protocol()

    def _on_template_selected(self, t):
        # Picking a model here replaces the device. Remembering which one is the whole
        # point: without it the pages showed the new model's commands while _collect
        # went on carrying the old model's codes, and the build stopped with dozens of
        # commands that had no code at all.
        self._loaded_tpl = t
        # The type decides which properties are worth offering, so it has to reach the
        # Advanced page before the values do. A model without properties clears the old
        # model's: its disc count stayed with a player that has none.
        self.page_props.set_kind(t.get("type"))
        self.page_props.set_values(t.get("properties") or {})
        self.page_identity.apply_template(t, keep_name=True)
        self.page_cmds.load_template(t)
        self.page_screen.load(t)
        self.page_timing.load_template(t)
        self.page_inputs.load(t)

    def _command_names(self):
        return [row[0] for row in self.page_cmds.get_commands() if row and row[0]]

    def rf_token(self):
        """The IR output the user chose, applied by the caller once the id is known."""
        return self.page_identity.rf_combo.currentData()

    def _commands_activities_use(self):
        """{command name: [activity label]} - what the rest of the project expects this
        device to be able to do. Swapping models can take a command away, and the
        activity that used it would quietly stop working."""
        from .. import project_references as refs
        device_id = self._existing.get("id")
        used = {}
        for ref in refs.walk({"activities": (self.project or {}).get("activities") or []}):
            if ref.names(refs.COMMAND, device_id):
                used.setdefault(ref.name, []).append(ref.holder.get("label", "?"))
        return used

    def removed_commands(self) -> list[str]:
        """The commands this device came with and no longer has, whose uses elsewhere in
        the project go with them (DevicesTab.edit_device)."""
        return self.page_cmds.removed()

    def input_renames(self) -> dict:
        """{old: new} for the inputs renamed on the Power and inputs page."""
        return self.page_inputs.renames()

    def removed_inputs(self) -> list[str]:
        """The inputs this device came with and no longer has."""
        return self.page_inputs.removed()

    def _keys_defaulted(self) -> int:
        """How many keys this Save leaves with no steps - every step they had sent a
        command or input it removes - so they go back to their defaults. Worked out on
        a copy; a key set to do nothing before is not one of them."""
        from .. import project_references as refs
        project = copy.deepcopy(self.project or {})
        did = self._existing.get("id")
        count = 0
        for kind, names in ((refs.COMMAND, self.removed_commands()),
                            (refs.INPUT, self.removed_inputs())):
            if names:
                count += refs.remove(project, kind, did, names).defaulted
        return count

    def _uses_elsewhere(self, kind, names) -> dict[str, list[str]]:
        """{name: [where]} for the commands or inputs ``names`` the project's activities
        use."""
        from .. import project_references as refs
        if not names:
            return {}
        others = {"devices": [{"id": self._existing.get("id")}],
                  "activities": (self.project or {}).get("activities") or []}
        return refs.users(others, kind, self._existing.get("id"), names)

    def accept(self):
        problem = self.page_inputs.problem()
        if problem:
            self.show_section("inputs")
            QMessageBox.warning(self, "Inputs", problem)
            return
        try:
            spec = self._collect()
        except ValueError as exc:
            _cannot_save(self, exc)
            return
        # A command removed, or gone with a model picked in its place, may be what an
        # activity's step, key, button or favourite sends. Saving takes those out - a
        # step left behind named a command the device no longer had, and once another
        # was renamed to that name it sent that one - so it is said beforehand.
        from .. import project_references as refs
        lost = self._uses_elsewhere(refs.COMMAND, self.removed_commands())
        inputs = self._uses_elsewhere(refs.INPUT, self.removed_inputs())
        if lost or inputs:
            listed = "\n".join(
                [f"  {cmd} - {where}"
                 for cmd, places in sorted(lost.items()) for where in places]
                + [f"  input {name} - {where}"
                   for name, places in sorted(inputs.items()) for where in places])
            if self._loaded_tpl:
                title = "Some commands in use are not in this model"
                intro = (f"{self._loaded_tpl.get('model') or 'The new model'} has no "
                         "equivalent of these commands, which the project uses:")
            else:
                what = " and ".join(word for word, found in (("commands", lost),
                                                            ("inputs", inputs)) if found)
                title = f"Some removed {what} are in use"
                intro = f"These {what} are removed, and the project still uses them:"
            defaulted = self._keys_defaulted()
            back = (f" {defaulted} key{'s' if defaulted != 1 else ''} "
                    f"{'go' if defaulted != 1 else 'goes'} back to "
                    f"{'their defaults' if defaulted != 1 else 'its default'}."
                    if defaulted else "")
            answer = QMessageBox.warning(
                self, title,
                f"{intro}\n\n{listed}\n\nSaving takes each of them out of the places "
                "listed: a step or a favourite goes, a screen button leaves its place "
                f"empty.{back}\n\nSave anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        if self._loaded_tpl is None:          # not a different model put in its place
            from .untouched import as_opened
            spec = as_opened(spec, self._opened, self._loaded)
        self.result_spec = spec
        super().accept()

    def _collect(self):
        ident = self.page_identity
        cmds  = self.page_cmds
        tim   = self.page_timing
        # Editing a device must not cost it anything this dialog has no page for. An
        # imported device carries states, per-command icons and learned waveforms that
        # nothing here shows; rebuilding the spec from the widgets alone deleted them.
        # If a different model was picked on the Search tab this is a replacement, so
        # everything that describes the hardware comes from the new model: its codes,
        # its protocol, its states, its inputs. Only what the project owns - the id the
        # activities reference, and the name the user gave it - is kept. Carrying the
        # old device forward here is what produced a device whose command list came
        # from one model and whose codes came from another.
        source = self._loaded_tpl or self._existing
        spec = _carry(source)
        renames = cmds.renames()
        # What the device carries that no page here shows still names its commands as
        # they were loaded: renamed once, here, before the pages' own fields (which
        # already hold the names as they are now) go on top. Renaming after them renamed
        # a chain twice: with A to B and B to C, what was A ended on C.
        from .. import project_devices, project_references
        # Removed first: a command removed and another renamed to its name leaves the
        # removed one's uses out, not on the renamed one.
        project_references.remove({"devices": [spec]}, project_references.COMMAND,
                                  spec.get("id"), cmds.removed())
        project_devices.rename_commands(spec, renames)
        command_rows = cmds.get_commands()
        spec.update({
            "schema":            "afterglow-project-device/1",
            "id":                ident.id_edit.text().strip() or self._existing.get("id", ""),
            "label":             ident.label_edit.text().strip() or "Unnamed Device",
            "type":              ident.chosen_type(),
            "mfr":               ident.mfr_edit.text().strip(),
            "model":             ident.model_edit.text().strip(),
            **cmds.power_fields(),
            "properties":        self.page_props.values(),
            **tim.values(),
            "commands":          command_rows,
        })
        if spec.get("type") is None:     # none chosen (chosen_type): none written
            spec.pop("type", None)
        self.page_inputs.refresh_commands(renames)
        self.page_inputs.apply(spec)
        if "screen" in self.profile.device_pages:
            self.page_screen.follow(renames)
            self.page_screen.apply(spec)
        spec["signals"] = cmds.updated_signals(command_rows)
        _attach_learned(spec, self._existing, cmds.learned_captures())
        _attach_copied(spec, cmds._copied_definitions)
        from .. import device_json
        device_json.integer_parameters(spec)
        project_devices.validate(spec)
        return spec
