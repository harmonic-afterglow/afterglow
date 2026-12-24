"""What each of a project's activities does on a Harmony One, before any of it is laid out.

A project describes an activity the way every Harmony remote's software does: the devices
it switches on, in order, and the ones it switches off; the input each device is set to;
the devices that play its roles, from which the keypad is routed; any key or on-screen
button that runs something else; and steps to run as it starts and stops. This turns that
into the One's terms - which power and input variables to write, which command each key
and button sends - with every device and command named by the lowered devices' indices,
so the layout (activity_screens.py) only has to place it.

Nothing is dropped quietly: a step this remote cannot carry out is recorded in the plan's
``skipped`` list with the reason, and a step naming a device or command the project does
not have is refused, since the activity would start differently from how it was written.

Format reference: docs/harmony_one/activities.md
"""
from __future__ import annotations

from ...i18n import tr
from ... import backend_notes as notes, project_devices
from . import keys, pictures
from .devices import PRESS_INTERKEY_DEFAULT

VOLUME_KEYS = ("VolumeUp", "VolumeDown", "VolumeMute")
DIGITS = {str(n): f"Number{n}" for n in range(10)}


def plan(project: dict, devices: list[dict]) -> dict:
    """``{"activities": [...], "all_off": {...}, "skipped": [...]}`` for ``project``,
    whose devices were lowered as ``devices`` (generate.lowered_devices), in order."""
    specs = project.get("devices") or []
    index_of = {spec.get("id"): position for position, spec in enumerate(specs)
                if spec.get("id") is not None}
    skipped = []
    out = []
    for activity in project.get("activities") or []:
        out.append(_activity(activity, specs, devices, index_of, skipped))
    # Off turns off every device that has a power command, or the project's own list.
    chosen = project.get("power_off_all")
    if chosen is not None:
        # A device the project no longer has is passed over, as the 900 does: a project
        # whose Off list kept one a device delete left behind could not be built.
        off = [index_of[did] for did in chosen if did in index_of]
    else:
        off = list(range(len(devices)))
    ids = {position: did for did, position in index_of.items()}
    off = project_devices.in_off_order(project, off, key=lambda index: ids.get(index))
    return {"activities": out,
            "all_off": {"off": [index for index in dict.fromkeys(off)
                                if devices[index].get("power")
                                and not specs[index].get("always_on")],
                        "label": project.get("power_off_label")},
            "skipped": skipped}


def _device(index_of: dict, did, where: str) -> int:
    if did not in index_of:
        from ...problems import Problem, say
        raise Problem(say("build.device_gone", where=where),
                      details=f"{where} names device {did!r}")
    return index_of[did]


def _activity(activity: dict, specs, devices, index_of, skipped) -> dict:
    label = activity.get("label") or "Activity"
    where = notes.in_activity(f"'{label}'")

    def device(did):
        return _device(index_of, did, where)

    display, control = activity.get("display"), activity.get("control")
    volume = activity.get("volume", display)
    roles = [display, volume, control] + list((activity.get("roles") or {}).values())
    # An explicit plan wins even when it switches nothing on; only an activity without
    # one follows its roles. Every other device is switched off, as every Logitech
    # configuration partitions them.
    if activity.get("power_on_devices") is not None:
        on = [device(did) for did in activity["power_on_devices"]]
    else:
        on = [device(did) for did in roles if did is not None]
    # a device marked Always on is never switched by the remote, either way
    steady = {index for index, spec in enumerate(specs) if spec.get("always_on")}
    on = [index for index in dict.fromkeys(on) if index not in steady]
    # and one the activity leaves as it is (`power_leave_devices`) neither way
    left = {device(did) for did in activity.get("power_leave_devices") or []
            if did in index_of}
    on = [index for index in on if index not in left]
    off = [index for index in range(len(devices))
           if index not in on and index not in steady and index not in left]

    inputs, enter = [], []
    steps = list(activity.get("enter") or [])
    if activity.get("input"):
        steps.append(["input", *activity["input"]])
    last = None              # the device the last start step named
    for step in steps:
        if step and len(step) > 1 and step[1] in index_of:
            last_before, last = last, index_of[step[1]]
        else:
            last_before = last
        if step and step[0] == "input":
            target = device(step[1])
            value = _input_value(devices[target], step[2], where, skipped)
            if value is not None:
                inputs.append((target, value))
        else:
            enter += _steps([step], specs, devices, index_of, where, skipped,
                            hold_later=False, previous=last_before)
    leave = _steps(activity.get("leave") or [], specs, devices, index_of, where, skipped,
                   hold_later=False)

    bound = {}
    for name, (target, command) in _routed_keys(activity, devices, index_of).items():
        bound[name] = [("send", target, command)]
    if activity.get("bound_keys") is not None:
        bound = {name: value for name, value in bound.items()
                 if name in activity["bound_keys"]}
    for name, macro in (activity.get("hard_macros") or {}).items():
        bound[name] = _steps(macro, specs, devices, index_of, notes.key_of(where, name),
                             skipped)
    hard = {}
    for name, value in bound.items():
        code = keys.by_name(name)
        if code is None or keys.SCANS[name] in (keys.ACTIVITIES, keys.OFF, keys.HELP):
            # a key routed from a device's own slots simply is not on this remote; one
            # the project bound on purpose is worth saying so about
            if name in (activity.get("hard_macros") or {}):
                skipped.append(tr("{place}: the One has no key {key} to bind",
                                  place=where, key=repr(name)))
            continue
        hard[code] = value

    buttons, icons = [], []
    for button in screen_buttons(activity, specs):
        if button is None:
            buttons.append(None)
            icons.append(None)
            continue
        label_, macro, icon = button
        buttons.append((label_, _steps(macro, specs, devices, index_of,
                                       notes.button_of(where, label_), skipped)))
        icons.append(icon)
    favourites = _favourites(activity, specs, devices, index_of, where, skipped)
    return {"label": label, "type": activity.get("type"), "on": on, "off": off,
            "inputs": inputs, "enter": enter, "leave": leave, "keys": hard,
            "buttons": buttons, "button_icons": icons, "favourites": favourites}


def _favourites(activity, specs, devices, index_of, where, skipped) -> list[dict]:
    """An activity's favourite channels: each a logo (or its name) and what tuning to it
    sends - the control device's digits, each held off by its key delay, then the key
    that confirms them, as Logitech's software dials them."""
    entries = list(activity.get("image_buttons") or [])
    entries += [[station, "channel", number, image]
                for station, number, image in activity.get("channels") or []]
    control = activity.get("control")
    confirm = activity.get("channel_confirm")
    out = []
    for label, kind, payload, image in entries:
        here = notes.favourite_of(where, label)
        if kind == "channel":
            target = _device(index_of, control, here)
            interkey = int(PRESS_INTERKEY_DEFAULT if specs[target].get("press_interkey") is None
                           else specs[target]["press_interkey"])
            steps = []
            for digit in str(payload):
                name = _digit_command(specs[target], digit)
                if name is None:
                    raise ValueError(notes.no_digit(here, payload, devices[target]["label"], digit))
                steps.append(("send", target, _command(devices, target, name, here)))
                if interkey:
                    steps.append(("wait", target, interkey))
            if confirm:
                steps.append(("send", target, _command(devices, target, confirm, here)))
        elif kind == "command":
            steps = _steps([["command", *payload]], specs, devices, index_of, here, skipped)
        elif kind == "macro":
            steps = _steps(payload, specs, devices, index_of, here, skipped)
        else:
            skipped.append(tr("{place}: a {kind} favourite is not one the One can send",
                              place=here, kind=repr(kind)))
            continue
        out.append({"label": label, "image": image, "steps": steps})
    return out


def _input_value(device: dict, name, where, skipped) -> int | None:
    values = (device.get("inputs") or {}).get("values") or []
    if name in values:
        return values.index(name)
    folded = [str(value).casefold() for value in values]
    if str(name).casefold() in folded:
        return folded.index(str(name).casefold())
    skipped.append(notes.no_input(where, device["label"], name))
    return None


def _command(devices, target: int, name: str, where: str) -> int:
    for command in devices[target]["commands"]:
        if command["name"] == name:
            return command["command_id"]
    from ...problems import Problem, say
    raise Problem(say("build.command_gone", where=where, device=devices[target]["label"],
                      command=name))


def _steps(steps, specs, devices, index_of, where, skipped, *, hold_later=True,
           previous=None) -> list[tuple]:
    """A macro's steps as `("send", device, command id)` - with a fourth item, the
    milliseconds it is held for - `("wait", device, ms)` and `("input", device, value)`.

    A pause holds back only the sends of the devices it names: the firmware counts a wait
    down against its own device's queue, and another device's code goes out at once
    (Danny Bloe's reading of the firmware, harmony-explorations actions.md; measured on
    the 555's own firmware). So with ``hold_later`` a pause waits for its device and for
    every other device a later step sends to. An activity's start and end write the one
    wait, as Logitech's do (``hold_later`` False). A pause that names no device of the
    project waits for the last one named before it - ``previous``, from the steps before
    these."""
    out = []
    last = previous
    for position, step in enumerate(steps):
        kind = step[0] if step else None
        if kind == "command":
            target = _device(index_of, step[1], where)
            command = _command(devices, target, step[2], where)
            if len(step) > 4 and step[4]:
                # held: a record of its own, the code repeated for that long
                out.append(("send", target, command, int(step[4])))
            else:
                out.append(("send", target, command))
        elif kind == "delay":
            target = _device(index_of, step[1], where) if step[1] in index_of else last
            if target is None:
                skipped.append(notes.delay_of_nothing(where, step[2]))
                continue
            held = [target]
            if hold_later:
                held += [index_of[later[1]] for later in steps[position + 1:]
                         if later and later[0] in ("command", "number", "input")
                         and len(later) > 1 and later[1] in index_of]
            out += [("wait", device, int(step[2])) for device in dict.fromkeys(held)]
            last = target
            continue
        elif kind == "input":
            target = _device(index_of, step[1], where)
            value = _input_value(devices[target], step[2], where, skipped)
            if value is not None:
                out.append(("input", target, value))
        elif kind == "number":
            target = _device(index_of, step[1], where)
            for digit in str(step[2]):
                name = _digit_command(specs[target], digit)
                if name is None:
                    raise ValueError(notes.no_digit(where, step[2], devices[target]["label"], digit))
                out.append(("send", target, _command(devices, target, name, where)))
        else:
            skipped.append(tr("{place}: a {kind} step is not something the One can do",
                              place=where, kind=repr(kind)))
        if kind in ("command", "number", "input") and step[1] in index_of:
            last = index_of[step[1]]
    return out


def _digit_command(spec: dict, digit: str) -> str | None:
    """The command a device calls a digit, by its key or by its name. A channel's
    "." (an ATSC sub-channel, "9.1") or "-" has no key of its own: it is the
    command named after it, as the Harmony 900 dials it."""
    key = DIGITS.get(digit)
    for entry in spec.get("commands") or []:
        slots = entry[4] if len(entry) > 4 else None
        slots = slots if isinstance(slots, list) else [slots]
        if key is not None and key in slots:
            return entry[0]
    names = {entry[0] for entry in spec.get("commands") or []}
    for name in (key, digit):
        if name in names:
            return name
    return None


def _routed_keys(activity: dict, devices, index_of) -> dict:
    """The keys an activity's roles route: volume and mute to the volume device, every
    other key the control device has a command for to that device, and the page arrows
    its direction pad where it has nothing there - every activity of Logitech's One
    compiles binds UpArrow as DirectionUp and DownArrow as DirectionDown (Danny Bloe's
    harmony-explorations, remotes/harmony-one/keys.md), the fill-in his 600-family
    compiler page measures (`activityKeysFromRoles`)."""
    display, control = activity.get("display"), activity.get("control")
    volume = activity.get("volume", display)

    def slots(did):
        if did not in index_of:
            return {}
        target = index_of[did]
        out = {}
        for command in devices[target]["commands"]:
            for name in command.get("keys") or ():
                out.setdefault(name, (target, command["command_id"]))
        return out
    routed = {name: value for name, value in slots(volume).items() if name in VOLUME_KEYS}
    own = slots(control)
    for name, value in own.items():
        routed.setdefault(name, value)
    for key, pad in (("UpArrow", "DirectionUp"), ("DownArrow", "DirectionDown")):
        if key not in own and pad in own:
            routed.setdefault(key, own[pad])
    return routed


def screen_buttons(activity: dict, specs: list[dict]) -> list[tuple[str, list, str | None] | None]:
    """An activity's on-screen buttons, in order, each with the steps it runs and its
    icon - None for a gap, a place on its page left empty."""
    out = []
    groups = activity.get("screen_groups")
    entries = ([button for _name, buttons in groups for button in buttons] if groups
               else activity.get("soft_buttons") or [])
    for entry in entries:
        if entry is None:            # a gap: that place on the page stays empty
            out.append(None)
            continue
        if isinstance(entry, dict) and entry.get("blank"):   # a place emptied on an 1100
            continue
        if isinstance(entry, dict):
            label = entry.get("label") or ""
            macro = entry.get("macro") or [["command", entry.get("device"),
                                            entry.get("command")]]
            icon = entry.get("icon")
        else:
            label, macro = entry[0], [["command", entry[1], entry[2]]]
            icon = entry[3] if len(entry) > 3 else None
        # A 900 may show only an icon that the One lacks. Use the command's
        # display name in its place, without naming a sequence after its first step.
        if icon and not label and pictures.button_icon(icon) is None:
            match macro:
                case [["command", device_id, name, *_]]:
                    label = next((row[1] for spec in specs if spec.get("id") == device_id
                                  for row in spec.get("commands") or []
                                  if len(row) > 1 and row[0] == name and row[1]), name or "")
        out.append((label, macro, icon or None))
    while out and out[-1] is None:          # nothing after the last button
        out.pop()
    return out
