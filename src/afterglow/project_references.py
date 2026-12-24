"""Every place a project names a device, a command or an input - one list.

A project refers to things by name or id: an activity's steps name a device and a
command, a favourite a device and a command, a device's power its own command, an input
step a device and one of its inputs. Each operation on a project - renaming a command,
taking out a device, leaving out what a remote cannot send, checking a build - used to
walk those places its own way, and each missed some (the screen pages of a 1100
activity, a Sound or Picture layout, a favourite's macro, a device's states). `walk`
is the one walk; the operations are written on it.

A reference is where a name is used, not where it is defined: a command row and its
code, an input's own entry, are what references point at. Activities are named by
nothing but their own key, so there are no references to them.

`canonical` is the one form names and ids are compared in.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable

from .i18n import later, tr, translated, trn
from .problems import quoted

DEVICE, COMMAND, INPUT = "device", "command", "input"
POWER_FIELDS = ("power_cmd", "power_on_cmd", "power_off_cmd")
SEQUENCE_KEYS = ("next", "previous", "start", "finish")

# Where a name is used is said as a path - "activity 'Watch TV', Play key" - whose parts
# are the texts below and the ones in `_Walk`.
# tr: what a device does in an activity
ROLES = {"display": later("display"), "volume": later("volume"), "control": later("control")}
LAYOUTS = {"sound": later("sound layout"), "picture": later("picture layout")}
ACTIVITY_LAYOUTS = {"sound": later("Sound layout"), "picture": later("Picture layout")}


def _in(where: str, place: str) -> str:
    return f"{where}, {place}"


def canonical(value) -> str | None:
    """A name or an id as it is compared: text, in one Unicode form. An id read from a
    file is a number one time and text the next ("7" and 7 are one device), and a name
    typed on one system and read on another may come in either form of an accented
    letter. Nothing else is folded: "Play" and "play" are two commands."""
    if value is None:
        return None
    return unicodedata.normalize("NFC", str(value))


@dataclass
class Reference:
    """One use of a name. ``device`` is the device the named thing belongs to (for a
    device reference, the device itself); ``name`` the command or input named, None for
    a device reference. ``where`` says it in the owner's words; ``holder`` is the
    device or activity that holds it, ``container`` what kind of place it is."""
    kind: str
    device: str | None
    name: str | None
    where: str
    holder: dict | None
    container: str
    _set: Callable[[Any], None] = field(repr=False)
    _drop: Callable[[], None] = field(repr=False)
    # which one of its kind of place: the role, the key, the layout
    part: str | None = None

    def set(self, value) -> None:
        """Point it at another name (or, for a device reference, another id)."""
        self._set(value)

    def drop(self) -> None:
        """Take it out, by the rule of the place it is in: a step goes, a button leaves
        its place empty, a role is left unset."""
        self._drop()

    def names(self, kind: str, device, name=None) -> bool:
        if self.kind != kind or canonical(self.device) != canonical(device):
            return False
        return name is None or canonical(self.name) == canonical(name)


# -- the walk -----------------------------------------------------------------------------

def _listed(holder: dict, key) -> list | None:
    """``holder[key]`` as a list, made one in place: the editors hand steps, buttons and
    inputs over as tuples, and a reference has to be able to move."""
    value = holder.get(key)
    if isinstance(value, tuple):
        value = holder[key] = list(value)
    return value if isinstance(value, list) else None


def _label(item: dict, fallback: str) -> str:
    return quoted(item.get("label") or item.get("id") or fallback)


class _Walk:
    def __init__(self, project: dict):
        self.project = project
        self.out: list[Reference] = []

    def add(self, kind, device, name, where, holder, container, set_, drop, part=None):
        self.out.append(Reference(kind, canonical(device), name, where, holder, container,
                                  set_, drop, part))

    # A device's own sequences: a command name, {"command": name}, {"set": ...} (a
    # state of its own) or {"delay_ms": ...}; a step naming another device is a step.
    def sequence(self, did, holder, value, where, container, replace, part=None):
        if isinstance(value, str):
            self.add(COMMAND, did, value, where, holder, container,
                     lambda new: replace(new), lambda: replace(None), part=part)
            return
        if not isinstance(value, list):
            return
        for i, step in enumerate(value):
            if isinstance(step, str):
                self.add(COMMAND, did, step, where, holder, container,
                         lambda new, i=i: value.__setitem__(i, new),
                         lambda step=step: _remove(value, step), part=part)
            elif isinstance(step, dict) and "command" in step:
                self.add(COMMAND, step.get("device", did), step["command"], where, holder,
                         container,
                         lambda new, step=step: step.__setitem__("command", new),
                         lambda step=step: _remove(value, step), part=part)
            elif isinstance(step, (list, tuple)):
                self.step(value, i, where, holder, container, part=part)

    # An activity's step: ["command", device, command], ["input", device, input],
    # ["state" | "delay" | "number", device, ...], (device, command), or a button dict.
    def step(self, steps: list, i: int, where, holder, container, *, button=False,
             part=None):
        entry = steps[i]
        def ref(*args):
            self.add(*args, part=part)

        def put(at, new, i=i):
            steps[i] = _with(steps[i], at, new)

        def drop(i=i, entry=entry):
            if button:
                steps[i] = None
            else:
                _remove(steps, entry)

        if isinstance(entry, dict):
            if entry.get("blank"):
                return
            if entry.get("macro") is not None:
                for j in range(len(entry["macro"])):
                    self.step(entry["macro"], j, where, holder, container, part=part)
                return
            if "device" in entry:
                ref(DEVICE, entry.get("device"), None, where, holder, container,
                         lambda new, entry=entry: entry.__setitem__("device", new), drop)
            if "command" in entry:
                ref(COMMAND, entry.get("device"), entry.get("command"), where, holder,
                         container,
                         lambda new, entry=entry: entry.__setitem__("command", new), drop)
            return
        if not isinstance(entry, (list, tuple)) or not entry:
            return
        if len(entry) == 2:                                 # (device, command) shorthand
            ref(DEVICE, entry[0], None, where, holder, container,
                     lambda new: put(0, new), drop)
            ref(COMMAND, entry[0], entry[1], where, holder, container,
                     lambda new: put(1, new), drop)
            return
        kind = entry[0]
        if button:                                          # (label, device, command, ...)
            ref(DEVICE, entry[1], None, where, holder, container,
                     lambda new: put(1, new), drop)
            ref(COMMAND, entry[1], entry[2], where, holder, container,
                     lambda new: put(2, new), drop)
            return
        if kind in ("command", "input", "state", "delay", "number") and len(entry) >= 2:
            ref(DEVICE, entry[1], None, where, holder, container,
                     lambda new: put(1, new), drop)
        if kind == "command" and len(entry) >= 3:
            ref(COMMAND, entry[1], entry[2], where, holder, container,
                     lambda new: put(2, new), drop)
        elif kind == "input" and len(entry) >= 3 and isinstance(entry[2], str):
            ref(INPUT, entry[1], entry[2], where, holder, container,
                     lambda new: put(2, new), drop)

    def steps(self, steps, where, holder, container, part=None):
        if isinstance(steps, list):
            for i in range(len(steps)):
                self.step(steps, i, where, holder, container, part=part)

    def buttons(self, buttons, where, holder, container):
        if not isinstance(buttons, list):
            return
        for i, button in enumerate(buttons):
            if button is None:
                continue
            label = button.get("label") if isinstance(button, dict) else button[0]
            self.step(buttons, i, _in(where, tr("button {name}", name=quoted(label))), holder,
                      container, button=True)

    def device(self, device: dict):
        did = device.get("id")
        where = tr("device {name}", name=_label(device, tr("device")))

        def field_ref(key, container):
            self.add(COMMAND, did, device[key], _in(where, tr("power")), device, container,
                     lambda new: device.__setitem__(key, new), lambda: device.pop(key, None),
                     part=key)

        for key in POWER_FIELDS:
            if device.get(key):
                field_ref(key, "power")
        if device.get("power_off_steps"):
            self.sequence(did, device, device["power_off_steps"],
                          _in(where, tr("power")),
                          "power", lambda new: device.__setitem__("power_off_steps", new),
                          part="off steps")
        inputs = _listed(device, "inputs") or []
        for i, entry in enumerate(inputs):
            if isinstance(entry, tuple):
                inputs[i] = entry = list(entry)
            if not isinstance(entry, list) or len(entry) < 2:
                continue
            if isinstance(entry[1], tuple):
                entry[1] = list(entry[1])
            self.sequence(did, device, entry[1],
                          _in(where, tr("input {name}", name=quoted(entry[0]))), "inputs",
                          lambda new, entry=entry: entry.__setitem__(1, new), part="input")
        for name in list(device.get("online_inputs") or []):
            online = device["online_inputs"]
            self.add(INPUT, did, name, _in(where, tr("inputs")), device, "inputs",
                     lambda new, name=name: online.__setitem__(online.index(name), new),
                     lambda name=name: _remove(online, name))
        cycle = device.get("input_cycle")
        if isinstance(cycle, dict):
            for key in SEQUENCE_KEYS:
                if cycle.get(key):
                    self.sequence(did, device, cycle[key], _in(where, tr("input cycle")),
                                  "inputs",
                                  lambda new, key=key: cycle.__setitem__(key, new),
                                  part="cycle")
            values = cycle.get("values")
            for name in list(values or []):
                self.add(INPUT, did, name, _in(where, tr("input cycle")), device,
                         "inputs",
                         lambda new, name=name: values.__setitem__(values.index(name), new),
                         lambda name=name: _remove(values, name))
        for state in device.get("control_states") or []:
            there = _in(where, tr("state {name}",
                                  name=quoted(state.get("label") or state.get("id"))))
            for route in (state.get("select") or {}).values():
                if isinstance(route, dict) and isinstance(route.get("steps"), list):
                    self.sequence(did, device, route["steps"], there, "states",
                                  lambda new, route=route: route.__setitem__("steps", new))
            for key in SEQUENCE_KEYS:
                if isinstance(state.get(key), list):
                    self.sequence(did, device, state[key], there, "states",
                                  lambda new, state=state, key=key: state.__setitem__(key, new))
        numeric = device.get("numeric")
        if isinstance(numeric, dict):
            there = _in(where, tr("number keys"))
            finish = numeric.get("finish")
            if isinstance(finish, str) and finish:
                self.add(COMMAND, did, finish, there, device, "numeric",
                         lambda new: numeric.__setitem__("finish", new),
                         lambda: numeric.pop("finish", None), part="finish")
            elif isinstance(finish, dict):                  # as read from a 900 or 1100
                self.send(finish, did, there, device, "numeric",
                          lambda: numeric.pop("finish", None), part="finish")
            digits = numeric.get("digits")
            for digit, value in list((digits or {}).items()) if isinstance(digits, dict) else ():
                if isinstance(value, str):                 # {digit: command}
                    self.add(COMMAND, did, value, there, device, "numeric",
                             lambda new, digit=digit: digits.__setitem__(digit, new),
                             lambda digit=digit: digits.pop(digit, None), part="digit")
                elif isinstance(value, list):              # {place: [{value, action}]}
                    for entry in value:
                        if isinstance(entry, dict) and isinstance(entry.get("action"), dict):
                            self.send(entry["action"], did, there, device, "numeric",
                                      lambda value=value, entry=entry: _remove(value, entry),
                                      part="digit")
        icons = device.get("icons")
        if isinstance(icons, dict):
            for command in list(icons):
                self.add(COMMAND, did, command, _in(where, tr("icons")), device, "icons",
                         lambda new, command=command: icons.__setitem__(new, icons.pop(command)),
                         lambda command=command: icons.pop(command, None))
        page = device.get("screen_buttons")
        if isinstance(page, list):
            for i, entry in enumerate(page):
                if entry:
                    def put(new, i=i):
                        page[i] = _with(page[i], 0, new)
                    self.add(COMMAND, did, entry[0], _in(where, tr("screen")), device,
                             "screen", put, lambda i=i: page.__setitem__(i, None))
        for kind, rows in (device.get("layout_buttons") or {}).items():
            if not isinstance(rows, list):
                continue
            for i, entry in enumerate(rows):
                if entry:
                    def put_row(new, rows=rows, i=i):
                        rows[i] = _with(rows[i], 1, new)
                    self.add(COMMAND, did, entry[1],
                             _in(where, translated(LAYOUTS.get(kind, "{kind} layout"), kind=kind)),
                             device, "layout_buttons", put_row,
                             lambda rows=rows, i=i: rows.__setitem__(i, None))
        # A device read from a 900 or 1100 carries its states whole; their SendCommand
        # names a device and a command.
        for state in device.get("states") or []:
            for action in state.get("actions") or []:
                for step in action.get("actions") or []:
                    self.send(step, did, _in(where, tr("states")), device, "states",
                              lambda action=action, step=step: _remove(action["actions"],
                                                                       step), part="state")

    def send(self, action: dict, did, where, holder, container, drop, part=None):
        """A 900 or 1100 action: its DeviceId (SendCommand, SetValue, ForceValue,
        SendDelay all name one) and a SendCommand's Command."""
        if not isinstance(action, dict) or not action.get("operation"):
            return
        found = {str(param[0]): param[1] for param in action.get("params") or []
                 if isinstance(param, (list, tuple)) and len(param) >= 2}
        target = found.get("DeviceId", did)

        def param(key, new):
            # each parameter a pair, as a list or a tuple as it was read
            action["params"] = [_with(pair, 1, new) if pair[0] == key else pair
                                for pair in action.get("params") or []]

        if "Command" in found and action["operation"] == "SendCommand":
            self.add(COMMAND, target, found["Command"], where, holder, container,
                     lambda new: param("Command", new), drop, part=part)
        if "DeviceId" in found:
            self.add(DEVICE, target, None, where, holder, container,
                     lambda new: param("DeviceId", new), drop, part=part)

    def activity(self, activity: dict):
        where = tr("activity {name}", name=_label(activity, tr("activity")))
        for role, said in ROLES.items():
            if activity.get(role) not in (None, ""):
                self.add(DEVICE, activity[role], None, _in(where, translated(said)), activity,
                         "roles", lambda new, role=role: activity.__setitem__(role, new),
                         lambda role=role: activity.__setitem__(role, None), part=role)
        roles = activity.get("roles")
        if isinstance(roles, dict):
            for name, did in list(roles.items()):
                self.add(DEVICE, did, None, _in(where, tr("{name} role", name=name)), activity,
                         "extra roles",
                         lambda new, name=name: roles.__setitem__(name, new),
                         lambda name=name: roles.pop(name, None), part=name)
        pair = activity.get("input")
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            def put_input(at, new):
                activity["input"] = _with(activity["input"], at, new)
            no_input = lambda: activity.pop("input", None)      # noqa: E731
            self.add(DEVICE, pair[0], None, _in(where, tr("input")), activity, "input",
                     lambda new, put=put_input: put(0, new), no_input)
            self.add(INPUT, pair[0], pair[1], _in(where, tr("input")), activity, "input",
                     lambda new, put=put_input: put(1, new), no_input)
        for key in ("power_on_devices", "power_off_devices", "power_leave_devices"):
            listed = activity.get(key)
            for did in list(listed or []):
                self.add(DEVICE, did, None, _in(where, tr("power")), activity, "power",
                         lambda new, listed=listed, did=did:
                             listed.__setitem__(listed.index(did), new),
                         lambda listed=listed, did=did: _remove(listed, did))
        for key, words in (("enter", tr("starting steps")), ("leave", tr("ending steps"))):
            self.steps(_listed(activity, key), _in(where, words), activity, key)
        macros = activity.get("hard_macros") or {}
        for slot in list(macros):
            self.steps(_listed(macros, slot), _in(where, tr("{key} key", key=slot)), activity,
                       "hard_macros", part=slot)
        self.buttons(_listed(activity, "soft_buttons"), where, activity, "soft_buttons")
        for group in activity.get("screen_groups") or []:
            members = group[1] if isinstance(group, (list, tuple)) and len(group) > 1 else []
            for i, member in enumerate(members):
                if not isinstance(member, dict) or member.get("blank"):
                    continue
                self.step(members, i, _in(where, tr(
                    # tr: a button on one of the groups an activity's screen has
                    "{group} button {name}", group=group[0],
                    name=quoted(member.get("label") or member.get("slot") or i))), activity,
                    "screen_groups")
        favourites = _listed(activity, "image_buttons")
        for i, favourite in enumerate(list(favourites or [])):
            if not isinstance(favourite, (list, tuple)) or len(favourite) < 3:
                continue
            there = _in(where, tr("favourite {name}", name=quoted(favourite[0])))
            if favourite[1] == "command" and isinstance(favourite[2], (list, tuple)):
                def put_favourite(at, new, i=i):
                    favourites[i] = _with(favourites[i], 2, _with(favourites[i][2], at, new))
                drop = lambda entry=favourite: _remove(favourites, entry)   # noqa: E731
                self.add(DEVICE, favourite[2][0], None, there, activity, "image_buttons",
                         lambda new, put=put_favourite: put(0, new), drop)
                self.add(COMMAND, favourite[2][0], favourite[2][1], there, activity,
                         "image_buttons", lambda new, put=put_favourite: put(1, new), drop)
            elif favourite[1] == "macro":
                if isinstance(favourite, tuple):
                    favourites[i] = favourite = list(favourite)
                if isinstance(favourite[2], tuple):
                    favourite[2] = list(favourite[2])
                self.steps(favourite[2], there, activity, "image_buttons")
        confirm = activity.get("channel_confirm")
        there = _in(where, tr("key after a favourite's number"))
        if isinstance(confirm, str) and confirm and activity.get("control"):
            self.add(COMMAND, activity["control"], confirm, there, activity,
                     "channel_confirm", lambda new: activity.__setitem__("channel_confirm", new),
                     lambda: activity.pop("channel_confirm", None))
        elif isinstance(confirm, (list, tuple)) and len(confirm) >= 2:
            def put_confirm(at, new):
                activity["channel_confirm"] = _with(activity["channel_confirm"], at, new)
            no_confirm = lambda: activity.pop("channel_confirm", None)   # noqa: E731
            self.add(DEVICE, confirm[0], None, there, activity, "channel_confirm",
                     lambda new, put=put_confirm: put(0, new), no_confirm)
            self.add(COMMAND, confirm[0], confirm[1], there, activity, "channel_confirm",
                     lambda new, put=put_confirm: put(1, new), no_confirm)
        layouts = activity.get("layouts")
        for kind, layout in list((layouts or {}).items()):
            if not isinstance(layout, dict):
                continue
            there = _in(where, translated(ACTIVITY_LAYOUTS.get(kind, "{kind} layout"),
                                          kind=kind.capitalize()))
            if layout.get("device") not in (None, ""):
                self.add(DEVICE, layout["device"], None, there, activity, "layouts",
                         lambda new, layout=layout: layout.__setitem__("device", new),
                         lambda kind=kind: layouts.pop(kind, None), part=kind)
            for slot, macro in (layout.get("hard_macros") or {}).items():
                self.steps(macro, _in(there, tr("{key} key", key=slot)), activity, "layout steps")
            self.buttons(layout.get("soft_buttons"), there, activity, "layout steps")

    def project_level(self):
        project = self.project
        for key in ("power_off_all", "power_off_order"):
            listed = project.get(key)
            for did in list(listed or []):
                self.add(DEVICE, did, None, tr("the Off button"), None, key,
                         lambda new, listed=listed, did=did:
                             listed.__setitem__(listed.index(did), new),
                         lambda listed=listed, did=did: _remove(listed, did))
        rf = (project.get("settings") or {}).get("rf")
        assign = rf.get("assign") if isinstance(rf, dict) else None
        if isinstance(assign, dict):
            for did in list(assign):
                self.add(DEVICE, did, None, tr("the RF blasters"), None, "rf",
                         lambda new, did=did: assign.__setitem__(str(new), assign.pop(did)),
                         lambda did=did: assign.pop(did, None))


def _with(entry, at: int, value):
    """``entry`` with ``value`` at ``at``, a list or a tuple as it was: the editors hand
    steps over as tuples, a file gives lists, and either is what the caller expects
    back."""
    current = list(entry)
    current[at] = value
    return tuple(current) if isinstance(entry, tuple) else current


def _remove(items: list, entry) -> None:
    """Take one entry out of a list by identity, so two equal steps stay two and taking
    out what is already gone does nothing. A name in a list of names is its own
    identity."""
    for i, item in enumerate(items):
        if item is entry or (isinstance(entry, str) and item == entry):
            del items[i]
            return


def walk(project: dict) -> list[Reference]:
    """Every reference in the project, devices first, then activities, then the
    project's own lists."""
    found = _Walk(project)
    for device in project.get("devices") or []:
        if isinstance(device, dict):
            found.device(device)
    for activity in project.get("activities") or []:
        if isinstance(activity, dict):
            found.activity(activity)
    found.project_level()
    return found.out


# -- what the operations ask of it -------------------------------------------------------

def commands_of(device: dict) -> set[str]:
    return {canonical(row[0]) for row in device.get("commands") or [] if row}


def inputs_of(device: dict) -> set[str]:
    return {canonical(entry[0]) for entry in device.get("inputs") or []
            if isinstance(entry, (list, tuple)) and entry}


def dangling(project: dict) -> list[Reference]:
    """References to a device, command or input the project does not have. A device's
    own lists of inputs (its cycle, its online inputs) may name inputs it has no entry
    for; those are not counted."""
    devices = {canonical(d.get("id")): d for d in project.get("devices") or []
               if isinstance(d, dict)}
    out = []
    for ref in walk(project):
        device = devices.get(ref.device)
        if device is None:
            out.append(ref)
        elif ref.kind == COMMAND and canonical(ref.name) not in commands_of(device):
            out.append(ref)
        elif ref.kind == INPUT and ref.container != "inputs" \
                and canonical(ref.name) not in inputs_of(device):
            out.append(ref)
    return out


def dangling_said(project: dict, limit: int = 12) -> str | None:
    """What ``dangling`` finds, in words for the person who opened the project: how many
    places, then one line each - whose command or input, and where it is used. None when
    every reference is to something the project has."""
    found = dangling(project)
    if not found:
        return None
    labels = {canonical(d.get("id")): d.get("label") or d.get("id")
              for d in project.get("devices") or [] if isinstance(d, dict)}
    gone = sum(ref.device not in labels for ref in found)
    commands = sum(ref.kind == COMMAND and ref.device in labels for ref in found)
    inputs = sum(ref.kind == INPUT and ref.device in labels for ref in found)
    parts = []
    if commands:
        parts.append(trn("{n} place uses a command its device no longer has",
                         "{n} places use a command its device no longer has",
                         commands))
    if inputs:
        parts.append(trn("{n} place uses an input its device no longer has",
                         "{n} places use an input its device no longer has",
                         inputs))
    if gone:
        parts.append(trn("{n} place uses a device the project no longer has",
                         "{n} places use a device the project no longer has",
                         gone))
    lines = []
    for ref in found:
        if ref.device not in labels:
            what = tr("a device that is gone (id {id})", id=ref.device)
            if ref.name:
                what += ", " + (tr("its input {name}", name=repr(ref.name))
                                if ref.kind == INPUT else
                                tr("its command {name}", name=repr(ref.name)))
        else:
            what = f"{labels[ref.device]}: " + (
                tr("input {name}", name=repr(ref.name)) if ref.kind == INPUT else
                tr("command {name}", name=repr(ref.name)))
        line = f"{what} - {ref.where}"
        if line not in lines:
            lines.append(line)
    shown = lines[:limit]
    if len(lines) > limit:
        shown.append(trn("and {n} more", len(lines) - limit))
    return "\n\n".join((
        tr("This project names things it does not have: {things}.", things=", ".join(parts)),
        "\n".join(shown),
        tr("Nothing was changed. Edit or remove these, or "
           "give the device the command or input again; a build leaves out what is "
           "still missing, or stops and says so where a device cannot do without it.")))


def users(project: dict, kind: str, device, names=None) -> dict[str, list[str]]:
    """{name: [where it is used]} for the commands or inputs of ``device`` (``names``, or
    all), or {device id: [...]} for references to the device itself."""
    wanted = None if names is None else {canonical(name) for name in names}
    out: dict[str, list[str]] = {}
    for ref in walk(project):
        if ref.kind != kind or ref.device != canonical(device):
            continue
        key = ref.device if kind == DEVICE else ref.name
        if wanted is None or canonical(key) in wanted:
            out.setdefault(key, [])
            if ref.where not in out[key]:
                out[key].append(ref.where)
    return out


def rename(project: dict, kind: str, device, renames: dict) -> int:
    """Rename commands or inputs of ``device`` - {old: new} - everywhere they are used;
    for ``kind`` DEVICE, ``renames`` is {old id: new id}. How many references moved.
    Every reference is found before any moves, so a chain (A to B, B to C) moves each
    once."""
    renames = {canonical(old): new for old, new in (renames or {}).items()
               if old not in (None, "") and new not in (None, "") and old != new}
    if not renames:
        return 0
    moving = []
    for ref in walk(project):
        if ref.kind != kind:
            continue
        key = ref.device if kind == DEVICE else ref.name
        if kind != DEVICE and ref.device != canonical(device):
            continue
        if canonical(key) in renames:
            moving.append((ref, renames[canonical(key)]))
    for ref, new in moving:
        ref.set(new)
    return len(moving)


class Removed(list):
    """The references a removal took out, and ``defaulted``: how many keys it left with
    no steps, which went back to their defaults."""
    defaulted = 0


def remove(project: dict, kind: str, device, names=None) -> list[Reference]:
    """Take out every use of the commands or inputs ``names`` of ``device`` (or, for
    ``kind`` DEVICE, of the device), each by the rule of its place. The references
    taken out, for saying so."""
    wanted = None if names is None else {canonical(name) for name in names}
    gone = []
    for ref in walk(project):
        if ref.kind != kind or ref.device != canonical(device):
            continue
        if kind != DEVICE and canonical(ref.name) not in wanted:
            continue
        gone.append(ref)
    # Last first: a list entry taken out does not move one still to be taken.
    before = empties(project)
    for ref in reversed(gone):
        ref.drop()
    gone = Removed(gone)
    gone.defaulted = tidy(project, before)
    return gone


class Empty:
    """What was already empty before a removal - a key set to do nothing, a macro with
    no steps, empty places after the last button, a layout with nothing in it: someone's
    choice, which `tidy` leaves as it is. Taken with `empties` before anything goes."""

    def __init__(self, empty=(), lists=(), trailing=None):
        # the objects themselves, not only their ids: one freed could hand its id on
        self.held = [*empty, *lists]
        self.ids = {id(thing) for thing in empty}
        self.trailing = dict(trailing or {})


def _trailing(listed) -> int:
    count = 0
    for entry in reversed(listed):
        if entry is not None:
            break
        count += 1
    return count


def empties(project: dict) -> Empty:
    """Everything in ``project`` that is empty now, for `tidy` to leave alone."""
    held, lists, trailing = [], [], {}

    def macros(keys):
        for steps in (keys or {}).values():
            if isinstance(steps, list) and not steps:
                held.append(steps)

    def buttons(listed):
        if not isinstance(listed, list):
            return
        lists.append(listed)
        trailing[id(listed)] = _trailing(listed)
        for b in listed:
            if isinstance(b, dict) and isinstance(b.get("macro"), list) and not b["macro"]:
                held.append(b["macro"])

    for activity in project.get("activities") or []:
        buttons(activity.get("soft_buttons"))
        macros(activity.get("hard_macros"))
        for group in activity.get("screen_groups") or []:
            if isinstance(group, list) and len(group) > 1 and isinstance(group[1], list):
                buttons(group[1])
        for f in activity.get("image_buttons") or []:
            if isinstance(f, (list, tuple)) and len(f) > 2 and f[1] == "macro" \
                    and isinstance(f[2], list) and not f[2]:
                held.append(f[2])
        layouts = activity.get("layouts")
        if isinstance(layouts, dict):
            if not layouts:
                held.append(layouts)
            for layout in layouts.values():
                if isinstance(layout, dict):
                    macros(layout.get("hard_macros"))
                    buttons(layout.get("soft_buttons"))
    return Empty(held, lists, trailing)


def tidy(project: dict, before: Empty | None = None) -> int:
    """What a removal left empty goes: a macro button with no steps leaves its place
    empty, a key with no steps keeps the activity's own (or a layout's, its default), a
    favourite or a screen-page button with no steps goes, and so do the empty places
    after the last button it leaves. What was empty before the removal (``before``,
    from `empties`) is someone's choice and stays: a layout key set to do nothing was
    given its default back by every removal anywhere in the project. Without ``before``
    everything empty counts as left by the removal. Returns how many keys went back to
    their defaults."""
    kept = before or Empty()
    defaulted = 0

    def emptied(value) -> bool:
        return not value and id(value) not in kept.ids

    def buttons(listed):
        if not isinstance(listed, list):
            return listed
        out = [None if isinstance(b, dict) and b.get("macro") is not None
               and emptied(b["macro"]) else b for b in listed]
        floor = kept.trailing.get(id(listed), 0) if before is not None else 0
        while out and out[-1] is None and _trailing(out) > floor:
            out.pop()
        return out

    def keys(macros):
        nonlocal defaulted
        for slot in [slot for slot, steps in (macros or {}).items() if emptied(steps)]:
            del macros[slot]
            defaulted += 1

    for activity in project.get("activities") or []:
        if "soft_buttons" in activity:
            activity["soft_buttons"] = buttons(activity["soft_buttons"])
        keys(activity.get("hard_macros"))
        for group in activity.get("screen_groups") or []:
            if isinstance(group, list) and len(group) > 1 and isinstance(group[1], list):
                group[1] = [b for b in group[1] if not (
                    isinstance(b, dict) and b.get("macro") is not None
                    and emptied(b["macro"]))]
        if activity.get("image_buttons"):
            activity["image_buttons"] = [
                f for f in activity["image_buttons"]
                if not (isinstance(f, (list, tuple)) and len(f) > 2 and f[1] == "macro"
                        and emptied(f[2]))]
        layouts = activity.get("layouts")
        if isinstance(layouts, dict):
            for layout in layouts.values():
                if isinstance(layout, dict):
                    keys(layout.get("hard_macros"))
                    if "soft_buttons" in layout:
                        layout["soft_buttons"] = buttons(layout["soft_buttons"])
            if emptied(layouts):
                del activity["layouts"]
    return defaulted
