#!/usr/bin/env python3
"""Extract the artwork of the 880 family from configurations into a scaffold.

    python3 tools/harmony_880_extract_assets.py SCAFFOLD CONFIG [CONFIG ...]

The 880 and its relatives keep no artwork in firmware: every background, bar and icon
is a picture of the configuration, so a generated one has to supply them. This reads them
out of real configurations as PNG files. **Only the pictures listed here by their own
checksum are taken**: the full-screen pictures and logos that are in no list are an owner's
own, and are never read out. No text, name, date or code is. A scaffold that uses another's
pictures (OWN) gets only those it has files of its own for.

The type icons come from several configurations, as no household has every device. An icon
found in a cell of another height - the 720's and 785's, whose cells are ten rows taller -
or on a full-width row is the same drawing at another place, so only the drawing is kept,
without the line below it, and a build places it. A type that no configuration draws has,
in this order: another of these pictures that says enough (SAME), a composition of two of
them where one alone would mislead (COMBINED), or one with its writing taken out (CLEARED). The
two that come from another remote (KEPT) are not made here and stay as they are.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from afterglow import ezhex, imaging, paths, themes  # noqa: E402
from afterglow.backends.harmony_880 import backend, bitmap, container  # noqa: E402

# Logitech's own pictures: where each goes, and the start of its SHA-256 as it is stored.
PICTURES = {
    "background": "d2a82ba622f365a8", "note": "3a91f80bba3260c4",
    "help": "d8bf1b0db6be7ed1", "status-bar": "a6a07397bec7a32e",
    "footer": "c47e8c1632199295", "help-yes": "441d2b3562c8daf3",
    "help-no": "83f0a0faf63e7933", "note-yes": "fb57d59f1fccaadf",
    "note-no": "1821a65a373cd7e2", "frame-left": "7382c1d64437f242",
    "frame-right": "c062e3d2c811b600", "frame-wide": "05e5e7fc3f8c58bd",
    "arrow-left": "75629b94cb3a5f8e", "arrow-right": "52e0e87455281fe2",
    "slide-1": "46927a134904290a", "slide-2": "1115cdfc05558b04",
    "slide-3": "c7859d7d15e74e12", "status/battery-empty": "1773cc1af3b6f6d7",
    "status/battery-low": "81f2bd9eeca85046", "status/battery-half": "09794ac0f11752bc",
    "status/battery-most": "f080c4961b5a9e2a", "status/battery-full": "dd91de7e33fb55c4",
    "status/battery-charged": "490fb2f9949b94ce", "status/usb-off": "5462113536401e80",
    "status/usb-on": "2866497d7408ba17", "status/signal-idle": "3457f30b38c59c74",
    "status/signal-sending": "01c34aa0a644fa91",
}
# The scaffolds that share the 880's pictures but for these: the 785's and the 720's cells
# are ten rows taller, and their slide show shows a remote of theirs. The 890 and the 895
# have a mark for sending by radio, and another for sending infrared.
OWN = {
    "harmony-785": {
        "frame-left": "c60701203897d2ae", "frame-right": "fb3b85e0f4bc5242",
        "frame-wide": "e9260c9f2b7c77cf", "slide-1": "be0546bc31877c7e",
        "slide-2": "01dcfc1a30417485", "slide-3": "bb425e88ebf0f2d1",
    },
    "harmony-890": {
        "status/radio-sending": "a286ed048af2a36f", "status/signal-sending": "7264c14b087abd48",
    },
}
# The drawing for each type, by the picture it is taken from. Which type a drawing belongs
# to is read from the label beside it in the configurations (docs/harmony_880/image.md).
ICONS = {
    "devices/Television": "f50325ef40a22ddb", "devices/Receiver": "cf156928fab66db9",
    "devices/Amplifier": "c4e51b9f14fc6697", "devices/DvdCd": "9b9801a210af45ee",
    "devices/GameConsole": "391b8ab6996a313b",
    "devices/MediaCenterPC": "28a94752260d03bd", "devices/SetTopBox": "49b252d502484a90",
    "devices/Pvr": "b8612e64b3bcc267", "devices/DvdCdRadio": "e8d8e730437fbed3",
    "devices/Vcr": "1f3f4a508d710b99", "devices/Cd": "e29deb6869259529",
    "devices/Projector": "4843af22315496da",
    "devices/ClimateControl": "fcd5605291421b89", "devices/Cassette": "4ddde16757065ad5",
    "devices/Satellite": "a7f86a5d04127411", "devices/Light": "fc56c4757753a931",
    "devices/DvdRecorder": "bb77afe90b790637",
    "activities/VirtualTelevisionN": "e4426368c07f1bf5",
    "activities/VirtualDvd": "54e9bf7f12249d3b",
    "activities/VirtualCdMulti": "7f0a4bd7261d19b2",
    "activities/VirtualCdJukebox": "0729bf8f665cfff2",
    "activities/VirtualRadioSimple": "dc1104c8e3fd67ae",
    "activities/VirtualGameConsole": "e8fd256fbaa722a8",
    "activities/VirtualPvr": "13a7c68a847bc9bb",
    "activities/VirtualVcr": "639a1645354b5aba",
    "activities/VirtualTape": "7586bb8776078ddb",
    "system-options": "ebf4ce1d28e7bb66",
}
# Types these remotes drew no icon for where the same menu has one for every other type.
WITHOUT = ("activities/VirtualGeneric", "activities/VirtualTeletext")
# The earphones stand for no type these files name; here they are the music server's.
# The stack of discs is seen beside "CD Player" only.
EARPHONES, CD_STACK = "earphones", "cd-stack"
LOOSE = {EARPHONES: "26cca64454cfc595", CD_STACK: "40e31a7084d01b03"}
# A type with no picture of its own, and the drawing that says enough for it.
SAME = {
    "activities/VirtualLaserdisc": "devices/Cd",
    "activities/VirtualMediaCenterPictures": "devices/MediaCenterPC",
    "activities/VirtualMediaCenterTv": "devices/MediaCenterPC",
    "activities/VirtualMinidisc": "devices/Cd",
    "activities/VirtualMusicServer": EARPHONES,
    "activities/VirtualPresentation": "devices/Projector",
    "activities/VirtualReplayTV": "activities/VirtualPvr",
    "activities/VirtualSatelliteMusic": "devices/Satellite",
    "activities/VirtualTiVo": "activities/VirtualPvr",
    "activities/VirtualVcrRecorder": "devices/Vcr",
    "devices/AudioVideoSwitch": "devices/Receiver",
    "devices/CableBox": "devices/SetTopBox",
    "devices/CdJukebox": CD_STACK,
    "devices/CdRadioCassette": "activities/VirtualRadioSimple",
    "devices/Dat": "devices/Cassette",
    "devices/DvdCdGame": "devices/GameConsole",
    "devices/DvdrVcr": "devices/DvdRecorder",
    "devices/DvdVcrReceiver": "devices/Receiver",
    "devices/Laserdisc": "devices/Cd",
    "devices/Minidisc": "devices/Cd",
    "devices/Monitor": "devices/Television",
    "devices/MusicServer": EARPHONES,
    "devices/RadioTuner": "activities/VirtualRadioSimple",
    "devices/TvHdd": "devices/Television",
}
# Compositions of two of Logitech's drawings, back to front: the drawing, the room it is
# scaled into, and where its right and bottom edges stand on a canvas as wide as their
# widest icon. The second stands in the top corner: a cell's name is drawn over its foot.
CANVAS = (50, 30)


def _two(back: str, front: str) -> tuple:
    return (back, 37, 28, 37, 30), (front, 25, 19, 50, 19)


COMBINED = {
    "activities/VirtualMediaCenterVideos": _two("devices/MediaCenterPC",
                                                "activities/VirtualVcr"),
    "activities/VirtualMediaCenterMusic": _two("devices/MediaCenterPC",
                                               "activities/VirtualTape"),
    "devices/TvVcr": _two("devices/Television", "devices/Vcr"),
    "devices/TvDvd": _two("devices/Television", "devices/DvdCd"),
    "devices/TvDvdVcr": _two("devices/Television", "devices/DvdCd"),
    "devices/DvdVcr": _two("devices/DvdCd", "devices/Vcr"),
}
# A drawing with its display cleared: the thermostat without its numbers. The panel's
# columns and rows, and the two rows the numbers leave free, between which each column fades.
CLEARED = {"devices/HomeAppliance": ("devices/ClimateControl", (7, 29), (7, 26), (6, 21))}
# The Harmony 800's pictures, toned and cut for this display: see the scaffold's NOTICE.md.
KEPT = ("devices/Computer", "devices/Laptop")
# How solid a pixel has to be to be drawn: this display has no partial transparency.
SOLID = 128


def payload_of(path: Path) -> bytes:
    data = path.read_bytes()
    return data if data[:4] == container.gspm.MAGIC else ezhex.read(data).payload


def pictures(paths_: list[Path], wanted: set[str]) -> dict[str, list[list[tuple | None]]]:
    """The wanted pictures of these configurations as pixels, by checksum."""
    out = {}
    for path in paths_:
        for block in backend.read_layout(payload_of(path)).of("picture"):
            data = container.encode(block)
            digest = hashlib.sha256(data).hexdigest()[:16]
            if digest in wanted and digest not in out:
                out[digest] = bitmap.decode(data, 0)["rows"]
    return out


def drawing(rows: list[list]) -> list[list]:
    """An icon alone: its cell without the line at the bottom and the empty room."""
    rows = [row for row in rows if any(row)]
    if sum(pixel is not None for pixel in rows[-1]) > 60:  # the line
        rows = rows[:-1]
    columns = [x for x in range(len(rows[0])) if any(row[x] is not None for row in rows)]
    return [row[columns[0]:columns[-1] + 1] for row in rows]


def scaled(rows: list[list[tuple]], box: tuple[int, int]) -> list[list[tuple | None]]:
    """A picture with partial transparency scaled into ``box``, by the area each new pixel
    covers, and every pixel drawn or left out."""
    height, width = len(rows), len(rows[0])
    factor = min(box[0] / width, box[1] / height, 1.0)
    out_w, out_h = max(1, round(width * factor)), max(1, round(height * factor))
    out = []
    for y in range(out_h):
        line = []
        for x in range(out_w):
            parts = [rows[sy][sx]
                     for sy in range(int(y * height / out_h),
                                     max(int(y * height / out_h) + 1,
                                         int((y + 1) * height / out_h)))
                     for sx in range(int(x * width / out_w),
                                     max(int(x * width / out_w) + 1,
                                         int((x + 1) * width / out_w)))]
            alpha = sum(part[3] for part in parts)
            line.append(None if alpha < SOLID * len(parts) else tuple(
                round(sum(part[c] * part[3] for part in parts) / alpha) for c in range(3)))
        out.append(line)
    return out


def combined(parts: tuple, drawings: dict[str, list[list]]) -> list[list[tuple | None]]:
    """The composition of ``parts``, cropped to what is drawn."""
    canvas = [[None] * CANVAS[0] for _ in range(CANVAS[1])]
    for name, width, height, right, bottom in parts:
        source = [[(0, 0, 0, 0) if pixel is None else (*pixel[:3], 255) for pixel in row]
                  for row in drawings[name]]
        part = scaled(source, (width, height))
        for y, row in enumerate(part):
            for x, pixel in enumerate(row):
                if pixel is not None:
                    canvas[bottom - len(part) + y][right - len(row) + x] = pixel
    return drawing(canvas)


def cleared(rows: list[list], columns, lines, free) -> list[list]:
    """A drawing with what stands on its panel taken off."""
    out, (top, bottom) = [list(row) for row in rows], free
    for x in range(*columns):
        for y in range(*lines):
            part = min(1, (y - top) / (bottom - top))
            out[y][x] = tuple(round(a + (b - a) * part)
                              for a, b in zip(rows[top][x][:3], rows[bottom][x][:3]))
    return out


def record_sizes(scaffold: Path) -> None:
    """Bring the sizes the scaffold's manifest gives its icons in line with the files."""
    path = scaffold / "assets.json"
    manifest = json.loads(path.read_text("utf-8"))
    folders = themes.scaffold_folders(scaffold)
    for role, entry in manifest["pictures"].items():
        if role.startswith("icons/"):
            image = imaging.decode(themes.held(folders, entry["file"]).read_bytes())
            entry["size"] = [image["width"], image["height"]]
    path.write_text(json.dumps(manifest, indent=1) + "\n", "utf-8")


def save(path: Path, rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(imaging.encode([
        [(0, 0, 0, 0) if pixel is None else (*pixel[:3], 255) for pixel in row]
        for row in rows]))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("scaffold", type=Path, help="the scaffold folder to write images/ in")
    parser.add_argument("configs", type=Path, nargs="+", help="configurations to read")
    args = parser.parse_args(argv)

    own = OWN.get(args.scaffold.resolve().name)
    wanted = own or {**PICTURES, **{f"icons/{name}": digest for name, digest in ICONS.items()}}
    images, missing, icons = args.scaffold / "images", [], {}
    found = pictures(args.configs, {*wanted.values(), *LOOSE.values()})
    icons.update({name: drawing(found[mark]) for name, mark in LOOSE.items() if mark in found})
    for name, digest in wanted.items():
        if digest not in found:
            missing.append(name)
            continue
        rows = found[digest]
        if name.startswith("icons/"):
            rows = icons[name.removeprefix("icons/")] = drawing(rows)
        save(images / f"{name}.png", rows)
    for kind in ("devices", "activities") if own is None else ():
        for path in sorted((paths.icons() / kind).glob("*.png")):
            name = f"{kind}/{path.stem}"
            if name in ICONS or name in WITHOUT or name in KEPT:
                continue
            if name in SAME and SAME[name] in icons:
                save(images / "icons" / f"{name}.png", icons[SAME[name]])
                print(f"icons/{name}: the picture of {SAME[name]}")
            elif name in COMBINED and all(part[0] in icons for part in COMBINED[name]):
                save(images / "icons" / f"{name}.png", combined(COMBINED[name], icons))
                print(f"icons/{name}: composed of "
                      + ", ".join(part[0] for part in COMBINED[name]))
            elif name in CLEARED and CLEARED[name][0] in icons:
                source, *panel = CLEARED[name]
                save(images / "icons" / f"{name}.png", cleared(icons[source], *panel))
                print(f"icons/{name}: {source} with its display cleared")
            else:
                missing.append(f"icons/{name}")
    if own is None:
        record_sizes(args.scaffold)
    for name in missing:
        print(f"{name}: in none of these configurations")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
