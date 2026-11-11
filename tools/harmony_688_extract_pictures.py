#!/usr/bin/env python3
"""Extract the Harmony 688's Off pictures from a configuration into the scaffold.

    python3 tools/harmony_688_extract_pictures.py donor.EZHex src/afterglow/scaffolds/harmony-688

Logitech's software drew the same two pictures into every 688 and 670 configuration: the
Off screen and the one its More key turns to. A generated configuration shows them too, so
this writes them as PNG files anyone can open and replace. Only those two pictures are
read; nothing that names a device, an activity or the remote's owner is.

Each picture is checked to come back from the PNG as the pixels the donor drew.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from afterglow import ezhex  # noqa: E402
from afterglow.backends.harmony_688 import bmbm, drawing, generate  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("donor", type=Path)
    parser.add_argument("scaffold", type=Path)
    args = parser.parse_args(argv)
    raw = args.donor.read_bytes()
    _header, start, size, _checksum = ezhex._split(raw)
    payload = raw[start:start + size]
    for bitmap, name in zip(generate.platform_pictures(bmbm.read(payload)),
                            (generate.OFF_PICTURE, generate.MORE_PICTURE)):
        pages = drawing.decode_bitmap(bitmap, 0)
        png = drawing.png_from_pages(pages)
        if drawing.pages_from_png(png) != pages:
            raise SystemExit(f"{name} does not come back from its PNG as drawn")
        out = args.scaffold / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(png)
        print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
