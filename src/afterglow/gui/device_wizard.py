"""Add a device: find it, name it, and learn its commands when no database has it."""
from ..i18n import tr, trn
from .. import remotes
from . import device_own_work
from .device_commands import CommandsPage
from .device_identity import IdentityPage
from .device_inputs import DeviceInputsPage
from .device_not_saved import _cannot_save
from .device_search import SearchPage, _named
from .device_spec import _attach_copied, _attach_learned, _carry, _portable_if_possible
from .device_timing import TimingPage
from .properties_editor import PropertiesPage
from .sections import StepWizard
from .widgets import _new_id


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
        super().__init__(tr("Add Device") if not existing else tr("Edit Device"), parent)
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
        for name, label in (("search", tr("Find it")), ("identity", tr("Name it")),
                            ("commands", tr("Learn its commands"))):
            if name in self.profile.device_pages:
                self._page_ids[name] = self.add_step(label, self._pages()[name])
        # On the naming page the model's details are already settled; what it brings is
        # said in a line instead.
        self.page_identity.for_adding()
        self.page_search.search_type.currentIndexChanged.connect(self._learning_step)
        self._learning_step()

        # When a model is chosen on the search page, pre-fill the later pages
        self.page_search.template_selected.connect(self._on_template_selected)
        self.page_search.selection_cleared.connect(self._on_selection_cleared)
        self.page_cmds.learned.connect(self._on_learned)
        self._filled = device_own_work.state(self)     # the pages before anything is done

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
        if not self._may_replace(
                tr("Going on with {model} throws these changes away, and they cannot be brought "
                   "back.", model=_named(t)), tr("Use {model}", model=_named(t))):
            return
        t = _portable_if_possible(t)
        self._loaded_tpl = t
        self._inputs = list(t.get("inputs") or [])
        self.page_inputs.load(t)
        # The type decides which properties are worth offering, so it has to reach the
        # Advanced page before the values do.
        self.page_props.set_kind(t.get("type"))
        self.page_props.set_values(t.get("properties") or {})
        self.page_identity.forget_template()     # nothing of a model picked before
        self.page_identity.apply_template(t)
        self.page_cmds.load_template(t)
        self.page_timing.load_template(t)
        # A model listed without codes, going on to be learned, comes with nothing.
        self.page_identity.show_summary(_summary(t) if t.get("commands") else "")
        self._filled = device_own_work.state(self)

    def _may_replace(self, doing, button) -> bool:
        if device_own_work.may_replace(self, self._filled, doing, button):
            return True
        self.page_search.keep()
        return False

    def _on_selection_cleared(self):
        """A device no source has, to be learned: the pages a model filled go back to how
        they opened, so nothing of it reaches the device added in the end."""
        if not self._may_replace(
                tr("Starting a device that is not listed throws these changes away, and they "
                   "cannot be brought back."), tr("Start a new device")):
            return
        blank = self._existing
        self._loaded_tpl = None
        self._inputs = list(blank.get("inputs") or [])
        self.page_cmds.load_template(blank)
        self.page_inputs.load(blank)
        self.page_timing.load_template(blank)
        self.page_props.set_kind(blank.get("type"))
        self.page_props.set_values(blank.get("properties") or {})
        self.page_identity.forget_template()
        self._filled = device_own_work.state(self)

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
    parts = [trn("{n} command", "{n} commands", len(device.get("commands") or []))]
    if device.get("power_on_cmd") and device.get("power_off_cmd"):
        parts.append(tr("power on and off"))
    elif device.get("power_cmd") or device.get("power_on_cmd"):
        parts.append(tr("a power toggle"))
    inputs = device.get("inputs") or []
    cycle = (device.get("input_cycle") or {}).get("values") or []
    if inputs or cycle:
        parts.append(trn("{n} input", "{n} inputs", len(inputs) or len(cycle)))
    return tr("Comes with {what}. Any of it can be changed later with Edit.",
              what=", ".join(parts))
