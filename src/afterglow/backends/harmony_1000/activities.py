"""What each of a project's activities does on a Harmony 1000, before it becomes objects.

A project describes an activity as every Harmony remote's software does: the devices it
switches on, the input each is set to, the devices that play its roles (from which the
keys are routed), keys and on-screen buttons that run something else, and steps to run
as it starts and stops. This turns that into the 1000's terms - which power and input
state each device is set to, what each key, place on its screens and favourite sends -
named by device index and sequence number; generate.py and activity_screens.py build the
objects. Which screens an activity has and what a place left alone sends are the remote
profile's (`RemoteProfile.shown_tabs`, `place_defaults`), as the editor shows them.

A key or a button of one command plays the command as a held key does; everything else -
a start, a leave, a sequence, a favourite - sends each of its codes once, or for as long
as its step says (devices.Device.once, held).

A step this remote cannot take is recorded in ``skipped`` with the reason; one naming a
device or command the project does not have is refused.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ...i18n import tr, trn
from ... import backend_notes as notes, project_devices
from .devices import KEY_EVENTS, VOLUME_KEYS, Device, input_value, steps_of



@dataclass
class Activity:
    label: str
    type: str | None
    on: list = field(default_factory=list)          # device indices switched on
    off: list = field(default_factory=list)         # and off
    steady: list = field(default_factory=list)      # those it uses that are always on
    enter: list = field(default_factory=list)       # its start's steps, inputs among them
    inputs: list = field(default_factory=list)      # the inputs of `enter`: (device, value)
    leave: list = field(default_factory=list)
    keys: dict = field(default_factory=dict)        # event name -> steps
    screens: list = field(default_factory=list)     # its screens, by group, in tab order
    start: str = "Misc"                             # the one it opens on
    places: dict = field(default_factory=dict)      # group -> {place: (label, steps)}
    buttons: list = field(default_factory=list)     # (label, steps) or None for a gap
    favourites: list = field(default_factory=list)  # (label, picture, steps)
    devices: list = field(default_factory=list)     # its device list, in order


@dataclass
class HelpStep:
    """One check of the Help flow: the activity told a device to do something, and this
    asks whether it did, re-sending the code if the owner says no."""
    device: int
    label: str
    kind: str                # "power-on" | "power-off" | "input"
    input_name: str | None   # the input's name, for an input step
    resend: list             # the code to re-send while the step is shown ([] if none)
    sure: bool               # no yes/no, "Make sure ...": an input with no code of its
    #                          own to re-send, or a device that is always on


def _resend(steps: list) -> list:
    """A step's code to re-send: its presses and every pause between them, as Logitech's
    Help re-sends a menu-driven input whole; after the last press only a short gap, not
    the long wait a device is given to come on (which would only stall the Help screen)."""
    last = max((i for i, s in enumerate(steps) if s[0] == "send"), default=-1)
    if last < 0:
        return []
    return [s for i, s in enumerate(steps)
            if s[0] == "send" or (s[0] == "wait" and (i < last or s[2] <= 5))]


def help_plan(activity: Activity, devices: list[Device]) -> list[HelpStep]:
    """An activity's Help steps, in the order it starts its devices: each device it
    switches on, each it uses that is always on, then each input it sets."""
    out = []
    for index in activity.on:
        device = devices[index]
        # a toggle is re-sent like any code, as Logitech's Help does: each No presses it
        # again, so the owner steers it on by answering; one with no codes is asked about
        # all the same, and No repeats the question
        out.append(HelpStep(index, device.label, "power-on", None,
                            _resend(device.power["on"]), False))
    for index in activity.steady:
        # nothing switches it, so there is nothing to answer No to: as Logitech's
        out.append(HelpStep(index, devices[index].label, "power-on", None, [], True))
    for index, value in activity.inputs:
        device = devices[index]
        out.append(_input_step(device, value))
    return out


def help_plan_off(off: list[int], devices: list[Device]) -> list[HelpStep]:
    """Off's Help steps: each device it switches off."""
    out = []
    for index in off:
        device = devices[index]
        out.append(HelpStep(index, device.label, "power-off", None,
                            _resend(device.power["off"]), False))
    return out


def _input_step(device: Device, value: int) -> HelpStep:
    name = device.inputs["values"][value]
    direct = device.inputs.get("direct")
    chosen = direct[value] if direct and value < len(direct) else None
    # an input of several presses is re-sent whole, as Logitech's Help does; only one with
    # no code of its own (reached by stepping) asks the owner to make it so
    sure = not any(s[0] == "send" for s in (chosen or []))
    return HelpStep(device.index, device.label, "input", name,
                    [] if sure else _resend(chosen or []), sure)


def plan(project: dict, devices: list[Device], profile
         ) -> tuple[list[Activity], list[int], list[str]]:
    """(activities, the devices Off switches off, what was skipped)."""
    specs = project.get("devices") or []
    index_of = {spec.get("id"): i for i, spec in enumerate(specs) if spec.get("id") is not None}
    skipped: list[str] = []
    steady = {i for i, spec in enumerate(specs) if spec.get("always_on")}
    out = [_activity(a, devices, index_of, steady, skipped, profile)
           for a in project.get("activities") or []]
    chosen = project.get("power_off_all")
    off = ([_device(index_of, did, "Off") for did in chosen] if chosen is not None
           else list(range(len(devices))))
    # in the order the project's Activities tab chose, as every other remote's Off
    ids = {position: did for did, position in index_of.items()}
    off = project_devices.in_off_order(project, off, key=lambda index: ids.get(index))
    off = [i for i in dict.fromkeys(off) if devices[i].power and i not in steady]
    return out, off, skipped


def _device(index_of: dict, did, where: str) -> int:
    if did not in index_of:
        raise ValueError(tr("{place} names device {device}, which the project does not have",
                            place=where, device=repr(did)))
    return index_of[did]


def _activity(spec: dict, devices, index_of, steady, skipped, profile) -> Activity:
    label = spec.get("label") or "Activity"
    where = notes.in_activity(repr(label))

    def device(did):
        return _device(index_of, did, where)
    display, control = spec.get("display"), spec.get("control")
    volume = spec.get("volume", display)
    roles = [display, volume, control] + list((spec.get("roles") or {}).values())
    if spec.get("power_on_devices") is not None:
        on = [device(did) for did in spec["power_on_devices"]]
    else:
        on = [device(did) for did in roles if did is not None]
    left = {device(did) for did in spec.get("power_leave_devices") or [] if did in index_of}
    used = dict.fromkeys(on + [device(did) for did in roles if did is not None])
    on = [i for i in dict.fromkeys(on) if i not in steady and i not in left]
    off = [i for i in range(len(devices)) if i not in on and i not in steady and i not in left]
    act = Activity(label, spec.get("type"),
                   on=[i for i in on if devices[i].power],
                   off=[i for i in off if devices[i].power],
                   steady=[i for i in used if i in steady])

    entries = list(spec.get("enter") or [])
    if spec.get("input"):
        entries.append(["input", *spec["input"]])
    # in the order the project has them, a pause between two inputs where it was put
    act.enter = steps(entries, devices, index_of, where, skipped, alone_waits=True)
    act.inputs = [(step[1], step[2]) for step in act.enter if step[0] == "input"]
    act.leave = steps(spec.get("leave") or [], devices, index_of, where, skipped,
                      alone_waits=True)

    # keys: volume from the volume device, everything else from the control device
    bound = {}
    for slot, (target, name) in _routed(spec, devices, index_of).items():
        bound[slot] = [devices[target].send(name, where), devices[target].wait(100)]
    if spec.get("bound_keys") is not None:
        bound = {slot: value for slot, value in bound.items() if slot in spec["bound_keys"]}
    for slot, macro in (spec.get("hard_macros") or {}).items():
        if slot not in KEY_EVENTS:
            skipped.append(tr("{place}: the 1000 has no key {key} to bind", place=where,
                              key=repr(slot)))
            continue
        bound[slot] = steps(macro, devices, index_of, notes.key_of(where, slot), skipped,
                            pressed=True)
    act.keys = {KEY_EVENTS[slot]: value for slot, value in bound.items()}

    _screens(act, spec, devices, index_of, skipped, profile)
    # its device list, as Logitech's server ordered it: the device it is run from, its
    # others, then the rest
    main = [index_of[did] for did in (control, display) if did in index_of][:1]
    act.devices = list(dict.fromkeys(main + on + [i for i, _value in act.inputs]
                                     + [i for i in range(len(devices))]))
    return act


def _screens(act: Activity, spec: dict, devices, index_of, skipped, profile) -> None:
    """What is on each of the activity's screens."""
    where = notes.in_activity(repr(act.label))
    act.screens = [tab["group"] for tab in profile.shown_tabs(spec)]
    chosen = (spec.get("properties") or {}).get(
        profile.activity_screens.get("start_property"))
    act.start = (chosen if chosen in act.screens else
                 profile.start_screen(act.screens, spec.get("type"))) or act.screens[-1]
    by_id = {did: devices[index].spec for did, index in index_of.items()}
    # each screen's places: the activity's own, then what its main device fills
    act.places = {group: {} for group in act.screens}
    emptied, unshown = set(), {}
    for group, entries in spec.get("screen_groups") or []:
        for entry in entries:
            place = entry.get("slot") if isinstance(entry, dict) else None
            if not place:
                continue
            if group not in act.places:
                unshown[group] = unshown.get(group, 0) + 1
            elif entry.get("blank"):
                emptied.add((group, place))
            else:
                macro = entry.get("macro") or [["command", entry.get("device"),
                                                entry.get("command")]]
                act.places[group][place] = (
                    entry.get("label") or _shown_name(by_id, macro),
                    steps(macro, devices, index_of, f"{where} {group} {place}", skipped,
                          pressed=True))
    for group, count in unshown.items():
        skipped.append(trn(
            "{place}: {n} button of its {screen} screen, which it does not show, is left out",
            "{place}: {n} buttons of its {screen} screen, which it does not show, are left out",
            count, place=where, screen=group))
    for group, places in profile.place_defaults(spec, by_id).items():
        for place, entry in places.items():
            target = devices[index_of[entry["device"]]]
            if (group, place) in emptied or place in act.places[group] or \
                    entry["command"] not in target.commands:
                continue
            act.places[group][place] = (
                _shown_name(by_id, [["command", entry["device"], entry["command"]]]),
                [target.send(entry["command"], where), target.wait(100)])
    for entry in _buttons(spec):
        if entry is None:
            act.buttons.append(None)
            continue
        name, macro = entry
        act.buttons.append((name, steps(macro, devices, index_of,
                                        notes.button_of(where, name), skipped,
                                        pressed=True)))
    control = spec.get("control")
    if control in index_of and not (spec.get("screen_groups") or spec.get("soft_buttons")
                                    or spec.get("properties_complete")):
        # nothing of its own: what the control device's page has and no other screen or key
        # of the activity sends, as Logitech's pages of buttons hold the rest
        target = devices[index_of[control]]
        sent = {tuple(run) for run in act.keys.values()}
        sent |= {tuple(run) for places in act.places.values() for _l, run in places.values()}
        for entry in target.page():
            if entry is not None:
                run = [target.send(entry[0], where), target.wait(100)]
                if tuple(run) not in sent:
                    act.buttons.append((entry[1] or entry[0], run))
    while act.buttons and act.buttons[-1] is None:
        act.buttons.pop()
    act.favourites = _favourites(spec, devices, index_of, where, skipped)
    if act.favourites and "Favorites" not in act.screens:
        skipped.append(trn("{place}: its {n} favourite is on a screen it does not show",
                           "{place}: its {n} favourites are on a screen it does not show",
                           len(act.favourites), place=where))


def _shown_name(by_id: dict, macro) -> str:
    """The words for a place that has none of its own: its command's, as the device says
    them; nothing for a sequence of steps."""
    if len(macro) != 1 or macro[0][0] != "command":
        return ""
    _kind, did, name = macro[0][:3]
    return next((row[1] for row in (by_id.get(did) or {}).get("commands") or []
                 if row[0] == name and len(row) > 1 and row[1]), str(name))


def _favourites(spec: dict, devices, index_of, where, skipped) -> list:
    """An activity's favourite channels: each its label, its picture and what tuning to it
    sends - the control device's digits, each after its pause (`Device.once`), then the key
    that confirms them, as the other remotes' builds dial them. No configuration of a 1000
    we hold has a favourite, but every channel device in them has the digits for it."""
    entries = list(spec.get("image_buttons") or [])
    entries += [[station, "channel", number, picture]
                for station, number, picture in spec.get("channels") or []]
    control, confirm = spec.get("control"), spec.get("channel_confirm")
    out = []
    for entry in entries:
        label, kind, payload = entry[:3]
        picture = entry[3] if len(entry) > 3 else None
        here = notes.favourite_of(where, label)
        if kind == "channel":
            target = devices[_device(index_of, control, here)]
            if isinstance(confirm, (list, tuple)) and len(confirm) >= 2:
                last, name = devices[_device(index_of, confirm[0], here)], confirm[1]
            else:
                last, name = target, confirm
            run = _dialled(target, payload, here, [last.once(name, here)] if name else None)
            run.append(last.wait(100))
        elif kind == "command":
            run = steps([["command", *payload]], devices, index_of, here, skipped)
        elif kind == "macro":
            run = steps(payload, devices, index_of, here, skipped)
        else:
            skipped.append(tr("{place}: a {kind} favourite is not one the 1000 can send",
                              place=here, kind=repr(kind)))
            continue
        out.append((label, picture or None, run))
    return out


def steps(macro, devices: list[Device], index_of, where, skipped, *, pressed=False,
          alone_waits=False) -> list:
    """A macro's steps as ("send", device, sequence) and ("wait", device, tenths). Each
    command is sent once, or for as long as its step holds it; with ``pressed`` - what a
    key or a button does - one that is all there is goes on while the key is held.

    A wait holds back only the device it names: the firmware keeps a queue for each. So in
    what a key, a button or a favourite does, a pause also holds every device a later step
    sends to, as on the other remotes. An activity's start and end (``alone_waits``) keep
    the one wait, as Logitech's do."""
    out = []
    macro = macro or []
    alone = pressed and len(macro) == 1
    for position, step in enumerate(macro):
        kind = step[0] if step else None
        if kind == "command":
            target = devices[_device(index_of, step[1], where)]
            if len(step) > 4 and step[4]:
                sent = target.held(step[2], step[4], where)
            else:
                sent = (target.send if alone else target.once)(step[2], where)
            out += [sent, target.wait(100)]
        elif kind == "delay":
            if step[1] in index_of:
                target = devices[index_of[step[1]]]
            elif out:
                target = devices[out[-1][1]]
            else:
                skipped.append(notes.delay_of_nothing(where, step[2]))
                continue
            held = [target.index]
            if not alone_waits:
                held += [index_of[later[1]] for later in macro[position + 1:]
                         if len(later) > 1 and later[0] in ("command", "number", "input")
                         and later[1] in index_of]
            out += [devices[index].wait(step[2]) for index in dict.fromkeys(held)]
        elif kind == "input":
            target = devices[_device(index_of, step[1], where)]
            value = input_value(target, step[2], where, skipped)
            if value is not None:
                out.append(("input", target.index, value))
        elif kind == "number":
            target = devices[_device(index_of, step[1], where)]
            out += _dialled(target, step[2], where) + [target.wait(100)]
        else:
            skipped.append(tr("{place}: a {kind} step is not something the 1000 can do",
                              place=where, kind=repr(kind)))
    return out


def _dialled(device: Device, number, where: str, confirm: list | None = None) -> list:
    """A channel's number, sent as the device takes one (its Power & inputs page): the
    number padded to its fixed length, a prefix where it needs one, the digits, and the
    key that finishes it, unless ``confirm`` says what does."""
    numeric = device.spec.get("numeric")
    numeric = numeric if isinstance(numeric, dict) else {}
    digits = str(number)
    if digits.isdigit():
        digits = digits.zfill(int(numeric.get("fixed") or 0))
    out = steps_of(device, numeric.get("start"), where)
    if digits.isdigit() and 1 < len(digits) <= 6:
        out += steps_of(device, numeric.get("greater_ten" if len(digits) == 2 else
                                            "greater_hundred"), where)
    for digit in digits:
        name = device.digit(digit)
        if name is None:
            raise ValueError(notes.no_digit(where, number, device.label, digit))
        out.append(device.once(name, where))
    finish = numeric.get("finish")
    if confirm is None and isinstance(finish, str) and finish:
        confirm = [device.once(finish, where)]
    return out + (confirm or [])


def _routed(spec: dict, devices, index_of) -> dict:
    display, control = spec.get("display"), spec.get("control")
    volume = spec.get("volume", display)

    def slots(did):
        if did not in index_of:
            return {}
        target = index_of[did]
        return {slot: (target, name) for slot, name in devices[target].slots.items()
                if slot in KEY_EVENTS}
    routed = {slot: value for slot, value in slots(volume).items() if slot in VOLUME_KEYS}
    for slot, value in slots(control).items():
        routed.setdefault(slot, value)
    return routed


def _buttons(spec: dict) -> list:
    """The page of buttons, in place order, None for a gap: a plain list
    (`soft_buttons`), or the buttons of the groups that have no place of their own on a
    screen, each at its `position`."""
    groups = spec.get("screen_groups")
    if groups:
        loose = [entry for _name, entries in groups for entry in entries
                 if not (isinstance(entry, dict) and entry.get("slot"))]
        placed, after = {}, []
        for entry in loose:
            at = entry.get("position") if isinstance(entry, dict) else None
            if at is None or at in placed:
                after.append(entry)
            else:
                placed[at] = entry
        entries = [placed.get(at) for at in range(max(placed, default=-1) + 1)] + after
    else:
        entries = spec.get("soft_buttons") or []
    out = []
    for entry in entries:
        if entry is None:
            out.append(None)
        elif isinstance(entry, dict):
            if entry.get("blank"):
                continue
            out.append((entry.get("label") or entry.get("command") or "", entry.get("macro") or
                        [["command", entry.get("device"), entry.get("command")]]))
        else:
            out.append((entry[0], [["command", entry[1], entry[2]]]))
    return out
