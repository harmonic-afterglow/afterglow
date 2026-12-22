#!/usr/bin/env python3
"""Learn which character each glyph shape of an arch-8 configuration draws.

An 880 draws text as glyph codes numbered anew for every household, but the shapes are
Logitech's own faces and stay the same. This grows the table the importer reads them by
(backends/harmony_880/glyph_shapes.py): fingerprints of the shapes, never their pixels.

A code is one character in every font of an image. So a shape the table knows in one font
names the same code's shapes in the others, and that repeats until nothing is learned. A
code no font of an image names is listed with the words around it; name it by hand:

    tools/harmony_880_glyph_shapes.py CONFIG.ezhex [...] [--read NAME:CODE=CHAR ...]

The first shapes were named with Danny Bloe's alphabets (harmony-explorations, MIT).

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from afterglow import ezhex  # noqa: E402
from afterglow.backends.harmony_880 import (  # noqa: E402
    container, font_index, glyph_shapes, gspm, labels)

TABLE = Path(glyph_shapes.__file__)


def payload_of(path: Path) -> bytes:
    raw = path.read_bytes()
    if raw[:4] == gspm.MAGIC:
        return raw
    _header, start, size, _checksum = ezhex._split(raw)
    return raw[start:start + size]


def learn(images: dict, table: dict[str, set[str]], told: dict[tuple[str, int], str]) -> None:
    """Grow ``table`` from every image's fonts until it no longer does."""
    while True:
        new: dict[str, set[str]] = defaultdict(set)
        for name, fonts in images.items():
            votes: dict[int, Counter] = defaultdict(Counter)
            for font in fonts:
                for code, glyph in font["glyphs"].items():
                    known = table.get(labels.fingerprint(glyph))
                    if known and len(known) == 1:
                        votes[code][next(iter(known))] += 1
            read = {code: next(iter(count)) for code, count in votes.items() if len(count) == 1}
            read.update({code: character for (image, code), character in told.items()
                         if image == name})
            for font in fonts:
                for code, glyph in font["glyphs"].items():
                    if code in read and labels.fingerprint(glyph) not in table:
                        new[labels.fingerprint(glyph)].add(read[code])
        if not new:
            return
        table.update(new)


def written(table: dict[str, set[str]]) -> str:
    """The table module's text: each character's shapes, those of look-alikes together."""
    by_character: dict[str, list[str]] = defaultdict(list)
    for shape, characters in table.items():
        by_character["".join(sorted(characters))].append(shape)
    head = TABLE.read_text("utf-8").split("SHAPES = {")[0]
    rows = []
    for characters in sorted(by_character):
        rows.append(f"    {ascii(characters)}:")
        shapes = sorted(by_character[characters])
        for at in range(0, len(shapes), 4):
            last = at + 4 >= len(shapes)
            rows.append(f'        "{" ".join(shapes[at:at + 4])}{"" if last else " "}"'
                        + ("," if last else ""))
    return head + "SHAPES = {\n" + "\n".join(rows) + "\n}\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("configs", nargs="+", type=Path)
    parser.add_argument("--read", action="append", default=[], metavar="NAME:CODE=CHAR",
                        help="the character a code stands for in the configuration so named")
    args = parser.parse_args(argv)
    told = {}
    for item in args.read:
        name, _, rest = item.rpartition(":") if item.count(":") == 1 else item.partition(":")
        code, _, character = rest.partition("=")
        if not name or not code.isdigit() or len(character) != 1:
            parser.error(f"--read {item!r} is not NAME:CODE=CHAR")
        told[(name, int(code))] = character
    payloads = {path.name: payload_of(path) for path in args.configs}
    images = {name: font_index.fonts(payload) for name, payload in payloads.items()}
    table = {shape: set(characters) for shape, characters in labels.known_shapes().items()}
    before = len(table)
    learn(images, table, told)
    for name, fonts in images.items():
        text = labels.Text(payloads[name], table)
        unread = sorted({code for font in fonts for code in font["glyphs"]
                         if not any(labels.fingerprint(other["glyphs"][code]) in table
                                    for other in fonts if code in other["glyphs"])})
        for code in unread:
            lines = {text.decode(bytes.fromhex(item["glyphs"]), None)
                     for block in container.read(payloads[name]).of("program")
                     for item in block.fields["instructions"]
                     if code in bytes.fromhex(item.get("glyphs", ""))}
            print(f"{name}: code {code} is not read: {sorted(lines, key=len)[-3:]}")
    TABLE.write_text(written(table), "utf-8")
    print(f"{len(table)} shapes, {len(table) - before} new -> {TABLE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
