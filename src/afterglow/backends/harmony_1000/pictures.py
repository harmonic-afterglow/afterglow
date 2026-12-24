"""The owner's own pictures in a Harmony 1000 configuration: a favourite's logo, the
background, the slideshow.

The remote finds a picture by its file name alone, whatever folder of the jar it is in, and
does not unpack one over another of the same name (docs/harmony_1000/configuration.md). So
each is stored as Logitech's server stored an owner's - ``image/<name> (WxH).png``, at the
top - with a name made from what is in it: the same picture is there once, and a changed
one is another file. The remote scales nothing, so each is brought to its size here
(`afterglow.imaging`); the editor has done it already for a picture chosen in it.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from ...i18n import tr


def find(name, assets=None) -> Path | None:
    """A picture's file: a path, one the project carries (its ``assets``), or a name in
    the owner's logos folder."""
    from ... import paths

    carried = [Path(asset["source"]) for asset in assets or []
               if isinstance(asset, dict) and asset.get("source")
               and str(asset.get("name")) == str(name)]
    return next((path for path in (Path(str(name)), *carried, paths.logos_dir() / str(name))
                 if path.is_file()), None)


def prepared(name, size: tuple[int, int], assets=None) -> tuple[str, bytes]:
    """(its name under ``image/``, the PNG) of the owner's picture ``name``, ``size``
    pixels: as it is when it already is that size, else scaled to fit and centred."""
    from ... import imaging

    path = find(name, assets)
    if path is None:
        raise ValueError(tr("there is no picture {name}", name=repr(str(name))))
    data = path.read_bytes()
    rows = imaging.decode(data)["rows"]
    if (len(rows[0]), len(rows)) != tuple(size):
        data = imaging.encode(fitted(rows, size))
    stored = hashlib.sha256(data).hexdigest()[:12]
    return f"{stored} ({size[0]}x{size[1]}).png", data


def fitted(rows, size: tuple[int, int]):
    """``rows`` scaled to fit in ``size``, its proportions kept, on transparent pixels."""
    from ... import imaging

    width, height = size
    factor = min(width / len(rows[0]), height / len(rows))
    wide, high = (max(1, round(len(rows[0]) * factor)), max(1, round(len(rows) * factor)))
    scaled = imaging.scale(rows, wide, high)
    left, top = (width - wide) // 2, (height - high) // 2
    out = [[(0, 0, 0, 0)] * width for _ in range(height)]
    for y, row in enumerate(scaled):
        out[top + y][left:left + wide] = row
    return out
