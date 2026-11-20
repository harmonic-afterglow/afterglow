#!/usr/bin/env python3
"""Extract the Harmony logo from a Harmony 688 configuration into the scaffold.

    python3 tools/harmony_688_extract_pictures.py donor.EZHex src/afterglow/scaffolds/harmony-688

Logitech's software drew the same Off screen into every 688, 676 and 670 configuration:
the Harmony logo over two lines of words. A build draws the words itself, in its own
typeface, and the logo from `images/harmony.png` (the scaffold README), so this writes the
Off screen's top 32 rows as that PNG. Only that picture is read; nothing that names a
device, an activity or the remote's owner is.

The logo is checked to come back from the PNG as the pixels the donor drew.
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
    off = generate.platform_pictures(bmbm.read(payload))[0]
    pages = drawing.decode_bitmap(off, 0)[:generate.LOGO_ROWS // drawing.PAGE]
    png = drawing.png_from_pages(pages)
    if drawing.picture(png, drawing.WIDTH, generate.LOGO_ROWS) != pages:
        raise SystemExit(f"{generate.LOGO} does not come back from its PNG as drawn")
    out = args.scaffold / generate.LOGO
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(png)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
