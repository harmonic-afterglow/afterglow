#!/usr/bin/env python3
"""Draw the screens of a configuration of the 880's family as the remote shows them, side
by side in one PNG: to look at a build, or at a configuration of your own.

A page's program is run against the state variables' first values, which `--set` changes
(`--set 24=3`): the battery, the clock and the page's own switches follow them.

    python3 tools/harmony_880_render.py CONFIG.EZHex OUT.png [--screens 0-5,40] [--set N=V]

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from afterglow import imaging, payloads  # noqa: E402
from afterglow.backends.harmony_880 import backend, bitmap, container  # noqa: E402

WIDTH, HEIGHT = 128, 160
GAP = 6
BACKDROP = (90, 90, 90)
DRAW = 0x73


class Screens:
    """An image's drawing programs, run into pixels."""

    def __init__(self, payload: bytes, values: dict[int, int] | None = None):
        self.layout = container.read(backend.in_arch8(payload))
        self.blocks = self.layout.blocks
        sections = self.blocks[(0, "header")].fields["sections"]

        def table(section):
            return self.blocks[(sections[section], container.SECTIONS[section])].fields["targets"]
        self.screens, self.fonts = table(6), table(7)
        self.programs, self.actions = table(12), table(11)
        self.values = {number: self.blocks[(at, "variable")].fields["first"]
                       for number, at in enumerate(table(14)) if at is not None}
        self.values.update(values or {})

    def page(self, screen: int, page: int = 0) -> list[list[tuple]]:
        fields = self.blocks[(self.screens[screen], "screen")].fields
        rows = [[(0, 0, 0)] * WIDTH for _ in range(HEIGHT)]
        keys = self.blocks[(fields["bindings"], "bindings")]
        own = keys.start + keys.size
        program = self.blocks[(fields["targets"][page], "page")].fields["program"]
        if program != own and (own, "program") in self.blocks:
            self.run(own, rows)
        self.run(program, rows)
        return rows

    def pages(self, screen: int) -> int:
        return len(self.blocks[(self.screens[screen], "screen")].fields["targets"])

    def put(self, rows, x, y, colour):
        if colour is not None and 0 <= x < WIDTH and 0 <= y < HEIGHT:
            rows[y][x] = colour

    def run(self, program: int, rows, font: int | None = None, depth: int = 0):
        if depth > 12:
            raise ValueError("a drawing program does not end")
        for item in self.blocks[(program, "program")].fields["instructions"]:
            kind = item["opcode"]
            if kind == "attribute":
                font = item["value"]
            elif kind == "rectangle":
                colour = bitmap.from_rgb565(int.from_bytes(
                    item["color"].to_bytes(2, "little"), "big"))
                for y in range(item["height"]):
                    for x in range(item["width"]):
                        self.put(rows, item["x"] + x, item["y"] + y, colour)
            elif kind in ("bitmap", "picture_region"):
                self.picture(item, rows)
            elif kind in ("text", "inline_text"):
                self.text(item, rows, font)
            elif kind == "atom":
                self.instruction(item["operand"], item["category"], rows, depth)
            elif kind == "invert":
                for y in range(item["y"], min(HEIGHT, item["y"] + item["height"])):
                    for x in range(item["x"], min(WIDTH, item["x"] + item["width"])):
                        rows[y][x] = tuple(255 - part for part in rows[y][x])
            elif kind == "jump":
                self.run(item["target"], rows, font, depth + 1)
            elif kind == "switch":
                value = self.values.get(item["selector"], 0)
                found = [target for case, target in item["cases"] if case == value] or [
                    target for low, high, target in item["ranges"] if low <= value <= high]
                if found:
                    self.run(found[0], rows, font, depth + 1)
                    return

    def instruction(self, operand, category, rows, depth):
        if category == DRAW:
            self.run(self.programs[operand], rows, None, depth + 1)
        elif category == container.CALL:
            for atom in self.blocks[(self.actions[operand], "actions")].fields["atoms"]:
                self.instruction(*atom, rows, depth)

    def picture(self, item, rows):
        fields = self.blocks[(item["target"], "picture")].fields
        pixels = bitmap.decode(container.encode(
            self.blocks[(item["target"], "picture")]), 0)["rows"]
        left, top = item.get("source_x", 0), item.get("source_y", 0)
        for y in range(item.get("height", fields["height"])):
            for x in range(item.get("width", fields["width"])):
                self.put(rows, item["x"] + x, item["y"] + y, pixels[top + y][left + x])

    def text(self, item, rows, font):
        fields = self.blocks[(self.fonts[font], "font")].fields
        x = item["x"]
        for code in bytes.fromhex(item["glyphs"]):
            target = fields["targets"][code - 1] if code <= len(fields["targets"]) else None
            if target is None:
                continue
            glyph = self.blocks[(target, "glyph")].fields
            for y, line in enumerate(glyph_rows(glyph, fields["height"])):
                for dx, colour in enumerate(line):
                    self.put(rows, x + dx, item["y"] + y, colour)
            x += glyph["width"]


def glyph_rows(glyph: dict, height: int) -> list[list[tuple | None]]:
    """A glyph's pixels: runs of colour, and gaps that leave what is below."""
    data, width, flat, at = glyph["runs"], glyph["width"], [], 0
    while data[at]:
        if data[at] & 0x80:
            flat += [None] * (data[at] & 0x7F)
            at += 1
        else:
            flat += [bitmap.from_rgb565(int.from_bytes(data[at + 1 + 2 * n:at + 3 + 2 * n],
                                                       "big")) for n in range(data[at])]
            at += 1 + 2 * data[at]
    flat += [None] * (width * height - len(flat))
    return [flat[row * width:(row + 1) * width] for row in range(height)]


def sheet(pictures: list[list[list[tuple]]], across: int) -> list[list[tuple]]:
    """Pictures of one size side by side, ``across`` in a row."""
    lines = -(-len(pictures) // across)
    out = [[(*BACKDROP, 255)] * (across * (WIDTH + GAP) + GAP)
           for _ in range(lines * (HEIGHT + GAP) + GAP)]
    for number, rows in enumerate(pictures):
        left = GAP + number % across * (WIDTH + GAP)
        top = GAP + number // across * (HEIGHT + GAP)
        for y, line in enumerate(rows):
            out[top + y][left:left + WIDTH] = [(*pixel, 255) for pixel in line]
    return out


def wanted(text: str | None, count: int) -> list[int]:
    if not text:
        return list(range(count))
    out = []
    for part in text.split(","):
        first, _dash, last = part.partition("-")
        out += range(int(first), int(last or first) + 1)
    return [number for number in out if number < count]


def payload_of(path: Path) -> bytes:
    data = path.read_bytes()
    if data[:4] == b"TPTP":
        return data
    import tempfile

    from afterglow import ezhex
    with tempfile.TemporaryDirectory() as folder:
        ezhex.unpack(str(path), folder)
        return payloads.get("blob").build(folder)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--screens", help="which, as 0-5,40 (all when not given)")
    parser.add_argument("--set", action="append", default=[], metavar="N=V",
                        help="a state variable's value")
    parser.add_argument("--across", type=int, default=8)
    args = parser.parse_args(argv)
    values = {int(name): int(value) for name, value in
              (pair.split("=") for pair in args.set)}
    screens = Screens(payload_of(args.config), values)
    pictures = [screens.page(number, page)
                for number in wanted(args.screens, len(screens.screens))
                for page in range(screens.pages(number))]
    args.out.write_bytes(imaging.encode(sheet(pictures, args.across)))
    print(f"{len(pictures)} page(s) drawn into {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
