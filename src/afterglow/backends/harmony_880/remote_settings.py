"""What a configuration says of the remote itself: how long the screen stays lit, whether
picking the remote up wakes it, the clock's form, the Remote Assistant, the menus' icons,
and the owner's own pictures behind the menus and in the slide show.

A project keeps each as a setting; the ones the remote comes with - its own background,
its own slides, or a theme's - are kept as nothing.

Format reference: docs/harmony_880/image.md, "Remote settings"
"""
from __future__ import annotations

from collections import defaultdict
import functools

from ... import paths
from . import artwork, catalogue, gspm, theming, type_icons, ui_index
from .reading import MODE, OBJECT, SCREEN_SIZE, Image

GLOW_START, TILT_ON = (0xE910, 0x1F), (0xF101, 0x3F)
MAP = 0x72                       # runs what a variable's value is mapped to
WEEKDAY = 4                      # the clock's variable for it
TIMER_START = 0xEB
STATE_LOADED = (0xFEFE, 0x1F)    # the opening list shows the first screen after it
ENTERED = 0x06
SCAFFOLDS = ("harmony-880", "harmony-785")      # those with slides of their own


def read(image: Image) -> dict:
    """The remote's settings, as a project holds them; its pictures are `pictures`."""
    out = {}
    glow = next((seconds for seconds, atom in timers(image)
                 if _atoms(image, atom)[:1] == [GLOW_START]), None)
    if glow is not None:
        out["backlight_timeout"] = str(glow)
    if image.objects:
        out["tilt"] = "on" if any(TILT_ON in item["atoms"] for item in image.objects) \
            else "off"
    drawn = clock_words(image)
    if drawn:
        out["time_format"] = "Civilian" if drawn & set(
            catalogue.wordings("clock.am", "clock.pm")) else "Military"
    language = catalogue.language_of(
        drawn | {image.title(screen) for screen in range(len(image.screens))})
    if language:
        out["locale"] = language
    out["remote_assistant"] = _assistant(image)
    return out


def timers(image: Image) -> list[tuple[int, tuple[int, int]]]:
    """Section 13's timers: the seconds, and the instruction each runs."""
    payload = image.payload
    start = gspm.section_ranges(payload)[13][0]
    out = []
    for number in range(payload[start]):
        at = int.from_bytes(payload[start + 1 + 3 * number:start + 4 + 3 * number],
                            "little") - gspm.BASE
        out.append((int.from_bytes(payload[at + 1:at + 4], "little"),
                    (int.from_bytes(payload[at + 4:at + 6], "little"), payload[at + 6])))
    return out


def _atoms(image: Image, atom: tuple[int, int]) -> list[tuple[int, int]]:
    operand, opcode = atom
    return list(image.objects[operand]["atoms"]) if opcode == OBJECT \
        and operand < len(image.objects) else [atom]


def _assistant(image: Image) -> bool:
    """Whether the Remote Assistant is on: then the opening list goes to a note by how
    often it was seen, and with it off to the menu at once."""
    start = gspm.section_ranges(image.payload)[9][0]
    first = (int.from_bytes(image.payload[start + 1:start + 3], "little"),
             image.payload[start + 3])
    opening = _atoms(image, first)
    if STATE_LOADED not in opening[:-1]:
        return False
    return opening[opening.index(STATE_LOADED) + 1][1] != MAP


def clock_words(image: Image) -> set[str]:
    """Every word the status bar's clock may draw, whatever the time is."""
    payload = image.payload
    for start in ui_index.section12_programs(payload).values():
        words, seen, waiting, weekday = set(), set(), [start], False
        while waiting:
            program = waiting.pop()
            if program in seen:
                continue
            seen.add(program)
            for item in ui_index.drawing_program(payload, program)["instructions"]:
                if item["opcode"] in ("text", "inline_text"):
                    words.add(image.text.decode(bytes.fromhex(item["glyphs"])))
                elif item["opcode"] == "jump":
                    waiting.append(item["target"])
                elif item["opcode"] == "switch":
                    weekday |= item["selector"] == WEEKDAY
                    waiting += [row[-1] for row in (*item["cases"], *item["ranges"])]
        if weekday:
            return words
    return set()


# --- pictures


@functools.lru_cache(maxsize=1)
def _stock() -> set[str]:
    """The backgrounds and slides the remotes come with, by their sums."""
    out = set()
    for name in SCAFFOLDS:
        folder = paths.scaffolds() / name
        held = artwork.Pictures(folder, artwork.manifest(folder)["pictures"])
        out |= {type_icons.digest(held.body(role)) for role in held.entries
                if held.size(role) == SCREEN_SIZE}
    return out


def pictures(image: Image) -> tuple[int | None, list[int]]:
    """The offsets of the owner's own background, None for the remote's, and of the slide
    show's pictures in their order, none when they are the remote's.

    The background is what the first screen is drawn on. A slide show's screen shows a
    picture of its own, and enters by starting the timer that shows the next."""
    shown = defaultdict(list)
    for number, screen in enumerate(image.screens):
        for slot in screen["slots"][:1]:
            for _x, _y, offset in image.pictures(slot)[:1]:
                if image.picture_size(offset) == SCREEN_SIZE:
                    shown[offset].append(number)
    background = next((offset for offset, screens in shown.items() if 0 in screens), None)
    own = {number: offset for offset, screens in shown.items() for number in screens}
    order = _slide_show(image, own)
    slides = list(dict.fromkeys(own[number] for number in order))

    stock = _stock() | theming.backdrops(SCREEN_SIZE)

    def ours(offset):
        return type_icons.digest(image.picture(offset)[0]) not in stock
    return (background if background is not None and ours(background) else None,
            slides if any(map(ours, slides)) else [])


def _slide_show(image: Image, own: dict[int, int]) -> list[int]:
    """The screens that follow one another by themselves, from the one a key opens."""
    listed, after = timers(image), {}
    for number in own:
        entry = next((row for row in image.screens[number]["header_entries"]
                      if row["key_code"] == ENTERED), None)
        for atom in _atoms(image, (entry["operand"], entry["category"])) if entry else ():
            if atom[1] == 0x1F and atom[0] >> 8 == TIMER_START:
                timer = atom[0] & 0xFF
                step = image.atom(*listed[timer][1]) if timer < len(listed) else []
                if len(step) == 1 and step[0][0] == MODE and step[0][1] in own:
                    after[number] = step[0][1]
    opened = [screen for part in (
        *(context["rows"] for context in image.contexts),
        *(slot["entries"] for item in image.screens for slot in item["slots"]))
        for row in part for screen in image.screens_shown(row) if screen in after]
    if not opened:
        return []
    path = [opened[0]]
    while after.get(path[-1], path[0]) not in path:
        path.append(after[path[-1]])
    return path
