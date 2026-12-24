"""Build a Harmony 1000 configuration from a project and the scaffold.

The scaffold (scaffolds/harmony-1000, made by tools/harmony_1000_scaffold.py) carries
Logitech's platform - the toolkit's classes, the theme, the fixed screens, a Context with
no devices or activities - and one of each screen a build makes, cut down to a single
button. A build writes the rest the way Logitech's server did:

- `SsIr.bin`: every command of every device, one sequence each (devices.py);
- in the Context, a power and an input state variable per device, whose transitions send
  what switches it (``<Device>_Power::0::1`` sends its on command and waits), and Off's
  list of devices to switch off;
- the activity list, one tile per activity: pressing it runs ``Processor.setMode`` with an
  ``Activity`` that sets those states - so only a device not already right gets a code -
  records which activity is running, opens its screen and binds its keys;
- each activity's screens (activity_screens.py), the notice shown while it starts, each
  device's screen of buttons, and the device lists;
- every lookup of the running activity - which screen the Activities key, the cradle and
  the slideshow come back to - with an entry per activity;
- every word of the fixed screens, in the project's language (catalogue.py), laid out
  (text.py);
- a theme's pictures and text colours, where the project names one (theming.py).

Format reference: docs/harmony_1000/generating.md
"""
from __future__ import annotations

import datetime
from pathlib import Path

from ...i18n import tr, trn
from ... import backend_notes, project_devices
from . import activities as activity_plan
from . import activity_screens, catalogue, config, jser, pictures, ssir_sequence, theming
from . import devices as device_lowering
from . import model as M
from . import text as T

ACTIVITY_STATE = "CurrentActivityState_0"
SLIDE_MS = 3000                   # how long each picture of Logitech's slideshow shows
LIST_SCREEN = "SelectActivity_DummyDefaultLocation"
TEMPLATES = ("SelectActivity", "SelectDevice", "Device", "Activity", "ActivityStarting",
             "HelpQuestion",
             "HelpInstruction", "AssistantInfo", "AssistantQuestion")
ANY = 65534                        # a transition "from any value", the same included
IMAGES = "themes/HarmonyDefault/Images/"
DEVICE_ICONS = {
    "Television": ("Television", "Projector", "Monitor", "TvDvd", "TvDvdVcr", "TvVcr",
                   "TvHdd"),
    "Receiver": ("Receiver", "Amplifier", "AudioVideoSwitch", "Cd", "Cassette", "CdJukebox",
                 "Dat", "CdRadioCassette", "DvdCdRadio", "Minidisc", "MusicServer",
                 "RadioTuner", "DvdVcrReceiver"),
    "DvdCd": ("DvdCd", "DvdCdGame", "DvdRecorder", "DvdVcr", "DvdrVcr", "Laserdisc"),
    "Pvr": ("Pvr",),
    "MediaCenterPC": ("Computer", "Laptop", "MediaCenterPC"),
    "Light": ("Light", "HomeAppliance"),
    "ClimateControl": ("ClimateControl",),
}
GRID_X = (25, 115, 205)            # the activity list's three columns, without a pager
PAGED_X = (46, 136, 226)           # beside a pager, as the device list has
GRID_Y = (47, 137)
TILE_LINES = 2                     # a tile's name, under its picture


BACKGROUND = f"{IMAGES}DefaultBackground (320x240).png"
# the texts under the timeout slider's ends: flush with them, at the top of their boxes
SLIDER_ENDS = ("backlight.shortest", "backlight.longest")
SCREEN, SLIDES = (320, 240), 8                 # the owner's own pictures, and how many


def device_icon(kind) -> str:
    for icon, kinds in DEVICE_ICONS.items():
        if kind in kinds:
            return f"{IMAGES}devices/{icon}.png"
    return f"{IMAGES}devices/Satellite.png"


def activity_icon(kind) -> str:
    kind = str(kind or "")
    if kind == "VirtualPvr":
        name = kind
    elif "Tele" in kind or "Tv" in kind or "TV" in kind:
        name = "VirtualTelevisionN"
    elif any(word in kind for word in ("Dvd", "Movie", "Video", "Film")):
        name = "VirtualDvd"
    else:
        name = "VirtualGeneric"
    return f"{IMAGES}activities/{name}.png"


def java_hash(text: str) -> int:
    value = 0
    for unit in jser.encode_mutf8(text).decode("utf-8", "surrogatepass"):
        value = (31 * value + ord(unit)) & 0xFFFFFFFF
    return value


class Scaffold:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        templates = self.directory / "templates"
        if not (templates / "userconfiguration.bin").is_file():
            raise ValueError(f"{directory} is not a Harmony 1000 scaffold")
        self.context = jser.read_object((templates / "userconfiguration.bin").read_bytes())
        self.menus = {path.stem: jser.read_object(path.read_bytes())
                      for path in sorted((templates / "menu").glob("*.bin"))}
        self.metrics = T.Metrics.load(self.directory / "metrics.json")
        self.platform = sorted(
            (path.relative_to(self.directory / "jar").as_posix(), path)
            for path in (self.directory / "jar").rglob("*") if path.is_file())


# -- reading and writing the toolkit's screens ----------------------------------------------------

def utf(text: str) -> bytes:
    raw = jser.encode_mutf8(text)
    return len(raw).to_bytes(2, "big") + raw


def items_of(array_list) -> list:
    return [x for x in array_list.custom() if isinstance(x, jser.JObject)]


def set_items(array_list, items) -> None:
    items = list(items)
    array_list.data[0].values["size"] = len(items)
    array_list.data[0].annotation = [max(len(items), 10).to_bytes(4, "big")] + items


def container(menu):
    return menu.external[10]


def pages(menu) -> list:
    return items_of(container(menu).external[3])


def image(value, index: int | None) -> None:
    value.external = [b"\x00"] if index is None else [b"\x01" + index.to_bytes(4, "big")]


def point(value, x: int, y: int) -> None:
    value.data[0].values.update({"x": x, "y": y})


def _shows_a_screen(step) -> bool:
    """Whether a start step only changes the menu, through a lookup by location."""
    act = M.action(step)
    if act.name != "Lookup.fromState":
        return False
    entries = [entry for _key, entry in M.lookup_table(act.operands[0])]
    return bool(entries) and all(M.is_a(entry, "action.Action")
                                 and M.action(entry).name == "Menu.changeMenu"
                                 for entry in entries)


class Builder:
    def __init__(self, project: dict, directory: Path, *, library=None, profile=None,
                 theme: Path | None = None):
        if profile is None or not getattr(profile, "activity_screens", None):
            from ... import remotes
            profile = remotes.get("harmony-1000")
        self.profile = profile
        self.pictures: dict[str, bytes] = {}      # the owner's, by name under image/
        self.project = project
        self.scaffold = Scaffold(directory)
        self.look = theming.look(directory, theme)
        self.look.dress(self.scaffold)
        self.words = catalogue.for_project(project)
        self.metrics = self.scaffold.metrics
        self.kit = M.Kit.collect(self.scaffold.context, *self.scaffold.menus.values())
        self.devices, self.skipped = device_lowering.lower(project, library=library)
        self.activities, self.off, skipped = activity_plan.plan(
            project, self.devices, profile)
        self.skipped += skipped + self.look.notes
        if catalogue.fell_back(project):
            self.skipped.append(backend_notes.words_in_english())
        # The devices in the order of their numbers in SsIr.bin, which is Off's order. The
        # firmware keeps a queue for each device: it sends the first one's code, then goes
        # round the others by number, whatever order they were asked in.
        self.sent_order = project_devices.in_off_order(
            project, list(range(len(self.devices))),
            key=lambda index: self.devices[index].spec.get("id"))
        self.number = {index: n for n, index in enumerate(self.sent_order)}
        self.shared: dict = {}
        self.page_id = 0
        self.menus: dict[str, jser.JObject] = {}
        self._check_names()

    def _check_names(self) -> None:
        for kind, names in (("device", [d.label for d in self.devices]),
                            ("activity", [a.label for a in self.activities])):
            seen = set()
            for name in names:
                if name.casefold() in seen:
                    raise ValueError(f"two {kind}s are called {name!r}; a Harmony 1000 "
                                     f"tells its {kind}s apart by name")
                seen.add(name.casefold())

    # -- small objects, shared as Logitech's server shares them --
    def once(self, key, make):
        if key not in self.shared:
            self.shared[key] = make()
        return self.shared[key]

    def action(self, name, *operands):
        return self.once(("action", name) + tuple(
            ("state", M.state_name(o)) if M.is_a(o, "state.StateVariable") else
            o if isinstance(o, (int, str, type(None))) else id(o) for o in operands),
            lambda: self.kit.action(name, *operands))

    def run(self, steps) -> jser.JObject:
        """Steps as an ActionList: sends, waits, an input set."""
        out = []
        for step in steps:
            if step[0] == "send":
                out.append(self.action("Infrared.send", self.number[step[1]],
                                       step[2]))
            elif step[0] == "wait":
                if step[2] > 0:
                    out.append(self.action("Infrared.delay", self.number[step[1]],
                                           step[2]))
            elif step[0] == "input":
                out.append(self.action("State.setValue", self.input_states[step[1]], step[2]))
        return self.kit.action_list(out)

    def press(self, steps) -> jser.JObject:
        """A key's or button's steps; one ActionList for each distinct press."""
        return self.once(("press", tuple(steps)), lambda: self.run(steps))

    # -- the Context --
    def context(self) -> jser.JObject:
        context = self.scaffold.context
        states = context.values()["m_states"]
        self.system = {M.state_name(s): s for s in states.items}
        n = len(self.activities)
        activity = self.system[ACTIVITY_STATE].data[0].values
        activity["m_maxVal"], activity["m_currentValue"] = n + 1, n
        self.power_states, self.input_states = {}, {}
        made = []
        for device in self.devices:
            stem = device.variable
            uid = java_hash(device.label).to_bytes(8, "big")
            if device.power:
                name = f"{stem}_Power"
                variable = self.kit.state_variable(
                    name, uid + java_hash(name).to_bytes(4, "big"), 0, 2,
                    {(0, 1): self.run(device.power["on"]),
                     (1, 0): self.run(device.power["off"])})
                self.power_states[device.index] = variable
                made.append(variable)
            if device.inputs:
                name = f"{stem}_Input"
                values = device.inputs["values"]
                transitions = {}
                if "direct" in device.inputs:
                    for value, chosen in enumerate(device.inputs["direct"]):
                        transitions[(ANY, value)] = self.run(chosen or [])
                else:
                    count = len(values)
                    ahead, back = device.inputs["next"], device.inputs["previous"]
                    for source in range(count):
                        for target in range(count):
                            if source == target:
                                continue
                            forward, behind = (target - source) % count, (source - target) % count
                            body = (back * behind if back and behind < forward
                                    else ahead * forward)
                            transitions[(source, target)] = self.run(
                                device.inputs["start"] + body + device.inputs["finish"])
                variable = self.kit.state_variable(
                    name, uid + java_hash(name).to_bytes(4, "big"), 0, len(values),
                    transitions)
                self.input_states[device.index] = variable
                made.append(variable)
        states.items = list(states.items) + made
        # Off: every device it switches off
        off_activity = next(v for v in M.walk(context) if M.is_a(v, "base.Activity"))
        filled = False
        for value in M.walk(off_activity.external[0]):
            if M.is_a(value, "base.lut.ActionLookupTable"):
                for _key, entry in M.lookup_table(value):
                    if M.is_a(entry, "action.ActionList") and not M.action_list(entry):
                        set_items(entry.external[0], [
                            self.action("State.setValue", self.power_states[i], 0)
                            for i in self.off])
                        filled = True
        if not filled:
            raise ValueError("the scaffold's Off has no list of devices to switch off")
        return context

    # -- what is the same in every stream --
    def adapt(self, root) -> None:
        """A scaffold stream for this build: Off numbered after the activities, every
        lookup of the running activity given an entry for each, its state variables the
        Context's."""
        n = len(self.activities)
        tables = set()
        for value in list(M.walk(root)):
            if not M.is_a(value, "action.Action"):
                continue
            act = M.action(value)
            if act.name == "Lookup.fromState" and \
                    M.state_name(act.operands[1]) == ACTIVITY_STATE and \
                    id(act.operands[0]) not in tables:
                tables.add(id(act.operands[0]))
                table = act.operands[0]
                (_key, off), = M.lookup_table(table)
                pairs = [(self.kit.integer(i), self.action(
                    "Menu.changeMenu", f"{a.label}_Default"))
                    for i, a in enumerate(self.activities)]
                pairs.append((self.kit.integer(n), off))
                part = next(p for p in table.data if "m_exactMatches" in p.values)
                part.values["m_exactMatches"] = self.kit.hash_map("java.util.HashMap", pairs)
            if act.name in ("State.setValue", "State.forceValue", "State.evaluate") and \
                    M.state_name(act.operands[0]) == ACTIVITY_STATE:
                at = 2 if act.name == "State.evaluate" else 1
                if M.integer_value(act.operands[at]) == 0:
                    value.external[1].items[at] = self.kit.integer(n)
        system = self.system

        def swap(value):
            if M.is_a(value, "state.StateVariable") and M.state_name(value) in system:
                return system[M.state_name(value)]
            return value
        if root is not self.scaffold.context:
            M.substitute(root, swap)

    # -- words --
    def lay_out(self, render, words: str, place: str | None = None,
                most: int | None = None) -> None:
        values = render.data[0].values
        font = values["m_font"].items[0]
        style = font.values()
        box = values["m_TextOffsets"].values()
        place = place or (T.TOP if values.get("m_textAlignY") == 0 else T.CENTRE)
        lines, xs, ys = T.layout(self.metrics, words,
                                 T.Box(box["x"], box["y"], box["width"], box["height"]),
                                 style["size"], bool(style["style"] & 1), place, most)
        self.look_for_boxes(words)
        values["m_wholeText"] = jser.JString(words)
        values["m_Text"] = jser.JArray(values["m_Text"].desc, [jser.JString(s) for s in lines])
        values["m_textLineX"] = jser.JArray(values["m_textLineX"].desc, list(xs))
        values["m_textLineY"] = jser.JArray(values["m_textLineY"].desc, list(ys))
        values["m_font"] = jser.JArray(values["m_font"].desc, [font] * len(lines))
        values["m_lines"] = len(lines)

    def _flush(self, render, right: bool) -> None:
        """Move a line laid out in the middle of its box to its left or right edge."""
        values = render.data[0].values
        style, box = values["m_font"].items[0].values(), values["m_TextOffsets"].values()
        spare = box["width"] - self.metrics.width(str(values["m_Text"].items[0]),
                                                  style["size"], bool(style["style"] & 1))
        values["m_textLineX"] = jser.JArray(values["m_textLineX"].desc,
                                            [box["x"] + (spare if right else 0)])

    def look_for_boxes(self, words: str) -> None:
        missing = self.metrics.missing(words)
        said = tr("{text}: the remote's font has no {letters}; it draws a box", text=repr(words),
                  letters=repr("".join(sorted(missing))))
        if missing and said not in self.skipped:       # once, however many screens show it
            self.skipped.append(said)

    def translate(self, root) -> None:
        for value in M.walk(root):
            if value.classname.endswith("FontRenderImp"):
                said = value.values().get("m_wholeText")
                words = self.words.marked(str(said)) if said is not None else None
                if words is not None and str(said)[len(catalogue.MARK):] in SLIDER_ENDS:
                    self.lay_out(value, words, T.TOP)
                    self._flush(value, right=str(said).endswith(".longest"))
                elif words is not None:
                    self.lay_out(value, words)
            elif value.classname.endswith("PageChangerImp"):
                for part in value.data:
                    if "m_format" in part.values:
                        words = self.words("pages.format")
                        self.look_for_boxes(words)
                        part.values["m_format"] = jser.JString(words)

    # -- screens --
    def image_index(self, name: str) -> int:
        table = self.scaffold.context.values()["m_imageStrings"].values()["m_fileNames"]
        for index, found in enumerate(table.items):
            if found == name:
                return index
        if name not in self.pictures and not any(
                path == f"image/{name}" for path, _file in self.scaffold.platform):
            raise ValueError(f"the scaffold's theme has no picture {name}")
        table.items.append(jser.JString(name))
        return len(table.items) - 1

    def logo(self, name, where: str) -> str | None:
        """A favourite's picture as the configuration carries it, or None and a note."""
        return self.picture(name, tr("favourite {name}", name=repr(where)),
                            activity_screens.LOGO_SIZE)

    def picture(self, name, where: str, size: tuple[int, int]) -> str | None:
        """One of the owner's pictures, put in the configuration (pictures.py): its name
        there, or None, with a note, when it cannot be had."""
        try:
            stored, data = pictures.prepared(name, size, self.project.get("assets"))
        except (OSError, ValueError) as exc:
            self.skipped.append(tr("{place}: {reason}; it is shown without its picture",
                                   place=where, reason=exc))
            return None
        self.pictures[stored] = data
        return stored

    def next_page(self) -> int:
        self.page_id += 1
        return self.page_id

    def template(self, name):
        """A fresh copy of a template screen, already adapted to this build."""
        return M.clone(self.scaffold.menus[name],
                       keep=lambda v: M.is_a(v, "state.StateVariable"))

    def fill(self, menu, name: str, entries: list, place, *, per_page: int, button: int):
        """Give `menu` a page for every `per_page` of `entries`: each a copy of the
        template's first page, its button (item `button`) replaced by one copy of it per
        entry, `place`d; a None entry leaves its place empty."""
        menu.external[0] = utf(name)
        first = pages(menu)[0]
        made = []
        chunks = [entries[i:i + per_page] for i in range(0, len(entries), per_page)] or [[]]
        for chunk in chunks:
            page = M.clone(first, keep=lambda v: M.is_a(v, "state.StateVariable"))
            items = items_of(page.external[5])
            template = items[button]
            new = []
            for slot, entry in enumerate(chunk):
                if entry is None:
                    continue
                item = M.clone(template, keep=lambda v: M.is_a(v, "state.StateVariable"))
                place(item, slot, entry)
                new.append(item)
            set_items(page.external[5], items[:button] + new + items[button + 1:])
            page.external[7] = self.kit.integer(self.next_page())
            made.append(page)
        set_items(container(menu).external[3], made)
        return made

    def tile(self, item, x, y, label, icon, action) -> None:
        values = item.data[0].values
        point(values["m_location"], x, y)
        image(values["m_IconImage"], self.image_index(icon))
        values["m_action"] = action
        self.lay_out(values["m_FontRender"], label, T.BOTTOM_UP, most=TILE_LINES)

    def activity_list(self):
        menu = self.template("SelectActivity")
        paged = len(self.activities) > 6
        if paged:
            # a pager and its frame from the device list, as Logitech's paged grids have
            lister = self.template("SelectDevice")
            extra = [item for item in items_of(lister.external[7])
                     if item.classname.endswith("PageChangerImp") or (
                         item.classname.endswith("LabelImp")
                         and item.values()["m_location"].values()["y"] == 75)]
            set_items(menu.external[7], items_of(menu.external[7]) + extra)
        columns = PAGED_X if paged else GRID_X

        def place(item, slot, entry):
            index, activity = entry
            action = self.kit.action_list([
                self.kit.action("Processor.setMode", self.activity_objects[index]),
                self.action("State.setValue", self.system["CurrentDisplayObject"], 0)])
            self.tile(item, columns[slot % 3], GRID_Y[slot // 3], activity.label,
                      activity_icon(activity.type), action)
        # its page: the home button, the tile, the Options button
        self.fill(menu, LIST_SCREEN, list(enumerate(self.activities)), place, per_page=6,
                  button=1)
        return menu

    def device_list(self, name: str, order: list[int]):
        menu = self.template("SelectDevice")

        def place(item, slot, index):
            device = self.devices[index]
            action = self.kit.action_list([
                self.action("Menu.changeMenu", f"Device_{device.label}_default"),
                self.action("State.setValue", self.system["CurrentDisplayObject"], 1)])
            self.tile(item, PAGED_X[slot % 3], GRID_Y[slot // 3], device.label,
                      device_icon(device.spec.get("type")), action)
        # its page: the tile, then Back
        self.fill(menu, f"SelectDevice_{name}", order, place, per_page=6, button=0)
        return menu

    def device_page(self, device):
        """A device's screen: its commands, nine to a page, and its hard keys."""
        menu = self.template("Device")
        for item in items_of(menu.external[7]):
            render = item.values().get("m_FontRender")
            if item.classname.endswith("LabelImp") and render is not None and \
                    render.values().get("m_font") is not None:
                self.lay_out(render, device.label)

        def place(item, slot, entry):
            values = item.data[0].values
            point(values["m_location"], activity_screens.BUTTONS_X[slot % 3],
                  activity_screens.BUTTONS_Y[slot // 3])
            values["m_action"] = self.press([device.send(entry[0], device.label),
                                             device.wait(100)])
            self.lay_out(values["m_FontRender"], entry[1] or entry[0])
        self.fill(menu, f"Device_{device.label}_default", device.page(), place, per_page=9,
                  button=0)
        bindings = []
        for slot, event in device_lowering.KEY_EVENTS.items():
            # every key does something here, so none falls through to the activity
            action = (self.press([device.send(device.slots[slot], device.label),
                                  device.wait(100)])
                      if slot in device.slots else self.action("Processor.noop"))
            bindings.append(self.kit.binding(self.kit.event(event), action))
        menu.external[5] = self.kit.binding_list(bindings)
        return menu

    def starting_page(self, activity):
        """The notice an activity shows while its devices are switched, its keys and the
        dock doing nothing, as Logitech's server wrote it from 2019 at the latest."""
        menu = self.template("ActivityStarting")
        menu.external[0] = utf(f"{activity.label}_ActivityStarting")
        name = next(render for render in self._boxed_labels(menu)
                    if not render.values().get("m_wholeText"))
        self.lay_out(name, activity.label)
        return menu

    # -- the Help flow and the Remote Assistant (docs/harmony_1000/help.md) --
    def clone_template(self, template: str, name: str):
        menu = M.clone(self.scaffold.menus[template],
                       keep=lambda v: M.is_a(v, "state.StateVariable"))
        menu.external[0] = utf(name)
        return menu

    def _page_items(self, menu) -> list:
        return items_of(pages(menu)[0].external[5])

    def _boxed_labels(self, menu) -> list:
        """A screen's text labels, in order (a title, then a prompt); the blank spacers
        that carry no text box are left out."""
        out = []
        for item in self._page_items(menu):
            if not item.classname.endswith("LabelImp"):
                continue
            render = item.data[0].values.get("m_FontRender")
            box = render.data[0].values.get("m_TextOffsets") if render is not None else None
            if box is not None and box.values().get("width"):
                out.append(render)
        return out

    def _body_buttons(self, menu) -> list:
        return [i for i in self._page_items(menu) if i.classname.endswith("ButtonImp")]

    def _set_button(self, button, text: str, action) -> None:
        button.data[0].values["m_action"] = action
        self.lay_out(button.data[0].values["m_FontRender"], text)

    def _close(self, menu, home: str) -> None:
        """Wire a Help screen's top-bar button: it says Close and leaves the flow."""
        for item in M.walk(menu):
            action = item.data[0].values.get("m_action") if (
                M.is_a(item, "menu.menuitem.model.ButtonImp") and item.data) else None
            if isinstance(action, jser.JObject) and action.classname.endswith("Event") and \
                    M.event(action)[0] == "Virtual_ButtonClick_Help":
                self.lay_out(item.data[0].values["m_FontRender"], self.words("help.close"))
        menu.external[5] = self.kit.binding_list([self.kit.binding(
            self.kit.event("Virtual_ButtonClick_Help"),
            self.action("Menu.changeMenu", home))])

    def _resend_on_show(self, menu, resend: list) -> None:
        if not resend:
            return
        existing = M.binding_list(menu.external[5])
        existing.append(self.kit.binding(self.kit.event("CurrentMenuStatus", 1),
                                         self.run(resend)))
        menu.external[5] = self.kit.binding_list(existing)

    def _resend_then(self, resend: list, target: str):
        nav = self.action("Menu.changeMenu", target)
        if not resend:
            return nav
        return self.kit.action_list([self.run(resend),
                                     self.kit.action("Infrared.flush", 0, 0, nav)])

    def phrase(self, key: str, device=None, value=None) -> str:
        """A catalogue message with the device's and input's names put in."""
        text = self.words(key)
        if device is not None:
            text = text.replace("%$", device)
        if value is not None:
            text = text.replace("%#", value)
        return text

    def help_question(self, name, title, prompt, *, no, yes, resend, home):
        menu = self.clone_template("HelpQuestion", name)
        self._close(menu, home)
        self._resend_on_show(menu, resend)
        title_label, prompt_label = self._boxed_labels(menu)
        self.lay_out(title_label, title)
        self.lay_out(prompt_label, prompt)
        down, up = self._body_buttons(menu)          # the template's order: No, then Yes
        self._set_button(down, self.words("common.no"), no)
        self._set_button(up, self.words("common.yes"), yes)
        return menu

    def help_instruction(self, name, title, prompt, *, home, go):
        menu = self.clone_template("HelpInstruction", name)
        self._close(menu, home)
        title_label, prompt_label = self._boxed_labels(menu)
        self.lay_out(title_label, title)
        self.lay_out(prompt_label, prompt)
        self._set_button(self._body_buttons(menu)[0], self.words("common.ok"), go)
        return menu

    def help_screens(self, prefix: str, home: str, steps: list, title: str) -> dict:
        """Every screen of one Help flow: a confirmation that re-sends the whole start,
        then a step for each device the start touched."""
        prompts = {"power-on": ("help.power-on", "help.power-on-now"),
                   "power-off": ("help.power-off", "help.power-off-now"),
                   "input": ("help.input", "help.input-now")}
        menus = {}

        def tag(step):
            return {"power-on": "PowerOn", "power-off": "PowerOff"}.get(
                step.kind) or f"SetInput {step.input_name}"

        def main(i):            # where a step says "yes" / where the step before leads on
            return f"{prefix}_Synchronize_Step{i}_{steps[i - 1].label}_{tag(steps[i - 1])}" \
                   ".Main" if 1 <= i <= len(steps) else home

        for i, step in enumerate(steps, start=1):
            base = f"{prefix}_Synchronize_Step{i}_{step.label}_{tag(step)}"
            ask, ask_now = prompts[step.kind]
            prompt = self.phrase(ask, step.label, step.input_name)
            if step.sure:
                menus[f"{base}.Main"] = self.help_instruction(
                    f"{base}.Main", title,
                    self.phrase("help.input-sure" if step.kind == "input" else
                                "help.power-on-sure", step.label, step.input_name),
                    home=home, go=self.action("Menu.changeMenu", main(i + 1)))
                continue
            menus[f"{base}.Main"] = self.help_question(
                f"{base}.Main", title, prompt, home=home, resend=step.resend,
                no=self._resend_then(step.resend, f"{base}.NowWorking"),
                yes=self.action("Menu.changeMenu", main(i + 1)))
            menus[f"{base}.NowWorking"] = self.help_question(
                f"{base}.NowWorking", title,
                self.phrase(ask_now, step.label, step.input_name), home=home, resend=[],
                no=self._resend_then(step.resend, f"{base}.Working"),
                yes=self.action("Menu.changeMenu", f"{base}.Confirmation"))
            menus[f"{base}.Working"] = self.help_question(
                f"{base}.Working", title, prompt, home=home, resend=[],
                no=self._resend_then(step.resend, f"{base}.NowWorking"),
                yes=self.action("Menu.changeMenu", f"{base}.Confirmation"))
            menus[f"{base}.Confirmation"] = self.help_question(
                f"{base}.Confirmation", title, self.words("help.resolved"), home=home,
                resend=[], no=self.action("Menu.changeMenu", main(i + 1)),
                yes=self.action("Menu.changeMenu", home))
        whole = [part for step in steps for part in step.resend]
        menus[f"{prefix}_Synchronize_Step0_Confirmation"] = self.help_question(
            f"{prefix}_Synchronize_Step0_Confirmation", title, self.words("help.resolved"),
            home=home, resend=whole, no=self.action("Menu.changeMenu", main(1)),
            yes=self.action("Menu.changeMenu", home))
        return menus

    def assistant_info(self, name, key, action):
        menu = self.clone_template("AssistantInfo", name)
        self.lay_out(self._boxed_labels(menu)[0], self.words(key))
        self._set_button(self._body_buttons(menu)[0], self.words("common.ok"), action)
        return menu

    def assistant_question(self, name, key, *, yes, no):
        menu = self.clone_template("AssistantQuestion", name)
        self.lay_out(self._boxed_labels(menu)[0], self.words(key))
        first, second = self._body_buttons(menu)     # the template's order: Yes, then No
        self._set_button(first, self.words("common.yes"), yes)
        self._set_button(second, self.words("common.no"), no)
        return menu

    def assistant_screens(self, prefix: str, home: str, *, off: bool) -> dict:
        check = "assistant.check-off" if off else "assistant.check-devices"
        first = "assistant.welcome" if off else "assistant.configured"
        go = lambda name: self.action("Menu.changeMenu", name)  # noqa: E731
        return {
            f"{prefix}_HarmonyAssistant_Basic1": self.assistant_info(
                f"{prefix}_HarmonyAssistant_Basic1", first,
                go(f"{prefix}_HarmonyAssistant_Basic2")),
            f"{prefix}_HarmonyAssistant_Basic2": self.assistant_info(
                f"{prefix}_HarmonyAssistant_Basic2", check, go(home)),
            f"{prefix}_HarmonyAssistant_Normal": self.assistant_info(
                f"{prefix}_HarmonyAssistant_Normal", check,
                go(f"{prefix}_HarmonyAssistant_Normal_Suppress")),
            f"{prefix}_HarmonyAssistant_Normal_Suppress": self.assistant_question(
                f"{prefix}_HarmonyAssistant_Normal_Suppress", "assistant.hide",
                yes=go(f"{prefix}_HarmonyAssistant_Normal_Suppress_Info"), no=go(home)),
            f"{prefix}_HarmonyAssistant_Normal_Suppress_Info": self.assistant_info(
                f"{prefix}_HarmonyAssistant_Normal_Suppress_Info", "assistant.hide-info",
                go(home)),
        }

    def assistant_choice(self, prefix: str, otherwise):
        """On an activity start, the action that shows the right Assistant screen for the
        Remote Assistant setting; when it is off, `otherwise` (a screen name, or the action
        the start would otherwise take)."""
        hav = self.system["HarmonyAssistantVisibility"]
        go = lambda name: self.action("Menu.changeMenu", name)  # noqa: E731
        off = otherwise if isinstance(otherwise, jser.JObject) else go(otherwise)
        chain = self.kit.action("State.evaluate", hav, 0, 2,
                                go(f"{prefix}_HarmonyAssistant_Normal"), off)
        chain = self.kit.action("State.evaluate", hav, 0, 1,
                                go(f"{prefix}_HarmonyAssistant_Basic1"), chain)
        return self.kit.action("State.evaluate", hav, 0, 0,
                               go(f"{prefix}_HarmonyAssistant_Basic2"), chain)

    def wire_off(self, context) -> None:
        """Give Off the Help key and the Remote Assistant: its start shows the right
        Assistant screen, falling back to the screen it showed before (the dock's), and
        its Help key opens the Off Help flow."""
        off = next(v for v in M.walk(context) if M.is_a(v, "base.Activity"))
        enter = off.external[0]
        steps = M.action_list(enter)
        # The step that shows Off's screen - a lookup by location whose entry changes the
        # menu - is where the Assistant goes, as in Logitech's own configurations. Not
        # the last step: that is the lookup switching every device off, and replacing it
        # left Off switching nothing off.
        at = next(i for i, step in enumerate(steps) if i and _shows_a_screen(step))
        steps[at] = self.assistant_choice("PowerOff", steps[at])
        set_items(enter.external[0], steps)
        bindings = M.binding_list(off.external[3])
        bindings.append(self.kit.binding(
            self.kit.event("Virtual_ButtonClick_Help"),
            self.action("Menu.changeMenu", "PowerOff_Synchronize_Step0_Confirmation")))
        off.external[3] = self.kit.binding_list(bindings)

    def activity_objects_made(self) -> list:
        out = []
        n = len(self.activities)
        current = self.system[ACTIVITY_STATE]
        battery = self.system["BatteryNagActive"]
        for index, activity in enumerate(self.activities):
            power, rest_off = (self.kit.action_list(
                [self.action("State.setValue", self.power_states[i], value) for i in chosen])
                for chosen, value in ((activity.on, 1), (activity.off, 0)))
            inputs = self.run(activity.enter)
            # the Remote Assistant decides the first screen: a prompt, or the activity
            screen = self.assistant_choice(activity.label, f"{activity.label}_Default")
            nag = self.action("State.setValue", battery, 3)
            # the notice first; then what it uses on and set, before the rest goes off, as in
            # Logitech's starts; the screen once everything before it has been sent
            start = self.kit.action_list([
                self.action("Menu.changeMenu", f"{activity.label}_ActivityStarting"),
                power, inputs, rest_off, self.action("State.setValue", current, index),
                self.kit.action("Infrared.flush", 0, 0,
                                self.kit.action_list([screen, nag]))])
            reenter = self.kit.action_list([inputs, screen, nag])
            keys = [self.kit.binding(self.kit.event(event), self.press(steps))
                    for event, steps in activity.keys.items()]
            keys.append(self.kit.binding(
                self.kit.event("Virtual_ButtonClick_Device"),
                self.kit.action_list([
                    self.action("Menu.changeMenu", f"SelectDevice_{activity.label}"),
                    self.action("State.setValue", self.system["CurrentDisplayObject"], 1)])))
            keys.append(self.kit.binding(
                self.kit.event("Virtual_ButtonClick_Help"),
                self.action("Menu.changeMenu",
                            f"{activity.label}_Synchronize_Step0_Confirmation")))
            out.append(self.kit.activity(start, self.run(activity.leave), reenter, keys))
        assert len(out) == n
        return out

    def assistant_value(self) -> int:
        """The Remote Assistant setting as the state's value: 1 Basic, 2 Normal (the
        default), 3 off. Not remembered, so a build sets what the owner chose."""
        setting = (self.project.get("settings") or {}).get("remote_assistant")
        if setting in (False, "off", "none", "hidden", "never"):
            return 3
        if setting in ("basic", "simple"):
            return 1
        return 2

    # -- the whole build --
    def build(self) -> config.Configuration:
        context = self.context()
        self.system["HarmonyAssistantVisibility"].data[0].values["m_currentValue"] = \
            self.assistant_value()
        self.adapt(context)
        fixed = {name: menu for name, menu in self.scaffold.menus.items()
                 if name not in TEMPLATES}
        for menu in self.scaffold.menus.values():
            self.adapt(menu)
        self.activity_objects = self.activity_objects_made()

        menus = {LIST_SCREEN: self.activity_list()}
        for activity in self.activities:
            home = f"{activity.label}_Default"
            menus[home] = activity_screens.ActivityScreens(
                self, activity, self.profile).menu(home)
            menus[f"{activity.label}_ActivityStarting"] = self.starting_page(activity)
            menus[f"SelectDevice_{activity.label}"] = self.device_list(
                activity.label, activity.devices)
            menus.update(self.assistant_screens(activity.label, home, off=False))
            menus.update(self.help_screens(
                activity.label, home,
                activity_plan.help_plan(activity, self.devices), activity.label))
        # Off has its own Help (switching each device off) and Assistant
        menus.update(self.assistant_screens("PowerOff", LIST_SCREEN, off=True))
        menus.update(self.help_screens(
            "PowerOff", LIST_SCREEN, activity_plan.help_plan_off(self.off, self.devices),
            self.words("help.off-title")))
        self.wire_off(context)
        everything = list(range(len(self.devices)))
        menus["SelectDevice_PowerOff"] = self.device_list("PowerOff", everything)
        menus["SelectDevice_DummyDefaultLocation"] = self.device_list(
            "DummyDefaultLocation", everything)
        for device in self.devices:
            menus[f"Device_{device.label}_default"] = self.device_page(device)
        menus.update(fixed)
        self.own_slideshow(menus)
        self.slideshow_speed(menus)
        self.own_background(menus)
        for menu in menus.values():
            self.translate(menu)
        self.translate(context)
        context.values()["m_menuContext"].data[0].values["m_numMenus"] = len(menus)
        return self.assemble(context, menus)

    def own_background(self, menus) -> None:
        """The owner's picture behind every screen the theme's default is behind: how
        Logitech's server put one there."""
        name = (self.project.get("settings") or {}).get("background_picture")
        stored = self.picture(name, tr("the background"), SCREEN) if name else None
        if stored is None:
            return
        default, own = self.image_index(BACKGROUND), self.image_index(stored)
        for menu in menus.values():
            shown = menu.external[6]
            if shown is not None and shown.external[0] == b"\x01" + default.to_bytes(4, "big"):
                image(shown, own)

    def own_slideshow(self, menus) -> None:
        """The slideshow shows the owner's pictures: a screen each, the next one following
        after a while (slideshow_speed), the last leading back to the first and counting
        a round, as the theme's own three do."""
        chosen = (self.project.get("settings") or {}).get("slideshow_pictures") or []
        stored = [found for name in chosen[:SLIDES]
                  if (found := self.picture(name, tr("the slideshow"), SCREEN))]
        if len(chosen) > SLIDES:
            self.skipped.append(trn("the slideshow has {n} pictures and the remote shows {most}; "
                                    "the rest are left out", len(chosen), most=SLIDES))
        if not stored:
            return
        for place in ("Docked", "Settings"):
            step, last = f"SlideShow_{place}1", f"SlideShow_{place}2"
            for old in [name for name in menus if name.startswith(f"SlideShow_{place}")]:
                del menus[old]
            for at, picture in enumerate(stored):
                name = f"SlideShow_{place}{at}"
                ends = at == len(stored) - 1
                menu = self.template(last if ends else step)
                menu.external[0] = utf(name)
                image(menu.external[6], self.image_index(picture))
                following = self.kit.action(
                    "Menu.changeMenu", f"SlideShow_{place}{0 if ends else at + 1}")
                [timed] = [v for v in M.walk(menu.external[3])
                           if v.classname.endswith("base.TimedAction")]
                timed.external[:] = [following if isinstance(part, jser.JObject)
                                     and M.is_a(part, "action.Action") else part
                                     for part in timed.external]
                menus[name] = menu

    def slideshow_speed(self, menus) -> None:
        """How long each picture of the slideshow shows, the owner's or the theme's:
        `slideshow_seconds`, the three of Logitech's own where it is not set."""
        seconds = (self.project.get("settings") or {}).get("slideshow_seconds")
        if seconds is None:
            return
        for name, menu in menus.items():
            if name.startswith("SlideShow_"):
                slide_delay(menu).data[-1].values["m_delay"] = max(1, int(seconds)) * 1000

    def assemble(self, context, menus) -> config.Configuration:
        settings = self.project.get("settings") or {}
        when = datetime.datetime.now().replace(microsecond=0)
        stamp = (when.year, when.month, when.day, when.hour, when.minute, when.second)
        out = config.Configuration()
        for name, path in self.scaffold.platform:
            name = self.look.renamed.get(name, name)
            data = self.look.files.get(name) or path.read_bytes()
            if name == config.MANIFEST:
                data = manifest(data, skin=settings.get("skin"), when=when)
            out.put(name, data, stamp)
        for name, data in self.pictures.items():
            out.put(f"image/{name}", data, stamp)
        out.put(config.USER_CONFIGURATION, jser.write([context]), stamp)
        for name, menu in menus.items():
            out.put(f"{config.MENU_FOLDER}{name}.bin", jser.write([menu]), stamp)
        out.put("data/SsIr.bin", ssir_sequence.build(
            [self.devices[index].sequences for index in self.sent_order]),
                stamp)
        problems = out.problems()
        if problems:
            raise ValueError("the configuration would not load: " + "; ".join(problems))
        return out


def slide_delay(menu):
    """The wait before the next picture, in one of the slideshow's screens."""
    return next((v for v in M.walk(menu.external[3])
                 if v.classname.endswith("TimedAction$TimingDelay")), None) if menu else None


def manifest(data: bytes, *, skin=None, when=None) -> bytes:
    lines = data.decode("latin1").replace("\r\n", "\n").split("\n")
    out = []
    for line in lines:
        if skin is not None and line.startswith("Skin:"):
            line = f"Skin: {int(skin)}"
        if when is not None and line.startswith("BuildDate:"):
            line = "BuildDate: " + when.strftime("%m/%d/%y %I:%M %p").lstrip("0")
        out.append(line)
    return "\r\n".join(out).encode("latin1")


def build(project: dict, *, directory: Path, library=None, profile=None,
          theme: Path | None = None) -> tuple[bytes, list[str]]:
    """(the configuration's bytes, what was skipped and why)."""
    builder = Builder(project, directory, library=library, profile=profile, theme=theme)
    configuration = builder.build()
    return config.write(configuration), builder.skipped

