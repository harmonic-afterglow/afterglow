"""A configuration of the Harmony 880's family read back as a project.

A command is named as the remote shows it: by the button that sends it, else by the key
that does, else by the part it plays in its device's power or inputs. A device is named
by its state variables, which hold the household's whole name, else by its own screen's
title. An activity is a context whose entry writes which activity runs; its name is its
row in the Activities menu.

Nothing is guessed. A command nothing names keeps a number, and what a project cannot
say is left out and counted in the notes.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

from ...i18n import tr, trn
from ... import activity_layouts, backend_notes, imaging, paths, project_devices
from ...pauses import one_step_per_pause
from .. import help_inputs
from . import (
    activity_index, catalogue, command_index, help_states, keys, remote_settings, states,
    type_icons)
from .reading import (
    CONTEXT, CUT, MODE, SEND, SET, WAIT, WRITE, Image, join)

NATIVE = command_index.BACKEND
# what an editor shows a device or an activity of no type as
GENERIC_DEVICE, GENERIC_ACTIVITY = "HomeAppliance", "VirtualGeneric"
# where a device's states name a command by its number (states.py)
COMMAND_FIELDS = ("on", "off", "off_steps", "next", "previous", "start", "finish")
DIGIT_KEYS = {f"Number{digit}": str(digit) for digit in range(10)}
MOST_NOTES = 4                   # the most one activity's start goes through
VOLUME_KEYS = project_devices.VOLUME_KEYS
SOUND, PICTURE = ("sound", "Sound"), ("picture", "Picture")

# Help's key in an activity, the entry of the screen it opens, and its answers Yes and No
ENTERED = 0x06
# its question about an input as Logitech asked it in German
GERMAN_QUESTIONS = (
    "Ist f\u00fcr {device} jetzt der Eingang {input} gew\u00e4hlt?",
    "Ist f\u00fcr {device} der Eingang {input} gew\u00e4hlt?",
)
INPUT_QUESTIONS = ("help.input", "help.now-input", "help.ensure-input")


def read_project(payload: bytes, keypad: keys.Keypad,
                 logos: Path | None = None) -> tuple[dict, list[str]]:
    """The project a configuration describes - its ``devices``, ``activities`` and the
    remote's own ``settings``, with the owner's pictures saved into ``logos`` - and what
    could not be carried over, in plain words."""
    image = Image(payload, keypad)
    devices = Devices(image)
    activities = Activities(devices, logos)
    project = {"devices": devices.projects,
               "activities": activities.read()}
    project.update(devices.off_lists())
    # by name, now that Help has named them
    for device in devices.projects:
        if devices.on_change.get(device["id"]):
            device["inputs_on_change"] = [device["inputs"][value][0]
                                          for value in devices.on_change[device["id"]]]
        if device["id"] in devices.on_input:
            names = [entry[0] for entry in device.get("inputs") or ()] \
                or (device.get("input_cycle") or {}).get("values") or []
            for name in names[devices.on_input[device["id"]]:][:1]:
                device["input_after_power_on"] = name
    project["settings"] = remote_settings.read(image)
    types = Types(image, devices, activities)
    project["settings"]["menu_icons"] = "on" if types.drawn else "off"
    project["settings"]["menu_columns"] = "1" if types.one_column else "2"
    notes = devices.notes + activities.notes + types.notes
    notes += _own_pictures(image, project["settings"], logos)
    menus = catalogue.wordings("activities.title", "devices.title")
    if image.screens and project["settings"].get("locale") not in catalogue.translations() \
            and not any(image.title(screen) in menus for screen in range(len(image.screens))):
        notes.append(tr("the remote's own words are not in English in this configuration; a "
                        "build writes them in English, but for the clock's weekdays in a "
                        "language it knows them in"))
    if image.text.unknown:
        notes.append(trn("{n} letter could not be read and is shown as '?'",
                         "{n} letters could not be read and are shown as '?'",
                         image.text.unknown))
    if image.unreadable:
        notes.append(trn("{n} part of the configuration could not be read: {parts}",
                         "{n} parts of the configuration could not be read: {parts}",
                         len(image.unreadable), parts="; ".join(image.unreadable[:5])))
    return project, notes


def _own_pictures(image: Image, settings: dict, logos: Path | None) -> list[str]:
    """Save the owner's background and slide show into ``logos`` and name them in the
    settings; the notes, for what could not be saved."""
    background, slides = remote_settings.pictures(image)
    lost, saved = 0, []
    if background is not None:
        name = save_picture(logos, "Background", _opaque(image, background))
        if name:
            settings["background_picture"] = name
        lost += name is None
    for number, offset in enumerate(slides, start=1):
        saved.append(save_picture(logos, f"Slide {number}", _opaque(image, offset)))
    if any(saved):
        settings["slideshow_pictures"] = [name for name in saved if name]
    lost += saved.count(None)
    return [trn("{n} picture of the background and the slide show could not be saved",
                "{n} pictures of the background and the slide show could not be saved",
                lost)] \
        if lost else []


def _opaque(image: Image, offset: int) -> list[list[tuple]]:
    return [[(0, 0, 0, 0) if pixel is None else (*pixel, 255) for pixel in row]
            for row in image.picture(offset)[1]]


def save_picture(logos: Path | None, name: str, rows: list[list[tuple]]) -> str | None:
    """Save a picture into the logos folder; the name a project gives it there."""
    if logos is None:
        return None
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-") or "favourite"
    target, number = logos / f"{stem}.png", 2
    while target.exists():
        target, number = logos / f"{stem}-{number}.png", number + 1
    try:
        logos.mkdir(parents=True, exist_ok=True)
        target.write_bytes(imaging.encode(rows))
    except OSError:
        return None
    try:
        return target.relative_to(paths.logos_dir()).as_posix()
    except ValueError:
        return str(target)


class Types:
    """The devices' and activities' types, read from the pictures behind their names in
    the menus (type_icons.py) and set on the project's own entries. ``drawn`` is whether
    the menus draw any, ``one_column`` whether each entry of theirs is a row across."""

    def __init__(self, image: Image, devices: Devices, activities: Activities):
        self.notes: list[str] = []
        self.drawn = self.one_column = False
        by_screen = {screen: device for screen, device in devices.by_screen.items()}
        by_context = {int(activity["id"]): activity for activity in activities.found}
        done, unknown, several = set(), [], []
        for screen in range(len(image.screens)):
            for slot in image.screens[screen]["slots"]:
                buttons = image.page_buttons(slot)
                keyed = {entry["key_code"] for entry in slot["entries"]} & set(image.keypad.cells)
                for cell, entry, _lines in buttons:
                    steps = image.row(entry)
                    context = next((step[1] for step in steps if step[0] == CONTEXT), None)
                    kind, item = (type_icons.ACTIVITIES, by_context.get(context)) \
                        if context is not None else (type_icons.DEVICES, by_screen.get(
                            image.shown_by(entry)))
                    if item is not None and len(keyed) == 2 * len(buttons):
                        self.one_column = True
                    if item is None or id(item) in done:
                        continue
                    mark = image.icon(slot, cell)
                    if mark is None:
                        continue
                    self.drawn = True
                    done.add(id(item))
                    found = type_icons.find(mark, kind)
                    if found.type is None:
                        unknown.append(item["label"])
                        continue
                    item["type"] = found.type
                    if found.others:
                        several.append(item["label"])
        if unknown:
            self.notes.append(tr("the menu picture of these fits no type, and was not kept: "
                                 "{names}", names=", ".join(unknown)))
        if several:
            self.notes.append(tr("several types share the menu picture of these, so check "
                                 "their type: {names}", names=", ".join(several)))


# --- devices


def _signature(signal: dict) -> str:
    return repr({key: value for key, value in signal.items()
                 if key not in ("name", "native", "provenance")})


def _repeats(signal: dict) -> bool:
    """Whether a command says anything to repeat while its key is held."""
    return "hold" in signal["native"][NATIVE]["waveform_offsets"]


def _commands_in(part):
    """Every command among what is known of a device's states."""
    if isinstance(part, tuple) and len(part) > 1 and part[0] == SEND:
        yield part[1]
    elif isinstance(part, dict):
        for name, value in part.items():
            if name in COMMAND_FIELDS and isinstance(value, int):
                yield value
            elif name == "direct":
                yield from (one for one in value if isinstance(one, int))
                yield from _commands_in([one for one in value if not isinstance(one, int)])
            elif name in COMMAND_FIELDS and isinstance(value, list) \
                    and all(isinstance(one, int) for one in value):
                yield from value
            else:
                yield from _commands_in(value)
    elif isinstance(part, (list, tuple)):
        for value in part:
            yield from _commands_in(value)


def _press(signal: dict) -> tuple:
    """What a command sends once: its pulses up to where its repeat starts."""
    intro = (signal.get("sections") or {}).get("intro_pulses")
    pulses = signal.get("pulses_us") or []
    return signal.get("carrier_hz"), tuple(pulses[:intro] if intro else pulses)


class Devices:
    """The project's devices, in the order the Devices list shows them, and what each
    command and variable of the configuration is in them."""

    def __init__(self, image: Image):
        self.image = image
        self.notes: list[str] = []
        self.projects: list[dict] = []
        # each command's device id and name, and each device's id, by its index
        self.command: dict[int, tuple[str, str]] = {}
        self.ids: dict[int, str] = {}
        # each device by its own screen, for the menus that open it
        self.by_screen: dict[int, dict] = {}
        # the places of each device's inputs that send only when it had another
        self.on_change: dict[str, list[int]] = {}
        self.on_input: dict[str, int] = {}

        self.waits = self._key_waits()
        rows = image.device_rows()
        owner = {}
        for screen in rows:
            sent = image.sent_by(screen)
            if sent:
                owner.setdefault(sent.most_common(1)[0][0], screen)
        titles = {device: image.title(screen) or join(rows[screen], words=True)
                  for device, screen in owner.items()}
        self.variables, spelled, left = states.device_variables(image, titles)
        self.states = states.read_states(image, self.variables)
        self._help_power()

        report = command_index.inspect(image.payload)
        silent = report["counts"]["silent_commands"]
        if silent:
            self.notes.append(trn("{n} command that sends nothing was left out",
                                  "{n} commands that send nothing were left out",
                                  silent))
        rejected = report["rejected"]
        if rejected:
            self.notes.append(tr("commands left out: {reasons}", reasons=", ".join(
                f"{count} ({reason.replace('_', ' ')})"
                for reason, count in sorted(rejected.items()))))
        native = {device["native"][NATIVE]["device_index"]: device
                  for device in command_index.portable_devices(report)}
        for screen in rows:
            index = next((device for device, own in owner.items() if own == screen), None)
            if index in native:
                self._read(index, native.pop(index), screen, titles[index], spelled.get(index))
            elif index is None:
                self._without_commands(screen, rows[screen])
        # one no list shows still has its commands
        for index, device in sorted(native.items()):
            if not device["signals"]:
                continue
            self._read(index, device, None, None, spelled.get(index))
        for name in left.values():
            self.notes.append(tr("{state}: no device could be found for this state", state=name))

    def off_lists(self) -> dict:
        """Which devices Off switches off, and in which order, where a project would not
        do the same by itself: every device with a power command, in their own order."""
        off = [self.ids[device] for device in states.switched_off(self.image, self.variables)
               if device in self.ids]
        own = [device["id"] for device in self.projects if not device.get("always_on")
               and (device.get("power_cmd") or device.get("power_on_cmd"))]
        if not off or off == own:
            return {}
        out = {"power_off_order": off}
        if set(off) != set(own):
            out["power_off_all"] = [device for device in own if device in off]
        return out

    def _help_power(self) -> None:
        """What only Help says of a device's power. One kept on has a power state that no
        change of it sends: its command is what Help sends when its question whether the
        device is on is answered No. And one whose command Help sends after a No but never
        unasked is one that sending it twice may undo."""
        silent = {device for variable, (device, kind) in self.variables.items()
                  if kind == "power" and not self.image.engine[variable]["transitions"]}
        asked: dict[int, Counter] = {device: Counter() for device in silent}
        after_no, unasked = set(), set()
        for screen in self.image.screens:
            rows = [row for slot in screen["slots"] for row in slot["entries"]]
            if not rows or not {row["key_code"] for row in rows} <= set(self.image.keypad.answers):
                continue
            for row in screen["header_entries"]:
                if row["key_code"] == ENTERED:
                    unasked.update(self._sends(row))
            for row in rows:
                for step in self.image.row(row):
                    if step[0] == SEND:
                        after_no.add(step[1])
                        if step[1] >> 8 in asked:
                            asked[step[1] >> 8][step[1], step[2]] += 1
        for device, sends in asked.items():
            if sends:
                (command, wait), _count = sends.most_common(1)[0]
                self.states.setdefault(device, {})["power"] = {
                    "on": command, "off": command, "on_steps": 1, "interkey_ms": wait,
                    "delay_ms": None, "always_on": True}
        for state in self.states.values():
            power = state.get("power")
            if power and power["on"] != power["off"] and "off_steps" not in power:
                power["not_resent"] = [which for which in ("on", "off") if power[which]
                                       in after_no and power[which] not in unasked]

    def _read(self, index: int, device: dict, screen: int | None, title: str | None,
              spelled: str | None) -> None:
        state = self.states.get(index, {})
        ids = {signal["native"][NATIVE]["command_id"]: name
               for name, signal in device["signals"].items()}
        drawn, bound = self._screen(index, screen)
        by_key = {}
        for key, command in bound.items():
            by_key.setdefault(command, key)
        named = {**by_key, **drawn}
        same = self._twins(device["signals"], ids, named)
        same.update(self._pressed_in_sequences(device["signals"], ids, named, state))
        names = self._names(ids, drawn, by_key, state, same, device["signals"], index)

        label = title or (spelled or "").replace("_", " ") or device["label"]
        if spelled and title and title.endswith(CUT):
            label = spelled.replace("_", " ")
        device = dict(device, label=label, type=GENERIC_DEVICE)
        on_key = defaultdict(list)
        for key, command in bound.items():
            on_key[names[command]].append(key)
        # the commands its screen shows first, in the order it shows them
        order = list(dict.fromkeys(
            [names[command] for command in drawn if command in names]
            + [names[command] for command in ids]))
        shown = {names[command]: text for command, text in drawn.items() if command in names}
        first = {}
        for command, name in ids.items():
            if command not in same:
                first.setdefault(names[command], name)
        device["commands"] = [[name, name if name in shown else "", "", "",
                               sorted(on_key[name]) or None] for name in order]
        device["signals"] = {name: dict(device["signals"][first[name]], name=name)
                             for name in order}
        device["screen_buttons"] = self._page(index, screen, names)
        self._fields(device, state, names)
        self._layouts(device, index, screen, names)
        self._timing(index, device, [device["signals"][name] for name in order])
        if screen is not None:
            self.by_screen[screen] = device
            more = self._more_than_a_command(screen)
            if more:
                self.notes.append(tr("{device}: its own screen has {things}, left out because "
                                     "a project gives each one command", device=label,
                                     things=", ".join(more)))
        self._add(index, device, names)

    def _page(self, index: int, screen: int | None, names: dict[int, str]) -> list:
        """The buttons of a device's own screen: a command may have two, by two names, and
        a place may be empty."""
        out = []
        for place in self.image.places(screen) if screen is not None else ():
            sends = self._sends(place[0]) if place else []
            if place and len(sends) != 1:
                continue             # left out, and noted
            out.append([names[sends[0]], join(place[1])] if place and place[1]
                       and sends[0] >> 8 == index and sends[0] in names else None)
        while out and out[-1] is None:
            out.pop()
        return out

    def _more_than_a_command(self, screen: int) -> list[str]:
        """The buttons and keys of a device's own screen that do something else than send
        one command: On and Off buttons that set its power, a key that sends two."""
        buttons = [join(lines) for _cell, entry, lines in self.image.buttons(screen)
                   if lines and self.image.row(entry) and len(self._sends(entry)) != 1]
        named = [(self.image.keypad.name_of(entry["key_code"]), self._sends(entry))
                 for entry in self.image.screens[screen]["header_entries"]]
        return [tr("the button {name}", name=text) for text in buttons] + [
            trn("the key {key}, which sends {n} commands", len(sends), key=name)
            for name, sends in named if name and len(sends) > 1]

    def _add(self, index: int | None, device: dict, names: dict[int, str]) -> None:
        self.projects.append(device)
        if index is not None:
            self.ids[index] = device["id"]
        self.command.update({command: (device["id"], name) for command, name in names.items()})

    def _without_commands(self, screen: int, lines: list[str]) -> None:
        """A device the Devices list shows and no command belongs to: a console with no
        infrared, which the household switches by hand."""
        label = self.image.title(screen) or join(lines, words=True)
        if not label:
            return
        self.by_screen[screen] = {
            "schema": project_devices.SCHEMA, "id": f"{NATIVE}-screen-{screen}", "label": label,
            "manufacturer": "", "model": "", "type": GENERIC_DEVICE, "commands": [],
            "signals": {},
        }
        self._add(None, self.by_screen[screen], {})

    def _timing(self, index: int, device: dict, signals: list[dict]) -> None:
        """What a device's codes open with and wait after. One sent once, which is what a
        sequence sends, opens with the silence of the delay between devices, and waits the
        delay between keys; one that repeats while its key is held has a pair of its
        own."""
        found = defaultdict(Counter)
        for signal in signals:
            native = signal["native"][NATIVE]
            held = _repeats(signal)
            found["hold_presilence" if held else "inter_device_delay"][
                round(native["entry_us"] / 1000)] += 1
            wait = self.waits.get(native["command_id"])
            if wait is not None:
                found["hold_interkey" if held else "press_interkey"][wait] += 1
        repeating = found.get("hold_presilence")
        if repeating and len(found["inter_device_delay"]) > 1:
            # a code that says nothing to repeat may still open like those that repeat
            del found["inter_device_delay"][repeating.most_common(1)[0][0]]
        for field, values in found.items():
            if values:
                device.setdefault(field, values.most_common(1)[0][0])

    def _key_waits(self) -> dict[int, int]:
        """What each command waits after it where a key or a button sends it alone."""
        image, out = self.image, {}
        for part in (*(context["rows"] for context in image.contexts),
                     *(screen["header_entries"] for screen in image.screens),
                     *(slot["entries"] for screen in image.screens for slot in screen["slots"])):
            for row in part:
                steps = image.row(row) if row["key_code"] & 0x80 else []
                if len(steps) == 1 and steps[0][0] == SEND:
                    out.setdefault(steps[0][1], steps[0][2])
        return out

    def _screen(self, index: int, screen: int | None) -> tuple[dict, dict]:
        """What a device's own screen shows and binds: ``{command: label}``, in order,
        and ``{key: command}``."""
        drawn, bound = {}, {}
        if screen is None:
            return drawn, bound
        for command, text in self._drawn(index, screen):
            drawn.setdefault(command, text)
        for entry in self.image.screens[screen]["header_entries"]:
            name, sends = self.image.keypad.name_of(entry["key_code"]), self._sends(entry)
            if name and len(sends) == 1 and sends[0] >> 8 == index:
                bound.setdefault(name, sends[0])
        return drawn, bound

    def _drawn(self, index: int, screen: int):
        """Each button of a device's screen that sends one of its commands, as
        ``(command, label)``: one shown twice is there twice."""
        for _cell, entry, lines in self.image.buttons(screen):
            sends = self._sends(entry)
            if len(sends) == 1 and sends[0] >> 8 == index and lines:
                yield sends[0], join(lines)

    def _sends(self, entry: dict) -> list[int]:
        return [step[1] for step in self.image.row(entry) if step[0] == SEND]

    @staticmethod
    def _twins(signals: dict, ids: dict[int, str], named: dict[int, str]) -> dict[int, int]:
        """Commands nothing names that send exactly what a named one sends - Logitech
        keeps a record of its own for a power or an input command - each with its twin."""
        first = {}
        for command in named:
            if command in ids:
                first.setdefault(_signature(signals[ids[command]]), command)
        return {command: first[_signature(signals[name])] for command, name in ids.items()
                if command not in named and _signature(signals[name]) in first}

    def _pressed_in_sequences(self, signals: dict, ids: dict[int, str], named: dict[int, str],
                              state: dict) -> dict[int, int]:
        """The copies of repeating commands that say nothing to repeat, each with the
        command it is of. Logitech keeps one for what its activities send in a sequence, and
        so does a build, so a project needs none. One that a key sends alone, or that is
        part of the device's power or inputs, is a command of its own."""
        whole = {}
        for command in sorted(named, key=lambda command: named[command] != "Play"):
            if command in ids and _repeats(signals[ids[command]]):
                whole.setdefault(_press(signals[ids[command]]), command)
        parts = set(_commands_in(state))
        return {command: whole[_press(signals[name])] for command, name in ids.items()
                if command not in named and command not in self.waits and command not in parts
                and not _repeats(signals[name]) and _press(signals[name]) in whole}

    def _names(self, ids, drawn, by_key, state, same, signals, index) -> dict[int, str]:
        """Each command's name: its button's, else its key's on the device's screen, else
        that of the command it is a press-only copy of, else its part in the device's
        power, inputs or states, else the digit it dials, else the key or the button of
        an activity that sends it, else its number. Two never share one."""
        presses = {}
        # one key of many players both plays and pauses: its code is called Play
        for source in (drawn, by_key):
            for command, name in sorted(source.items(), key=lambda item: item[1] != "Play"):
                if command in ids:
                    presses.setdefault(_press(signals[ids[command]]), name)
        copies = {command: presses[_press(signal)] + ("" if _repeats(signal) else " (press)")
                  for command, signal in ((command, signals[name])
                                          for command, name in ids.items())
                  if _press(signal) in presses}
        out: dict[int, str] = {}
        used: set[str] = set()
        for source in (drawn, by_key, copies, _roles(state), self._digits(index),
                       self._activity_names(index), ids):
            for command in source:
                if command in out or command in same or command not in ids:
                    continue
                name, number = source[command], 2
                while name in used:
                    name, number = f"{source[command]} ({number})", number + 1
                out[command] = name
                used.add(name)
        out.update({command: out[twin] for command, twin in same.items()})
        return out

    def _digits(self, index: int) -> dict[int, str]:
        out = {}
        for sender in self.image.number_senders:
            for table in sender["tables"]:
                for digit, atom in enumerate(table):
                    for step in self.image.atom(*atom) if atom else ():
                        if step[0] == SEND and step[1] >> 8 == index:
                            out.setdefault(step[1], f"Number{digit}")
        return out

    def _activity_names(self, index: int) -> dict[int, str]:
        """What the activities call each command: the key whose row sends that one
        command and nothing else, else the label of a button that does."""
        if not hasattr(self, "_called"):
            self._called: dict[int, str] = {}
            for context in self.image.contexts:
                for row in sorted(context["rows"], key=lambda row: row["key_code"]):
                    name, sends = self.image.keypad.name_of(row["key_code"]), self._sends(row)
                    if name and len(sends) == 1:
                        self._called.setdefault(sends[0], name)
            for screen in range(len(self.image.screens)):
                for _cell, entry, lines in self.image.buttons(screen):
                    sends = self._sends(entry)
                    if len(sends) == 1 and lines and not any(
                            step[0] == MODE for step in self.image.row(entry)):
                        self._called.setdefault(sends[0], join(lines))
        return {command: name for command, name in self._called.items()
                if command >> 8 == index}

    def _fields(self, device: dict, state: dict, names: dict[int, str]) -> None:
        """A device's power, inputs and other states in the project's own fields. A step
        that sends a command which could not be read is left out, and noted."""
        missing = []

        def named(commands):
            missing.extend(command for command in commands if command not in names)
            return [names[command] for command in commands if command in names]

        def steps(sequence):
            out = []
            for step in sequence:
                if step[0] == SEND:
                    out += named([step[1]])
                elif step[0] == WAIT:
                    out.append({"delay_ms": step[1]})
                elif step[0] == SET:
                    out.append({"set": step[1], "to": str(step[2] + 1)})
            return out
        power = state.get("power")
        if power:
            if power["on"] == power["off"]:
                fields = [("power_cmd", "on")]
            else:
                fields = [("power_on_cmd", "on"), ("power_off_cmd", "off")]
            for field, which in fields:
                for name in named([power[which]]):
                    device[field] = name
            if power.get("always_on"):
                device["always_on"] = True
            else:
                device["power_delay"] = power["delay_ms"]
            if "off_steps" in power:
                device["power_off_steps"] = named(power["off_steps"])
                if power["off_gap_ms"]:
                    device["power_off_step_delay"] = power["off_gap_ms"]
            if power.get("not_resent"):
                device["power_not_resent"] = power["not_resent"]
            device["press_interkey"] = power["interkey_ms"]
            if "input" in power:
                self.on_input[device["id"]] = power["input"]
            if power["on_steps"] > 1:
                self.notes.append(trn("{device}: turning it on takes {n} commands, and only "
                                      "the first was kept", power["on_steps"],
                                      device=device["label"]))
        inputs = state.get("inputs") or {}
        if "direct" in inputs:
            device["inputs"] = []
            for number, chosen in enumerate(inputs["direct"], start=1):
                entry = [f"Input {number}"]
                if isinstance(chosen, list):
                    entry.append(steps(chosen))
                elif chosen is not None:
                    for name in named([chosen]):
                        entry = [name.removesuffix(" (press)"), name]
                taken = {other[0] for other in device["inputs"]}
                if entry[0] in taken:
                    # two inputs one command selects are told apart by their numbers
                    entry[0] = f"Input {number}"
                if entry[0] in taken:
                    entry[0] = f"Input {number} (2)"
                device["inputs"].append(entry)
            self.on_change[device["id"]] = inputs["on_change"]
            if state.get("input_delay_ms"):
                device["input_delay"] = state["input_delay_ms"]
        elif inputs and inputs["next"] in names:
            device["input_cycle"] = {
                "next": names[inputs["next"]],
                "delay_ms": state.get("input_delay_ms", 0),
                "values": [f"Input {value + 1}" for value in range(inputs["count"])]}
            if inputs.get("previous") in names:
                device["input_cycle"]["previous"] = names[inputs["previous"]]
            for part in ("start", "finish"):
                if inputs.get(part):
                    device["input_cycle"][part] = named(inputs[part])
        control = []
        for other in state.get("control") or []:
            entry = {"id": other["id"],
                     "values": [str(value + 1) for value in range(other["count"])]}
            if other.get("select"):
                entry["select"] = {str(value + 1): {
                    "steps": steps(sequence),
                    **({"on_change": True} if value in other["on_change"] else {})}
                    for value, sequence in other["select"].items()}
            for part in ("start", "next", "finish"):
                if other.get(part):
                    entry[part] = steps(other[part])
            comes_on = ((power or {}).get("comes_on") or {}).get(other["id"])
            if comes_on is not None:
                entry["after_power_on"] = str(comes_on + 1)
            control.append(entry)
        if control:
            device["control_states"] = control
        if missing:
            self.notes.append(backend_notes.unread_steps(device["label"], len(missing)))
        for name in state.get("unread") or ():
            self.notes.append(tr("{device}: how its {state} state changes was not "
                                 "understood, and was left out", device=device["label"],
                                 state=name))

    def _layouts(self, device: dict, index: int, screen: int | None,
                 names: dict[int, str]) -> None:
        """An 880 Pro device's own Sound and Picture screens (activity_layouts)."""
        if self.image.keypad.by_name(SOUND[1]) is None:
            return
        opened = layout_screens(self.image, screen)
        device["layouts"] = list(opened)
        device["layout_buttons"] = {
            kind: [[button, names[command]] for command, button in self._drawn(index, own)
                   if command in names]
            for kind, own in opened.items()}


def _roles(state: dict) -> dict[int, str]:
    """The parts commands play in their device's power, inputs and other states."""
    out = {}
    power = state.get("power")
    if power:
        if power["on"] == power["off"]:
            out[power["on"]] = "PowerToggle"
        else:
            out[power["on"]], out[power["off"]] = "PowerOn", "PowerOff"
        for command in power.get("off_steps") or ():
            out.setdefault(command, "PowerOff")
    inputs = state.get("inputs") or {}
    if "next" in inputs:
        out.setdefault(inputs["next"], "InputNext")
    for value, command in enumerate(inputs.get("direct") or (), start=1):
        if isinstance(command, int):
            out.setdefault(command, f"Input{value}")
    for other in state.get("control") or ():
        for value, steps in (other.get("select") or {}).items():
            sends = [step[1] for step in steps if step[0] == SEND]
            if len(sends) == 1:
                out.setdefault(sends[0], f"{other['id']}{value + 1}")
        sends = [step[1] for step in other.get("next") or () if step[0] == SEND]
        if len(sends) == 1:
            out.setdefault(sends[0], f"{other['id']}Next")
    return out


def layout_screens(image: Image, screen: int | None) -> dict[str, int]:
    """The Sound and Picture screens a screen's two keys open, by kind: an 880 Pro's."""
    out = {}
    for kind, key in (SOUND, PICTURE):
        code = image.keypad.by_name(key)
        for entry in image.screens[screen]["header_entries"] if screen is not None else ():
            if entry["key_code"] == code and image.shown_by(entry) is not None:
                out[kind] = image.shown_by(entry)
    return out


# --- activities


class Activities:
    """The configuration's activities, over the devices as the project has them."""

    def __init__(self, devices: Devices, logos: Path | None = None):
        self.image, self.source = devices.image, devices
        self.notes: list[str] = []
        self.left_out: Counter = Counter()
        # where favourites' logos are saved, as the PNGs a project names
        self.logos, self.lost_logos = logos, 0
        self.projects = {device["id"]: device for device in devices.projects}
        self.contexts = {context["ordinal"]: context for context in self.image.contexts}
        self.state = self.image.activity
        # as help_inputs reads them: devices by index, and their variables
        self.variables = devices.variables
        self.devices = {index: self.projects[own] for index, own in devices.ids.items()}
        self.found: list[dict] = []

    def read(self) -> list[dict]:
        help_states.apply(self)
        help_inputs.apply(self.devices, help_inputs.read(
            self, enter=activity_index.ENTER, help_key=self.image.keypad.by_name("Help"),
            entered=ENTERED, answers=self.image.keypad.answers,
            questions=help_inputs.questions(
                catalogue.LOCALE_DIR, INPUT_QUESTIONS, GERMAN_QUESTIONS)))
        rows = self.menu_rows()
        out = self.found = [self.activity(ordinal, rows.get(ordinal))
                            for ordinal in self.starts()]
        if self.lost_logos:
            self.notes.append(backend_notes.without_logos(self.lost_logos))
        if self.left_out:
            self.notes.append(backend_notes.cannot_edit(self.left_out))
        return out

    def hooks(self, context: dict) -> dict[int, list[tuple]]:
        """What each of a context's keys and events does, by key code."""
        return {row["key_code"]: self.image.row(row) for row in context["rows"]}

    def menu_rows(self) -> dict[int, str]:
        """Each activity's row in the Activities menu, by its context, in menu order."""
        out: dict[int, str] = {}
        for screen in range(len(self.image.screens)):
            for _cell, entry, lines in self.image.buttons(screen):
                opened = [step[1] for step in self.image.row(entry) if step[0] == CONTEXT]
                if opened and lines:
                    out.setdefault(opened[0], join(lines, words=True))
        return out

    def starts(self) -> list[int]:
        """The contexts that start an activity - their entry writes which one runs - in
        the menu's order, then any it does not list."""
        if self.state is None:
            return []
        found = {}
        for ordinal, context in self.contexts.items():
            for step in self.hooks(context).get(activity_index.ENTER, []):
                if step[0] == WRITE and step[1] == self.state:
                    found[ordinal] = step[2]
        listed = [ordinal for ordinal in self.menu_rows() if ordinal in found]
        return listed + sorted((ordinal for ordinal in found if ordinal not in listed),
                               key=found.get)

    def home(self, ordinal: int, enter: list[tuple]) -> int | None:
        """The screen an activity settles on: the last its entry shows. With the Remote
        Assistant on that is one of its notes, by how often it was seen, and each note's
        one button leads on: to the next note, and from the last to the activity."""
        shown = [step[1] for step in enter if step[0] == MODE
                 and 0 <= step[1] < len(self.image.screens)]
        if shown and self.image.buttons(shown[-1]) and self._after_note(shown[-1]) is None:
            return shown[-1]
        entry = next(row for row in self.contexts[ordinal]["rows"]
                     if row["key_code"] == activity_index.ENTER)
        opened = self.image.screens_shown(entry)
        if not opened:
            return None
        for screen in opened:
            path = [screen]
            while len(path) <= MOST_NOTES and (after := self._after_note(path[-1])) is not None:
                path.append(after)
            if 1 < len(path) <= MOST_NOTES:
                return path[-1]
        # an 890 shows it only once a test has told whether a note comes first
        return opened[-1]

    def _after_note(self, screen: int) -> int | None:
        """Where the one button of an assistant's note leads, bottom right on its page;
        None for any other screen."""
        buttons = self.image.buttons(screen)
        if len(buttons) != 1 or buttons[0][0] != len(self.image.keypad.cells) - 1:
            return None
        return self.image.shown_by(buttons[0][1])

    def activity(self, ordinal: int, label: str | None) -> dict:
        hooks = self.hooks(self.contexts[ordinal])
        enter = hooks.get(activity_index.ENTER, [])
        home = self.home(ordinal, enter)
        title = self.image.title(home) if home is not None else None
        # the title has the whole name, which a menu row breaks over two short lines
        if title and not title.endswith(CUT) or not label:
            label = title or f"Activity {ordinal}"
        on, off, inputs, steps = [], set(), [], []
        for step in enter:
            if step[0] in (SEND, WAIT):
                steps.append(step)
            elif step[0] == WRITE and step[1] in self.variables:
                device, kind = self.variables[step[1]]
                if kind == "power" and device in self.source.ids:
                    if step[2]:
                        on.append(self.source.ids[device])
                    else:
                        off.add(self.source.ids[device])
                elif kind == "input":
                    inputs += self._input(device, step[2])
                else:
                    steps.append(step)
        on = list(dict.fromkeys(on))
        used, rest = self._used(ordinal)
        powered = {self.source.ids[device] for device, kind in self.variables.values()
                   if kind == "power" and device in self.source.ids}
        for place, device in enumerate(used[:rest]):
            # one it uses and cannot switch on, which Help asks the owner to see to
            if device not in powered and device not in on:
                on.insert(place, device)
        leave = [device for device in self.projects
                 if device in powered and device not in on and device not in off]
        out = {"id": str(ordinal), "label": label, "type": GENERIC_ACTIVITY,
               "power_on_devices": on,
               **({"power_leave_devices": leave} if leave else {}),
               "enter": inputs + self.macro(steps),
               "leave": self.macro([step for step in hooks.get(activity_index.LEAVE, [])
                                    if step[0] in (SEND, WAIT, WRITE)])}
        bound = self._bound(hooks)
        out.update(self._roles(bound, used))
        out["display"] = inputs[0][1] if inputs else out["control"]
        if home is not None:
            out["soft_buttons"] = self._buttons(home)
            if self.image.keypad.by_name(SOUND[1]) is not None:
                stored = self._layouts(out, home, bound)
                if stored:
                    out["layouts"] = stored
        else:
            out["soft_buttons"] = []
        out.update(self._favourites(hooks, home, out))
        return out

    def _used(self, ordinal: int) -> tuple[list[str], int]:
        """An activity's Devices list, and how many of it the activity uses: the one it
        plays through first, then its others, then the rest in the order of Off's list."""
        listed = self._listed(self.contexts[ordinal])
        place = {device: number for number, device in enumerate(self._listed(self.image.off))}
        rest = len(listed)
        while rest and (rest == len(listed) or place.get(listed[rest - 1], -1)
                        < place.get(listed[rest], -1)):
            rest -= 1
        return listed, rest

    def _listed(self, context: dict | None) -> list[str]:
        """The devices in the list a context's Devices key opens."""
        screen = next((self.image.shown_by(row) for row in (context or {}).get("rows", ())
                       if row["key_code"] == self.image.keypad.by_name("Device")), None)
        opened = [self.source.by_screen.get(self.image.shown_by(entry))
                  for _cell, entry, _lines in self.image.buttons(screen)] \
            if screen is not None else []
        return [device["id"] for device in opened if device is not None]

    # --- steps

    def _input(self, device: int, value: int) -> list[list]:
        """A write to a device's input as an input step, when its inputs were read."""
        project = self.devices.get(device) or {}
        named = [entry[0] for entry in project.get("inputs") or ()] \
            or (project.get("input_cycle") or {}).get("values") or []
        return [["input", project["id"], named[value]]] if 0 <= value < len(named) else []

    def _state(self, device: int, name: str, value: int) -> list[list]:
        """A write to another of a device's states, which Logitech's software adds where
        one is set beside the input."""
        project = self.devices.get(device) or {}
        state = next((state for state in project.get("control_states") or ()
                      if state["id"] == name), None)
        if state is None or not 0 <= value < len(state["values"]):
            self.left_out[tr("a change of a state that could not be read")] += 1
            return []
        return [["state", project["id"], name, state["values"][value]]]

    def macro(self, steps: list[tuple]) -> list[list]:
        """Sends, waits and inputs as a project's macro steps; what a macro cannot say is
        counted."""
        out = []
        for step in steps:
            if step[0] == SEND:
                if step[1] not in self.source.command:
                    self.left_out[tr("a command that could not be read")] += 1
                    continue
                device, name = self.source.command[step[1]]
                out.append(["command", device, name])
            elif step[0] == WAIT:
                if step[1] not in self.source.ids:
                    self.left_out[tr("a wait for no device")] += 1
                elif out and out[-1][:2] == ["delay", self.source.ids[step[1]]]:
                    out[-1][2] += step[2]
                else:
                    out.append(["delay", self.source.ids[step[1]], step[2]])
            elif step[0] == WRITE and step[1] in self.variables:
                device, kind = self.variables[step[1]]
                if kind == "input":
                    out += self._input(device, step[2])
                elif kind != "power":
                    out += self._state(device, kind.partition(":")[2], step[2])
        return one_step_per_pause(out)

    # --- keys

    def _bound(self, hooks: dict[int, list[tuple]]) -> dict[str, list[list]]:
        """What each key an activity binds sends, by key name."""
        out = {}
        for code, steps in hooks.items():
            name = self.image.keypad.name_of(code)
            if name and name not in keys.FLOW:
                macro = self.macro(steps)
                if macro:
                    out[name] = macro
        return out

    def _roles(self, bound: dict[str, list[list]], used: list[str]) -> dict:
        """The activity's volume and control devices, and the keys those do not route by
        themselves. With none but the volume keys bound, the control device is the first
        of those it uses."""
        sends = {name: macro[0][1] for name, macro in bound.items() if _plain(macro)}
        volume = next((sends[name] for name in VOLUME_KEYS if name in sends), None)
        others = [device for name, device in sends.items() if name not in VOLUME_KEYS]
        control = Counter(others).most_common(1)[0][0] if others else (
            next(iter(used), None) or volume)
        routed = project_devices.default_keys(
            list(self.projects.values()), volume=volume, control=control, bound=sorted(bound))
        macros = {name: macro for name, macro in bound.items()
                  if not _plain(macro) or tuple(routed.get(name) or ()) != tuple(macro[0][1:])}
        return {"control": control, "volume": volume, "display": control,
                "bound_keys": sorted(bound), **({"hard_macros": macros} if macros else {})}

    # --- screens

    def _buttons(self, screen: int) -> list:
        """A screen's buttons, page by page: a command under its label, or the macro it
        runs; None for a place left empty."""
        out: list = []
        for place in self.image.places(screen):
            entry, lines = place or (None, [])
            steps = self.image.row(entry) if entry else []
            macro = [] if any(step[0] in (MODE, CONTEXT) for step in steps) \
                else self.macro(steps)
            if not macro:
                out.append(None)
                continue
            text = join(lines) or macro[0][2]
            out.append([text, *macro[0][1:]] if _plain(macro)
                       else {"label": text, "macro": macro})
        while out and out[-1] is None:
            out.pop()
        return out

    def _layouts(self, activity: dict, home: int, bound: dict[str, list[list]]) -> dict:
        """An 880 Pro activity's Sound and Picture screens, where they are not what the
        activity's devices give it anyway (activity_layouts)."""
        opened = layout_screens(self.image, home)
        devices = list(self.projects.values())
        stored: dict[str, dict] = {}
        for kind in ("picture", "sound"):
            default = activity_layouts.default_device(activity, kind, devices)
            if kind not in opened:
                if default is not None:
                    stored[kind] = {"device": None}
                continue
            seen = self._bound({entry["key_code"]: self.image.row(entry) for entry in
                                self.image.screens[opened[kind]]["header_entries"]})
            buttons = self._buttons(opened[kind])
            sent = Counter(step[1] for macro in seen.values() for step in macro
                           if step[0] == "command")
            device = sent.most_common(1)[0][0] if sent else default
            entry = {} if device == default else {"device": device}
            given = dict(activity, layouts={**stored, kind: entry})
            base = activity_layouts.default_keys(
                given, kind, self.projects.get(device), devices)
            macros = {key: macro for key, macro in seen.items()
                      if macro != base.get(key, bound.get(key))}
            macros.update({key: [] for key in base if key not in seen})
            if macros:
                entry["hard_macros"] = macros
            if not activity_layouts.same_buttons(
                    buttons, activity_layouts.default_buttons(kind, self.projects.get(device))):
                entry["soft_buttons"] = buttons
            if entry:
                stored[kind] = entry
        return stored

    def _favourites_screen(self, hooks: dict[int, list[tuple]], home: int | None) -> list:
        """The screen of an activity's favourites: what the Media key opens, or on a remote
        without one a button of the activity's own screen that has a button back."""
        media = self.image.keypad.by_name("Media")
        if media is not None:
            return [step[1] for step in hooks.get(media, [])
                    if step[0] == MODE and 0 <= step[1] < len(self.image.screens)]
        if home is None:
            return []
        shown = [self.image.shown_by(entry) for _cell, entry, _lines in self.image.buttons(home)]
        return [screen for screen in shown if screen is not None and any(
            self.image.shown_by(entry) == home
            for _cell, entry, _lines in self.image.buttons(screen))]

    def _favourites(self, hooks: dict[int, list[tuple]], home: int | None,
                    activity: dict) -> dict:
        """The favourite channels: a channel when a button dials one, else the command or
        the macro it runs."""
        opened = self._favourites_screen(hooks, home)
        if not opened:
            return {}
        out, confirm, dialled = [], None, None
        for slot, (cell, entry, lines) in (
                (slot, button) for slot in self.image.screens[opened[-1]]["slots"]
                for button in self.image.page_buttons(slot)):
            macro = self.macro(self.image.row(entry))
            if not macro:
                continue
            text, channel = join(lines, words=True), self._channel(macro)
            if channel and channel[1] in (None, confirm or channel[1]):
                confirm, dialled = confirm or channel[1], dialled or macro[0][1]
                favourite = [text or f"Channel {channel[0]}", "channel", channel[0]]
                self._interkey(macro)
            elif _plain(macro):
                favourite = [text or macro[0][2], "command", macro[0][1:]]
            else:
                favourite = [text or f"Favourite {len(out) + 1}", "macro", macro]
            logo = None if text else self.image.logo(slot, cell)
            saved = save_picture(self.logos, favourite[0], logo) if logo else None
            self.lost_logos += logo is not None and saved is None
            out.append([*favourite, saved])
        result: dict = {"image_buttons": out} if out else {}
        if confirm:
            result["channel_confirm"] = confirm
        # favourites are dialled on the control device
        if dialled and not activity.get("control"):
            result["control"] = dialled
        return result

    def _channel(self, macro: list[list]) -> tuple[str, str | None] | None:
        """The number a macro dials on one device, and the command that confirms it; None
        for a macro that does anything else."""
        digits, confirm = "", None
        if len({step[1] for step in macro}) != 1:
            return None
        for step in macro:
            if step[0] == "delay":
                continue
            digit = self._digit(step[1], step[2]) if step[0] == "command" else None
            if digit is not None and confirm is None:
                digits += digit
            elif digits and confirm is None and step[0] == "command":
                confirm = step[2]
            else:
                return None
        return (digits, confirm) if digits else None

    def _digit(self, device: str, name: str) -> str | None:
        """The digit a command dials: what a number sender sends it for, or its key's or
        its own name."""
        if not hasattr(self, "_dialled"):
            self._dialled = {}
            for index in self.source.ids:
                for command, key in self.source._digits(index).items():
                    if command in self.source.command:
                        self._dialled.setdefault(self.source.command[command], key)
        name = self._dialled.get((device, name), name).removesuffix(" (press)")
        if name in DIGIT_KEYS or re.fullmatch(r"[0-9.-]", name):
            return DIGIT_KEYS.get(name, name)
        row = next((row for row in self.projects[device]["commands"] if row[0] == name), None)
        return next((DIGIT_KEYS[key] for key in (row and row[4]) or () if key in DIGIT_KEYS),
                    None)

    def _interkey(self, macro: list[list]) -> None:
        """The wait between a channel's digits, as its device's own field."""
        for step in macro:
            if step[0] == "delay":
                self.projects[step[1]].setdefault("press_interkey", step[2])
                return


def _plain(macro: list[list]) -> bool:
    """Whether a macro is one command, sent once."""
    return len(macro) == 1 and macro[0][0] == "command" and len(macro[0]) == 3
