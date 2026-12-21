"""The activities a generated Harmony 800 runs, as Logitech's remotes run them: the
Activities menu, each activity's starting screen, favourites and command pages, its Help
and the Remote Assistant's questions, and the section-10 context that starts it - and Off.

What each activity does was planned already (activities.py); this lays it out.

Format reference: docs/harmony_one/activities.md
"""

from __future__ import annotations


from . import activity_index, keypad, keys, structures
from .catalogue import ENGLISH
from .hub import page_zones, without_gaps
from .idle import MODE_STACK
from .pages import (
    ASSISTANT_Y, BUTTON_POSITIONS, FIRST_BUTTON_KEY, HELP_FONT, HELP_KEEP_TOP,
    HELP_PROMPT_Y, HELP_QUESTION_Y, HELP_SENDING_XY, HELP_TOP, LINE_SPACING,
    MENU_DEVICES_KEY, MENU_OPTIONS_KEY, MENU_ROW_KEYS, MENU_ROWS_PER_PAGE,
    PAGE_ACTIVITIES_KEY, PAGE_DEVICES_KEY, SCREEN_WIDTH, SENDING_XY, SIDE_NEXT_KEY,
    SIDE_PREV_KEY, SOFTKEY_LEFT_ZONE, SOFTKEY_RIGHT_ZONE, START_FONT, START_ICON_XY,
    START_KEEP_TOP, START_TEXT_Y, button_page, menu_page)
from .pages import EMPTY_MESSAGE_WIDTH, START_ICON_SIZE, fit_label
from .scaffold import menu_template
from .structures import ENTER_MODE, OBJECT_ATOM, object_body

# `07 FFFB`: stop every running timer, as each donor's activity does first.
STOP_TIMERS = (0xFFFB, MODE_STACK)
# The touch keys an answer softkey binds, as upstairs binds them: 0xB1 for Yes - or OK,
# alone at the right - and 0xB2 for No.
ANSWER_KEYS = (0xB1, 0xB2)


def _enter(ordinal: int) -> list[dict]:
    """A block that opens screen ``ordinal``."""
    return [{"opcode": "atom", "operand": ordinal, "category": ENTER_MODE}, {"opcode": "end"}]


# How many lines a Help question and a Remote Assistant note may take: the English needs
# three and four, a translation can need more, and the screen has room down to the
# softkey bar (y 294) - Help's question from y 175, the note's words from 117.
HELP_LINES, ASSISTANT_LINES = 4, 7
# Help's words never start above this: the activity's icon ends at y 163.
HELP_TEXT_FLOOR = START_ICON_XY[1] + START_ICON_SIZE[1] + 4


class Flow:
    """The activities' screens and contexts in ``screens``, at the ``ordinals`` planned
    for them. ``acts`` is the plan's activities, ``variables`` the build's own
    (devices.Variables): ``state`` counts which activity runs, ``assistant`` is whether
    the Remote Assistant asks. ``all_off`` is the plan's Off."""

    def __init__(self, screens, ordinals, variables, devices, acts, actions, *, frames,
                 geometry, all_off=None, wake=None):
        self.screens = screens
        # The idle machine's wake, (operand, category): lights the keys and arms the timer
        # that darkens them. A start or Off stops every timer, and a Remote Assistant's
        # note was what a key press then answered, waking it; hidden, nothing else does.
        self.wake = wake
        self.layout = screens.layout
        self.ordinals = ordinals
        self.variables = variables
        self.devices = devices
        self.acts = acts
        self.actions = actions
        self.frames = frames
        self.geometry = geometry
        self.all_off = all_off or {"off": []}
        # Back to what is running: an activity's first page, or the Activities menu.
        layout = self.layout
        self.current_group = None
        if variables.state is not None:
            self.current_group = layout.group(
                [(value, layout.block(_enter(item["home"])))
                 for value, item in enumerate(ordinals.activities)]
                + [(len(acts), layout.block(_enter(ordinals.home)))])
        # Devices: the running activity's own device list, or the list with none running,
        # as Logitech's Devices record switches on the counter (Danny Bloe's
        # harmony-explorations, compiler.md, "the device lists").
        self.devices_group = None
        if variables.state is not None and ordinals.activity_menus and ordinals.menu:
            self.devices_group = layout.group(
                [(value, layout.block(_enter(pages[0])))
                 for value, pages in enumerate(ordinals.activity_menus)]
                + [(len(acts), layout.block(_enter(ordinals.menu[0])))])

    def welcome(self, home: int | None) -> int:
        """An object that opens the Tutorial's first page the first time it runs after a
        write, and ``home`` after that (with None, stays put): Logitech's One goes from
        the Remote Assistant's
        "devices off" note on to its tour's "Welcome!", on a variable of its own the
        configuration starts at 0 (Danny Bloe's harmony-explorations, compiler.md, "the
        welcome tour and the Remote Assistant")."""
        if self.variables.welcome is None or not self.ordinals.tutorial:
            return (self.layout.navigation(home) if home is not None
                    else self.layout.object(object_body([])))
        mark = self.variables.welcome
        group = self.layout.group([
            (0, self.layout.block([{"opcode": "atom", "operand": 1, "category": 0x80 | mark}]
                                  + _enter(self.ordinals.tutorial[0]))),
            (1, self.layout.block(_enter(home) if home is not None
                                  else [{"opcode": "end"}]))])
        return self.layout.object(object_body([
            (structures.IR_OBJECT_KIND_FALLBACK, 0x75), ((group << 8) | mark, 0x72)]))

    def to_devices(self) -> int:
        """An object that opens the device list for what is running."""
        if self.devices_group is None:
            return self.layout.navigation(self.ordinals.menu[0])
        return self.layout.object(object_body([
            (structures.IR_OBJECT_KIND_FALLBACK, 0x75),
            ((self.devices_group << 8) | self.variables.state, 0x72)]))

    def back_to_current(self) -> int:
        """An object that opens what is running: an activity's first page, or the menu."""
        return self.layout.object(object_body([
            (structures.IR_OBJECT_KIND_FALLBACK, 0x75),
            ((self.current_group << 8) | self.variables.state, 0x72)]))

    def _row_frame(self) -> str:
        return ("activity/row-frame" if "activity/row-frame" in self.screens.roles
                else "row-frame")

    def menu_page(self, page_index: int):
        """One page of the Activities menu: up to three activities, each row starting
        its activity by selecting its context, on the activities' own row frame."""
        screens, layout, ordinals, acts = self.screens, self.layout, self.ordinals, self.acts
        total = len(ordinals.activity_menu)
        on_page = list(range(page_index * MENU_ROWS_PER_PAGE,
                             min(len(acts), (page_index + 1) * MENU_ROWS_PER_PAGE)))
        rows = [(MENU_ROW_KEYS[slot], layout.object(object_body([
                    (structures.IR_OBJECT_KIND_FALLBACK, 0x75),
                    (0xFF00 | (ordinals.activity_context + index), 0x1F)])), OBJECT_ATOM)
                for slot, index in enumerate(on_page)]
        rows.append((MENU_OPTIONS_KEY, layout.navigation(ordinals.options), OBJECT_ATOM))
        rows.append((MENU_DEVICES_KEY, self.to_devices(), OBJECT_ATOM))
        if total > 1:
            rows.append((SIDE_PREV_KEY, layout.navigation(
                ordinals.activity_menu[(page_index - 1) % total]), OBJECT_ATOM))
            rows.append((SIDE_NEXT_KEY, layout.navigation(
                ordinals.activity_menu[(page_index + 1) % total]), OBJECT_ATOM))
        zones = menu_template() + [dict(SOFTKEY_RIGHT_ZONE, tag=MENU_DEVICES_KEY & 0x7F)]
        frame_role = self._row_frame()
        labels = [acts[index]["label"] for index in on_page]
        icons = [acts[index].get("icon") for index in on_page]

        def program(picture, prologue, labels=labels, icons=icons):
            built = menu_page(labels, picture(frame_role),
                              [role and picture(role) for role in icons], screens.font,
                              prologue=prologue, attribute=screens.label,
                              label_room=self.frames.row_label_room)
            return screens.softkeys(built, ["options", "devices"])
        # On the menu the Activities key goes back to what is running, or with nothing
        # running to the menu's first page, as Logitech's does (its switch on
        # CurrentActivityState enters the menu for the idle value).
        menu_keys = [(keys.code(keys.ACTIVITIES),
                      (self.current_group << 8) | self.variables.state, 0x72)]
        screens.owned(rows, zones, program, "activities", screens.words("hub.activities-title"),
                      (page_index, total), keys=menu_keys)

    # -- the activities' own screens

    def _frames(self) -> list[str]:
        frames = [f"activity/button-frame/{index}" for index in range(len(BUTTON_POSITIONS))]
        if not all(role in self.screens.roles for role in frames):
            frames = self.frames.buttons
        return frames

    def _sending(self, picture) -> list[dict]:
        return ([{"opcode": "bitmap", "x": SENDING_XY[0], "y": SENDING_XY[1],
                  "target": picture("activity/sending")}]
                if "activity/sending" in self.screens.roles else [])

    def _swallow(self) -> list[tuple[int, int, int]]:
        """Every key held off, as a screen that waits does."""
        return [(keys.code(scan), 0, 0) for scan in keys.SCANS.values()]

    def help_screen(self, title, before):
        """Help: the activity's name, what it is doing, and the remote's waves, while
        ``before`` re-sends what the activity needs."""
        screens = self.screens

        def program(picture, prologue):
            out = [] if prologue is None else [{"opcode": "call", "target": prologue}]
            out += screens.lines(screens.words("activity.fixing"), HELP_FONT, HELP_TOP)
            out += [{"opcode": "bitmap", "x": HELP_SENDING_XY[0],
                     "y": HELP_SENDING_XY[1], "target": picture("activity/sending")}
                    ] if "activity/sending" in screens.roles else []
            out += screens.lines(screens.words("help.keep-pointed"), HELP_FONT,
                                 HELP_KEEP_TOP)
            return out + [{"opcode": "end"}]
        screens.owned([], [], program, "help", title, keys=self._swallow(), on_enter=before)

    def _height(self, text, lines=HELP_LINES) -> int:
        """How far the last line of ``text``, laid out as ``_paragraphs`` lays it out, is
        below its first."""
        font = self.screens.fonts[HELP_FONT]
        counts = [len(fit_label(paragraph, font, EMPTY_MESSAGE_WIDTH, lines))
                  for paragraph in text.split("\n")]
        return LINE_SPACING * (sum(counts) - 1 + len(counts) - 1)

    def _centred(self, text, english, top, lines=HELP_LINES, floor=None) -> int:
        """Where ``text`` starts so that it is centred where ``english`` is when that
        starts at ``top``: the English draws as before, and a translation that takes more
        lines or fewer grows or shrinks evenly about the same middle - though never above
        ``floor`` (the activity's icon)."""
        if english is None:
            return top
        moved = top + (self._height(english, lines) - self._height(text, lines)) // 2
        return moved if floor is None else max(floor, moved)

    def _words(self, key, **values) -> tuple[str, str]:
        """A message in the build's language and in English."""
        return self.screens.words(key, **values), ENGLISH(key, **values)

    def _paragraphs(self, text, top, lines=HELP_LINES, english=None,
                    floor=HELP_TEXT_FLOOR) -> list[dict]:
        """``text`` centred, a paragraph per line break with a blank line between; with
        ``english``, centred on where the English would be (``_centred``)."""
        screens, out = self.screens, []
        top = self._centred(text, english, top, lines, floor)
        for paragraph in text.split("\n"):
            drawn = screens.lines(paragraph, HELP_FONT, top, lines=lines)
            out += drawn
            top += LINE_SPACING * (len(drawn) - 1) + LINE_SPACING
        return out

    def _answered(self, title, draw, answers, *, icon=None, on_enter=None, home=None):
        """A screen of Help or the Remote Assistant, as upstairs draws one: its title,
        ``draw``'s words (with the activity's ``icon`` above them, for Help), and its
        answers as softkeys - Yes bottom left, No or OK bottom right. ``answers`` is
        {"yes"|"no"|"ok": object}; with ``home``, Help goes back to the activity."""
        screens, layout = self.screens, self.layout
        zone = {"yes": (SOFTKEY_LEFT_ZONE, ANSWER_KEYS[0]),
                "no": (SOFTKEY_RIGHT_ZONE, ANSWER_KEYS[1]),
                "ok": (SOFTKEY_RIGHT_ZONE, ANSWER_KEYS[0])}
        rows = [(zone[name][1], target, OBJECT_ATOM) for name, target in answers.items()]
        zones = [dict(zone[name][0], tag=zone[name][1] & 0x7F) for name in answers]
        mode_keys = ([(keys.code(keys.HELP), layout.navigation(home), OBJECT_ATOM)]
                     if home is not None else [])

        def program(picture, prologue):
            out = [] if prologue is None else [{"opcode": "call", "target": prologue}]
            if icon:
                out.append({"opcode": "bitmap", "x": START_ICON_XY[0], "y": START_ICON_XY[1],
                            "target": picture(icon)})
            out += draw()
            return screens.softkeys(out + [{"opcode": "end"}], list(answers))
        screens.owned(rows, zones, program, "question", title, keys=mode_keys,
                      on_enter=on_enter)

    def _help(self, title, ordinals, before, home, icon=None, *, off=False):
        """Help as upstairs runs it: re-send everything and ask whether that fixed it;
        if not, ask after each device and input in turn - No sends it again and asks
        whether it is now right, and once it is, whether that fixed the problem. Off's
        Help with no device to ask about says there is nothing to do, OK going back, as
        Logitech's does (Danny Bloe's harmony-explorations, compiler.md, "the power off
        help")."""
        words, layout = self.screens.words, self.layout
        self.help_screen(title, (before, [(ordinals["prompt"], ENTER_MODE)]))
        nav = layout.navigation
        items = list(zip(ordinals["asked"], ordinals["questions"]))
        if off and not items:
            self._answered(title, lambda: self._paragraphs(
                words("help.nothing-to-do"), HELP_PROMPT_Y,
                english=ENGLISH("help.nothing-to-do")),
                           {"ok": nav(home)}, icon=icon, home=home)
            return
        first = items[0][1]["ask"] if items else home
        self._answered(title, lambda: self._paragraphs(
            words("help.fixed-first"), HELP_PROMPT_Y, english=ENGLISH("help.fixed-first")),
                       {"yes": nav(home), "no": nav(first)}, icon=icon, home=home)
        for number, (asked, screens_) in enumerate(items):
            following = items[number + 1][1]["ask"] if number + 1 < len(items) else home
            if asked[0].startswith("ensure"):
                # nothing the remote can send: it asks for it to be seen to by hand
                self._answered(title, lambda said=self._ensure(asked): self._paragraphs(
                    said[0], HELP_QUESTION_Y, english=said[1]), {"ok": nav(screens_["fixed"])},
                    icon=icon, home=home)
                self._answered(title, lambda: self._paragraphs(
                    words("help.fixed"), HELP_QUESTION_Y, english=ENGLISH("help.fixed")),
                               {"yes": nav(home), "no": nav(following)}, icon=icon, home=home)
                continue
            ask, now, fix = self._question(asked)

            def fixing(ordinal, fix=fix):
                return layout.atoms_object(fix + [(ordinal, ENTER_MODE)])

            def question(said):
                return lambda: self._paragraphs(said[0], HELP_QUESTION_Y, english=said[1])
            self._answered(title, question(ask), {"yes": nav(following),
                                                  "no": fixing(screens_["now"])},
                           icon=icon, home=home)
            self._answered(title, question(now), {"yes": nav(screens_["fixed"]),
                                                  "no": fixing(screens_["again"])},
                           icon=icon, home=home)
            self._answered(title, question(ask), {"yes": nav(screens_["fixed"]),
                                                  "no": fixing(screens_["now"])},
                           icon=icon, home=home)
            self._answered(title, question(self._words("help.fixed")),
                           {"yes": nav(home), "no": nav(following)}, icon=icon, home=home)

    def _ensure(self, asked) -> tuple[str, str]:
        """What Help says about a device it cannot switch on, or an input no command
        selects: "Ensure the PS4 is on." as Logitech's configurations say it - in the
        build's language and in English."""
        words = self._words
        device = self.devices[asked[1]]
        if asked[0] == "ensure-on":
            return words("assistant.ensure-on", device=device["label"])
        return words("assistant.ensure-input", device=device["label"],
                     input=device["inputs"]["values"][asked[2]])

    def _question(self, asked) -> tuple[tuple, tuple, list]:
        """What Help asks about one thing - the question, and again once fixed, each in
        the build's language and in English - and what answering No sends."""
        words, actions = self._words, self.actions
        device = self.devices[asked[1]]
        if asked[0] == "power":
            return (words("assistant.is-on", device=device["label"]),
                    words("assistant.now-on", device=device["label"]),
                    actions.direct_power([asked[1]], True, toggles=True))
        if asked[0] == "off":
            return (words("assistant.is-off", device=device["label"]),
                    words("assistant.now-off", device=device["label"]),
                    actions.direct_power([asked[1]], False, toggles=True))
        name = device["inputs"]["values"][asked[2]]
        return (words("assistant.input", device=device["label"], input=name),
                words("assistant.now-input", device=device["label"], input=name),
                actions.input_fix(asked[1], asked[2]))

    def _notes(self, name, notes, home, *, off=False):
        """The Remote Assistant's notes, as upstairs shows them (its state: 0 never
        shown, 1 shown its welcome, 2 shown before, 3 hidden). After an activity starts:
        the first time, a note to press Help if anything is wrong; back from hidden,
        that the remote has set the system up, then that note; after that, the note and
        whether to hide it. After Off: a welcome the first time, then that every device
        should be off; after that, the same and whether to hide it."""
        words, layout = self.screens.words, self.layout
        state = 0x80 | self.variables.assistant
        title = words("assistant.title", name=name)
        nav = layout.navigation

        def note(said):
            # the heading and its note move together, centred where the English are
            def draw():
                top = self._centred(said[0], said[1], ASSISTANT_Y + LINE_SPACING,
                                    ASSISTANT_LINES, floor=None) - LINE_SPACING
                return (self._paragraphs(words("assistant.heading"), top, 1, floor=None)
                        + self._paragraphs(said[0], top + LINE_SPACING, ASSISTANT_LINES,
                                           floor=None))
            return draw

        def setting(value, ordinal):
            return layout.atoms_object([(value, state), (ordinal, ENTER_MODE)])
        hide = (self._words("assistant.hide"), {"yes": setting(3, notes["how-to-hide"]),
                                          "no": nav(home)})
        if off:
            alert = self._words("assistant.all-off")
            sequence = [
                ("welcome", self._words("assistant.welcome"),
                 {"ok": setting(1, notes["first"])},
                 None),
                ("first", alert, {"ok": self.welcome(home)}, None),
                ("again", alert, {"ok": nav(notes["hide"])}, None)]
        else:
            alert = self._words("assistant.press-help")
            sequence = [
                ("first", alert, {"ok": nav(home)}, ([(2, state)], [])),
                ("set-up", self._words("assistant.set-up"), {"ok": nav(notes["first"])},
                 ([(2, state)], [])),
                ("again", alert, {"ok": nav(notes["hide"])}, None)]
        sequence += [("hide",) + hide + (None,),
                     ("how-to-hide", self._words("assistant.how-to-hide"), {"ok": nav(home)},
                      None)]
        for _key, text, answers, on_enter in sequence:
            self._answered(title, note(text), answers, on_enter=on_enter)

    def _assistant_after(self, notes, home, *, off=False) -> tuple[int, int]:
        """Which note follows, by the Remote Assistant's state: after an activity, the
        first, set-up or again note, or the activity itself once it is hidden; after
        Off, the welcome or again note, or nothing."""
        layout = self.layout
        if off:
            cases = [(0, notes["welcome"]), (1, notes["welcome"]), (2, notes["again"]),
                     (3, None)]
        else:
            cases = [(0, notes["first"]), (1, notes["set-up"]), (2, notes["again"]),
                     (3, home)]
        # Hidden, no note waits for a key, so the keys are woken here: without it the
        # screen stayed lit after every start and Off until a key was pressed.
        wake = ([{"opcode": "atom", "operand": self.wake[0], "category": self.wake[1]}]
                if self.wake else [])

        # Hidden after Off, a first start still opens the welcome tour, once.
        tour = ([{"opcode": "atom", "operand": self.welcome(None), "category": OBJECT_ATOM}]
                if off else [])

        def block(value, ordinal):
            if value != 3:
                return _enter(ordinal)
            return wake + tour + (_enter(ordinal) if ordinal is not None
                                  else [{"opcode": "end"}])
        group = layout.group([(value, layout.block(block(value, ordinal)))
                              for value, ordinal in cases])
        return ((group << 8) | self.variables.assistant, 0x72)

    def _start_screen(self, act):
        """Starting: its icon under the waves, "Starting ...", and every key held off
        until the activity is running."""
        screens = self.screens

        def program(picture, prologue):
            out = [] if prologue is None else [{"opcode": "call", "target": prologue}]
            out += self._sending(picture)
            if act.get("start_icon"):
                out.append({"opcode": "bitmap", "x": START_ICON_XY[0],
                            "y": START_ICON_XY[1], "target": picture(act["start_icon"])})
            # on a second line when one has not the room, then cut
            out += screens.lines(screens.words("activity.starting", activity=act["label"]),
                                 START_FONT, START_TEXT_Y, room=SCREEN_WIDTH - 12, lines=2)
            out += screens.lines(screens.words("activity.keep-pointed"), HELP_FONT,
                                 START_KEEP_TOP)
            return out + [{"opcode": "end"}]
        screens.owned([], [], program, "activity", act["label"], keys=self._swallow())

    def _activity_devices(self, act):
        """Devices opens the same activity-specific list from every page and the keypad."""
        number = next(index for index, item in enumerate(self.acts) if item is act)
        pages = (self.ordinals.activity_menus[number] if self.ordinals.activity_menus
                 else self.ordinals.menu)
        return self.layout.navigation(pages[0])

    def _button_pages(self, act, entries, ordinals, other, other_key, numbers=None):
        """An activity's favourites or its buttons, eight a page; the side strips turn the
        pages, the left softkey goes to ``other`` (the other set's first page) - or, with
        no other set, to the ``numbers`` keypad - and Devices opens the device list. Each
        entry is ``(label, steps, picture)``, or None for a gap: a place left empty, with
        no key and nothing drawn."""
        screens, layout, actions = self.screens, self.layout, self.actions
        frames, frame_width = self._frames(), self.frames.width
        chunks = [entries[at:at + len(BUTTON_POSITIONS)]
                  for at in range(0, len(entries), len(BUTTON_POSITIONS))] or [[]]
        for page_index, chunk in enumerate(chunks):
            rows = []
            for slot, entry in enumerate(chunk):
                if entry is None:
                    continue
                steps = entry[1]
                if len(steps) == 1 and steps[0][0] == "send":
                    target = actions.wrapper(steps[0][1], steps[0][2])
                else:
                    target = layout.atoms_object(
                        [(structures.IR_OBJECT_KIND_FALLBACK, 0x75)] + actions.atoms(steps))
                rows.append((FIRST_BUTTON_KEY + slot, target, OBJECT_ATOM))
            if len(chunks) > 1:
                rows.append((SIDE_PREV_KEY, layout.navigation(ordinals[page_index - 1]),
                             OBJECT_ATOM))
                rows.append((SIDE_NEXT_KEY, layout.navigation(
                    ordinals[(page_index + 1) % len(ordinals)]), OBJECT_ATOM))
            rows.append((PAGE_DEVICES_KEY, self._activity_devices(act), OBJECT_ATOM))
            zones = [zone for zone in without_gaps(page_zones(self.geometry, len(chunk)), chunk)
                     if zone["y"] != SOFTKEY_LEFT_ZONE["y"]]
            zones.append(dict(SOFTKEY_RIGHT_ZONE, tag=PAGE_DEVICES_KEY & 0x7F))
            softkeys = ["devices"]
            left = (other, other_key) if other is not None else (
                (numbers, "numbers") if numbers is not None else None)
            if left is not None:
                zones.append(dict(SOFTKEY_LEFT_ZONE, tag=PAGE_ACTIVITIES_KEY & 0x7F))
                rows.append((PAGE_ACTIVITIES_KEY, layout.navigation(left[0]), OBJECT_ATOM))
                softkeys.insert(0, left[1])
            # A favourite's picture says it all; a button's icon has its label over it
            iconed = [bool(entry is not None and len(entry) > 3 and entry[3])
                      for entry in chunk]
            labels = [None if entry is None or (entry[2] is not None and not icon)
                      else entry[0] for entry, icon in zip(chunk, iconed)]
            pictured = [None if entry is None else entry[2] for entry in chunk]
            gaps = [entry is None for entry in chunk]

            def program(picture, prologue, labels=labels, pictured=pictured,
                        softkeys=softkeys, gaps=gaps):
                built = button_page(
                    labels, [None if gap else picture(role or frames[slot])
                             for slot, (role, gap) in enumerate(zip(pictured, gaps))],
                    screens.font,
                    prologue=prologue, attribute=screens.label, frame_width=frame_width)
                return screens.softkeys(built, softkeys)
            # the softkeys it lights: the left one too wherever it has one - Favorites or
            # Commands, or 123
            kind = ("activity-both" if left is not None else "activity") + (
                "-paged" if len(chunks) > 1 else "")
            screens.owned(rows, zones, program, kind, act["label"], (page_index, len(chunks)))

    def _numbers_screen(self, act, ordinals):
        """The activity's number keypad (keypad.py), back to its first page."""
        layout, actions = self.layout, self.actions
        places = []
        for label, steps in act["numbers"]:
            if steps is None:
                places.append((label, None))
            elif len(steps) == 1 and steps[0][0] == "send":
                places.append((label, actions.wrapper(steps[0][1], steps[0][2])))
            else:
                places.append((label, layout.atoms_object(
                    [(structures.IR_OBJECT_KIND_FALLBACK, 0x75)] + actions.atoms(steps))))
        keypad.screen(self.screens, places, title=act["label"], kind="activity",
                      back=ordinals["home"], devices_object=self._activity_devices(act))

    def activity(self, index: int) -> list[tuple[int, int]]:
        """One activity's screens; the rows of the context that runs it."""
        act, ordinals = self.acts[index], self.ordinals.activities[index]
        layout, actions, variables = self.layout, self.actions, self.variables
        self._start_screen(act)
        both = bool(ordinals["favourites"]) and bool(ordinals["pages"])
        if ordinals["favourites"]:
            self._button_pages(act, [(item["label"], item["steps"], item.get("picture"))
                                     for item in act["favourites"]], ordinals["favourites"],
                               ordinals["pages"][0] if both else None, "commands")
        if ordinals["pages"]:
            drawn = act.get("button_pictures") or []
            self._button_pages(act, [
                None if button is None else
                (*button, drawn[number] if number < len(drawn) else None,
                 bool(number < len(drawn) and drawn[number]))
                for number, button in enumerate(act["buttons"])],
                               ordinals["pages"], ordinals["favourites"][0] if both else None,
                               "favourites", numbers=ordinals["numbers"])

        # Where a start ends: the Remote Assistant's note, by its state.
        finish = self._assistant_after(ordinals["assistant"], ordinals["home"])

        # Help: re-send the power and inputs the activity set, then ask.
        self._help(act["label"], ordinals,
                   [STOP_TIMERS] + actions.direct_power(act["on"], True)
                   + actions.input_writes(act["inputs"]), ordinals["home"],
                   icon=act.get("start_icon"))
        self._notes(act["label"], ordinals["assistant"], ordinals["home"])
        if ordinals["numbers"] is not None:
            self._numbers_screen(act, ordinals)
        numbers = ([row[:2] for row in keypad.opener(layout, ordinals["numbers"])]
                   if ordinals["numbers"] is not None else [])
        opened = {code for code, _target in numbers}

        return [
            (activity_index.ENTER, layout.atoms_object(
                [(ordinals["start"], ENTER_MODE), STOP_TIMERS]
                + actions.power_writes(act["on"], 1) + actions.input_writes(act["inputs"])
                + actions.power_writes(act["off"], 0) + [(index, 0x80 | variables.state)]
                + actions.atoms(act["enter"]) + [finish])),
            (activity_index.LEAVE, layout.atoms_object(
                [STOP_TIMERS] + actions.atoms(act["leave"]))),
            # picked again while running: its inputs again, and back to its screen - by
            # way of the Remote Assistant's note, as upstairs' refresh goes
            (activity_index.REFRESH, layout.atoms_object(
                [STOP_TIMERS] + actions.input_writes(act["inputs"])
                + [(ordinals["home"], ENTER_MODE), finish])),
            (keys.code(keys.HELP), layout.navigation(ordinals["help"])),
        ] + numbers + [(code, actions.key_target(steps))
                       for code, steps in sorted(act["keys"].items()) if code not in opened]

    def activities(self) -> dict[int, list[tuple[int, int]]]:
        """The rest of the Activities menu, then every activity's screens; each
        activity's context rows, by context."""
        for page_index in range(1, len(self.ordinals.activity_menu)):
            self.menu_page(page_index)
        return {self.ordinals.activity_context + index: self.activity(index)
                for index in range(len(self.acts))}

    def off(self) -> list[tuple[int, int]]:
        """Off: nothing running, the Activities menu, and every device off behind it,
        then the Remote Assistant's note; its Help turns them off again and asks after
        each. It has no leave, as no donor's has."""
        layout, ordinals, off = self.layout, self.ordinals, self.all_off
        home = ordinals.home
        after = ([self._assistant_after(ordinals.off["assistant"], home, off=True)]
                 if self.acts else [])
        rows = [
            (activity_index.ENTER, layout.atoms_object(
                [(len(self.acts), 0x80 | self.variables.state), STOP_TIMERS,
                 (home, ENTER_MODE)] + self.actions.power_writes(off["off"], 0) + after)),
            (activity_index.REFRESH, layout.atoms_object([(home, ENTER_MODE)] + after)),
        ]
        if self.acts:
            name = off.get("label") or self.screens.words("activity.power-off")
            rows.append((keys.code(keys.HELP), layout.navigation(ordinals.off_help)))
            self._help(name, ordinals.off,
                       [STOP_TIMERS] + self.actions.direct_power(off["off"], False), home,
                       off=True)
            self._notes(name, ordinals.off["assistant"], home, off=True)
        return rows
