"""The portable device shape stored in projects and passed between application layers.

The GUI historically edited the same dictionary the Harmony PK XML builder consumed.
Consequently project files accumulated ``raw_codes``, ``raw_ir``, native protocol block
ids and a codec chosen for one remote.  This module defines the boundary those files were
missing: presentation and device behaviour stay here, every command has one portable
signal, and native build products are forbidden.

An importer may preserve a command as ``backend-opaque`` when its meaning is not yet
known.  That is explicit evidence, not a portability claim; ordinary protocol and
waveform signals work with any backend able to reproduce their meaning.
"""
from __future__ import annotations

import re
from collections import Counter
from copy import deepcopy

from . import ir_signal
from .i18n import later, tr, translated, trn

SCHEMA = "afterglow-project-device/1"
NATIVE_FIELDS = frozenset({
    "codec",
    "necext_addr",
    "protocol",
    "protocol_definitions",
    "raw_codes",
    "raw_ir",
})


def validate(device: dict, *, allow_opaque: bool = True) -> None:
    """Validate the cross-backend project representation."""
    if device.get("schema") != SCHEMA:
        raise ValueError(f"expected project device schema {SCHEMA!r}")
    leaked = sorted(NATIVE_FIELDS & set(device))
    if leaked:
        raise ValueError(f"project device contains backend fields: {', '.join(leaked)}")
    commands = device.get("commands")
    signals = device.get("signals")
    if not isinstance(commands, list) or not isinstance(signals, dict):
        raise ValueError("a project device needs commands and signals")
    names = []
    for command in commands:
        if not isinstance(command, (list, tuple)) or not command or not command[0]:
            raise ValueError("every project command needs a name")
        names.append(str(command[0]))
    if len(names) != len(set(names)):
        from .problems import Problem
        twice = next(name for name, count in Counter(names).items() if count > 1)
        raise Problem(tr("Two commands are both called '{command}'. Rename one, then save again.",
                         command=twice), details="project command names must be unique")
    missing = set(names) - set(signals)
    extra = set(signals) - set(names)
    if missing or extra:
        detail = []
        if missing:
            detail.append(f"missing signals for {sorted(missing)}")
        if extra:
            detail.append(f"signals without commands {sorted(extra)}")
        raise ValueError("; ".join(detail))
    for name in names:
        ir_signal.validate(signals[name])
        if not allow_opaque and signals[name]["kind"] == "backend-opaque":
            raise ValueError(f"command {name!r} has only backend-opaque evidence")
    page = device.get("screen_buttons")
    if page is not None:
        if not isinstance(page, list):
            raise ValueError("screen_buttons must be a list")
        for entry in page:
            if entry is not None and not (
                    isinstance(entry, (list, tuple)) and 2 <= len(entry) <= 3
                    and all(isinstance(part, str) for part in entry)):
                raise ValueError(f"a screen button is [command, label(, icon)] or null, "
                                 f"not {entry!r}")
    rows = device.get("layout_buttons")
    if rows is not None:
        if not isinstance(rows, dict) or not set(rows) <= {"sound", "picture"}:
            raise ValueError("layout_buttons maps sound and picture to their rows")
        for kind, listed in rows.items():
            if not isinstance(listed, list) or not all(
                    entry is None or (isinstance(entry, (list, tuple)) and len(entry) == 2
                                      and all(isinstance(part, str) for part in entry))
                    for entry in listed):
                raise ValueError(f"a {kind} row is [label, command], not {listed!r}")
    definitions = device.get("portable_protocol_definitions") or {}
    if not isinstance(definitions, dict):
        raise ValueError("portable_protocol_definitions must be an object")
    if definitions:
        from . import ir_protocol
        for protocol_id, definition in definitions.items():
            ir_protocol.validate(definition)
            if definition["id"] != protocol_id:
                raise ValueError(
                    f"portable protocol key {protocol_id!r} contains id "
                    f"{definition['id']!r}")


# A device's delays, in milliseconds. The editors write whole numbers; a hand-edited or
# older project can hold "500" or 500.0, which each builder then did arithmetic on and
# stopped with a TypeError naming nothing.
MILLISECOND_FIELDS = ("power_delay", "press_presilence", "press_interkey", "hold_presilence",
                      "hold_interkey", "input_delay", "app_power_delay", "inter_device_delay")


# each by its name in the device editor: the Timing page (gui/device_timing.py) takes its
# labels from here
FIELD_NAMES = {"power_delay": later("Ready after switching on"),
               "press_presilence": later("Pause before a command"),
               "press_interkey": later("Pause between commands"),
               "hold_presilence": later("Pause before a held key"),
               "hold_interkey": later("Repeat gap while held"),
               "input_delay": later("Ready after changing input"),
               "app_power_delay": later("Apps ready after switching on"),
               "inter_device_delay": later("Pause before the next device")}


def _milliseconds(device: dict) -> None:
    for field in MILLISECOND_FIELDS:
        value = device.get(field)
        if value is None or (type(value) is int and value >= 0):
            continue
        try:
            number = float(str(value).strip())
        except ValueError:
            number = None
        if number is None or not number.is_integer() or number < 0:
            from .problems import Problem, say
            raise Problem(say("build.not_milliseconds",
                              device=device.get("label") or device.get("id"),
                              field=translated(FIELD_NAMES.get(field, field)), value=value))
        device[field] = int(number)


def clean(device: dict) -> dict:
    """Return a defensive copy after enforcing the portable boundary."""
    out = deepcopy(device)
    validate(out)
    _milliseconds(out)
    out["commands"] = [list(command) for command in out["commands"]]
    return out


def is_portable(device: dict) -> bool:
    try:
        validate(device)
    except (TypeError, ValueError):
        return False
    return True


def input_names(device: dict) -> list[str]:
    """The inputs a device can be switched to, in order, however it reaches them.

    Directly chosen inputs, the values a cycle steps through, or - for an imported
    device - the values of its own Input state. A cycle-only device has no direct
    inputs at all, and offering nothing for it is how an activity could not say which
    input to end on.
    """
    names = [entry[0] if isinstance(entry, (list, tuple)) else entry
             for entry in device.get("inputs") or []]
    names += [v for v in (device.get("input_cycle") or {}).get("values", [])
              if v not in names]
    if not names:
        for state in device.get("states") or []:
            if state.get("id") == "Input":
                names = [a["name"] for a in state.get("actions", []) if a.get("name")] \
                    or list(state.get("values", []))
    return names


def inputs_from_commands(project: dict, *, changes: Counter[str] | None = None) -> list[str]:
    """Make an input of each command an activity switches a device "to" when the
    device has no inputs at all, and say which.

    The input picker offers such a device's commands instead, and every remote's build
    skipped what was picked there ("'AVR-235' has no input 'InputDvd'"): the activity
    never switched. Each becomes an input sent by that command, named as the command is
    (`InputDvd`): Logitech's software showed a command's own name, and a name made up
    from it ("DVD") was one nobody chose. A device with inputs of its own - listed,
    stepped through or read off a remote - is left as it is; a step naming one of its
    inputs by that input's command says the input's own name.
    """
    by_id = {device.get("id"): device for device in project.get("devices") or []}
    added = []

    def adopt(device_id, name):
        device = by_id.get(device_id)
        if device is None or not isinstance(name, str):
            return name
        inputs = device.get("inputs") or []
        for entry in inputs:
            label, *command = entry if isinstance(entry, (list, tuple)) else [entry]
            if name in (label, *command):
                if changes is not None and name != label:
                    changes["input reference"] += 1
                return label
        commands = {row[0] for row in device.get("commands") or [] if row}
        if input_names(device) or name not in commands | set(device.get("signals") or {}):
            return name
        device["inputs"] = [*inputs, [name, name]]
        added.append(tr("{device}: {input} is now one of its inputs",
                        device=repr(device.get("label", device_id)), input=name))
        return name

    def walk(node):
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            if len(node) == 3 and node[0] == "input" and isinstance(node[1], str):
                node[2] = adopt(node[1], node[2])
            else:
                for item in node:
                    walk(item)

    for activity in project.get("activities") or []:
        pair = activity.get("input")
        if isinstance(pair, list) and len(pair) == 2:
            pair[1] = adopt(pair[0], pair[1])
        walk(activity)
    return added


# What Logitech's own Harmony 900 configurations put on the transport skip keys when the
# device has no command of the key's own name, most common first (measured over the
# donors: NextTrack 12, ChapterNext 10, Replay 10, ...). A device whose skip is called
# ChapterNext or NextTrack otherwise left both keys doing nothing.
KEY_STAND_INS = {
    "SkipForward": ("SkipForward", "NextTrack", "ChapterNext", "NextChapter", "Skip",
                    "Advance", "Next"),
    "SkipBack": ("SkipBack", "SkipBackward", "PreviousTrack", "ChapterPrev",
                 "PrevChapter", "PreviousChapter", "Replay", "Prev"),
}
KEYS_FILLED = "free_keys_filled"


def free_key_assignments(bound: dict, available) -> dict:
    """{command name: key} for the skip keys nothing is bound to yet.

    `bound` is {command name: its key, a list of keys, or None}. Only commands with no
    key of their own are offered, and only keys the remote has.
    """
    taken = set()
    for keys in bound.values():
        taken.update(keys if isinstance(keys, list) else [keys] if keys else [])
    out = {}
    for key, names in KEY_STAND_INS.items():
        if key in taken or key not in available:
            continue
        for name in names:
            if name in bound and not bound[name] and name not in out:
                out[name] = key
                break
    return out


# The keys an activity's volume device takes; every other key goes to its control device.
VOLUME_KEYS = ("VolumeUp", "VolumeDown", "VolumeMute")


def default_keys(devices, *, display=None, volume=None, control=None,
                 bound=None) -> dict:
    """{key: (device id, command)} for what an activity's keys do when it gives them
    nothing of their own: volume and mute the volume device's (the display's when it
    names none), every other key the control device's command on that key - each
    device's own keys (a command's fifth field), as the builders route them (the 900's
    `_default_hard_buttons`, the One's `_routed_keys`). `bound` is the activity's
    `bound_keys` where it has them: an imported activity routes only those, so no other
    key is said to send anything."""
    by_id = {str(device.get("id")): device for device in devices or []}

    def slots(device_id):
        out = {}
        for command in (by_id.get(str(device_id)) or {}).get("commands") or []:
            keys = command[4] if len(command) > 4 else None
            for key in keys if isinstance(keys, (list, tuple)) else [keys] if keys else []:
                out.setdefault(key, (str(device_id), command[0]))
        return out
    volume = volume or display
    out = {key: value for key, value in slots(volume).items() if key in VOLUME_KEYS}
    for key, value in slots(control).items():
        out.setdefault(key, value)
    if bound is not None:
        bound = set(bound)
        out = {key: value for key, value in out.items() if key in bound}
    return out


def screen_buttons(device: dict, keys_off=False) -> list:
    """The buttons on a device's own page of the remote's screen, in order: each
    ``[command, label]`` or ``[command, label, icon]``, or None for a gap.

    A device carries them as `screen_buttons` once its page has been read from a
    configuration or arranged in the editor. Logitech's pages show a chosen few commands
    in an order of their own - often under other names, now and then one command twice -
    and an older project has no such list. Its page is then every command with a label,
    in the order of its commands, which is how it was always built - less, with
    ``keys_off``, every command a hard key sends, as a remote whose profile says
    ``keys_off_device_page`` lays its pages out (Logitech's 900s). ``keys_off`` may
    instead be the remote's own rule, as its builder applies it
    (`RemoteProfile.device_page_rule`): ``(command, keys it sends from) -> hidden``,
    where a key two commands name sends the first. A button whose
    command the device no longer has is dropped, and so are gaps after the last button;
    gaps before the first are Logitech's own, and kept."""
    names = {str(row[0]) for row in device.get("commands") or [] if row}
    page = device.get("screen_buttons")
    if page is None:
        icons = device.get("icons") or {}
        rows = [row for row in device.get("commands") or [] if row]
        if callable(keys_off):
            sends = {}
            for row in rows:
                for key in _slots(row):
                    sends.setdefault(key, row[0])

            def hidden(row):
                return keys_off(row[0], [key for key, sender in sends.items()
                                         if sender == row[0]])
        else:
            def hidden(row):
                return bool(keys_off and _slots(row))
        page = [[row[0], row[1]] + ([icons[row[0]]] if row[0] in icons else [])
                for row in rows if len(row) > 1 and row[1] and not hidden(row)]
    out = [list(entry) if entry else None for entry in page
           if entry is None or entry[0] in names]
    while out and out[-1] is None:
        out.pop()
    return out


def _slots(row) -> list:
    """The keys a command row binds (its fifth field: a key, a list of them, or None)."""
    slots = row[4] if len(row) > 4 else None
    if not slots:
        return []
    return list(slots) if isinstance(slots, (list, tuple)) else [slots]


def rename_screen_command(device: dict, old: str, new: str | None) -> None:
    """Follow a command renamed (or removed, when ``new`` is None) on the device's page,
    if it has one of its own."""
    page = device.get("screen_buttons")
    if page is None:
        return
    device["screen_buttons"] = [
        entry if entry is None or entry[0] != old else [new, *entry[1:]]
        for entry in page if entry is None or entry[0] != old or new is not None]


POWER_FIELDS = ("power_cmd", "power_on_cmd", "power_off_cmd")


def rename_commands(device: dict, renames: dict, activities=()) -> None:
    """Follow commands renamed in the editor - {old: new} - everywhere the device and
    the project's activities name them: its power, inputs, states, number keys, icons
    and page, and the activities' steps, keys, buttons, screen pages, favourites, the
    key after a favourite and Sound and Picture layouts (project_references). Renaming
    one used to keep the old name in some of them, and the device was refused on Save
    for commands with no code."""
    from . import project_references
    project = {"devices": [device], "activities": list(activities or [])}
    project_references.rename(project, project_references.COMMAND, device.get("id"),
                              renames)


def remove_commands(project: dict, device_id, names) -> list[str]:
    """Take every use of a device's removed commands out of the project - its own
    power, inputs and states, the activities' steps, keys, buttons, favourites and
    layouts - each by the rule of its place, and say each one: "<where> - <command>".
    A use left behind named a command the device no longer had, and once another was
    renamed to that name, sent that one instead."""
    from . import project_references
    gone = project_references.remove(project, project_references.COMMAND, device_id, names)
    return list(dict.fromkeys(f"{ref.where} - {ref.name}" for ref in gone))


def rename_state_values(device: dict, state_id: str, renames: dict) -> None:
    """Rename the values of one of the device's own states - {old: new} - in its list,
    its routes and every ``{"set": state_id, "to": ...}`` step the device takes. A
    value's place in the list is what the remote stores, so the order is kept."""
    renames = {old: new for old, new in (renames or {}).items() if old and new and old != new}
    if not renames:
        return
    for state in device.get("control_states") or []:
        if state.get("id") != state_id:
            continue
        state["values"] = [renames.get(value, value) for value in state.get("values") or []]
        if isinstance(state.get("select"), dict):
            state["select"] = {renames.get(value, value): route
                               for value, route in state["select"].items()}

    def walk(node):
        if isinstance(node, dict):
            if node.get("set") == state_id and node.get("to") in renames:
                node["to"] = renames[node["to"]]
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for field in ("inputs", "control_states", "input_cycle", "power_off_steps"):
        walk(device.get(field))


def rename_inputs(device: dict, renames: dict, activities=()) -> None:
    """Follow inputs renamed - {old: new} - everywhere the device and the project's
    activities name them: its inputs, online inputs and input cycle, and each activity's
    input and input steps - starting, ending, on keys, buttons, screen pages, favourites
    and layouts - so every activity still switches to the same one."""
    from . import project_references
    renames = {old: new for old, new in (renames or {}).items() if old and new and old != new}
    if not renames:
        return
    inputs = device.get("inputs")
    if inputs:
        device["inputs"] = [[renames.get(entry[0], entry[0]), *entry[1:]]
                            if isinstance(entry, (list, tuple)) and entry else entry
                            for entry in inputs]
    project = {"devices": [device], "activities": list(activities or [])}
    project_references.rename(project, project_references.INPUT, device.get("id"), renames)


def remove_inputs(project: dict, device_id, names) -> list[str]:
    """Take every use of a device's removed inputs out of the project - its online
    inputs and input cycle, an activity's input and its input steps - and say each one:
    "<where> - <input>". An activity left switching to an input the device no longer
    had switched to nothing, or to the next input given that name."""
    from . import project_references
    gone = project_references.remove(project, project_references.INPUT, device_id, names)
    return list(dict.fromkeys(f"{ref.where} - {ref.name}" for ref in gone))


def _keys_held_twice(device: dict, profile):
    """(key, the command first on it, another command on it), in the rows' order."""
    aliases = profile.hard_key_aliases
    keys = set(profile.hard_keys)
    assigned = {}
    for row in device.get("commands") or []:
        if len(row) < 5 or not row[4]:
            continue
        for slot in row[4] if isinstance(row[4], (list, tuple)) else [row[4]]:
            key = aliases.get(slot, slot)
            if key not in keys:
                continue
            first = assigned.setdefault(key, row[0])
            if first != row[0]:
                yield key, first, row[0]


def keys_in_conflict(device: dict, profile) -> dict[str, list[str]]:
    """{key: its commands} for every key more than one command is on: what a build
    refuses (key_conflicts), for the page that has to say so before one is tried."""
    out: dict[str, list[str]] = {}
    for key, first, second in _keys_held_twice(device, profile):
        held = out.setdefault(key, [first])
        if second not in held:
            held.append(second)
    return out


def key_conflicts(device: dict, profile):
    """Two commands assigned to one physical key, including older spellings of it."""
    from .problems import say
    for key, first, second in _keys_held_twice(device, profile):
        yield say("build.key_conflict", device=device.get("label") or device.get("id"),
                  button=profile.key_label(key), first=first, second=second)


def command_rows(device: dict) -> list[list]:
    """A device's command rows as lists, made so in place, for code that changes them.

    The editor handed rows back as tuples, and a project changed in the window kept them
    until it was saved and read again - so renaming or dropping a key in one (moving a
    Harmony 900 project to the One) failed with "'tuple' object does not support item
    assignment"."""
    rows = [list(row) for row in device.get("commands") or []]
    if "commands" in device:
        device["commands"] = rows
    return rows


def _names(entry, ours: str) -> bool:
    """Whether one step, key, button or favourite payload points at device ``ours``."""
    if isinstance(entry, dict):
        if entry.get("macro"):
            return any(_names(inner, ours) for inner in entry["macro"])
        return str(entry.get("device")) == ours
    if isinstance(entry, (list, tuple)):
        if len(entry) == 2:                            # (device, command) shorthand
            return str(entry[0]) == ours
        if len(entry) >= 2:                            # [kind, device, ...] or a button
            return str(entry[1]) == ours
    return False


def copy_label(label: str, taken) -> str:
    """A copy's name: "Watch TV (2)", or the next number no other has. A copy of a
    copy counts on from the original's name, not "Watch TV (2) (2)"."""
    base = re.sub(r"\s*\(\d+\)$", "", (label or "").strip())
    used = {str(name).strip().casefold() for name in taken if name}
    number = 2
    while f"{base} ({number})".casefold() in used:
        number += 1
    return f"{base} ({number})"


def device_copy(project: dict, device: dict, new_id: str) -> dict:
    """A copy of a device under its own id and name, to change what differs: the
    commands, timing and inputs come along; no activity uses it yet."""
    copy = deepcopy(device)
    copy["id"] = new_id
    copy["label"] = copy_label(device.get("label"),
                               [d.get("label") for d in project.get("devices") or []])
    return copy


def place_device_copy(project: dict, original: dict, copy: dict) -> None:
    """The copy goes in under its original, and the off button turns it off as it does
    the original."""
    devices = project.setdefault("devices", [])
    at = next((i for i, d in enumerate(devices) if d is original), len(devices) - 1)
    devices.insert(at + 1, copy)
    off = project.get("power_off_all")
    if off is not None and str(original.get("id")) in {str(d) for d in off}:
        off.append(copy["id"])


def activity_copy(activities: list, activity: dict, new_id: str) -> dict:
    """A copy of an activity under its own id and name - its devices, steps, keys,
    screen buttons, favourites and Sound and Picture layouts - to change what differs.
    The key that starts the original stays the original's: a key starts one
    activity."""
    copy = deepcopy(activity)
    copy["id"] = new_id
    copy["label"] = copy_label(activity.get("label"), [a.get("label") for a in activities])
    copy.pop("activity_button", None)
    return copy


# What an activity loses with the device in a role: in the words its Devices page asks
# for the role in, where another is chosen.
ROLE_LOST = {
    "display": later("the device you watch on (choose another on its Devices page)"),
    "control": later("the device play, channels and menus go to (choose another on its "
                     "Devices page)"),
    "volume": later("the device volume goes to (choose another on its Devices page)")}
# An activity's roles as its row names them.
ROLE_NAMES = {"display": later("Watch on"), "volume": later("Volume"),
              "control": later("Play and menus")}


def in_off_order(project: dict, items: list, key=lambda item: item) -> list:
    """``items`` - devices, ids, indices - in the order Off switches them off: the
    project's `power_off_order` (device ids, chosen on the Activities tab), then those it
    does not name, in their own order. It orders only: which devices Off switches off
    stays each remote's own rule. A soundbar the TV turns off over HDMI-CEC needs its
    own Off before the TV's."""
    rank = {str(did): number
            for number, did in enumerate(project.get("power_off_order") or [])}
    placed = sorted(enumerate(items),
                    key=lambda pair: (rank.get(str(key(pair[1])), len(rank)), pair[0]))
    return [item for _position, item in placed]


def remove_device(project: dict, device_id) -> list[str]:
    """Take a device out of a project with everything that points at it, and say what
    went: one line per activity that used it.

    A step, key or favourite that sends to it goes; a screen button leaves its place
    empty; a role it played is left unset for the owner to choose again; its RF blaster
    assignment and its place in the Off lists go (project_references). Removing only
    the device left activities naming it, which the 900 and 1100 then wrote into the
    file. ``remove_device(deepcopy(project), id)`` says what a removal would take."""
    from . import project_references as refs
    ours = refs.canonical(device_id)
    project["devices"] = [d for d in project.get("devices") or []
                          if refs.canonical(d.get("id")) != ours]
    favourites = {id(a): len(a.get("image_buttons") or [])
                  for a in project.get("activities") or []}
    gone = [ref for ref in refs.walk(project) if ref.device == ours]
    before = refs.empties(project)
    for ref in reversed(gone):
        ref.drop()
    refs.tidy(project, before)
    lines = []
    for activity in project.get("activities") or []:
        mine = [ref for ref in gone if ref.holder is activity]
        if not mine:
            continue
        what = []

        def where(container, kind=None):
            return [ref for ref in mine if ref.container == container
                    and (kind is None or ref.kind == kind)]
        roles = {ref.part for ref in where("roles")}
        # tr: what follows is a list after an activity's name, of what it loses when a
        # device is deleted: "Watch TV: its input, 2 screen buttons"
        what += [translated(lost) for role, lost in ROLE_LOST.items() if role in roles]
        what += [tr("its {role} role", role=ref.part.lower())
                 for ref in where("extra roles")]
        if where("input", refs.DEVICE):
            what.append(tr("its input"))
        steps = len({id(ref._drop) for ref in where("enter", refs.DEVICE)}
                    | {id(ref._drop) for ref in where("leave", refs.DEVICE)})
        if steps:
            what.append(trn("{n} starting or ending step", "{n} starting or ending steps", steps))
        keys = len({ref.part for ref in where("hard_macros")})
        if keys:
            what.append(trn("steps on {n} key", "steps on {n} keys", keys))
        buttons = len({ref.where for ref in where("soft_buttons") + where("screen_groups")})
        if buttons:
            what.append(trn("{n} screen button", "{n} screen buttons", buttons))
        lost = favourites.get(id(activity), 0) - len(activity.get("image_buttons") or [])
        if lost:
            what.append(trn("{n} favourite", "{n} favourites", lost))
        for ref in where("layouts", refs.DEVICE):
            what.append(tr("its Sound layout (back to the default)")
                        if ref.part == "sound" else
                        tr("its Picture layout (back to the default)"))
        if where("channel_confirm", refs.DEVICE):
            what.append(tr("the key pressed after a favourite's number"))
        if what:
            lines.append(f"{activity.get('label') or tr('Activity')}: " + ", ".join(what))
    return lines


def fill_free_keys(project: dict, available) -> int:
    """Bind each device's skip keys to its own equivalent, once per device. Returns how
    many were bound. A device is marked when done, so a key its owner clears later stays
    clear."""
    filled = 0
    for device in project.get("devices") or []:
        if device.get(KEYS_FILLED):
            continue
        commands = [c for c in command_rows(device) if c]
        bound = {c[0]: (c[4] if len(c) > 4 else None) for c in commands}
        new = free_key_assignments(bound, available)
        for command in commands:
            if command[0] in new:
                while len(command) < 5:
                    command.append(None)
                command[4] = new[command[0]]
                filled += 1
        device[KEYS_FILLED] = True
    return filled


def rename_hard_keys(project: dict, aliases: dict, *, changes: Counter[str] | None = None) -> int:
    """Rename physical-key bindings a remote's profile no longer calls that, in place.

    A key is bound in three places: a device command's hard slot (one name or a list),
    an activity's `hard_macros`, and the keys an imported activity routes from its
    devices (`bound_keys`). All are renamed - a device's key renamed alone went dead in
    every activity that listed it under the old name. A binding that would collide with
    one already on the new name is kept as it was rather than overwrite it. Returns how
    many were renamed (the `bound_keys` follow the devices', and are not counted).
    """
    if not aliases:
        return 0
    renamed = 0
    for device in project.get("devices") or []:
        for command in command_rows(device):
            if len(command) < 5 or not command[4]:
                continue
            slots = command[4] if isinstance(command[4], list) else [command[4]]
            fixed = [aliases.get(slot, slot) for slot in slots]
            renamed += sum(a != b for a, b in zip(slots, fixed))
            command[4] = fixed if isinstance(command[4], list) else fixed[0]
    for activity in project.get("activities") or []:
        macros = activity.get("hard_macros") or {}
        for old, new in aliases.items():
            if old in macros and new not in macros:
                macros[new] = macros.pop(old)
                renamed += 1
        bound = activity.get("bound_keys")
        if bound:
            activity["bound_keys"] = list(dict.fromkeys(
                aliases.get(key, key) for key in bound))
            if changes is not None and activity["bound_keys"] != bound:
                changes["activity key list"] += 1
    return renamed


def normalise_project(project: dict, *, changes: Counter[str] | None = None) -> dict:
    """Migrate and validate devices. Report changes to key assignments and inputs
    separately from internal bookkeeping such as the free_keys_filled marker."""

    from . import backends, remotes

    profile = remotes.for_project(project)
    if changes is None:
        changes = Counter()
    if renamed := rename_hard_keys(project, profile.hard_key_aliases, changes=changes):
        changes["key name"] += renamed
    if filled := fill_free_keys(project, profile.hard_keys):
        changes["skip key"] += filled
    backend = backends.for_profile(profile)
    # what a remote's build would do unasked, written into the project so it shows
    name_keys = getattr(backend, "name_activity_keys", None)
    if name_keys is not None and (named := name_keys(project)):
        changes["activity key"] += named
    migrated = []
    for device in project.get("devices") or []:
        # typed text first: a device with it is not yet valid, and is otherwise sent to
        # the legacy migration as if it were an old 900 record
        if isinstance(device, dict):
            from . import device_json
            device_json.integer_parameters(device)
        migrated.append(clean(device) if is_portable(device)
                        else _migrated(device, backend))
    project["devices"] = migrated
    _promote_native_signals(migrated)
    added = inputs_from_commands(project, changes=changes)
    if added:
        changes["input"] += len(added)
    return project


def _migrated(device: dict, backend) -> dict:
    """A device that is not a valid portable one, made one by the backend that reads its
    older format. Only the 900's backend has one (`migrate_legacy_device`); calling it on
    any other remote's raised AttributeError, so the backend whose format the record is
    (`backends.for_legacy_device`) is asked instead, and a device no backend claims is
    refused with what is wrong with it."""
    from . import backends
    migrate = getattr(backend, "migrate_legacy_device", None)
    if migrate is None:
        try:
            migrate = getattr(backends.for_legacy_device(device), "migrate_legacy_device")
        except (LookupError, AttributeError):
            validate(device)                  # raises, naming what the device lacks
            return clean(device)
    return migrate(device)


def typed_values_as_numbers(project: dict) -> int:
    """Protocol values an older editor saved as typed text, made the hexadecimal numbers
    it showed (`device_json.integer_parameters`); how many. Run once on open: what it
    writes back is numbers, which it leaves alone."""
    from . import device_json
    return sum(device_json.integer_parameters(device)
               for device in project.get("devices") or [] if isinstance(device, dict))


def native_only(project: dict) -> int:
    """How many commands in a project are a remote's native code ("backend-opaque") -
    playable only on the remote they were read from."""
    return sum(signal.get("kind") == "backend-opaque"
               for device in project.get("devices") or []
               for signal in (device.get("signals") or {}).values()
               if isinstance(signal, dict))


def _promote_native_signals(devices: list[dict]) -> None:
    """Native-only commands become portable protocols where their backend can convert them.

    Every installed backend is offered every device, whatever the project's remote: a
    device keeps its native evidence however often it moves between remotes, and each
    backend converts only its own (`promote_native_signals`, optional).
    """
    from . import backends
    for name in backends.installed():
        try:
            promote = getattr(backends.get(name), "promote_native_signals", None)
        except (LookupError, TypeError):
            continue
        if promote is not None:
            for device in devices:
                promote(device)


def make_and_model(maker, model) -> str:
    """"Samsung UN55TU7000": a device's maker and model as one line, the maker once where
    the model's name already starts with it ("Apple TV (4K)" by Apple, not "Apple Apple
    TV (4K)"). Either may be missing."""
    maker, model = (maker or "").strip(), (model or "").strip()
    if maker and re.match(re.escape(maker) + r"(\W|$)", model, re.IGNORECASE):
        return model
    return " ".join(part for part in (maker, model) if part)
