"""Turn harmony-explorations' drawing of an 880 or a relative of it into the remote's own
``art.svg`` and ``art.json``.

We hold no user guide that draws these remotes, which is where ``remote_art.py`` cuts the
others from. Danny Bloemendaal's harmony-explorations (MIT) has a drawing of each, measured
off a product photograph, with one outline and one scan code to a key. Its key names are
matched to a remote's by that code; the 785's and the 720's have none, and are matched by
name. The interface's renderer knows neither its clips nor its style sheet, so every part is
written out as a plain path: what a clip leaves of it, at its place, the printing as its
letters' outlines (in Noto Sans).

    python3 tools/harmony_880_art.py SILHOUETTES src/afterglow/library/remotes

``SILHOUETTES`` is harmony-explorations' ``reference/silhouettes`` folder.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from afterglow.backends.harmony_880 import keys  # noqa: E402
from afterglow.qt.QtCore import QPointF, QRectF, Qt  # noqa: E402
from afterglow.qt.QtGui import (QFont, QFontMetricsF, QGuiApplication,  # noqa: E402
                                QPainterPath, QTransform)

NS = "{http://www.w3.org/2000/svg}"
REMOTES = {"harmony-880": ("h880.svg", 15), "harmony-885": ("h885.svg", 17),
           "harmony-880-pro": ("h880pro.svg", 39), "harmony-785": ("h785.svg", 45),
           "harmony-720": ("h720.svg", 44),
           # of these two there is no drawing: theirs are the keys, by code, of the one named
           "harmony-890": ("h880.svg", 19), "harmony-895": ("h885.svg", 23)}
# what the drawings without scan codes call a key by another name
NAMED = {"AllOff": "Off", "Clear": "NumberPlus", "Enter": "NumberEnter"}
WIDTH = 112.0                   # the drawing's width, as the other remotes' are
FONT = "Noto Sans"
TOKENS = re.compile(r"[MLHVCAZ]|-?\d*\.?\d+(?:e-?\d+)?")
OWN = {"Off": "Off", "ScreenPrev": "Previous page", "ScreenNext": "Next page"}
PLACES = ("left", "right")
COLOURS = {"Red": "#d62718", "Green": "#1f9d3a", "Yellow": "#e3b505", "Blue": "#1f5fd0"}
INK, LINE, PALE = "#222222", "#666666", "#eeeeee"
# how the drawing says where its rows of keys end above and below the screen
ABOVE, BELOW = ("Activities", "Help"), ("ScreenPrev", "ScreenNext")
FULL = 0.6                      # a key that fills less of its box is given by its corners
ROUND_CORNER = 0.6              # how far a wedge's corners may stray from its curve


def path_of(text: str) -> QPainterPath:
    """A path of absolute moves, lines, curves and circular arcs."""
    out, tokens, command, i = QPainterPath(), TOKENS.findall(text), "", 0

    def take(count):
        nonlocal i
        i += count
        return [float(token) for token in tokens[i - count:i]]
    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
            if command == "Z":
                out.closeSubpath()
            continue
        at = out.currentPosition()
        if command == "M":
            out.moveTo(*take(2))
            command = "L"
        elif command == "L":
            out.lineTo(*take(2))
        elif command == "H":
            out.lineTo(take(1)[0], at.y())
        elif command == "V":
            out.lineTo(at.x(), take(1)[0])
        elif command == "C":
            out.cubicTo(*take(6))
        elif command == "A":
            _arc(out, at, *take(7))
        else:
            raise ValueError(f"a path command {command!r} is not read")
    return out


def _arc(path, at, rx, ry, turned, large, sweep, x, y) -> None:
    if abs(rx - ry) > 1e-6 and turned:
        raise ValueError("a turned ellipse's arc is not read")
    dx, dy = (at.x() - x) / 2 / rx, (at.y() - y) / 2 / ry
    apart = math.hypot(dx, dy)
    if apart == 0:
        return
    grow = max(1.0, apart)
    rx, ry, dx, dy = rx * grow, ry * grow, dx / grow, dy / grow
    apart = math.hypot(dx, dy)
    off = math.sqrt(max(0.0, 1 - apart ** 2)) / apart * (-1 if large == sweep else 1)
    cx, cy = off * dy, -off * dx
    start, end = math.atan2(dy - cy, dx - cx), math.atan2(-dy - cy, -dx - cx)
    turn = end - start
    if sweep and turn < 0:
        turn += 2 * math.pi
    elif not sweep and turn > 0:
        turn -= 2 * math.pi
    middle = QPointF((at.x() + x) / 2 + cx * rx, (at.y() + y) / 2 + cy * ry)
    path.arcTo(QRectF(middle.x() - rx, middle.y() - ry, 2 * rx, 2 * ry),
               -math.degrees(start), -math.degrees(turn))


def transform_of(text: str | None) -> QTransform:
    out = QTransform()
    for name, values in re.findall(r"(\w+)\(([^)]*)\)", text or ""):
        given = [float(value) for value in re.split(r"[\s,]+", values.strip())]
        if name == "translate":
            out.translate(*given)
        elif name == "scale":
            out.scale(given[0], given[-1])
        elif name == "rotate":
            angle, x, y = (*given, 0.0, 0.0)[:3]
            out.translate(x, y).rotate(angle).translate(-x, -y)
        else:
            raise ValueError(f"a {name} is not read")
    return out


def written(path: QPainterPath) -> str:
    """A path as text: absolute moves, lines, curves and closes."""
    out, i, start = [], 0, None

    def point(element):
        return f"{element.x:.2f} {element.y:.2f}"

    def close(at):
        if start is not None and at is not None and math.dist(
                (start.x, start.y), (at.x, at.y)) < 0.01:
            out.append("Z")
    last = None
    while i < path.elementCount():
        element = path.elementAt(i)
        if element.type == QPainterPath.ElementType.MoveToElement:
            close(last)
            out.append("M " + point(element))
            start = element
        elif element.type == QPainterPath.ElementType.LineToElement:
            out.append("L " + point(element))
        else:
            out.append("C " + " ".join(point(path.elementAt(i + n)) for n in range(3)))
            i += 2
        last = path.elementAt(i)
        i += 1
    close(last)
    return " ".join(out)


def corners(path: QPainterPath) -> list[float]:
    """The corners of a key that is one part of a moulding, no more than its curves
    need."""
    points = [(point.x(), point.y()) for point in path.toFillPolygon()]

    def thinned(line):
        (ax, ay), (bx, by) = line[0], line[-1]
        length = math.dist(line[0], line[-1]) or 1e-9
        far, at = max((abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / length, n)
                      for n, (x, y) in enumerate(line))
        if len(line) < 3 or far < ROUND_CORNER * WIDTH / 288:
            return [line[0], line[-1]]
        return thinned(line[:at + 1])[:-1] + thinned(line[at:])
    half = max(range(len(points)), key=lambda n: math.dist(points[0], points[n]))
    kept = thinned(points[:half + 1])[:-1] + thinned(points[half:])[:-1]
    return [round(value, 2) for point in kept for value in point]


def filled(path: QPainterPath) -> float:
    """The area inside a path."""
    points = [(point.x(), point.y()) for point in path.toFillPolygon()]
    return abs(sum(ax * by - bx * ay for (ax, ay), (bx, by)
                   in zip(points, points[1:] + points[:1]))) / 2


def draw(source: Path, skin: int) -> tuple[str, dict]:
    root = ET.parse(source).getroot()
    scale = WIDTH / float(root.get("viewBox").split()[2])
    whole = QTransform.fromScale(scale, scale)
    clips = {clip.get("id"): path_of(clip[0].get("d")) for clip in root.iter(NS + "clipPath")}
    names = {scan: name for name, scan in keys.SKINS[skin].scans.items()}
    lines: list[str] = []
    found: dict[str, tuple[QPainterPath, bool]] = {}

    def put(path, fill, stroke=None, width=0.0):
        pen = f' stroke="{stroke}" stroke-width="{width * scale:.2f}" ' \
              'stroke-linecap="round" stroke-linejoin="round"' if stroke else ""
        lines.append(f'<path d="{written(path)}" fill="{fill}"{pen}/>')

    def shape(element, transform):
        path = path_of(element.get("d"))
        clip = re.fullmatch(r"url\(#(.*)\)", element.get("clip-path") or "")
        if clip:
            path = path.intersected(clips[clip[1]])
        return transform.map(path)

    def letters(element, transform):
        size = float(element.get("font-size"))
        font = QFont(FONT)
        font.setPixelSize(200)          # an outline finer than the drawing needs
        text = QPainterPath()
        text.addText(0, 0, font, element.text)
        width = QFontMetricsF(font).horizontalAdvance(element.text)
        anchor = {"middle": width / 2, "end": width}.get(element.get("text-anchor"), 0)
        place = QTransform.fromTranslate(float(element.get("x")), float(element.get("y")))
        place.scale(size / 200, size / 200)
        place.translate(-anchor, 0)
        text.setFillRule(Qt.FillRule.WindingFill)
        put((place * transform).map(text), INK)

    def walk(element, transform, key=None):
        for child in element:
            kind, inner = child.get("class") or "", transform_of(child.get("transform")) \
                * transform
            if child.tag == NS + "g":
                name = key
                if "key-group" in kind:
                    drawn = child.get("data-name")
                    name = (drawn if child.get("data-kind") == "screen" else
                            names.get(int(child.get("data-scan") or 0), NAMED.get(drawn, drawn)))
                walk(child, inner, name)
            elif child.tag == NS + "text":
                letters(child, inner)
            elif child.tag == NS + "rect":
                x, y, width, height = (float(child.get(field))
                                       for field in ("x", "y", "width", "height"))
                screen = QPainterPath()
                screen.addRoundedRect(QRectF(x, y, width, height), 3, 3)
                put(inner.map(screen), PALE, "#333333", 1)
            elif child.tag == NS + "path":
                path = shape(child, inner)
                if "key-segment" in kind:
                    found[key] = (path, True)
                elif "key" in kind.split():
                    found[key] = (path, False)
                    put(path, "#ffffff", LINE, 1.4)
                elif "mark" in kind.split():
                    colour = COLOURS.get(key, "#d23c3c") if "mark-accent" in kind else INK
                    if "mark-fill" in kind:
                        put(path, colour)
                    else:
                        grown = inner.m11()
                        put(path, "none", colour, float(child.get("stroke-width"))
                            * grown / scale)
                elif kind == "rocker-fill":
                    put(path, "#ffffff")
                elif kind in ("rocker", "seam"):
                    put(path, "none", LINE, 1.4)
                elif kind == "body":
                    put(path, "#ffffff", "#333333", 2)
                elif "region-recess" in kind:
                    put(path, PALE, "#333333", 1)
                elif "region-seam" in kind:
                    put(path, "none", "#333333", 1)
                else:
                    raise ValueError(f"a path of class {kind!r} is not known")
    walk(root, whole)
    box = [round(float(value) * scale, 2) for value in root.get("viewBox").split()]
    head = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{box[2]}pt" '
            f'height="{box[3]}pt" viewBox="{" ".join(map(str, box))}">\n')
    svg = head + "\n".join(lines) + "\n</svg>\n"
    return svg, _places(found, box, source.name)


def _places(found: dict, view: list[float], source: str) -> dict:
    def box(name):
        path, part = found[name]
        area = path.boundingRect()
        if part or filled(path) < FULL * area.width() * area.height():
            return corners(path)
        return [round(value, 2) for value in (area.x(), area.y(), area.width(),
                                              area.height())]

    def own(name):
        side = re.fullmatch(r"Screen(Left|Right)(\d)", name)
        return f"Screen key, {side[1].lower()} {side[2]}" if side else OWN.get(name, name)
    fixed = [name for name in found if name in keys.FLOW or name.startswith("Screen")]
    top = max(found[name][0].boundingRect().bottom() for name in ABOVE)
    bottom = min(found[name][0].boundingRect().top() for name in BELOW)
    return {
        "_comment": "The remote as Danny Bloemendaal's harmony-explorations (MIT) draws it, "
                    "measured there off a product photograph; written out by "
                    "tools/harmony_880_art.py. `cut` is the screen and the keys beside it, "
                    "left out of the editors' picture and closed up over.",
        "svg": "art.svg", "cut": [round(top + 0.8, 2), round(bottom - 0.8, 2)], "view": view,
        "keys": {name: box(name) for name in found if name not in fixed},
        "unassignable": {own(name): box(name) for name in fixed},
        "source": {"drawing": f"harmony-explorations, reference/silhouettes/{source}",
                   "tool": "tools/harmony_880_art.py"}}


def main(silhouettes: str, library: str) -> None:
    app = QGuiApplication.instance() or QGuiApplication([])
    for remote, (drawing, skin) in REMOTES.items():
        svg, places = draw(Path(silhouettes) / drawing, skin)
        missing = set(keys.SKINS[skin].scans) - set(places["keys"]) - {
            {shown: name for name, shown in OWN.items()}.get(name, name)
            for name in places["unassignable"]}
        if missing:
            raise ValueError(f"{drawing} draws no {', '.join(sorted(missing))}")
        folder = Path(library) / remote
        (folder / "art.svg").write_text(svg, encoding="utf-8")
        (folder / "art.json").write_text(json.dumps(places, indent=2) + "\n",
                                         encoding="utf-8")
        print(remote, len(svg), "bytes,", len(places["keys"]), "keys")
    del app


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv[1:]):
        print(__doc__)
        sys.exit()
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
