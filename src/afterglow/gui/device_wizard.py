"""Add and edit a device: search, import, learn commands."""

import copy
import json
import logging

from ..qt.QtWidgets import QMessageBox

from .. import problems, remotes
from .device_commands import CommandsPage
from .device_identity import IdentityPage
from .device_inputs import DeviceInputsPage
from .device_screen import DeviceScreenPage
from .device_search import SearchPage
from .device_spec import _attach_copied, _attach_learned, _carry, _portable_if_possible
from .device_timing import TimingPage
from .properties_editor import PropertiesEditor, PropertiesPage
from .sections import SectionDialog, StepWizard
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
