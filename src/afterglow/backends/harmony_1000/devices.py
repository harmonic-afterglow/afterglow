"""A project's devices as a Harmony 1000 holds them: every command a sequence in `SsIr.bin`,
power and inputs as the steps a state variable's transitions run.

`Infrared.send(d, s)` plays sequence `s` of device `d`. Logitech's 1000 keeps a sequence
per command - the press with its lead-in silence, then the part the protocol repeats
while the key is held - which is the Harmony 1100's hold sequence (ssir_sequence). That is
what a key or a button plays (`Device.send`). Whatever the remote sends by itself - a
start, Off, an input, a Help step, a channel's digits - plays a second sequence of the
command, sent once after a silence of its own and with nothing to repeat (`Device.once`):
the remote goes on repeating a sequence that can repeat until it is told to stop, which
sent a start's first code twice (`afterglow-research/cognac-emu/STATUS.md`). A command
held for a time inside a macro is a third (`Device.held`).

Format reference: docs/harmony_1000/generating.md
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ...i18n import tr
from ... import backend_notes, ir_protocol, ir_recognise, project_devices
from . import ssir_sequence

POWER_DELAY_DEFAULT = 1500         # ms after switching on, as the device editor shows
TENTHS = 100                       # Infrared.delay counts tenths of a second
# before each code the remote sends by itself (ms): the silence Logitech's start with on
# all but two of the devices of the two configurations we hold, which have 100 and 1000
PRESS_INTERKEY_DEFAULT = 500
# before a key's own code, held or not (ms), as Logitech's have it
KEY_PRESILENCE = 50
# the fewest durations a frame that says something has: a leader's mark and space, a mark
# and the space after it (NEC's "still held")
LEAST_FRAME = 4
RELEASE_GAP_US = 40_000             # after a frame that ends on a mark
DIGITS = "0123456789"
# The keys a device's commands go on: the 1000's hard keys. Activities, Off and Help belong
# to the remote; Menu, Guide, Info and Exit are places on its screen (activity_screens.py).
KEY_EVENTS = {
    "VolumeUp": "ButtonClick_VolumeUp", "VolumeDown": "ButtonClick_VolumeDown",
    "VolumeMute": "ButtonClick_VolumeMute", "ChannelUp": "ButtonClick_ChannelUp",
    "ChannelDown": "ButtonClick_ChannelDown", "PrevChannel": "ButtonClick_PrevChannel",
    "DirectionUp": "ButtonClick_DirectionUp", "DirectionDown": "ButtonClick_DirectionDown",
    "DirectionLeft": "ButtonClick_DirectionLeft",
    "DirectionRight": "ButtonClick_DirectionRight", "Select": "ButtonClick_Select",
    "UpArrow": "ButtonClick_UpArrow", "DownArrow": "ButtonClick_DownArrow",
}
VOLUME_KEYS = ("VolumeUp", "VolumeDown", "VolumeMute")


@dataclass
class Device:
    index: int
    label: str
    spec: dict
    commands: dict = field(default_factory=dict)      # name -> sequence number
    sequences: list = field(default_factory=list)     # ssir_sequence.Sequence
    slots: dict = field(default_factory=dict)         # key name -> command name
    power: dict | None = None      # {"on": [steps], "off": [steps]}
    inputs: dict | None = None     # {"values": [...], "direct": [steps|None]} or stepping
    singles: dict = field(default_factory=dict)       # command -> its sequence sent once
    holds: dict = field(default_factory=dict)         # (command, ms) -> sequence number
    library: object = None
    counting: bool = False         # only how many sequences it takes, none made

    @property
    def interkey(self) -> int:
        """The silence before each code the remote sends it by itself, in ms."""
        chosen = self.spec.get("press_interkey")
        return PRESS_INTERKEY_DEFAULT if chosen is None else int(chosen)

    @property
    def variable(self) -> str:
        """The stem of its state variables' names, as Logitech's server wrote them."""
        return self.label.replace(" ", "_")

    def send(self, name: str, where: str) -> tuple:
        if name not in self.commands:
            raise ValueError(tr("{place} sends {command} to {device}, which has no such command",
                                place=where, command=repr(name), device=repr(self.label)))
        return ("send", self.index, self.commands[name])

    def digit(self, digit: str) -> str | None:
        """The command this device calls a digit; a channel's "." or "-" is the command
        named after it, as the other remotes dial it."""
        key = f"Number{digit}" if digit in DIGITS else None
        if key in self.slots:
            return self.slots[key]
        return next((name for name in (key, digit) if name in self.commands), None)

    def once(self, name: str, where: str) -> tuple:
        """The command ``name`` sent once, never held, after the device's pause. Its
        sequence is added the first time something sends it so."""
        self.send(name, where)
        if name not in self.singles:
            once, _hold = (None, None) if self.counting else ssir_sequence.for_signal(
                self.spec["signals"][name], press_presilence=self.interkey,
                hold_presilence=KEY_PRESILENCE, library=self.library)
            self.singles[name] = len(self.sequences)
            self.sequences.append(once)
        return ("send", self.index, self.singles[name])

    def held(self, name: str, milliseconds: int, where: str) -> tuple:
        """The command ``name`` as if its key were held that long: its press, then what it
        repeats while held until the time is up, in one sequence that ends by itself."""
        self.send(name, where)
        key = (name, int(milliseconds))
        if key not in self.holds:
            sequence = None if self.counting else held_sequence(self.spec["signals"][name], key[1],
                                                                 self.interkey, self.library)
            self.holds[key] = len(self.sequences)
            self.sequences.append(sequence)
        return ("send", self.index, self.holds[key])

    def wait(self, milliseconds) -> tuple:
        return ("wait", self.index, max(0, round(int(milliseconds) / TENTHS)))

    def page(self) -> list:
        """Its own page of buttons: [command, label] in order, None for a gap; commands
        it cannot send are left off."""
        return [entry[:2] if entry else None
                for entry in project_devices.screen_buttons(self.spec)
                if entry is None or entry[0] in self.commands]


def held_sequence(signal: dict, milliseconds: int, presilence: int, library=None
                  ) -> ssir_sequence.Sequence:
    """One press of ``signal`` held for ``milliseconds``, after ``presilence`` ms: the
    press, then the part it repeats while held as often as the time takes, then what it
    sends on release. A code with nothing to repeat is pressed again and again instead,
    as the other remotes hold one."""
    release = None
    if signal.get("kind") == "protocol":
        told = signal.get("transmission") or             ir_protocol.protocol(signal["protocol"], library).get("transmission") or {}
        if told.get("release"):
            release, _state = ir_protocol.render_transmission(signal, phase="release",
                                                              library=library)
            signal = {**signal, "transmission": {**told, "release": []}}
    press, hold = ssir_sequence.for_signal(signal, press_presilence=presilence,
                                           hold_presilence=presilence, library=library)
    variants = []
    for once, repeating in zip(press.variants, hold.variants):
        pressed = list(once.words[:-len(ssir_sequence.SEGMENT_END)])
        lead = next(i for i, word in enumerate(pressed) if word & 0x8000)
        again = pressed[lead:]
        if repeating.repeat_at is not None:
            again = list(repeating.words[repeating.repeat_at:-len(ssir_sequence.SEGMENT_END)])
        lasts, frame = _microseconds(pressed[lead:]), _microseconds(again)
        times = max(0, -((lasts - milliseconds * 1000) // frame))
        tail = _words(release["pulses_us"]) if release else []
        variants.append(ssir_sequence.Variant(
            tuple(pressed + again * times + tail) + ssir_sequence.SEGMENT_END, None))
    return ssir_sequence.Sequence(press.carriers, tuple(variants))


def _words(pulses) -> list[int]:
    ending = [-RELEASE_GAP_US] if pulses[-1] > 0 else []
    return ssir_sequence._words([*pulses, *ending])


def _microseconds(words) -> int:
    return sum(word & 0x7FFF for word in words)


def playable(signal: dict, library=None) -> dict:
    """``signal`` with what a held key repeats, where a recording does not say.

    The 1000 plays one sequence for a tap and a held key alike and goes on to its repeat
    part as soon as the press is out. A recording repeated whole sent its code twice on
    a tap, and, where it is a code and then NEC's "still held", as a new press each time
    round. What follows a recording is what it ends with: its last frame is repeated. In
    the configurations Logitech wrote that we hold that is the part Logitech repeats. A
    recording of a code with a toggle is the protocol again, which turns the toggle over
    from press to press."""
    if signal.get("kind") != "waveform" or signal.get("sections") or signal.get("alternate"):
        return signal
    pulses = list(signal["pulses_us"])
    frames = ir_recognise.split_frames(pulses)
    known = ir_recognise.recognise(signal, library)
    if known is not None:
        definition = ir_protocol.protocol(known["protocol"], library)
        told = definition.get("transmission") or {}
        if definition.get("state"):
            if len(frames) > 1 and told["press"] == told["hold"] and len(told["press"]) == 1:
                # sent as often as the recording sends it
                known["transmission"] = {**told, "press": [
                    {**told["press"][0], "count": len(frames)}]}
            return known
    if pulses[-1] > 0:
        pulses.append(-RELEASE_GAP_US)            # nothing says how long the pause is
        frames = ir_recognise.split_frames(pulses)
    last = frames[-1]
    if len(last) < LEAST_FRAME or len(last) % 2 or len(pulses) % 2:
        last = pulses
    if len(last) % 2:
        return signal
    return {**signal, "pulses_us": pulses + last,
            "sections": {"intro_pulses": len(pulses), "repeat_pulses": len(last)}}


def _protocols(spec: dict, library=None):
    """The protocols a device is lowered with: whatever is installed, and the ones it
    carries (`portable_protocol_definitions`), as a device read from another remote does."""
    own = spec.get("portable_protocol_definitions")
    return {**ir_protocol.catalog(library), **own} if own else library


def lower(project: dict, *, library=None, counting=False) -> tuple[list[Device], list[str]]:
    """The project's devices, in order, and what could not be carried and why. With
    ``counting`` no sequence is rendered: what a device takes, and nothing to write."""
    out, skipped = [], []
    # the devices an activity or Off is said to switch, codes or none
    switched = {did for activity in project.get("activities") or []
                for did in activity.get("power_on_devices") or []}
    switched |= set(project.get("power_off_all") or [])
    for index, spec in enumerate(project.get("devices") or []):
        label = spec.get("label") or f"Device {index + 1}"
        known = _protocols(spec, library)
        device = Device(index, label, spec, library=known, counting=counting)
        signals = {name: signal if counting else playable(signal, known)
                   for name, signal in (spec.get("signals") or {}).items()}
        device.spec = spec = {**spec, "signals": signals}
        rows = [row for row in spec.get("commands") or [] if row]
        names = list(dict.fromkeys([row[0] for row in rows if row[0] in signals]
                                   + sorted(signals)))
        for name in names:
            if counting:
                device.commands[name] = len(device.sequences)
                device.sequences.append(None)
                continue
            try:
                _press, hold = ssir_sequence.for_signal(
                    signals[name], press_presilence=KEY_PRESILENCE,
                    hold_presilence=int(spec.get("hold_presilence", KEY_PRESILENCE)),
                    library=known)
            except (LookupError, ValueError) as exc:
                skipped.append(f"{label} / {name}: {exc}")
                continue
            device.commands[name] = len(device.sequences)
            device.sequences.append(hold)
        for row in rows:
            slots = row[4] if len(row) > 4 else None
            for slot in (slots if isinstance(slots, list) else [slots]):
                if slot and row[0] in device.commands:
                    device.slots.setdefault(slot, row[0])
        _power(device, skipped, switched)
        _inputs(device, skipped)
        digits = [device.digit(digit) for digit in DIGITS]
        if spec.get("numeric") and all(digits):
            # one that takes channel numbers has all ten, dialled or not: as Logitech's
            for name in digits:
                device.once(name, label)
        out.append(device)
    return out, skipped


def steps_of(device: Device, steps, where: str) -> list:
    """Project steps - a command's name, {"command": name}, {"delay_ms": n} - as sends and
    waits, each command sent once (or held its "hold_ms") and followed by the tenth of a second Logitech leaves
    after it."""
    out = []
    for step in steps or []:
        if isinstance(step, str):
            out += [device.once(step, where), device.wait(TENTHS)]
        elif isinstance(step, dict) and "delay_ms" in step:
            out.append(device.wait(step["delay_ms"]))
        elif isinstance(step, dict) and "command" in step:
            sent = (device.held(step["command"], step["hold_ms"], where)
                    if step.get("hold_ms") else device.once(step["command"], where))
            out += [sent, device.wait(TENTHS)]
        else:
            raise ValueError(tr("{place}: {step} is not a step this remote can take",
                                place=where, step=repr(step)))
    return out


def _power(device: Device, skipped, switched) -> None:
    spec = device.spec
    on, off, toggle = spec.get("power_on_cmd"), spec.get("power_off_cmd"), spec.get("power_cmd")
    if not ((on or toggle) and (off or toggle)):
        if spec.get("id") in switched and not (on or off or toggle or spec.get("always_on")):
            # Switched by hand: as Logitech's server wrote one with no power codes, its
            # state is kept, the wait after it too, and Help asks whether it is on.
            wait = spec.get("power_delay")
            device.power = {"on": [device.wait(wait)] if wait else [], "off": [],
                            "on_toggle": False, "off_toggle": False}
        return
    where = tr("{device}'s power", device=device.label)
    try:
        delay = POWER_DELAY_DEFAULT if spec.get("power_delay") is None else spec["power_delay"]
        steps_off = spec.get("power_off_steps") or [off or toggle]
        # A device with only a toggle code: Help re-sends it on every No, as Logitech's
        # does, so each answer flips it and the owner steers it on (activities.help_plan).
        device.power = {"on": steps_of(device, [on or toggle], where) + [device.wait(delay)],
                        "off": steps_of(device, steps_off, where),
                        "on_toggle": not on, "off_toggle": not off}
    except ValueError as exc:
        skipped.append(str(exc))


def _inputs(device: Device, skipped) -> None:
    spec = device.spec
    where = tr("{device}'s inputs", device=device.label)
    settle = int(spec.get("input_delay") or 0)
    try:
        if spec.get("inputs"):
            values, direct = [], []
            for entry in spec["inputs"]:
                values.append(entry[0])
                chosen = entry[1] if len(entry) > 1 else None
                if chosen is None:
                    direct.append(None)
                    continue
                steps = steps_of(device, [chosen] if isinstance(chosen, str) else chosen, where)
                direct.append(steps + ([device.wait(settle)] if settle else []))
            device.inputs = {"values": values, "direct": direct}
            return
        cycle = spec.get("input_cycle") or {}
        if cycle.get("next") and cycle.get("values"):
            def sequence(key):
                found = cycle.get(key)
                return steps_of(device, found if isinstance(found, list) else [found],
                              where) if found else []
            gap = [device.wait(cycle.get("delay_ms") or 0)] if cycle.get("delay_ms") else []
            device.inputs = {"values": list(cycle["values"]),
                             "next": sequence("next") + gap,
                             "previous": (sequence("previous") + gap
                                          if cycle.get("previous") else None),
                             "start": sequence("start"), "finish": sequence("finish")}
    except ValueError as exc:
        skipped.append(str(exc))


def input_value(device: Device, name, where: str, skipped) -> int | None:
    values = (device.inputs or {}).get("values") or []
    folded = [str(value).casefold() for value in values]
    if str(name).casefold() in folded:
        return folded.index(str(name).casefold())
    skipped.append(backend_notes.no_input(where, device.label, name))
    return None
