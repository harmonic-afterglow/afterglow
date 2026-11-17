"""What each of a project's activities does on a Harmony 688, before any of it is laid out.

A project describes an activity the way every Harmony remote's software does: the devices
it switches on and the ones it switches off, the input each device is set to, the devices
that play its roles - from which the keys are routed - any key that runs something else,
and steps to run as it starts. This turns that into the 688's terms, every device by its
place in the project and every command by name, so generate.py only has to lay it out.

A step this remote cannot carry out is recorded in `skipped` with the reason; a step
naming a device or command the project does not have is refused, since the activity would
start differently from how it was written.

Format reference: docs/harmony_688/platform.md
"""
from __future__ import annotations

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
        raise ValueError(f"{where} names device {did!r}, which the project does not have")
    return index_of[did]


def _activity(activity: dict, specs, devices, index_of, skipped, keypad: keys.Keypad) -> dict:
    label = activity.get("label") or "Activity"
    where = f"activity {label!r}"
    display, control = activity.get("display"), activity.get("control")
    volume = activity.get("volume", display)

    # every device is switched on or off, as Logitech's configurations partition them,
    # but one with no power commands, which the remote never switches
    if activity.get("power_on_devices") is not None:
        wanted = activity["power_on_devices"]
    else:
        wanted = [did for did in (display, volume, control) if did is not None]
    on = [n for n in dict.fromkeys(_device(index_of, did, where) for did in wanted)
          if devices[n]["powered"]]
    off = [n for n, device in enumerate(devices) if device["powered"] and n not in on]

    inputs, enter = [], []
    for step in activity.get("enter") or []:
        if step and step[0] == "input":
            target = _device(index_of, step[1], where)
            value = _input_value(devices[target], step[2])
            if value is None:
                skipped.append(f"{where}: {devices[target]['name']!r} has no input {step[2]!r}")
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
            skipped.append(f"{where}: the {keypad.name} has no key {name!r} to bind")
            continue
        bound[name] = _steps(macro, specs, devices, index_of, f"{where} key {name}", skipped)
    page = []
    for entry in activity.get("soft_buttons") or []:
        if not entry:
            continue
        name, macro = entry[0], [["command", entry[1], entry[2]]]
        page.append((name, _steps(macro, specs, devices, index_of,
                                  f"{where} button {name!r}", skipped)))
    page += _favourites(activity, specs, devices, index_of, where, skipped)
    return {"name": label, "type": activity.get("type"), "on": on, "off": off, "inputs": inputs, "enter": enter,
            "keys": {name: steps for name, steps in bound.items()
                     if name in on_keypad and steps},
            "page": page}


def _favourites(activity, specs, devices, index_of, where, skipped) -> list[tuple]:
    """An activity's favourites, which the 688 has no screen of, as more of its page's
    items after its screen buttons, each by its name: a channel dials the control
    device's digits, then the key that confirms them, as Logitech's software dials them
    on the remotes with favourites; its logo is left out."""
    entries = list(activity.get("image_buttons") or [])
    entries += [[station, "channel", number, image]
                for station, number, image in activity.get("channels") or []]
    out = []
    for label, kind, payload, *_image in entries:
        here = f"{where} favourite {label!r}"
        if kind == "channel":
            target = _device(index_of, activity.get("control"), here)
            steps = [("send", target, _command(specs, devices, target, f"Number{digit}", here))
                     for digit in str(payload) if digit.isdigit()]
            confirm = activity.get("channel_confirm")
            if isinstance(confirm, (list, tuple)):
                steps += _steps([["command", *confirm[:2]]], specs, devices, index_of, here,
                                skipped)
            elif confirm:
                steps.append(("send", target, _command(specs, devices, target, confirm, here)))
        elif kind == "command":
            steps = _steps([["command", *payload]], specs, devices, index_of, here, skipped)
        elif kind == "macro":
            steps = _steps(payload, specs, devices, index_of, here, skipped)
        else:
            skipped.append(f"{here}: a {kind!r} favourite is not one the 688 can send")
            continue
        if steps:
            out.append((label, steps))
    return out


def _input_value(device: dict, name) -> int | None:
    names = [input_name for input_name, _command in device["inputs"]]
    folded = [str(value).casefold() for value in names]
    return folded.index(str(name).casefold()) if str(name).casefold() in folded else None


def _command(specs, devices, target: int, name: str, where: str) -> str:
    """A command by its name, or by the key it is bound to, as a macro may name it."""
    if name in devices[target]["commands"]:
        return name
    for entry in specs[target].get("commands") or []:
        slots = entry[4] if len(entry) > 4 else None
        if name in ([slots] if isinstance(slots, str) else slots or []) \
                and entry[0] in devices[target]["commands"]:
            return entry[0]
    raise ValueError(f"{where} sends {name!r} to {devices[target]['name']!r}, "
                     "which has no such command")
    return name


def _steps(steps, specs, devices, index_of, where, skipped) -> list[tuple]:
    """A macro's steps as `("send", device, command)`, `("wait", device, ms)` and
    `("input", device, value)`."""
    out = []
    for step in steps:
        kind = step[0] if step else None
        if kind == "command":
            target = _device(index_of, step[1], where)
            out.append(("send", target, _command(specs, devices, target, step[2], where)))
        elif kind == "delay":
            target = index_of.get(step[1], out[-1][1] if out else None)
            if target is None:
                skipped.append(f"{where}: a delay of {step[2]} ms names no device")
                continue
            out.append(("wait", target, int(step[2])))
        elif kind == "input":
            target = _device(index_of, step[1], where)
            value = _input_value(devices[target], step[2])
            if value is None:
                skipped.append(f"{where}: {devices[target]['name']!r} has no input {step[2]!r}")
            else:
                out.append(("input", target, value))
        else:
            skipped.append(f"{where}: a {kind!r} step is not something the 688 can do")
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
