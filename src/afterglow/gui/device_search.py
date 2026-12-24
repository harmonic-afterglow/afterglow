"""Finding a device: the wizard's first page, and Change model in the editor.

The local library, the enabled online catalogues and other people's Afterglow databases
are searched alike: a manufacturer, then a model, whose commands, power, inputs and
timing come with it. A device in none of them is learned from its own remote instead. A
catalogue is opened, and fetched from, only once the page is on screen.
"""
import logging
from collections import Counter

from ..i18n import later, tr, trn
from ..qt.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QTableWidget,
    QTableWidgetItem, QAbstractItemView, QWizardPage
)
from ..qt.QtCore import Qt, pyqtSignal

from . import background, log_style
from .. import problems, project_devices, remotes
from .widgets import _SuggestBox, bold, build_repo_index


class SearchPage(QWizardPage):
    """Step 1 - search the device database by typing manufacturer then model."""
    # Another choice than the one the dialog's pages hold: a model, or none of any
    # source's. The dialog fills its pages anew, or calls keep() to go on with them.
    template_selected = pyqtSignal(dict)
    selection_cleared = pyqtSignal()

    def __init__(self, templates, existing, parent=None, source_preferences=None,
                 remote=None, replacing=False):
        super().__init__(parent)
        # Catalogues judge every command against the remote it will run on, so they
        # are opened for the project's remote rather than for whichever is default.
        self._profile = remote if remote is not None else remotes.default()
        if replacing:
            self.setTitle(tr("Change model"))
            self.setSubTitle(
                tr("Only for a device that was added as the wrong model. Picking another model "
                   "replaces this device's commands, power, inputs and timing with that model's; "
                   "its name stays, and activities go on using it."))
        else:
            self.setTitle(tr("Find your device"))
            self.setSubTitle(
                tr("Type the manufacturer, then pick the model. Its commands, power, inputs and "
                   "timing come with it."))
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
        # The choice the dialog's pages hold: its model if it has one, whether it is
        # learned, and the source it was made in. Typing or another source changes none
        # of it, so whatever was done on those pages is there until another choice.
        self._replacing = replacing
        self._held = None
        self._held_learning = False
        self._held_source = 0
        self._kept = False
        self._to_learn = None           # the listed model going on to be learned
        self._about_choice = False      # the status line speaks of a model picked
        # The window answers until the progress dialog of a slow question shows, so
        # another model or source can be picked meanwhile: an answer is used only
        # while its question's number is still the last one.
        self._asked = 0
        self._source_asked = 0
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
        row.addWidget(QLabel(tr("Search by:")))
        self.search_type = QComboBox()
        # "All" first, and selected by default: someone adding a device knows the make
        # and model, not which catalogue happens to hold it. The individual sources stay
        # for narrowing a search that returns too much.
        self.search_type.addItem(tr("All sources"), "all")
        if self._sources.local_devices:
            self.search_type.addItem(tr("Local devices - Device Model"), "device")
        if self._sources.logitech_online:
            self.search_type.addItem(
                tr("Logitech Harmony database - Online"), "logitech_online")
        if self._sources.flipper_irdb_online:
            self.search_type.addItem(tr("Flipper-IRDB - Online"), "flipper_irdb_online")
        if self._sources.irdb_online:
            self.search_type.addItem(tr("IRDB - Online"), "irdb_online")
        for number, repository in enumerate(self._sources.external_repositories):
            if repository.enabled:
                self.search_type.addItem(
                    tr("Afterglow database - {name}", name=repository.name),
                    f"afterglow_external:{number}")
        # The third answer to "how do I find this device?" is that you cannot - it is
        # not in the library. Learning belongs here, next to the other two ways of
        # identifying a device, rather than as a separate button somewhere else.
        if self._profile.can("ir_learning"):
            self.search_type.addItem(tr("Not listed - learn from its own remote"), "learn")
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
            QLabel(tr("Searching:"))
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
        self._mfr_label = bold(tr("Manufacturer"))
        layout.addWidget(self._mfr_label)
        self._mfr_box = _SuggestBox(
            tr("e.g. Samsung, Yamaha, Eurolan..."),
            none_found=later("No manufacturer called \"{text}\" in this source."))
        self._mfr_box.set_choices(sorted(self._repo_index.keys()))
        self._mfr_box.item_chosen.connect(self._on_mfr_chosen)
        self._mfr_box.edit.textChanged.connect(self._on_mfr_typed)
        layout.addWidget(self._mfr_box)

        # Model (hidden until a manufacturer is matched)
        self._model_section = QWidget()
        ml = QVBoxLayout(self._model_section)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(4)
        ml.addWidget(bold(tr("Model")))
        # The catalogues list a model by its number: "Bravia" finds none of Sony's
        # 20,006, "XR80" finds the Bravia 8 II.
        self._model_box = _SuggestBox(
            tr("The model number, e.g. QE55S90D, HTR-5630..."),
            none_found=later("No model number has \"{text}\" in it. Models are listed by their "
                             "number, not a series name: it is on a label on the back of the "
                             "device, or on its box."))
        self._model_box.item_chosen.connect(self._on_model_chosen)
        self._model_box.edit.textChanged.connect(self._on_model_typed)
        ml.addWidget(self._model_box)
        self._model_section.setVisible(False)
        self._model_section_wanted = False
        layout.addWidget(self._model_section)

        # Confirmation label
        self._status_lbl = QLabel()
        self._status_lbl.setWordWrap(True)
        self._status_lbl.setStyleSheet(log_style.text_colour("done", self._status_lbl))
        self._status_lbl.setVisible(False)
        layout.addWidget(self._status_lbl)

        # A catalogue model listed without any codes is still a make, model and type:
        # this takes it to learning instead of leaving the user with a refusal.
        self._learn_instead = None
        self._learn_instead_btn = QPushButton(tr("Learn its commands"))
        self._learn_instead_btn.clicked.connect(self._learn_listed_model)
        self._learn_instead_btn.setVisible(False)
        layout.addWidget(self._learn_instead_btn, 0, Qt.AlignmentFlag.AlignLeft)

        self._capabilities = QTableWidget(0, 3)
        self._capabilities.setHorizontalHeaderLabels(
            [tr("Command"), tr("Source conversion"), self._profile.model])
        self._capabilities.horizontalHeader().setStretchLastSection(True)
        self._capabilities.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._capabilities.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self._capabilities.setMaximumHeight(180)
        self._capabilities.setVisible(False)
        layout.addWidget(self._capabilities)

        # Shown instead of the search boxes when the device is not in the library.
        self._learn_note = QLabel(
            tr("This device will be built from codes captured off its own remote.\n\nClick Next, "
               "name it, then use 'Learn from remote...' on the Commands page: hold the original "
               "remote 5 to 10 cm (2 to 4 inches) from the front of the Harmony and press each key "
               "you want.\n\nThe remote must be plugged in and connected."))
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

    def _drop_choice(self):
        """What was picked is no longer what the page asks for: Next goes, and what the
        status line said of it. An answer still on its way for it is not used either.
        The pages after this one keep what they hold until another choice is made."""
        self._asked += 1
        self._learn_instead = None
        self._learn_instead_btn.setVisible(False)
        if self._about_choice:
            self._about_choice = False
            self._status_lbl.setVisible(False)
            self._capabilities.setVisible(False)
        self._set_chosen(False)
        self._say_still_changed()

    def _hand_on(self, template):
        """Give the dialog the choice made: a model, or None for a device no source has.
        The one its pages hold already, made again, leaves them as they are."""
        learning = self.search_type.currentData() == "learn"
        same = (template == self._held if template is not None
                else learning and self._held_learning)
        if not same and not self._offer(template):
            self._go_back_to_held()
            return
        if not same:
            self._held, self._held_learning = template, learning
        self._held_source = self.search_type.currentIndex()

    def _offer(self, template) -> bool:
        """Whether the dialog took the choice."""
        self._kept = False
        if template is None:
            self.selection_cleared.emit()
        else:
            self.template_selected.emit(template)
        return not self._kept

    def keep(self):
        """The dialog's answer to a choice it does not take: its pages stay as they are."""
        self._kept = True

    def _go_back_to_held(self):
        if self._replacing:
            self._about_choice = True
            self._say(tr("The device was left as it is."), "done")
            self._say_still_changed()
            return
        if self.search_type.currentIndex() != self._held_source:
            self.search_type.setCurrentIndex(self._held_source)
        self._about_choice = True
        self._say(tr("Your changes are kept - click Next to go on with them."), "done")
        self._set_chosen(True)

    def _say(self, text, kind):
        self._status_lbl.setText(text)
        self._status_lbl.setStyleSheet(log_style.text_colour(kind, self._status_lbl))
        self._status_lbl.setVisible(True)
        self._capabilities.setVisible(False)

    def _say_still_changed(self):
        """In the editor, where Save is always there: which model it would save."""
        if self._replacing and self._held is not None:
            self._about_choice = True
            self._say(tr("This device is still being changed to {model}.",
                         model=_named(self._held)), "warning")

    def _brings_nothing(self):
        """The model picked has no codes, or they could not be fetched. Adding, Next is
        off and nothing is carried on. The editor can always save, so there the change to
        a model picked before is given up."""
        if not self._replacing or self._held is None:
            return
        why = self._status_lbl.text()
        if self._offer(None):
            self._held, self._held_learning = None, False
            self._say(why + " " + tr("The device keeps the model it had."), "error")
        else:
            self._say(why + " " + tr("This device is still being changed to {model}.",
                                     model=_named(self._held)),
                      "error")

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
        self._drop_choice()
        self._source_asked += 1
        asked = self._source_asked
        mode = self.search_type.currentData()
        learning = mode == "learn"
        archive = self._archive_mode()
        self._sources_chips_widget.setVisible(mode == "all")
        self._mfr_label.setVisible(not learning)
        self._mfr_box.setVisible(not learning)
        self._model_section.setVisible(not learning and self._model_section_wanted)
        self._learn_note.setVisible(learning)
        self._status_lbl.setVisible(False)
        self._capabilities.setVisible(False)
        self._say_still_changed()
        if learning:
            self._hand_on(self._to_learn)
        elif archive:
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
                        self, tr("Fetching the device library..."),
                        lambda: load_repo_templates(sync_repository(repository)))
                    self._external_repo_indexes[mode] = build_repo_index(templates)
                except Exception as exc:          # anything at all is said, not swallowed
                    self._external_repo_indexes[mode] = {}
                    self._source_errors[mode] = _said(exc)
                if asked != self._source_asked:
                    return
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
            merged = self._merged_repo_index()
            if asked != self._source_asked:
                return
            self._repo_index = merged
            self._mfr_box.set_choices(sorted(self._repo_index.keys()))
            self._refresh_model_choices(self._mfr_box.text())
            if self._source_errors:            # a source that failed is said, not dropped
                self._status_lbl.setText(" ".join(dict.fromkeys(self._source_errors.values())))
                self._status_lbl.setStyleSheet(
                    log_style.text_colour("error", self._status_lbl))
                self._status_lbl.setVisible(True)
        else:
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
                        self, tr("Opening the online device catalogues..."), open_and_list)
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
        self._drop_choice()
        self._model_box.setText("")
        self._refresh_model_choices(text)

    def _on_mfr_chosen(self, mfr):
        self._on_mfr_typed(mfr)

    def _on_model_typed(self, text):
        self._drop_choice()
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
                        display = base = tr("{model} - catalogue {number}", model=model.name,
                                            number=model.global_device_id)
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
                display = base = tr("{model} - catalogue {number}", model=model.name,
                                    number=model.global_device_id)
            number = 2
            while display in names:
                display, number = f"{base} ({number})", number + 1
            names[display] = model
        self._archive_models = names
        self._model_box.set_choices(list(names))

    def _refresh_model_choices(self, mfr):
        asked = self._asked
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
                    background.call(self, tr("Fetching {maker}'s devices...", maker=m_obj.name),
                                    lambda cat=cat, name=m_obj.name:
                                    cat.models(name, limit=1))
                except Exception as exc:
                    if asked != self._asked:
                        return
                    self._source_errors[mode_key] = _said(exc)
                    continue
                if asked != self._asked:
                    return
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
                background.call(self, tr("Fetching {maker}'s devices...", maker=matched),
                                lambda: self._archive.models(matched, limit=1))
                if asked != self._asked:
                    return
            except LookupError:
                if asked != self._asked:
                    return
                self._model_section_wanted = False
                self._model_section.setVisible(False)
                return
            except Exception as exc:
                logging.getLogger(__name__).warning("devices of %s: %s", mfr, exc)
                if asked != self._asked:
                    return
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
        self._drop_choice()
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
        asked = self._source_asked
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
            archive, manufacturers = background.call(
                self, tr("Opening the online device catalogue..."), open_and_list)
        except Exception as exc:
            logging.getLogger(__name__).warning("opening the IR database: %s", exc)
            if asked != self._source_asked:
                return
            self._archive = None
            message = _said(exc)
            self._status_lbl.setText(message)
            self._status_lbl.setStyleSheet(log_style.text_colour("error", self._status_lbl))
            self._status_lbl.setVisible(True)
            self._mfr_box.set_choices([])
            return
        if asked != self._source_asked:
            return
        self._archive = archive
        self._mfr_box.set_choices([entry.name for entry in manufacturers])
        self._matched_mfr = None
        self._model_section_wanted = False
        self._model_section.setVisible(False)
        # what was typed for another source is looked up in this one
        model = self._model_box.text()
        self._refresh_model_choices(self._mfr_box.text())
        if model and self._matched_mfr and asked == self._source_asked:
            self._model_box.setText(model)

    def _select_archive_model(self, model, catalog=None):
        from ..corpus_provider import NoCodes
        cat = catalog or self._archive
        if not cat:
            return
        asked = self._asked
        try:
            result = background.call(self, tr("Fetching {model}'s commands...", model=model.name),
                                     lambda: cat.materialize(model))
            from .. import device_json
            template = device_json.to_project_device(result["template"], device_id="")
        except NoCodes as exc:
            if asked == self._asked:
                self._offer_learning(model, exc.device)
            return
        except Exception as exc:
            logging.getLogger(__name__).warning("using %s: %s", model, exc)
            if asked != self._asked:
                return
            self._about_choice = True
            self._status_lbl.setText(_said(exc, "use_model"))
            self._status_lbl.setStyleSheet(log_style.text_colour("error", self._status_lbl))
            self._status_lbl.setVisible(True)
            self._capabilities.setVisible(False)
            self._brings_nothing()
            return
        if asked != self._asked:
            return
        template["_template_name"] = model.name
        self._about_choice = True
        self._show_capabilities(result)
        counts = result["counts"]
        self._status_lbl.setText(
            tr("SUCCESS: {device}: {supported} of {all} commands are faithful on {remote} - click "
               "Next",
               device=project_devices.make_and_model(model.manufacturer, model.name),
               supported=counts["supported"], all=counts["source"], remote=self._profile.model))
        self._status_lbl.setStyleSheet(log_style.text_colour("done", self._status_lbl))
        self._status_lbl.setVisible(True)
        self._set_chosen(True)
        self._hand_on(template)

    def _offer_learning(self, model, device):
        """A model the database lists without codes: learn them, or pick another."""
        self._about_choice = True
        name = project_devices.make_and_model(model.manufacturer, model.name)
        learnable = self.search_type.findData("learn") >= 0
        self._status_lbl.setText(
            tr("{model} is in this database without any codes.", model=name) + " "
            + (tr("Click 'Learn its commands' to add it and learn them from its own remote, or "
                  "choose another model.") if learnable
               else tr("Choose another model.")))
        self._status_lbl.setStyleSheet(log_style.text_colour("error", self._status_lbl))
        self._status_lbl.setVisible(True)
        self._capabilities.setVisible(False)
        self._learn_instead = dict(device, _template_name=model.name)
        self._learn_instead_btn.setVisible(learnable)
        self._brings_nothing()

    def _learn_listed_model(self):
        """Go on as "Not listed - learn", keeping the listed make, model and type."""
        device = self._learn_instead
        if device is None:
            return
        self._to_learn = device
        self.search_type.setCurrentIndex(self.search_type.findData("learn"))
        self._to_learn = None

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
                    item.setToolTip(tr("Excluded from the materialized device"))
                self._capabilities.setItem(row, column, item)
        self._capabilities.resizeColumnsToContents()
        self._capabilities.horizontalHeader().setStretchLastSection(True)
        self._capabilities.setVisible(True)

    def _fire(self, t):
        self._about_choice = True
        name = t.get("_template_name") or t.get("label", "?")
        ncmds = len(t.get("commands", []))
        self._status_lbl.setText(trn("SUCCESS: {device} ({n} command) - click Next to continue",
                                     "SUCCESS: {device} ({n} commands) - click Next to continue",
                                     ncmds, device=name))
        self._status_lbl.setStyleSheet(log_style.text_colour("done", self._status_lbl))
        self._status_lbl.setVisible(True)
        self._capabilities.setVisible(False)
        self._set_chosen(True)
        self._hand_on(t)


def _named(template: dict) -> str:
    return (project_devices.make_and_model(template.get("mfr"), template.get("model"))
            or template.get("label") or tr("another model"))


def _said(exc, doing: str = "lookup") -> str:
    """A failure in a status line: problems.explain's words, never the exception's.
    `doing` is "lookup" (searching the database) or "use_model" (fetching a chosen
    model's commands), which says what did not happen."""
    return problems.explain(exc, doing).full
