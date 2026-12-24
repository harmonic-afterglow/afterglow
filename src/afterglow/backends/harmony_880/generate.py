"""A configuration of the Harmony 880's family from a project: the platform the scaffold's
wiring describes, and the project's devices and activities with every screen that shows
them.

`Builder` fills the image's tables; the blocks name one another, and linking.py lays them
out. The order of the first contexts, screens, programs and variables is the firmware's
(docs/harmony_880/image.md); everything after them has a place only for its name's sake.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

import datetime

from ...i18n import tr, trn
from ... import backend_notes, limits, project_devices
from . import (activities, arch10, arch10_building, artwork, catalogue, clock, container,
               devices, gspm, helping, keys, rules, translation_room, wiring)
from .linking import Image, Node, Number, link
from .pages import Pages
from .typeset import MOST_CODES, Fonts

IDENTITY_VERSION = 13
LOG_AREA = {"records": 15360, "start": 0x1E0000, "end": 0x1FE000}
NOTICES = 30                     # the firmware's own, by its events' numbers
SCREENS_FIRST = ("battery-low", "usb-connected", "blank", "blank-menu")
SLIDES, MOST_SLIDES = 3, 8        # the remote's own, and the most an owner can have
SCREEN_PIXELS = (128, 160)
GLOW = {"seconds": 20, "range": (1, 300)}
ASSISTANT, RADIO = "assistant", "radio"
# the events that hold what sends until a drawing answers them, on every screen
SIGNALS = {"2d": "draw signal", "2e": "draw radio"}
TILT_STEP, TILT_KEY = "3F:F101", "01/17"
# Keys a device's own screen leaves to what is behind it.
FLOW_ON_DEVICES = ("Activities", "Off", "Help", "Device", "ScreenPrev", "ScreenNext", "Glow")
LAYOUTS = (("sound", "Sound"), ("picture", "Picture"))
# beside a key on a remote without Media, where a button opens the favourites
FAVOURITES_CELLS = ("favourites.button", "favourites.exit")
# Return and Home are on Logitech's device pages even when a key sends them.
ON_PAGE_ANYWAY = ("Return", "Home")
MOST_ROWS = 0xFF
MOST_DEVICES = 16                # the most one of Logitech's own configurations has


def off_device_page(keypad: keys.Keypad, command: str, bound) -> bool:
    """Whether a device's page leaves a command off: one of its keys sends it already."""
    return command not in ON_PAGE_ANYWAY and any(
        key in keypad.command_keys for key in bound)


def _plays(step: tuple) -> bool:
    return step[0] == "send" and step[2].removesuffix(" (press)") == "Play"


class Builder:
    """One image being built. ``skipped`` collects what the remote cannot do."""

    def __init__(self, project: dict, directory, skin: int, *, words=None, library=None,
                 when: datetime.datetime | None = None, theme=None):
        self.project = project
        self.settings = project.get("settings") or {}
        self.keypad, self.skin = keys.SKINS[skin], skin
        self.codes = [f"{code:02x}" for code in self.keypad.screen_codes]
        self.yes, self.no = self.codes[-2:]
        self.words = words or catalogue.load(self.settings.get("locale"))
        self.when = when or datetime.datetime.now()
        self.stamp, self.year = clock.stamp(self.when), self.when.year
        self.image = Image()
        source, manifest, unused = artwork.look(directory, theme)
        self.pictures = artwork.Pictures(source, manifest["pictures"])
        self.fonts = Fonts(source, manifest)
        self.pages = Pages(self.image, self.fonts, self.pictures, self.words,
                           manifest["layout"])
        self.devices = devices.read(project)
        self.sender = devices.Sender(self.image, self.devices,
                                     devices.protocol_library(project, library))
        planner = activities.Planner(project, self.devices, self.keypad)
        self.activities, self.off = planner.activities(), planner.switched_off()
        self.skipped = planner.skipped + unused
        self.skipped += [
            tr("device {device}: this remote does not wait for a television's apps to start; its "
               "online inputs are chosen like the others", device=repr(device.label))
            for device in self.devices
            if device.spec.get("online_inputs") and device.spec.get("app_power_delay")]
        if self.words.fell_back:
            self.skipped.append(tr(
                "the remote's own words are in English: there is no translation for the "
                "project's language yet, but for the clock's weekdays")
                if self.words.fell_back in catalogue.WEEKDAYS_IN
                else backend_notes.words_in_english())
        self.skipped += translation_room.notes(
            self.words, self.fonts, self.pages.layout,
            () if "Media" in self.keypad.scans else FAVOURITES_CELLS)
        platform = wiring.load(source)
        self.assistant = ASSISTANT in platform["variables"] and self.settings.get(
            "remote_assistant", True) not in (False, "false")
        self.radio = RADIO in platform["variables"]
        self.one_column = str(self.settings.get("menu_columns", "2")) == "1"
        self.icons = str(self.settings.get("menu_icons", "on")) != "off"
        self.twelve = self.settings.get("time_format", "Civilian") != "Military"
        self.background = self._background()
        self.slides = self._slides()
        source_wiring = wiring.with_keys(
            wiring.with_slides(platform, len(self.slides)),
            [self.key(name) for name in self.keypad.scans], self.key("Number5"))
        tilt = str(self.settings.get("tilt", "on")) != "off"
        # what comes after Off: the assistant's first note, or the Activities menu
        instead = {} if self.assistant or self.radio else {
            "assistant-start": ["map activities by location"], "after-usb": []}
        self.after_off = "run first-screen" if self.radio else "run assistant-start"
        self.wiring = wiring.Wiring(self.image, source_wiring,
                                    () if tilt else (TILT_STEP,), instead)
        self.tilt = tilt

    # --- small parts

    def do(self, steps) -> tuple:
        return self.wiring.do(steps)

    def _background(self) -> Node:
        """What the menus and pages are drawn on: the owner's picture, or the remote's."""
        name = self.settings.get("background_picture")
        path = artwork.find(name, self.project.get("assets")) if name else None
        if name and path is None:
            self.skipped.append(tr("there is no background picture {name}; the remote's own is "
                                   "used", name=repr(name)))
        return self.pictures["background"] if path is None else self.pictures.owned(
            path, SCREEN_PIXELS, fill=True)

    def page(self, background: Node | None, title: str, header: bool = True):
        """A drawing begun with its background and header."""
        on = self.pages.drawing()
        if background is not None:
            on.picture(background, 0, 0)
        if header:
            self.pages.header(on, title, self.do("run tick"))
        return on

    def screen(self, name: str, rows, pages: list[tuple], *, kind: int = 0,
               own=None) -> None:
        """A screen: its keys, and its pages as ``(rows, drawing)``. A page's drawing goes
        on at ``own``, the screen's own program, when that is given; else the first page's
        is the screen's own."""
        # a list with two tags to a key: the first says whether others hear the key too
        wide = any("/" in row[0] for row in rows)
        bindings = self.bindings([*rows, *self.signals("00/" if wide else "")], wide)
        if own is not None:
            own = own.end(after=bindings)
        targets = []
        for page_rows, on in pages:
            program = on if isinstance(on, Node) else \
                on.end(then=own) if own is not None else on.end(after=bindings)
            targets.append(Node("page", {"bindings": self.bindings(page_rows),
                                         "program": program}))
        self.image.tables["screen"].put(name, Node("screen", {
            "kind": kind, "bindings": bindings, "targets": targets}))

    def signals(self, tag: str = "") -> list[tuple]:
        """What every screen answers while something is sent: infrared, and on a remote
        with a radio that too."""
        return [(tag + event, drawn) for event, drawn in SIGNALS.items()
                if self.radio or event == "2d"]

    def bindings(self, rows, wide: bool = False) -> Node:
        made = self.wiring.rows(rows, wide)
        limits.count("rows_per_screen", tr("keys on one screen"), len(made), MOST_ROWS, "", "")
        # a count of nothing says a wide list follows, so an empty one is always wide
        return Node("bindings", {"wide": wide or not made, "rows": made})

    def list_screen(self, name: str, title: str, rows, cells, *, kind: int = 0,
                    words: bool = False, wide: bool = False) -> None:
        """A screen of cells, one beside each of the screen's keys: each a text, or ``(text,
        icon, logo)``, and what its key does; None for a place left empty. ``wide`` puts
        them one under another, each on the keys at both its ends."""
        pages, own = [], self.pages.drawing()
        most = len(self.codes) // (2 if wide else 1)
        chunks = [cells[at:at + most] for at in range(0, len(cells), most)] or [[]]
        many = len(chunks) > 1
        for number, chunk in enumerate(chunks):
            on = self.page(self.background, title, header=not many)
            placed = [(place, *(cell or ("", None))) for place, cell in enumerate(chunk)]
            for place, shown, _steps in placed:
                text, icon, logo = (shown, None, None) if isinstance(shown, str) else shown
                if wide:
                    self.pages.wide_cell(on, place, text, icon=icon)
                else:
                    self.pages.cell(on, place, text, icon=icon, logo=logo, words=words)
            self.pages.footer(on, number, len(chunks))
            pages.append(([(" ".join(self.codes[2 * place:2 * place + 2] if wide
                                     else self.codes[place:place + 1]), steps)
                           for place, _shown, steps in placed if steps is not None], on))
        if many:
            self.pages.header(own, title, self.do("run tick"))
        self.screen(name, rows, pages, kind=kind, own=own if many else None)

    def icon(self, kind: str, name: str | None) -> Node | None:
        role = f"icons/{kind}/{name}" if name else f"icons/{kind}"
        return self.pictures[role] if self.icons and role in self.pictures else None

    def map(self, name: str, cases: dict[int, list], ranges=()) -> None:
        """What each value of a variable runs."""
        def runs(steps):
            on = self.pages.drawing()
            on.act(self.do(steps))
            return on.end()
        self.image.tables["map"].put(name, Node("value map", {
            "lead": 2, "cases": [(value, runs(steps)) for value, steps in cases.items()],
            "ranges": [(low, high, runs(steps)) for low, high, steps in ranges]}))

    # --- what steps of the project do

    def variable(self, device: devices.Device, kind: str) -> str:
        return device.variables[kind]

    def write(self, device: int, kind: str, value: int) -> tuple:
        return (value, Number("variable", self.devices[device].variables[kind]))

    def input_steps(self, device: devices.Device, value: int) -> tuple[list, bool]:
        """What Help sends to choose an input again, and whether that is safe unasked."""
        if "direct" in device.inputs:
            steps = list(device.inputs["direct"][value] or [])
            while steps and steps[-1][0] == "wait":
                steps.pop()          # nothing Help sends comes after it
            return self.sender.steps(device, steps), True
        return [step for part in ("start", "next", "finish")
                for step in self.sender.steps(device, device.inputs.get(part) or [])], False

    def macro(self, steps, key: bool = False) -> list:
        """An activity's steps as instructions; a key's one command may repeat."""
        alone = key and len(steps) == 1
        out = []
        for step in steps:
            if step[0] == "send":
                out.append(self.sender.send(step[1], step[2], key=alone and len(step) < 4,
                                            held_ms=step[3] if len(step) > 3 else None))
            elif step[0] == "wait":
                out += self.sender.wait(step[1], step[2])
            elif step[0] == "state":
                out.append(self.write(step[1], f"state:{step[2]}", step[3]))
            else:
                out.append(self.write(step[1], "input", step[2]))
        return out

    # --- the whole

    def build(self) -> bytes:
        self.compose()
        form = arch10.FORM if self.keypad.arch == arch10.ARCH else container.ARCH_8
        return link(self.image, self.header(), form)

    def compose(self) -> None:
        limits.count("devices", tr("devices"), len(self.devices), MOST_DEVICES,
                     tr("The project"), tr("Remove devices. Logitech's software allowed 15."))
        self._reserve()
        self._platform()
        self._notices()
        self._status_programs()
        self._devices()
        self._menus()
        for number, activity in enumerate(self.activities):
            self._activity(number, activity)
        self._off()
        self._options()
        self._transitions()
        self._count()

    def _reserve(self) -> None:
        """The places the firmware knows by number, before anything else has one."""
        tables = self.image.tables
        for name in (*SCREENS_FIRST, *self.wiring.wiring.get("states", ()),
                     *(f"notice-{n}" for n in range(NOTICES))):
            tables["screen"].reserve(name)
        for number in range(len(self.wiring.wiring["contexts"])):
            tables["context"].reserve(f"platform-{number}")
        for number in range(len(self.activities)):
            tables["context"].reserve(f"activity-{number}")
        tables["context"].reserve("off")
        for name in (*([RADIO] if self.radio else ()), "usb", "battery", "clock", "signal"):
            tables["program"].reserve(name)
        # the 880's wide variable has to be the last: the platform's, the devices', then it
        names, last = list(self.wiring.wiring["variables"]), []
        if self.keypad.arch != arch10.ARCH:
            last = [names.pop()]
        for name in names:
            if name != ASSISTANT or self.assistant:
                tables["variable"].reserve(name)
        self.variable_names = {"location": "CurrentLocation_1",
                               "activity": f"CurrentActivityState_0_{len(self.activities) + 1}"}
        for device in self.devices:
            for kind, shown, count in devices.variables(device):
                name = f"{device.index}:{kind}"
                device.variables[kind] = name
                self.variable_names[name] = shown
                on = kind == "power" and bool(device.spec.get("always_on"))
                tables["variable"].put(name, Node("variable", {
                    "first": int(on), "highest": count - 1, "after_count": 0, "transitions": []}))
        for name in last:
            tables["variable"].reserve(name)

    def _platform(self) -> None:
        """Logitech's own contexts, timers, variables and status screens."""
        source, tables = self.wiring.wiring, self.image.tables
        glow = str(self.settings.get("backlight_timeout") or GLOW["seconds"]).strip()
        for number, context in enumerate(source["contexts"]):
            rows = [row for row in context["rows"] if self.tilt or row[0] != TILT_KEY]
            tables["context"].put(f"platform-{number}", self.bindings(rows, context["wide"]))
        for name in source["timers"]:
            tables["timer"].reserve(name)
        for name, (seconds, steps) in source["timers"].items():
            tables["timer"].put(name, Node("timer", {
                "kind": 1, "seconds": int(glow) if name == "glow" else seconds,
                "instruction": self.do(steps)}))
        last = len(self.activities)
        own = {**{name: {"first": value} for name, value in self.stamp.items()},
               "year": {"first": self.stamp["year"],
                        "highest": self.stamp["year"] + clock.YEARS_AHEAD},
               "location": {"first": 0, "highest": 0},
               "activity": {"first": last, "highest": last}}
        for name, entry in source["variables"].items():
            if name not in tables["variable"].names:
                continue
            made = {**entry, **own.get(name, {})}
            tables["variable"].put(name, Node("variable", {
                "first": made["first"], "highest": made["highest"], "after_count": 0,
                "transitions": [(_from(source_), _from(to), self.do(steps))
                                for source_, to, steps in entry["changes"]]}))
        for name, rows in source["screens"].items():
            kind, _dash, number = name.rpartition("-")
            on = self.pages.drawing()
            if name == "battery-low":
                on = self.page(self.background, "")
                self.pages.message(on, self.words("battery.low"), "battery_low")
                self.pages.footer(on)
            elif name == "usb-connected":
                self.pages.plain(on)
                self.pages.header(on, "", self.do("run tick"))
                self.pages.message(on, self.words("usb.connected"))
            else:
                self.pages.slide(on, self.slides[int(number) - 1]
                                 if kind.endswith("slide") else None)
            rows = [row for row in rows if row[0] not in SIGNALS]
            self.screen(name, rows, [([], on)])

    def _slides(self) -> list[Node]:
        """The slide show's pictures: the owner's, or the remote's own. One alone follows
        itself."""
        own, names = [], self.settings.get("slideshow_pictures") or []
        if len(names) > MOST_SLIDES:
            self.skipped.append(trn("the slide show takes {most} pictures; the last {n} was left "
                                    "out",
                                    "the slide show takes {most} pictures; the last {n} were "
                                    "left out",
                                    len(names) - MOST_SLIDES, most=MOST_SLIDES))
        for name in names[:MOST_SLIDES]:
            path = artwork.find(name, self.project.get("assets"))
            if path is None:
                self.skipped.append(tr("there is no slideshow picture {name}", name=repr(name)))
            else:
                own.append(self.pictures.owned(path, SCREEN_PIXELS, fill=True))
        if len(own) == 1:
            own *= 2
        return own or [self.pictures[f"slide-{number + 1}"] for number in range(SLIDES)]

    def _notices(self) -> None:
        for name in (*self.wiring.wiring.get("states", ()),
                     *(f"notice-{number}" for number in range(NOTICES))):
            words = self.words(name.replace("-", ".") if name.startswith("notice")
                               else f"state.{name}")
            bindings = self.bindings([])
            program = self.pages.notice(words, bindings)
            self.image.tables["screen"].put(name, Node("screen", {
                "kind": 0, "bindings": bindings,
                "targets": [Node("page", {"bindings": self.bindings([]),
                                          "program": program})]}))

    def _status_programs(self) -> None:
        """What the status bar draws: the clock, the USB mark, the battery, the signal."""
        put, places = self.image.tables["program"].put, self.pages.layout["bar"]

        def picture(role, place, act=None):
            on = self.pages.drawing()
            on.picture(self.pictures[f"status/{role}"], *places[place])
            if act:
                on.act(self.do(act))
            return on.end()

        def switch(variable, cases, ranges=(), act=None):
            on = self.pages.drawing()
            on.switch(variable, cases, ranges)
            if act:
                on.act(self.do(act))
            return on.end()
        put("clock", clock.program(self.pages, self.twelve))
        put("usb", switch("usb-power", [(0, picture("usb-off", "usb")),
                                       (1, picture("usb-on", "usb"))]))
        drawn = {role: picture(f"battery-{role}", "battery") for role in (
            "empty", "low", "half", "most", "full", "charged")}

        def every(period, *roles):
            """The roles in turn, ``period`` seconds each."""
            return switch("second", [], [
                (at, at + period - 1, drawn[roles[at // period % len(roles)]])
                for at in range(0, 60, period)])
        level = switch("battery", [(0, drawn["empty"]), (3, drawn["half"]), (4, drawn["most"])],
                       [(1, 2, drawn["low"]), (5, 7, drawn["full"])])
        charging = switch("battery", [(0, picture("battery-empty", "battery_blink")),
                                      (3, every(1, "full", "half", "most"))],
                          [(1, 2, every(4, "low", "empty")), (4, 7, every(4, "most", "full"))])
        put("battery", switch("charging", [(0, level), (3, drawn["charged"])],
                              [(1, 2, charging)]))
        if self.radio:
            put(RADIO, switch(RADIO, [(0, picture("radio-idle", "signal", "07:FFF2"))],
                              [(1, 3, picture("radio-sending", "signal", "07:FFF2"))],
                              "07:FFF2"))
        put("signal", switch("sending", [(0, picture("signal-idle", "signal", "07:FFFA"))],
                             [(1, 3, picture("signal-sending", "signal", "07:FFFA"))],
                             "07:FFFA"))

    # --- devices

    def _devices(self) -> None:
        """Each device's own screen, and on an 880 Pro its Sound and Picture screens."""
        for device in self.devices:
            name, bound = f"device-{device.index}", self._device_keys(device)
            shown = self._device_page(device, bound)
            opened = self._device_layouts(device, name, bound)
            self._command_screen(name, device.label, bound, shown, opened)

    def _device_keys(self, device) -> dict[str, list]:
        out = {}
        for command, slots in device.keys().items():
            for slot in slots:
                if slot in self.keypad.command_keys and command in device.spec["signals"]:
                    out.setdefault(slot, [("send", device.index, command)])
        return out

    def _device_page(self, device, bound) -> list[tuple[str, list]]:
        """The commands beside the screen's keys: the project's own page, else every one
        with a label that no hard key sends."""
        spec, known = device.spec, device.spec["signals"]
        if spec.get("screen_buttons") is not None:
            rows = [entry and (entry[1] or entry[0], entry[0])
                    for entry in project_devices.screen_buttons(spec)]
        else:
            sent = {steps[0][2]: key for key, steps in bound.items()}
            listed = [entry for entry in spec.get("commands") or [] if entry[0] in known]
            if not spec.get("commands"):
                listed = [[name, name] for name in known]
            rows = [(entry[0], entry[0]) for entry in listed
                    if (len(entry) < 2 or entry[1] != "") and not off_device_page(
                        self.keypad, entry[0], [sent[entry[0]]] if entry[0] in sent else [])]
        return [row and (row[0], [("send", device.index, row[1])]) for row in rows
                if row is None or row[1] in known]

    def _device_layouts(self, device, name, bound) -> dict[str, str]:
        from ... import activity_layouts
        if self.keypad.by_name("Sound") is None:
            return {}
        kinds = activity_layouts.device_kinds(device.spec)
        out = {kind: f"{name}-{kind}" for kind in kinds}
        for kind in kinds:
            layout = activity_layouts.device_layout(device.spec, kind)
            buttons = [(row[0], [("send", device.index, row[2])]) for row in
                       layout["soft_buttons"] if row[2] in device.spec["signals"]]
            self._command_screen(
                out[kind], self.words(f"layout.{kind}", name=device.label), bound, buttons,
                {**out, kind: name}, over=True)
        return out

    def _command_screen(self, name, title, bound, buttons, opened, over=False) -> None:
        """A device's screen: its buttons, its keys, and nothing for the keys it has none
        for, which would do what the activity behind it does. On a Sound or Picture screen
        (``over``) they do just that, as on Logitech's."""
        rows = [("06", "start tick-device"), ("07", "stop tick-device")]
        used = set(FLOW_ON_DEVICES)
        for key, steps in bound.items():
            rows.append((self.key(key), self.macro(steps, key=True)))
            used.add(key)
        for kind, key in LAYOUTS:
            if kind in opened:
                rows.append((self.key(key), f"screen {opened[kind]}"))
                used.add(key)
        if not over:
            silent = [self.key(key) for key in self.keypad.scans if key not in used]
            silent += self.codes
            rows.append((" ".join(silent), "00:0000"))
        self.list_screen(name, title, rows, self._buttons(buttons))

    def key(self, name: str) -> str:
        return f"{self.keypad.by_name(name):02x}"

    def _device_list(self, name: str, first=()) -> None:
        """The Devices list, those ``first`` before the others."""
        order = [self.devices[index] for index in dict.fromkeys(
            [*first, *range(len(self.devices))])]
        self.list_screen(
            name, self.words("devices.title"),
            [(self.key("Device"), "map home by location"), ("06", "start tick-menu"),
             ("07", "stop tick-menu")],
            [((device.label, self.icon("devices", device.spec.get("type")), None),
              [f"screen device-{device.index}", "set menu 1"]) for device in order],
            words=True, wide=self.one_column)

    # --- activities

    def _menus(self) -> None:
        count = len(self.activities)
        self._device_list("devices")
        cells = [((activity.label, self.icon("activities", activity.type), None),
                  [f"context activity-{number}", "set menu 0"])
                 for number, activity in enumerate(self.activities)]
        cells.append(((self.words("activities.options"), self.icon("system-options", None),
                       None), "screen options"))
        self.list_screen("activities", self.words("activities.title"), [
            (self.key("Activities"), "map home by location"), ("06", "start tick-menu"),
            ("07", "stop tick-menu")], cells, words=True, wide=self.one_column)
        self.map("activities", {0: "screen activities"})
        self.map("home", {0: "map home-of-activity by activity"})
        self.map("home-of-activity", {
            **{number: f"screen home-{number}" for number in range(count)},
            count: "map activities by location"})
        self.map("leave-activity", {0: f"set activity {count}"})
        self.map("resume", {0: "map context-of-activity by activity"})
        # none for Off: a note that shows when the cable comes out stays
        self.map("context-of-activity", {
            number: f"context activity-{number}" for number in range(count)})
        on = {}
        for cell in range(len(self.codes)):
            mark = self.pages.drawing()
            mark.invert(*self.pages.corner(cell), *self.pages.layout["cell"]["size"])
            on[cell] = mark.end()
        self.image.tables["map"].put("highlight", Node("value map", {
            "lead": 2, "cases": list(on.items()), "ranges": []}))

    def _activity(self, number: int, activity) -> None:
        name, home = f"activity-{number}", f"screen home-{number}"
        title = self.words("start.title", activity=activity.label)
        starting = self.page(self.background, title)
        self.pages.message(starting, self.words("start.wait"), "starting")
        self.pages.footer(starting)
        every = [self.key(key) for key in self.keypad.scans] + self.codes
        self.screen(f"{name}-starting", [
            (" ".join(dict.fromkeys(every)), "00:0000"), ("06", "start tick-main"),
            ("07", "stop tick-main")], [([], starting)])
        # the device it plays through, then the others it uses
        self._device_list(f"{name}-devices", [
            *([] if activity.control is None else [activity.control]), *activity.needs])
        shows = helping.activity_notes(self, name, title, home) if self.assistant else home
        ends = ["byte 2", ["either battery <= byte", "run show-battery-low", shows]]
        first_ends = ends
        if self.radio:           # started while the remote says how an update went
            shown = ["byte 1", ["if show-home == byte", home]]
            first_ends = [*ends[:1], [*ends[1][:2], shown]]
        inputs = [self.write(device, "input", value) for device, value in activity.inputs]
        start = [f"screen {name}-starting",
                 [self.write(device, "power", 1) for device in activity.on],
                 *inputs, *self.macro(activity.enter),
                 [self.write(device, "power", 0) for device in activity.off],
                 f"set activity {number}", ["3F:D000", first_ends]]
        # started once more it sends the same, but does not play again what is playing
        repeated = activity.enter[:-1] if activity.enter and _plays(activity.enter[-1]) \
            else activity.enter
        again = self.macro(repeated)
        help_ = helping.place(self, f"help-{number}", activity.label, home,
                              helping.questions(self, activity))
        rows = [("01", start), ("02", self.macro(activity.leave)), ("05", [*inputs, *again, ends]),
                (self.key("Device"), [f"screen {name}-devices", "set menu 1"]),
                (self.key("Help"), help_)]
        extra = []
        if activity.favourites:
            self._favourites(number, activity)
            shown = f"screen favourites-{number}"
            if "Media" in self.keypad.scans:
                rows.append((self.key("Media"), shown))
            else:                        # no key opens them: a button of the activity's does
                extra.append((self.words("favourites.button"), shown))
        for key, steps in activity.keys.items():
            rows.append((self.key(key), self.macro(steps, key=True)))
        self.image.tables["context"].put(name, self.bindings(rows))
        own = [("06", "start tick-menu"), ("07", "stop tick-menu")]
        opened = []
        for kind, key in LAYOUTS:
            if kind in activity.layouts:
                layout, screen = activity.layouts[kind], f"home-{number}-{kind}"
                opened.append((self.key(key), f"screen {screen}"))
                self.list_screen(
                    screen, self.words(f"layout.{kind}", name=activity.label),
                    [*own, (self.key(key), home),
                     *((self.key(bound), self.macro(steps, key=True))
                       for bound, steps in layout["keys"].items())],
                    self._buttons(layout["buttons"]))
        self.list_screen(f"home-{number}", activity.label, [*own, *opened],
                         [*self._buttons(activity.buttons), *extra])

    def _buttons(self, buttons) -> list:
        return [button and (button[0], self.macro(button[1], key=True))
                for button in buttons]

    def _favourites(self, number: int, activity) -> None:
        cells = []
        for place, entry in enumerate(activity.favourites, start=1):
            path = artwork.find(entry["image"], self.project.get("assets"))
            logo = None
            if path is not None:
                logo = self.pictures.owned(path, self.pages.layout["cell"]["size"])
            elif entry["image"]:
                self.skipped.append(backend_notes.no_logo(
                    tr("favourite {name}", name=repr(entry["label"])), entry["image"]))
            text = "" if logo else entry["label"] or self.words(
                "favourites.unnamed", number=place)
            cells.append(((text, None, logo), self.macro(entry["steps"], key=True)))
        rows, home = [("06", "start tick-menu"), ("07", "stop tick-menu"),
                      ("29", "07:FFF7")], f"screen home-{number}"
        if "Media" in self.keypad.scans:
            rows.append((self.key("Media"), home))
        else:
            cells.append((self.words("favourites.exit"), home))
        self.list_screen(f"favourites-{number}", self.words(
            "favourites.title", activity=activity.label), rows, cells, kind=1, words=True)

    # --- Off and the options

    def _off(self) -> None:
        if self.assistant:
            helping.off_notes(self)
        shown = self.after_off
        self.map("help-off", {0: helping.place(
            self, "help-off", self.words("off.help-title"), "map activities by location",
            helping.off_questions(self))})
        powers = [self.write(index, "power", 0) for index in self.off]
        self.map("power-off", {0: [powers] if powers else "00:0000"})
        # the tags matter only where a note over Off has keys of its own
        tag = "00/" if self.assistant else ""
        rows = [(f"{tag}01", ["map leave-activity by location",
                           ["byte 1", ["either usb-power == byte", "75:4664", shown]],
                           "map power-off by location"]),
                (f"{tag}05", [["byte 2", ["either battery <= byte", "run show-battery-low",
                                       shown]], "map power-off by location"]),
                (f"{tag}{self.key('Device')}", ["screen devices", "set menu 1"]),
                (f"{tag}{self.key('Help')}", "map help-off by location")]
        if self.assistant:
            rows.append((f"01/{self.key('Activities')}", "set assistant 1"))
        self.image.tables["context"].put("off", self.bindings(rows, wide=self.assistant))

    def _options(self) -> None:
        """System Options: the assistant on or off, the slide show, the time, and out."""
        words = self.words
        first = clock.place(self, self.year, self.twelve)
        choices = [(words("options.slides"), ["07:FFFB", [["07:FFFF", "set light 0"],
                                                          "screen menu-slide-1"]]),
                   (words("options.time"), f"screen {first}"),
                   (words("options.done"), "07:FFFE")]
        if self.assistant:
            choices.insert(0, ("", "map toggle-assistant by assistant"))
            self.map("toggle-assistant", {3: ["set assistant 1", "07:FFF7"]},
                     [(0, 2, ["set assistant 3", "07:FFF7"])])
        bindings = self.bindings([
            ("06", "start tick-options"), ("07", "stop tick-options"),
            (self.key("Help"), "00:0000"), *self.signals()])
        title, most = words("options.title"), len(self.codes) // 2
        chunks = [choices[at:at + most] for at in range(0, len(choices), most)]
        own = None
        if len(chunks) > 1:
            own = self.pages.drawing()
            self.pages.header(own, title, self.do("run tick"))
            own = own.end(after=bindings)
        after = None if own else bindings
        targets = []
        for number, chunk in enumerate(chunks):
            on = rest = self.page(self.background, title, header=own is None)
            if not chunk[0][0]:          # the assistant's row says what it is set to
                rest = self.pages.drawing()
            for place, (text, _steps) in enumerate(chunk):
                if text:
                    self.pages.row(rest, place, text)
            self.pages.footer(rest, number, len(chunks))
            then = own
            if rest is not on:
                then, branches = rest.end(then=own), {}
                for state in ("on", "off"):
                    branch = self.pages.drawing()
                    self.pages.row(branch, 0, words(f"options.assistant-{state}"))
                    branches[state] = branch.end(then=then)
                on.switch("assistant", [(3, branches["on"])], [(0, 2, branches["off"])])
            targets.append(Node("page", {
                "bindings": self.bindings([
                    (" ".join(self.codes[2 * place:2 * place + 2]), steps)
                    for place, (_text, steps) in enumerate(chunk)]),
                "program": on.end(then=then, after=after)}))
        self.image.tables["screen"].put("options", Node("screen", {
            "kind": 0, "bindings": bindings, "targets": targets}))

    # --- the rest of the image

    def _transitions(self) -> None:
        """What changing each device's variables sends."""
        for device in self.devices:
            for kind, name in device.variables.items():
                table = self.image.tables["variable"]
                table.nodes[table.names[name]].fields["transitions"] = devices.transitions(
                    device, kind, self.sender)

    def _count(self) -> None:
        if self.keypad.arch != arch10.ARCH:      # there the number of variables ends first
            limits.count("state_memory", tr("bytes of states, the remote's own among them"),
                         len(self.image.tables["variable"].nodes) + 1, rules.VARIABLE_BYTES,
                         tr("The project"), tr("Remove devices, or states of theirs."))
        for name, table in self.image.tables.items():
            # tr: {things} is a kind of record in the file, in English
            counted = tr("{things} of the image", things=f"{name}s")
            limits.count(f"{name}s", counted, len(table.nodes), table.most,
                         tr("The whole configuration"), tr("Remove activities or devices."))
        limits.count("characters", tr("different characters on the screens"),
                     len(self.fonts.codes), MOST_CODES, tr("The whole configuration"),
                     tr("Use fewer different letters in names."))

    def events(self) -> Node:
        return Node("event map", {
            "fallback": Number("screen", "notice-0"),
            "rows": [(event, Number("screen", f"notice-{event}")) for event in range(NOTICES)]})

    def device_table(self) -> Node:
        return Node("device table", {"targets": [
            Node("command table", {"targets": device.records}) for device in self.devices]})

    def header(self) -> Node:
        """The header: the platform's keys behind it, and every section."""
        tables, source = self.image.tables, self.wiring.wiring

        def table(kind, name):
            return Node(kind, {"targets": tables[name].nodes})
        if self.keypad.arch == arch10.ARCH:
            sections = arch10_building.sections(self, self.when)
            header = Node("header", {"constant": arch10.HEADER_CONSTANT, "sections": []})
            fonts, lists, count = 10, 12, arch10.SLOTS
        else:
            sections, fonts, lists, count = self._sections(), 7, 11, gspm.SECTION_COUNT
            header = Node("header", {"constant": gspm.HEADER_CONSTANT, "sections": []})
        every = self.bindings(source["every_screen"])
        every.after = header
        # last, once every list and every letter is known
        sections[fonts] = Node("font table", {"targets": self.fonts.nodes()})
        sections[lists] = table("action table", "list")
        header.fields["sections"] = [sections.get(number) for number in range(count)]
        header.fields["keys"] = every          # not a pointer the header has: they follow it
        return header

    def _sections(self) -> dict[int, Node]:
        """The 880's sections but for the lists and the fonts."""
        tables, source = self.image.tables, self.wiring.wiring

        def table(kind, name):
            return Node(kind, {"targets": tables[name].nodes})
        variables, wide = tables["variable"].nodes, 1
        return {
            0: self._names(), 1: Node("identity", {"skin": self.skin,
                                                   "version": IDENTITY_VERSION}),
            2: Node("log area", dict(LOG_AREA)), 3: Node("build date", dict(self.stamp)),
            4: self.events(), 5: self.device_table(), 6: table("screen table", "screen"),
            9: Node("actions", {"atoms": [self.do(source["opening"])]}),
            10: table("context table", "context"), 12: table("program table", "program"),
            13: table("timer table", "timer"),
            14: Node("variables", {"narrow": len(variables) - wide, "wide": wide,
                                   "again": len(variables) - wide, "targets": variables}),
            15: table("value map table", "map"),
            16: Node("parameter table", {"targets": [
                Node("parameters", {"values": values})
                for values in source["parameters"]]}),
            17: Node("number sender table", {"targets": []}), 18: Node("digit entries", {})}

    def _names(self) -> Node:
        records = [(0, 0, "Root"), (0, 1, "State"), (0, 2, "HarmonyAssistant")]
        numbers = self.image.tables["variable"].names
        records += sorted((1, numbers[name], shown)
                          for name, shown in self.variable_names.items())
        records += [(2, 0, "AssistantMenu"), (2, 1, "Show")]
        encoded = [(kind, number, shown.encode("latin-1", "replace").hex())
                   for kind, number, shown in records]
        size = 2 + 3 + sum(7 + len(raw) // 2 for _k, _n, raw in encoded) + 2
        return Node("names", {"records": encoded, "declared": size - 2})


def _from(value) -> int:
    return devices.FROM_ANY if value == "any" else value


def build(project: dict, directory, skin: int, **options) -> dict:
    """The image of a project, checked by the firmware's rules, and what was left out."""
    builder = Builder(project, directory, skin, **options)
    image = builder.build()
    rules.check(image)
    return {"image": image, "skipped": builder.skipped}
