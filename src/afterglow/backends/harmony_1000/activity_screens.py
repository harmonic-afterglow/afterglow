"""An activity's screens on a Harmony 1000: Transport, Numbers, favourite channels and the
page of buttons, picked with the icons in the corners of the display.

Logitech's server wrote them as one menu (``<activity>_Default``) holding a screen for
each, ``<template>_Transport`` and so on, between which a corner's button switches
(``Menu.switchScreen``). Every place on them has one position, one picture and one box for
its words; the tables below are those of the two configurations we hold, which agree
wherever both have a place. The favourites' screen is this project's: neither configuration
has one, and it is laid out as a photo of a remote shows it.

The screens are made of copies of the pieces in the scaffold's `Activity` template
(tools/harmony_1000_scaffold.py, PROTOTYPES). An import reads the same tables backwards.

Format reference: docs/harmony_1000/activity-screens.md
"""
from __future__ import annotations

from typing import NamedTuple

from . import jser
from . import model as M

FOLDER = "themes/HarmonyDefault/Images/activities/"


class Place(NamedTuple):
    """Where a place is, what it is drawn with ({} is the state) and its words' box."""
    x: int
    y: int
    width: int
    height: int
    picture: str
    box: tuple | None = None
    z: int = 0
    mask: str | None = None

    def image(self, state: str) -> str:
        return f"{FOLDER}{self.picture.format(state)} ({self.width}x{self.height}).png"


TRANSPORT = {
    "Play": Place(134, 30, 52, 50, "transport/play_{}", z=2015),
    "Rewind": Place(69, 49, 65, 47, "transport/rewind_{}", z=2014),
    "SkipBack": Place(63, 96, 61, 44, "transport/jump_back_{}", z=2013),
    "Stop": Place(134, 155, 52, 54, "transport/stop_{}", z=2012),
    "SkipForward": Place(196, 96, 61, 44, "transport/jump_forward_{}", z=2011),
    "FastForward": Place(186, 49, 65, 47, "transport/forward_{}", z=2010),
    "Record": Place(69, 140, 65, 44, "transport/rec_{}", z=2030),
    "FrameAdvance": Place(186, 140, 65, 44, "transport/slowmotion_{}", z=2031),
    "Pause": Place(118, 76, 84, 84, "transport/pause_{}", z=2000, mask="mask"),
}
BACKGROUND = Place(85, 42, 150, 150, "transport/transport_background", z=1999)
NUMBERS = {f"Number{n}": Place((70, 130, 190)[(n - 1) % 3], (33, 78, 123)[(n - 1) // 3],
                               60, 45, f"numpad/{n}_{{}}") for n in range(1, 10)}
NUMBERS["Number0"] = Place(130, 168, 60, 45, "numpad/0_{}")
# Beside the 0: the theme has pictures for these, and neither configuration a button. The
# plain ones have no sign on them, so the command's words go there.
STAR = Place(70, 168, 60, 45, "numpad/asterisk_{}")
HASH = Place(190, 168, 60, 45, "numpad/number_{}")
CLEAR = Place(68, 168, 65, 45, "numpad/clear_{}", (8, 7, 49, 26))
ENTER = Place(188, 168, 65, 45, "numpad/enter_{}", (8, 7, 49, 26))
RIGHT = {
    "SideBarRight1": Place(257, 45, 63, 42, "global/menuslot001_{}", (9, 12, 54, 30)),
    "SideBarRight2": Place(257, 87, 63, 38, "global/menuslot002_{}", (9, 0, 54, 38)),
    "SideBarRight3": Place(257, 125, 63, 38, "global/menuslot003_{}", (9, 0, 54, 38)),
    "SideBarRight4": Place(257, 163, 63, 42, "global/menuslot004_{}", (9, 0, 54, 35)),
}
LEFT = {
    "SideBarLeft1": Place(0, 45, 63, 42, "global/left_menuslot001_{}", (5, 13, 46, 27)),
    "SideBarLeft2": Place(0, 87, 63, 38, "global/left_menuslot002_{}", (4, 6, 46, 27)),
    "SideBarLeft3": Place(0, 125, 63, 38, "global/left_menuslot003_{}", (4, 4, 46, 27)),
    "SideBarLeft4": Place(0, 163, 63, 42, "global/left_menuslot004_{}", (4, 2, 46, 27)),
}
# A cable box's A, B and C: pictures of their own at these three places
LETTERS = {
    ("SideBarLeft2", "A"): "transport/leftmenu_slot2_cablea_{}",
    ("SideBarLeft3", "B"): "transport/leftmenu_slot3_cableb_{}",
    ("SideBarLeft4", "C"): "transport/leftmenu_slot4_cablec_{}",
}
CORNERS = {
    "Transport": Place(0, 0, 70, 40, "global/transport_{}"),
    "Numbers": Place(0, 200, 70, 40, "global/numpad_{}"),
    "Favorites": Place(250, 0, 70, 40, "favourites/favourites_{}"),
    "Misc": Place(250, 200, 70, 40, "global/pushlist_{}"),
}
SCREEN_NAMES = {"Transport": "Transport", "Numbers": "Numpad", "Favorites": "Favorites",
                "Misc": "Pushlist"}
BUTTONS_X, BUTTONS_Y = (51, 122, 193), (33, 78, 123)     # a page of commands, 3 x 3
FAVOURITES_X, FAVOURITES_Y = (51, 158), (31, 77, 122, 168)       # and of favourites, 2 x 4
FAVOURITE = Place(0, 0, 108, 45, "favourites/favourite_{}", (8, 1, 92, 37))
LOGO_AT, LOGO_SIZE = (13, 3), (36, 32)
FAVOURITE_WORDS = (49, 1, 54, 37)              # beside its picture
FAVOURITE_FRAME_Y = 62                         # the pager's frame, behind four rows
# Logitech's words for the four places at the right, dimmed where one does nothing
DIMMED = {"Menu": "slot.menu", "Guide": "slot.guide", "Info": "slot.info",
          "Exit": "slot.exit", "TopMenu": "slot.top-menu", "Eject": "slot.eject"}
DARK, PALE = -12961222, -3355444               # the words of a place that works, or does not
# Logitech's names for the screens' templates, by activity type
TEMPLATES = {"VirtualTelevisionN": "WatchTvDigital", "VirtualPvr": "WatchPvr",
             "VirtualDvd": "WatchDvd", "VirtualMediaCenterMusic": "MediaCenter",
             "VirtualMediaCenterPictures": "MediaCenter", "VirtualMediaCenterTv":
             "MediaCenter", "VirtualMediaCenterVideos": "MediaCenter"}


def star_place(words: str) -> Place:
    return STAR if words.strip().casefold() in ("*", "star", "asterisk") else CLEAR


def hash_place(words: str) -> Place:
    return HASH if words.strip().casefold() in ("#", "hash", "pound") else ENTER


# -- read back (importing.py) --
class Found(NamedTuple):
    """A button on an activity's screen that does something."""
    place: str | None              # its place there, by name; None on a page of buttons
    position: int | None           # and on such a page, its place in order
    words: str                     # what it says; for a picture, what that shows
    action: object
    item: object


# What a picture shows, as the command it sends is called
PICTURED = {**{slot: slot for slot in TRANSPORT}, "FrameAdvance": "Slow",
            **{f"Number{n}": str(n) for n in range(10)}}


def _pictured() -> dict:
    """{a place's own picture: (the place, what the picture shows)}."""
    out = {}
    for places in (TRANSPORT, NUMBERS, RIGHT, LEFT):
        for slot, place in places.items():
            out[place.image("default")] = (slot, PICTURED.get(slot, ""))
    for place, slot, shows in ((STAR, "NumberStar", "*"), (CLEAR, "NumberStar", ""),
                               (HASH, "NumberInput", "#"), (ENTER, "NumberInput", "")):
        out[place.image("default")] = (slot, shows)
    for (slot, letter), picture in LETTERS.items():
        out[LEFT[slot]._replace(picture=picture).image("default")] = (slot, letter)
    return out


def read(menu, picture_of, words_of) -> tuple[str | None, dict]:
    """(the group it opens on, {group: [Found]}) of an activity's menu, from Logitech's
    server or a build. ``picture_of(item)`` is the picture an item is drawn on and
    ``words_of(item)`` its text. A place shown that does nothing is left out."""
    from . import generate as G
    pictured, groups = _pictured(), {name: group for group, name in SCREEN_NAMES.items()}
    table = menu.external[8].custom() if menu.external[8] is not None else []
    screens = dict(zip((str(name) for name in table[1::2]), table[2::2]))
    if not screens:
        screens = {"": G.container(menu)}
    start, out = None, {}
    for name, screen in screens.items():
        # a screen by no name this knows is a page of buttons, as older builds wrote one
        group = groups.get(name.rpartition("_")[2], "Misc")
        if screen is G.container(menu):
            start = group
        found = out.setdefault(group, [])
        columns, rows = ((FAVOURITES_X, FAVOURITES_Y) if group == "Favorites"
                         else (BUTTONS_X, BUTTONS_Y))
        for number, page in enumerate(G.items_of(screen.external[3])):
            for item in G.items_of(page.external[5]):
                values = item.values()
                action = values.get("m_action")
                if not item.classname.endswith("ButtonImp") or action is None:
                    continue
                place, shows = pictured.get(picture_of(item), (None, ""))
                at, position = values["m_location"].values(), None
                if place is None and at["x"] in columns and at["y"] in rows:
                    position = (number * len(columns) * len(rows)
                                + rows.index(at["y"]) * len(columns)
                                + columns.index(at["x"]))
                found.append(Found(place, position, words_of(item) or shows, action, item))
    # in one order, whichever the server or a build wrote them in
    order = [*TRANSPORT, *NUMBERS, "NumberStar", "NumberInput", *RIGHT, *LEFT]
    return start, {group: sorted(out[group], key=lambda f: (
        order.index(f.place) if f.place else len(order),
        f.position is None, f.position or 0))
        for group in SCREEN_NAMES if group in out}


class ActivityScreens:
    """The menu of one activity's screens, from `builder` (generate.Builder)."""

    def __init__(self, builder, activity, profile):
        self.builder, self.activity, self.profile = builder, activity, profile
        self.stem = TEMPLATES.get(activity.type, "Generic")
        self.tabs = {tab["group"]: tab for tab in profile.activity_screens["tabs"]}

    def name(self, group: str) -> str:
        return f"{self.stem}_{SCREEN_NAMES[group]}"

    def menu(self, name: str):
        """The whole menu, called ``name``."""
        from . import generate as G
        builder = self.builder
        menu = builder.template("Activity")
        menu.external[0] = G.utf(name)
        for item in G.items_of(menu.external[7]):
            render = item.values().get("m_FontRender")
            if render is not None and render.values().get("m_font") is not None:
                builder.lay_out(render, self.activity.label)
        blank = G.container(menu)
        items = G.items_of(G.pages(menu)[0].external[5])
        # what every page has, then one of each thing (the scaffold's PROTOTYPES)
        self.every, self.pieces = items[:-5], dict(zip(
            ("corner", "shown", "slot", "picture", "button"), items[-5:]))
        made = {group: self.screen(blank, group) for group in self.activity.screens}
        table = menu.external[8]
        names = [jser.JString(self.name(group)) for group in made]
        capacity = max(11, 2 * len(names) + 1)
        table.data[0].annotation = [
            capacity.to_bytes(4, "big") + len(names).to_bytes(4, "big")]
        for key, screen in zip(names, made.values()):
            table.data[0].annotation += [key, screen]
        # the menu shows the first by name when it opens, so the one it opens on leads
        opens = self.name(self.activity.start)
        G.set_items(menu.external[9], sorted(names, key=lambda name: str(name) != opens))
        menu.external[10] = made[self.activity.start]
        return menu

    def screen(self, blank, group: str):
        """One screen: its pages, and on a screen of several the pager and its frame."""
        from . import generate as G
        builder = self.builder
        screen = M.clone(blank, keep=lambda v: M.is_a(v, "state.StateVariable"))
        first = G.items_of(screen.external[3])[0]
        held = [x for x in screen.external[5].items if isinstance(x, jser.JObject)]
        if group in ("Transport", "Numbers"):
            held = []
        if group == "Favorites":
            # no Devices button: the fourth row of favourites is where it would be
            held = [x for x in held if not x.classname.endswith("ButtonImp")]
            for item in held:
                if item.classname.endswith("LabelImp"):
                    G.point(item.data[0].values["m_location"], 0, FAVOURITE_FRAME_Y)
        screen.external[5] = jser.JArray(screen.external[5].desc, held)
        pages = []
        for body in getattr(self, f"{group.lower()}_pages")():
            page = M.clone(first, keep=lambda v: M.is_a(v, "state.StateVariable"))
            page.external[0] = G.utf(self.name(group))
            page.external[7] = builder.kit.integer(builder.next_page())
            fixed = G.items_of(page.external[5])[:len(self.every)]
            G.set_items(page.external[5], body + fixed + self.corners(group))
            pages.append(page)
        G.set_items(screen.external[3], pages)
        return screen

    # -- the pieces --
    def piece(self, kind: str, place: Place, action=None, words: str | None = None,
              *, x=None, y=None, box=None, enabled=True):
        """A copy of a piece at ``place``, with its pictures, doing ``action``."""
        builder = self.builder
        from . import generate as G
        item = M.clone(self.pieces[kind], keep=lambda v: M.is_a(v, "state.StateVariable"))
        values = item.data[0].values
        G.point(values["m_location"], place.x if x is None else x,
                place.y if y is None else y)
        for size in ("m_size", "m_margins"):
            if values.get(size) is not None:
                values[size].data[0].values.update(width=place.width, height=place.height)
        values["m_ZOrder"] = place.z
        values["m_enabled"] = enabled
        values["m_action"] = action
        G.image(values["m_BackgroundImage"], builder.image_index(place.image(
            "selected" if kind == "shown" else "default")))
        if kind != "shown":
            states = item.data[1].values
            G.image(states["m_pressedImageTitle"],
                    builder.image_index(place.image("depressed")))
            G.image(states["m_disabledImageTitle"], builder.image_index(
                place.image("disabled")) if kind == "slot" else None)
            G.image(states["m_maskImageTitle"], builder.image_index(
                place.image(place.mask)) if place.mask else None)
        box = box or place.box
        if box and values["m_FontRender"].values().get("m_font") is not None:
            render = values["m_FontRender"].data[0].values
            render["m_TextOffsets"].data[0].values.update(
                x=box[0], y=box[1], width=box[2], height=box[3])
            if kind == "slot":
                lit, dim = builder.look.slot_colours(DARK, PALE)
                render["m_foreground"].data[0].values["value"] = lit if enabled else dim
            builder.lay_out(values["m_FontRender"], words or "")
        return item

    def corners(self, shown: str) -> list:
        """The corners' buttons, the one of the screen shown a label that does nothing."""
        out = []
        for group in self.activity.screens:
            if group == shown:
                out.append(self.piece("shown", CORNERS[group]))
            else:
                out.append(self.piece("corner", CORNERS[group], self.builder.action(
                    "Menu.switchScreen", self.name(group))))
        return out

    def side_bars(self, group: str) -> list:
        """The places down both edges. A place that sends nothing is drawn dimmed: at the
        right with Logitech's words for it, at the left only beside one that does."""
        places = self.activity.places[group]
        names = self.profile.side_bar_names(self.activity.type, self.tabs[group])
        out = []
        for side in (RIGHT, LEFT):
            used = any(slot in places for slot in side)
            usual = [names.get(slot) for slot in side] if side is RIGHT else []
            if not used and not any(usual):
                continue
            for slot, place in side.items():
                if slot not in places:
                    key = DIMMED.get((names.get(slot) or [""])[0]) if side is RIGHT else None
                    out.append(self.piece("slot", place, None, self.builder.words(key)
                                          if key else "", enabled=False))
                    continue
                words, steps = places[slot]
                letter = LETTERS.get((slot, words.strip()))
                if letter:
                    place, words = place._replace(picture=letter), ""
                out.append(self.piece("slot", place, self.builder.press(steps), words))
        return out

    # -- the screens --
    def transport_pages(self) -> list:
        """Play and the rest round a pause; what sends nothing is left out."""
        from . import generate as G
        places = self.activity.places["Transport"]
        ring = M.clone(self.pieces["shown"])
        values = ring.data[0].values
        G.point(values["m_location"], BACKGROUND.x, BACKGROUND.y)
        values["m_size"].data[0].values.update(width=BACKGROUND.width,
                                               height=BACKGROUND.height)
        values["m_ZOrder"] = BACKGROUND.z
        G.image(values["m_BackgroundImage"], self.builder.image_index(BACKGROUND.image("")))
        return [[self.piece("picture", place, self.builder.press(places[slot][1]))
                 for slot, place in TRANSPORT.items() if slot in places]
                + [ring] + self.side_bars("Transport")]

    def numbers_pages(self) -> list:
        places = self.activity.places["Numbers"]
        body = [self.piece("picture", place, self.builder.press(places[slot][1]))
                for slot, place in NUMBERS.items() if slot in places]
        for slot, choose in (("NumberStar", star_place), ("NumberInput", hash_place)):
            if slot in places:
                words, steps = places[slot]
                place = choose(words)
                body.append(self.piece("button" if place.box else "picture", place,
                                       self.builder.press(steps), words))
        return [body + self.side_bars("Numbers")]

    def misc_pages(self) -> list:
        buttons = self.activity.buttons
        place = Place(0, 0, 71, 45, "pushlist/button_{}", (5, 1, 61, 37))
        return [self.side_bars("Misc") + [
            self.piece("button", place, self.builder.press(entry[1]), entry[0],
                       x=BUTTONS_X[at % 3], y=BUTTONS_Y[at // 3])
            for at, entry in enumerate(buttons[first:first + 9]) if entry is not None]
            for first in range(0, max(len(buttons), 1), 9)]

    def favorites_pages(self) -> list:
        """Eight to a page: the logo with the name beside it, or the name alone."""
        from . import generate as G
        out = []
        found = self.activity.favourites
        for first in range(0, max(len(found), 1), 8):
            body = []
            for at, (words, picture, steps) in enumerate(found[first:first + 8]):
                stored = self.builder.logo(picture, words) if picture else None
                item = self.piece("button", FAVOURITE, self.builder.press(steps), words,
                                  x=FAVOURITES_X[at % 2], y=FAVOURITES_Y[at // 2],
                                  box=FAVOURITE_WORDS if stored else None)
                if stored:
                    values = item.data[0].values
                    G.image(values["m_IconImage"], self.builder.image_index(stored))
                    G.point(values["m_iconAlignment"], *LOGO_AT)
                body.append(item)
            out.append(body)
        return out
