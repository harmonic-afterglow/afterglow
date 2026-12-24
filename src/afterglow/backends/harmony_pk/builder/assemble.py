"""Assembling a finished Harmony PK config tree.

Takes the device and activity XML, drops it into a copy of the base tree, applies the
IR routing, and writes the IrProto the devices need. The result is a directory ready
for `afterglow.ezhex` to pack.
"""
from copy import deepcopy
from dataclasses import dataclass
import os
import shutil
import xml.etree.ElementTree as ET

from ....i18n import tr
from .... import cancel, project_devices
from ....preferences import apply as apply_preferences
from ..rf import apply_rf_setting
from .. import irproto, ssir
from . import protocols, references
from .activities import _gen_activity
from .codes import esc
from .devices import _gen_device

# The config skeleton copied into the work tree is the caller's to name: platformconfig,
# boot scripts and a UserConfiguration carrying the Properties/User shell. There is
# deliberately no default. It once pointed at the user's own dump, so a caller that forgot
# `base_dir` silently inherited that remote's RF registration into a fresh build; then at
# the Harmony 900's scaffold, which would have built any other PK remote on a 900's
# calibration and persisted settings without saying so.

# Sequences in one SsIr.bin device table. Logitech's 1100 configurations never put more
# in one: a device with more continues in the next table (255 + 5 for a receiver with
# 130 commands). Written past it, the remote played none of that device's commands.
SEQUENCES_PER_TABLE = 255


@dataclass(frozen=True)
class BuildRequest:
    """Everything a build needs besides the devices and the directory to write into.

    These six travelled as optional positional parameters, where the call site said
    nothing about which was which and adding a seventh meant touching every caller.
    `build_tree` remains the portable contract and keeps its keyword form; this is the
    shape those keywords take once inside this backend.
    """

    activities: list | None = None
    settings: dict | None = None
    base_dir: str | None = None
    protocol_meta_by_id: dict | None = None
    power_off_all: list | None = None
    power_off_label: str | None = None
    power_off_order: list | None = None


def _build_time() -> str:
    """Now, as the remote writes it (YYYYMMDD HHMMSS, local time). SOURCE_DATE_EPOCH -
    the reproducible-builds convention - pins it, so two builds can still be compared
    byte for byte."""
    import time
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    moment = time.gmtime(int(epoch)) if epoch and epoch.isdigit() else time.localtime()
    return time.strftime("%Y%m%d %H%M%S", moment)


# Where numbers given to devices that have none start: the editor's own first device id.
FIRST_NUMERIC_ID = 40009001


def _numeric_device_ids(specs, activities, power_off_all, settings=None):
    """Every device id a number, and everything that names a device following it.

    The firmware hands a command's device id to its native sender as a number
    (`HAO.lua`, `sendCommand`): Lua turns "40009001" into one, not "harmony-one-0", and
    the handler stops there - an activity's start spins forever and a key does nothing
    (configuration.md, "Device ids"). A Harmony One's devices are imported with ids like
    that. What names a device is every place project_references knows - its RF blaster
    assignment in ``settings`` too, which is changed where it is; the specs, activities
    and Off list come back as copies.
    """
    renamed = _numbers(specs, activities)
    if not renamed:
        return specs, activities, power_off_all
    project = deepcopy({"devices": specs, "activities": activities,
                        "power_off_all": power_off_all})
    project["settings"] = settings if settings is not None else {}
    _renumber(project, renamed)
    return project["devices"], project["activities"], project["power_off_all"]


def _numbers(specs, activities) -> dict:
    """{id: number} for each device whose id is not a number."""
    taken = {str(item.get("id")) for item in [*specs, *(activities or [])]}
    renamed, number = {}, FIRST_NUMERIC_ID
    for spec in specs:
        if str(spec.get("id")).isdigit():
            continue
        while str(number) in taken:
            number += 1
        renamed[str(spec["id"])] = str(number)
        taken.add(str(number))
    return renamed


# Where numbers given to activities that have none start: the editor's own scheme
# (gui/widgets.py _new_act_id, "1000" and four digits).
FIRST_ACTIVITY_ID = 10000001


def activity_id_ok(ident) -> bool:
    """Whether the 900's and 1100's screen program can use ``ident`` as an activity id.

    It reads an activity id with Number() and compares it with the one running (0 when
    none is): "act0" is NaN, so a tap takes the input lock and starts activity "NaN",
    which the engine does not have - every key stops answering; "0" reads as already
    running and never starts (900-emu, activity-hang-findings.md). The engine keys its
    activities by the text, so "007" would be another activity than the 7 sent back.
    """
    text = str(ident)
    return text.isascii() and text.isdigit() and text == str(int(text)) \
        and 0 < int(text) < 2 ** 31


def _numeric_activity_ids(activities, specs) -> list:
    """Every activity id one activity_id_ok accepts. One that is not gets the next free
    number; two sharing an id still share the new one, so the clash is still refused."""
    if all(activity_id_ok(act.get("id")) for act in activities or []):
        return activities
    taken = {str(item.get("id")) for item in [*specs, *activities]}
    renamed, number = {}, FIRST_ACTIVITY_ID
    for act in activities:
        ident = str(act.get("id"))
        if activity_id_ok(ident) or ident in renamed:
            continue
        while str(number) in taken:
            number += 1
        renamed[ident] = str(number)
        taken.add(str(number))
    return [dict(act, id=renamed.get(str(act.get("id")), act.get("id")))
            for act in activities]


def _renumber(project: dict, renamed: dict) -> None:
    from .... import project_references as refs
    for spec in project.get("devices") or []:
        spec["id"] = renamed.get(str(spec.get("id")), spec.get("id"))
    refs.rename(project, refs.DEVICE, None, renamed)


def numbered_ids(project: dict) -> dict:
    """A copy of ``project`` with its devices numbered as a build numbers them, and
    everything that names them following."""
    project = deepcopy(project)
    _renumber(project, _numbers(project.get("devices") or [], project.get("activities")))
    return project


def _check_unique_ids(specs, activities):
    """Two things sharing an id is silent data loss.

    The remote keys everything by id: activities and devices reference each other by
    it, and it stores one entry per id. Give two activities the same one and it keeps
    a single activity - the config builds, verifies, flashes, and the others are
    simply not there. That happened: an id generator counting from zero each time the
    application started handed the same id to the first activity of every session.
    """
    from collections import Counter

    for kind, items in (("device", specs or []), ("activity", activities or [])):
        counts = Counter(str(item.get("id")) for item in items)
        clashes = {ident: n for ident, n in counts.items() if n > 1}
        if not clashes:
            continue
        named = []
        for ident in clashes:
            labels = [item.get("label", "?") for item in items
                      if str(item.get("id")) == ident]
            named.append(tr("{id} is shared by {names}", id=ident,
                            names=", ".join(repr(label) for label in labels)))
        said = tr("Two or more activities share an id, and the remote would keep only one "
                  "of each:") if kind == "activity" else \
            tr("Two or more devices share an id, and the remote would keep only one of each:")
        raise ValueError(said + "\n  " + "\n  ".join(named))


def _repair_scaffold_line_endings(work) -> None:
    """Put back the line endings the remote needs, and say so.

    Format reference: docs/harmony_pk/configuration.md - the tree mixes LF and CRLF deliberately,
    and the install scripts fail unreadably if converted.

    Nothing later in the build can see this: the copy is faithful, the container is well
    formed, `unpack -> pack` round-trips, and the damage is invisible until a remote
    refuses the result. A checkout with `core.autocrlf` is enough to cause it.

    Repairs the *working copy*, never the source, so a mangled checkout still yields a
    configuration that flashes. Reported rather than done quietly, because the fault is
    upstream in whatever converted the files - `.gitattributes` marks the scaffold
    `-text` for that reason.

    Narrow on purpose: `.version` and `META-INF/MANIFEST.MF` are CRLF on the remote
    itself, so converting everything would be its own corruption.
    """
    repaired = []
    for root, _dirs, files in os.walk(work):
        for name in files:
            path = os.path.join(root, name)
            relative = os.path.relpath(path, work).replace(os.sep, "/")
            if not (relative in (".preinstall", ".postinstall")
                    or relative.startswith("platformconfig/")):
                continue
            with open(path, "rb") as handle:
                data = handle.read()
            if b"\x00" in data or b"\r\n" not in data:
                continue
            with open(path, "wb") as handle:
                handle.write(data.replace(b"\r\n", b"\n"))
            repaired.append(relative)
    if repaired:
        print(f"Warning: {len(repaired)} scaffold file(s) had Windows line endings and "
              f"were converted back to Unix line endings for this build: "
              f"{', '.join(sorted(repaired))}. The remote runs .preinstall/.postinstall "
              f"with /bin/sh and would have rejected the configuration. Your checkout of "
              f"the scaffold is affected - see .gitattributes.")


def _block_definitions(specs) -> dict:
    """The native block definitions the devices carry, one per block id.

    Two devices may reach one block through different protocols: NEC1 and extended NEC
    emit the same program and differ only in how a Code frames the address, so the block
    is one block. What has to agree is the program, not the name it was emitted under -
    comparing names refused an owner's configuration whose TV spoke NEC1 and whose
    receiver spoke extended NEC. Nor does the order its pointer fields are listed in:
    each is moved on its own, and a block imported as it stood lists them as found where
    the same block rendered from RC6 lists them as written - which refused owners'
    configurations whose Xbox 360 and Media Center PC shared the block.
    """
    def _program(definition):
        program = {key: value for key, value in definition.items() if key != "name"}
        if "pointer_fields" in program:
            program["pointer_fields"] = sorted(program["pointer_fields"])
        return program

    definitions = {}
    for spec in specs:
        for block_id, definition in (spec.get("protocol_definitions") or {}).items():
            existing = definitions.get(block_id)
            if existing is not None and _program(existing) != _program(definition):
                raise ValueError(
                    f"Devices carry conflicting definitions for protocol block {block_id}")
            definitions[block_id] = definition
    return definitions


def _toggle_declarations(payload: bytes) -> dict[int, str]:
    """`<Protocols>` entries for the blocks of `payload` that toggle, by block index.

    Logitech's configurations declare an RC5/RC6 toggle bit twice: in the program (an
    element's toggle position, which the carrier VM and `native_portable` read) and in
    `<Protocols>` as `ToggleBit1`. Every declaration in the available configurations -
    RC6 at 14, two RC5 variants at 1 - equals its block's own position, so the XML is
    derived from the program. Only the single-element shape those show is written; a
    block with several elements has no example to follow and is left undeclared.
    """
    from .. import native_portable, protocol_json
    declarations = {}
    blocks, starts = irproto.parse_proto(payload)
    for index, (block, start) in enumerate(zip(blocks, starts)):
        try:
            definition = protocol_json.extract_definition(block, payload, start)
            _native, elements = native_portable._element_table(definition)
        except ValueError:
            continue
        if len(elements) == 1 and elements[0].get("toggle_at") is not None:
            declarations[index] = (f'<CodeSequence index="0"><ToggleBit1>'
                                   f'{elements[0]["toggle_at"]}</ToggleBit1></CodeSequence>')
    return declarations


def build(specs, work, request: BuildRequest | None = None):
    """Build a complete config tree from device specs and activities."""
    request = request or BuildRequest()
    activities = request.activities
    protocol_meta_by_id = request.protocol_meta_by_id
    power_off_all = request.power_off_all
    power_off_label = request.power_off_label
    if not request.base_dir:
        raise ValueError("a build needs the target remote's scaffold as base_dir")
    base = request.base_dir
    # its own copy: numbering the devices renames their RF blaster assignments in it
    settings = deepcopy(request.settings or {})
    # Assembly stamps its own transient fields onto these specs: the runtime protocol
    # index each command resolved to, the block ids behind them, and raw codes renumbered
    # to their place in the rebuilt table. Those belong to this build, not to whatever the
    # caller intends to do with its own data afterwards. Every current caller happens to
    # pass a transient it owns; copying here makes that a property of this function
    # instead of something each caller has to know.
    specs = deepcopy(specs)
    # the order Off switches devices off, by each spec's place: the ids are renumbered next
    ordered = project_devices.in_off_order({"power_off_order": request.power_off_order},
                                           list(range(len(specs))),
                                           key=lambda position: specs[position].get("id"))
    off_rank = {position: rank for rank, position in enumerate(ordered)}
    specs, activities, power_off_all = _numeric_device_ids(specs, activities, power_off_all,
                                                           settings)
    # and every activity id a positive number: nothing in a project names an activity
    # by its id, so only the activity and the action lists named after it follow
    activities = _numeric_activity_ids(activities or [], specs)
    _check_unique_ids(specs, activities)
    references.check(specs, activities)
    # A remote that plays recorded sequences (the Harmony 1100) has no protocol table:
    # lowering gave every command a press and a hold sequence, which are numbered here -
    # presses 0..n-1, then holds n..2n-1, as Logitech's are - and written to SsIr.bin.
    # A table holds at most SEQUENCES_PER_TABLE; a device with more goes on in the next
    # table, as Logitech's do (docs/harmony_pk/ssir-sequences.md).
    playback = any("_sequences" in spec for spec in specs)
    device_sequences = []
    if playback:
        for spec in specs:
            cancel.checkpoint()          # a stopped build stops here (cancel.py)
            names = [command[0] for command in spec["commands"]]
            ordered = ([spec["_sequences"][name][0] for name in names]
                       + [spec["_sequences"][name][1] for name in names])
            first = len(device_sequences)
            for start in range(0, len(ordered) or 1, SEQUENCES_PER_TABLE):
                device_sequences.append(ordered[start:start + SEQUENCES_PER_TABLE])

            def place(number, first=first):
                table, index = divmod(number, SEQUENCES_PER_TABLE)
                return first + table, index
            spec["_sequence_refs"] = {name: (place(i), place(len(names) + i))
                                      for i, name in enumerate(names)}
        from .... import limits
        # SsIr.bin counts its tables in a byte: one a device, one more for each 255
        # sequences past its first (two a command, its press and its hold)
        limits.count("sequence_tables",
                     tr("tables of recorded sequences (one a device, one more for every 128 "
                        "commands past its first 127)"), len(device_sequences), 0xFF,
                     tr("The project"),
                     tr("Use fewer devices, or fewer commands on the largest ones."))
        raw_entries, block_order, protocol_entries = [], [], ""
    else:
        # Recorded waveforms: carry only the ones the devices actually use, renumbered
        # to their place in the rebuilt table. An index is a position, not an identity -
        # the same rule the protocol assembler follows.
        raw_entries, raw_remap = ssir.collect(specs)
        for spec in specs:
            cancel.checkpoint()          # a stopped build stops here (cancel.py)
            for name, code in list((spec.get("raw_codes") or {}).items()):
                new = raw_remap.get((spec["id"], name))
                if new:
                    spec["raw_codes"][name] = new
        protocols.validate(specs)
        block_order = protocols.resolve(specs)
        proto_payload = irproto.assemble(block_order, _block_definitions(specs))
        # Per-protocol metadata (toggle bits) at whatever index each block landed at this
        # time round, carried by id and written by position. A block nothing was carried
        # for - a toggle protocol added from a database, or moved from another project -
        # gets its declaration from its own program, which is where an imported one
        # came from in the first place.
        derived = _toggle_declarations(proto_payload)
        protocol_meta = {block_id: (protocol_meta_by_id or {}).get(block_id)
                         or derived.get(index)
                         for index, block_id in enumerate(block_order)}
        protocol_entries = "".join(
            f'<Protocol index="{index}">{inner}</Protocol>'
            for index, (block_id, inner) in enumerate(protocol_meta.items()) if inner)

    # The all-off activity. When a config was imported it says which devices it turns
    # off; otherwise every device that can be powered off is listed.
    carried_off = [str(d) for d in (power_off_all or [])]
    from .... import remotes
    keys_off = remotes.for_project({"settings": settings}).keys_off_device_page
    devices=[]; actionlists=[]; poff_enter=[]; poff_off=[]; poff_rank=[]
    for position, spec in enumerate(specs):
        cancel.checkpoint()          # a stopped build stops here (cancel.py)
        dev, al = _gen_device(spec, keys_off)
        devices.append(dev); actionlists.append(al)
        # Anything that can be turned off belongs here, including a device with a
        # discrete Off and no discrete On - ordinary for a stereo with a dedicated
        # standby key. Requiring a matched pair leaves such devices running.
        has_power = (spec.get("power_cmd") or spec.get("power_off_cmd")
                     or spec.get("power_on_cmd"))
        # A union, not a choice: the imported list is frozen at whatever the config
        # said when read, so a device added afterwards would be left running by the one
        # activity whose job is turning everything off. Every donor's all-off activity
        # lists every device it has, so nothing is lost by adding.
        wanted = (str(spec["id"]) in carried_off
                  or (has_power and not spec.get("always_on")))
        if wanted:                                    # AlwaysOn devices never get powered off
            poff_enter.append(
                f"<Action><Target>Device</Target><Operation><Name>SetValue</Name>"
                f'<Parameter name="DeviceId">{spec["id"]}</Parameter>'
                f'<Parameter name="State">Power</Parameter>'
                f'<Parameter name="Value">Off</Parameter></Operation></Action>')
            poff_off.append(spec["id"])
            poff_rank.append(off_rank[position])
    if poff_rank:
        order = sorted(range(len(poff_rank)), key=poff_rank.__getitem__)
        poff_enter = [poff_enter[n] for n in order]
        poff_off = [poff_off[n] for n in order]

    with open(f"{base}/userconfig/UserConfiguration.xml", encoding="utf-8", errors="replace") as file:
        uc = file.read()
    root = ET.fromstring(uc)

    user = root.find("User/Presentation")
    if user is not None:
        if settings.get("first_name"):
            user.find("FirstName").text = settings["first_name"]
        if settings.get("last_name"):
            user.find("LastName").text = settings["last_name"]
            
    time_fmt_node = root.find("User/Properties/Property[@name='TimeDisplayFormat']")
    if time_fmt_node is not None and settings.get("time_format"):
        time_fmt_node.text = settings["time_format"]
        
    locale_node = root.find("User/Properties/Property[@name='LocaleId']")
    if locale_node is not None and settings.get("locale"):
        locale_node.text = settings["locale"]

    # What the remote shows as the configuration's last update (Remote info). The
    # scaffold's value is from 2020, so every build claimed to be years old; Logitech's
    # own configurations carry the time they were made, in this same form.
    updated = root.find("Properties/Property[@name='LastUpdated']")
    if updated is not None:
        updated.text = _build_time()

    # NewDeviceFound runs the remote's new-device walkthrough over the devices carrying
    # IsNewDevice, so the two have to agree. Claiming one while flagging none is a state
    # no real configuration is in and the remote does not cope: the walkthrough starts
    # with an empty list, the power-on test shows nothing, and Next offers to turn off
    # "undefined". The scaffold carries the flag, so it is removed unless a device is
    # genuinely new.
    new_found = root.find("User/Properties/Property[@name='NewDeviceFound']")
    if new_found is not None:
        anybody_new = any(str((spec.get("properties") or {}).get("IsNewDevice", ""))
                          .lower() == "true" for spec in specs)
        if not anybody_new:
            root.find("User/Properties").remove(new_found)

    # A welcome after the write: the 900's first-time setup - the remote test over every
    # device, then the rest of Logitech's walkthrough - runs on the first start after a
    # write whose User block says FirstTimeDownload (app-main.swf, CurrentState). Logitech
    # sent it on an account's first update only; the app decides "always" or "never" per
    # write (settings["welcome"]). The 1100's interface has no such setup.
    remote = remotes.for_project({"settings": settings})

    def user_property(name, value):
        props = root.find("User/Properties")
        prop = props.find(f"Property[@name='{name}']")
        if prop is None:
            prop = ET.SubElement(props, "Property", name=name)
        prop.text = value

    if settings.get("welcome") == "always" and remote.can("first_time_setup"):
        user_property("FirstTimeDownload", "True")
    # The Remote Assistant. On the first start after a write the interface sets it from
    # TrainingWheels - on unless that says False - and writes its own preference file
    # (app-main.swf), so that file is not where the choice goes. A remote that offers
    # the choice gets it here; the 900's scaffold keeps it off.
    if "assistant" in remote.settings_fields:
        hidden = settings.get("remote_assistant") in (False, "false")
        user_property("TrainingWheels", "False" if hidden else "True")

    for d in root.findall("Device"): root.remove(d)
    for a in root.findall("Activity"): root.remove(a)
    for dev in devices: root.append(ET.fromstring(dev))
    by_id = {s["id"]: s for s in specs}
    # each device's <Numeric> as written, which a favourite with no steps dials through
    numerics = {spec["id"]: ET.fromstring(dev).find("Numeric")
                for spec, dev in zip(specs, devices)}
    for act in (activities or []):                 # user activities (Watch TV, ...)
        act_xml, macro_als = _gen_activity(act, by_id, settings.get("remote"), numerics)
        root.append(ET.fromstring(act_xml))
        actionlists.extend(macro_als)              # macro buttons need their own ActionLists
    activity = (f"<Activity><Id>-1</Id><Type>PowerOff</Type>"
                f"<Presentation><Label>{esc(power_off_label or 'PowerOff')}</Label>"
                "</Presentation>"
                f"<EnterActions>{''.join(poff_enter)}</EnterActions>"
                f"<Power>{''.join('<Off>%s</Off>'%i for i in poff_off)}</Power></Activity>")
    root.append(ET.fromstring(activity))

    # Every real configuration ends with <Protocols>; this project's put it before the devices,
    # because the scaffold already contains it and the devices are removed and appended
    # after. Nothing has been shown to depend on the order, but "differs from every real
    # config in a way nobody chose" is exactly the shape of the last several faults, and
    # this project's own rule is not to reorder what it does not model.
    protocols_el = root.find("Protocols")
    if protocols_el is not None:
        root.remove(protocols_el)
        root.append(protocols_el)

    new_uc = '<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(root, encoding="unicode")
    actionlists_xml = '<?xml version="1.0" encoding="UTF-8"?><Root>' + "".join(actionlists) + "</Root>"

    if os.path.exists(work): shutil.rmtree(work)
    # Documentation dropped next to a scaffold must not end up inside the flashed
    # configuration. A config tree never contains markdown, so ignoring it is safe - and
    # a stray CONTENTS.md silently riding along has already happened once.
    shutil.copytree(base, work, ignore=shutil.ignore_patterns("*.md"))
    _repair_scaffold_line_endings(work)
    # Do not swap platformconfig/ from another dump. A donor's own platformconfig
    # flashes unmodified, but mixing trees silently replaces help.db,
    # system_statetracker.dat and the timeformat/childlock/backlight state files - a
    # change with no accepted sample. Keep `base`'s platformconfig and touch only the RF
    # map below.
    #
    # A donor base tree ships an RF map pointing at the donor's wireless blaster;
    # settings["rf"]="front" rewrites it so every device emits from this remote's front
    # IR LED (see harmony_pk.rf.apply_rf_setting). Stale assignments are pruned so the map can never
    # reference a device this config does not have.
    #
    # A remote without RF blasters (the Harmony 1100) has no RF map at all, and a project
    # carries the "front" default whatever its remote, so it is never written for one.
    from .... import remotes
    profile = remotes.for_project({"settings": settings or {}})
    rf = (settings or {}).get("rf")
    if isinstance(rf, dict) and rf.get("assign"):
        ids = {str(s.get("id")) for s in specs}
        rf = {**rf, "assign": {d: t for d, t in rf["assign"].items() if str(d) in ids}}
    if "rf_blasters" in profile.settings_fields:
        apply_rf_setting(work, rf)
    # The remote's own preferences live in platformconfig/system_*.dat. The time format
    # is ALSO an XML property below; both have to be written or the config disagrees with
    # itself and the remote follows the file, not the XML.
    apply_preferences(work, settings, profile)
    # The scaffold's <Protocols> holds only a <Hash>; put the carried per-protocol
    # entries back in front of it, where real configs keep them.
    if protocol_entries:
        new_uc = new_uc.replace("<Protocols>", f"<Protocols>{protocol_entries}", 1)
    # Both files declare UTF-8 in their XML header, so both have to be written as UTF-8.
    # Without the encoding this one took the platform default, which is the ANSI code page
    # on Windows: a command name outside it stops the build with a UnicodeEncodeError, and
    # one inside it is written as cp1252 bytes in a file that says it is UTF-8. `esc()`
    # escapes only & < >, so any non-ASCII command name reaches here as itself.
    if playback:
        # The 1100 keeps its action lists inside UserConfiguration.xml, after the
        # activities, and has no ActionLists.xml or IrProto.bin of its own.
        new_uc = new_uc[:new_uc.rindex("</Root>")] + "".join(actionlists) + "</Root>"
        from .. import ssir_sequence
        with open(f"{work}/userconfig/UserConfiguration.xml", "w", encoding="utf-8") as file:
            file.write(new_uc)
        with open(os.path.join(work, "userconfig", "SsIr.bin"), "wb") as file:
            file.write(ssir_sequence.build(device_sequences))
        sequences = sum(len(found) for found in device_sequences)
        print(f"built {len(specs)} device(s), {sequences} recorded sequence(s) -> {work}/")
        return
    with open(f"{work}/userconfig/UserConfiguration.xml", "w", encoding="utf-8") as file:
        file.write(new_uc)
    with open(os.path.join(work, "userconfig", "ActionLists.xml"),
              "w", encoding="utf-8") as f:
        f.write(actionlists_xml)

    # The IrProto.bin assembled above from the ordered library blocks the devices actually
    # use (each generated at the position it lands in, so there is no relocation step).
    total = sum(len(s["commands"]) for s in specs)
    irproto.write_payload(os.path.join(work, "userconfig", "IrProto.bin"), proto_payload)
    ssir.write(os.path.join(work, "userconfig", "SsIr.bin"), raw_entries)
    print(f"built {len(specs)} device(s), {total} commands, {len(block_order)} protocol block(s) "
          f"[{', '.join(block_order)}] -> {work}/")
