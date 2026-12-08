"""What an activity's planned steps (activities.py) become in a generated GSPM: the
instructions that send a device's command, wait before its next send, or write its power
and input variables, whose transitions send what changing them takes.

Format reference: docs/harmony_one/activities.md

Shared by the GSPM family (Harmony One, Harmony 800): each runs this source in its own
package (backends/_gspm/__init__.py).
"""

from __future__ import annotations

from .devices import waits
from .structures import OBJECT_ATOM


class Actions:
    """Steps as instructions, for ``devices`` (devices.lowered_devices, their command
    objects numbered) whose variables are ``slots``: per device, the variable index of
    its power and input."""

    def __init__(self, layout, devices: list[dict], slots: list[dict], held=None):
        self.layout = layout
        self.devices = devices
        self.slots = slots
        # ``held(device, command id, tenths)`` numbers a copy of a command's object held
        # that long, as Logitech sends the codes Help resends to fix a device
        self.held = held
        self._held = {}
        self.commands = {(device["index"], command["command_id"]): command
                         for device in devices for command in device["commands"]}

    def command(self, device: int, command_id: int) -> int:
        """The object that sends a command."""
        return self.commands[(device, command_id)]["object_index"]

    def fixing(self, device: int, command_id: int) -> int:
        """The object Help sends to fix a device: the command held its inter-key delay,
        or the command's own object for a device with none, or the ordinary press."""
        tenths = self.devices[device].get("interkey")
        if tenths is None or tenths == 1 or self.held is None:
            return self.command(device, command_id)
        key = (device, command_id, tenths)
        if key not in self._held:
            self._held[key] = self.held(device, command_id, tenths)
        return self._held[key]

    def wrapper(self, device: int, command_id: int) -> int:
        """The object a touch key binds for a command: it clicks, then sends."""
        return self.commands[(device, command_id)]["wrapper_index"]

    def atoms(self, steps) -> list[tuple[int, int]]:
        """A send runs the command's object, a wait holds that device's next send, an
        input writes its variable."""
        out = []
        for step in steps:
            if step[0] == "send":
                out.append((self.command(step[1], step[2]), OBJECT_ATOM))
            elif step[0] == "wait":
                out += waits(step[1], step[2])
            elif step[0] == "input" and "input" in self.slots[step[1]]:
                out.append((step[2], 0x80 | self.slots[step[1]]["input"]))
        return out

    def key_target(self, steps) -> int:
        """What a key bound to ``steps`` runs: one send is the command's own object,
        as a device page binds it; anything else an object of its own."""
        if len(steps) == 1 and steps[0][0] == "send":
            return self.command(steps[0][1], steps[0][2])
        return self.layout.atoms_object(self.atoms(steps))

    def power_writes(self, indices, value: int) -> list[tuple[int, int]]:
        return [(value, 0x80 | self.slots[index]["power"]) for index in indices
                if "power" in self.slots[index]]

    def input_writes(self, inputs) -> list[tuple[int, int]]:
        return [(value, 0x80 | self.slots[index]["input"]) for index, value in inputs
                if "input" in self.slots[index]]

    def direct_power(self, indices, on: bool, toggles: bool = False) -> list[tuple[int, int]]:
        """Help's sends: each device's own power command, straight, for the devices
        that have one for each way - a toggle sent again would undo what it fixes. With
        ``toggles``, a toggle too: the Remote Assistant has been told the device is off.
        That answer sends and moves on, as Logitech's does: the next question is the
        wait, where waiting out the power-on delay froze the screen for up to 20 s."""
        out = []
        for index in indices:
            power = self.devices[index].get("power")
            if not power or (power["on"] == power["off"] and not toggles):
                continue
            send = self.fixing if toggles else self.command
            out.append((send(index, power["on"] if on else power["off"]), OBJECT_ATOM))
            if on and not toggles:
                out += waits(index, power["delay_ms"])
        return out

    def input_fix(self, index: int, value: int) -> list[tuple[int, int]]:
        """What answering No about an input sends: its own command again, or for
        inputs reached by stepping, one step."""
        inputs = self.devices[index]["inputs"]
        if "direct" in inputs:
            chosen = inputs["direct"][value]
            if chosen is None:
                return []
            if isinstance(chosen, list):
                out = []
                for kind, *item in chosen:
                    if kind == "send":
                        out.append((self.fixing(index, item[0]), OBJECT_ATOM))
                    elif kind == "wait":
                        out += waits(index, item[0])
                    elif f"state:{item[0]}" in self.slots[index]:
                        # another state set (a receiver's InputType): its variable
                        # written, which sends its way there, as the Harmony 650's does
                        out.append((item[1], 0x80 | self.slots[index][f"state:{item[0]}"]))
                return out
            return [(self.fixing(index, chosen), OBJECT_ATOM)]

        # one step, inside a menu input's way in and out: a Soniq's Source, Up, OK
        def around(key):
            out = []
            for item in inputs.get(key) or []:
                out += ([(self.fixing(index, item[1]), OBJECT_ATOM)] if item[0] == "send"
                        else waits(index, item[1]) if item[0] == "wait" else [])
            return out
        return (around("start") + [(self.fixing(index, inputs["next"]), OBJECT_ATOM)]
                + around("finish"))
