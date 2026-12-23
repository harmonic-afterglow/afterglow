"""One made-up theme for each family that takes more than a logo: "Dusk", drawn here from
circles, boxes and lines, for tests and screenshots. Not shipped, and nobody's pictures.

    python3 tests/demo_themes.py harmony-880 FOLDER
    python3 tests/demo_themes.py harmony-1000 FOLDER

A drawing is a function of a point that says how far it is outside the shape, so an edge
can be drawn smoothly; symbols are drawn in a box from -1 to 1.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from afterglow import bdf, imaging, paths  # noqa: E402

PLUM, WINE, ROSE = (43, 26, 53), (92, 38, 72), (150, 62, 82)
AMBER, CREAM, TEAL, INK = (255, 180, 84), (255, 241, 220), (79, 193, 166), (33, 18, 40)
RED = (232, 92, 80)


# --- shapes

def box(x, y, wide, high, corner=0.0):
    """A box around (x, y), half as wide and high as said, its corners rounded."""
    def far(px, py):
        dx, dy = abs(px - x) - wide + corner, abs(py - y) - high + corner
        return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - corner
    return far


def disc(x, y, radius):
    return lambda px, py: math.hypot(px - x, py - y) - radius


def line(x0, y0, x1, y1, thick):
    length = (x1 - x0) ** 2 + (y1 - y0) ** 2

    def far(px, py):
        at = max(0, min(1, ((px - x0) * (x1 - x0) + (py - y0) * (y1 - y0)) / length))
        return math.hypot(px - x0 - at * (x1 - x0), py - y0 - at * (y1 - y0)) - thick / 2
    return far


def both(*shapes):
    return lambda x, y: min(shape(x, y) for shape in shapes)


def without(shape, *cut):
    return lambda x, y: max(shape(x, y), *(-each(x, y) for each in cut))


def edge(shape, thick):
    return lambda x, y: abs(shape(x, y) + thick / 2) - thick / 2


def triangle(turn=0.0, size=0.9):
    """Pointing right, turned by ``turn`` quarter turns."""
    sides = [(math.cos(a + turn * math.pi / 2), math.sin(a + turn * math.pi / 2))
             for a in (math.pi, math.pi / 3, -math.pi / 3)]
    return lambda x, y: max(x * a + y * b for a, b in sides) - size / 2


SYMBOLS = {
    "screen": both(edge(box(0, -0.15, 0.95, 0.62, 0.12), 0.18), box(0, 0.75, 0.5, 0.09)),
    "disc": both(edge(disc(0, 0, 0.9), 0.2), edge(disc(0, 0, 0.35), 0.18)),
    "speaker": both(edge(box(0, 0, 0.6, 0.95, 0.12), 0.18), edge(disc(0, 0.28, 0.4), 0.18),
                    disc(0, -0.5, 0.17)),
    "amplifier": both(edge(box(0, 0, 0.98, 0.5, 0.12), 0.18), disc(0.45, 0, 0.22),
                      box(-0.3, 0, 0.35, 0.08)),
    "note": both(disc(-0.3, 0.6, 0.32), line(-0.02, 0.6, -0.02, -0.8, 0.16),
                 line(-0.02, -0.8, 0.6, -0.4, 0.2)),
    "game": without(box(0, 0.05, 0.98, 0.5, 0.45), box(-0.48, 0.05, 0.25, 0.07),
                    box(-0.48, 0.05, 0.07, 0.25), disc(0.35, 0.2, 0.12), disc(0.6, -0.08, 0.12)),
    "tape": both(edge(box(0, 0, 0.98, 0.6, 0.12), 0.17), edge(disc(-0.4, 0, 0.26), 0.13),
                 edge(disc(0.4, 0, 0.26), 0.13)),
    "lamp": both(disc(0, -0.25, 0.6), box(0, 0.55, 0.27, 0.2, 0.06), box(0, 0.86, 0.18, 0.07)),
    "waves": both(disc(0, 0.7, 0.17), *(lambda x, y, r=r: max(
        edge(disc(0, 0.7, r), 0.18)(x, y), abs(x) + y - 0.7) for r in (0.7, 1.2, 1.65))),
    "computer": both(edge(box(0, -0.2, 0.75, 0.55, 0.08), 0.17), box(0, 0.65, 0.98, 0.1, 0.05)),
    "tool": both(without(edge(disc(0.42, -0.42, 0.5), 0.24), box(0.75, -0.75, 0.3, 0.3)),
                 line(0.1, -0.1, -0.7, 0.7, 0.32)),
    "climate": both(edge(box(0, 0, 0.85, 0.85, 0.2), 0.17), edge(disc(0, 0, 0.48), 0.14),
                    line(0, 0, 0.22, -0.28, 0.14)),
    "house": both(line(-0.85, 0.05, 0, -0.75, 0.22), line(0, -0.75, 0.85, 0.05, 0.22),
                  without(box(0, 0.4, 0.55, 0.48), box(0, 0.6, 0.15, 0.3))),
    "heart": both(disc(-0.4, -0.25, 0.45), disc(0.4, -0.25, 0.45),
                  lambda x, y: max((abs(x) + y - 0.72) / 1.42, -0.1 - y)),
    "star": lambda x, y: math.hypot(x, y) - 0.62 - 0.3 * math.cos(
        5 * (math.atan2(y, x) + math.pi / 2)),
    "play": triangle(), "back": triangle(2), "up": triangle(3), "down": triangle(1),
    "pause": both(box(-0.35, 0, 0.2, 0.75), box(0.35, 0, 0.2, 0.75)),
    "stop": box(0, 0, 0.65, 0.65, 0.08), "record": disc(0, 0, 0.7),
    "yes": both(line(-0.7, 0.05, -0.2, 0.6, 0.3), line(-0.2, 0.6, 0.75, -0.55, 0.3)),
    "no": both(line(-0.6, -0.6, 0.6, 0.6, 0.3), line(-0.6, 0.6, 0.6, -0.6, 0.3)),
    "question": both(without(edge(disc(0, -0.4, 0.5), 0.24), box(-0.4, -0.12, 0.38, 0.28)),
                     line(0, 0.02, 0, 0.3, 0.24), disc(0, 0.75, 0.16)),
    "bolt": both(line(0.25, -0.9, -0.3, 0.1, 0.25), line(-0.3, 0.1, 0.3, 0.0, 0.22),
                 line(0.3, 0.0, -0.2, 0.9, 0.25)),
    "plug": both(box(0, 0.05, 0.5, 0.45, 0.15), line(-0.25, -0.3, -0.25, -0.85, 0.18),
                 line(0.25, -0.3, 0.25, -0.85, 0.18), line(0, 0.4, 0, 0.95, 0.18)),
}
# the first of these a type's name holds
OF_TYPE = [("Game", "game"), ("Tape", "tape"), ("Cassette", "tape"), ("Dat", "tape"),
           ("VirtualVcr", "tape"), ("Vcr", "tape"), ("Radio", "waves"), ("Satellite", "waves"),
           ("Music", "note"), ("Amplifier", "speaker"), ("Receiver", "amplifier"),
           ("Switch", "amplifier"), ("Computer", "computer"), ("Laptop", "computer"),
           ("MediaCenter", "computer"), ("Light", "lamp"), ("Climate", "climate"),
           ("Appliance", "climate"), ("Projector", "screen"), ("Presentation", "screen"),
           ("Tele", "screen"), ("Tv", "screen"), ("TV", "screen"), ("TiVo", "screen"),
           ("Monitor", "screen"), ("Pvr", "screen"), ("Box", "amplifier"), ("options", "tool"),
           ("Generic", "star")]


def symbol_of(name: str) -> str:
    return next((symbol for word, symbol in OF_TYPE if word in name), "disc")


class Canvas:
    """A picture being painted: rows of RGBA."""

    def __init__(self, wide: int, high: int, ground=None):
        self.wide, self.high = wide, high
        self.rows = [[(0, 0, 0, 0) if ground is None else (*ground(x, y), 255)
                      for x in range(wide)] for y in range(high)]

    def paint(self, shape, colour, strength=1.0):
        for y in range(self.high):
            for x in range(self.wide):
                cover = max(0.0, min(1.0, 0.5 - shape(x + 0.5, y + 0.5))) * strength
                if cover:
                    red, green, blue, alpha = self.rows[y][x]
                    alpha /= 255
                    whole = cover + alpha * (1 - cover)
                    self.rows[y][x] = (*(round((new * cover + old * alpha * (1 - cover)) / whole)
                                         for new, old in zip(colour, (red, green, blue))),
                                       round(255 * whole))
        return self

    def symbol(self, name, x, y, size, colour):
        """A symbol around (x, y), ``size`` pixels from its middle to its edge."""
        shape = SYMBOLS[name]
        return self.paint(lambda px, py: shape((px - x) / size, (py - y) / size) * size, colour)

    def letters(self, text, x, y, scale, colour):
        """``text`` in Galmuri, its pixels ``scale`` large, its baseline at ``y``."""
        for char in text:
            glyph = _galmuri().glyph(char)
            for row, bits in enumerate(glyph["rows"]):
                for column, on in enumerate(bits):
                    if on:
                        top = y - (glyph["y"] + glyph["height"] - row) * scale
                        left = x + (glyph["x"] + column) * scale
                        self.paint(box(left + scale / 2, top + scale / 2, scale / 2, scale / 2),
                                   colour)
            x += glyph["advance"] * scale
        return self

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(imaging.encode(self.rows))


def _galmuri():
    if not hasattr(_galmuri, "face"):
        _galmuri.face = bdf.Bitmap.read(paths.scaffolds() / "harmony-880" / "fonts" / "galmuri"
                                        / "GalmuriAfterglow9-Bold.bdf.gz")
    return _galmuri.face


def _between(low, high, part):
    return tuple(round(a + (b - a) * max(0, min(1, part))) for a, b in zip(low, high))


def evening(high, top=PLUM, bottom=ROSE):
    """A sky from ``top`` to ``bottom``."""
    return lambda _x, y: _between(top, bottom, y / high)


def scene(wide, high, sun, colours=(PLUM, ROSE), hills=WINE):
    """A sky, a sun and two hills: a background and the slides."""
    canvas = Canvas(wide, high, evening(high, *colours))
    canvas.paint(disc(wide * sun, high * 0.62, high * 0.2), AMBER, 0.55)
    canvas.paint(disc(wide * 0.2, high * 1.75, high * 0.95), hills, 0.9)
    return canvas.paint(disc(wide * 0.85, high * 1.95, high * 1.1), PLUM, 0.9)


# --- the 880's family

def harmony_880(folder: Path, remote: str = "harmony-880") -> Path:
    """The whole look of an 880, or of a 785 with its taller cells, but its typeface: a
    letter's colours are in the manifest."""
    images, scaffold = folder / "images", paths.scaffolds() / remote
    known = json.loads((scaffold / "assets.json").read_text("utf-8"))["pictures"]

    def picture(role, made: Canvas):
        assert [made.wide, made.high] == known[role]["size"], role
        made.save(folder / known[role]["file"])
    scene(128, 160, 0.7).save(images / "background.png")
    for number, sun in enumerate((0.2, 0.5, 0.8), 1):
        picture(f"slide-{number}", scene(128, 160, sun, (WINE, AMBER) if number == 2
                                         else (INK, ROSE)))
    picture("status-bar", Canvas(128, 24, lambda _x, _y: INK).paint(box(64, 23.5, 64, 0.5), AMBER))
    picture("footer", Canvas(128, 8, lambda _x, _y: INK))
    kinds = (("note", ROSE), ("help", TEAL)) if "note" in known else (("help", TEAL),)
    if "note" in known:
        picture("note", Canvas(128, 160, evening(160, INK, WINE)))
    picture("help", Canvas(128, 160, evening(160, (214, 236, 226), TEAL)))
    for kind, ground in kinds:
        for answer, colour, x in (("yes", (46, 140, 90), 16), ("no", RED, 48)):
            picture(f"{kind}-{answer}", Canvas(64, 32, lambda _x, _y, g=ground: g)
                    .paint(disc(x, 16, 13), CREAM).symbol(answer, x, 16, 8, colour))
    cell = known["frame-wide"]["size"][1]
    for side, x in (("left", 30), ("right", 34)):
        picture(f"frame-{side}", Canvas(64, cell).paint(box(x, cell - 0.5, 30, 0.5), AMBER))
    picture("frame-wide", Canvas(128, cell).paint(box(64, cell - 0.5, 61, 0.5), AMBER))
    picture("arrow-left", Canvas(15, 8).symbol("back", 7, 4, 4, AMBER))
    picture("arrow-right", Canvas(15, 8).symbol("play", 7, 4, 4, AMBER))
    for role, entry in known.items():
        wide, high = entry["size"]
        if role.startswith("icons/"):
            size = min(wide, high, 26) / 2
            picture(role, Canvas(wide, high).paint(
                box(wide - size, high - size, size, size, 6), ROSE)
                .symbol(symbol_of(role), wide - size, high - size, size * 0.62, AMBER))
    filled = {"empty": 0, "low": 2, "half": 6, "most": 9, "full": 12, "charged": 12}
    for name, full in filled.items():
        canvas = Canvas(17, 10).paint(edge(box(8, 5, 7.5, 4), 1), CREAM)
        canvas.paint(box(16, 5, 0.5, 1.5), CREAM)
        if full:
            canvas.paint(box(2 + full / 2, 5, full / 2, 2), RED if full < 6 else TEAL)
        picture(f"status/battery-{name}", canvas)
    for name, symbol, wide in (("signal-idle", None, 16), ("signal-sending", "waves", 16),
                               ("radio-idle", None, 16), ("radio-sending", "waves", 16),
                               ("usb-off", None, 18), ("usb-on", "plug", 19)):
        if f"status/{name}" not in known:
            continue
        canvas = Canvas(wide, 10, lambda _x, _y: INK)
        colour = ROSE if "radio" in name else AMBER
        picture(f"status/{name}",
                canvas.symbol(symbol, wide / 2, 5, 4.5, colour) if symbol else canvas)
    texts = {"title": (AMBER, None), "clock": (CREAM, None), "notice": (CREAM, INK),
             "label": (CREAM, INK), "counter": (CREAM, INK), "question": (INK, None),
             "answer": (INK, CREAM), "heading": (AMBER, INK), "note": (CREAM, INK)}
    if "note" not in known:
        del texts["heading"], texts["note"]
    (folder / "assets.json").write_text(json.dumps({
        "schema": "afterglow-scaffold-assets/1",
        "layout": {"cell": {"icon_line": {"colour": AMBER}}, "message": {"notice_colour": WINE}},
        "fonts": {role: {"look": {"colour": colour, "shadow": shadow}}
                  for role, (colour, shadow) in texts.items()}}, indent=1) + "\n", "utf-8")
    return folder


def harmony_785(folder: Path) -> Path:
    return harmony_880(folder, "harmony-785")


def harmony_890(folder: Path) -> Path:
    return harmony_880(folder, "harmony-890")


# --- the 1000

def harmony_1000(folder: Path) -> Path:
    """Every picture of a 1000 but the few a build never shows, and its texts."""
    from afterglow.backends.harmony_1000 import capacity, theming

    scaffold = paths.scaffolds() / "harmony-1000"
    drawn = {}
    for name in theming.pictures(scaffold):
        size = capacity.dimensions((scaffold / "jar" / name).read_bytes())
        stem = name.rpartition("/")[2].rpartition(".")[0].partition(" (")[0]
        made = _of_1000(name, stem, *size, *_middle(scaffold / "jar" / name, size))
        if made is None:
            continue
        target = name.removesuffix(".gif").removesuffix(".PNG").removesuffix(".png") + ".png"
        drawn[target] = made
    for name, made in drawn.items():
        made.save(folder / "jar" / name)
    texts = {"title": (AMBER, INK), "topbar": (AMBER, INK), "notice": (CREAM, INK),
             "tile": (CREAM, INK), "caption": (CREAM, INK), "softkey": (INK, None),
             "button": (INK, None), "slot": (CREAM, INK), "device_button": (AMBER, INK),
             "pages": (CREAM, INK)}
    said = {role: {"colour": colour, "shadow": shadow} for role, (colour, shadow) in texts.items()}
    said["slot"]["disabled"] = ROSE
    said["title"]["size"] = 15
    (folder / "assets.json").write_text(json.dumps(
        {"schema": theming.SCHEMA, "text": said}, indent=1) + "\n", "utf-8")
    return folder


CORNER = {"home": "house", "back": "back", "settings": "tool", "transport": "play",
          "pushlist": "star", "favourites": "heart"}
KEYS = {"play": "play", "stop": "stop", "pause": "pause", "rec": "record"}


def _middle(path: Path, size) -> tuple[float, float]:
    """Where a corner's picture has its symbol: the screens put them all at one place."""
    if size != (70, 40):
        return size[0] / 2, size[1] / 2
    rows = imaging.decode(path.read_bytes())["rows"]
    most = max(pixel[3] for row in rows for pixel in row)
    covered = [(x, y) for y, row in enumerate(rows) for x, pixel in enumerate(row)
               if pixel[3] > 0.8 * most]
    return tuple(sum(values) / len(values) for values in zip(*covered))


def _of_1000(name: str, stem: str, wide: int, high: int, x: float, y: float) -> Canvas | None:
    state = stem.rpartition("_")[2]
    lit, dim = state in ("depressed", "selected"), state == "disabled"
    canvas = Canvas(wide, high)
    if stem.startswith(("DefaultBackground", "launch")):
        return scene(wide, high, 0.72)
    if stem.startswith("DefaultSlideShow"):
        sun = {"1": 0.25, "2": 0.5, "3": 0.75}[stem[-1]]
        return scene(wide, high, sun, (WINE, AMBER) if stem[-1] == "2" else (INK, ROSE))
    if stem in ("help_pane", "message_pane"):
        return canvas.paint(box(x, 108, 132, 116, 12), INK, 0.8)
    if stem == "topmask":
        return canvas.paint(lambda px, py: py - 2 - 41 * ((px - 160) / 160) ** 2, INK)
    if stem == "bottommask":
        return canvas.paint(lambda px, py: 47 - 40 * ((px - 160) / 160) ** 2 - py, INK)
    if "/battery/" in name:
        level = {"1": 0, "2": 2, "3": 4, "4": 7, "5": 10, "6": 13, "7": 16, "8": 18}.get(stem[0])
        if level is None:
            return canvas
        canvas.paint(edge(box(x, y, 11, 6, 2), 1.5), CREAM).paint(box(x + 12, y, 1, 2), CREAM)
        if "charge" in stem and not stem.startswith("8"):
            return canvas.symbol("bolt", x, y, 5, AMBER)
        return canvas.paint(box(x - 9 + level / 2, y, level / 2, 4), RED if level < 5 else TEAL) \
            if level else canvas
    if name.rpartition("/")[0].endswith(("/ir", "/rf", "/usb")):
        on = stem.endswith(("active", "_connected"))
        return canvas.symbol("plug" if "/usb/" in name else "waves", x, y, 6, AMBER) if on \
            else canvas
    if stem.startswith("icontile"):
        canvas.paint(box(x, y, x - 4, y - 4, 14), AMBER if lit else CREAM, 0.35 if lit else 0.2)
        return canvas.paint(edge(box(x, y, x - 4, y - 4, 14), 1.5), AMBER)
    if stem.startswith("Virtual") or "/devices/" in name:
        return canvas.paint(disc(x, 34, 20), AMBER).symbol(symbol_of(stem), x, 34, 13, INK)
    if stem == "activity_loading_ani":
        return canvas.paint(box(x, y, x - 4, y - 4, 14), INK, 0.7).symbol("waves", x, y, 24, AMBER)
    if stem.startswith("helpbutton"):
        middle = {"leftwing": (28, 14), "rightwing": (9, 14), "replace": (37.5, 40)}
        at, half = middle.get(state, (75, 38))
        return canvas.paint(box(at, 10, half, 13, 7 if half < 40 else 0),
                            WINE if state == "depressed" else INK)
    if "menuslot" in stem or "leftmenu" in stem or "/cablebox/" in name:
        canvas.paint(box(x, y, x - 2, y - 1.5, 8), ROSE if lit else WINE, 0.5 if dim else 1)
        letter = {"cablea": "A", "cableb": "B", "cablec": "C"}.get(stem.split("_")[-2])
        if letter:
            return canvas.letters(letter, x - 6, y + 8, 2, ROSE if dim else AMBER)
        if stem.startswith("page_"):
            return canvas.symbol("up" if "_up" in stem else "down", x, y, 13,
                                 ROSE if dim else AMBER)
        return canvas
    if stem.startswith("page_"):
        return canvas.symbol("up" if "_up" in stem else "down", x, y, 16, AMBER if lit else CREAM)
    if stem == "paging_frame":
        return canvas.paint(box(x, y, x - 5, y - 5, 40), INK, 0.35)
    if stem == "transport_background":
        return canvas.paint(disc(x, y, 68), INK, 0.4)
    corner = CORNER.get(stem.rpartition("_")[0]) if (wide, high) == (70, 40) else None
    if corner:
        return canvas.symbol(corner, x, y, 11, AMBER if lit else CREAM)
    if stem.startswith("numpad_"):
        return canvas.letters("123", x - 14, y + 7, 1.6, AMBER if lit else CREAM)
    if stem in ("slider_track", "month_holder"):
        return canvas.paint(box(x, y, x - 3, 4 if stem == "slider_track" else y - 2, 4), INK, 0.6)
    if stem.startswith("checker"):
        canvas.paint(edge(box(x, y, 12, 12, 4), 2), AMBER if lit else CREAM)
        return canvas.symbol("yes", x, y, 8, AMBER) if "_checked" in stem else canvas
    # what is left is a button: a plate, and on some a symbol or a number
    plate = {"clear": TEAL, "enter": AMBER, "device": INK, "pause": AMBER}.get(
        stem.split("_")[0], CREAM)
    if "/transport/" in name and "pause" in stem or stem.startswith(("play", "stop")):
        shape = disc(x, y, min(x, y) - 5)
    else:
        shape = box(x, y, x - 5, y - 5, min(12, y - 5))
    canvas.paint(shape, _between(plate, ROSE, 0.45) if lit else plate)
    first, _under, _rest = stem.partition("_")
    if first in KEYS:
        return canvas.symbol(KEYS[first], x, y, min(x, y) * 0.36, RED if first == "rec" else INK)
    if first in ("forward", "rewind", "jump", "slowmotion"):
        way = "back" if first == "rewind" or "back" in stem else "play"
        for shift in (-6, 6) if first != "slowmotion" else (0,):
            canvas.symbol(way, x + shift, y, 8, INK)
        return canvas
    number = {"asterisk": "*", "number": "#"}.get(first, first if first.isdigit() else "")
    return canvas.letters(number, x - 5, y + 8, 2, INK) if number else canvas


FAMILIES = {"harmony-880": harmony_880, "harmony-885": harmony_880,
            "harmony-880-pro": harmony_880, "harmony-785": harmony_785,
            "harmony-720": harmony_785, "harmony-890": harmony_890, "harmony-895": harmony_890,
            "harmony-1000": harmony_1000}


if __name__ == "__main__":
    print(FAMILIES[sys.argv[1]](Path(sys.argv[2])))
