"""Edit a device: the wizard's pages as sections, any of them open to change.

Saving writes only what was changed (untouched.as_opened), and the rest of the project
follows what the pages did: the renames and removals here are what its activities have to
be told of.
"""
import copy
import json

from ..i18n import later, tr, translated, trn
from ..qt.QtWidgets import QMessageBox

from .. import remotes
from . import device_own_work
from .device_commands import CommandsPage
from .device_identity import IdentityPage
from .device_inputs import DeviceInputsPage
from .device_layout_page import DeviceLayoutPage, apply_pages
from .device_not_saved import _cannot_save
from .device_screen import DeviceScreenPage
from .device_search import SearchPage, _named
from .device_spec import _attach_copied, _attach_learned, _carry, _portable_if_possible
from .device_timing import TimingPage
from .properties_editor import PropertiesEditor
from .sections import SectionDialog

# The editor's sections, in the order they are listed, by the names a profile's
# `interface.device_pages` uses: the ones people come to change, then the ones whose
# values come from the database or the imported configuration and are right as they are.
DEVICE_SECTIONS = (("identity", later("Device"), False), ("commands", later("Commands"), False),
                   ("screen", later("Screen"), False),
                   ("sound", later("Sound"), False), ("picture", later("Picture"), False),
                   ("inputs", later("Power & inputs"), False), ("timing", later("Timing"), True),
                   ("search", later("Change model"), True), ("advanced", later("Advanced"), True))


class DeviceEditor(SectionDialog):
    def __init__(self, templates, parent=None, existing=None, project=None,
                 source_preferences=None):
        super().__init__(tr("Edit Device"), parent)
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
        # its own Sound and Picture pages, on a remote whose profile lists them
        self.layout_pages  = {
            kind: DeviceLayoutPage(kind, self._existing, self.page_cmds.get_commands,
                                   self.page_identity.chosen_type, remote=self.profile)
            for kind in self.profile.device_layout_pages(
                ((project or {}).get("settings") or {}).get("skin"))}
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
                 "timing": self.page_timing, "advanced": self.page_props,
                 **self.layout_pages}
        for name, label, seldom in DEVICE_SECTIONS:
            if name in pages and name in self.profile.device_pages:
                self.add_section(name, translated(label), pages[name], seldom=seldom)

        self.page_search.template_selected.connect(self._on_template_selected)
        self.page_search.selection_cleared.connect(self._on_model_given_up)
        self.page_cmds.learned.connect(self._on_learned)
        # the device as these pages show it before anything is done in them: on Save,
        # what is still so is written as it was loaded (untouched.as_opened)
        try:
            self._opened = json.loads(json.dumps(self._collect(), default=str))
        except Exception:                     # a device the pages cannot say yet
            self._opened = None
        self._filled = device_own_work.state(self)

    def section_shown(self, name):
        if name == "inputs":
            self.page_inputs.refresh_commands(self.page_cmds.renames())
        elif name == "screen" or name in self.layout_pages:
            page = self.layout_pages.get(name, self.page_screen)
            page.follow(self.page_cmds.renames(), self.page_cmds.removed())
            page.refresh()

    def renames(self) -> dict:
        """{old: new} for the commands renamed in this editor, which the project's
        activities have to follow (DevicesTab.edit_device)."""
        return self.page_cmds.renames()

    def _on_learned(self):
        """Refresh the summary after a portable waveform was learned."""
        self.page_identity.refresh_protocol()

    def _on_template_selected(self, t):
        if not device_own_work.may_replace(self, self._filled,
                tr("Changing to {model} throws these changes away, and they cannot be brought "
                   "back.", model=_named(t)), tr("Change to {model}", model=_named(t))):
            self.page_search.keep()
            return
        # Picking a model here replaces the device. Remembering which one is the whole
        # point: without it the pages showed the new model's commands while _collect
        # went on carrying the old model's codes, and the build stopped with dozens of
        # commands that had no code at all.
        self._loaded_tpl = t
        self._fill(t)

    def _on_model_given_up(self):
        """The model picked is not wanted after all: the device as it was opened. Its
        name and IR output are the owner's, as they are when a model is picked."""
        if self._loaded_tpl is None:
            return
        if not device_own_work.may_replace(self, self._filled,
                tr("Going back to the old model throws these changes away, and they cannot be "
                   "brought back."), tr("Go back")):
            self.page_search.keep()
            return
        self._loaded_tpl = None
        self._fill(self._existing)

    def _fill(self, t):
        # The type decides which properties are worth offering, so it has to reach the
        # Advanced page before the values do. A model without properties clears the old
        # model's: its disc count stayed with a player that has none.
        self.page_props.set_kind(t.get("type"))
        self.page_props.set_values(t.get("properties") or {})
        self.page_identity.forget_template(keep_name=True)
        if self._loaded_tpl is not None:
            self.page_identity.apply_template(t, keep_name=True)
        self.page_cmds.load_template(t)
        for page in (self.page_screen, *self.layout_pages.values()):
            page.load(t)
        self.page_timing.load_template(t)
        self.page_inputs.load(t)
        self._filled = device_own_work.state(self)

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
            QMessageBox.warning(self, tr("Inputs"), problem)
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
                + ["  " + tr("input {name} - {where}", name=name, where=where)
                   for name, places in sorted(inputs.items()) for where in places])
            if self._loaded_tpl:
                title = tr("Some commands in use are not in this model")
                intro = tr("{model} has no equivalent of these commands, which the project uses:",
                           model=self._loaded_tpl.get("model") or tr("The new model"))
            else:
                title = (tr("Some removed commands and inputs are in use") if lost and inputs
                         else tr("Some removed commands are in use") if lost
                         else tr("Some removed inputs are in use"))
                intro = (tr("These commands and inputs are removed, and the project still uses "
                            "them:") if lost and inputs else
                         tr("These commands are removed, and the project still uses them:") if lost
                         else tr("These inputs are removed, and the project still uses them:"))
            defaulted = self._keys_defaulted()
            back = (" " + trn("{n} key goes back to its default.",
                              "{n} keys go back to their defaults.", defaulted)
                    if defaulted else "")
            answer = QMessageBox.warning(
                self, title,
                f"{intro}\n\n{listed}\n\n"
                + tr("Saving takes each of them out of the places listed: a step or a favourite "
                     "goes, a screen button leaves its place empty.") + back
                + "\n\n" + tr("Save anyway?"),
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
            self.page_screen.follow(renames, cmds.removed())
            self.page_screen.apply(spec)
        for page in self.layout_pages.values():
            page.follow(renames, cmds.removed())
        apply_pages(self.layout_pages, spec)
        spec["signals"] = cmds.updated_signals(command_rows)
        _attach_learned(spec, self._existing, cmds.learned_captures())
        _attach_copied(spec, cmds._copied_definitions)
        from .. import device_json
        device_json.integer_parameters(spec)
        project_devices.validate(spec)
        return spec
