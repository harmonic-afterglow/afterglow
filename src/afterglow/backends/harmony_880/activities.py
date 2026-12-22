"""What each of a project's activities does on an 880, before any of it is laid out.

A project says which devices an activity switches on and off, the input of each, the
devices that play its roles, from which the keypad is routed, the keys and buttons that
do something else, and what runs as it starts and stops. This names every device by its
index and every command by its device and name, as devices.py sends them.

A step this remote cannot carry out is recorded in the plan's ``skipped`` with the
reason; one naming a device or a command the project does not have is refused, since the
activity would start differently from how it was written.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ... import activity_layouts, project_devices
from ...problems import Problem, say
from . import keys
from .devices import Device

VOLUME_KEYS = project_devices.VOLUME_KEYS
DIGITS = {str(digit): f"Number{digit}" for digit in range(10)}
DIRECTIONS = (("UpArrow", "DirectionUp"), ("DownArrow", "DirectionDown"))


@dataclass
class Activity:
    """One activity in the remote's terms. Steps are ``("send", device, command)`` - with
    a fourth item, the milliseconds it is held - ``("wait", device, ms)``, ``("input",
    device, value)`` and ``("state", device, name, value)``."""
    label: str
    type: str | None
    needs: list[int]             # what Help asks after: ``on``, and what a person turns on
    on: list[int]
    off: list[int]
    inputs: list[tuple[int, int]]
    enter: list[tuple]
    leave: list[tuple]
    keys: dict[str, list[tuple]]
    buttons: list[tuple[str, list[tuple]] | None]    # None for a place left empty
    favourites: list[dict]
    control: int | None
    layouts: dict[str, dict] = field(default_factory=dict)


class Planner:
    def __init__(self, project: dict, devices: list[Device], keypad: keys.Keypad):
        self.project, self.devices, self.keypad = project, devices, keypad
        self.specs = [device.spec for device in devices]
        self.index_of = {spec.get("id"): index for index, spec in enumerate(self.specs)
                         if spec.get("id") is not None}
        self.skipped: list[str] = []

    def activities(self) -> list[Activity]:
        return [self._activity(activity) for activity in self.project.get("activities") or []]

    def switched_off(self) -> list[int]:
        """The devices Off switches off, in the project's order: every one with a power
        command, or the project's own list, less those always on."""
        chosen = self.project.get("power_off_all")
        off = list(range(len(self.devices))) if chosen is None else [
            self.index_of[did] for did in chosen if did in self.index_of]
        ids = {index: did for did, index in self.index_of.items()}
        return [index for index in dict.fromkeys(project_devices.in_off_order(
            self.project, off, key=ids.get))
            if self.devices[index].power and not self.specs[index].get("always_on")]

    # ---

    def _device(self, did, where: str) -> int:
        if did not in self.index_of:
            raise Problem(say("build.device_gone", where=where),
                          details=f"{where} names device {did!r}")
        return self.index_of[did]

    def _command(self, device: int, name: str, where: str) -> str:
        if name not in self.specs[device]["signals"]:
            raise Problem(say("build.command_gone", where=where,
                              device=self.devices[device].label, command=name))
        return name

    def _activity(self, activity: dict) -> Activity:
        label = activity.get("label") or "Activity"
        where = f"activity '{label}'"
        control, display = activity.get("control"), activity.get("display")
        roles = [self._device(did, where) for did in
                 (display, activity.get("volume", display), control,
                  *(activity.get("roles") or {}).values()) if did is not None]
        on = roles if activity.get("power_on_devices") is None else [
            self._device(did, where) for did in activity["power_on_devices"]]
        left = {self.index_of[did] for did in activity.get("power_leave_devices") or []
                if did in self.index_of}
        needs = [index for index in dict.fromkeys(on + [
            role for role in roles if not self.devices[role].power])
            if index not in left]
        on = [index for index in dict.fromkeys(on) if index not in left
              and self.devices[index].power]
        ids = {index: did for did, index in self.index_of.items()}
        off = project_devices.in_off_order(
            self.project, [index for index in range(len(self.devices))
                           if index not in left and index not in on
                           and self.devices[index].power], key=ids.get)

        inputs, enter, previous = [], [], None
        steps = list(activity.get("enter") or [])
        if activity.get("input"):
            steps.append(["input", *activity["input"]])
        for step in steps:
            if step and step[0] == "input":
                target = self._device(step[1], where)
                value = self._input_value(target, step[2], where)
                if value is not None:
                    inputs.append((target, value))
            else:
                enter += self._steps([step], where, start_or_end=True, previous=previous)
            if step and len(step) > 1 and step[1] in self.index_of:
                previous = self.index_of[step[1]]
        leave = self._steps(activity.get("leave") or [], where, start_or_end=True)
        bound = self._keys(activity, where)
        return Activity(
            label, activity.get("type"), needs, on, off, inputs, enter, leave, bound,
            self._page(activity, f"{where} button"),
            self._favourites(activity, where), self.index_of.get(control),
            self._layouts(activity, where))

    def _keys(self, activity: dict, where: str) -> dict[str, list[tuple]]:
        """What each hard key does: routed from the activity's devices, or its own."""
        routed = {name: [("send", self.index_of[did], command)] for name, (did, command)
                  in self._routed(activity).items()}
        if activity.get("bound_keys") is not None:
            routed = {name: steps for name, steps in routed.items()
                      if name in activity["bound_keys"]}
        for name, macro in (activity.get("hard_macros") or {}).items():
            if name not in self.keypad.command_keys:
                self.skipped.append(f"{where}: this remote has no key {name!r} to bind")
                continue
            steps = self._steps(macro, f"{where} key {name}")
            if steps:
                routed[name] = steps
            else:
                routed.pop(name, None)
        return {name: steps for name, steps in routed.items()
                if name in self.keypad.command_keys}

    def _routed(self, activity: dict) -> dict[str, tuple]:
        """The keys an activity's roles route, and the three Logitech's software fills
        from the control device as well (Danny Bloemendaal's harmony-explorations,
        compiler.md): the arrows its direction pad, Channel its skips where its own keys
        run the pad there, Exit its page's Exit."""
        control = activity.get("control")
        volume = activity.get("volume", activity.get("display"))
        slots = {device.spec.get("id"): self._slots(device) for device in self.devices}
        own = slots.get(control, {})
        routed = {name: found for name, found in slots.get(volume, {}).items()
                  if name in VOLUME_KEYS}
        for name, found in own.items():
            routed.setdefault(name, found)
        for key, pad in DIRECTIONS:
            if key not in own and pad in own:
                routed.setdefault(key, own[pad])
        if "ChannelUp" in own and own["ChannelUp"] == own.get("DirectionUp"):
            for key, skip in (("ChannelUp", "SkipForward"), ("ChannelDown", "SkipBack")):
                if skip in own:
                    routed[key] = own[skip]
        if "Exit" not in routed and control in self.index_of \
                and "Exit" in self.specs[self.index_of[control]]["signals"]:
            routed["Exit"] = (control, "Exit")
        return routed

    @staticmethod
    def _slots(device: Device) -> dict[str, tuple]:
        out = {}
        for command, slots in device.keys().items():
            for name in slots:
                out.setdefault(name, (device.spec.get("id"), command))
        return out

    def _layouts(self, activity: dict, where: str) -> dict[str, dict]:
        """An 880 Pro activity's Sound and Picture screens (activity_layouts): the device
        each is, its buttons and its own keys; any other key does what the activity's do."""
        if self.keypad.by_name("Sound") is None:
            return {}
        out = {}
        for kind, layout in activity_layouts.resolve(activity, self.specs).items():
            if layout.get("device") not in self.index_of:
                continue
            here = f"{where} {kind} screen"
            out[kind] = {
                "device": self.index_of[layout["device"]],
                "keys": {name: self._steps(macro, f"{here} key {name}")
                         for name, macro in (layout.get("hard_macros") or {}).items()
                         if name in self.keypad.command_keys},
                "buttons": self._page(layout, f"{here} button")}
        return out

    def _page(self, owner: dict, where: str) -> list[tuple[str, list[tuple]] | None]:
        """The buttons of an activity or of one of its layouts, with what each sends."""
        return [entry and (entry[0], self._steps(entry[1], f"{where} {entry[0]!r}"))
                for entry in _buttons(owner)]

    def _favourites(self, activity: dict, where: str) -> list[dict]:
        entries = list(activity.get("image_buttons") or [])
        entries += [[station, "channel", number, image]
                    for station, number, image in activity.get("channels") or []]
        out = []
        for label, kind, payload, image in entries:
            here = f"{where} favourite {label!r}"
            if kind == "channel":
                steps = self._dial(activity, str(payload), here)
            elif kind in ("command", "macro"):
                steps = self._steps([["command", *payload]] if kind == "command" else payload,
                                    here)
            else:
                self.skipped.append(f"{here}: a {kind!r} favourite is not one this remote "
                                    "can send")
                continue
            out.append({"label": label, "image": image, "steps": steps})
        return out

    def _dial(self, activity: dict, number: str, here: str) -> list[tuple]:
        """A channel's digits on the control device, then the command that confirms
        them."""
        target = self._device(activity.get("control"), here)
        steps = [("send", target, self._digit(target, digit, number, here))
                 for digit in number]
        if activity.get("channel_confirm"):
            steps.append(("send", target, self._command(
                target, activity["channel_confirm"], here)))
        return steps

    def _digit(self, target: int, digit: str, number: str, here: str) -> str:
        """The command a device calls a digit, by its key or its name; a channel's "." or
        "-" is the command named after it."""
        key = DIGITS.get(digit)
        for command, slots in self.devices[target].keys().items():
            if key is not None and key in slots:
                return command
        for name in (key, digit):
            if name in self.specs[target]["signals"]:
                return name
        raise ValueError(f"{here} dials {number} on {self.devices[target].label!r}, which "
                         f"has no {digit} key")

    def _input_value(self, target: int, name, where: str) -> int | None:
        names = [str(value).casefold() for value in
                 (self.devices[target].inputs or {}).get("names") or []]
        if str(name).casefold() in names:
            return names.index(str(name).casefold())
        self.skipped.append(f"{where}: {self.devices[target].label!r} has no input {name!r}")
        return None

    def _state_step(self, target: int, name, wanted, where: str) -> list[tuple]:
        """A step that sets one of a device's own states to a value."""
        if name == "Input":
            value = self._input_value(target, wanted, where)
            return [] if value is None else [("input", target, value)]
        device = self.devices[target]
        state = next((state for state in device.states if state["id"] == name), None)
        if state is None or wanted not in state["names"]:
            self.skipped.append(f"{where}: {device.label!r} has no state {name}={wanted}")
            return []
        return [("state", target, name, state["names"].index(wanted))]

    def _steps(self, steps, where: str, *, start_or_end=False, previous=None) -> list[tuple]:
        """A macro's steps. A wait holds back only the device it names, so a pause is
        written for its device and every other one a later step sends to; an activity's
        start and end keep the one, as Logitech's do. A pause that names no device of the
        project is the last named one's."""
        out, last = [], previous
        for position, step in enumerate(steps or []):
            kind = step[0] if step else None
            if kind == "command":
                last = self._device(step[1], where)
                held = (int(step[4]),) if len(step) > 4 and step[4] else ()
                out.append(("send", last, self._command(last, step[2], where), *held))
            elif kind == "delay":
                target = self.index_of.get(step[1], last)
                if target is None:
                    self.skipped.append(f"{where}: a delay of {step[2]} ms names no device")
                    continue
                waiting = [target]
                if not start_or_end:
                    waiting += [self.index_of[later[1]] for later in steps[position + 1:]
                                if later and later[0] in ("command", "number", "input", "state")
                                and later[1] in self.index_of]
                out += [("wait", index, int(step[2])) for index in dict.fromkeys(waiting)]
                last = target
            elif kind == "input":
                last = self._device(step[1], where)
                value = self._input_value(last, step[2], where)
                if value is not None:
                    out.append(("input", last, value))
            elif kind == "state":
                last = self._device(step[1], where)
                out += self._state_step(last, step[2], step[3], where)
            elif kind == "number":
                last = self._device(step[1], where)
                out += [("send", last, self._digit(last, digit, str(step[2]), where))
                        for digit in str(step[2])]
            else:
                self.skipped.append(f"{where}: a {kind!r} step is not something this remote "
                                    "can do")
        return out


def _buttons(owner: dict) -> list[tuple[str, list] | None]:
    """On-screen buttons in order, each with the steps it runs; None for a place left
    empty."""
    groups = owner.get("screen_groups")
    entries = ([button for _name, buttons in groups for button in buttons] if groups
               else owner.get("soft_buttons") or [])
    out = []
    for entry in entries:
        if entry is None:
            out.append(None)
        elif isinstance(entry, dict):
            macro = entry.get("macro") or [["command", entry.get("device"),
                                            entry.get("command")]]
            out.append((entry.get("label") or "", macro))
        else:
            out.append((entry[0], [["command", entry[1], entry[2]]]))
    return out
