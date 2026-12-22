"""An 880's screens as drawing programs: the status bar and title over a background, up to
eight cells beside the keys, rows across the screen, and the words of notes and questions.

Every place is where Logitech's own pages draw it. A label is drawn over its icon, white
with a dark edge, at the bottom of its cell: on one line, or two when one is too short.

Format reference: docs/harmony_880/image.md
"""
from __future__ import annotations

from . import bitmap
from .linking import DRAW, Image, Node, Number
from .typeset import Fonts

WIDTH, HEIGHT = 128, 160
CELLS = 8                        # one beside each of the screen's keys
ROWS = CELLS // 2


class Drawing:
    """One drawing program being written. ``then`` is where a branch goes on."""

    def __init__(self, image: Image, fonts: Fonts):
        self.image, self.fonts = image, fonts
        self.items: list[dict] = []
        self.role: str | None = None

    def picture(self, node: Node, x: int, y: int) -> None:
        self.items.append({"opcode": "bitmap", "x": x, "y": y, "target": node})

    def region(self, node: Node, x: int, y: int, width: int, height: int) -> None:
        """The top left of a picture."""
        self.items.append({"opcode": "picture_region", "x": x, "y": y, "source_x": 0,
                           "source_y": 0, "width": width, "height": height, "target": node})

    def text(self, text: str, x: int, y: int, role: str) -> None:
        if not text:
            return
        if role != self.role:
            self.items.append({"opcode": "attribute", "value": self.fonts.roles[role]})
            self.role = role
        self.items.append({"opcode": "inline_text", "x": max(0, x), "y": y,
                           "glyphs": self.fonts.write(text, role)})

    def centred(self, text: str, y: int, role: str, left: int = 0, width: int = WIDTH) -> None:
        self.text(text, left + (width - self.fonts.width(text, role)) // 2, y, role)

    def fill(self, x: int, y: int, width: int, height: int, colour) -> None:
        """A plain rectangle. Its colour's high byte is stored first, as a picture's are."""
        stored = bitmap.to_rgb565(tuple(colour)).to_bytes(2, "big")
        self.items.append({"opcode": "rectangle", "x": x, "y": y, "width": width,
                           "height": height, "color": int.from_bytes(stored, "little")})

    def invert(self, x: int, y: int, width: int, height: int) -> None:
        self.items.append({"opcode": "invert", "x": x, "y": y, "width": width,
                           "height": height})

    def act(self, instruction: tuple) -> None:
        operand, opcode = instruction
        self.items.append({"opcode": "atom", "operand": operand, "category": opcode})

    def switch(self, variable: str, cases: list[tuple], ranges: list[tuple] = ()) -> None:
        """Branch on a variable; a value none of them has goes on here."""
        self.items.append({"opcode": "switch", "selector": Number("variable", variable),
                           "cases": list(cases), "ranges": list(ranges)})

    def end(self, then: Node | None = None, after: Node | None = None) -> Node:
        """The program, ended or going on at ``then``."""
        last = {"opcode": "end"} if then is None else {"opcode": "jump", "target": then}
        return Node("program", {"instructions": [*self.items, last],
                                "closed": then is not None}, after)


class Pages:
    """Draws the kinds of screen an 880 has in one look: its pictures, its fonts, and
    where everything stands, the scaffold's ``layout``."""

    def __init__(self, image: Image, fonts: Fonts, pictures, words, layout: dict):
        self.image, self.fonts, self.pictures, self.words = image, fonts, pictures, words
        self.layout = layout

    def drawing(self) -> Drawing:
        return Drawing(self.image, self.fonts)

    def corner(self, place: int) -> tuple[int, int]:
        """The top left of the cell beside key ``place``."""
        cell = self.layout["cell"]
        width, height = cell["size"]
        return place % 2 * width, cell["top"] + place // 2 * height

    def header(self, on: Drawing, title: str, tick: tuple) -> None:
        """The status bar, the title under it, and ``tick``, which draws the clock, the
        USB mark and the battery."""
        bar, place = self.pictures["status-bar"], self.layout["bar"]
        x, y = place["title"]
        on.region(bar, 0, 0, WIDTH, place["height"])
        on.act((Number("program", "signal"), DRAW))
        on.region(bar, 0, place["height"], WIDTH, place["height"])
        on.text(self.fonts.cut(title, "title", self.layout["cell"]["right"] - x), x, y, "title")
        on.act(tick)

    def slide(self, on: Drawing, background: Node | None) -> None:
        """The slide show's screen: a picture under the status bar."""
        bar, height = self.pictures["status-bar"], self.layout["bar"]["height"]
        if background is not None:
            on.picture(background, 0, 0)
        on.region(bar, 0, 0, WIDTH, height)
        for name in ("clock", "usb", "signal"):
            on.act((Number("program", name), DRAW))
        on.region(bar, 0, height, WIDTH, height)
        on.act((Number("program", "battery"), DRAW))

    def footer(self, on: Drawing, page: int = 0, pages: int = 1) -> None:
        at = self.layout["footer"]
        top = at["top"]
        on.region(self.pictures["footer"], 0, top, WIDTH, HEIGHT - top)
        if pages < 2:
            return
        number, total = str(page + 1), str(pages)
        on.picture(self.pictures["arrow-left"], at["arrow_left"], top)
        on.text(number, at["number_right"] - self.fonts.width(number, "counter"), top, "counter")
        on.centred(self.words("page.of"), top, "counter", *at["of"])
        on.text(total, at["total"], top, "counter")
        on.picture(self.pictures["arrow-right"], at["arrow_right"], top)

    def cell(self, on: Drawing, place: int, text: str = "", *, icon: Node | None = None,
             logo: Node | None = None, words: bool = False) -> None:
        """What stands beside key ``place``: a logo, or an icon with its name over it."""
        at, (x, y) = self.layout["cell"], self.corner(place)
        right, (width, height) = bool(place % 2), at["size"]
        if logo is not None:
            on.picture(logo, x + (width - logo.fields["width"]) // 2,
                       y + (height - logo.fields["height"]) // 2)
        if icon is not None:
            on.picture(icon, x + at["icon_corner"][0] - icon.fields["width"],
                       y + at["icon_corner"][1] - icon.fields["height"])
        if text:
            lines = self.fonts.label(text, "label", at["room"], words=words, right=right)
            for line, top in zip(lines, at["lines"][str(len(lines))]):
                on.text(line, at["right"] - self.fonts.width(line, "label") if right
                        else at["margin"], y + top, "label")
        on.picture(self.pictures["frame-right" if right else "frame-left"], x, y)
        if right and icon is not None:       # with an icon the line below starts further left
            line = at["icon_line"]
            on.fill(x + line["at"][0], y + line["at"][1], *line["size"], line["colour"])

    def wide_cell(self, on: Drawing, place: int, text: str, *, icon: Node | None = None
                  ) -> None:
        """An entry of a list in one column: its icon at the left, its name at the
        right."""
        at, y = self.layout["cell"], self.corner(2 * place)[1]
        if icon is not None:
            on.picture(icon, at["margin"], y + at["icon_corner"][1] - icon.fields["height"])
        lines = self.fonts.label(text, "label", at["right"] - at["margin"], words=True,
                                 right=True)
        for line, top in zip(lines, at["lines"][str(len(lines))]):
            on.text(line, at["right"] - self.fonts.width(line, "label"), y + top, "label")
        on.picture(self.pictures["frame-wide"], 0, y)

    def row(self, on: Drawing, place: int, text: str) -> None:
        """A row across the screen, which either key beside it chooses."""
        at, y = self.layout["row"], self.corner(2 * place)[1]
        lines = self.fonts.wrapped(text, "label", at["room"])[:2]
        for line, top in zip(lines, at["lines"][str(len(lines))]):
            on.centred(line, y + top, "label")
        on.picture(self.pictures["frame-wide"], 0, y)

    def message(self, on: Drawing, text: str, place: str | None = None) -> None:
        """Lines in the middle of the screen, or from the ``place`` the layout names."""
        at, lines = self.layout["message"], self.fonts.wrapped(text, "notice", WIDTH - 2)
        top = at[place] if place else at["middle"] - at["line"] * (len(lines) // 2)
        for number, line in enumerate(lines):
            on.centred(line, top + at["line"] * number, "notice")

    def plain(self, on: Drawing) -> None:
        """The plain colour behind the firmware's own notices."""
        on.fill(0, 0, WIDTH, HEIGHT, self.layout["message"]["notice_colour"])

    def notice(self, text: str, after: Node) -> Node:
        """One of the firmware's own notices: words on a plain colour."""
        on = self.drawing()
        self.plain(on)
        self.message(on, text)
        return on.end(after=after)

    def note(self, on: Drawing, text: str, go_on: str | None) -> None:
        """The Remote Assistant's words, and beside the last key what it does next - or,
        with none, its question's Yes and No."""
        at = self.layout["note"]
        margin = at["margin"]
        on.text(self.words("assistant.heading"), margin, at["heading"], "heading")
        for number, line in enumerate(self.fonts.wrapped(text, "note", WIDTH - 2 * margin)):
            on.text(line, margin, at["top"] + at["line"] * number, "note")
        if go_on is None:
            self.answers(on, "note")
        else:
            right, y = at["go_on"]
            on.text(go_on, right - self.fonts.width(go_on, "note"), y, "note")

    def question(self, on: Drawing, text: str, only: str | None = None) -> None:
        """Help's question over its Yes and No, or over ``only`` one answer. A long one
        has its lines closer together, and one too long even so is cut."""
        at = self.layout["question"]
        lines = self.fonts.wrapped(text, "question", at["room"])
        most, line_height = next((pair for pair in at["lines"] if len(lines) <= pair[0]),
                                 at["lines"][-1])
        if len(lines) > most:
            lines = [*lines[:most - 1],
                     self.fonts.cut(" ".join(lines[most - 1:]), "question", at["room"])]
        for number, line in enumerate(lines):
            on.centred(line, at["top"] + line_height * number, "question")
        self.answers(on, "help", only)

    def answers(self, on: Drawing, kind: str, only: str | None = None) -> None:
        at = self.layout["answer"]
        on.picture(self.pictures[f"{kind}-yes"], 0, at["pictures"])
        if only is not None:
            on.centred(only, at["text"], "answer", *at["only"])
            return
        yes, no = self.words("answer.yes"), self.words("answer.no")
        on.centred(yes, at["text"], "answer", *at["yes"])
        on.picture(self.pictures[f"{kind}-no"], at["no_picture"], at["pictures"])
        on.centred(no, at["text"], "answer", *at["no"])
