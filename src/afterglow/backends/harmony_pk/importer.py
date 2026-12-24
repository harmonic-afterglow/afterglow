"""Import an extracted Harmony PK XML tree into the portable project model.

Native XML, IrProto indexes and SsIr table positions exist only while this module reads
them. Known commands leave as semantic protocol signals, learned commands as portable
waveforms, and undecoded commands as explicitly backend-opaque evidence.
"""
import xml.etree.ElementTree as ET
import hashlib
import json
import os
import glob
import html
import re

from ...i18n import tr, trn
from ... import ir_signal
from ...preferences import read as read_preferences
from ..v1 import default_out_file
from .rf import extract_rf
from . import ssir, states as states_mod

def parse_action_id(action_id):
    if not action_id: return None, None
    parts = action_id.split('_')
    if len(parts) >= 2:
        return parts[0], '_'.join(parts[1:-1])
    return None, None

def _unescaped(element, path) -> str:
    """The text at `path`, unescaped; "" when the element or its text is absent. For what
    a configuration may leave out - a label, a favourite's picture - and Logitech's own
    files do."""
    return html.unescape(element.findtext(path) or "")


def _is_digit_key(command: str, digit: str) -> bool:
    """Whether `command` is the key for `digit`, by either name devices give it."""
    return command in (digit, f"Number{digit}")


def parse_action(action_elem):
    """One <Action> -> an action step, or None if it is not one we can express.

    Four of the firmware's five operations are represented (SendFlush appears in no
    real config, so there is nothing to import). Each one dropped here is a step that
    silently disappears from a macro, an activity's enter actions, or its leave
    actions - which is how a Hold became a Press and a "set the TV to HDMI 1" step
    vanished from the middle of a sequence.
    """
    op = action_elem.find('Operation')
    if op is None: return None
    op_name = op.findtext('Name')

    def param(name):
        found = op.find(f'Parameter[@name="{name}"]')
        return found.text if found is not None else None

    if op_name == 'SendCommand':
        did, cmd = param("DeviceId"), param("Command")
        if did is None or cmd is None:
            return None
        # Modifier is part of the step: Press and Hold are different behaviours, and
        # Hold is the more common of the two in real configurations.
        #
        # So is Duration: a `Press` carrying `Duration=2000` is a two-second hold. Four
        # appear in the donor configurations, one of them the Panasonic TX-P42VT20E's
        # power off, a set that needs a long press to turn off at all. Discarding it
        # turns that into a tap that does nothing.
        modifier = param("Modifier") or "Press"
        duration = param("Duration")
        step = ["command", did, html.unescape(cmd)]
        if duration is not None and duration.isdigit() and int(duration) > 0:
            return step + [modifier, int(duration)]
        return step + [modifier] if modifier != "Press" else step
    elif op_name == 'SendDelay':
        ms = param("Delay")
        return ["delay", param("DeviceId"), int(ms)] if ms else None
    elif op_name == 'SetValue':
        did, state, val = param("DeviceId"), param("State"), param("Value")
        if did is None or state is None or val is None:
            return None
        # Any state, not just Input: a television is switched by setting InputType, so
        # narrowing this to Input would discard those steps.
        if state == "Input":
            return ["input", did, html.unescape(val)]
        return ["state", did, state, html.unescape(val)]
    elif op_name == 'SendNumber':
        val = param("Value")
        return ["number", param("DeviceId"), val] if val else None
    return None




def _heard(notes, note: str) -> None:
    """A problem the import met: printed, as it always was, and kept for Import
    Complete when the caller collects them (``notes``) - in a windowed application the
    printed line reached nobody (first sweep #21)."""
    print(f"Warning: {note}")
    if notes is not None:
        notes.append(note)


def protocol_table(extracted_dir, notes=None):
    """Return runtime block identities and transient unknown-block definitions.

    Generated portable families are recognized semantically by their VM-proven native
    output. Everything else is extracted from this very payload and made self-contained;
    importing a remote therefore does not require a shipped donor-block catalogue.
    """
    path = os.path.join(extracted_dir, "userconfig", "IrProto.bin")
    if not os.path.exists(path):
        return {}, {}
    from . import irproto, native_registry, protocol_json
    try:
        payload = irproto.read_payload(path)
        blocks, starts = irproto.parse_proto(payload)
    except Exception as exc:
        _heard(notes, tr("the protocol table (IrProto.bin) could not be read, so commands that "
                         "use it stay this remote's own codes: {reason}", reason=exc))
        return {}, {}
    generated = native_registry.catalog()
    found = {}
    definitions = {}
    unusable: dict[str, str] = {}
    for index, (block, position) in enumerate(zip(blocks, starts)):
        for block_id, spec in generated.items():
            if protocol_json.encode(spec, position) == block:
                found[index] = block_id
                break
        else:
            try:
                definition = protocol_json.extract_definition(
                    block, payload, position,
                    name=f"Imported native protocol {index}")
            except ValueError as exc:
                # One unusable block must not cost the whole configuration. This function
                # already tolerates a malformed *table* with a warning; letting a single
                # unrecognised *block* abort the import was the opposite policy applied
                # to the smaller failure, and it cost a real config: `my-remote.ezhex`
                # has seven blocks, one of which the carrier VM also refuses to run, and
                # importing it returned nothing at all rather than the other six devices.
                #
                # Record the block by its own digest so commands that use it keep a
                # stable identity and stay backend-opaque. They carry their original
                # Code, so they survive a round trip; the builder refuses them by name
                # if someone later tries to rebuild that device.
                block_id = hashlib.sha256(block).hexdigest()[:12]
                _heard(notes, tr("protocol block {number} ({name}) cannot be made self-contained: "
                                 "{reason}. Its commands stay this remote's own codes.",
                                 number=index, name=block_id, reason=exc))
                unusable[block_id] = str(exc)
                found[index] = block_id
                continue
            block_id = definition["id"]
            prior = definitions.get(block_id)
            if (prior is not None
                    and protocol_json.encode(prior) != protocol_json.encode(definition)):
                raise ValueError(f"conflicting imported native protocol {block_id}")
            found[index] = block_id
            if prior is None:
                definitions[block_id] = definition
    _warn_unrunnable_blocks(extracted_dir, payload, found, notes)
    return found, definitions


def _report_unpromotable(unpromotable: dict[str, tuple[str, int]], notes=None) -> None:
    """Say loudly when a dumped protocol block would not become a portable one.

    Every native block in this project is meant to be an *intermediate*: importing a
    configuration converts it to a portable protocol definition, and building emits from
    that. Conversion is proved rather than assumed - `promote()` runs the source block and
    the rebuilt one through the carrier VM and requires the same emission at several
    held-key counts - and it succeeds on all 29 blocks across the donor configurations
    here and on all 675 protocol families the Logitech archive defines.

    So a failure is not an expected shape this tool does not handle yet. It is a defect,
    in a construct nothing available here contains, and the only way it gets fixed is if
    the person holding that file says so.

    Swallowing the error imports the commands as opaque native codes with nothing
    reporting that a conversion failed. They are still imported - refusing would leave
    someone unable to read their own remote for the sake of a purity the file cannot be
    blamed for - but the failure has to be impossible to miss.
    """
    if not unpromotable:
        return
    commands = sum(count for _reason, count in unpromotable.values())
    if notes is not None:
        notes.append(tr(
            "{blocks} could not be converted to a portable protocol, affecting {commands}: they "
            "still work on this remote but cannot be moved to another one. This is a fault in "
            "Afterglow - please report it with the file you imported.",
            blocks=trn("{n} protocol block", "{n} protocol blocks", len(unpromotable)),
            commands=trn("{n} command", "{n} commands", commands)))
    print()
    print("=" * 72)
    print(f"ERROR: {len(unpromotable)} protocol block(s) in this configuration could not "
          f"be converted")
    print(f"       to a portable protocol, affecting {commands} command(s).")
    print()
    for block_id, (reason, count) in sorted(unpromotable.items()):
        print(f"  block {block_id} ({count} command(s))")
        print(f"      {reason}")
    print()
    print("  This is a bug in Afterglow, not in your remote or your configuration.")
    print("  Every block in every configuration and every protocol family tested so far")
    print("  converts, so yours contains something no available sample does.")
    print()
    print("  Please open an Issue in the Afterglow repository and attach the .ezhex you")
    print("  imported. That file is the only way this can be diagnosed and fixed.")
    print()
    print("  Your commands were still imported and will still work on this remote. They")
    print("  are carried as native codes, which means they cannot be moved to a different")
    print("  remote until the conversion is fixed.")
    print("=" * 72)
    print()


def _warn_unrunnable_blocks(extracted_dir, payload, found, notes=None) -> None:
    """Report blocks whose own Codes will not execute in our carrier VM.

    Block 1 of `my-remote.ezhex` declares a 109-bit data frame while all 65 of its Codes
    carry 32 bits, so the VM runs out of command data. **The VM is right and the block is
    malformed**, on two independent grounds:

    * Across every configuration available here, a data frame wider than 64 bits appears
      only in `my-remote.ezhex` and `ui-test-manual.ezhex` (109 bits) and in
      `test_remote_step1_mod.ezhex` (65,519 - plainly garbage). No pristine Logitech dump
      contains one.
    * `harmony900tools`, written independently against the same format, carries a code as
      a `uint64_t` and converts it with `u64tobits(bitCount, data)`. A 109-bit data frame
      cannot be represented in that model at all.

    That write-up also confirms the element layout Afterglow uses, field for field: bit
    count, toggle position, frame period, Ctrl0/Ctrl1 (our alphabet size and words per
    symbol), then Payload/SoF/EoF pointers. Their offsets are quoted `+13` where this project's are
    `+5` purely because their raw view keeps the 8-byte outer header we strip first.

    Still a warning rather than a refusal, but for a different reason than first written:
    rebuilding emits the same block with the same Codes, so it reproduces exactly the
    behaviour the file already had and makes nothing worse, while refusing would drop a
    whole device. The commands are preserved either way.
    """
    import collections
    import xml.etree.ElementTree as ET

    from . import ir_vm

    path = os.path.join(extracted_dir, "userconfig", "UserConfiguration.xml")
    if not os.path.exists(path):
        return
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return
    per = collections.defaultdict(list)
    for command in root.iter("Command"):
        data = command.find("Data")
        if data is None:
            continue
        index, code = data.find("Protocol"), data.find("Code")
        if index is not None and code is not None and code.text:
            per[(index.text or "").strip()].append(code.text.strip())

    for index, block_id in sorted(found.items()):
        codes = per.get(str(index), [])
        if not codes:
            continue
        failures = 0
        for code in codes:
            try:
                ir_vm.simulate_transmission(payload, code)
            except Exception:
                failures += 1
        if failures == len(codes):
            _heard(notes, trn("protocol block {number} ({name}) is malformed - its {n} command "
                              "does not execute in the carrier VM, because the block asks for "
                              "more data bits than its Code carries. It is imported and rebuilt "
                              "unchanged, so nothing is lost and nothing is made worse, but this "
                              "device is unlikely to have ever worked on the remote.",
                              "protocol block {number} ({name}) is malformed - none of its {n} "
                              "commands execute in the carrier VM, because the block asks for "
                              "more data bits than its Codes carry. They are imported and "
                              "rebuilt unchanged, so nothing is lost and nothing is made worse, "
                              "but this device is unlikely to have ever worked on the remote.",
                              failures, number=index, name=block_id))


def protocol_map(extracted_dir):
    """``{runtime index: block id}`` for compatibility with reporting callers."""
    return protocol_table(extracted_dir)[0]


def action_lists(extracted_dir, notes=None):
    """`{name: [action-step, ...]}` from ActionLists.xml.

    A soft button can point at a named ActionList instead of a single command - that is
    how a macro button ("TV + Guide") is stored. Without reading these, such buttons are
    seen as unparseable and silently dropped.
    """
    out = {}
    # the 900 keeps them in a file of their own; the 1100 at the top of its
    # UserConfiguration.xml, as every Logitech 1100 configuration does
    for name in ("ActionLists.xml", "UserConfiguration.xml"):
        path = os.path.join(extracted_dir, "userconfig", name)
        if not os.path.exists(path):
            continue
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as exc:
            if name == "ActionLists.xml":
                _heard(notes, tr("the macros (ActionLists.xml) could not be read, so buttons and "
                                 "keys that run several steps are left out: {reason}",
                                 reason=exc))
            continue
        for lst in root.findall("ActionList"):
            key = lst.attrib.get("name")
            steps = [step for step in (parse_action(a) for a in lst.findall("Action"))
                     if step]
            # the 1100 also lists each single command, named after it - "<device>_<command>
            # _Hold": that is the button's one command, not a macro
            if (name == "UserConfiguration.xml" and len(steps) == 1
                    and steps[0][0] == "command"
                    and tuple(steps[0][1:3]) == parse_action_id(key)):
                continue
            if key and steps:
                out.setdefault(key, steps)
    return out


class _HarmonyPkImport:
    """One extracted Harmony PK tree, read into the portable project model.

    The steps below were a single 440-line function. Its locals - the protocol table,
    the macro map, the recorded waveform table, the promoted definitions - were each
    needed by several steps at once, which is what kept them in one scope. As fields
    they can be read one step at a time, and the blocks this refuses to promote have
    somewhere to be counted rather than being dropped silently.

    Format reference: docs/harmony_pk/configuration.md
    """

    def __init__(self, extracted_dir, out_file=None):
        self._extracted_dir = extracted_dir
        # Blocks this import could not promote to a portable definition, by block id:
        # why, and how many Codes selected it. Reported, never discarded quietly.
        self.rejects: dict[str, tuple[str, int]] = {}
        xml_path = os.path.join(self._extracted_dir, 'userconfig', 'UserConfiguration.xml')
        tree = ET.parse(xml_path)
        self._root = tree.getroot()


        base = os.path.basename(os.path.normpath(self._extracted_dir)).replace('_extracted', '')
        self._project = {
            "devices": [],
            "activities": [],
            "assets": [],
            "settings": {
                "out_file": out_file or default_out_file(base),
            }
        }
        # Which IrProto block each runtime protocol index refers to, resolved once.
        # what the module's readers meet, for Import Complete (notes)
        self.heard: list[str] = []
        self._ir_proto_map, self._imported_protocols = protocol_table(self._extracted_dir,
                                                                      self.heard)
        self._macros = action_lists(self._extracted_dir, self.heard)
        # Recorded waveforms, for commands no protocol describes. Carried with the device
        # that uses them: without this its buttons import as codes pointing at nothing.
        ssir_path = os.path.join(self._extracted_dir, "userconfig", "SsIr.bin")
        # A "Device Sequence" controller (the Harmony 1100) plays every command back
        # from SsIr.bin, which then has a different layout altogether.
        self._sequences = None
        self.sequence_rejects: dict[str, str] = {}
        # Elements left out for lacking what identifies them - a device with no Id, a
        # command with no Code - each said, for the import to report.
        self.skipped: list[str] = []
        if self._root.findtext("Controller/Type") == "Device Sequence":
            from . import ssir_sequence
            with open(ssir_path, "rb") as handle:
                self._sequences = ssir_sequence.parse(handle.read())
            self._raw_waveforms = []
            return
        try:
            self._raw_waveforms = ssir.read(ssir_path) if os.path.exists(ssir_path) else []
        except ValueError as exc:
            _heard(self.heard, tr("the recorded codes (SsIr.bin) could not be read, so commands "
                                  "recorded there are left out: {reason}", reason=exc))
            self._raw_waveforms = []

    def project(self) -> dict:
        """The portable project this configuration describes."""
        self._read_protocol_meta()
        self._promote_unknown_blocks()
        self._read_settings()
        self._read_assets()
        self._read_devices()
        self._read_activities()
        self._mend_commands_devices_lack()
        if self.sequence_rejects:
            print(f"Warning: {len(self.sequence_rejects)} command(s) could not be read "
                  "from their recorded sequences and were left out:")
            for name, why in sorted(self.sequence_rejects.items()):
                print(f"  {name}: {why}")
        if self.skipped:
            print(f"Warning: {len(self.skipped)} item(s) were incomplete and left out:")
            for why in self.skipped:
                print(f"  {why}")
        return self._project

    def _mend_commands_devices_lack(self) -> None:
        """Keys, buttons and steps that send a device a command it does not have.

        Logitech's configurations have none; older Afterglow builds bound the number keys
        to "Number0".."Number9" on devices whose own are "0".."9", and the build now
        refuses such a project. A number key is pointed at the device's own digit
        (builder/actions.digit_command). Anything else that names a missing command is
        left out by the rule of its place - a key then does what the activity's keys
        usually do - and said: steps first, as leaving one out changes what an activity
        or a device does more than a key does."""
        from ... import project_references as refs
        from ...applog import LOG
        from .builder.actions import digit_command

        project = self._project
        devices = {refs.canonical(d.get("id")): d for d in project["devices"]}

        def lacking():
            return [ref for ref in refs.dangling(project)
                    if ref.kind == refs.COMMAND and ref.device in devices]

        for ref in lacking():
            found = re.fullmatch(r"Number(\d)", str(ref.name or ""))
            own = found and digit_command(devices[ref.device], found.group(1))
            if own:
                ref.set(own)
                LOG.info("import: %s sent %r, which its device calls %r", ref.where,
                         ref.name, own)
        left = lacking()
        if not left:
            return
        said = []
        for ref in left:
            device = devices[ref.device].get("label") or ref.device
            what = {"place": ref.where, "command": ref.name, "device": device}
            if ref.container == "hard_macros":
                kind, line = 2, tr(
                    "{place} sent '{command}' to '{device}', which has no such command - left "
                    "out; the key does what the activity's keys usually do", **what)
            elif ref.container in ("soft_buttons", "screen_groups", "image_buttons"):
                kind, line = 1, tr("{place} sent '{command}' to '{device}', which has no such "
                                   "command - left out", **what)
            else:
                kind, line = 0, tr("A step was left out: {place} sent '{command}' to "
                                   "'{device}', which has no such command - left out", **what)
            said.append((kind, line))
            LOG.warning("import: %s", line)
        before = refs.empties(project)      # a key set to do nothing stays so
        for ref in reversed(left):          # last first: a drop does not move the rest
            ref.drop()
        refs.tidy(project, before)
        self.mended = [line for _kind, line in sorted(said, key=lambda s: s[0])]

    def notes(self) -> list[str]:
        """What this import left out, and why, for the person importing."""
        notes = list(getattr(self, "mended", []))        # first: they change what it does
        notes += list(getattr(self, "heard", [])) + list(self.skipped)
        notes += [tr("{command}: left out, its recorded sequence could not be read ({reason})",
                     command=name, reason=why)
                  for name, why in sorted(self.sequence_rejects.items())]
        return notes

    def _sequence_signal(self, command, device_label: str):
        """A Press/Hold sequence command as a portable waveform.

        The waveform is the first frame of the press, which is what any other remote
        needs; Logitech's sequences ride along whole as native evidence, so rebuilding
        for this remote writes back exactly what was read - toggle variants, lead-in
        silences and repeat points included. Returns None when it cannot be read, with
        the reason recorded.
        """
        from . import NAME, ssir_sequence
        name = command.findtext("Name")
        found = {}
        for phase in ("Press", "Hold"):
            device = command.findtext(f"Data/{phase}/DeviceIndex")
            index = command.findtext(f"Data/{phase}/SequenceIndex")
            if device is None or index is None:
                continue
            try:
                found[phase.lower()] = self._sequences[int(device)][int(index)]
            except (ValueError, IndexError):
                self.sequence_rejects[f"{device_label} / {name}"] = tr(
                    "{phase} points at device {device}, sequence {number}, which SsIr.bin does "
                    "not have", phase=phase, device=device, number=index)
                return None
        if "press" not in found:
            self.sequence_rejects[f"{device_label} / {name}"] = tr("no Press sequence")
            return None
        native = {"format": "device-sequence",
                  **{phase: sequence.to_native() for phase, sequence in found.items()}}
        pulses = ssir_sequence.first_frame(found["press"])
        provenance = {"kind": "imported-config", "backend": NAME}
        if not pulses:
            return ir_signal.backend_opaque({NAME: native}, name=name,
                                            provenance=provenance)
        return ir_signal.waveform(pulses, name=name, carrier_hz=found["press"].carrier_hz,
                                  provenance=provenance, native={NAME: native})

    def _read_protocol_meta(self):
        # Per-protocol metadata from <Protocols>: an RC5/RC6-family protocol declares
        # which bit is its toggle bit, and the remote flips it between presses so the
        # device can tell a second press from a held key. Dropping it made repeated
        # presses read as one. Keyed by block id, because the index is a position.
        by_index = self._ir_proto_map
        self._protocol_meta = {}
        for element in self._root.findall("Protocols/Protocol"):
            index = element.attrib.get("index")
            block_id = by_index.get(int(index)) if index and index.isdigit() else None
            if block_id is None:
                continue
            inner = "".join(ET.tostring(child, encoding="unicode") for child in element)
            if inner:
                self._protocol_meta[block_id] = inner
        if self._protocol_meta:
            self._project["protocol_meta"] = self._protocol_meta

    def _promote_unknown_blocks(self):
        # An unknown block can only be understood together with every Code that selects it:
        # the block supplies carrier elements while each Code supplies element order,
        # lifecycle stages and payload bits. Promote the pair once, before devices are
        # migrated. Any structural or VM-proof failure simply leaves the existing opaque
        # import path in charge.
        #
        # RC5/RC6 blocks are promoted too. They were once kept native "until their
        # companion XML metadata has a portable representation" - the `<Protocols>`
        # `ToggleBit1` - and it has one: the program declares the same toggle position,
        # `promote` carries it as the portable `toggle` state, and a 900 build writes the
        # XML back from the block (`builder.assemble._toggle_declarations`). Kept native,
        # every RC6 command (Xbox, Media Center) could be rebuilt for a 900 and nothing
        # else: the 1100 and the One need pulses, which only a portable protocol gives.
        from . import native_portable, native_registry
        from .backend import _decode_protocol_code
        # A block byte for byte one Afterglow generates is recognised as that and has no
        # reconstructed definition; its Codes are promoted with the generated program, so
        # one Logitech framed its own way (a Sony 15 sent once per press) still arrives
        # portable. Codes the protocol's own decoder reads are left to it.
        generated = native_registry.catalog()
        programs = dict(self._imported_protocols)
        codes_by_block = {}
        for command in self._root.findall("Device/Commands/Command"):
            proto_text = command.findtext("Data/Protocol")
            code = command.findtext("Data/Code")
            if proto_text is None or code is None:
                continue
            try:
                proto_index = int(proto_text)
            except ValueError:
                continue
            block_id = self._ir_proto_map.get(proto_index)
            if block_id in self._imported_protocols:
                codes_by_block.setdefault(block_id, []).append(code)
            elif block_id in generated and _decode_protocol_code(block_id, code) is None:
                programs.setdefault(block_id, generated[block_id])
                codes_by_block.setdefault(block_id, []).append(code)
        self._promoted_protocols = {}
        for block_id, codes in codes_by_block.items():
            try:
                self._promoted_protocols[block_id] = native_portable.promote(
                    programs[block_id], codes)
            except native_portable.PromotionError as exc:
                self.rejects[block_id] = (str(exc), len(codes))
        _report_unpromotable(self.rejects, self.heard)

    def _remote(self):
        """The profile this configuration is for: its header says, else the default."""
        from ... import remotes
        header = os.path.join(self._extracted_dir, ".ezhex_header")
        if os.path.isfile(header):
            with open(header, "rb") as handle:
                return remotes.identify(handle.read())
        return remotes.default()

    def _identity(self):
        from ... import remotes
        header = os.path.join(self._extracted_dir, ".ezhex_header")
        if not os.path.isfile(header):
            return {}
        with open(header, "rb") as handle:
            return remotes.identity_of(handle.read())

    def _read_settings(self):
        rf = extract_rf(self._extracted_dir)
        if rf:
            self._project["settings"]["rf"] = rf
        # One remote sold under several model numbers (the 1100 is skin 62 and 63) or
        # board revisions (0.3, 0.5) is built for the one this remote carries, not the
        # profile's first.
        identity, remote = self._identity(), self._remote()
        skin, board = identity.get("skin"), identity.get("board")
        if skin is not None and skin != remote.skin:
            self._project["settings"]["skin"] = skin
        if isinstance(board, str) and board != remote.board \
                and remote.same_board(board, remote.board):
            self._project["settings"]["board"] = board
        self._project["settings"].update(
            read_preferences(self._extracted_dir, self._remote()))
    
        # Whose remote this is. Carried so a re-import round-trips the owner's name; the
        # account/login ids that sat beside it are not read - they addressed a service that
        # no longer exists, and nothing in a build needs them.
        user = self._root.find("User/Presentation")
        if user is not None:
            for element, key in (("FirstName", "first_name"), ("LastName", "last_name")):
                found = user.find(element)
                if found is not None and found.text:
                    self._project["settings"][key] = html.unescape(found.text)
            
        time_fmt = self._root.find("User/Properties/Property[@name='TimeDisplayFormat']")
        if time_fmt is not None:
            self._project["settings"]["time_format"] = time_fmt.text
        
        locale = self._root.find("User/Properties/Property[@name='LocaleId']")
        if locale is not None:
            self._project["settings"]["locale"] = locale.text

    def _read_assets(self):
        # 2. Extract Assets
        image_dir = os.path.join(self._extracted_dir, 'userconfig', 'image')
        if os.path.exists(image_dir):
            for img in glob.glob(os.path.join(image_dir, '*')):
                basename = os.path.basename(img)
                self._project["assets"].append({
                    "name": basename,
                    "source": os.path.join(self._extracted_dir, 'userconfig', 'image', basename)
                })

    def _read_devices(self):
        # 3. Extract Devices
        for d in self._root.findall('Device'):
            did = d.findtext('Id')
            if not did:
                self.skipped.append(
                    tr("a device with no Id ({name}) was left out",
                       name=_unescaped(d, "Presentation/Label") or tr("unnamed")))
                continue
            dev = {
                "id": did,
                "type": d.findtext('Type') or "",
                "mfr": _unescaped(d, 'Manufacturer'),
                "model": _unescaped(d, 'Model'),
                "label": _unescaped(d, 'Presentation/Label'),
                "raw_codes": {},
                "commands": []
            }
            shown = dev["label"] or dev["model"] or did
        
            # Absent is not false. The remote powers a device from an activity only when
            # AlwaysOn is exactly false; a device with no AlwaysOn at all - a camera, a
            # bank of radio sockets - is never touched. None keeps that third state.
            dev["always_on"] = None
            props_node = d.find('Properties')
            if props_node is not None:
                properties = {}
                for p in props_node.findall('Property'):
                    name = p.attrib.get('name')
                    properties[name] = p.text
                    if name == 'AlwaysOn':
                        dev["always_on"] = ((p.text or "").lower() == 'true')
                if properties:
                    dev["properties"] = properties
        
            # The device's state machine and number entry, carried whole. The convenience
            # fields below are a *view* of it for the interface - the block itself is what
            # gets rebuilt, so a state this self._project has never heard of still survives.
            parsed_states = states_mod.parse_states(d)
            if parsed_states:
                dev["states"] = parsed_states
                power = states_mod.power_commands(parsed_states)
                if "delay" in power:
                    dev["power_delay"] = power["delay"]
                if power.get("on"):
                    dev["power_on_cmd"] = power["on"]
                if power.get("off"):
                    dev["power_off_cmd"] = power["off"]
                if power.get("toggle"):
                    dev["power_cmd"] = power["toggle"]
                found = states_mod.input_list(parsed_states)
                if found:
                    dev["inputs"] = found
                stepping = states_mod.input_cycle(parsed_states)
                if stepping:
                    dev["input_cycle"] = stepping

            numeric = states_mod.parse_numeric(d)
            if numeric is not None:
                dev["numeric"] = numeric

            cmds = d.find('Commands')
            command_protocol_indexes = {}
            sequence_signals = {}
            if cmds is not None:
                props = cmds.find('Properties')
                if props is not None:
                    timing = {"PressPreSilence": "press_presilence",
                              "PressInterKey": "press_interkey",
                              "HoldPreSilence": "hold_presilence",
                              "HoldInterKey": "hold_interkey"}
                    for p in props.findall('Property'):
                        pname = p.attrib.get('name')
                        # Map to the keys build_config expects
                        if pname in timing:
                            try:
                                dev[timing[pname]] = int(p.text)
                            except (TypeError, ValueError):
                                self.skipped.append(
                                    tr("{device}: its {setting} ({value}) is not a number and "
                                       "was left out", device=shown, setting=pname,
                                       value=repr(p.text)))
            
                for c in cmds.findall('Command'):
                    cname = c.findtext('Name')
                    if not cname:
                        self.skipped.append(tr("{device}: a command with no name was left out",
                                               device=shown))
                        continue
                    if self._sequences is not None:
                        signal = self._sequence_signal(c, dev["label"] or did)
                        if signal is not None:
                            sequence_signals[cname] = signal
                            dev["commands"].append([cname, cname, "00", "00", None])
                        continue
                    # <Protocol>-1</Protocol> marks a raw command: it has no protocol block,
                    # its Code indexes SsIr.bin instead. Taking the device's protocol from
                    # one of those loses the protocol its other commands really use.
                    code = c.findtext('Data/Code')
                    try:
                        this_proto = int(c.findtext('Data/Protocol'))
                    except (TypeError, ValueError):
                        this_proto = None
                    if code is None or this_proto is None:
                        self.skipped.append(
                            tr("{device}: {command} has no code and was left out",
                               device=shown, command=cname) if code is None else
                            tr("{device}: {command} has no protocol and was left out",
                               device=shown, command=cname))
                        continue
                    if this_proto >= 0:
                        command_protocol_indexes[cname] = this_proto
                    dev["raw_codes"][cname] = code
                    dev["commands"].append([cname, cname, "00", "00", None])
                
            command_protocols = {
                name: self._ir_proto_map[index]
                for name, index in command_protocol_indexes.items()
                if index in self._ir_proto_map
            }
            if command_protocols:
                dev["command_protocols"] = command_protocols
                distinct = set(command_protocols.values())
                if len(distinct) == 1:
                    dev["protocol"] = next(iter(distinct))
                definitions = {
                    block_id: self._imported_protocols[block_id]
                    for block_id in distinct if block_id in self._imported_protocols
                }
                if definitions:
                    dev["protocol_definitions"] = definitions
            
            soft_map = {}
            hard_map = {}
            icon_map = {}
            # The device's own page, as the configuration lays it out: Logitech shows a
            # chosen few commands, in an order of its own and with gaps, and sometimes
            # one command twice under two names. Rebuilding it from the command list put
            # every command on the page in file order.
            placed = {}
            for cg in d.findall('Presentation/ControlGroup'):
                if cg.attrib.get('name') == 'Misc':
                    for btn in cg.findall('Button'):
                        label = _unescaped(btn, 'Label')
                        _, cmd = parse_action_id(btn.findtext('ActionId'))
                        if cmd:
                            soft_map.setdefault(cmd, label)
                            icon = btn.find('Icon')
                            if icon is not None and icon.text:
                                icon_map.setdefault(cmd, icon.text)
                            try:
                                position = int(btn.findtext('Position'))
                            except (TypeError, ValueError):
                                position = len(placed) and max(placed) + 1
                            while position in placed:
                                position += 1
                            placed[position] = [cmd, label] + (
                                [icon.text] if icon is not None and icon.text else [])
                elif cg.attrib.get('name') == 'HardButtons':
                    for btn in cg.findall('Button'):
                        hname = btn.attrib.get('name')
                        _, cmd = parse_action_id(btn.findtext('ActionId'))
                        # One command may sit on several keys - a set-top box that puts
                        # Menu on both Menu and Exit, or PlayPause on both Play and Pause.
                        # Assigning rather than collecting kept whichever came last in the
                        # file and left the other key dead on the device page.
                        if hname and cmd:
                            hard_map.setdefault(cmd, []).append(hname)

            # Merge soft and hard labels into commands array
            # commands format: [name, label, addr, code, hardslot]
            new_cmds = []
            for c in dev["commands"]:
                cname = c[0]
                label = soft_map.get(cname, cname)
                # A list only when there really is more than one key, so the ordinary
                # one-key command keeps the plain string every other reader expects.
                slots = hard_map.get(cname) or []
                hardslot = slots[0] if len(slots) == 1 else (slots or None)
                new_cmds.append([cname, label, "00", "00", hardslot])
            dev["commands"] = new_cmds
            if icon_map:
                dev["icons"] = icon_map
            known = {c[0] for c in new_cmds}
            dev["screen_buttons"] = [
                placed[position] if placed.get(position, [None])[0] in known else None
                for position in range(max(placed) + 1 if placed else 0)]
            used = {}
            for cmd_name, code in dev["raw_codes"].items():
                index = ssir.raw_index(code)
                if index is not None and index < len(self._raw_waveforms):
                    used[str(index)] = ssir.decode_capture(
                        self._raw_waveforms[index], name=f"{dev['label']}-{cmd_name}")
            if used:
                dev["raw_ir"] = used
            signals = {}
            portable_definitions = {}
            for cmd_name, code in dev["raw_codes"].items():
                index = ssir.raw_index(code)
                if index is not None and str(index) in used:
                    signals[cmd_name] = used[str(index)]
                    continue
                block_id = command_protocols.get(cmd_name)
                if index is None and block_id:
                    from .backend import _decode_protocol_code
                    decoded = _decode_protocol_code(block_id, code, name=cmd_name)
                    if decoded is not None:
                        signals[cmd_name] = decoded
                        continue
                    from . import native_portable
                    promotion = self._promoted_protocols.get(block_id)
                    if promotion is not None:
                        transmission = promotion.transmissions.get(
                            native_portable.code_key(code))
                        if transmission is not None:
                            definition = promotion.definition
                            signals[cmd_name] = ir_signal.protocol_signal(
                                definition["id"], {}, name=cmd_name,
                                transmission=transmission,
                                provenance={
                                    "kind": "structural-native-import",
                                    "backend": "harmony-pk",
                                })
                            portable_definitions[definition["id"]] = definition
                            continue
                if index is not None:
                    # Its recording is not in this file. Kept as read, so nothing is
                    # lost, but it can be sent by no build: renumbered, the index would
                    # play another command's recording (backend.capability says so).
                    self.skipped.append(
                        tr("{device}: {command} names recording {number}, which this "
                           "configuration does not have; it is kept but cannot be sent - learn "
                           "it again", device=dev["label"], command=cmd_name, number=index))
                native = {
                    "format": ("ssir-command" if index is not None else "command-code"),
                    "code": code,
                }
                if block_id and index is None:
                    native["protocol_block_id"] = block_id
                    definition = (dev.get("protocol_definitions") or {}).get(block_id)
                    if definition is not None:
                        native["protocol_definition"] = definition
                signals[cmd_name] = ir_signal.backend_opaque(
                    {"harmony-pk": native}, name=cmd_name,
                    provenance={"kind": "imported-config"})
            signals.update(sequence_signals)
            if signals:
                dev["signals"] = signals
            if portable_definitions:
                dev["portable_protocol_definitions"] = portable_definitions
                # a Sony code framed once per press sends as Sony does, repeated
                from .backend import sony_codes_repeated
                sony_codes_repeated(dev)
        
            # Nothing above this line escapes the importer.  ``dev`` mirrors the native XML
            # while it is being decoded; the self._project receives only the portable command
            # representation.  Known NEC/Samsung/RC6 Codes become semantic signals, learned
            # SsIr entries become waveforms, and only genuinely unknown Codes stay opaque.
            from .backend import migrate_legacy_device
            self._project["devices"].append(migrate_legacy_device(dev))

    def _screen_groups(self, activity):
        """The activity's touchscreen pages, as stored, when they are more than one list.

        The Harmony 1100 lays an activity out in named pages - Transport, Numbers,
        GameController, Discs - and pins buttons to named places on them (SideBarLeft1,
        Play, Number7). The plain list of on-screen buttons keeps neither, so an activity
        with either is kept page by page, every button in its place. Returns None for one
        that is a plain list, which stays in `soft_buttons`.
        """
        groups = [cg for cg in activity.findall('Presentation/ControlGroup')
                  if cg.attrib.get('name') != 'HardButtons']
        plain = all(cg.attrib.get('name') in ('Misc', 'SoftButtons')
                    and not any(b.attrib.get('name') for b in cg.findall('Button'))
                    for cg in groups)
        if plain:
            return None
        out = []
        for cg in groups:
            buttons = []
            for btn in cg.findall('Button'):
                action_id = btn.findtext('ActionId') or ""
                entry = {}
                if btn.attrib.get('name'):
                    entry["slot"] = btn.attrib['name']
                entry["label"] = html.unescape(btn.findtext('Label') or "")
                if btn.findtext('Icon'):
                    entry["icon"] = btn.findtext('Icon')
                try:
                    entry["position"] = int(btn.findtext('Position'))
                except (TypeError, ValueError):
                    pass                    # no place of its own: it goes in list order
                if action_id in self._macros:
                    entry["macro"] = self._macros[action_id]
                else:
                    did, cmd = parse_action_id(action_id)
                    if not (did and cmd):
                        continue
                    entry.update(device=did, command=cmd)
                buttons.append(entry)
            out.append([cg.attrib.get('name'), buttons])
        return out

    def _read_activities(self):
        # 4. Extract Activities
        for a in self._root.findall('Activity'):
            aid = a.findtext('Id')
            if not aid:
                self.skipped.append(
                    tr("an activity with no Id ({name}) was left out",
                       name=_unescaped(a, "Presentation/Label") or tr("unnamed")))
                continue
            if aid == "-1":
                # The "all off" pseudo-activity. Its list is the owner's, not something to
                # infer: it may include a device with no power command of its own (a shade
                # controller), and it may deliberately leave one alone.
                off = [e.text for e in a.findall('Power/Off') if e.text]
                if off:
                    self._project["power_off_all"] = off
                label = a.find('Presentation/Label')
                if label is not None and label.text is not None:
                    self._project["power_off_label"] = html.unescape(label.text)
                continue
            
            act = {
                "id": aid,
                "type": a.findtext('Type') or "",
                "label": _unescaped(a, 'Presentation/Label'),
                "soft_buttons": [],
                "image_buttons": [],
                "hard_macros": {},
                # The keys this activity binds, exactly. Keys the builder would route
                # from the activity's devices are not stored as macros, so without the
                # set a rebuild also bound every key Logitech had left unbound - 27 of
                # them on one owner's "PC" activity, which bound none.
                "bound_keys": [],
                # The properties below are all the activity has; none are to be added.
                "properties_complete": True,
            }
            # Which devices this activity powers off when it starts. Kept as the config
            # states it rather than recomputed: an owner may deliberately leave a device
            # alone, and inferring "everything else" would override that.
            power = a.find('Power')
            if power is not None:
                off = [e.text for e in power.findall('Off') if e.text]
                if off:
                    act["power_off_devices"] = off
        
            props = {p.attrib.get('name'): p.text for p in a.findall('Properties/Property')}
            if props:
                act["properties"] = props

            # The three roles the interface names, plus any others verbatim. A config may
            # use a role this self._project has no field for (PASSTHROUGH, where the sound goes
            # through an amplifier); dropping it also dropped that device from the
            # activity's power-on list, so the amp stayed silent.
            for r in a.findall('Role'):
                rname, rdid = r.findtext('Name'), r.findtext('DeviceId')
                if not (rname and rdid):
                    self.skipped.append(
                        tr("{activity}: a role with no name was left out",
                           activity=act["label"] or aid) if not rname else
                        tr("{activity}: a role with no device was left out",
                           activity=act["label"] or aid))
                    continue
                if rname == 'DISPLAY': act['display'] = rdid
                elif rname == 'VOLUME': act['volume'] = rdid
                elif rname == 'DEFAULT': act['control'] = rdid
                else: act.setdefault('roles', {})[rname] = rdid

            # The order devices are powered on in is the config's, not one we infer:
            # an amplifier that comes up after the source it is switching can miss the
            # input change.
            power = a.find('Power')
            if power is not None:
                on = [e.text for e in power.findall('On') if e.text]
                if on:
                    act["power_on_devices"] = on
                # A device in neither list is one the activity leaves as it is: every
                # Logitech configuration lists each device one way or the other, and the
                # builder writes neither only for `power_leave_devices`.
                off = [e.text for e in power.findall('Off') if e.text]
                left = [device["id"] for device in self._project["devices"]
                        if (on or off) and device["id"] not in on and device["id"] not in off]
                if left:
                    act["power_leave_devices"] = left

            from .builder.activities import _default_hard_buttons
            implied_hard = _default_hard_buttons(
                act, {device["id"]: device for device in self._project["devices"]})
            screen_groups = self._screen_groups(a)
            if screen_groups:
                act["screen_groups"] = screen_groups
            for cg in a.findall('Presentation/ControlGroup'):
                # An activity's on-screen buttons are stored in a group named "Misc" - which is
                # what the builder writes too. Reading only "SoftButtons" meant a config this
                # tool produced could not be imported back: the buttons were simply not seen.
                if cg.attrib.get('name') in ('Misc', 'SoftButtons') and not screen_groups:
                    # In position order, with a None for each place no button takes: the
                    # remote lays a page out by <Position>, not by file order, and draws
                    # an empty place where none is given.
                    placed = {}
                    for btn in cg.findall('Button'):
                        try:
                            position = int(btn.findtext('Position'))
                        except (TypeError, ValueError):
                            position = max(placed, default=-1) + 1
                        while position in placed:
                            position += 1
                        placed[position] = btn
                    for position in range(max(placed, default=-1) + 1):
                        btn = placed.get(position)
                        if btn is None:
                            act["soft_buttons"].append(None)
                            continue
                        label = _unescaped(btn, 'Label')
                        action_id = btn.findtext('ActionId') or ""
                        did, cmd = parse_action_id(action_id)
                        icon = btn.find('Icon')
                        icon_name = icon.text if icon is not None and icon.text else None
                        if did and cmd:
                            entry = [label, did, cmd]
                            if icon_name:
                                entry.append(icon_name)
                            act["soft_buttons"].append(entry)
                        elif action_id in self._macros:                 # a macro button
                            entry = {"label": label, "macro": self._macros[action_id]}
                            if icon_name:
                                entry["icon"] = icon_name
                            act["soft_buttons"].append(entry)
                        else:            # nothing to send: its place, so the rest keep theirs
                            act["soft_buttons"].append(None)
                elif cg.attrib.get('name') == 'HardButtons':
                    for btn in cg.findall('Button'):
                        hname = btn.attrib.get('name')
                        action_id = btn.findtext('ActionId')
                        if not hname:
                            continue
                        if hname not in act["bound_keys"]:
                            act["bound_keys"].append(hname)
                        # A hard key may run a whole named ActionList, not just one
                        # command. Rebuilding it from the id alone kept the first step and
                        # threw the rest away, so a three-step macro came back as one.
                        if action_id in self._macros:
                            steps = self._macros[action_id]
                            implied = implied_hard.get(hname)
                            ordinary = (["command", *implied, "Hold"]
                                        if implied is not None else None)
                            if steps != [ordinary]:
                                act["hard_macros"][hname] = steps
                            continue
                        did, cmd = parse_action_id(action_id)
                        # Ordinary role/device routing is reconstructed by the builder. It
                        # is not an activity macro and storing it as one expands every key
                        # into a redundant ActionList on import/rebuild. Preserve only a
                        # real override whose target differs from the implied assignment.
                        # It is the device's own held command, which repeats while the key
                        # is down; stored without the Hold it came back as a single press.
                        if did and cmd and implied_hard.get(hname) != (did, cmd):
                            act["hard_macros"][hname] = [["command", did, cmd, "Hold"]]
                        
            if not act["hard_macros"]: del act["hard_macros"]
            if not act["soft_buttons"]: del act["soft_buttons"]

            ch_list = a.find('Presentation/ChannelList')
            if ch_list is not None:
                for ch in ch_list.findall('Channel'):
                    # A favourite may have no picture: Logitech's own files leave
                    # <Image> out for one (a radio station) rather than write it empty.
                    name = _unescaped(ch, 'Station')
                    num = ch.findtext('Number')
                    img = ch.findtext('Image') or None
                    steps = [parse_action(x) for x in ch.findall('Actions/Action')]
                    steps = [step for step in steps if step]
                    commands = [step[2] for step in steps if step[0] == "command"]
                    digits = list(str(num or ""))
                    # dialled on the control device, which is where a rebuild dials a
                    # channel: digits sent to another device (or in an activity with no
                    # control device) stay the steps the file has (#35)
                    dialled = (len(commands) == len(steps)
                               and len(commands) in (len(digits), len(digits) + 1)
                               and all(_is_digit_key(command, digit) for command, digit
                                       in zip(commands, digits))
                               and act.get("control") is not None
                               and all(step[1] == act["control"] for step in steps))
                    if not steps or dialled:
                        act["image_buttons"].append([name, "channel", num, img])
                        # Many receivers need the channel number confirmed with OK/Select.
                        # It is the trailing action after the digits, and reading only the
                        # number dropped it - the favourite then typed the digits and sat
                        # there.
                        if dialled and len(commands) == len(digits) + 1:
                            act["channel_confirm"] = commands[-1]
                        elif not steps:
                            # No explicit digits at all: the remote dials through the
                            # control device's own <Numeric> block.
                            act["channels_via_numeric"] = True
                    elif (len(steps) == 1 and steps[0][0] == "command"
                          and (len(steps[0]) == 3 or steps[0][3:] == ["Hold"])):
                        # (A "command" favourite is built as one Hold. One sent another
                        # way - a Press held for a time - stays the macro below, which
                        # keeps how it is sent.)
                        # A favourite that sends one command - an app on a streaming box.
                        # It was read as a channel to dial whose "number" is its label, so
                        # an imported configuration lost every one (a tester's 21 apps).
                        act["image_buttons"].append(
                            [name, "command", [steps[0][1], steps[0][2]], img])
                    else:
                        act["image_buttons"].append([name, "macro", steps, img])
            if not act["image_buttons"]: del act["image_buttons"]

            for xml_tag, json_key in [('EnterActions', 'enter'), ('LeaveActions', 'leave')]:
                actions_elem = a.find(xml_tag)
                if actions_elem is not None:
                    macro = []
                    for act_elem in actions_elem.findall('Action'):
                        parsed = parse_action(act_elem)
                        if parsed: macro.append(parsed)
                    if macro: act[json_key] = macro

            self._project["activities"].append(act)


def _import_with_notes(extracted_dir, out_file=None):
    """The project, and what the import left out and why."""
    reader = _HarmonyPkImport(extracted_dir, out_file)
    return reader.project(), reader.notes()


def _build_project_harmony_pk(extracted_dir, out_file=None):
    """Read one extracted arch-15 configuration into the portable project model."""
    return _HarmonyPkImport(extracted_dir, out_file).project()




def main():
    import sys
    if len(sys.argv) != 3:
        print("Usage: extract_project.py <extracted_dir> <out_json>")
        sys.exit(1)
    project = _build_project_harmony_pk(sys.argv[1])
    # Device and activity labels are the owner's own words, so this file is not ASCII.
    # Without an explicit encoding it takes the platform's, which on Windows cannot
    # represent most of them.
    with open(sys.argv[2], 'w', encoding="utf-8") as f:
        json.dump(project, f, indent=2)


if __name__ == '__main__':
    main()
