"""A made-up configuration of a Harmony 880 or a relative of it, laid out byte by byte.

Nothing here is Logitech's: the letters are dot patterns, the codes invented, and the
layout is written out from docs/harmony_880/image.md rather than with the reader's own
encoders, so the tests that read it check the reader. `image()` gives a household of a
television and an amplifier, two activities, favourites and the Remote Assistant's note.
"""
from __future__ import annotations

import functools
import struct

BASE = 0x020000
COMMAND, DEVICE_WAIT, SHOW, RUN = 0x7D, 0x7C, 0x7E, 0x7F
ANY = 0xFFFE
# the keys beside the screen, cell by cell, and how high a row of cells is; the other keys
# the image binds
SCREEN_KEYS = (0x85, 0xAD, 0x86, 0xAE, 0x87, 0xB0, 0x88, 0xAC)
THREE_ROWS = (0xB9, 0xB3, 0xBA, 0xB1, 0xBB, 0xB4)
KEYS = {"Activities": 0x81, "Device": 0x8A, "Media": 0xA6, "Info": 0xB3, "ChannelUp": 0xA5,
        "VolumeUp": 0x8D, "VolumeDown": 0x8F, "VolumeMute": 0x8B, "NumberPlus": 0x9F,
        "Number1": 0x99, "Number5": 0xBD}
SLIM = {"Activities": 0xB5, "Device": 0xB7, "Info": 0xA3, "ChannelUp": 0x83,
        "VolumeUp": 0x86, "VolumeDown": 0x8A, "VolumeMute": 0x99, "NumberPlus": 0xA6,
        "Number1": 0x92, "Number5": 0xAB}
OWN_KEYS = {39: {**KEYS, "VolumeMute": 0x94}, 44: SLIM, 45: SLIM}


def beside_the_screen(skin: int) -> tuple[tuple[int, ...], int]:
    """The codes of the keys beside the screen, and the height of a row."""
    return (THREE_ROWS, 42) if skin in (44, 45) else (SCREEN_KEYS, 32)


LETTERS = " !'()+-./0123456789:?ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
SEEDS = (0x21, 0x43)

# A code's groups of three blocks - press, hold, tail - in microseconds, a mark positive and
# a space negative: two groups for a code with a toggle.
TOGGLED = [([600, -300, 60, -40000], None, None), ([600, -300, 90, -40000], None, None)]


def code(number: int, *, hold=True) -> list[tuple]:
    """An invented code: ``number`` in eight pairs of a mark and a space, then a repeat."""
    press = [9000, -4500]
    for bit in range(8):
        press += [560, -1690 if number >> bit & 1 else -560]
    press += [560, -30000]
    return [(press, [9000, -2250, 560, -60000] if hold else None, None)]


TELEVISION = [("PowerOn", code(1)), ("PowerOff", code(2)), ("HDMI 1", code(3)),
              ("HDMI 2", code(4)), ("Number1", code(11)), ("Number5", code(15)),
              ("ChannelUp", code(16)), ("Info", TOGGLED), ("Netflix", code(18)),
              ("no name", code(19)), ("no list", code(20))]
AMPLIFIER = [("PowerToggle", code(21, hold=False)), ("VolumeUp", code(22)),
             ("VolumeDown", code(23)), ("VolumeMute", code(24)), ("NumberPlus", code(25))]
DEVICES = [TELEVISION, AMPLIFIER]


def u24(value: int) -> bytes:
    return value.to_bytes(3, "little")


class Layout:
    """Named pieces one after another; a piece is a function of where the others are."""

    def __init__(self):
        self.pieces: list[tuple[str, object]] = []
        self.at: dict[str, int] = {}

    def add(self, name: str, build) -> str:
        assert name not in dict(self.pieces), name
        self.pieces.append((name, build if callable(build) else lambda: build))
        return name

    def to(self, name: str | None, ahead: int = 0) -> bytes:
        """A pointer to a piece: a 24-bit address."""
        return u24(BASE + self.at.get(name, 0) + ahead) if name else bytes(3)

    def bytes(self) -> bytes:
        for _pass in range(2):              # sizes do not depend on addresses
            out = bytearray()
            for name, build in self.pieces:
                self.at[name] = len(out)
                out += build()
        return bytes(out)


def waveform(pulses: list[int]) -> bytes:
    words = [abs(pulse) | (0x8000 if pulse > 0 else 0) for pulse in split(pulses)]
    return struct.pack(f"<{len(words) + 1}H", *words, 0)


def split(pulses: list[int]) -> list[int]:
    """Pulses a 15-bit word holds: a longer one is written as several."""
    out = []
    for pulse in pulses:
        sign, left = (1 if pulse > 0 else -1), abs(pulse)
        while left > 0x7000:
            out.append(sign * 0x7000)
            left -= 0x7000
        out.append(sign * left)
    return out


def glyph(character: str) -> bytes:
    """A letter as two rows of dots nobody would call a letter: its number in binary."""
    number = LETTERS.index(character)
    if character == " ":
        return bytes([8]) + b"\x88\x80\x00"
    rows = bytearray([8])
    for bits in (number, 0xFF):
        for bit in range(8):
            rows += b"\x01\xff\xff" if bits >> bit & 1 else b"\x81"
        rows.append(0x80)
    return bytes(rows) + b"\x00"


def text(value: str) -> bytes:
    return bytes(LETTERS.index(character) + 1 for character in value)


def shown(x: int, y: int, value: str) -> bytes:
    return bytes([5, x, y]) + text(value) + b"\0"


def checksum(data: bytes) -> bytes:
    low, high = SEEDS
    for at in range(0, len(data) - len(data) % 2, 2):
        low, high = low ^ data[at], high ^ data[at + 1]
    return bytes([low, high])


class Household(Layout):
    """What the image holds, and its tables, filled in as pieces are asked for."""

    def __init__(self, skin: int, assistant: bool):
        super().__init__()
        self.skin, self.assistant = skin, assistant
        self.lists: list[list[tuple[int, int]]] = []
        self.screens: list[tuple] = []
        self.pictures: dict[str, bytes] = {}

    # --- action lists

    def run(self, *atoms: tuple[int, int]) -> tuple[int, int]:
        """An action list of its own, as the instruction that runs it."""
        if list(atoms) not in self.lists:
            self.lists.append(list(atoms))
        return self.lists.index(list(atoms)), RUN

    def send(self, device: int, name: str, tenths: int = 1) -> tuple[int, int]:
        index = [command[0] for command in DEVICES[device]].index(name)
        return self.run((device << 8 | index, COMMAND), (device << 8 | tenths, DEVICE_WAIT))

    # --- screens

    def screen(self, title: str, cells: dict[int, tuple] = {}, own=(), pages=None) -> int:
        """A screen of one page, or of ``pages``: a title and, by cell, a button's label
        (or a picture's name in a list) and what it does; ``own`` are its keys besides."""
        self.screens.append((title, pages or [cells], list(own)))
        return len(self.screens) - 1


def bindings(rows) -> bytes:
    return bytes([len(rows)]) + b"".join(
        struct.pack("<BHB", key, *atom) for key, atom in rows)


def household(skin: int = 15, assistant: bool = True) -> Household:
    h = Household(skin, assistant)
    key, (beside, height) = OWN_KEYS.get(skin, KEYS), beside_the_screen(skin)
    last = len(beside) - 1
    # variables: eighteen of the firmware's, then the household's
    (location, state, tv_power, tv_input, amp_power, channel, seen) = range(18, 25)
    names = {location: "CurrentLocation_1", state: "CurrentActivityState_0_3",
             tv_power: "TV_Power_2", tv_input: "TV_Input_2", amp_power: "Amp_Power_2",
             channel: "Watch_TV_Channel_2"}
    h.screen("Battery")                                          # 0, the firmware's own
    starting = h.screen("Watch TV:")
    tv = h.screen("TV", pages=[
        {0: ("HDMI 1", h.send(0, "HDMI 1")), 1: ("Netflix", h.send(0, "Netflix")),
         last: ("PowerOn", h.send(0, "PowerOn"))},
        {0: ("Power|Off", h.send(0, "PowerOff"))}],
        own=[(key["Info"], h.send(0, "Info")), (key["ChannelUp"], h.send(0, "ChannelUp"))])
    amp = h.screen("Amp", {0: ("PowerToggle", h.send(1, "PowerToggle"))},
                   own=[(key[name], h.send(1, name)) for name in (
                       "VolumeUp", "VolumeDown", "NumberPlus", "VolumeMute")])
    both = h.run(h.send(0, "HDMI 2"), (0x000A, DEVICE_WAIT), h.send(1, "VolumeMute"))
    buttons = {0: ("Movies", h.send(0, "HDMI 2")), 3: ("Both", both),
               4: ("Netflix", h.send(0, "Netflix"))}
    news = {0: ("News", (0, 0x80 | channel)), 1: (["logo", "line"], (1, 0x80 | channel))}
    if "Media" not in key:              # a button opens them, and their last leads back
        buttons[5] = ("Favorite|Channels", (len(h.screens) + 2, SHOW))
        news[2] = ("Exit", (len(h.screens), SHOW))
    home = h.screen("Watch TV", buttons)
    note = h.screen("Watch TV:", {last: ("OK", (home, SHOW))})
    favourites = h.screen("Favourites", news)
    listen = h.screen("Listen", {0: ("Mute", h.send(1, "VolumeMute"))})
    device_list = h.screen("Devices", {0: ("Amp", (amp, SHOW)), 1: ("TV", (tv, SHOW))})
    menu = h.screen("Activities", {0: ("Watch TV", (0xFF01, 0x1F)),
                                   1: ("Listen", (0xFF02, 0x1F))})

    dials = [h.run((number, 0x7A), (0xF300, 0x1F)) for number in (15, 51)]
    variables = [(0, 0, ())] * 18 + [
        (0, 0, ()), (0, 2, ()),
        (0, 1, ((0, 1, h.run(h.send(0, "PowerOn", 3), (0x0032, DEVICE_WAIT))),
                (1, 0, h.send(0, "PowerOff", 3)))),
        (0, 1, ((ANY, 0, h.send(0, "HDMI 1", 7)), (ANY, 1, h.send(0, "HDMI 2", 7)))),
        (0, 1, ((0, 1, h.send(1, "PowerToggle")), (1, 0, h.send(1, "PowerToggle")))),
        (0, 1, tuple((ANY, value, dial) for value, dial in enumerate(dials))),
        (0, 255, ())]

    settle = h.run((0x8000 | seen, 0x71), (note, SHOW), (home, SHOW)) if assistant \
        else (home, SHOW)
    volume = [(key[name], h.send(1, name)) for name in ("VolumeUp", "VolumeDown", "VolumeMute")]
    media = [(key["Media"], (favourites, SHOW))] if "Media" in key else []
    contexts = [
        [(key["Activities"], (menu, SHOW)), (key["Device"], (device_list, SHOW))],
        [(0x01, h.run((starting, SHOW), (1, 0x80 | amp_power), (1, 0x80 | tv_power),
                      (1, 0x80 | tv_input), (1, 0x80 | state), settle)),
         (0x02, h.run(h.send(0, "Info"))), (key["Device"], (device_list, SHOW)),
         *media, (key["ChannelUp"], h.send(0, "ChannelUp")),
         (key["Number1"], h.send(0, "Number1")), (key["Number5"], both), *volume],
        [(0x01, h.run((1, 0x80 | amp_power), (0, 0x80 | tv_power), (2, 0x80 | state),
                      (listen, SHOW))),
         (key["Device"], (device_list, SHOW)), *volume]]
    digits = {1: h.send(0, "Number1"), 5: h.send(0, "Number5")}
    first = h.run((0, 0x07))
    h.send(0, "no name")            # a command nothing shows; "no list" is in no list at all

    # --- the pieces, in the order they lie
    sections = {}

    def section(number: int, name: str, build) -> None:
        sections[number] = h.add(name, build)

    def table(targets, width: int):
        return lambda: len(targets).to_bytes(width, "little") + b"".join(
            map(h.to, targets))

    h.add("header", lambda: b"TPTP" + bytes(4) + struct.pack("<I", 0x1500) + b"".join(
        struct.pack("<I", BASE + h.at.get(sections[number], 0) if number in sections else 0)
        for number in range(20)) + bytes(3) + b"WLWL")
    h.add("key table", bindings([(key["Activities"], (menu, SHOW)),
                                 (key["Device"], (device_list, SHOW))]))
    records = [(0, 0, b"Root"), (0, 1, b"State")] + [
        (1, number, name.encode()) for number, name in names.items()]
    body = b"".join(b"\xa7" + struct.pack("<HHH", len(name) + 4, kind, number) + name
                    for kind, number, name in records)
    section(0, "names", b"\xed\xfe" + u24(len(body) + 5) + body + b"\xef\xbe")
    section(1, "identity", bytes([8, 8, skin]) + struct.pack("<I", 13))
    section(2, "log area", struct.pack("<H", 0x3C00) + u24(0x1E0000) + u24(0x1FE000))
    # 2011-01-03 10:20:30, a Monday
    section(3, "date", bytes([0xDF, 0xAD, 30, 20, 10, 3, 2, 0, 11, 0xBF, 0xEF, 0, 0, 0]))
    section(4, "event map", u24(0) + struct.pack("<H", 30) + b"".join(
        bytes([event]) + u24(0) for event in range(30)))

    for device, commands in enumerate(DEVICES):
        for index, (_name, groups) in enumerate(commands):
            parts = []
            for group, blocks in enumerate(groups):
                for part, pulses in zip(("press", "hold", "tail"), blocks):
                    name = f"wave {device} {index} {group} {part}"
                    parts.append(pulses and h.add(name, waveform(pulses)))
            own = f"command {device} {index}"
            h.add(own, functools.partial(
                lambda own, parts, count: b"\0" + u24(26316) + u24(13158) + b"\1"
                + h.to(own) + bytes([count]) + b"".join(map(h.to, parts)),
                own, parts, len(groups)))
        h.add(f"commands {device}", functools.partial(
            lambda device, count: b"\0" + struct.pack("<H", count) + b"".join(
                h.to(f"command {device} {index}", 7) for index in range(count)),
            device, len(commands)))
    section(5, "devices", table([f"commands {device}" for device in range(len(DEVICES))], 1))

    pixels = {"logo": 0xF800, "line": 0x07E0}
    for number, (title, pages, own) in enumerate(h.screens):
        h.add(f"screen {number} keys", (bindings(own) if own else b"\0\0")
              + b"\0")                                       # and its own program, empty
        for page, cells in enumerate(pages):
            rows, draw = [], [b"\x10\x00" + shown(3, 10, title)]
            for cell, (label, does) in cells.items():
                rows.append((beside[cell], does))
                x, y = cell % 2 * 64, 24 + cell // 2 * height
                if isinstance(label, list):
                    draw += [functools.partial(
                        lambda x, y, name: bytes([2, x, y]) + h.to(f"picture {name}"),
                        x, y, name) for name in label]
                    continue
                lines = label.split("|")
                draw += [shown(x + 3, y + 18 - 13 * (len(lines) - 1 - line), value)
                         for line, value in enumerate(lines)]
            h.add(f"page {number} {page} keys", bindings(rows) if rows else b"\0\0")
            h.add(f"page {number} {page} program", functools.partial(
                lambda draw: b"".join(part() if callable(part) else part
                                      for part in draw) + b"\0", draw))
            h.add(f"page {number} {page}", functools.partial(
                lambda name: h.to(f"{name} keys") + h.to(f"{name} program"),
                f"page {number} {page}"))
        h.add(f"screen {number}", functools.partial(
            lambda number, count: b"\0" + h.to(f"screen {number} keys")
            + struct.pack("<H", count)
            + b"".join(h.to(f"page {number} {page}") for page in range(count)),
            number, len(pages)))
    section(6, "screens", table([f"screen {number}" for number in range(len(h.screens))], 3))

    for character in LETTERS:
        h.add(f"glyph {character}", glyph(character))
    h.add("font", lambda: bytes([2, 1, len(LETTERS)]) + b"".join(
        h.to(f"glyph {character}") for character in LETTERS))
    section(7, "fonts", table(["font"], 2))

    for number, atoms in enumerate(h.lists):
        h.add(f"list {number}", bytes([len(atoms)]) + b"".join(
            struct.pack("<HB", *atom) for atom in atoms))
    section(11, "lists", table([f"list {number}" for number in range(len(h.lists))], 2))
    for number, rows in enumerate(contexts):
        h.add(f"context {number}", bindings(rows))
    section(10, "contexts", table([f"context {number}" for number in range(len(contexts))], 1))
    section(12, "programs", struct.pack("<H", 0))
    h.add("timer 0", b"\1" + u24(20) + struct.pack("<HB", *first))
    section(13, "timers", table(["timer 0"], 1))
    for number, (value, most, changes) in enumerate(variables):
        h.add(f"variable {number}", struct.pack("<3HB", value, most, len(changes), 0)
              + b"".join(struct.pack("<BHHHB", 0, *pair, *atom) for *pair, atom in changes))
    section(14, "variables", lambda: struct.pack(
        "<4H", len(variables), len(variables), 0, len(variables)) + b"".join(
            h.to(f"variable {number}") for number in range(len(variables))))
    section(15, "value maps", b"\0")
    section(16, "parameters", b"\0")
    h.add("digits", b"".join(struct.pack("<HB", *digits.get(digit, (0, 0)))
                             for digit in range(10)))
    h.add("sender", lambda: b"\0" + u24(0) + b"\2" + bytes(9) + h.to("digits") * 3)
    section(17, "senders", table(["sender"], 1))
    section(18, "digit entries", bytes(2))
    for name, colour in pixels.items():
        h.add(f"picture {name}", struct.pack("<BHH", 0, 4, 2) + struct.pack("<H", colour) * 8)
    section(9, "opening", bytes([1]) + struct.pack("<HB", *first))
    return h


def seal(body: bytes) -> bytes:
    """A body with its end pointer, checksum and end marker."""
    body = bytearray(body)
    struct.pack_into("<I", body, 4, BASE + len(body) + 2)
    return bytes(body) + checksum(body) + b"DKDK"


def image(skin: int = 15, assistant: bool = True) -> bytes:
    return seal(household(skin, assistant).bytes())


def letters(payload: bytes) -> dict[str, str]:
    """The table that reads this image's letters: each dot pattern's character."""
    from afterglow.backends.harmony_880 import font_index, labels
    glyphs = font_index.fonts(payload)[0]["glyphs"]
    return {labels.fingerprint(glyphs[number + 1]): character
            for number, character in enumerate(LETTERS) if character != " "}


BOARDS = {15: "1.8.0", 17: "2.1.0", 39: "2.2.0", 44: "0.8.0", 45: "0.8.0"}


def header(skin: int = 15, board: str | None = None) -> bytes:
    return (b"<INTENDEDVERSION><PROTOCOL>8</PROTOCOL><SKIN>%d</SKIN><FLASH>0x01:0x49</FLASH>"
            b"<BOARD>%s</BOARD><SOFTWARETYPE>0</SOFTWARETYPE></INTENDEDVERSION>"
            % (skin, (board or BOARDS.get(skin, "1.8.0")).encode()))
