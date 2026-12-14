#!/usr/bin/env python3
"""Build a 688, 676, 670, 659 or 620 configuration that shows the code of every key pressed.

    python3 tools/harmony_688_key_probe.py envelope.EZHex out.EZHex

A key raises an event, its code, and Logitech's configurations bind only the keys they
use, so a key no configuration binds has a code nobody has read. This builds one that
binds every code from 0x80 to 0xFF, in every mode, to a screen naming it: flash it, press
each key, write down what the screen says, and flash a real configuration back.

`envelope` is any configuration for the remote; its header, with the size and checksum
changed, wraps the probe. Nothing else is read from it.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from afterglow import bdf, ezhex, paths  # noqa: E402
from afterglow.backends.harmony_688 import bmbm  # noqa: E402
from afterglow.backends.harmony_688 import generate as g  # noqa: E402

CODES = range(0x80, 0x100)


def probe(built: datetime) -> bytes:
    face = bdf.Bitmap.read(paths.scaffolds(g.SCAFFOLD) / g.FACE)
    year = built.year - 2000
    clock = (built.second, built.minute, built.hour, built.day - 1, built.month - 1, year)
    names = [*g.CLOCK, f"Year_{year + 2}"]
    a = g.Assembly()
    entries = {bmbm.END_MARKER: "end", bmbm.NAME_TREE: "names", bmbm.JOURNAL: "journal",
               bmbm.TIMESTAMP: "timestamp", bmbm.SCREENS: "screens", bmbm.FONTS: "fonts",
               bmbm.IR: "ir banks", bmbm.VARIABLES: "variables", bmbm.SWITCHES: "switches",
               bmbm.ROUTINES: "routines", bmbm.DIGITS: "digit tables", bmbm.MODES: "modes",
               bmbm.BOOT: "boot", bmbm.INDEXED: "indexed"}
    a.place("header", bmbm.MAGIC + bytes(bmbm.STRINGS_AT - 4),
            {5 + 4 * entry: target for entry, target in entries.items()})
    a.place("marker", bmbm.STRINGS)
    lines = [("Press a key", "to see its code")]
    lines += [("Key code", f"{code:02X}") for code in CODES]
    for n, (top, bottom) in enumerate(lines):
        a.place(f"top {n}", g.label(top))
        a.place(f"bottom {n}", g.label(bottom))
    for n in range(len(lines)):
        a.place(f"keys {n}", g.events([]))
        a.place(f"screen {n}", bytes((2, 0, g.LIST, 6, g.LIST_FLAGS, 0x01, 0x01, 1, 1))
                + bytes(9) + g.op(0) + bytes(3) + g.op(0) + bytes(3),
                {9: f"keys {n}", 21: f"top {n}", 27: f"bottom {n}"})
    a.table("screens", (1).to_bytes(3, "little") + len(lines).to_bytes(3, "little"),
            [f"screen {n}" for n in range(len(lines))])
    for number, bold in ((0, True), (1, False)):
        glyphs = g._font(face, bold)
        for code, glyph in enumerate(glyphs):
            if glyph is not None:
                a.place(f"glyph {number} {code}", glyph)
        a.place(f"font {number}", b"\xfd\x08" + bytes(3 * bmbm.GLYPH_CODES),
                {2 + 3 * code: f"glyph {number} {code}"
                 for code, glyph in enumerate(glyphs) if glyph is not None})
    a.table("fonts", b"\x02", ["font 0", "font 1"])
    for n, value in enumerate(clock):
        handlers = g._handler(0xFFFE, 0, g.sub(0xF2, n + 1)) if 1 <= n <= 4 else b""
        a.place(f"variable {n}", value.to_bytes(2, "little")
                + int(names[n].rsplit("_", 1)[1]).to_bytes(2, "little")
                + (len(handlers) // 8).to_bytes(3, "little") + handlers)
    count = len(clock).to_bytes(2, "little")
    a.table("variables", count + count + bytes(2) + (0x40).to_bytes(2, "little"),
            [f"variable {n}" for n in range(len(clock))])
    a.place("switches", b"\0")
    # every key, in the mode every mode has, shows its code
    keys = [(code, g.op(g.SHOW, 1 + n)) for n, code in enumerate(CODES)]
    modes = [g.events(keys), g.events([]), g.events([]),
             g.events([(g.ENTER, g.op(g.SHOW, 0)), (g.RESELECT, g.op(g.SHOW, 0))])]
    for n, mode in enumerate(modes):
        a.place(f"mode {n}", mode)
    a.table("modes", bytes((len(modes),)), [f"mode {n}" for n in range(len(modes))])
    a.place("names", g._names(["Clock::" + name for name in names]))
    a.place("boot", g.op(g.CALL, 0))
    a.place("journal", g.JOURNAL)
    a.place("timestamp", b"\xde\xad" + bytes(clock) + b"\xbe\xef" + bytes(3))
    a.place("indexed", b"\0")
    boot = [*(g.op(g.SET_SETTING, (0xF0 | s) << 8 | v) for s, v in enumerate(g.SETTINGS)),
            g.sub(g.PUSH, 0), g.sub(g.PUSH, g.CURRENT_MODE), g.sub(g.PUSH, g.CURRENT_SCREEN),
            g.sub(g.MODE, g.OFF_MODE),
            g.op(g.SET_SETTING, (0xF0 | g.LAST_SETTING[0]) << 8 | g.LAST_SETTING[1])]
    a.place("routine 0", bytes((len(boot),)) + b"".join(boot))
    a.place("digit tables", b"\0")
    a.place("ir banks", b"\0")
    a.table("routines", (1).to_bytes(2, "little"), ["routine 0"])
    a.place("end", bmbm.END)
    payload = a.finish()
    bmbm.read(payload)
    return payload


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("envelope", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args(argv)
    header, _start, _size, _checksum = ezhex._split(args.envelope.read_bytes())
    payload = probe(datetime.now().replace(microsecond=0))
    header = re.sub(rb"<BINARYDATASIZE>\d+", b"<BINARYDATASIZE>%d" % len(payload), header)
    header = re.sub(rb"<CHECKSUM>\d+", b"<CHECKSUM>%d" % ezhex.checksum(payload), header)
    args.out.write_bytes(header + payload)
    print(f"wrote {args.out}: {len(payload)} bytes, checksum {ezhex.checksum(payload)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
