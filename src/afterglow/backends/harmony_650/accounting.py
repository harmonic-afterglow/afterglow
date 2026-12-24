"""What takes the space on a 600/650/665/700, owner by owner (space_detail.py).

The image is laid out from named pieces (link.py). This follows one build as it is made
(compose.OBSERVE): who was being built when each object, table entry, screen and drawing
block was made, and which screens draw each letter and picture. Then every piece of the
laid-out image is given to an owner:

- a **device** (its commands and IR, its pages, its delay screens and tables) or an
  **activity** (its screen buttons, favourites, Help, start and end, its key table);
- **Fixed**: what every image carries (platform screens, the fonts' printable letters,
  the theme's pictures, table heads);
- **Shared**: letters, pictures and Help's held commands that several owners use and no
  fixed screen does, counted once;
- **Page backgrounds chosen by how many buttons a page has**, a row of its own, whoever's
  pages draw them: which of them an image needs depends on the number of devices and
  activities on a page, so one more or one fewer can add or free a whole picture;
- **Window alignment padding**: small structures do not cross a 64 KiB window, so a few
  bytes before some are padding, and the amount moves whenever anything changes.

The parts add up to the image's size exactly (space_detail checks it); a build this cannot
follow raises, and the window then keeps its simple popup.
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from ...i18n import later, tr, translated
from ... import ezhex
from ...space_detail import (ACTIVITY, DEVICE, FIXED as FIXED_KIND, OTHER, Part, owner_name,
                             shared_rows, tell_users)
from . import compose, drawing, structures

FIXED = ("fixed",)
PADDING = ("padding",)
BACKDROPS = ("backdrops",)


# --- following the build ----------------------------------------------------------------

class _Track:
    def __init__(self):
        self.cur = FIXED
        self.sub = "platform"
        self.active: set = set()
        self.default_sub: dict = {}
        self.image = None
        self.fix_users = defaultdict(set)
        self.backdrops: set = set()
        self.built = None

    def tag(self):
        return (self.cur, self.sub)


class _OwnedList(list):
    """A list that remembers who was being built when each item was added."""

    def __init__(self, track, items=()):
        super().__init__(items)
        self.track = track
        self.owner = [(FIXED, "before tracking")] * len(self)

    def append(self, item):
        super().append(item)
        self.owner.append(self.track.tag())

    def extend(self, items):
        items = list(items)
        super().extend(items)
        self.owner += [self.track.tag()] * len(items)

    def __iadd__(self, items):
        self.extend(items)
        return self


class _OwnedDict(dict):
    def __init__(self, track, items=()):
        super().__init__(items)
        self.track = track
        self.owner = {key: (FIXED, "before tracking") for key in self}

    def __setitem__(self, key, value):
        if key not in self:
            self.owner[key] = self.track.tag()
        super().__setitem__(key, value)


class _TrackList(list):
    """Iterating it, while its kind is active, says whose thing is being built."""

    def __init__(self, track, items, kind, index_of=None):
        super().__init__(items)
        self.track, self.kind = track, kind
        self.index_of = index_of or (lambda position, item: position)

    def __iter__(self):
        track = self.track
        if self.kind not in track.active:
            yield from list.__iter__(self)
            return
        saved = (track.cur, track.sub)
        try:
            for position, item in enumerate(list.__iter__(self)):
                track.cur = (self.kind, self.index_of(position, item))
                track.sub = track.default_sub.get(self.kind, "Other")
                yield item
        finally:
            track.cur, track.sub = saved


# the sub-part that is being made, by compose.Numbers.place's kind
PLACES = {"states": later("Power and inputs"), "device": later("Commands"),
          "favourite": later("Favourites"), "button": later("Screen buttons"),
          "start": later("Start sequence"), "end": later("End sequence"),
          "key": later("Hard keys")}


class _Numbers(compose.Numbers):
    """compose.Numbers whose `place` - the builder's own words for whose objects are being
    made - also says the sub-part, and the activity where no iteration says it."""

    @property
    def place(self):
        return self.__dict__.get("_place", ("remote",))

    @place.setter
    def place(self, value):
        self.__dict__["_place"] = value
        track = self.__dict__.get("_track")
        if track is not None:
            _on_place(track, value)


def _on_place(track, value):
    if track.image is None or value[0] not in PLACES:
        return
    kind = value[0]
    if kind not in ("states", "device"):
        label = value[1]
        acts = list(list.__iter__(track.image.acts))
        if not (track.cur[0] == ACTIVITY and acts[track.cur[1]]["label"] == label):
            hits = [i for i, act in enumerate(acts) if act["label"] == label]
            if hits:
                track.cur = (ACTIVITY, hits[0])
    track.sub = PLACES[kind]


def _wrap(track, obj, name, owner=None, sub=None, active=(), default_sub=None,
          by_args=None, after=None):
    original = getattr(obj, name)

    def wrapper(*args, **kwargs):
        saved = (track.cur, track.sub, set(track.active), dict(track.default_sub))
        try:
            if by_args is not None:
                track.cur, track.sub = by_args(*args)
            else:
                if owner is not None:
                    track.cur = owner
                if sub is not None:
                    track.sub = sub
            track.active |= set(active)
            track.default_sub.update(default_sub or {})
            out = original(*args, **kwargs)
            if after is not None:
                after(out)
            return out
        finally:
            track.cur, track.sub, track.active, track.default_sub = saved
    setattr(obj, name, wrapper)


def _follow(track):
    """The observer compose.build calls with the Image it is about to build."""
    def observe(image):
        track.image = image
        n = _Numbers(screens=image.n.screens)
        n.__dict__["_track"] = track
        n.objects, n.groups, n.contexts = (_OwnedList(track), _OwnedList(track),
                                           _OwnedList(track))
        image.n = n
        image.blocks = _OwnedDict(track, image.blocks)
        image.screens = _OwnedList(track, image.screens)
        image.devices = _TrackList(track, image.devices, DEVICE,
                                   lambda _p, device: device["index"])
        image.acts = _TrackList(track, image.acts, ACTIVITY)

        acts = lambda: len(list(list.__iter__(image.acts)))          # noqa: E731
        _wrap(track, image, "place_corners", FIXED, later("Corner marks"))
        _wrap(track, image, "variables", FIXED, later("Clock and variables"))
        _wrap(track, image, "place_countdowns", FIXED, later("Help delay countdowns"))
        _wrap(track, image, "place_system", FIXED, later("Platform screens"))
        _wrap(track, image, "place_wiring", FIXED, later("Platform wiring and All Off"))
        _wrap(track, image, "place_devices", FIXED, later("Commands"), active=(DEVICE,),
              default_sub={DEVICE: later("Commands")},
              after=lambda _out: _wrap_fixing(track, image))
        _wrap(track, image, "place_hub", FIXED, later("Activities menu and Devices list"))
        _wrap(track, image, "place_device_screens", active=(DEVICE,),
              default_sub={DEVICE: later("Pages")})
        _wrap(track, image, "place_delays", FIXED, later("Help delay screens"),
              active=(DEVICE,), default_sub={DEVICE: later("Help delay screens")})
        _wrap(track, image, "place_tour", FIXED, later("Welcome tour"))
        _wrap(track, image, "place_help", by_args=lambda number, chain: (
            ((ACTIVITY, number), later("Help")) if number < acts()
            else (FIXED, later("All Off Help"))))
        _wrap(track, image, "assistant_screen", by_args=lambda index: (
            (ACTIVITY, index), later("Remote Assistant note")))
        _wrap(track, image, "notice_screen", by_args=lambda ordinal, name, title: (
            ((ACTIVITY, int(name.split(":")[1])), later("Starting screen"))
            if name.startswith("starting:") else (FIXED, later("All Off notice"))))
        place_activities = image.place_activities

        def activities_tracked():
            image.activity_device_lists = _TrackList(track, image.activity_device_lists,
                                                     ACTIVITY)
            return place_activities()
        image.place_activities = activities_tracked
        _wrap(track, image, "place_activities", FIXED, later("Activities (outside any one)"),
              active=(ACTIVITY,), default_sub={ACTIVITY: later("Activity screen")})
        backdrop = image.backdrop

        def backdrop_tracked(kind, count):
            role = backdrop(kind, count)
            track.backdrops.add(role)
            return role
        image.backdrop = backdrop_tracked
        lay_out = image.lay_out

        def lay_out_kept():
            track.built = lay_out()
            return track.built
        image.lay_out = lay_out_kept
    return observe


def _wrap_fixing(track, image):
    """Who asks for each of Help's held copies of a command (made once, used by several)."""
    actions = image.actions
    fixing = actions.fixing

    def fixing_tracked(device, command_id):
        index = fixing(device, command_id)
        track.fix_users[index].add(track.cur)
        return index
    actions.fixing = fixing_tracked


# --- the ledger -------------------------------------------------------------------------

BLOCK_NAMES = [
    (r"device:(\d+):\d+$", DEVICE, later("Pages")),
    (r"activity:(\d+):\d+$", ACTIVITY, later("Screen buttons")),
    (r"favourites:(\d+):\d+$", ACTIVITY, later("Favourites")),
    (r"hub:devices:activity(\d+):\d+$", ACTIVITY, later("Its Devices list")),
    (r"notice:starting:(\d+)$", ACTIVITY, later("Starting screen")),
    (r"assistant:(\d+)$", ACTIVITY, later("Remote Assistant note")),
    (r"delays:(\d+):", DEVICE, later("Help delay screens")),
    (r"help:(\d+)(:|$)", ACTIVITY, later("Help")),
]
OWN_LETTERS = later("Letters only its names use")


class _Ledger:
    def __init__(self):
        self.rows = defaultdict(int)          # (owner, sub, kind) -> bytes
        self.shared = defaultdict(int)        # (item, frozenset(users)) -> bytes

    def add(self, owner, sub, kind, size):
        if size:
            self.rows[(owner, sub, kind)] += size

    def share(self, users, item, size):
        if size:
            self.shared[(item, frozenset(users))] += size

    def by_users(self, users, kind, size, item, fixed_sub):
        """Something drawn or run by ``users``: fixed if any fixed screen uses it, the
        owner's if one, else shared."""
        owners = set(users)
        if not owners or FIXED in owners:
            self.add(FIXED, fixed_sub, kind, size)
        elif len(owners) == 1:
            self.add(next(iter(owners)), OWN_LETTERS if kind != "pictures"
                     else later("Pictures only it uses"), kind, size)
        else:
            self.share(owners, item, size)


def _block_tag(image, name):
    devices = list(list.__iter__(image.devices))
    acts = list(list.__iter__(image.acts))
    for pattern, kind, sub in BLOCK_NAMES:
        found = re.match(pattern, name)
        if found:
            index = int(found.group(1))
            if kind == ACTIVITY and index >= len(acts):
                return (FIXED, later("All Off Help"))
            if kind == DEVICE:
                index = devices[index]["index"] if index < len(devices) else index
            return ((kind, index), sub)
    return image.blocks.owner.get(name, (FIXED, later("Platform screens")))


def _drawn_by_blocks(image):
    """{block: ({(attribute, code)}, {picture role})} from the drawing instructions."""
    out = {}
    for name, block in image.blocks.items():
        glyphs, pictures, attribute = set(), set(), None
        for item in block:
            if item.get("opcode") == "attribute":
                attribute = item["value"]
            target = item.get("target")
            if isinstance(target, dict) and "picture" in target:
                pictures.add(target["picture"])
            if "glyphs" in item:
                codes = drawing.glyph_codes(bytes.fromhex(item["glyphs"])) \
                    if isinstance(item["glyphs"], str) else list(item["glyphs"])
                for code in codes:
                    glyphs.add((attribute, code))
        out[name] = (glyphs, pictures)
    return out


def _account(track, payload) -> _Ledger:
    image = track.image
    ledger = _Ledger()
    p = image.pieces
    _out, at, sizes = p._lay()
    header = len(p.header(p))
    ledger.add(FIXED, later("Image header and button map"), "header", header)
    cursor, padding = header, 0
    for name, _produce, _window in p.items:
        padding += at[name] - cursor
        cursor = at[name] + sizes[name]
    ledger.add(PADDING, later("Padding"), "padding", padding)
    ledger.add(FIXED, later("Checksum and end mark"), "seal", len(payload) - cursor)

    devices = list(list.__iter__(image.devices))
    command_device = {c["command_id"]: d["index"] for d in devices for c in d["commands"]}
    object_device = {c["object"]: d["index"] for d in devices for c in d["commands"]}
    tags = {name: _block_tag(image, name) for name in image.blocks}
    screen_tag = []
    for ordinal, screen in enumerate(image.screens):
        first = screen["pages"][0][1] if screen["pages"] else None
        screen_tag.append(tags.get(first, image.screens.owner[ordinal]))
    record_tag = {}
    for d, slots in zip(devices, image.state_records):
        for record in slots.values():
            record_tag[id(record)] = ((DEVICE, d["index"]), later("Power and inputs"))
    for d, record in zip(devices, image.inter_device):
        record_tag[id(record)] = ((DEVICE, d["index"]), later("Delays"))
    for d, record in zip(devices, image.power_on):
        record_tag[id(record)] = ((DEVICE, d["index"]), later("Delays"))
    records = image.records + [r for _n, r in image.n.narrow] + [r for _n, r in image.n.wide]
    rtags = [(FIXED, later("Clock and platform variables")) if i < len(image.records)
             else record_tag.get(id(r), (FIXED, later("Platform variables")))
             for i, r in enumerate(records)]

    def object_tag(index):
        users = track.fix_users.get(index)
        if users and FIXED in users:
            return (FIXED, later("Help (held copies All Off uses too)")), None
        if users and len(users) > 1:
            return None, users
        return image.n.objects.owner[index], None

    drawn = _drawn_by_blocks(image)
    glyph_users, picture_users = defaultdict(set), defaultdict(set)
    for name, (glyphs, pictures) in drawn.items():
        owner = tags[name][0]
        for attribute, code in glyphs:
            if attribute is None:
                for a in range(len(image.fonts.records)):
                    glyph_users[(a, code)].add(owner)
            else:
                glyph_users[(attribute, code)].add(owner)
        for role in pictures:
            picture_users[role].add(owner)

    # every font carries the printable repertoire whatever is drawn (compose.load_fonts)
    from . import faces
    always = {(a, record["codes"][ch]) for a, record in enumerate(image.fonts.records)
              for ch in faces.REPERTOIRE if ch in record["codes"]}

    def glyph_side(attribute, code):
        users = glyph_users.get((attribute, code), set())
        if not users or FIXED in users or (attribute, code) in always:
            return FIXED
        return frozenset(users) if len(users) > 1 else next(iter(users))

    glyph_owner = {}
    senders = image.number_senders()
    letters = later("Letters used in several names")
    for name, _produce, _window in p.items:
        size = sizes[name]
        kind, _, rest = name.partition(":")
        if kind == "block":
            owner, sub = tags[rest]
            ledger.add(owner, sub, "drawing", size)
        elif kind in ("header", "trailer"):
            owner, sub = screen_tag[int(rest)]
            ledger.add(owner, sub, "screen lists", size)
        elif kind in ("wave", "command"):
            cid = int(rest.split(":")[0])
            ledger.add((DEVICE, command_device[cid]), later("Commands"),
                       "IR codes" if kind == "wave" else "command records", size)
        elif kind == "object":
            tag, users = object_tag(int(rest))
            if users:
                ledger.share(users, later("Commands Help sends for several activities"), size)
            else:
                ledger.add(tag[0], tag[1], "sequences", size)
        elif kind == "context":
            owner, sub = image.n.contexts.owner[int(rest)]
            ledger.add(owner, later("Start, end and key table") if owner[0] == ACTIVITY else sub,
                       "key tables", size)
        elif kind in ("case", "group"):
            owner, sub = image.n.groups.owner[int(rest.split(":")[0])]
            if owner[0] == DEVICE and sub == "Commands":
                sub = later("Delays")
            ledger.add(owner, sub, "switch tables", size)
        elif kind == "timer":
            ledger.add(FIXED, later("Platform wiring and All Off"), "timers", size)
        elif kind in ("sender-table", "sender"):
            dev = object_device.get(senders[int(rest)][0])
            ledger.add((DEVICE, dev) if dev is not None else FIXED,
                       later("Number keys for favourites"), "tables", size)
        elif kind == "record":
            owner, sub = rtags[int(rest)]
            ledger.add(owner, sub, "variables", size)
        elif kind == "glyph":
            a, c = map(int, rest.split(":"))
            side = glyph_side(a, c)
            glyph_owner[(a, c)] = side
            if side == FIXED:
                ledger.add(FIXED, later("Fonts"), "letters", size)
            elif isinstance(side, frozenset):
                ledger.share(side, letters, size)
            else:
                ledger.add(side, OWN_LETTERS, "letters", size)
        elif kind == "font":
            a = int(rest)
            font = image.fonts.records[a]
            ledger.add(FIXED, later("Fonts"), "font tables", 3)
            for code in range(1, max(font["glyphs"]) + 1):
                side = FIXED if code not in font["glyphs"] else glyph_owner.get(
                    (a, code), glyph_side(a, code))
                if side == FIXED:
                    ledger.add(FIXED, later("Fonts"), "font tables", 3)
                elif isinstance(side, frozenset):
                    ledger.share(side, letters, 3)
                else:
                    ledger.add(side, OWN_LETTERS, "font tables", 3)
            ledger.add(FIXED, later("Fonts"), "font tables", size - 3 - 3 * max(font["glyphs"]))
        elif kind == "picture":
            users = picture_users.get(rest, set())
            if rest in track.backdrops:
                ledger.add(BACKDROPS, picture_name(rest), "pictures", size)
            else:
                ledger.by_users(users, "pictures", size, picture_name(rest),
                                later("Theme pictures"))
        elif kind == "section":
            _section(ledger, image, int(rest), size, screen_tag, tags, rtags, object_tag,
                     senders, object_device)
        else:
            raise ValueError(f"a piece this does not know: {name}")
    return ledger


def _section(ledger, image, number, size, screen_tag, tags, rtags, object_tag, senders,
             object_device):
    """A table: each entry to its entry's owner, the head to fixed."""
    entries = []
    shown = 0
    devices = list(list.__iter__(image.devices))
    if number == 0:
        named = image.n.narrow + image.n.wide
        rtag_of = {id(r): rtags[image.firmware_count + i] for i, (_n, r) in enumerate(named)}
        for name, record in named:
            if name:
                owner, sub = rtag_of[id(record)]
                entries.append((owner, sub, 7 + len(name.encode())))
    elif number == 4:
        for d in devices:
            entries.append(((DEVICE, d["index"]), later("Commands"),
                            len(structures.command_subtable([0] * len(d["commands"])))))
    elif number == 5:
        entries += [((DEVICE, d["index"]), later("Commands"), 3) for d in devices]
    elif number == 6:
        entries += [(o, s, 3) for o, s in screen_tag]
    elif number == 9:
        entries.append((FIXED, later("Start-up list"), len(compose.object_body(image.lead))))
        for ordinal, screen in enumerate(image.screens):
            for rows, program in screen["pages"]:
                owner, sub = tags.get(program, screen_tag[ordinal])
                entries.append((owner, sub, 6 + len(structures.key_register(list(rows)))))
    elif number == 10:
        entries += [((o, later("Start, end and key table")) if o[0] == ACTIVITY else (o, s)) + (3,)
                    for o, s in image.n.contexts.owner]
    elif number == 11:
        for index in range(len(image.n.objects)):
            tag, users = object_tag(index)
            if users:
                ledger.share(users, later("Commands Help sends for several activities"), 3)
                shown += 3
            else:
                entries.append((tag[0], tag[1], 3))
    elif number == 14:
        entries += [(o, s, 3) for o, s in rtags]
    elif number == 15:
        entries += [(o, s, 3) for o, s in image.n.groups.owner]
    elif number == 17 and senders:
        for objects in senders:
            dev = object_device.get(objects[0])
            entries.append((((DEVICE, dev) if dev is not None else FIXED),
                            later("Number keys for favourites"), 3))
    for owner, sub, n in entries:
        ledger.add(owner, sub, "tables", n)
        shown += n
    if shown > size:
        raise ValueError(f"section {number}: its entries take {shown}, it is {size}")
    ledger.add(FIXED, later("Table heads and platform tables"), "tables", size - shown)


# --- the tree -------------------------------------------------------------------------

def space_breakdown(project: dict, profile, build):
    track = _Track()
    token = compose.OBSERVE.set(_follow(track))
    try:
        artifact = build(project)
    finally:
        compose.OBSERVE.reset(token)
    payload = ezhex.read(Path(artifact).read_bytes()).payload
    if track.image is None or track.built is None or bytes(track.built) != bytes(payload):
        raise ValueError("the image followed is not the one built")
    ledger = _account(track, payload)
    return artifact, {"image": _tree(ledger, track.image, project)}


def _tree(ledger, image, project) -> list:
    devices = project.get("devices") or []
    activities = project.get("activities") or []
    keys, names = {}, {}
    for index, spec in enumerate(devices):
        key = (DEVICE, str(spec.get("id", index)))
        keys[(DEVICE, index)] = key
        names[(DEVICE, index)] = owner_name(DEVICE, spec.get("label") or f"Device {index}")
    for index, spec in enumerate(activities):
        key = (ACTIVITY, str(spec.get("id", index)))
        keys[(ACTIVITY, index)] = key
        names[(ACTIVITY, index)] = owner_name(ACTIVITY, spec.get("label") or "Activity")
    grouped = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for (owner, sub, kind), n in ledger.rows.items():
        grouped[owner][sub][kind] += n
    rows = []
    for owner, subs in grouped.items():
        children = []
        for sub, kinds in subs.items():
            inner = [Part(_kind_name(k), v) for k, v in kinds.items()] \
                if len(kinds) > 1 else []
            children.append(Part(translated(sub), sum(kinds.values()), children=inner,
                                 pictures=kinds.get("pictures", 0)))
        total = sum(c.size for c in children)
        pictures = sum(c.pictures for c in children)
        if owner == FIXED:
            rows.append(Part(tr("Fixed: every configuration carries it"), total, FIXED_KIND,
                             children=children,
                             note=tr("What any configuration for this remote takes, "
                                     "whatever it holds.")))
        elif owner == PADDING:
            rows.append(Part(tr("Window alignment padding"), total, OTHER,
                             note=tr("A few bytes before some structures, so none crosses a "
                                     "64 KiB window. It moves by a few KB whenever "
                                     "anything changes.")))
        elif owner == BACKDROPS:
            rows.append(Part(tr("Page backgrounds chosen by how many buttons a page has"),
                             total, OTHER, children=children, pictures=pictures,
                             note=tr("Which of these the configuration needs depends on how "
                                     "many devices and activities share a page: one more "
                                     "or one fewer can add or free a whole picture.")))
        else:
            rows.append(Part(names.get(owner, str(owner)), total, owner[0],
                             key=keys.get(owner), children=children, pictures=pictures))
    shared = {(translated(item), frozenset(keys.get(u, u) for u in users)): n
              for (item, users), n in ledger.shared.items()}
    by_key = {keys[k]: names[k] for k in keys}
    common = shared_rows(shared, by_key)
    if common is not None:
        rows.append(common)
        tell_users([r for r in rows if r.key is not None], shared, by_key)
    return rows


BACKGROUNDS = {
    "device": later("Background of device pages"),
    "device-one": later("Background of device pages with one button"),
    "activity": later("Background of activity pages"),
    "activity-one": later("Background of activity pages with one button"),
    "menu": later("Background of the menu"),
    "menu-one": later("Background of the menu with one button"),
    "delays": later("Background of the delay screens"),
    "delays-one": later("Background of the delay screens with one button"),
    "select": later("Background of selection screens"),
    "select-one": later("Background of selection screens with one button")}


def picture_name(role: str) -> str:
    """A scaffold picture as an owner reads it: "page/device-one" -> "Background of
    device pages with one button"."""
    if role.startswith("page/"):
        kind = role[5:]
        if kind in BACKGROUNDS:
            return translated(BACKGROUNDS[kind])
        if kind.endswith("-one"):
            return tr("Background of {pages} with one button", pages=kind[:-4])
        return tr("Background of {pages}", pages=kind)
    return tr("Picture {name}", name=role)


def _kind_name(kind: str) -> str:
    names = {
        "drawing": tr("Drawing"), "screen lists": tr("Screen lists"),
        "IR codes": tr("IR codes"), "command records": tr("Command records"),
        "sequences": tr("Sequences"), "key tables": tr("Key tables"),
        "switch tables": tr("Switch tables"), "tables": tr("Table entries"),
        "variables": tr("Variables"), "letters": tr("Letters"),
        "font tables": tr("Font tables"), "pictures": tr("Pictures"),
        "timers": tr("Timers"), "header": tr("Header"), "seal": tr("Checksum"),
        "padding": tr("Padding")}
    return names.get(kind, kind)
