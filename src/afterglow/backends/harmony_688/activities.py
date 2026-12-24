"""What each of a project's activities does on a Harmony 688, before any of it is laid out.

A project describes an activity the way every Harmony remote's software does: the devices
it switches on and the ones it switches off, the input each device is set to, the devices
that play its roles - from which the keys are routed - any key that runs something else,
steps to run as it starts, and the one command it sends as it is left. This turns that into the 688's terms, every device by its
place in the project and every command by name, so generate.py only has to lay it out.

A step this remote cannot carry out is recorded in `skipped` with the reason; a step
naming a device or command the project does not have is refused, since the activity would
start differently from how it was written.

Format reference: docs/harmony_688/platform.md
"""
from __future__ import annotations

from ...i18n import tr, trn
from ... import activity_layouts, backend_notes as notes
from . import keys

VOLUME_KEYS = ("VolumeUp", "VolumeDown", "VolumeMute")


def plan(project: dict, devices: list[dict], keypad: keys.Keypad = keys.H688) -> dict:
    """`{"activities": [...], "skipped": [...]}` for `project`, whose devices were planned
    as `devices` (generate._device_plan), in order."""
    specs = project.get("devices") or []
    index_of = {spec.get("id"): n for n, spec in enumerate(specs)}
    skipped: list[str] = []
    out = [_activity(activity, specs, devices, index_of, skipped, keypad)
           for activity in project.get("activities") or []]
    return {"activities": out, "skipped": skipped}


def _device(index_of: dict, did, where: str) -> int:
    if did not in index_of:
        from ...problems import Problem, say
        raise Problem(say("build.device_gone", where=where),
                      details=f"{where} names device {did!r}")
    return index_of[did]


def _activity(activity: dict, specs, devices, index_of, skipped, keypad: keys.Keypad) -> dict:
    label = activity.get("label") or "Activity"
    where = notes.in_activity(repr(label))
    display, control = activity.get("display"), activity.get("control")
    volume = activity.get("volume", display)

    # every device is switched on or off, as Logitech's configurations partition them,
    # but one with no power commands, which the remote never switches, and one the
    # activity leaves as it is (`power_leave_devices`), which it switches neither way
    if activity.get("power_on_devices") is not None:
        wanted = activity["power_on_devices"]
    else:
        wanted = [did for did in (display, volume, control) if did is not None]
    left = {index_of[did] for did in activity.get("power_leave_devices") or []
            if did in index_of}
    on = [n for n in dict.fromkeys(_device(index_of, did, where) for did in wanted)
          if devices[n]["powered"] and n not in left]
    off = [n for n, device in enumerate(devices)
           if device["powered"] and n not in on and n not in left]
    leave = _leave(activity, specs, devices, index_of, where, skipped)

    inputs, enter = [], []
    for step in activity.get("enter") or []:
        if step and step[0] == "input":
            target = _device(index_of, step[1], where)
            value = _input_value(devices[target], step[2])
            if value is None:
                skipped.append(notes.no_input(where, devices[target]["name"], step[2]))
            else:
                inputs.append((target, value))
        else:
            enter += _steps([step], specs, devices, index_of, where, skipped)

    bound = {name: [("send", target, command)]
             for name, (target, command) in _routed(volume, control, specs, devices,
                                                     index_of).items()}
    if activity.get("bound_keys") is not None:
        bound = {name: steps for name, steps in bound.items()
                 if name in activity["bound_keys"]}
    on_keypad = keypad.key_names
    for name, macro in (activity.get("hard_macros") or {}).items():
        if name not in on_keypad:
            skipped.append(tr("{place}: the {model} has no key {key} to bind", place=where,
                              model=keypad.name, key=repr(name)))
            continue
        bound[name] = _steps(macro, specs, devices, index_of, notes.key_of(where, name), skipped,
                             activity)
    page = _page(activity.get("soft_buttons"), specs, devices, index_of, where, skipped,
                 activity)
    favorites = len(page)                # where they start on it; Media lists them
    listed = _favourites(activity, specs, devices, index_of, where, skipped)
    page += [(label, steps) for label, steps, _number in listed]
    # each favorite's channel number, its digits, or None: Media's list keeps the channel
    # picked and selects a channel typed, as the 659's own did
    channels = [number for _label, _steps, number in listed]
    # its Sound and Picture pages, as the shared layouts give them: the activity's keys,
    # those a layout binds over them, and the layout's own buttons
    layouts = {}
    for kind, layout in activity_layouts.resolve(activity, specs).items():
        there = tr("{place} {kind} layout", place=where, kind=kind)
        layout_keys = dict(bound)
        # a key the stored layout leaves empty does nothing there, though the activity
        # binds it; the resolved layout leaves such keys out
        stored = ((activity.get("layouts") or {}).get(kind) or {}).get("hard_macros") or {}
        for name, macro in stored.items():
            if not macro:
                layout_keys.pop(name, None)
        for name, macro in layout["hard_macros"].items():
            if name not in on_keypad:
                continue
            layout_keys[name] = _steps(macro, specs, devices, index_of, notes.key_of(there, name),
                                       skipped, activity)
        layouts[kind] = {
            "device": _device(index_of, layout["device"], there),
            "keys": {name: steps for name, steps in layout_keys.items() if steps},
            "page": _page(layout["soft_buttons"], specs, devices, index_of, there, skipped,
                          activity),
        }
    return {"name": label, "type": activity.get("type"), "on": on, "off": off, "inputs": inputs, "enter": enter,
            "leave": leave,
            "layouts": layouts,
            "keys": {name: steps for name, steps in bound.items()
                     if name in on_keypad and steps},
            "page": page, "favorites": favorites, "channels": channels}


def _page(buttons, specs, devices, index_of, where, skipped, activity) -> list[tuple]:
    """A page's screen buttons - an activity's own, or its Sound or Picture page's - as
    `(label, steps)`. A button is the editor's dict, sending a command or running a macro
    (as the One's), or the `[label, device, command(, icon)]` an import or a default
    gives; a gap (None) closes up."""
    page = []
    for entry in buttons or []:
        if not entry:
            continue
        if isinstance(entry, dict):
            name = entry.get("label") or ""
            macro = entry["macro"] if "macro" in entry else [["command", entry.get("device"),
                                                              entry.get("command")]]
        else:
            name, macro = entry[0], [["command", entry[1], entry[2]]]
        here = notes.button_of(where, name)
        steps = _steps(macro or [], specs, devices, index_of, here, skipped, activity)
        # a button with nothing left to send does nothing, so it is not on the page: the
        # remote's page runs a button's steps, and there are none
        if not steps:
            skipped.append(tr("{place}: it is left off the screen, as it has nothing a "
                              "Harmony 688 can send", place=here))
            continue
        page.append((name, steps))
    return page


def _leave(activity, specs, devices, index_of, where, skipped) -> tuple | None:
    """The one IR command an activity sends as it is left, `("send", device, command)`,
    or None. It goes on the mode's exit event, which runs however the activity is left:
    another activity's key, Off or the Activities list. That is what Logitech's own 620
    and 659 configurations do there - one command each - and what was tried on a 688
    (2026-12-15). A delay, an input or a second command was never seen there, so those
    are left out with a note rather than written on a guess."""
    steps = _steps(activity.get("leave") or [], specs, devices, index_of,
                   tr("{place} on leaving", place=where), skipped)
    sends = [step for step in steps if step[0] == "send"]
    if not sends:
        if steps:
            skipped.append(tr("{place}: its steps on leaving are left out; a Harmony 688 sends "
                              "one IR command as an activity is left, and these have none",
                              place=where))
        return None
    rest = len(steps) - 1
    if rest:
        said = {"place": where, "device": repr(devices[sends[0][1]]["name"]),
                "command": repr(sends[0][2])}
        skipped.append(trn(
            "{place}: a Harmony 688 sends one IR command as an activity is left, so on "
            "leaving it sends only {device} {command}; the other step is left out",
            "{place}: a Harmony 688 sends one IR command as an activity is left, so on "
            "leaving it sends only {device} {command}; the other {n} steps are left out",
            rest, **said))
    return sends[0]


def _cannot_dial(place: str, device: dict, command, number) -> str:
    return tr("{place}: {device} has no {command} command to dial {number}", place=place,
              device=repr(device["name"]), command=repr(command), number=number)


def _favourites(activity, specs, devices, index_of, where, skipped) -> list[tuple]:
    """An activity's favourites on a model without Media (the 670, the 620), as more of
    its page's items after its screen buttons, each by its name; a logo is left out. A channel is
    dialled on the control device as the 900's software dials it (_dial)."""
    entries = list(activity.get("image_buttons") or [])
    entries += [[station, "channel", number, image]
                for station, number, image in activity.get("channels") or []]
    out = []
    for label, kind, payload, *_image in entries:
        here = notes.favourite_of(where, label)
        number = None
        if kind == "channel":
            target = _device(index_of, activity.get("control"), here)
            missing = [c for c in dict.fromkeys(str(payload)) if c in SEPARATORS
                       and c not in devices[target]["commands"]]
            if missing:
                skipped.append(_cannot_dial(here, devices[target], missing[0], payload))
                continue
            steps = _dial(activity, specs, devices, index_of, target, str(payload), here,
                          skipped)
            # typed on the keypad to pick it from Media's list: a sub-channel's "9.1"
            # cannot be, as 91 is another channel
            digits = str(payload) if str(payload).isdigit() else ""
            number = digits.lstrip("0") or digits or None
            if number and len(number) > 6:   # a number entry holds three bytes of BCD
                skipped.append(tr("{place}: its channel {number} has more than the 6 digits the "
                                  "remote can take typed; it stays on the list, but typing it "
                                  "does not pick it", place=here, number=number))
                number = None
        elif kind == "command":
            steps = _steps([["command", *payload]], specs, devices, index_of, here, skipped)
        elif kind == "macro":
            steps = _steps(payload, specs, devices, index_of, here, skipped, activity)
        else:
            skipped.append(tr("{place}: a {kind} favourite is not one the 688 can send",
                              place=here, kind=repr(kind)))
            continue
        if steps:
            out.append((label, steps, number))
    return out


# what a channel number holds besides digits: an ATSC sub-channel's "9.1", or "9-1"; each
# is the device's command of that name, as the Harmony 900 dials it
SEPARATORS = (".", "-")


def _dial(activity, specs, devices, index_of, target, number, where, skipped) -> list[tuple]:
    """What dialling `number` on device `target` sends. The device's numeric block - from
    Logitech's database, as the 900's Numeric.lua reads it - says how: steps first, the
    number zero-padded to its fixed length, a prefix for a two-digit number or a longer
    one, each digit's own command, then the key that finishes it (a set-top box's OK).
    A sub-channel's "." or "-" is sent in its place, and its number is not padded.
    An activity's `channel_confirm` names that last key itself, the way the One's and the
    800's software asks for it."""
    numeric = specs[target].get("numeric") or {}
    confirm = activity.get("channel_confirm")

    def sends(selection) -> list[tuple]:
        out = []
        for step in [selection] if isinstance(selection, (str, dict)) else selection or []:
            if isinstance(step, str):
                out.append(("send", target, _command(specs, devices, target, step, where)))
            elif step.get("delay_ms") is not None:
                out.append(("wait", target, int(step["delay_ms"])))
            elif step.get("command"):
                out.append(("send", target,
                            _command(specs, devices, target, step["command"], where)))
            elif step.get("operation") in ("SendCommand", "SendDelay"):
                params = dict(step.get("params") or [])
                if step["operation"] == "SendDelay":
                    out.append(("wait", target, int(params.get("Delay", 0))))
                else:
                    device = index_of.get(params.get("DeviceId"), target)
                    out.append(("send", device,
                                _command(specs, devices, device, params["Command"], where)))
        return out

    table = {}
    for entry in (numeric.get("digits") or {}).get("FirstDigit") or []:
        table[str(entry.get("value"))] = entry.get("action")
    dialled = [c for c in number if c.isdigit() or c in SEPARATORS]
    digits = [c for c in dialled if c.isdigit()]
    if len(digits) == len(dialled):
        dialled = ["0"] * max(0, int(numeric.get("fixed") or 0) - len(digits)) + digits
        digits = dialled
    steps = sends(numeric.get("start"))
    if len(digits) == 2:
        steps += sends(numeric.get("greater_ten"))
    elif 3 <= len(digits) <= 6:
        steps += sends(numeric.get("greater_hundred"))
    for c in dialled:
        if c in SEPARATORS:
            steps += sends(c)
        else:
            steps += sends(table[c]) if table.get(c) else sends(f"Number{c}")
    if isinstance(confirm, (list, tuple)):
        steps += _steps([["command", *confirm[:2]]], specs, devices, index_of, where, skipped)
    elif confirm:
        steps += sends(confirm)
    else:
        steps += sends(numeric.get("finish"))
    return steps


def _input_value(device: dict, name) -> int | None:
    names = [input_name for input_name, _command in device["inputs"]]
    folded = [str(value).casefold() for value in names]
    return folded.index(str(name).casefold()) if str(name).casefold() in folded else None


def _found(specs, devices, target: int, name: str) -> str | None:
    """A command by its name, or by the key it is bound to, or None."""
    if name in devices[target]["commands"]:
        return name
    for entry in specs[target].get("commands") or []:
        slots = entry[4] if len(entry) > 4 else None
        if name in ([slots] if isinstance(slots, str) else slots or []) \
                and entry[0] in devices[target]["commands"]:
            return entry[0]
    return None


def _command(specs, devices, target: int, name: str, where: str) -> str:
    """A command by its name, or by the key it is bound to, as a macro may name it."""
    found = _found(specs, devices, target, name)
    if found is not None:
        return found
    from ...problems import Problem, say
    raise Problem(say("build.command_gone", where=where, device=devices[target]["name"],
                      command=name))


def _steps(steps, specs, devices, index_of, where, skipped, activity=None) -> list[tuple]:
    """A macro's steps as `("send", device, command)`, `("wait", device, ms)` and
    `("input", device, value)`. A channel step is dialled as a channel favourite is, with
    the activity's own key to finish it."""
    out = []
    for step in steps:
        kind = step[0] if step else None
        if kind == "number" and len(step) > 2:
            target = _device(index_of, step[1], where)
            number = str(step[2])
            needed = [c for c in dict.fromkeys(number) if c in SEPARATORS
                      or (c.isdigit() and not (specs[target].get("numeric") or {}).get("digits"))]
            missing = [c for c in needed if _found(specs, devices, target,
                                                   c if c in SEPARATORS else f"Number{c}") is None]
            if missing:
                name = missing[0] if missing[0] in SEPARATORS else f"Number{missing[0]}"
                skipped.append(_cannot_dial(where, devices[target], name, number))
                continue
            out += _dial(activity or {}, specs, devices, index_of, target, number, where,
                         skipped)
        elif kind == "command":
            target = _device(index_of, step[1], where)
            out.append(("send", target, _command(specs, devices, target, step[2], where)))
        elif kind == "delay":
            target = index_of.get(step[1], out[-1][1] if out else None)
            if target is None:
                skipped.append(notes.delay_of_nothing(where, step[2]))
                continue
            out.append(("wait", target, int(step[2])))
        elif kind == "input":
            target = _device(index_of, step[1], where)
            value = _input_value(devices[target], step[2])
            if value is None:
                skipped.append(notes.no_input(where, devices[target]["name"], step[2]))
            else:
                out.append(("input", target, value))
        else:
            skipped.append(tr("{place}: a {kind} step is not something the 688 can do",
                              place=where, kind=repr(kind)))
    return out


def _routed(volume, control, specs, devices, index_of) -> dict:
    """Volume and mute to the volume device, every other key the control device has a
    command for to that device."""
    def bound(did) -> dict:
        if did not in index_of:
            return {}
        target = index_of[did]
        out = {}
        for entry in specs[target].get("commands") or []:
            name, slots = entry[0], entry[4] if len(entry) > 4 else None
            if name not in devices[target]["commands"]:
                continue
            for key in [slots] if isinstance(slots, str) else slots or []:
                out.setdefault(key, (target, name))
        return out

    routed = {name: value for name, value in bound(volume).items() if name in VOLUME_KEYS}
    for name, value in bound(control).items():
        routed.setdefault(name, value)
    return routed
