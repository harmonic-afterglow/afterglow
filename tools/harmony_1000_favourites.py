#!/usr/bin/env python3
"""Draw the pictures of the Harmony 1000's favourites screen into its scaffold.

    python3 tools/harmony_1000_favourites.py [SCAFFOLD]

No configuration we hold has favourite channels, so Logitech's own pictures for them are
not there to take. A photo of a remote showing them has a heart in the top right corner
of the screen, beside the theme's other three, and each favourite on a button as high as
one of the page of commands and half as wide again. Both are made here to sit in the theme:

- the corner's heart, white and - pressed, or the screen shown - green and glowing, in the
  colours of the theme's own star;
- the button, the theme's button of a page of commands made wider: its ends as they are,
  its middle column repeated.

Needs Pillow. The result is checked in; run it again only to change it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
DEFAULT = ROOT / "src" / "afterglow" / "scaffolds" / "harmony-1000"
FOLDER = Path("jar/image/themes/HarmonyDefault/Images/activities")
TAB = (70, 40)
HEART = (54, 15, 21, 19)         # its centre and size on the corner's picture
BUTTON_WIDTH = 108
SCALE = 8


def heart_mask() -> Image.Image:
    """A heart, as the corner's picture's alpha."""
    x, y, width, height = (n * SCALE for n in HEART)
    big = Image.new("L", (TAB[0] * SCALE, TAB[1] * SCALE), 0)
    draw = ImageDraw.Draw(big)
    left, top = x - width / 2, y - height / 2
    lobe = width * 0.54
    draw.ellipse([left, top, left + lobe, top + lobe], fill=255)
    draw.ellipse([left + width - lobe, top, left + width, top + lobe], fill=255)
    shoulder = top + lobe * 0.66
    draw.polygon([(left + lobe * 0.07, shoulder), (left + width - lobe * 0.07, shoulder),
                  (x, top + height)], fill=255)
    draw.rectangle([x - lobe * 0.35, top + lobe * 0.4, x + lobe * 0.35, shoulder], fill=255)
    return big.resize(TAB, Image.LANCZOS)


def shaded(mask, top, bottom) -> Image.Image:
    """`mask` filled from the colour `top` down to `bottom`."""
    _x, y, _width, height = HEART
    out = Image.new("RGBA", TAB)
    for row in range(TAB[1]):
        at = min(1.0, max(0.0, (row - (y - height / 2)) / height))
        colour = tuple(round(a + (b - a) * at) for a, b in zip(top, bottom))
        out.paste(colour + (255,), [0, row, TAB[0], row + 1])
    out.putalpha(mask)
    return out


def tab(state: str) -> Image.Image:
    mask = heart_mask()
    if state == "default":
        shadow = Image.new("RGBA", TAB, (0, 0, 0, 0))
        shadow.putalpha(ImageChops.offset(mask, 1, 1).point(lambda a: a * 5 // 10))
        return Image.alpha_composite(shadow, shaded(mask, (255, 255, 255), (208, 212, 220)))
    glow = Image.new("RGBA", TAB, (106, 200, 20, 0))
    glow.putalpha(mask.filter(ImageFilter.GaussianBlur(4)).point(lambda a: a * 8 // 10))
    inner = mask.filter(ImageFilter.MinFilter(3))
    out = Image.alpha_composite(glow, shaded(mask, (170, 224, 92), (120, 190, 30)))
    return Image.alpha_composite(out, shaded(inner, (112, 196, 20), (70, 140, 6)))


def button(source: Path) -> Image.Image:
    """The theme's button, `BUTTON_WIDTH` wide."""
    narrow = Image.open(source).convert("RGBA")
    middle = narrow.width // 2
    out = Image.new("RGBA", (BUTTON_WIDTH, narrow.height))
    out.paste(narrow.crop((0, 0, middle, narrow.height)), (0, 0))
    column = narrow.crop((middle, 0, middle + 1, narrow.height))
    right = narrow.crop((middle, 0, narrow.width, narrow.height))
    for x in range(middle, BUTTON_WIDTH - right.width):
        out.paste(column, (x, 0))
    out.paste(right, (BUTTON_WIDTH - right.width, 0))
    return out


def main(argv) -> int:
    if {"-h", "--help"} & set(argv):
        print(__doc__)
        return 0
    scaffold = Path(argv[0]) if argv else DEFAULT
    folder = scaffold / FOLDER / "favourites"
    folder.mkdir(parents=True, exist_ok=True)
    made = {f"favourites_{state} (70x40).png": tab(state)
            for state in ("default", "depressed", "selected")}
    for state in ("default", "depressed"):
        picture = button(scaffold / FOLDER / "pushlist" / f"button_{state} (71x45).png")
        made[f"favourite_{state} ({picture.width}x{picture.height}).png"] = picture
    for name, picture in made.items():
        picture.save(folder / name, optimize=True)
        print(folder / name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
