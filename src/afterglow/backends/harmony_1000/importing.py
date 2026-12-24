"""Read a Harmony 1000 ``Config.EzHex`` back into a portable project.

The jar is a whole configuration of serialised toolkit objects (configuration.md). This
reads what it does, not how it was written: a device from its command page and its power
and input state variables, a command's waveform from its ``SsIr.bin`` sequence, an
activity from the object its tile starts. Logitech kept command names on its servers, so
only the names a configuration still shows are recovered - a key's command by the key, an
input's by the Help step that sets it, a button's by its words or by what its picture
shows - and the rest are numbered in order, so a build read back has the same names.
What cannot be recovered is noted, not guessed. A build is then made fresh on the scaffold
(generate.py), as every Afterglow import is.

Format reference: docs/harmony_1000/configuration.md, docs/harmony_1000/importing.md
"""
from __future__ import annotations

import re

from ...i18n import tr, trn
from ... import backend_notes, ir_signal, project_devices
from ...pauses import one_step_per_pause
from . import activity_screens, catalogue, config, generate, jser
from . import model as M
from . import ssir_sequence
from .devices import KEY_EVENTS, PRESS_INTERKEY_DEFAULT, VOLUME_KEYS

PROVENANCE = {"kind": "imported-config", "backend": "harmony-1000"}
SLOT_OF_EVENT = {event: slot for slot, event in KEY_EVENTS.items()}
KEY_SLOTS = tuple(SLOT_OF_EVENT.values())
TYPE_OF_ICON = {icon: kinds[0] for icon, kinds in generate.DEVICE_ICONS.items()}
TYPE_OF_ICON["Satellite"] = "Satellite"        # what a type without a picture is drawn as
ANY = generate.ANY
DIGITS = tuple("0123456789")
# device types an activity is watched on, for its display role
DISPLAY_TYPES = generate.DEVICE_ICONS["Television"]
# the delay, in tenths, every press is followed by (devices._steps adds it back)
TENTHS_AFTER_PRESS = 1
# the silence a key's code starts with, in ms; one the remote sends by itself has more
KEY_SILENCE = 50


def _in_order(value, names) -> list:
    """The actions named ``names`` an action runs, in the order it runs them, a repeated
    one as often as it runs. A press repeated is the same object twice in the stream, so
    this follows the actions in order rather than visiting each object once (model.walk),
    which would drop the repeat and reverse the order. It stops at a state variable or an
    activity, whose actions are their own."""
    out = []
    path: set = set()

    def follow(found):
        if not isinstance(found, (jser.JObject, jser.JArray)) or id(found) in path:
            return
        if isinstance(found, jser.JObject):
            if M.is_a(found, "state.StateVariable") or M.is_a(found, "base.Activity"):
                return
            if M.is_a(found, "action.Action") and M.action(found).name in names:
                out.append(M.action(found))
                return
        path.add(id(found))
        for part in M.children(found):
            follow(part)
        path.discard(id(found))
    if value is not None:
        follow(value)
    return out


class Press(int):
    """A command's sequence number, sent as if its key were held for ``held`` ms."""

    def __new__(cls, seq: int, held: int):
        out = super().__new__(cls, seq)
        out.held = held
        return out


def _pulses(sequence, variant: int = 0) -> tuple[int, tuple, tuple]:
    """(ms of silence before it, the press's pulses, the pulses repeated while it is
    held) of one of a sequence's variants."""
    stored = sequence.variants[variant]
    segments = stored.segments()
    first = list(segments[0]) if segments else []
    silence = 0
    while first and first[0] < 0:
        silence -= first.pop(0)
    held = stored.shared_repeat
    if held is None and stored.repeat_at is not None:
        held = stored.words[stored.repeat_at:]
    again = ssir_sequence.Variant(tuple(held), None).segments() if held else []
    return silence // 1000, tuple(first), tuple(p for segment in again for p in segment)


def _played(sequence) -> tuple[int, tuple, tuple]:
    return _pulses(sequence) if sequence.variants else (0, (), ())


def _times(pulses: tuple, press: tuple, repeat: tuple) -> int:
    """How many times ``pulses`` go on, after ``press``, with what it repeats (itself,
    where it repeats nothing); 0 when they are something else."""
    repeat = repeat or press
    rest = pulses[len(press):]
    if not press or not rest or pulses[:len(press)] != press or len(rest) % len(repeat):
        return 0
    times = len(rest) // len(repeat)
    return times if rest == repeat * times else 0


def _held_ms(press: tuple, repeat: tuple, times: int) -> int:
    """The time a held command was asked for: the most whole tenths of a second its
    repeats were needed for."""
    lasts = sum(map(abs, press)) + times * sum(map(abs, repeat))
    least = lasts - sum(map(abs, repeat))
    tenths = lasts // 100_000 * 100
    return tenths if tenths * 1000 > least else lasts // 1000


def _settle(steps) -> int:
    """The tenths of a second waited after the last press of ``steps`` [(kind, n)], less
    the tenth every press is followed by."""
    waits = []
    for kind, n in reversed(steps):
        if kind == "send":
            break
        waits.append(n)
    waits.reverse()
    if waits and waits[0] == TENTHS_AFTER_PRESS and any(k == "send" for k, _n in steps):
        waits = waits[1:]
    return sum(waits)


def _menu_changes(value) -> list:
    out = []
    for found in M.walk(value):
        if M.is_a(found, "action.Action"):
            act = M.action(found)
            if act.name == "Menu.changeMenu" and act.operands and isinstance(act.operands[0], str):
                out.append(act.operands[0])
    return out


def _modes(value) -> list:
    """The activity objects an action starts (Processor.setMode / Processor.setCurrentMode)."""
    out = []
    for found in M.walk(value):
        if M.is_a(found, "action.Action"):
            act = M.action(found)
            if act.name in ("Processor.setMode", "Processor.setCurrentMode") and act.operands:
                out.append(act.operands[0])
    return out


def _text(item):
    for found in M.walk(item):
        if found.classname.endswith("FontRenderImp"):
            said = found.data[0].values.get("m_wholeText")
            if said:
                return str(said)
    return None


def _image_stems(item, images) -> list:
    """The file stems of the pictures an item draws, in order."""
    out = []
    for found in M.walk(item):
        if found.classname.endswith("ImageFactoryImage") and found.external \
                and found.external[0][:1] == b"\x01":
            idx = int.from_bytes(found.external[0][1:5], "big")
            if idx < len(images.items):
                out.append(str(images.items[idx]).rsplit("/", 1)[-1].rsplit(".", 1)[0])
    return out


def _page_items(menu) -> list:
    out = list(generate.items_of(menu.external[7]))
    for page in generate.pages(menu):
        out += generate.items_of(page.external[5])
    return out


def _transitions(state) -> dict:
    """{(from, to): action} of a state variable, from its ``name::from::to`` keys."""
    mapping = state.data[0].values.get("m_transitions")
    out = {}
    annotation = mapping.data[0].annotation if (mapping is not None and mapping.data
                                                and mapping.data[0].annotation) else None
    if not annotation:
        return out
    items = annotation[1:]
    for key, action in zip(items[0::2], items[1::2]):
        if not isinstance(key, str):
            continue
        parts = key.rsplit("::", 2)
        if len(parts) == 3:
            try:
                out[(int(parts[1]), int(parts[2]))] = action
            except ValueError:
                pass
    return out


def _plain(text: str) -> str:
    """Words as a screen shows them, line breaks and spacing aside."""
    return " ".join(text.replace("\\n", " ").split())


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.casefold()).strip("-") or "device"


class Reader:
    def __init__(self, data: bytes, logos=None):
        """``logos``: the folder favourites' pictures are saved to, None to leave them."""
        self.logos = logos
        self.config = config.read(data)
        self.context = self.config.user_configuration()
        self.menus = {name: self.config.menu(name) for name in self.config.menus()}
        self.states = {M.state_name(s): s for s in
                       self.context.values()["m_states"].items}
        self.sequences = ssir_sequence.parse(self.config.get("data/SsIr.bin"))
        self._commands, self._singles, self._digits = self._collect_commands()
        self.images = self.context.values()["m_imageStrings"].values()["m_fileNames"]
        self.notes: list[str] = []
        self._waits: dict = {}
        self._screens = {str(_text(tile) or "Activity"): self._activity_screens(tile)
                         for tile, _mode in self._activity_modes()}
        self._input_names = self._collect_input_names()
        self._inputs_asked = self._collect_inputs_asked()
        self._key_sends = self._collect_key_sends()
        self._activity_sends = self._collect_activity_sends()
        self.devices = self._read_devices()
        self._by_index = {d["index"]: d for d in self.devices}

    # -- what an action sends --
    def _ir_steps(self, value) -> list:
        """[("send", device, sequence) | ("delay", device, tenths)] of an action, in order:
        each press as the command it sends (`_commands`)."""
        out = []
        for act in _in_order(value, ("Infrared.send", "Infrared.delay")):
            index, n = (M.integer_value(operand) for operand in act.operands[:2])
            if act.name == "Infrared.send":
                out.append(("send", index, self._commands.get((index, n), n)))
            else:
                out.append(("delay", index, n))
        return out

    def _sends(self, value) -> list:
        """[(device index, sequence)] of every IR press an action makes, in order."""
        return [(device, seq) for kind, device, seq in self._ir_steps(value)
                if kind == "send"]

    def _key_actions(self, mode) -> dict:
        """{key: action} of the keys an activity binds; of two for one key, the first that
        sends something."""
        out: dict = {}
        if not M.is_a(mode, "base.Activity"):
            return out
        for binding in M.binding_list(mode.external[3]):
            event, action = M.binding(binding)
            slot = SLOT_OF_EVENT.get(M.event(event)[0])
            if slot and (slot not in out
                         or (self._sends(action) and not self._sends(out[slot]))):
                out[slot] = action
        return out

    def _key_bindings(self, mode) -> dict:
        """{key: [(device index, sequence), ...]} for the keys an activity binds to IR."""
        return {slot: plays for slot, action in self._key_actions(mode).items()
                if (plays := self._sends(action))}

    def _sent_by_itself(self) -> set:
        """{(device index, sequence)} the remote sends for a state or an activity."""
        actions = [action for state in self.states.values()
                   for action in _transitions(state).values()]
        actions += [part for _tile, mode in self._activity_modes()
                    if M.is_a(mode, "base.Activity") for part in mode.external[:3]]
        return {tuple(M.integer_value(operand) for operand in act.operands[:2])
                for action in actions for act in _in_order(action, ("Infrared.send",))}

    def _collect_commands(self) -> tuple[dict, dict, dict]:
        """({(device index, sequence): the sequence of its command}, {device index:
        {command: ms of silence}} of the commands sent once, {device index: [command]} of
        the ten a device tuned by number has stored so and nothing sends: its digits).

        A command the remote sends by itself has a second sequence, sent once and not
        repeated, after a longer silence (devices.Device.once): it is the first sequence
        of the device with the same code, which a key plays. One held for a time inside a
        macro is that code and then what it repeats, a number of times over: a `Press`
        that knows how long. A sequence of a code no other has is a command itself."""
        commands, singles, digits = {}, {}, {}
        sent = self._sent_by_itself()
        for index, row in enumerate(self.sequences):
            played = [_played(sequence) for sequence in row]
            unsent = []
            for seq, (silence, press, repeat) in enumerate(played):
                if repeat or not press or silence <= KEY_SILENCE:
                    continue
                found = next(((at, 0) for at, (lead, code, again) in enumerate(played)
                              if at != seq and code == press and (again or lead < silence)),
                             None) or next(
                    ((at, times) for at, (_lead, code, again) in enumerate(played)
                     if at != seq and (times := _times(press, code, again))), None)
                at, times = found or (seq, 0)
                if not times and (index, seq) not in sent:
                    unsent.append(at)
                if found is None:
                    singles.setdefault(index, {})[seq] = silence
                    continue
                if times:
                    _lead, code, again = played[at]
                    commands[index, seq] = Press(at, _held_ms(code, again or code, times))
                else:
                    commands[index, seq] = at
                    singles.setdefault(index, {})[at] = silence
            if len(unsent) == len(DIGITS):
                digits[index] = unsent
        return commands, singles, digits

    # -- the whole project --
    def project(self) -> dict:
        out = {"devices": [d["spec"] for d in self.devices],
               "activities": self._read_activities(),
               "settings": self._settings()}
        off, order = self._off_devices(), self._off_order()
        if off:
            # in the order they are switched off, which a build numbers and writes them in
            out["power_off_all"] = sorted(off, key=lambda did: (
                order.index(did) if did in order else len(order), off.index(did)))
        if order:
            out["power_off_order"] = order
        return out

    def _settings(self) -> dict:
        out = {"remote": "harmony-1000"}
        skin = self.config.manifest().get("Skin")
        if skin and skin.isdigit():
            out["skin"] = int(skin)
        background = self._own_background(self.menus.get(generate.LIST_SCREEN))
        if background:
            out["background_picture"] = background
        slides = []
        while (menu := self.menus.get(f"SlideShow_Docked{len(slides)}")) is not None:
            slides.append(self._own_background(menu, f"Slide {len(slides) + 1}"))
        if any(slides):
            out["slideshow_pictures"] = [name for name in slides if name]
        shown = generate.slide_delay(self.menus.get("SlideShow_Docked0"))
        if shown is not None and shown.values()["m_delay"] != generate.SLIDE_MS:
            out["slideshow_seconds"] = max(1, round(shown.values()["m_delay"] / 1000))
        language = self._language()
        if language:
            out["locale"] = language
        return out

    def _own_background(self, menu, name: str = "Background") -> str | None:
        """The owner's picture behind a screen, saved to the logos folder; None where the
        theme's is there."""
        shown = menu.external[6] if menu is not None else None
        if shown is None or shown.external[0][:1] != b"\x01":
            return None
        picture = str(self.images.items[int.from_bytes(shown.external[0][1:5], "big")])
        if picture.startswith("themes/"):
            return None
        saved = self._save_logo(name, picture)
        if saved is None:
            self.notes.append(
                tr("the background picture could not be saved to the logos folder")
                if name == "Background" else
                tr("the slideshow's pictures could not be saved to the logos folder"))
        return saved

    def _language(self) -> str | None:
        """The language the configuration's screens are written in, as the catalogue code
        whose words they show: Logitech's server wrote every screen in its owner's
        language, and the five-language tutorial, carried by every configuration, is left
        out. None when no catalogue's words are there."""
        drawn = set()
        for name, menu in self.menus.items():
            if "_tutorial_" in name:
                continue
            for found in M.walk(menu):
                if found.classname.endswith("FontRenderImp"):
                    text = found.data[0].values.get("m_wholeText")
                    if text is not None and str(text).strip():
                        drawn.add(_plain(str(text)))
        languages = ["en"] + catalogue.translations()
        words = {code: catalogue.load(code) for code in languages}
        scores = {}
        for code in languages:
            score = 0
            for message in catalogue.MESSAGES:
                text = words[code](message.context)
                # only words that tell the languages apart
                if all(words[other](message.context) == text
                       for other in languages if other != code):
                    continue
                # %$ and %# are a device's and an input's name
                pattern = re.compile(".+".join(re.escape(part) for part in
                                               re.split(r"%[$#]", _plain(text))) + "$")
                if any(pattern.match(label) for label in drawn):
                    score += 1
            scores[code] = score
        best = max(languages, key=lambda code: (scores[code], code == "en"))
        return best if scores[best] else None

    # -- devices --
    def _collect_input_names(self) -> dict:
        """{(device label, sequence): input name} from the Help steps that set an input."""
        out = {}
        for name, menu in self.menus.items():
            match = re.search(r"_Synchronize_Step\d+_(.+)_SetInput (.+)\.Main$", name)
            if not match:
                continue
            # by the input's first press: a step re-sends every press of the input, and
            # the later ones (a menu's) may be shared by every input of the device
            sends = self._sends(menu)
            if sends:
                out.setdefault((match.group(1), sends[0][1]), match.group(2))
        return out

    def _collect_inputs_asked(self) -> dict:
        """{(device label, input value): name} from the Help steps again, for an input that
        has no code to know it by: an activity's Help asks about the inputs its start sets,
        a device's in the order the start sets them."""
        out: dict = {}
        for tile, mode in self._activity_modes():
            if not M.is_a(mode, "base.Activity"):
                continue
            prefix, asked = f"{_text(tile) or 'Activity'}_Synchronize_Step", {}
            for name in self.menus:
                match = (re.match(r"(\d+)_(.+)_SetInput (.+)\.Main$", name[len(prefix):])
                         if name.startswith(prefix) else None)
                if match:
                    asked.setdefault(match.group(2), []).append(
                        (int(match.group(1)), match.group(3)))
            for label, names in asked.items():
                state = f"{label.replace(' ', '_')}_Input"
                values = [M.integer_value(act.operands[1])
                          for act in _in_order(mode.external[0], ("State.setValue",))
                          if len(act.operands) > 1 and M.state_name(act.operands[0]) == state]
                if len(values) == len(names):
                    for value, (_step, name) in zip(values, sorted(names)):
                        out.setdefault((label, value), name)
        return out

    def _activity_modes(self) -> list:
        """(tile, activity object) for each tile of the activity list, in order."""
        lister = self.menus.get(generate.LIST_SCREEN)
        out = []
        for item in (_page_items(lister) if lister is not None else []):
            if item.classname.endswith("ButtonImp"):
                modes = _modes(item.data[0].values.get("m_action"))
                if modes:
                    out.append((item, modes[0]))
        return out

    def _collect_key_sends(self) -> dict:
        """{device index: {sequence: key}} for what the activities' keys send. A key an
        activity binds by itself - a television's page keys on its Watch TV - may send a
        command no device page shows; it is a command of that device all the same, named
        by the key, as a device page's keys name theirs."""
        out: dict = {}
        for _tile, mode in self._activity_modes():
            for slot, plays in self._key_bindings(mode).items():
                for index, seq in plays:
                    out.setdefault(index, {}).setdefault(seq, slot)
        return out

    def _collect_activity_sends(self) -> dict:
        """{device index: {sequence: words}} an activity presses by itself: its start and
        leave (a DVD's Play once it is on, its Stop when the activity ends), a sequence of
        its own, often the same code as a command of the device's page; and the buttons of
        its screen, which may send what no device page shows. ``words`` are those of the
        button that sends it and nothing else, None without one."""
        out: dict = {}
        for tile, mode in self._activity_modes():
            if not M.is_a(mode, "base.Activity"):
                continue
            for part in mode.external[:2]:
                for index, seq in self._sends(part):
                    out.setdefault(index, {}).setdefault(seq, None)
            _start, groups = self._screens[str(_text(tile) or "Activity")]
            for found in (found for group in groups.values() for found in group):
                text, plays = found.words, self._sends(found.action)
                for index, seq in plays:
                    known = out.setdefault(index, {})
                    known[seq] = known.get(seq) or (text if len(plays) == 1 else None)
        return out

    def _activity_screens(self, tile) -> tuple:
        """What an activity's screens hold (activity_screens.read)."""
        menu = self.menus.get(f"{_text(tile) or 'Activity'}_Default")
        if menu is None:
            return None, {}
        return activity_screens.read(menu, self._picture, _text)

    def _picture(self, item, field: str = "m_BackgroundImage") -> str | None:
        """The name of the picture an item is drawn on, or has as its icon."""
        value = item.values().get(field)
        if not isinstance(value, jser.JObject) or not value.external \
                or value.external[0][:1] != b"\x01":
            return None
        index = int.from_bytes(value.external[0][1:5], "big")
        return str(self.images.items[index]) if index < len(self.images.items) else None

    def _read_devices(self) -> list:
        out = []
        for name, menu in self.menus.items():
            if name.startswith("Device_") and name.endswith("_default"):
                out.append(self._device(name[len("Device_"):-len("_default")], menu))
        # in the order of the account's own device list (all devices, as Off's Devices key
        # shows them); a device it does not show after, by its place in the IR store
        listed = self._listed_devices()
        out.sort(key=lambda d: (listed.index(d["label"]) if d["label"] in listed
                                else len(listed), d["index"]))
        return out

    def _listed_devices(self) -> list:
        menu = self.menus.get("SelectDevice_DummyDefaultLocation")
        if menu is None:
            return []
        return [text for item in _page_items(menu)
                if item.classname.endswith("ButtonImp") and (text := _text(item))]

    def _off_devices(self) -> list:
        """The device ids Off switches off: every power state its start sets to 0. A
        device left off the list stays on, so the list is said even when it is whole."""
        off = next((v for v in M.walk(self.context) if M.is_a(v, "base.Activity")), None)
        return self._power_set(off.external[0] if off is not None else None)[1]

    def _off_order(self) -> list:
        """The device ids in the order the remote sends their codes when several go at once,
        Off's first device first. Its firmware goes round the devices by their number in
        SsIr.bin, and Off's list or Help may have them in another order."""
        off = self._off_devices()
        numbers = {d["spec"]["id"]: d["index"] for d in self.devices}
        first = numbers.get(off[0], 0) if off else 0
        return sorted(numbers, key=lambda did: (numbers[did] < first, numbers[did]))

    def _device(self, label: str, menu) -> dict:
        sends = self._sends(menu)
        index = sends[0][0] if sends else None
        labels = {}
        for item in _page_items(menu):
            if not item.classname.endswith("ButtonImp"):
                continue
            plays = self._sends(item.data[0].values.get("m_action"))
            text = _text(item)
            if plays and text and plays[0][0] == index:
                labels.setdefault(plays[0][1], text)
        var = label.replace(" ", "_")
        power = self._power(var, index)
        inputs = self._device_inputs(var, index)
        slots = self._slots(menu, index)
        slot_of_seq = {seq: slot for slot, seq in slots.items()}
        names: dict = {}
        numbered: list = []        # those with no name to be had, in the order stored
        # a press several inputs make (a menu's Select) is named as a command, not after
        # the one input it happens to start
        shared: dict = {}
        for _v, steps in inputs:
            for seq in set(self._presses(steps)):
                shared[seq] = shared.get(seq, 0) + 1

        def name_of(seq):
            if seq in names:
                return names[seq]
            if seq in tenth:
                name = tenth[seq]
            elif seq in alias:
                name = name_of(alias[seq])
            elif seq in labels:
                # the words on its button are the command's own name, or its owner's for
                # it: Logitech's pages show a key's command only where they differ ("Back"
                # on the previous channel key)
                name = labels[seq]
            elif seq in slot_of_seq:
                name = slot_of_seq[seq]
            elif power and power.get("on") and seq == power["on"][0]:
                name = "PowerOn"
            elif power and power.get("off") and seq == power["off"][0]:
                name = "PowerOff"
            elif power and power.get("toggle") and seq == power["toggle"][0]:
                name = "Power"
            elif any(self._presses(s)[:1] == (seq,) for _v, s in inputs) \
                    and shared[seq] == 1:
                order = next(i for i, (_v, s) in enumerate(inputs)
                             if self._presses(s)[:1] == (seq,))
                name = self._input_name(label, seq, order)
            elif seq in key_sends:
                name = key_sends[seq]
            else:
                name = own_sends.get(seq)
                if name is None:
                    numbered.append(seq)
                    name = f"Command {len(numbered)}"
            base, taken = name, set(names.values())
            attempt = 2
            while name in taken:
                name, attempt = f"{base} ({attempt})", attempt + 1
            names[seq] = name
            return name

        key_sends = self._key_sends.get(index, {})
        own_sends = self._activity_sends.get(index, {})
        used = (set(labels) | set(slots.values()) | {s for _v, ss in inputs for s in self._presses(ss)}
                | set(key_sends))
        if power:
            used |= {s for pair in power.values() for s in pair}
        # what only an activity's start, leave or screen presses, and what nothing does:
        # named after the command that sends the same code, when the device has one
        singles = self._singles.get(index, {})
        # nothing sends the ten digits it has stored to be dialled: of nine known by the
        # words on their buttons, the device's own or an activity's, the one left is the
        # tenth
        known = {**own_sends, **key_sends, **labels}
        digits = self._digits.get(index, [])
        unnamed = [seq for seq in digits if known.get(seq) not in DIGITS]
        missing = [name for name in DIGITS if name not in map(known.get, digits)]
        tenth = {unnamed[0]: missing[0]} if len(unnamed) == len(missing) == 1 else {}
        alias = {}
        try:
            stored = {seq for seq in range(len(self.sequences[index]))
                      if (index, seq) not in self._commands}
        except (IndexError, TypeError):
            stored = set()
        for seq in sorted((set(own_sends) | stored) - used):
            pulses = self._pulses(index, seq)
            twin = next((s for s in sorted(used) if pulses and self._pulses(index, s) == pulses),
                        None)
            if twin is not None:
                alias[seq] = twin
            used.add(seq)
        rows, signals = [], {}
        for seq in sorted(s for s in used if s is not None):
            signal = self._signal(index, seq)
            name = name_of(seq)
            if signal is None:
                self.notes.append(tr("{device} / {command}: its recorded sequence could not "
                                     "be read", device=label, command=name))
                continue
            rows.append([name, name, "", "", slot_of_seq.get(seq)])
            signals[name] = signal
        spec = {"schema": project_devices.SCHEMA, "id": _slug(label), "label": label,
                "type": self._device_type(label), "commands": rows, "signals": signals}
        if power and power.get("on") and power.get("off"):
            spec["power_on_cmd"] = name_of(power["on"][0])
            spec["power_off_cmd"] = name_of(power["off"][0])
        elif power and power.get("toggle"):
            spec["power_cmd"] = name_of(power["toggle"][0])
        power_wait = self._waits.get((var, "power"))
        if power_wait is not None and spec.get("power_cmd", spec.get("power_on_cmd")):
            spec["power_delay"] = power_wait * 100
        if singles:
            named = {name_of(seq) for seq in singles}
            if all(named & {digit, f"Number{digit}"} for digit in DIGITS):
                spec["numeric"] = True             # it takes channel numbers
            pauses = list(singles.values())
            pause = max(set(pauses), key=pauses.count)
            if pause != PRESS_INTERKEY_DEFAULT:
                spec["press_interkey"] = pause
        if var + "_Power" not in self.states:
            # a device it switches has a state for it, codes or none
            spec["always_on"] = True
        settles = [n for n in self._waits.get((var, "input"), []) if n]
        if inputs and settles:
            # one settle time for the device, as the project has: the one most inputs use
            spec["input_delay"] = max(set(settles), key=settles.count) * 100
        if inputs:
            # an input may take more than one press (a source key, then a menu's): all
            # of them, in order, named by the first
            input_names = self._names_of_inputs(label, inputs, labels)
            spec["inputs"] = [[name, self._input_steps(steps, name_of)] if steps else [name]
                              for name, (_v, steps) in zip(input_names, inputs)]
        buttons = [[name_of(seq), labels[seq]] for seq in labels if name_of(seq) in signals]
        if buttons:
            spec["screen_buttons"] = buttons
        values = {value: name for name, (value, _steps) in
                  zip(self._names_of_inputs(label, inputs, labels), inputs)}
        return {"index": index if index is not None else 1 << 30, "spec": spec,
                "label": label, "input_values": values,
                "powered": f"{var}_Power" in self.states,
                "names": {seq: name_of(seq) for seq in used if seq is not None}}

    def _slots(self, menu, index) -> dict:
        out = {}
        for binding in M.binding_list(menu.external[5]):
            event, action = M.binding(binding)
            slot = SLOT_OF_EVENT.get(M.event(event)[0])
            plays = [s for d, s in self._sends(action) if d == index]
            if slot and plays:
                out[slot] = plays[0]
        return out

    def _power(self, var: str, index) -> dict | None:
        state = self.states.get(f"{var}_Power")
        if state is None:
            return None
        out = {}
        for (src, dst), action in _transitions(state).items():
            plays = [s for d, s in self._sends(action) if d == index]
            if not plays:
                continue
            if (src, dst) == (0, 1):
                out["on"] = plays
                # the wait after switching on, before anything else is sent to it
                self._waits[(var, "power")] = _settle(
                    [(kind, n) for kind, d, n in self._ir_steps(action) if d == index])
            elif (src, dst) == (1, 0):
                out["off"] = plays
        if out.get("on") and out.get("on") == out.get("off"):
            out = {"toggle": out["on"]}
        return out or None

    def _device_inputs(self, var: str, index) -> list:
        state = self.states.get(f"{var}_Input")
        if state is None:
            return []
        count = state.data[0].values.get("m_maxVal") or 0
        transitions = _transitions(state)
        out = []
        for value in range(count):
            found = None
            for (src, dst), action in transitions.items():
                if dst != value:
                    continue
                steps = [(kind, n) for kind, d, n in self._ir_steps(action) if d == index]
                if any(kind == "send" for kind, _n in steps) and (src == ANY or found is None):
                    found = steps
                    if src == ANY:
                        break
            if found is None and (self._asked_label(var), value) in self._inputs_asked:
                out.append((value, []))        # set by hand: Help asks for it by name
            if found is not None:
                # the device's settle time after an input closes it; the project keeps
                # that as the device's input delay, not as part of each input
                self._waits.setdefault((var, "input"), []).append(_settle(found))
                while found and found[-1][0] == "delay":
                    found.pop()
                out.append((value, found))
        return out

    def _asked_label(self, var: str) -> str | None:
        return next((label for label, _value in self._inputs_asked
                     if label.replace(" ", "_") == var), None)

    @staticmethod
    def _presses(steps) -> tuple:
        return tuple(n for kind, n in steps if kind == "send")

    @staticmethod
    def _input_steps(steps, name_of):
        """An input as a project sets it: its command, or its presses in order with any
        pause longer than the tenth of a second every press is followed by."""
        out, after_press = [], False
        for kind, n in steps:
            if kind == "send":
                held = getattr(n, "held", None)
                out.append({"command": name_of(n), "hold_ms": held} if held else name_of(n))
            elif not (after_press and n == TENTHS_AFTER_PRESS):
                out.append({"delay_ms": n * 100})
            after_press = kind == "send"
        return out[0] if len(out) == 1 else out

    def _input_name(self, label, seq, order) -> str:
        return self._input_names.get((label, seq)) or f"Input {order + 1}"

    def _names_of_inputs(self, label, inputs, labels) -> list:
        """Each input's name: as a Help step asks about it; else, for one no activity
        sets, the words on the button of the one press that selects it; else a number."""
        out: list = []
        for order, (value, steps) in enumerate(inputs):
            presses = self._presses(steps)
            name = self._inputs_asked.get((label, value))
            if name is None and presses:
                name = self._input_names.get((label, presses[0]))
            if name is None and len(presses) == 1:
                name = labels.get(presses[0])
            if name is None or name in out:
                name = f"Input {order + 1}"
            out.append(name)
        return out

    def _pulses(self, index, seq):
        try:
            return tuple(ssir_sequence.first_frame(self.sequences[index][seq]))
        except (IndexError, TypeError):
            return None

    def _signal(self, index, seq):
        try:
            sequence = self.sequences[index][seq]
        except (IndexError, TypeError):
            return None
        recordings = []
        for variant in range(min(2, len(sequence.variants))):
            _silence, press, repeat = _pulses(sequence, variant)
            if not press:
                return None
            whole = len(press) % 2 == 0 and len(repeat) % 2 == 0 and repeat[:1] > (0,)
            if repeat and not whole:
                self.notes.append(tr("what a held key repeats of sequence {number} is not a "
                                     "frame of its own and was left out",
                                     number=f"{index}-{seq}"))
            if repeat and whole:
                recordings.append({"pulses_us": list(press + repeat), "sections": {
                    "intro_pulses": len(press), "repeat_pulses": len(repeat)}})
            elif repeat or len(press) % 2:
                recordings.append({"pulses_us": list(press)})
            else:
                # sent once however long a key is held
                recordings.append({"pulses_us": list(press), "sections": {
                    "intro_pulses": len(press), "repeat_pulses": 0}})
        if not recordings:
            return None
        first, *others = recordings
        # a second is the other toggle's, which the remote plays in turn
        other = others[0] if others and others[0] != first else None
        return ir_signal.waveform(first["pulses_us"], name=f"seq-{index}-{seq}",
                                  carrier_hz=sequence.carrier_hz,
                                  sections=first.get("sections"), alternate=other,
                                  provenance=PROVENANCE)

    def _device_type(self, label: str) -> str:
        for name in ("SelectDevice_PowerOff", "SelectDevice_DummyDefaultLocation"):
            menu = self.menus.get(name)
            if menu is None:
                continue
            for item in _page_items(menu):
                if _text(item) != label:
                    continue
                for stem in _image_stems(item, self.images):
                    if stem in TYPE_OF_ICON:
                        return TYPE_OF_ICON[stem]
        return "Satellite"

    # -- activities --
    def _read_activities(self) -> list:
        return [self._activity(_text(item) or "Activity", mode, item)
                for item, mode in self._activity_modes()]

    def _activity(self, label: str, mode, tile) -> dict:
        spec = {"id": _slug(label), "label": label, "type": self._activity_type(tile)}
        start = mode.external[0] if M.is_a(mode, "base.Activity") else None
        on, off = self._power_set(start)
        spec.update(self._roles(str(label), mode, on))
        if start is not None:
            # the devices its start switches on, not only those playing a role: a Watch
            # TV whose sound and pictures come through a receiver still turns the TV on
            # in the order it switches them on, which is the order their codes go out in; its
            # Help may check them in another
            spec["power_on_devices"] = on
            if off:
                spec["power_off_devices"] = off
            # one with power that the start switches neither way stays as it is: many of
            # Logitech's starts only switch on, and a build switches off what is not said
            left = [d["spec"]["id"] for d in self.devices if d["powered"]
                    and d["spec"]["id"] not in on and d["spec"]["id"] not in off]
            if left:
                spec["power_leave_devices"] = left
        where = backend_notes.in_activity(repr(label))
        if any((M.state_name(act.operands[0]) or "").endswith(("_Power", "_Input"))
               for flush in _in_order(start, ("Infrared.flush",))
               for act in _in_order(flush.operands[2], ("State.setValue",)) if act.operands):
            self.notes.append(tr("{place}: its start waits until some devices are done before it "
                                 "goes on to the others; a build starts them together",
                                 place=where))
        entries = self._steps_of(start, where, alone_waits=True)
        if entries:
            spec["enter"] = entries
        leave = self._steps_of(mode.external[1] if M.is_a(mode, "base.Activity") else None,
                               where, alone_waits=True)
        if leave:
            spec["leave"] = leave
        spec.update(self._shown(label, spec))
        spec.update(self._keys(label, mode, spec))
        return spec

    def _power_set(self, action) -> tuple[list, list]:
        """(the device ids an action switches on, those it switches off), in order."""
        on, off = [], []
        for act in _in_order(action, ("State.setValue",)):
            name = M.state_name(act.operands[0]) if act.operands else None
            if not name or not name.endswith("_Power") or len(act.operands) < 2:
                continue
            device = self._device_named(name[:-len("_Power")])
            if device is None:
                continue
            chosen = on if M.integer_value(act.operands[1]) == 1 else off
            if device["spec"]["id"] not in chosen:
                chosen.append(device["spec"]["id"])
        return on, off

    def _steps_of(self, action, where: str, *, alone_waits=False) -> list:
        """An activity's start or leave, or what one of its buttons does, as project steps
        in the order it runs them: the inputs it sets, its presses and its pauses. An
        activity's power is the devices' (power_on_devices), not a step."""
        out: list = []
        after_press = False
        for act in _in_order(action, ("State.setValue", "Infrared.send", "Infrared.delay")):
            if act.name == "State.setValue":
                after_press = False
                name = M.state_name(act.operands[0]) if act.operands else None
                value = M.integer_value(act.operands[1]) if len(act.operands) > 1 else None
                if not name or not name.endswith("_Input") or value is None:
                    continue
                device = self._device_named(name[:-len("_Input")])
                if device is None:
                    continue
                named = device["input_values"].get(value)
                if named is None and not self._has_choice(name):
                    continue                 # an input state of one value: nothing to set
                if named is None:
                    self.notes.append(tr("{place}: {device} input {number} has no name and was "
                                         "left out", place=where,
                                         device=repr(device["label"]), number=value))
                    continue
                out.append(["input", device["spec"]["id"], named])
                continue
            index, n = (M.integer_value(o) for o in act.operands[:2])
            device = self._by_index.get(index)
            if act.name == "Infrared.send":
                n = self._commands.get((index, n), n)
                command = device["names"].get(n) if device else None
                if command is None:
                    self.notes.append(tr("{place}: a press of no device's command was left out",
                                         place=where))
                    after_press = False
                    continue
                held = getattr(n, "held", None)
                out.append(["command", device["spec"]["id"], command]
                           + (["Press", held] if held else []))
                after_press = True
                continue
            # a pause: the tenth every press is followed by is the press's own
            tenths = n - TENTHS_AFTER_PRESS if after_press else n
            after_press = False
            if tenths <= 0:
                continue
            target = device["spec"]["id"] if device else out[-1][1] if out else None
            if target is None:
                self.notes.append(tr("{place}: a pause of {ms} ms names no device and was "
                                     "left out", place=where, ms=n * 100))
                continue
            out.append(["delay", target, tenths * 100])
        return out if alone_waits else one_step_per_pause(out)

    def _keys(self, label: str, mode, spec: dict) -> dict:
        """Which keys the activity binds, and those its roles do not route as it does:
        Logitech bound each activity's keys one by one, and a Watch TV's page keys could
        go to the television when its device page has none - left out, they did nothing."""
        bound = {}
        for slot, action in self._key_actions(mode).items():
            steps = self._steps_of(action, f"activity {label!r} key {slot}")
            if steps:
                bound[slot] = steps
        if not bound:
            return {}
        routed = self._routed(spec)
        macros = {slot: steps for slot, steps in bound.items()
                  if len(steps) != 1 or steps[0][0] != "command"
                  or routed.get(slot) != tuple(steps[0][1:])}
        out = {"bound_keys": sorted(bound)}
        if macros:
            out["hard_macros"] = macros
        return out

    def _routed(self, spec: dict) -> dict:
        """What the roles route by themselves (activities.py): the volume keys to the
        volume device, every other key the control device has a command on."""
        slots = {}
        for device in self.devices:
            for row in device["spec"]["commands"]:
                if len(row) > 4 and row[4]:
                    slots.setdefault((device["spec"]["id"], row[4]), row[0])
        volume, control = spec.get("volume", spec.get("display")), spec.get("control")
        out = {}
        for slot in KEY_SLOTS:
            for target in ((volume, control) if slot in VOLUME_KEYS else (control,)):
                if (target, slot) in slots:
                    out[slot] = (target, slots[(target, slot)])
                    break
        return out

    def _activity_type(self, tile) -> str:
        for stem in _image_stems(tile, self.images):
            if stem.startswith("Virtual"):
                return stem
        return "VirtualGeneric"

    def _roles(self, label, mode, on) -> dict:
        """volume is the device the volume keys go to; control the one most of the other
        keys do - where there are none, the one most places and buttons of its screens do,
        and the volume device last; display the first switched on that shows a picture, else
        the first switched on. Roles are an inference, not a record."""
        others: dict = {}
        volumes: dict = {}
        for slot, plays in self._key_bindings(mode).items():
            counts = volumes if slot in VOLUME_KEYS else others
            for index, _seq in plays:
                counts[index] = counts.get(index, 0) + 1

        def most(counts):
            index = max(counts, key=counts.get) if counts else None
            return self._by_index[index]["spec"]["id"] if index in self._by_index else None
        shown: dict = {}
        if not others:
            # a player with nothing on the remote's own keys is still on Transport
            for found in self._screens.get(label, (None, {}))[1].values():
                for button in found:
                    for index in {index for index, _seq in self._sends(button.action)}:
                        shown[index] = shown.get(index, 0) + 1
        out = {"control": most(others) or most(shown) or most(volumes),
               "volume": most(volumes)}
        types = {d["spec"]["id"]: d["spec"].get("type") for d in self.devices}
        if on:
            out["display"] = next((did for did in on if types.get(did) in DISPLAY_TYPES), on[0])
        return {role: did for role, did in out.items() if did is not None}

    def _has_choice(self, state: str) -> bool:
        found = self.states.get(state)
        return found is None or (found.data[0].values.get("m_maxVal") or 0) > 1

    def _shown(self, label: str, spec: dict) -> dict:
        """An activity's screens as a project has them: which it shows, the one it opens on
        and what each place sends. One with a page of buttons alone has it as a plain list,
        the form every remote's activities share."""
        from ... import remotes
        start, groups = self._screens[label]
        if not groups:
            return {}
        screens = remotes.get("harmony-1000").activity_screens
        flags = {tab["group"]: tab["flag"] for tab in screens["tabs"]}
        out = {"properties_complete": True,
               "properties": {**{flags[group]: "True" for group in groups},
                              screens["start_property"]: start}}
        made = {group: self._entries(label, group, found)
                for group, found in groups.items() if group != "Favorites"}
        if set(made) == {"Misc"}:
            placed: list = []
            for entry in sorted(made["Misc"], key=lambda entry: entry.get("position", 999)):
                at = entry.pop("position", None)
                placed += [None] * ((at or 0) - len(placed))
                placed.append(entry if "macro" in entry else
                              [entry["label"], entry["device"], entry["command"]])
            if placed:
                out["soft_buttons"] = placed
        else:
            out["screen_groups"] = [[group, entries] for group, entries in made.items()]
        if groups.get("Favorites"):
            out.update(self._favourites(label, groups["Favorites"], spec.get("control")))
        return out

    def _entries(self, label: str, group: str, found) -> list:
        out = []
        for button in found:
            where = button.place or repr(button.words)
            steps = self._steps_of(button.action, f"activity {label!r} {group} {where}")
            if not steps:
                continue
            entry: dict = {"slot": button.place} if button.place else {}
            # a picture says what it does by itself; the rest have words
            drawn = button.place and not button.place.startswith("SideBar") \
                and not _text(button.item)
            entry["label"] = "" if drawn else button.words
            if button.position is not None:
                entry["position"] = button.position
            if len(steps) == 1 and steps[0][0] == "command" and len(steps[0]) == 3:
                entry.update(device=steps[0][1], command=steps[0][2])
            else:
                entry["macro"] = steps
            out.append(entry)
        return out

    def _favourites(self, label: str, found, control) -> dict:
        """Favourites: a channel when it dials the control device's digits, else the
        command or steps it sends, with its picture saved when there is somewhere to."""
        out, confirm, lost = [], None, 0
        ordered = sorted(found, key=lambda f: (f.position is None, f.position or 0))
        for number, button in enumerate(ordered, start=1):
            steps = self._steps_of(button.action, f"activity {label!r} favourite "
                                   f"{button.words or number!r}")
            if not steps:
                continue
            channel = self._channel(steps, control)
            name = button.words or (f"Channel {channel[0]}" if channel
                                    else f"Favourite {number}")
            picture = self._picture(button.item, "m_IconImage")
            image = self._save_logo(name, picture) if picture else None
            lost += picture is not None and image is None
            if channel and channel[1] in (None, confirm or channel[1]):
                confirm = confirm or channel[1]
                out.append([name, "channel", channel[0], image])
            elif len(steps) == 1 and steps[0][0] == "command" and len(steps[0]) == 3:
                out.append([name, "command", steps[0][1:], image])
            else:
                out.append([name, "macro", steps, image])
        if lost:
            self.notes.append(trn("{place}: {n} favourite was imported without its logo",
                                  "{place}: {n} favourites were imported without their logos",
                                  lost, place=backend_notes.in_activity(repr(label))))
        return {"image_buttons": out, **({"channel_confirm": confirm} if confirm else {})}

    def _channel(self, steps, control):
        """(the number dialled, the key that confirms it) of a favourite that dials the
        control device, else None."""
        digits, confirm = "", None
        for step in steps:
            if step[0] == "delay" and digits:
                continue
            if step[0] != "command" or len(step) > 3 or confirm is not None:
                return None
            name = str(step[2])
            digit = name[len("Number"):] if name.startswith("Number") else name
            if step[1] == control and digit in (*DIGITS, ".", "-"):
                digits += digit
            elif digits:
                confirm = step[2] if step[1] == control else [step[1], step[2]]
        return (digits, confirm) if digits else None

    def _save_logo(self, name: str, picture: str) -> str | None:
        """Save a favourite's picture in the logos folder; the name a project gives it."""
        from ... import paths
        data = next((entry.data for entry in self.config.entries
                     if entry.name == f"image/{picture}"), None)
        if self.logos is None or data is None:
            return None
        stem = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-") or "favourite"
        target, number = self.logos / f"{stem}.png", 2
        while target.exists() and target.read_bytes() != data:
            target, number = self.logos / f"{stem}-{number}.png", number + 1
        try:
            self.logos.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        except OSError:
            return None
        try:
            return target.relative_to(paths.logos_dir()).as_posix()
        except ValueError:
            return str(target)

    def _device_named(self, var: str):
        for device in self.devices:
            if device["label"].replace(" ", "_") == var:
                return device
        return None
