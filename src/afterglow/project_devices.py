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

from copy import deepcopy

from . import ir_signal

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
        raise ValueError("project command names must be unique")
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


def _milliseconds(device: dict) -> None:
    for field in MILLISECOND_FIELDS:
        value = device.get(field)
        if value is None or isinstance(value, int) and not isinstance(value, bool):
            continue
        try:
            number = float(str(value).strip())
        except ValueError:
            number = None
        if number is None or number != int(number) or number < 0:
            raise ValueError(f"device {device.get('label') or device.get('id')!r}: {field} "
                             f"is {value!r}, not a number of milliseconds")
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


# Abbreviations an input's command spells as a word ("InputHdmi1"), as Logitech's
# input names write them ("HDMI 1").
_INPUT_WORDS = {word.casefold(): word for word in (
    "AV", "TV", "HDMI", "DVI", "VGA", "USB", "PC", "RGB", "CD", "DVD", "VCR", "FM", "AM",
    "AUX", "DTV", "ATV", "BD", "LAN", "DVR", "SAT", "CBL", "MD", "DAB", "HD", "SD", "S")}


def input_label(name: str) -> str:
    """An input as a person reads it: a command name like `InputHdmi1` becomes `HDMI 1`
    and `InputComponent` `Component`; anything else - `HDMI 1`, `Netflix` - is already
    one, and stays as it is."""
    match = re.fullmatch(r"Input([A-Z][A-Za-z]*?)(\d*)", name or "")
    if not match:
        return name
    words = re.findall(r"[A-Z][a-z]*", match[1])
    spelled = " ".join(_INPUT_WORDS.get(word.casefold(), word) for word in words)
    return f"{spelled} {match[2]}".strip() if match[2] else spelled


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


def inputs_from_commands(project: dict) -> list[str]:
    """Make an input of each command an activity switches a device "to" when the
    device has no inputs at all, and say which.

    The input picker offers such a device's commands instead, and every remote's build
    skipped what was picked there ("'AVR-235' has no input 'InputDvd'"): the activity
    never switched. Each becomes an input sent by that command, under the name a person
    reads (`InputDvd` is "DVD"), and the steps say that name. A device with inputs of
    its own - listed, stepped through or read off a remote - is left as it is.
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
                return label
        commands = {row[0] for row in device.get("commands") or [] if row}
        if input_names(device) or name not in commands | set(device.get("signals") or {}):
            return name
        label = input_label(name)
        device["inputs"] = [*inputs, [label, name]]
        added.append(f"{device.get('label', device_id)!r}: {name} is now its input "
                     f"{label!r}")
        return label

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


def default_keys(devices, *, display=None, volume=None, control=None) -> dict:
    """{key: (device id, command)} for what an activity's keys do when it gives them
    nothing of their own: volume and mute the volume device's (the display's when it
    names none), every other key the control device's command on that key - each
    device's own keys (a command's fifth field), as the builders route them (the 900's
    `_default_hard_buttons`, the One's `_routed_keys`)."""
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
    return out


def screen_buttons(device: dict) -> list:
    """The buttons on a device's own page of the remote's screen, in order: each
    ``[command, label]`` or ``[command, label, icon]``, or None for a gap.

    A device carries them as `screen_buttons` once its page has been read from a
    configuration or arranged in the editor. Logitech's pages show a chosen few commands
    in an order of their own - often under other names, now and then one command twice -
    and an older project has no such list. Its page is then every command with a label,
    in the order of its commands, which is how it was always built. A button whose
    command the device no longer has is dropped, and so are gaps after the last button;
    gaps before the first are Logitech's own, and kept."""
    names = {str(row[0]) for row in device.get("commands") or [] if row}
    page = device.get("screen_buttons")
    if page is None:
        icons = device.get("icons") or {}
        page = [[row[0], row[1]] + ([icons[row[0]]] if row[0] in icons else [])
                for row in device.get("commands") or []
                if row and len(row) > 1 and row[1]]
    out = [list(entry) if entry else None for entry in page
           if entry is None or entry[0] in names]
    while out and out[-1] is None:
        out.pop()
    return out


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
    the project's activities name them: its power, inputs, number keys and page, and the
    activities' steps, keys and buttons. Renaming one used to keep the old name in all of
    them, and the device was refused on Save for commands with no code."""
    renames = {old: new for old, new in (renames or {}).items() if old and new and old != new}
    if not renames:
        return

    def name(value):
        return renames.get(value, value) if isinstance(value, str) else value

    def sequence(value):
        """A command, or device-local steps: names and ``{"command"}`` steps renamed."""
        if not isinstance(value, list):
            return name(value)
        return [name(step) if isinstance(step, str)
                else {**step, "command": name(step["command"])}
                if isinstance(step, dict) and "command" in step else step
                for step in value]

    for field in POWER_FIELDS:
        if device.get(field):
            device[field] = name(device[field])
    if device.get("power_off_steps"):
        device["power_off_steps"] = sequence(device["power_off_steps"])
    if device.get("inputs"):
        device["inputs"] = [[entry[0], sequence(entry[1]), *entry[2:]] if len(entry) > 1
                            else list(entry) for entry in device["inputs"]]
    # the device's other states: the steps to each value, and around and between them
    for state in device.get("control_states") or []:
        for route in (state.get("select") or {}).values():
            if isinstance(route, dict) and isinstance(route.get("steps"), list):
                route["steps"] = sequence(route["steps"])
        for key in ("next", "previous", "start", "finish"):
            if isinstance(state.get(key), list):
                state[key] = sequence(state[key])
    cycle = device.get("input_cycle")
    if isinstance(cycle, dict):
        for key in ("next", "previous", "start", "finish"):
            if cycle.get(key):
                cycle[key] = sequence(cycle[key])
    numeric = device.get("numeric")
    if isinstance(numeric, dict):
        if numeric.get("finish"):
            numeric["finish"] = name(numeric["finish"])
        if isinstance(numeric.get("digits"), dict):
            numeric["digits"] = {digit: name(command)
                                 for digit, command in numeric["digits"].items()}
    if isinstance(device.get("icons"), dict):
        device["icons"] = {name(command): icon for command, icon in device["icons"].items()}
    # A device read from a 900 or 1100 carries its states whole (builder.devices); the
    # commands they send are renamed too, or the build sends a name the device lost.
    for state in device.get("states") or []:
        for action in state.get("actions") or []:
            for step in action.get("actions") or []:
                if step.get("operation") != "SendCommand":
                    continue
                params = [list(param) for param in step.get("params") or []]
                found = dict((str(key), value) for key, value, *_ in params)
                if str(found.get("DeviceId", device.get("id"))) != str(device.get("id")):
                    continue
                step["params"] = [[key, name(value)] if key == "Command" else [key, value]
                                  for key, value, *_ in params]
    for old, new in renames.items():
        rename_screen_command(device, old, new)

    ours = str(device.get("id"))

    def step(entry):
        if isinstance(entry, (list, tuple)) and len(entry) >= 3 and entry[0] == "command" \
                and str(entry[1]) == ours:
            return [entry[0], entry[1], name(entry[2]), *entry[3:]]
        return entry

    def steps(entries):
        return [step(entry) for entry in entries or []]

    for activity in activities or []:
        for field in ("enter", "leave"):
            if activity.get(field):
                activity[field] = steps(activity[field])
        if activity.get("hard_macros"):
            activity["hard_macros"] = {key: steps(macro)
                                       for key, macro in activity["hard_macros"].items()}
        buttons = []
        for button in activity.get("soft_buttons") or []:
            if isinstance(button, dict):
                button = dict(button)
                if str(button.get("device")) == ours:
                    button["command"] = name(button.get("command"))
                if button.get("macro"):
                    button["macro"] = steps(button["macro"])
            elif isinstance(button, (list, tuple)) and len(button) >= 3 \
                    and str(button[1]) == ours:
                button = [button[0], button[1], name(button[2]), *button[3:]]
            buttons.append(button)
        if "soft_buttons" in activity:
            activity["soft_buttons"] = buttons
        favourites = []
        for favourite in activity.get("image_buttons") or []:
            favourite = list(favourite)
            if len(favourite) > 2 and favourite[1] == "command" \
                    and isinstance(favourite[2], (list, tuple)) \
                    and str(favourite[2][0]) == ours:
                favourite[2] = [favourite[2][0], name(favourite[2][1]), *favourite[2][2:]]
            elif len(favourite) > 2 and favourite[1] == "macro":
                favourite[2] = steps(favourite[2])
            favourites.append(favourite)
        if "image_buttons" in activity:
            activity["image_buttons"] = favourites
        confirm = activity.get("channel_confirm")
        if isinstance(confirm, (list, tuple)) and len(confirm) >= 2 \
                and str(confirm[0]) == ours:
            activity["channel_confirm"] = [confirm[0], name(confirm[1]), *confirm[2:]]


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
    ``["input", device, name]`` steps, so every activity still switches to the same one."""
    renames = {old: new for old, new in (renames or {}).items() if old and new and old != new}
    if not renames:
        return
    if device.get("inputs"):
        device["inputs"] = [[renames.get(entry[0], entry[0]), *entry[1:]]
                            if isinstance(entry, (list, tuple)) and entry else entry
                            for entry in device["inputs"]]
    if device.get("online_inputs"):
        device["online_inputs"] = [renames.get(name, name) for name in device["online_inputs"]]
    cycle = device.get("input_cycle")
    if isinstance(cycle, dict) and cycle.get("values"):
        cycle["values"] = [renames.get(name, name) for name in cycle["values"]]
    ours = str(device.get("id"))

    def walk(node):
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            if len(node) == 3 and node[0] == "input" and str(node[1]) == ours \
                    and isinstance(node[2], str):
                node[2] = renames.get(node[2], node[2])
            else:
                for item in node:
                    walk(item)

    for activity in activities or []:
        pair = activity.get("input")
        if isinstance(pair, list) and len(pair) == 2 and str(pair[0]) == ours \
                and isinstance(pair[1], str):
            pair[1] = renames.get(pair[1], pair[1])
        walk(activity)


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


# An activity's roles as its Devices page asks for them, and as its row names them.
ROLE_QUESTIONS = {"display": "you watch on", "volume": "volume goes to",
                  "control": "play, channels and menus go to"}
ROLE_NAMES = {"display": "Watch on", "volume": "Volume", "control": "Play and menus"}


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
    empty; a role it played is left unset for the owner to choose again. Removing only
    the device left activities naming it, which the 900 and 1100 then wrote into the
    file. ``remove_device(deepcopy(project), id)`` says what a removal would take."""
    ours = str(device_id)
    project["devices"] = [d for d in project.get("devices") or []
                          if str(d.get("id")) != ours]
    for field in ("power_off_all", "power_off_order"):
        if project.get(field) is not None:
            project[field] = [d for d in project[field] if str(d) != ours]
    lines = []
    for activity in project.get("activities") or []:
        what = []
        for role in ("display", "control", "volume"):
            if str(activity.get(role)) == ours:
                activity[role] = None
                # in the words its Devices page asks it in, where another is chosen
                what.append(f"the device {ROLE_QUESTIONS[role]} (choose another on its Devices "
                            f"page)")
                if role == "control" and isinstance(activity.get("channel_confirm"), str):
                    del activity["channel_confirm"]
        roles = activity.get("roles") or {}
        for name in [name for name, did in roles.items() if str(did) == ours]:
            del roles[name]
            what.append(f"its {name.lower()} role")
        if isinstance(activity.get("input"), (list, tuple)) \
                and str(activity["input"][0]) == ours:
            del activity["input"]
            what.append("its input")
        for field in ("power_on_devices", "power_off_devices", "power_leave_devices"):
            if activity.get(field) is not None:
                activity[field] = [d for d in activity[field] if str(d) != ours]
        steps = 0
        for field in ("enter", "leave"):
            kept = [s for s in activity.get(field) or [] if not _names(s, ours)]
            steps += len(activity.get(field) or []) - len(kept)
            if field in activity:
                activity[field] = kept
        if steps:
            what.append(f"{steps} starting or ending step(s)")
        macros = activity.get("hard_macros") or {}
        keys = 0
        for slot in list(macros):
            kept = [s for s in macros[slot] or [] if not _names(s, ours)]
            if len(kept) != len(macros[slot] or []):
                keys += 1
                if kept:
                    macros[slot] = kept
                else:
                    del macros[slot]
        if keys:
            what.append(f"steps on {keys} key(s)")
        buttons, gone = [], 0
        for button in activity.get("soft_buttons") or []:
            if button is not None and isinstance(button, dict) and button.get("macro"):
                kept = [s for s in button["macro"] if not _names(s, ours)]
                if len(kept) != len(button["macro"]):
                    gone += 1
                    button = {**button, "macro": kept} if kept else None
            elif button is not None and _names(button, ours):
                gone += 1
                button = None                          # its place stays, empty
            buttons.append(button)
        while buttons and buttons[-1] is None:
            buttons.pop()
        if "soft_buttons" in activity:
            activity["soft_buttons"] = buttons
        for group in activity.get("screen_groups") or []:
            kept = [b for b in group[1] if b.get("blank") or not _names(b, ours)]
            gone += len(group[1]) - len(kept)
            group[1] = kept
        if gone:
            what.append(f"{gone} screen button(s)")
        favourites = []
        for favourite in activity.get("image_buttons") or []:
            favourite = list(favourite)
            if len(favourite) > 2 and favourite[1] == "command" \
                    and isinstance(favourite[2], (list, tuple)) \
                    and str(favourite[2][0]) == ours:
                continue
            if len(favourite) > 2 and favourite[1] == "macro":
                favourite[2] = [s for s in favourite[2] or [] if not _names(s, ours)]
                if not favourite[2]:
                    continue
            favourites.append(favourite)
        lost = len(activity.get("image_buttons") or []) - len(favourites)
        if "image_buttons" in activity:
            activity["image_buttons"] = favourites
        if lost:
            what.append(f"{lost} favourite(s)")
        # a Sound or Picture layout given to it goes back to the activity's default
        layouts = activity.get("layouts") or {}
        for kind in [k for k, layout in layouts.items()
                     if str((layout or {}).get("device")) == ours]:
            del layouts[kind]
            what.append(f"its {kind.capitalize()} layout (back to the default)")
        if "layouts" in activity and not layouts:
            del activity["layouts"]
        confirm = activity.get("channel_confirm")
        if isinstance(confirm, (list, tuple)) and confirm and str(confirm[0]) == ours:
            del activity["channel_confirm"]
            what.append("the key pressed after a favourite's number")
        if what:
            lines.append(f"{activity.get('label') or 'Activity'}: " + ", ".join(what))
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


def rename_hard_keys(project: dict, aliases: dict) -> int:
    """Rename physical-key bindings a remote's profile no longer calls that, in place.

    A key is bound in two places: a device command's hard slot (one name or a list) and
    an activity's `hard_macros`. Both are renamed, and a binding that would collide with
    one already on the new name is kept as it was rather than overwrite it. Returns how
    many were renamed.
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
    return renamed


def normalise_project(project: dict) -> dict:
    """Migrate old project devices at the read boundary and validate current ones."""
    from . import backends, remotes

    profile = remotes.for_project(project)
    rename_hard_keys(project, profile.hard_key_aliases)
    fill_free_keys(project, profile.hard_keys)
    backend = backends.for_profile(profile)
    # what a remote's build would do unasked, written into the project so it shows
    name_keys = getattr(backend, "name_activity_keys", None)
    if name_keys is not None:
        name_keys(project)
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
    inputs_from_commands(project)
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
